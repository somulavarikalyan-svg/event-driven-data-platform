import hashlib

import pytest

from services.shared.tenancy import (
    generate_api_key,
    hash_api_key,
    hash_password,
    sign_tenant_event,
    validate_tenant_event,
    verify_password,
)

TEST_SIGNING_SECRET = "test-tenant-signing-secret-for-tests-32"


def test_password_hash_verifies_only_the_original_password():
    password = "correct horse battery staple"
    encoded = hash_password(password)

    assert password not in encoded
    assert verify_password(password, encoded)
    assert not verify_password("different password", encoded)
    assert not verify_password("short", encoded)


def test_password_hash_rejects_short_passwords():
    with pytest.raises(ValueError, match="12 and 1024"):
        hash_password("too-short")


def test_generated_api_key_is_random_and_only_its_hash_is_stored():
    token = generate_api_key()
    digest = hash_api_key(token)

    assert token.startswith("eop_")
    assert len(token) >= 32
    assert len(digest) == hashlib.sha256().digest_size
    assert token.encode("utf-8") != digest


def test_tenant_event_signature_detects_mutation_and_missing_context():
    event = sign_tenant_event(
        {
            "organization_id": "d789a8e8-7932-4c8d-b8bd-d2559d85d663",
            "event_id": "evt-1",
        },
        TEST_SIGNING_SECRET,
    )

    assert validate_tenant_event(event, TEST_SIGNING_SECRET) is None
    assert (
        validate_tenant_event(
            {**event, "organization_id": "a789a8e8-7932-4c8d-b8bd-d2559d85d663"},
            TEST_SIGNING_SECRET,
        )
        == "invalid_tenant_signature"
    )
    assert (
        validate_tenant_event({"event_id": "evt-1"}, TEST_SIGNING_SECRET)
        == "missing_tenant_context"
    )


@pytest.mark.parametrize(
    "signature",
    ["é" * 64, "g" * 64, "0" * 63],
)
def test_tenant_event_signature_rejects_malformed_values(signature):
    event = {
        "organization_id": "d789a8e8-7932-4c8d-b8bd-d2559d85d663",
        "event_id": "evt-1",
        "_tenant_signature": signature,
    }

    assert (
        validate_tenant_event(event, TEST_SIGNING_SECRET)
        == "invalid_tenant_signature"
    )
