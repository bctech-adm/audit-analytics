-- A4: evidence attachments (PDF/image/Excel) linked to a working-paper ref. Never parsed into
-- raw_rows. The file is stored write-once by content hash; one row per (target, file), insert-only.
CREATE TABLE evidence (
    id             uuid PRIMARY KEY,
    tenant_id      uuid NOT NULL REFERENCES tenants(id),
    engagement_id  uuid NOT NULL REFERENCES engagements(id),
    target_kind    text NOT NULL CHECK (target_kind IN ('je_test','topside','finding','fs_line')),
    target_ref     text NOT NULL,          -- journal no / TS ref / finding no / fs_line code
    filename       text NOT NULL,
    file_sha256    text NOT NULL,
    file_path      text NOT NULL,
    file_size      bigint NOT NULL,
    description    text NOT NULL DEFAULT '',
    uploaded_by    text NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (engagement_id, target_kind, target_ref, file_sha256)
);

CREATE TRIGGER evidence_insert_only BEFORE UPDATE OR DELETE ON evidence
    FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
CREATE TRIGGER evidence_no_truncate BEFORE TRUNCATE ON evidence
    FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation();
