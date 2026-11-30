-- 0004: auditor working-paper entries (KKP JE-0 memo, JE-4/JE-5 attribute tests, JE-6 findings,
-- sign-offs). Insert-only and versioned: the latest row per (engagement, kind, ref) is current,
-- earlier rows are the edit history. See docs/DATA-MODEL.md.

CREATE TABLE wp_entries (
    id             bigserial PRIMARY KEY,
    tenant_id      uuid NOT NULL REFERENCES tenants(id),
    engagement_id  uuid NOT NULL REFERENCES engagements(id),
    kind           text NOT NULL CHECK (kind IN ('memo','je_test','topside','finding','signoff')),
    ref            text NOT NULL,          -- journal no / TS ref / finding no / sign-off role
    data           jsonb NOT NULL,
    author         text NOT NULL,          -- person who made the entry (as typed, until user auth)
    created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX wp_entries_current ON wp_entries (engagement_id, kind, ref, id DESC);

CREATE TRIGGER wp_entries_insert_only BEFORE UPDATE OR DELETE ON wp_entries
    FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
CREATE TRIGGER wp_entries_no_truncate BEFORE TRUNCATE ON wp_entries
    FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation();
