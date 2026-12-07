-- B2: audit adjustments (AJE/RJE/PAJE) are working-paper entries; the adjusted TB is computed.
ALTER TABLE wp_entries DROP CONSTRAINT wp_entries_kind_check;
ALTER TABLE wp_entries ADD CONSTRAINT wp_entries_kind_check
    CHECK (kind IN ('memo','je_test','topside','finding','signoff','review_note','adjustment'));
