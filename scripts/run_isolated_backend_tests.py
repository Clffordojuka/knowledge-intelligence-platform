"""Run KIP backend acceptance against disposable local Docker services.

Run from the repository root using the project's activated virtual environment.
The default mode performs preflight only. --regression runs the regular
pytest suite; --system runs isolated handler and security integration tests.
The legacy browser-to-backend suite is temporarily closed while protected
document endpoints await group authorization.
Stop the development containers before running. The runner never modifies them.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import ProxyHandler, build_opener
from uuid import uuid4

LABEL = "io.kip.test-run"
POSTGRES_SOURCE = "kip-postgres"
QDRANT_SOURCE = "kip-qdrant"

# Run this in a fresh Python process, before importing database/session or
# cached vector clients. Never print the application's configured secrets.
CONFIG_CHECK = """
import os
from pathlib import Path

from app.core.config import settings

checks = {
    "PostgreSQL host": settings.postgres_host == "127.0.0.1",
    "PostgreSQL port": settings.postgres_port == int(os.environ["KIP_POSTGRES_PORT"]),
    "Test environment": settings.environment == "test",
    "Isolated database": settings.postgres_db == os.environ["KIP_POSTGRES_DB"],
    "Test database owner": settings.postgres_user == os.environ["KIP_POSTGRES_USER"],
    "Isolated Qdrant origin": (
        str(settings.qdrant_url).rstrip("/") == os.environ["KIP_QDRANT_URL"]
    ),
    "Isolated vector collection": (
        settings.qdrant_collection_name == os.environ["KIP_QDRANT_COLLECTION_NAME"]
    ),
    "Temporary upload storage": (
        Path(settings.upload_storage_dir).resolve()
        == Path(os.environ["KIP_UPLOAD_STORAGE_DIR"]).resolve()
    ),
    "No configured OpenAI key": settings.openai_api_key is None,
}

for label, passed in checks.items():
    if not passed:
        raise SystemExit(f"Isolation guard failed: {label}")
    print(f"PASS: {label}")

if not settings.postgres_db.startswith("kip_test_"):
    raise SystemExit("Unexpected test database name.")
if not settings.qdrant_collection_name.startswith("kip_test_"):
    raise SystemExit("Unexpected test collection name.")
"""

SERVICE_CHECK = CONFIG_CHECK + """
import json
from secrets import token_hex
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, text

from app.database.models import (
    AuthSession, Chunk, Document, LoginAttemptBucket, UserAccount,
)
from app.database.session import SessionLocal, engine
from app.main import app
from app.security.http_policy import CSRF_HEADER
from app.security.passwords import hash_password
from app.vector_store.client import get_qdrant_client
from app.vector_store.service import ensure_collection

qdrant = get_qdrant_client()
try:
    with engine.connect() as connection:
        actual = connection.execute(
            text("SELECT current_database(), current_user")
        ).one()
        if tuple(actual) != (settings.postgres_db, "kip_test_runner"):
            raise SystemExit("Connected to an unexpected PostgreSQL database.")
        for model in (Document, Chunk, UserAccount, AuthSession, LoginAttemptBucket):
            count = connection.execute(
                select(func.count()).select_from(model)
            ).scalar_one()
            if count != 0:
                raise SystemExit("Test relational storage was not empty.")
    print("PASS: Dedicated PostgreSQL database and migrated empty tables")

    if qdrant.get_collections().collections:
        raise SystemExit("Disposable Qdrant instance was not empty.")
    ensure_collection(qdrant)
    count = qdrant.count(
        collection_name=settings.qdrant_collection_name,
        exact=True,
    ).count
    if count != 0:
        raise SystemExit("The isolated vector collection was not empty.")
    print("PASS: Dedicated Qdrant collection initialized with zero points")

    # Provision one disposable administrator only after verifying the actual
    # database and all storage/identity tables are empty. Never use a dev account.
    origin = "http://127.0.0.1:3000"
    os.environ["KIP_AUTH_HTTP_ALLOWED_ORIGINS"] = json.dumps([origin])
    os.environ["KIP_AUTH_HTTP_ALLOW_INSECURE_LOOPBACK"] = "true"
    user_id = uuid4()
    username = f"test-preflight-{user_id.hex}"
    password = token_hex(32)

    with SessionLocal() as db, db.begin():
        db.add(UserAccount(
            id=user_id,
            username=username,
            password_hash=hash_password(password),
            role="administrator",
            is_active=True,
            auth_version=1,
        ))
    try:
        with TestClient(app, base_url=origin) as client:
            live = client.get("/health")
            if live.status_code != 200 or live.json() != {"status": "ok"}:
                raise SystemExit("Application liveness preflight failed.")
            if client.get("/health/ready").status_code != 401:
                raise SystemExit("Anonymous readiness was not denied.")
            login = client.post(
                "/auth/login",
                json={"username": username, "password": password},
                headers={"Origin": origin},
            )
            if login.status_code != 200 or login.json().get("role") != "administrator":
                raise SystemExit("Test administrator authentication failed.")
            ready = client.get("/health/ready")
            if ready.status_code != 200:
                raise SystemExit("Authenticated readiness preflight failed.")
            body = ready.json()
            if body.get("status") != "ready" or body.get("dependencies") != {
                "postgres": "healthy",
                "qdrant": "healthy",
            }:
                raise SystemExit("Unexpected readiness dependency statuses.")
            csrf = client.cookies.get("kip_dev_csrf")
            if not csrf:
                raise SystemExit("Missing test session verification credential.")
            if client.post(
                "/auth/logout", headers={"Origin": origin, CSRF_HEADER: csrf}
            ).status_code != 204:
                raise SystemExit("Test administrator logout failed.")
            if client.get("/health/ready").status_code != 401:
                raise SystemExit("Logout did not protect readiness.")
        print("PASS: Minimal liveness and authenticated FastAPI readiness")
    finally:
        with SessionLocal() as db, db.begin():
            db.execute(delete(AuthSession).where(AuthSession.user_id == user_id))
            db.execute(delete(UserAccount).where(UserAccount.id == user_id))
            # The disposable admission table was verified empty above.
            db.execute(delete(LoginAttemptBucket))

