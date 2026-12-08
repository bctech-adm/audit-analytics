-- 0007: engagement team. Non-admin users see only engagements they are a member of
-- (uploads/runs without an engagement stay visible to the whole tenant).
-- Removal sets removed_at; re-adding inserts a new row, so the membership history is kept.

CREATE TABLE engagement_members (
    id             bigserial PRIMARY KEY,
    engagement_id  uuid NOT NULL REFERENCES engagements(id),
    user_id        uuid NOT NULL REFERENCES users(id),
    added_by       text NOT NULL,          -- audit_log actor
    added_at       timestamptz NOT NULL DEFAULT now(),
    removed_at     timestamptz
);
CREATE UNIQUE INDEX engagement_members_current
    ON engagement_members (engagement_id, user_id) WHERE removed_at IS NULL;
CREATE INDEX engagement_members_user ON engagement_members (user_id) WHERE removed_at IS NULL;

CREATE TRIGGER engagement_members_no_delete BEFORE DELETE ON engagement_members
    FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
