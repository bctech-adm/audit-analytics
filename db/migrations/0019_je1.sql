-- KKP Uji Jurnal JE-1: process understanding & controls, one entry version per fixed aspect.
ALTER TABLE wp_entries DROP CONSTRAINT wp_entries_kind_check;
ALTER TABLE wp_entries ADD CONSTRAINT wp_entries_kind_check
    CHECK (kind IN ('memo','je_test','topside','finding','signoff','review_note','adjustment',
                    'materiality','checklist','risk','tickmark_legend','tickmark','xref','je1'));
