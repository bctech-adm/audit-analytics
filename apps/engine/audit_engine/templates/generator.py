"""Generate a guided Excel workbook from a template definition.

See docs/TEMPLATE.md. Output: a Data sheet (with Excel data-validation) + a
Petunjuk (guidance) sheet + a hidden template marker for re-upload detection.
"""

from __future__ import annotations

from pathlib import Path


def generate_xlsx(template: dict, fields: list[dict], out_path: str | Path) -> Path:
    """Build a .xlsx template for a client to fill.

    Args:
        template: {code, name, version, description}
        fields: [{key, label, data_type, required, unique, rules_json, guidance, order}]
        out_path: where to write the workbook.

    Implementation notes (openpyxl):
      - Data sheet: one column per field (label header), add DataValidation where
        possible (list for 'in' rules, whole/decimal for numbers, date for dates).
      - Petunjuk sheet: per-field guidance, required/unique flags, an example.
      - Hidden sheet/cell: template.code + version, so upload can auto-detect.

    TODO: implement with openpyxl. Keep required columns visually marked.
    """
    raise NotImplementedError("Excel generation — see docs/TEMPLATE.md")
