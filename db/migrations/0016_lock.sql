-- C5: engagement lock & archive. Locking is permanent (v1): the lock columns and the archive
-- bundle hash are set once, after which the engagement row is frozen and no new working-paper
-- entries, uploads, runs or evidence can be added for it. Enforced here, not only in the API.
ALTER TABLE engagements
    ADD COLUMN locked_at      timestamptz,
    ADD COLUMN locked_by      text,
    ADD COLUMN archive_path   text,
    ADD COLUMN archive_sha256 text,
    ADD COLUMN archive_size   bigint;

-- SQLSTATE AA001 = "engagement locked" (the API maps it to 409).
CREATE FUNCTION forbid_locked_engagement_update() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.locked_at IS NOT NULL THEN
        RAISE EXCEPTION 'engagement % is locked', OLD.id USING ERRCODE = 'AA001';
    END IF;
    IF NEW.locked_at IS NOT NULL AND (NEW.archive_sha256 IS NULL OR NEW.archive_path IS NULL
                                      OR NEW.stage <> 'archived') THEN
        RAISE EXCEPTION 'engagement lock needs the archive bundle and stage archived';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER engagements_locked BEFORE UPDATE ON engagements
    FOR EACH ROW EXECUTE FUNCTION forbid_locked_engagement_update();

-- Rows that carry engagement_id directly (wp_entries, evidence, uploads).
CREATE FUNCTION forbid_write_to_locked_engagement() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.engagement_id IS NOT NULL AND EXISTS (
        SELECT 1 FROM engagements WHERE id = NEW.engagement_id AND locked_at IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'engagement % is locked', NEW.engagement_id USING ERRCODE = 'AA001';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER wp_entries_locked BEFORE INSERT ON wp_entries
    FOR EACH ROW EXECUTE FUNCTION forbid_write_to_locked_engagement();
CREATE TRIGGER evidence_locked BEFORE INSERT ON evidence
    FOR EACH ROW EXECUTE FUNCTION forbid_write_to_locked_engagement();
-- uploads: no new upload, and no ingest/mapping status change of an existing one
CREATE TRIGGER uploads_locked BEFORE INSERT OR UPDATE ON uploads
    FOR EACH ROW EXECUTE FUNCTION forbid_write_to_locked_engagement();

-- audit_runs reach the engagement through their upload.
CREATE FUNCTION forbid_run_on_locked_engagement() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM uploads u JOIN engagements e ON e.id = u.engagement_id
        WHERE u.id = NEW.upload_id AND e.locked_at IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'engagement of upload % is locked', NEW.upload_id USING ERRCODE = 'AA001';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER audit_runs_locked BEFORE INSERT ON audit_runs
    FOR EACH ROW EXECUTE FUNCTION forbid_run_on_locked_engagement();