finally:
    qdrant.close()
    get_qdrant_client.cache_clear()
    engine.dispose()
"""


def run_checked(args, *, label, cwd=None, env=None, capture=False, timeout=None):
    """Never include command arguments (which can contain test secrets) in errors."""
    result = subprocess.run(
        args,
        cwd=cwd,
        env=env,
        text=True,
        capture_output=capture,
        timeout=timeout,
        check=False,
    )
    if result.returncode:
        if capture and result.stderr:
            print(result.stderr.strip(), file=sys.stderr)
        raise RuntimeError(f"{label} failed (exit {result.returncode}).")
    return result.stdout.strip() if capture else None


def verify_development_stopped():
    """Do not provision tests while known development services are accessible."""
    for name in (POSTGRES_SOURCE, QDRANT_SOURCE):
        running = run_checked(
            ["docker", "inspect", "--format", "{{.State.Running}}", name],
            label=f"Check development container {name}",
            capture=True,
            timeout=15,
        )
        if running != "false":
            raise RuntimeError(
                f"{name} is still running. Stop development services first."
            )
    for port in (5432, 6333):
        try:
            connection = socket.create_connection(("127.0.0.1", port), timeout=1)
        except OSError:
            continue
        with connection:
            raise RuntimeError(f"Development port {port} is still accessible.")
    print("PASS: Known development services stopped; default ports closed",
          flush=True)


def image_id(container):
    value = run_checked(
        ["docker", "inspect", "--format", "{{.Image}}", container],
        label=f"Inspect local image for {container}",
        capture=True,
        timeout=15,
    )
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", value):
        raise RuntimeError(f"Unexpected image ID for {container}.")
    return value


def launch(name, image, container_port, run_id, *, variables=None):
    command = [
        "docker", "run", "--detach", "--pull=never",
        "--name", name, "--label", f"{LABEL}={run_id}",
        "--publish", f"127.0.0.1::{container_port}",
    ]
    for key, value in (variables or {}).items():
        command.extend(("--env", f"{key}={value}"))
    command.append(image)
    run_checked(command, label=f"Start {name}", capture=True, timeout=60)
    deadline = time.monotonic() + 15

    while time.monotonic() < deadline:
        raw = run_checked(
            [
                "docker", "inspect", "--format",
                "{{json .NetworkSettings.Ports}}", name,
            ],
            label=f"Inspect {name} port",
            capture=True,
            timeout=15,
        )

        try:
            mapping = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"Invalid Docker port mapping for {name}: {raw!r}"
            ) from exc

        if mapping is None:
            time.sleep(0.5)
            continue

        if not isinstance(mapping, dict):
            raise RuntimeError(f"Unexpected Docker mapping: {mapping!r}")

        bindings = mapping.get(f"{container_port}/tcp")

        if not bindings:
            time.sleep(0.5)
            continue

        if (
            not isinstance(bindings, list)
            or len(bindings) != 1
            or not isinstance(bindings[0], dict)
            or bindings[0].get("HostIp") != "127.0.0.1"
        ):
            raise RuntimeError(
                f"Refusing unsafe port binding for {name}: {bindings!r}"
            )

        value = bindings[0].get("HostPort", "")

        if not isinstance(value, str) or not value.isdecimal():
            raise RuntimeError(f"Invalid host port: {value!r}")

        port = int(value)

        if not 1024 <= port <= 65535 or port in (5432, 6333):
            raise RuntimeError(f"Unexpected test port: {port}")

        print(f"PASS: {name} bound to 127.0.0.1:{port}", flush=True)
        return port

    raise RuntimeError(f"Port mapping did not become ready for {name}.")


def wait_until_ready(postgres, qdrant, user, database, qdrant_url):
    deadline = time.monotonic() + 120
    next_report = 0
    opener = build_opener(ProxyHandler({}))

    while time.monotonic() < deadline:
        try:
            probe = subprocess.run(
                [
                    "docker", "exec", postgres, "pg_isready",
                    "-h", "127.0.0.1", "-U", user, "-d", database,
                ],
                text=True,
                capture_output=True,
                timeout=8,
                check=False,
            )
            postgres_ready = probe.returncode == 0
            postgres_detail = (probe.stdout or probe.stderr).strip()
        except subprocess.TimeoutExpired:
            postgres_ready = False
            postgres_detail = "PostgreSQL probe timed out"

        try:
            with opener.open(f"{qdrant_url}/collections", timeout=5) as response:
                body = json.load(response)
                qdrant_ready = (
                    response.status == 200
                    and isinstance(body, dict)
                    and isinstance(body.get("result"), dict)
                    and "collections" in body["result"]
                )
                qdrant_detail = f"HTTP {response.status}"
        except (OSError, ValueError) as exc:
            qdrant_ready = False
            qdrant_detail = f"{type(exc).__name__}: {exc}"

        if time.monotonic() >= next_report:
            print(f"PostgreSQL readiness: {postgres_detail}", flush=True)
            print(f"Qdrant readiness: {qdrant_detail}", flush=True)
            next_report = time.monotonic() + 10

        if postgres_ready and qdrant_ready:
            return

        time.sleep(1)

    for name in (postgres, qdrant):
        print(f"=== READINESS DIAGNOSTICS: {name} ===", flush=True)
        try:
            subprocess.run(
                ["docker", "inspect", "--format", "{{json .State}}", name],
                timeout=15,
                check=False,
            )
            subprocess.run(
                ["docker", "logs", "--tail", "25", name],
                timeout=15,
                check=False,
            )
        except subprocess.TimeoutExpired:
            print(f"Diagnostic command timed out for {name}", flush=True)

    raise RuntimeError("Disposable dependencies did not become ready.")


def cleanup(names, run_id):
    """Only remove containers bearing this exact run's ownership label."""
    errors = []
    for name in reversed(names):
        try:
            result = subprocess.run(
                [
                    "docker", "inspect", "--format",
                    '{{ index .Config.Labels "' + LABEL + '" }}', name,
                ],
                text=True,
                capture_output=True,
                timeout=15,
                check=False,
            )
            if result.returncode:
                if "no such" in result.stderr.lower():
                    continue
                raise RuntimeError(f"Could not inspect {name} for safe cleanup.")
            if result.stdout.strip() != run_id:
                raise RuntimeError(f"Refusing to remove unowned container {name}.")
            # -v removes anonymous volumes attached to this disposable container.
            run_checked(
                ["docker", "rm", "-f", "-v", name],
                label=f"Remove {name}",
                capture=True,
                timeout=60,
            )
            verify = subprocess.run(
                ["docker", "inspect", name],
                text=True,
                capture_output=True,
                timeout=15,
                check=False,
            )
            if verify.returncode == 0 or "no such" not in verify.stderr.lower():
                raise RuntimeError(f"Could not verify removal of {name}.")
            print(f"PASS: Removed {name}", flush=True)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            # Continue with other owned resources even if one cleanup fails.
            errors.append(str(exc))
    return errors


