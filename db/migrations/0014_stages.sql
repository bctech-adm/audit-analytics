-- C1: engagement stage (changed only via PUT /engagements/{id}/stage, logged) and stage
-- checklist items as working-paper entries (kind checklist, ref = item code).
ALTER TABLE engagements ADD COLUMN stage text NOT NULL DEFAULT 'acceptance'
    CHECK (stage IN ('acceptance','planning','risk','response','reporting','archived'));

ALTER TABLE wp_entries DROP CONSTRAINT wp_entries_kind_check;
ALTER TABLE wp_entries ADD CONSTRAINT wp_entries_kind_check
    CHECK (kind IN ('memo','je_test','topside','finding','signoff','review_note','adjustment',
                    'materiality','checklist'));
