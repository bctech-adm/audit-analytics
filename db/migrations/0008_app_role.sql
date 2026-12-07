-- Non-owner role for the api/worker runtime (TODO #1).
-- Only the table owner can ALTER/DISABLE TRIGGER or DROP, so the append-only and
-- write-once triggers cannot be switched off from the app. The role gets SELECT/INSERT
-- everywhere, UPDATE only on tables with mutable status/profile columns (write-once
-- columns there stay guarded by the 0002/0003/0005 triggers), never DELETE or TRUNCATE.
-- The login password is set at API startup from APP_DB_PASSWORD (not stored in SQL).

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'audit_app') THEN
        CREATE ROLE audit_app NOLOGIN;
    END IF;
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO audit_app', current_database());
END $$;

GRANT USAGE ON SCHEMA public TO audit_app;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA public TO audit_app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO audit_app;
REVOKE INSERT ON schema_migrations, tenants FROM audit_app;

GRANT UPDATE ON uploads, audit_runs, engagements, users, user_sessions, engagement_members
    TO audit_app;

-- Tables added by later migrations: SELECT/INSERT by default, UPDATE must be granted there.
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT ON TABLES TO audit_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE ON SEQUENCES TO audit_app;