def child(root, env, args, label):
    run_checked(
        [sys.executable, *args],
        label=label,
        cwd=root,
        env=env,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--preflight", action="store_true")
    mode.add_argument("--regression", action="store_true")
    mode.add_argument("--system", action="store_true")
    mode.add_argument("--full-stack", action="store_true")
    args = parser.parse_args()
    root = Path.cwd()
    for relative in ("alembic.ini", "app/main.py", "tests/integration"):
        if not (root / relative).exists():
            parser.error("Run from the KIP repository root.")

    if args.full_stack:
        parser.error(
            "The legacy full-stack suite requires unauthenticated document "
            "access and is suspended until scoped permissions and browser "
            "authentication are integrated. Use --system for isolated security "
            "and handler-contract acceptance."
        )

    run_id = uuid4().hex[:16]
    postgres_name = f"kip-test-postgres-{run_id}"
    qdrant_name = f"kip-test-qdrant-{run_id}"
    database = f"kip_test_{run_id}"
    collection = f"kip_test_{run_id}"
    user = "kip_test_runner"
    password = uuid4().hex + uuid4().hex  # Disposable test-only credential.
    names = []
    exit_code = 0

    try:
        print("=== ISOLATED KIP BACKEND TEST ENVIRONMENT ===", flush=True)
        verify_development_stopped()
        postgres_image = image_id(POSTGRES_SOURCE)
        qdrant_image = image_id(QDRANT_SOURCE)

        with tempfile.TemporaryDirectory(prefix="kip-test-") as storage:
            names.append(postgres_name)
            postgres_port = launch(
                postgres_name,
                postgres_image,
                5432,
                run_id,
                variables={
                    "POSTGRES_USER": user,
                    "POSTGRES_PASSWORD": password,
                    "POSTGRES_DB": database,
                },
            )
            names.append(qdrant_name)
            qdrant_port = launch(qdrant_name, qdrant_image, 6333, run_id)
            qdrant_url = f"http://127.0.0.1:{qdrant_port}"

            print(f"Test database: {database} (port {postgres_port})", flush=True)
            print(f"Test collection: {collection} (port {qdrant_port})", flush=True)
            wait_until_ready(postgres_name, qdrant_name, user, database, qdrant_url)
            print("PASS: Disposable services reachable", flush=True)

            # The parent process / shell environment and .env are not changed.
            env = os.environ.copy()
            env["KIP_QDRANT_TIMEOUT_SECONDS"] = "60"
            env.pop("KIP_SYSTEM_TEST_RUN_ID", None)
            env.pop("KIP_FULL_STACK_RUN_ID", None)
            env.update({
                "KIP_ENVIRONMENT": "test",
                "KIP_POSTGRES_HOST": "127.0.0.1",
                "KIP_POSTGRES_PORT": str(postgres_port),
                "KIP_POSTGRES_DB": database,
                "KIP_POSTGRES_USER": user,
                "KIP_POSTGRES_PASSWORD": password,
                "KIP_QDRANT_URL": qdrant_url,
                "KIP_QDRANT_COLLECTION_NAME": collection,
                "KIP_UPLOAD_STORAGE_DIR": storage,
                "KIP_OPENAI_API_KEY": "",
                # Unless a particular test explicitly configures the runtime,
                # do not inherit local browser authentication settings.
                "KIP_AUTH_HTTP_ALLOWED_ORIGINS": "[]",
                "KIP_AUTH_HTTP_ALLOW_INSECURE_LOOPBACK": "false",
                "KIP_AUTH_SESSION_IDLE_SECONDS": "900",
                "KIP_AUTH_SESSION_ABSOLUTE_SECONDS": "28800",
                "KIP_AUTH_RATE_ACCOUNT_LIMIT": "5",
                "KIP_AUTH_RATE_ACCOUNT_WINDOW_SECONDS": "300",
                "KIP_AUTH_RATE_GLOBAL_LIMIT": "30",
                "KIP_AUTH_RATE_GLOBAL_WINDOW_SECONDS": "60",
                "HF_HUB_OFFLINE": "1",
                "TRANSFORMERS_OFFLINE": "1",
            })
            print("=== CONFIGURATION ISOLATION GUARDS ===", flush=True)
            child(root, env, ["-c", CONFIG_CHECK], "Isolation configuration")
            print("=== DATABASE MIGRATIONS ===", flush=True)
            child(root, env, ["-m", "alembic", "upgrade", "head"], "Migrations")
            print("=== APPLICATION PREFLIGHT ===", flush=True)
            child(root, env, ["-c", SERVICE_CHECK], "Application preflight")

            if args.regression:
                print("=== FULL BACKEND REGRESSION ===", flush=True)
                child(
                    root,
                    env,
                    ["-m", "pytest", "--ignore=tests/system"],
                    "Backend regression suite",
                )
                print("PASS: Backend regression", flush=True)
            elif args.system:
                print("=== OPT-IN BACKEND SYSTEM TESTS ===", flush=True)
                env["KIP_SYSTEM_TEST_RUN_ID"] = run_id
                child(
                    root,
                    env,
                    ["-m", "pytest", "tests/system", "-v"],
                    "Backend system integration suite",
                )
                print("PASS: Backend system integration", flush=True)
            else:
                print("PASS: Isolated preflight; no regression tests run.", flush=True)
    except KeyboardInterrupt:
        print("Test run interrupted.", file=sys.stderr, flush=True)
        exit_code = 130
    except subprocess.TimeoutExpired:
        print("ERROR: A test infrastructure operation timed out.", file=sys.stderr)
        exit_code = 1
    except (OSError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        exit_code = 1
    finally:
        print("=== DISPOSABLE RESOURCE CLEANUP ===", flush=True)
        errors = cleanup(names, run_id)
        for error in errors:
            print(f"CLEANUP ERROR: {error}", file=sys.stderr)
        if errors:
            exit_code = 1

    if not exit_code:
        print("PASS: Isolated backend run and container cleanup.", flush=True)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
