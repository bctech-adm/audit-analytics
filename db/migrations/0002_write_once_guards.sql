-- 0002: write-once / insert-only guards (integrity review follow-up). See docs/DATA-MODEL.md.

-- Insert-only tables: decisions, definitions and results are never rewritten.
CREATE TRIGGER templates_insert_only BEFORE UPDATE OR DELETE ON templates
    FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
CREATE TRIGGER template_fields_insert_only BEFORE UPDATE OR DELETE ON template_fields
    FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
CREATE TRIGGER mapping_profiles_insert_only BEFORE UPDATE OR DELETE ON mapping_profiles
    FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
CREATE TRIGGER mapping_rules_insert_only BEFORE UPDATE OR DELETE ON mapping_rules
    FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
CREATE TRIGGER validation_results_insert_only BEFORE UPDATE OR DELETE ON validation_results
    FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
CREATE TRIGGER audit_findings_insert_only BEFORE UPDATE OR DELETE ON audit_findings
    FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

-- uploads / audit_runs: status may change, integrity fields may not.
CREATE FUNCTION guard_upload_integrity() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.file_sha256 IS DISTINCT FROM OLD.file_sha256
       OR NEW.file_path IS DISTINCT FROM OLD.file_path
       OR NEW.file_size IS DISTINCT FROM OLD.file_size
       OR NEW.source_signature IS DISTINCT FROM OLD.source_signature
       OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
       OR NEW.template_id IS DISTINCT FROM OLD.template_id THEN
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
CREATE TRIGGER uploads_integrity BEFORE UPDATE ON uploads
    FOR EACH ROW EXECUTE FUNCTION guard_upload_integrity();
CREATE TRIGGER uploads_no_delete BEFORE DELETE ON uploads
    FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

CREATE FUNCTION guard_run_integrity() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.test_codes IS DISTINCT FROM OLD.test_codes
       OR NEW.params IS DISTINCT FROM OLD.params
       OR NEW.roles IS DISTINCT FROM OLD.roles
       OR NEW.upload_id IS DISTINCT FROM OLD.upload_id
       OR (OLD.dataset_sha256 IS NOT NULL
           AND NEW.dataset_sha256 IS DISTINCT FROM OLD.dataset_sha256) THEN
        RAISE EXCEPTION 'audit_runs: run definition and verified hash are immutable';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER audit_runs_integrity BEFORE UPDATE ON audit_runs
    FOR EACH ROW EXECUTE FUNCTION guard_run_integrity();
CREATE TRIGGER audit_runs_no_delete BEFORE DELETE ON audit_runs
    FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
