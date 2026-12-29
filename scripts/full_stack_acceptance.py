"""Test-only orchestration for the isolated KIP production browser suite.

Use scripts/run_isolated_backend_tests.py --full-stack rather than invoking
this module directly. No production app code or persistent settings change.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener

RUN_HEADER = "X-KIP-Full-Stack-Run-ID"
RUN_ENV = "KIP_FULL_STACK_RUN_ID"
WINDOWS = os.name == "nt"


def available_port(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return False
    except OSError:
        return True


def validate_frontend(root):
    frontend = root / "frontend"
    required = (
        "package.json",
        "next.config.ts",
        "playwright.full-stack.config.ts",
        "e2e/full-stack/document-to-answer.e2e.ts",
        "node_modules/next/dist/bin/next",
        "node_modules/@playwright/test/cli.js",
    )
    for relative in required:
        if not (frontend / relative).is_file():
            raise RuntimeError(f"Missing frontend prerequisite: {relative}")
    if shutil.which("node") is None:
        raise RuntimeError("Node.js is not available on PATH.")
    # Refuse commonly used development/acceptance application listeners.
    # The operator must also stop any application servers on custom ports.
    for port in (3000, 3001, 3101, 8000, 8001):
        if not available_port(port):
            raise RuntimeError(f"Stop the application server listening on port {port}.")
    if (frontend / ".next").is_symlink():
        raise RuntimeError("Refusing to move a symbolic-link build directory.")
    print("PASS: Full-stack frontend prerequisites and standard app ports", flush=True)


def distinct_ports():
    # Bind simultaneously to avoid selecting the same ephemeral port twice.
    # A run-identity check below detects another process winning the bind race.
    with socket.socket() as backend, socket.socket() as frontend:
        backend.bind(("127.0.0.1", 0))
        frontend.bind(("127.0.0.1", 0))
        return backend.getsockname()[1], frontend.getsockname()[1]


@contextmanager
def preserve_next_build(frontend, run_id):
    """Restore the pre-existing .next build instead of leaving a test origin."""
    output = frontend / ".next"
    backup = frontend / f".kip-full-stack-backup-{run_id}"
    generated = frontend / f".kip-full-stack-generated-{run_id}"
    if backup.exists() or generated.exists() or output.is_symlink():
        raise RuntimeError("Refusing to overwrite an existing build backup.")
    if output.exists():
        if not output.is_dir():
            raise RuntimeError("Unexpected existing .next path.")
        output.rename(backup)
    try:
        yield
    finally:
        # Move the test output away before restoring a previous build. If
        # restoration fails, leave the backup intact for manual recovery.
        try:
            if output.is_symlink():
                raise RuntimeError("Unexpected symbolic link at .next.")
            if output.exists():
                output.rename(generated)
            if backup.exists():
                backup.rename(output)
        except (OSError, RuntimeError) as exc:
            raise RuntimeError(
                f"Could not restore frontend build; inspect {backup} and {generated}."
            ) from exc
        if generated.exists():
            shutil.rmtree(generated)
        print(
            "PASS: Test build removed; previous .next restored if present",
            flush=True,
        )


def launch_process(args, *, cwd, env, stdout=None):
    options = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
        if WINDOWS
        else {"start_new_session": True}
    )
    return subprocess.Popen(
        args,
        cwd=cwd,
        env=env,
        stdout=stdout,
        stderr=subprocess.STDOUT if stdout is not None else None,
        **options,
    )


def stop_process(process):
    """Terminate only the process tree launched by this test run."""
    if process.poll() is not None:
        return
    if WINDOWS:
        result = subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            capture_output=True,
            timeout=30,
            check=False,
        )
        if result.returncode and process.poll() is None:
            process.terminate()
            process.wait(timeout=15)
            raise RuntimeError("Could not confirm complete test process-tree cleanup.")
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    process.wait(timeout=15)


def run_command(args, *, cwd, env, label, timeout):
    process = launch_process(args, cwd=cwd, env=env)
    try:
        if process.wait(timeout=timeout) != 0:
            raise RuntimeError(f"{label} failed (exit {process.returncode}).")
    finally:
        stop_process(process)


@contextmanager
def service(args, *, cwd, env, log, label):
    with log.open("wb") as stream:
        process = launch_process(args, cwd=cwd, env=env, stdout=stream)
    try:
        yield process
    except (RuntimeError, OSError, subprocess.TimeoutExpired):
        print(f"=== {label.upper()} LOG (last 25 lines) ===", file=sys.stderr)
        tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-25:]
        password = env.get("KIP_POSTGRES_PASSWORD")
        for line in tail:
            print(
                line.replace(password, "[redacted]") if password else line,
                file=sys.stderr,
            )
        raise
    finally:
        stop_process(process)
        print(f"PASS: Stopped {label}", flush=True)


def wait_for_ready(url, run_id, process, label):
    opener = build_opener(ProxyHandler({}))
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"{label} stopped before becoming ready.")
        try:
            with opener.open(url, timeout=5) as response:
                if response.headers.get(RUN_HEADER) != run_id:
                    raise RuntimeError(f"{label} returned an unexpected run identity.")
                body = json.load(response)
                if (
                    response.status == 200
                    and body.get("status") == "ready"
                    and body.get("environment") == "test"
                    and body.get("dependencies") == {
                        "postgres": "healthy",
                        "qdrant": "healthy",
                    }
                ):
                    print(f"PASS: {label} readiness and run identity", flush=True)
                    return
        except (OSError, ValueError):
            pass
        time.sleep(0.5)
    raise RuntimeError(f"{label} did not become ready.")


def frontend_environment(run_id, backend_origin, frontend_origin):
    # Do not forward the runner's database credentials or inherited KIP/OpenAI
    # settings to Node. Next needs only the isolated gateway origin and test ID.
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith(("KIP_", "OPENAI_", "NEXT_PUBLIC_"))
    }
    env.update({
        RUN_ENV: run_id,
        "KIP_API_BASE_URL": backend_origin,
        "KIP_FULL_STACK_FRONTEND_ORIGIN": frontend_origin,
        "NEXT_TELEMETRY_DISABLED": "1",
    })
    return env


def run_full_stack(root, backend_env, run_id):
    """Called only after the backend runner's migrations and empty-store checks."""
    frontend = root / "frontend"
    validate_frontend(root)
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("Node.js is unavailable.")
    backend_port, frontend_port = distinct_ports()
    backend_origin = f"http://127.0.0.1:{backend_port}"
    frontend_origin = f"http://127.0.0.1:{frontend_port}"
    browser_env = frontend_environment(run_id, backend_origin, frontend_origin)
    next_cli = str(frontend / "node_modules/next/dist/bin/next")
    playwright_cli = str(frontend / "node_modules/@playwright/test/cli.js")

    with tempfile.TemporaryDirectory(prefix="kip-full-stack-") as control:
        control_dir = Path(control)
        server_env = {
            **backend_env,
            RUN_ENV: run_id,
            "KIP_FULL_STACK_CONTROL_DIR": control,
            "KIP_FULL_STACK_BACKEND_PORT": str(backend_port),
            "OPENAI_API_KEY": "",
        }
        with preserve_next_build(frontend, run_id):
            print("=== ISOLATED FRONTEND PRODUCTION BUILD ===", flush=True)
            run_command(
                [node, next_cli, "build"],
                cwd=frontend,
                env=browser_env,
                label="Isolated production build",
                timeout=300,
            )
            print("=== LIVE FASTAPI AND NEXT.JS ===", flush=True)
            with service(
                [sys.executable, "-m", "scripts.full_stack_acceptance", "--serve"],
                cwd=root,
                env=server_env,
                log=control_dir / "backend.log",
                label="FastAPI test server",
            ) as backend:
                wait_for_ready(
                    backend_origin + "/health/ready", run_id, backend, "FastAPI"
                )
                with service(
                    [
                        node, next_cli, "start",
                        "--hostname", "127.0.0.1", "--port", str(frontend_port),
                    ],
                    cwd=frontend,
                    env=browser_env,
                    log=control_dir / "frontend.log",
                    label="Next.js test server",
                ) as web:
                    wait_for_ready(
                        frontend_origin + "/api/kip/health/ready",
                        run_id, web, "Production gateway",
                    )
                    print("=== REAL BROWSER FULL-STACK ACCEPTANCE ===", flush=True)
                    run_command(
                        [
                            node, playwright_cli, "test",
                            "--config=playwright.full-stack.config.ts",
                        ],
                        cwd=frontend,
                        env=browser_env,
                        label="Full-stack browser suite",
                        timeout=420,
                    )
                # Stop web first; run postflight after both servers stop.
            print("=== DOCUMENT, VECTOR AND PROVIDER INTEGRITY ===", flush=True)
            run_command(
                [sys.executable, "-m", "scripts.full_stack_acceptance", "--verify"],
                cwd=root,
                env=server_env,
                label="Full-stack storage verification",
                timeout=60,
            )


