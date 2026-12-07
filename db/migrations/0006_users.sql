-- 0006: people who log in (docs/DATA-MODEL.md). Changes are logged in audit_log (user.*);
-- users are never deleted, only deactivated, so old audit_log actors stay resolvable.

CREATE TABLE users (
    id             uuid PRIMARY KEY,
    tenant_id      uuid NOT NULL REFERENCES tenants(id),
    email          text NOT NULL UNIQUE CHECK (email = lower(email)),
    name           text NOT NULL,
    role           text NOT NULL CHECK (role IN ('staff','senior','manager','partner','admin')),
    password_hash  text NOT NULL,          -- scrypt$n$r$p$salt_hex$hash_hex
    active         boolean NOT NULL DEFAULT true,
    created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TRIGGER users_no_delete BEFORE DELETE ON users
    FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

-- Opaque bearer tokens; only their sha256 is stored. Revoked on logout / deactivation.
CREATE TABLE user_sessions (
    token_hash  text PRIMARY KEY,
    user_id     uuid NOT NULL REFERENCES users(id),
    created_at  timestamptz NOT NULL DEFAULT now(),
    expires_at  timestamptz NOT NULL,
    revoked_at  timestamptz
);
CREATE INDEX user_sessions_user ON user_sessions (user_id);
