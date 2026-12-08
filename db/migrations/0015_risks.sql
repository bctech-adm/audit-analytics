-- C3: risk register entries (kind risk, ref R-n) linked to their responses (tests, runs, KKP refs).
ALTER TABLE wp_entries DROP CONSTRAINT wp_entries_kind_check;
ALTER TABLE wp_entries ADD CONSTRAINT wp_entries_kind_check
    CHECK (kind IN ('memo','je_test','topside','finding','signoff','review_note','adjustment',
                    'materiality','checklist','risk'));