def checked_test_settings():
    """Fail before importing the database or application in a child process."""
    from app.core.config import settings

    run_id = os.environ.get(RUN_ENV, "")
    if re.fullmatch(r"[0-9a-f]{16}", run_id) is None:
        raise RuntimeError("Use the isolated backend runner with --full-stack.")
    target = f"kip_test_{run_id}"
    qdrant_origin = urlsplit(str(settings.qdrant_url))
    temp_root = Path(tempfile.gettempdir()).resolve()
    storage = Path(settings.upload_storage_dir).resolve()
    control = Path(os.environ.get("KIP_FULL_STACK_CONTROL_DIR", "")).resolve()
    checks = {
        "environment": settings.environment == "test",
        "database": settings.postgres_db == target,
        "database address": (
            settings.postgres_host == "127.0.0.1"
            and settings.postgres_port != 5432
            and settings.postgres_port == int(os.environ.get("KIP_POSTGRES_PORT", "0"))
            and settings.postgres_user == "kip_test_runner"
        ),
        "collection": settings.qdrant_collection_name == target,
        "Qdrant origin": (
            qdrant_origin.scheme == "http"
            and qdrant_origin.hostname == "127.0.0.1"
            and qdrant_origin.port not in (None, 6333)
            and qdrant_origin.username is None
            and qdrant_origin.password is None
            and qdrant_origin.path in ("", "/")
            and not qdrant_origin.query
            and not qdrant_origin.fragment
            and str(settings.qdrant_url).rstrip("/") == os.environ.get("KIP_QDRANT_URL")
        ),
        "upload storage": (
            storage.is_dir()
            and storage.parent == temp_root
            and storage.name.startswith("kip-test-")
        ),
        "control directory": (
            control.is_dir()
            and control.parent == temp_root
            and control.name.startswith("kip-full-stack-")
        ),
        "external generation disabled": settings.openai_api_key is None,
        "offline embedding models": (
            os.environ.get("HF_HUB_OFFLINE") == "1"
            and os.environ.get("TRANSFORMERS_OFFLINE") == "1"
        ),
    }
    for name, passed in checks.items():
        if not passed:
            raise RuntimeError(f"Full-stack isolation guard failed: {name}")
    return settings, run_id, storage, control


