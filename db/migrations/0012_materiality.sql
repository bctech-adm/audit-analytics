-- C2: the materiality calculation is a working-paper entry (benchmark, %, rationale, TB hash).
ALTER TABLE wp_entries DROP CONSTRAINT wp_entries_kind_check;
ALTER TABLE wp_entries ADD CONSTRAINT wp_entries_kind_check
    CHECK (kind IN ('memo','je_test','topside','finding','signoff','review_note','adjustment',
                    'materiality'));
