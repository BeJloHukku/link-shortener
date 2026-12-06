import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import (
    inspect,
    text,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"

TABLE_COLUMNS = {
    "users": [
        ("user_id", "BIGINT", False),
        ("login", "VARCHAR(80)", False),
        ("password_hash", "TEXT", False),
        ("created_at", "TIMESTAMP WITH TIME ZONE", False),
    ],
    "sessions": [
        ("token_hash", "BYTEA", False),
        ("user_id", "BIGINT", False),
        ("created_at", "TIMESTAMP WITH TIME ZONE", True),
        ("expires_at", "TIMESTAMP WITH TIME ZONE", True),
    ],
    "links": [
        ("link_id", "BIGINT", False),
        ("owner_id", "BIGINT", False),
        ("code", "VARCHAR(64)", False),
        ("created_at", "TIMESTAMP WITH TIME ZONE", False),
        ("deleted_at", "TIMESTAMP WITH TIME ZONE", True),
    ],
    "link_versions": [
        ("version_id", "BIGINT", False),
        ("link_id", "BIGINT", False),
        ("version_no", "INTEGER", False),
        ("target_url", "TEXT", False),
        ("click_count", "BIGINT", False),
        ("created_at", "TIMESTAMP WITH TIME ZONE", False),
    ],
    "click_events": [
        ("event_id", "UUID", False),
        ("version_id", "BIGINT", False),
        ("occurred_at", "TIMESTAMP WITH TIME ZONE", False),
    ],
}

FOREIGN_KEYS = {
    "users": [],
    "sessions": [(["user_id"], "users", ["user_id"])],
    "links": [(["owner_id"], "users", ["user_id"])],
    "link_versions": [(["link_id"], "links", ["link_id"])],
    "click_events": [(["version_id"], "link_versions", ["version_id"])],
}

INSERT_USER = "INSERT INTO users (login, password_hash, created_at) VALUES ('alice', 'x', now())"
INSERT_LINK = "INSERT INTO links (owner_id, code, created_at) VALUES (1, 'sample', now())"
INSERT_VERSION = (
    "INSERT INTO link_versions (link_id, version_no, target_url, created_at) "
    "VALUES (1, :version, 'https://example.com', now())"
)
INSERT_EVENT = (
    "INSERT INTO click_events (event_id, version_id, occurred_at) "
    "VALUES ('083101f1-8c4e-4e56-a14f-7057ca8bb866', 1, now())"
)


def assert_schema(connection):
    inspector = inspect(connection)
    assert set(inspector.get_table_names()) == {*TABLE_COLUMNS, "alembic_version"}
    for table, expected_columns in TABLE_COLUMNS.items():
        columns = inspector.get_columns(table)
        actual_columns = [
            (column["name"], column["type"].compile(dialect=connection.dialect), column["nullable"])
            for column in columns
        ]
        assert actual_columns == expected_columns, table
        assert inspector.get_pk_constraint(table)["constrained_columns"] == [
            expected_columns[0][0]
        ], table
        assert [
            (key["constrained_columns"], key["referred_table"], key["referred_columns"])
            for key in inspector.get_foreign_keys(table)
        ] == FOREIGN_KEYS[table], table


async def assert_constraints(url):
    engine = create_async_engine(url)
    try:
        async with engine.begin() as connection:
            await connection.run_sync(assert_schema)
            await connection.execute(text(INSERT_USER))
            await connection.execute(
                text("INSERT INTO sessions (token_hash, user_id) VALUES (decode('aa', 'hex'), 1)")
            )
            await connection.execute(text(INSERT_LINK))
            await connection.execute(text(INSERT_VERSION), {"version": 1})
            await connection.execute(text(INSERT_EVENT))
            assert await connection.scalar(text("SELECT click_count FROM link_versions")) == 0

            for statement, values, sqlstate in (
                (INSERT_USER, {}, "23505"),
                (INSERT_LINK, {}, "23505"),
                (INSERT_VERSION, {"version": 1}, "23505"),
                (INSERT_EVENT, {}, "23505"),
                (INSERT_VERSION, {"version": 0}, "23514"),
                ("UPDATE link_versions SET click_count = -1", {}, "23514"),
                ("UPDATE links SET owner_id = -1", {}, "23503"),
            ):
                with pytest.raises(IntegrityError) as error:
                    async with connection.begin_nested():
                        await connection.execute(text(statement), values)
                assert error.value.orig.sqlstate == sqlstate
    finally:
        await engine.dispose()


async def get_table_names(url):
    engine = create_async_engine(url)
    try:
        async with engine.connect() as connection:
            return await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))
    finally:
        await engine.dispose()


@pytest.mark.docker
def test_migration_round_trip(postgres_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", postgres_url)
    config = Config(ALEMBIC_INI)
    assert asyncio.run(get_table_names(postgres_url)) == set()

    command.upgrade(config, "head")
    command.upgrade(config, "head")
    command.check(config)
    asyncio.run(assert_constraints(postgres_url))

    command.downgrade(config, "base")
    assert asyncio.run(get_table_names(postgres_url)) == {"alembic_version"}

    command.upgrade(config, "head")
    asyncio.run(assert_constraints(postgres_url))


def test_alembic_cli_without_pythonpath():
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env["DATABASE_URL"] = "postgresql://localhost/shortener"

    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        cwd=ALEMBIC_INI.parent,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )

    assert "CREATE TABLE link_versions" in result.stdout
