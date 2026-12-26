import os
from pathlib import Path
from typing import Any, LiteralString, cast
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import DictRow, dict_row

from services.shared.tenancy import (
    TenantRepository,
    hash_api_key,
    hash_password,
)
from services.worker.common import EventRepository

TEST_DATABASE_URL = os.getenv("TENANT_TEST_DATABASE_URL")
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def migrated_tenant_database():
    database_url = TEST_DATABASE_URL
    if database_url is None:
        pytest.skip("TENANT_TEST_DATABASE_URL is not configured")

    schema_name = f"tenant_test_{uuid4().hex}"
    with psycopg.connect(database_url, autocommit=True) as admin_conn:
        database_row = admin_conn.execute("SELECT current_database()").fetchone()
        assert database_row is not None
        database_name = database_row[0]
        if not database_name.startswith("eventops_test"):
            pytest.fail(
                "Tenant integration tests require a dedicated eventops_test database"
            )
        admin_conn.execute(
            sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name))
        )

    def connect() -> psycopg.Connection[DictRow]:
        return cast(
            psycopg.Connection[DictRow],
            psycopg.connect(
                database_url,
                options=f"-c search_path={schema_name}",
                row_factory=cast(Any, dict_row),
            ),
        )

    try:
        with connect() as conn:
            conn.execute(
                sql.SQL(
                    cast(LiteralString, (ROOT / "database/schema.sql").read_text())
                ),
                prepare=False,
            )
        with connect() as conn:
            conn.execute(
                "CREATE UNIQUE INDEX events_raw_event_id_uniq ON events_raw (event_id)"
            )
            conn.execute(
                """
                INSERT INTO events_raw (event_id, event_type, payload, created_at)
                VALUES ('legacy-event', 'legacy.created', '{}'::jsonb, NOW())
                """
            )
        with connect() as conn:
            conn.execute(
                sql.SQL(
                    cast(
                        LiteralString,
                        (ROOT / "database/migrations/001_tenant_model.sql").read_text(),
                    )
                ),
                prepare=False,
            )
        yield connect
    finally:
        with psycopg.connect(database_url) as cleanup_conn:
            cleanup_conn.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema_name))
            )


def test_migration_backfills_legacy_events_and_scopes_tenant_data(
    migrated_tenant_database,
):
    connect = migrated_tenant_database
    with connect() as conn:
        legacy = conn.execute(
            """
            SELECT event.organization_id, organization.status
            FROM events_raw AS event
            JOIN organizations AS organization
              ON organization.id = event.organization_id
            WHERE event.event_id = 'legacy-event'
            """
        ).fetchone()
        assert legacy is not None
        assert legacy["status"] == "suspended"

        organization_a_row = conn.execute(
            """
            INSERT INTO organizations (slug, name)
            VALUES ('tenant-a', 'Tenant A')
            RETURNING id
            """
        ).fetchone()
        organization_b_row = conn.execute(
            """
            INSERT INTO organizations (slug, name)
            VALUES ('tenant-b', 'Tenant B')
            RETURNING id
            """
        ).fetchone()
        assert organization_a_row is not None
        assert organization_b_row is not None
        organization_a = organization_a_row["id"]
        organization_b = organization_b_row["id"]

    repository = EventRepository(connect)
    tenant_repository = TenantRepository(connect)
    try:
        event = {
            "event_type": "order.created",
            "payload": {"order_id": "tenant-specific"},
            "created_at": "2026-12-22T00:00:00+00:00",
        }
        assert repository.insert_event(
            str(organization_a), "shared-event-id", **event
        )
        assert repository.insert_event(
            str(organization_b), "shared-event-id", **event
        )
        assert not repository.insert_event(
            str(organization_a), "shared-event-id", **event
        )
        with connect() as conn:
            conn.execute(
                sql.SQL(
                    cast(
                        LiteralString,
                        (ROOT / "database/migrations/001_tenant_model.sql").read_text(),
                    )
                ),
                prepare=False,
            )
        tenant_event = tenant_repository.get_event(
            organization_a, "shared-event-id"
        )
        assert tenant_event is not None
        assert tenant_event["payload"]["order_id"] == "tenant-specific"
        assert tenant_repository.get_event(organization_a, "legacy-event") is None
    finally:
        repository.reset_connection()


def test_scoped_api_keys_and_local_passwords_are_authenticated(
    migrated_tenant_database,
):
    connect = migrated_tenant_database
    repository = TenantRepository(connect)
    organization_id = uuid4()
    password = "correct horse battery staple"
    password_hash = hash_password(password)

    with connect() as conn:
        conn.execute(
            """
            INSERT INTO organizations (id, slug, name)
            VALUES (%s, 'auth-tenant', 'Auth Tenant')
            """,
            (organization_id,),
        )

    user_id = repository.add_member(
        organization_id,
        "Admin@Example.com",
        "admin",
        password_hash,
    )
    token, key_id = repository.create_api_key(
        organization_id,
        "integration key",
        created_by_user_id=user_id,
    )

    authenticated_key = repository.authenticate_api_key(token)
    assert authenticated_key is not None
    assert authenticated_key.organization_id == organization_id
    assert authenticated_key.api_key_id == key_id
    assert authenticated_key.scopes == frozenset({"events:write"})
    assert repository.authenticate_api_key(token + "tampered") is None
    legacy_key = "legacy-single-tenant-key-for-import-testing-32-bytes"
    imported_key, imported_key_id = repository.create_api_key(
        organization_id,
        "imported legacy key",
        token=legacy_key,
    )
    assert imported_key == legacy_key
    imported_context = repository.authenticate_api_key(imported_key)
    assert imported_context is not None
    assert imported_context.organization_id == organization_id
    assert imported_context.api_key_id == imported_key_id

    authenticated_user = repository.authenticate_user(
        "admin@example.com",
        password,
    )
    assert authenticated_user is not None
    assert authenticated_user.user_id == user_id
    assert repository.authenticate_user("admin@example.com", "wrong password") is None

    with connect() as conn:
        stored_key_row = conn.execute(
            "SELECT key_hash FROM organization_api_keys WHERE id = %s",
            (key_id,),
        ).fetchone()
        stored_password_row = conn.execute(
            "SELECT password_hash FROM users WHERE id = %s",
            (user_id,),
        ).fetchone()
        assert stored_key_row is not None
        assert stored_password_row is not None
        stored_key = stored_key_row["key_hash"]
        stored_password = stored_password_row["password_hash"]
    assert stored_key == hash_api_key(token)
    assert token.encode("utf-8") not in stored_key
    assert password not in stored_password
    assert repository.revoke_api_key(organization_id, key_id)
    assert repository.authenticate_api_key(token) is None
