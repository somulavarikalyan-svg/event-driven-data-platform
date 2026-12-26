"""Create the first organization, admin user, and ingestion API key."""
import getpass
import os
import re
import sys

import psycopg

from services.shared.tenancy import (
    generate_api_key,
    hash_api_key,
    hash_password,
)
from services.worker.common import PostgresConnectionFactory


def main() -> None:
    organization_name = input("Organization name: ").strip()
    organization_slug = input("Organization slug: ").strip().lower()
    admin_email = input("Admin email: ").strip().lower()
    admin_password = getpass.getpass("Admin password (12+ characters): ")
    password_confirmation = getpass.getpass("Confirm admin password: ")

    if not organization_name:
        raise ValueError("Organization name is required")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", organization_slug):
        raise ValueError("Organization slug must contain lowercase letters, digits, or hyphens")
    if "@" not in admin_email or any(character.isspace() for character in admin_email):
        raise ValueError("A valid admin email address is required")
    if admin_password != password_confirmation:
        raise ValueError("Passwords do not match")
    password_hash = hash_password(admin_password)

    legacy_api_key = getpass.getpass(
        "Existing global API_KEY to import for this organization "
        "(leave blank to generate a new key): "
    )
    token = legacy_api_key or generate_api_key()
    key_hash = hash_api_key(token)
    key_name = "Imported legacy API key" if legacy_api_key else "Initial ingestion key"

    connection_factory = PostgresConnectionFactory(
        os.getenv("POSTGRES_HOST", "localhost"),
        os.getenv("POSTGRES_PORT", "5432"),
        os.getenv("POSTGRES_DB", "postgres"),
        os.getenv("POSTGRES_USER", "postgres"),
        os.getenv("POSTGRES_PASSWORD", "postgres"),
    )
    try:
        with connection_factory.connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO organizations (slug, name)
                    VALUES (%s, %s)
                    RETURNING id
                    """,
                    (organization_slug, organization_name),
                )
                organization_row = cur.fetchone()
                if organization_row is None:
                    raise RuntimeError("Organization creation returned no row")
                organization_id = organization_row["id"]
                cur.execute(
                    """
                    INSERT INTO users (email, password_hash)
                    VALUES (%s, %s)
                    RETURNING id
                    """,
                    (admin_email, password_hash),
                )
                user_row = cur.fetchone()
                if user_row is None:
                    raise RuntimeError("User creation returned no row")
                user_id = user_row["id"]
                cur.execute(
                    """
                    INSERT INTO organization_memberships
                        (organization_id, user_id, role)
                    VALUES (%s, %s, 'admin')
                    """,
                    (organization_id, user_id),
                )
                cur.execute(
                    """
                    INSERT INTO organization_api_keys
                        (organization_id, key_hash, name, created_by_user_id)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (organization_id, key_hash, key_name, user_id),
                )
    except psycopg.Error as error:
        print(
            f"Bootstrap failed ({type(error).__name__}); no credentials were logged.",
            file=sys.stderr,
        )
        raise SystemExit(1) from error

    print(f"Organization ID: {organization_id}")
    if legacy_api_key:
        print("Legacy API key imported as an organization-scoped key.")
    else:
        print(f"Save this ingestion API key now; it will not be shown again:\n{token}")


if __name__ == "__main__":
    main()
