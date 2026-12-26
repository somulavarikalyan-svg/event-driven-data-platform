"""Tenant authentication and authorization primitives."""
import base64
import hashlib
import hmac
import json
import re
import secrets
from dataclasses import dataclass
from datetime import datetime
from typing import Callable
from uuid import UUID, uuid4

import psycopg
from psycopg.rows import DictRow

PASSWORD_SCRYPT_N = 2**14
PASSWORD_SCRYPT_R = 8
PASSWORD_SCRYPT_P = 1
PASSWORD_HASH_BYTES = 64

ROLE_PERMISSIONS = {
    "admin": frozenset(
        {
            "events:read",
            "events:write",
            "members:manage",
            "keys:manage",
            "organization:manage",
        }
    ),
    "operator": frozenset({"events:read", "events:write"}),
    "viewer": frozenset({"events:read"}),
}


@dataclass(frozen=True)
class OrganizationContext:
    organization_id: UUID
    api_key_id: UUID
    scopes: frozenset[str]


@dataclass(frozen=True)
class UserContext:
    user_id: UUID
    email: str


def generate_api_key() -> str:
    return f"eop_{secrets.token_urlsafe(32)}"


def hash_api_key(token: str) -> bytes:
    if not isinstance(token, str) or len(token.encode("utf-8")) < 32:
        raise ValueError("API keys must contain at least 32 bytes")
    return hashlib.sha256(token.encode("utf-8")).digest()


