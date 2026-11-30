-- 0003: engagements + auxiliary datasets per run (JE testing). See docs/DATA-MODEL.md.

CREATE TABLE engagements (
    id                       uuid PRIMARY KEY,
    tenant_id                uuid NOT NULL REFERENCES tenants(id),
    client_name              text NOT NULL,
    period_start             date NOT NULL,
    period_end               date NOT NULL,
    balance_date             date NOT NULL,
    overall_materiality      numeric(20,2),
    performance_materiality  numeric(20,2),
    screening_params         jsonb NOT NULL DEFAULT '{}',  -- je_risk_screening overrides
    created_at               timestamptz NOT NULL DEFAULT now(),
    updated_at               timestamptz NOT NULL DEFAULT now(),
    CHECK (period_end >= period_start)
);
CREATE INDEX engagements_tenant ON engagements (tenant_id, created_at DESC);
-- Editable (each change is logged as engagement.update with before/after); never deleted.
CREATE TRIGGER engagements_no_delete BEFORE DELETE ON engagements
    FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

ALTER TABLE uploads ADD COLUMN engagement_id uuid REFERENCES engagements(id);
CREATE INDEX uploads_engagement ON uploads (engagement_id, created_at DESC);

-- {name: {upload_id, dataset_sha256, roles}} e.g. the TB used by tb_rollforward.
ALTER TABLE audit_runs ADD COLUMN datasets jsonb NOT NULL DEFAULT '{}';

CREATE OR REPLACE FUNCTION guard_upload_integrity() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.file_sha256 IS DISTINCT FROM OLD.file_sha256
       OR NEW.file_path IS DISTINCT FROM OLD.file_path
       OR NEW.file_size IS DISTINCT FROM OLD.file_size
       OR NEW.source_signature IS DISTINCT FROM OLD.source_signature
       OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
       OR NEW.template_id IS DISTINCT FROM OLD.template_id
       OR NEW.engagement_id IS DISTINCT FROM OLD.engagement_id THEN
        RAISE EXCEPTION 'uploads: original-file metadata is immutable';
    END IF;
    IF OLD.dataset_sha256 IS NOT NULL AND (
         NEW.dataset_sha256 IS DISTINCT FROM OLD.dataset_sha256
         OR NEW.row_count IS DISTINCT FROM OLD.row_count) THEN
        RAISE EXCEPTION 'uploads: dataset_sha256/row_count are write-once';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION guard_run_integrity() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.test_codes IS DISTINCT FROM OLD.test_codes
       OR NEW.params IS DISTINCT FROM OLD.params
       OR NEW.roles IS DISTINCT FROM OLD.roles
       OR NEW.datasets IS DISTINCT FROM OLD.datasets
       OR NEW.upload_id IS DISTINCT FROM OLD.upload_id
       OR (OLD.dataset_sha256 IS NOT NULL
           AND NEW.dataset_sha256 IS DISTINCT FROM OLD.dataset_sha256) THEN
        RAISE EXCEPTION 'audit_runs: run definition and verified hash are immutable';
    END IF;
    RETURN NEW;
END;
$$;
