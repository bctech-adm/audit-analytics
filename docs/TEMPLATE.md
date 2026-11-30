# Template engine

A template is a **schema stored in DB**, not a static file. From it the app both generates a guided Excel and drives validation + mapping targets.

## Definition (see `template_fields` in DATA-MODEL.md)
Per field: `key, label, data_type (date|number|currency|text|bool), required, unique, rules_json, guidance, order`.
`rules_json` examples: `{"min":0}`, `{"regex":"^\\d{16}$"}`, `{"in":["D","K"]}`, `{"date_format":"%d/%m/%Y"}`.

## Excel generator (`audit_engine/templates/generator.py`)
Builds a `.xlsx` with:
- a **Data** sheet: one column per field (label as header), native Excel data-validation (dropdowns, number/date constraints) where possible.
- a **Petunjuk** sheet: per-field guidance + examples + required/unique flags.
- a hidden `__template_code/version` marker so re-upload can auto-detect the template.

## Adding a new audit template
1. Insert a `templates` row + its `template_fields`.
2. No code change needed — generator, validator, and mapping target all read the definition.
3. Choose which audit tests apply (tests are generic but need field roles; see AUDIT-TESTS.md "field roles").
