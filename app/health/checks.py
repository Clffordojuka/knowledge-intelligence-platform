
from sqlalchemy import text

from app.core.config import settings
from app.database.session import engine


def check_postgres_connection() -> bool:
    """Verify PostgreSQL connectivity with a bounded read-only query."""

    with engine.connect() as connection:
        with connection.begin():
            connection.execute(
                text("SELECT set_config('statement_timeout', :timeout, true)"),
                {
                    "timeout": (
                        f"{settings.postgres_health_check_timeout_ms}ms"
                    )
                },
            )
            connection.execute(text("SELECT 1"))

    return True