def verify_database_identity(settings, *, empty):
    from sqlalchemy import func, select, text

    from app.database.models import Chunk, Document
    from app.database.session import SessionLocal
    from app.vector_store.client import get_qdrant_client

    with SessionLocal() as session:
        actual = session.execute(text("SELECT current_database()")).scalar_one()
        if actual != settings.postgres_db:
            raise RuntimeError("Unexpected physical database.")
        if empty:
            for model in (Document, Chunk):
                if session.scalar(select(func.count()).select_from(model)) != 0:
                    raise RuntimeError("Full-stack relational storage was not empty.")
    qdrant = get_qdrant_client()
    names = {item.name for item in qdrant.get_collections().collections}
    if names != {settings.qdrant_collection_name}:
        raise RuntimeError("Unexpected Qdrant collection ownership.")
    if empty and qdrant.count(
        collection_name=settings.qdrant_collection_name, exact=True
    ).count != 0:
        raise RuntimeError("Full-stack vector storage was not empty.")


def serve():
    settings, run_id, storage, control = checked_test_settings()
    if any(storage.iterdir()):
        raise RuntimeError("Full-stack upload storage must start empty.")
    verify_database_identity(settings, empty=True)

    import uvicorn
    from fastapi import Request

    from app.generation import dependencies
    from app.generation.schemas import GenerationRequest
    from app.main import app
    from tests.system.test_document_to_answer import (
        DISTRACTOR_SENTENCE,
        PRIMARY_SENTENCE,
        QUESTION,
        EvidenceBoundProvider,
    )

    class AuditedProvider(EvidenceBoundProvider):
        async def generate(self, request: GenerationRequest):
            texts = "\n".join(item.text for item in request.evidence)
            record = {
                "question_matches": request.question == QUESTION,
                "primary": PRIMARY_SENTENCE in texts,
                "distractor": DISTRACTOR_SENTENCE in texts,
            }
            with (control / "provider-audit.jsonl").open("a", encoding="utf-8") as log:
                log.write(json.dumps(record) + "\n")
            return await super().generate(request)

    provider = AuditedProvider()
    def provider_factory(_config):
        return provider

    dependencies.create_generation_provider = provider_factory
    if app.dependency_overrides:
        raise RuntimeError("Unexpected production dependency overrides.")

    @app.middleware("http")
    async def mark_test_response(request: Request, call_next):
        response = await call_next(request)
        response.headers[RUN_HEADER] = run_id
        return response

    port = int(os.environ["KIP_FULL_STACK_BACKEND_PORT"])
    if not 1024 <= port <= 65535:
        raise RuntimeError("Invalid test backend port.")
    uvicorn.run(app, host="127.0.0.1", port=port, workers=1, access_log=False)


