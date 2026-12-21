import pytest
from sqlalchemy import text

from src.config import DATABASE_URL
from src.db import get_engine

pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="no DATABASE_URL - integration test skipped")


def test_schemas_exist():
    with get_engine().connect() as conn:
        found = {r[0] for r in conn.execute(
            text("SELECT schema_name FROM information_schema.schemata"))}
    assert {"raw", "clean", "features"} <= found