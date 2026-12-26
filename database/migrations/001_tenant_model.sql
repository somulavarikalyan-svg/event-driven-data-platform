BEGIN;

CREATE TABLE IF NOT EXISTS organizations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'suspended')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS users_email_lower_uniq
    ON users (LOWER(email));

CREATE TABLE IF NOT EXISTS organization_memberships (
    organization_id UUID NOT NULL REFERENCES organizations (id),
    user_id UUID NOT NULL REFERENCES users (id),
    role TEXT NOT NULL CHECK (role IN ('admin', 'operator', 'viewer')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (organization_id, user_id)
);

CREATE TABLE IF NOT EXISTS organization_api_keys (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations (id),
    key_hash BYTEA NOT NULL,
    name TEXT NOT NULL,
    scopes TEXT[] NOT NULL DEFAULT ARRAY['events:write']
        CHECK (scopes <@ ARRAY['events:write']::TEXT[]),
    created_by_user_id UUID REFERENCES users (id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ,
    revoked_at TIMESTAMPTZ
);

CREATE UNIQUE INDEX IF NOT EXISTS organization_api_keys_key_hash_uniq
    ON organization_api_keys (key_hash);

ALTER TABLE events_raw
    ADD COLUMN IF NOT EXISTS organization_id UUID;

INSERT INTO organizations (slug, name, status)
VALUES ('legacy-unassigned', 'Legacy unassigned events', 'suspended')
ON CONFLICT (slug) DO UPDATE
SET status = 'suspended';

UPDATE events_raw AS event
SET organization_id = organization.id
FROM organizations AS organization
WHERE organization.slug = 'legacy-unassigned'
  AND event.organization_id IS NULL;

ALTER TABLE events_raw
    ALTER COLUMN organization_id SET NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'events_raw_organization_id_fkey'
          AND conrelid = 'events_raw'::regclass
    ) THEN
        ALTER TABLE events_raw
            ADD CONSTRAINT events_raw_organization_id_fkey
            FOREIGN KEY (organization_id) REFERENCES organizations (id);
    END IF;
END
$$;

DROP INDEX IF EXISTS events_raw_event_id_uniq;

CREATE UNIQUE INDEX IF NOT EXISTS events_raw_organization_event_id_uniq
    ON events_raw (organization_id, event_id);

CREATE INDEX IF NOT EXISTS events_raw_organization_created_at_idx
    ON events_raw (organization_id, created_at DESC);

COMMIT;
