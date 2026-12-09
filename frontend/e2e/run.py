"""Run Playwright against a disposable local PostgreSQL database."""

import os
import secrets
import signal
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import psycopg
from dotenv import load_dotenv
from psycopg import sql

FRONTEND = Path(__file__).resolve().parents[1]
BACKEND = FRONTEND.parent / "backend"


def main():
    load_dotenv(BACKEND / ".env")
    source = os.environ.get("E2E_DATABASE_URL") or os.environ.get("DATABASE_URL", "")
    postgres = urlsplit(source)
    if (
        postgres.scheme not in {"postgresql", "postgres"}
        or postgres.hostname not in {"localhost", "127.0.0.1", "::1"}
        or postgres.query
        or postgres.fragment
    ):
        raise SystemExit(
            "Set DATABASE_URL or E2E_DATABASE_URL to a local PostgreSQL URL."
        )

    database = "bookengine_e2e_" + uuid4().hex
    environment = {
        **os.environ,
        "DATABASE_URL": postgres._replace(path="/" + database).geturl(),
        "BOOKENGINE_E2E_DATABASE": database,
        "BOOKENGINE_E2E_PYTHON": sys.executable,
        "BOOKENGINE_API_PORT": "8019",
        "DJANGO_SETTINGS_MODULE": "config.e2e_settings",
        "SECRET_KEY": secrets.token_urlsafe(40),
        "DEBUG": "true",
        "ENABLE_LAB": "true",
        "DEMO_PASSWORD": "Douala-Tests-" + secrets.token_urlsafe(18),
        "EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend",
    }

    def interrupt(_signum, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    with psycopg.connect(
        postgres._replace(path="/postgres").geturl(), autocommit=True
    ) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
        try:
            manage = [sys.executable, str(BACKEND / "manage.py")]
            subprocess.run(
                [*manage, "migrate", "--noinput", "--verbosity", "0"],
                cwd=BACKEND,
                env=environment,
                check=True,
            )
            subprocess.run(
                [*manage, "seed_demo"], cwd=BACKEND, env=environment, check=True
            )
            return subprocess.run(
                ["node", "node_modules/@playwright/test/cli.js", "test", *sys.argv[1:]],
                cwd=FRONTEND,
                env=environment,
                check=False,
            ).returncode
        finally:
            admin.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(
                    sql.Identifier(database)
                )
            )


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
