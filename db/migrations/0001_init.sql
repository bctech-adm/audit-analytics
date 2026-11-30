-- 0001_init: core schema. See docs/DATA-MODEL.md.
-- Audit-grade: raw_rows and audit_log are append-only (enforced by triggers below).

CREATE TABLE tenants (
    id            uuid PRIMARY KEY,
    name          text NOT NULL,
    api_key_hash  text NOT NULL UNIQUE,          -- sha256 hex of the API key
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE templates (
    id             uuid PRIMARY KEY,
    tenant_id      uuid REFERENCES tenants(id),  -- NULL = global (seeded) template
    code           text NOT NULL,
    version        int  NOT NULL DEFAULT 1,
    name           text NOT NULL,
    description    text NOT NULL DEFAULT '',
    roles_json     jsonb NOT NULL DEFAULT '{}',  -- {role: field_key}
    default_tests  jsonb NOT NULL DEFAULT '[]',  -- [test_code]
    cross_rules    jsonb NOT NULL DEFAULT '[]',  -- cross-field validation rules
    created_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (code, version)
);

CREATE TABLE template_fields (
    id           uuid PRIMARY KEY,
    template_id  uuid NOT NULL REFERENCES templates(id),
    key          text NOT NULL,
    label        text NOT NULL,
    data_type    text NOT NULL CHECK (data_type IN ('date','number','currency','text','bool')),
    required     boolean NOT NULL DEFAULT false,
    is_unique    boolean NOT NULL DEFAULT false,
    rules_json   jsonb NOT NULL DEFAULT '{}',
    guidance     text NOT NULL DEFAULT '',
    example      text NOT NULL DEFAULT '',
    ord          int  NOT NULL,
    UNIQUE (template_id, key)
);

CREATE TABLE mapping_profiles (
    id                uuid PRIMARY KEY,
    tenant_id         uuid NOT NULL REFERENCES tenants(id),
    template_id       uuid NOT NULL REFERENCES templates(id),
    source_signature  text NOT NULL,             -- sha256 of normalized header set
    confirmed_by      text NOT NULL,
    created_at        timestamptz NOT NULL DEFAULT now()
);
-- Profiles are versioned by insertion: the latest per (tenant, template, signature) wins.
CREATE INDEX mapping_profiles_lookup
    ON mapping_profiles (tenant_id, template_id, source_signature, created_at DESC);

CREATE TABLE mapping_rules (
    id              uuid PRIMARY KEY,
    profile_id      uuid NOT NULL REFERENCES mapping_profiles(id),
    source_column   text,                        -- NULL for derived transforms
    target_field    text NOT NULL,
    transform_json  jsonb NOT NULL,
    ord             int  NOT NULL
);

CREATE TABLE uploads (
    id                  uuid PRIMARY KEY,
    tenant_id           uuid NOT NULL REFERENCES tenants(id),
    template_id         uuid NOT NULL REFERENCES templates(id),
    filename            text NOT NULL,
    source_kind         text NOT NULL CHECK (source_kind IN ('template','raw','api')),
    status              text NOT NULL CHECK (status IN
                          ('uploaded','mapping','validating','ingested','processing','done','failed')),
    file_sha256         text NOT NULL,
    file_path           text NOT NULL,           -- immutable storage location
    file_size           bigint NOT NULL,
    headers             jsonb NOT NULL DEFAULT '[]',
    source_signature    text NOT NULL,
    mapping_profile_id  uuid REFERENCES mapping_profiles(id),
    dataset_sha256      text,                    -- set once at ingestion
    row_count           int,
    error               text,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX uploads_tenant ON uploads (tenant_id, created_at DESC);

CREATE TABLE validation_results (
    id          bigserial PRIMARY KEY,
    upload_id   uuid NOT NULL REFERENCES uploads(id),
    attempt     int  NOT NULL,                   -- 1 per POST /mapping call
    row_index   int,
    field       text NOT NULL,
    severity    text NOT NULL CHECK (severity IN ('error','warning','info')),
    message     text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX validation_results_upload ON validation_results (upload_id, attempt);

-- Ingested, canonical rows. APPEND-ONLY.
CREATE TABLE raw_rows (
    upload_id  uuid NOT NULL REFERENCES uploads(id),
    row_index  int  NOT NULL,                    -- 0-based data-row position in the source file
    data       jsonb NOT NULL,                   -- {field_key: value}, see docs/DATA-MODEL.md
    PRIMARY KEY (upload_id, row_index)
);

CREATE TABLE audit_runs (
    id              uuid PRIMARY KEY,
    tenant_id       uuid NOT NULL REFERENCES tenants(id),
    upload_id       uuid NOT NULL REFERENCES uploads(id),
    test_codes      jsonb NOT NULL,
    params          jsonb NOT NULL DEFAULT '{}',
    roles           jsonb NOT NULL DEFAULT '{}', -- resolved {role: column} used by the run
    status          text NOT NULL CHECK (status IN ('queued','running','done','failed')),
    dataset_sha256  text,                        -- verified against uploads.dataset_sha256
    error           text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    started_at      timestamptz,
    finished_at     timestamptz
);
CREATE INDEX audit_runs_upload ON audit_runs (upload_id, created_at DESC);

CREATE TABLE audit_findings (
    id          bigserial PRIMARY KEY,
    run_id      uuid NOT NULL REFERENCES audit_runs(id),
    test_code   text NOT NULL,
    severity    text NOT NULL CHECK (severity IN ('error','warning','info')),
    summary     text NOT NULL,
    row_refs    jsonb NOT NULL DEFAULT '[]',     -- [row_index]
    data        jsonb NOT NULL DEFAULT '{}',
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_findings_run ON audit_findings (run_id, test_code);

-- Audit trail. APPEND-ONLY.
CREATE TABLE audit_log (
    id          bigserial PRIMARY KEY,
    tenant_id   uuid REFERENCES tenants(id),
    upload_id   uuid REFERENCES uploads(id),
    run_id      uuid REFERENCES audit_runs(id),
    action      text NOT NULL,                   -- e.g. upload.create, mapping.confirm, audit.test
    actor       text NOT NULL,                   -- 'api-key:<tenant>', 'worker', 'system'
    params      jsonb NOT NULL DEFAULT '{}',
    result      jsonb NOT NULL DEFAULT '{}',
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_log_upload ON audit_log (upload_id, id);
CREATE INDEX audit_log_run ON audit_log (run_id, id);

-- Append-only enforcement.
CREATE FUNCTION forbid_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is append-only: % not allowed', TG_TABLE_NAME, TG_OP;
END;
$$;

CREATE TRIGGER raw_rows_append_only
    BEFORE UPDATE OR DELETE ON raw_rows
    FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
CREATE TRIGGER raw_rows_no_truncate
    BEFORE TRUNCATE ON raw_rows
    FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation();

CREATE TRIGGER audit_log_append_only
    BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
CREATE TRIGGER audit_log_no_truncate
    BEFORE TRUNCATE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation();