def verify():
    if not __debug__:
        raise RuntimeError("Storage verification requires Python assertions.")
    settings, _, storage, control = checked_test_settings()
    verify_database_identity(settings, empty=False)

    from app.database.session import engine
    from app.vector_store.client import get_qdrant_client
    from tests.system.test_document_to_answer import (
        DISTRACTOR_FILENAME,
        DISTRACTOR_SENTENCE,
        PRIMARY_FILENAME,
        PRIMARY_SENTENCE,
        _relational_snapshot,
        _vector_snapshot,
    )

    qdrant = get_qdrant_client()
    try:
        documents, chunks = _relational_snapshot()
        points = _vector_snapshot(qdrant)
        expected = {
            PRIMARY_FILENAME: PRIMARY_SENTENCE,
            DISTRACTOR_FILENAME: DISTRACTOR_SENTENCE,
        }
        assert len(documents) == 2
        assert {doc.filename for doc in documents.values()} == set(expected)
        assert chunks and set(points) == {str(chunk_id) for chunk_id in chunks}
        for document in documents.values():
            assert document.status == document.indexing_status == "completed"
            path = Path(document.storage_path).resolve()
            assert path.is_relative_to(storage) and path.is_file()
            assert expected[document.filename] in path.read_text(encoding="utf-8")
            related = [
                chunk for chunk in chunks.values() if chunk.document_id == document.id
            ]
            assert related
            assert any(
                expected[document.filename] in chunk.content for chunk in related
            )
            for chunk in related:
                payload = points[str(chunk.id)]
                assert payload is not None
                assert payload["document_id"] == str(document.id)
                assert payload["chunk_id"] == str(chunk.id)
                assert payload["filename"] == document.filename
                assert payload["content"] == chunk.content
        assert {chunk.document_id for chunk in chunks.values()} == set(documents)
        print(
            "PASS: Two synthetic uploads, no duplicate document or vector",
            flush=True,
        )
        print(
            "PASS: Consistent stored files, relational chunks and vector payloads",
            flush=True,
        )

        rows = [
            json.loads(line)
            for line in (control / "provider-audit.jsonl").read_text(
                encoding="utf-8"
            ).splitlines()
        ]
        assert len(rows) == 3, "Expected exactly three generation invocations."
        assert all(row["question_matches"] is True for row in rows)
        assert rows[0]["primary"] is True  # Unrestricted search.
        assert rows[1] == {
            "question_matches": True, "primary": True, "distractor": False,
        }
        assert rows[2] == {
            "question_matches": True, "primary": False, "distractor": True,
        }
        print(
            "PASS: Real retrieved evidence stays within both selected scopes",
            flush=True,
        )
    finally:
        qdrant.close()
        get_qdrant_client.cache_clear()
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--serve", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.serve:
        serve()
    else:
        verify()


if __name__ == "__main__":
    main()
