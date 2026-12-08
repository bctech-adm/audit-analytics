-- 0005: file layout per upload (sheet, header row, excluded rows). See docs/MAPPING.md.

-- NULL = uploaded before layouts existed (header = first non-blank row, nothing excluded).
ALTER TABLE uploads ADD COLUMN layout jsonb;

-- The layout (and the headers/signature that follow from it) may be corrected until the
-- dataset is ingested; afterwards it is frozen with the dataset hash.
CREATE OR REPLACE FUNCTION guard_upload_integrity() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.file_sha256 IS DISTINCT FROM OLD.file_sha256
       OR NEW.file_path IS DISTINCT FROM OLD.file_path
       OR NEW.file_size IS DISTINCT FROM OLD.file_size
       OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
       OR NEW.template_id IS DISTINCT FROM OLD.template_id
       OR NEW.engagement_id IS DISTINCT FROM OLD.engagement_id THEN
        RAISE EXCEPTION 'uploads: original-file metadata is immutable';
    END IF;
    IF OLD.dataset_sha256 IS NOT NULL AND (
         NEW.dataset_sha256 IS DISTINCT FROM OLD.dataset_sha256
         OR NEW.row_count IS DISTINCT FROM OLD.row_count
         OR NEW.layout IS DISTINCT FROM OLD.layout
         OR NEW.headers IS DISTINCT FROM OLD.headers
         OR NEW.source_signature IS DISTINCT FROM OLD.source_signature
         OR NEW.mapping_profile_id IS DISTINCT FROM OLD.mapping_profile_id) THEN
        RAISE EXCEPTION 'uploads: dataset hash, row_count, layout and mapping are write-once';
    END IF;
    RETURN NEW;
END;
$$;
