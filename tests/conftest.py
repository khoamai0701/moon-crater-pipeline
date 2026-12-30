"""Fixtures shared by the tests."""
import os
from pathlib import Path

import psycopg
import pytest

ROOT = Path(__file__).resolve().parent.parent
SERVER = "postgresql://crater:crater@127.0.0.1:5433"


@pytest.fixture
def database():
    """An empty copy of the schema, dropped when the test ends."""
    name = f"kill_test_{os.getpid()}"
    try:
        admin = psycopg.connect(f"{SERVER}/crater", autocommit=True, connect_timeout=3)
    except psycopg.OperationalError:
        if os.environ.get("CI"):
            pytest.fail("Postgres isn't reachable in CI: check postgres service in tests.yml")
        else:
            pytest.skip("Postgres isn't running: docker compose up -d --wait")
    with admin:
        admin.execute(f"CREATE DATABASE {name}")
        try:
            url = f"{SERVER}/{name}"
            with psycopg.connect(url, autocommit=True) as conn:
                for sql_file in ("schema.sql", "002_add_offsets.sql", "003_add_model_id.sql", "004_queue_indexes.sql"):
                    conn.execute((ROOT / "db" / sql_file).read_text())
            yield url
        finally:
            admin.execute(f"DROP DATABASE {name} WITH (FORCE)")
