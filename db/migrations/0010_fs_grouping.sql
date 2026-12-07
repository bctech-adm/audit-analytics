-- B1: confirmed account -> financial-statement line map, {"fs_line_set": "sak-1", "fs_map": {account: line}}.
-- Set only by PUT /engagements/{id}/account-map (logged as account_map.confirm).
ALTER TABLE engagements ADD COLUMN fs_grouping jsonb NOT NULL DEFAULT '{}'::jsonb;