class TenantRepository:
    def __init__(
        self,
        connection_factory: Callable[[], psycopg.Connection[DictRow]],
    ):
        self._connection_factory = connection_factory

    def authenticate_api_key(self, token: str) -> OrganizationContext | None:
        if not isinstance(token, str) or len(token) > 512:
            return None
        try:
            presented_hash = hash_api_key(token)
        except ValueError:
            return None

        with self._connection_factory() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT api_key.id, api_key.key_hash,
                           api_key.organization_id, api_key.scopes
                    FROM organization_api_keys AS api_key
                    JOIN organizations AS organization
                      ON organization.id = api_key.organization_id
                    WHERE api_key.key_hash = %s
                      AND api_key.revoked_at IS NULL
                      AND (api_key.expires_at IS NULL OR api_key.expires_at > NOW())
                      AND organization.status = 'active'
                    """,
                    (presented_hash,),
                )
                row = cur.fetchone()

        if row is None:
            return None
        expected_hash = bytes(row["key_hash"])
        if not hmac.compare_digest(expected_hash, presented_hash):
            return None

        return OrganizationContext(
            organization_id=row["organization_id"],
            api_key_id=row["id"],
            scopes=frozenset(row["scopes"]),
        )

    def authenticate_user(self, email: str, password: str) -> UserContext | None:
        normalized_email = email.strip().lower()
        with self._connection_factory() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, email, password_hash
                    FROM users
                    WHERE LOWER(email) = %s AND is_active
                    """,
                    (normalized_email,),
                )
                row = cur.fetchone()

        if row is None or not verify_password(password, row["password_hash"]):
            return None
        return UserContext(user_id=row["id"], email=row["email"])

    def membership_role(self, user_id: UUID, organization_id: UUID) -> str | None:
        with self._connection_factory() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT membership.role
                    FROM organization_memberships AS membership
                    JOIN organizations AS organization
                      ON organization.id = membership.organization_id
                    WHERE membership.user_id = %s
                      AND membership.organization_id = %s
                      AND organization.status = 'active'
                    """,
                    (user_id, organization_id),
                )
                row = cur.fetchone()
        return row["role"] if row is not None else None

    def add_member(
        self,
        organization_id: UUID,
        email: str,
        role: str,
        password_hash: str | None,
    ) -> UUID:
        normalized_email = email.strip().lower()
        with self._connection_factory() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id FROM users WHERE LOWER(email) = %s",
                    (normalized_email,),
                )
                row = cur.fetchone()
                if row is None:
                    if password_hash is None:
                        raise ValueError("A password is required for a new user")
                    cur.execute(
                        """
                        INSERT INTO users (email, password_hash)
                        VALUES (%s, %s)
                        RETURNING id
                        """,
                        (normalized_email, password_hash),
                    )
                    row = cur.fetchone()
                    if row is None:
                        raise RuntimeError("User creation returned no row")
                elif password_hash is not None:
                    raise ValueError(
                        "Do not provide a password when adding an existing user"
                    )
                cur.execute(
                    """
                    INSERT INTO organization_memberships
                        (organization_id, user_id, role)
                    VALUES (%s, %s, %s)
                    """,
                    (organization_id, row["id"], role),
                )
        return row["id"]

    def create_api_key(
        self,
        organization_id: UUID,
        name: str,
        created_by_user_id: UUID | None = None,
        expires_at: datetime | None = None,
        token: str | None = None,
    ) -> tuple[str, UUID]:
        key_id = uuid4()
        token = token or generate_api_key()
        key_hash = hash_api_key(token)
        with self._connection_factory() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO organization_api_keys
                        (id, organization_id, key_hash, name, created_by_user_id,
                         expires_at)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (
                        key_id,
                        organization_id,
                        key_hash,
                        name,
                        created_by_user_id,
                        expires_at,
                    ),
                )
        return token, key_id

    def revoke_api_key(self, organization_id: UUID, api_key_id: UUID) -> bool:
        with self._connection_factory() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE organization_api_keys
                    SET revoked_at = NOW()
                    WHERE organization_id = %s
                      AND id = %s
                      AND revoked_at IS NULL
                    """,
                    (organization_id, api_key_id),
                )
                return cur.rowcount == 1

    def get_event(self, organization_id: UUID, event_id: str) -> dict | None:
        with self._connection_factory() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT event_id, event_type, payload, created_at
                    FROM events_raw
                    WHERE organization_id = %s AND event_id = %s
                    """,
                    (organization_id, event_id),
                )
                return cur.fetchone()


def hash_password(password: str) -> str:
    if not isinstance(password, str) or not 12 <= len(password) <= 1024:
        raise ValueError("Password must contain between 12 and 1024 characters")
    salt = secrets.token_bytes(16)
    password_hash = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=PASSWORD_SCRYPT_N,
        r=PASSWORD_SCRYPT_R,
        p=PASSWORD_SCRYPT_P,
        dklen=PASSWORD_HASH_BYTES,
    )
    return "$".join(
        (
            "scrypt",
            str(PASSWORD_SCRYPT_N),
            str(PASSWORD_SCRYPT_R),
            str(PASSWORD_SCRYPT_P),
            base64.b64encode(salt).decode("ascii"),
            base64.b64encode(password_hash).decode("ascii"),
        )
    )


def verify_password(password: str, encoded_hash: str) -> bool:
    if (
        not isinstance(password, str)
        or not 12 <= len(password) <= 1024
        or not isinstance(encoded_hash, str)
    ):
        return False
    parts = encoded_hash.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n, r, p = (int(value) for value in parts[1:4])
        salt = base64.b64decode(parts[4], validate=True)
        expected_hash = base64.b64decode(parts[5], validate=True)
    except (ValueError, TypeError):
        return False
    if (
        (n, r, p) != (PASSWORD_SCRYPT_N, PASSWORD_SCRYPT_R, PASSWORD_SCRYPT_P)
        or len(salt) != 16
        or len(expected_hash) != PASSWORD_HASH_BYTES
    ):
        return False
    presented_hash = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=len(expected_hash),
    )
    return hmac.compare_digest(expected_hash, presented_hash)


def sign_tenant_event(event: dict, signing_secret: str) -> dict:
    if len(signing_secret.encode("utf-8")) < 32:
        raise ValueError("Tenant event signing secret must contain at least 32 bytes")
    signed_event = dict(event)
    signed_event.pop("_tenant_signature", None)
    canonical = json.dumps(
        signed_event,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    signed_event["_tenant_signature"] = hmac.new(
        signing_secret.encode("utf-8"),
        canonical,
        hashlib.sha256,
    ).hexdigest()
    return signed_event


def validate_tenant_event(event: dict, signing_secret: str) -> str | None:
    organization_id = event.get("organization_id")
    if not isinstance(organization_id, str):
        return "missing_tenant_context"
    try:
        UUID(organization_id)
    except ValueError:
        return "invalid_tenant_context"

    signature = event.get("_tenant_signature")
    if not isinstance(signature, str):
        return "missing_tenant_signature"
    if re.fullmatch(r"[0-9a-f]{64}", signature) is None:
        return "invalid_tenant_signature"

    unsigned_event = dict(event)
    unsigned_event.pop("_tenant_signature", None)
    expected_signature = sign_tenant_event(unsigned_event, signing_secret)[
        "_tenant_signature"
    ]
    if not hmac.compare_digest(signature, expected_signature):
        return "invalid_tenant_signature"
    return None
