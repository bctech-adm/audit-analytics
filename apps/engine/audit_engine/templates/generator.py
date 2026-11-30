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
        fields: [{key, label, data_type, required, unique, rules, guidance, example}]
                (already in display order)
        out_path: where to write the workbook.

    Implementation notes (openpyxl):
      - Data sheet (named "Data"): one column per field (label header, required
        visually marked), DataValidation where possible (list for 'in' rules,
        decimal for numbers/currency, date for dates).
      - Petunjuk sheet: per-field guidance, data type, required/unique flags, example.
      - Hidden sheet "__meta": A1 = template code, B1 = version (int).
    Returns out_path as a Path.
    """
    raise NotImplementedError("Excel generation — see docs/TEMPLATE.md")


def read_marker(path: str | Path) -> tuple[str, int] | None:
    """Return (template_code, version) from a workbook's hidden "__meta" sheet, else None.

    Must return None (not raise) for CSVs, non-template workbooks, or unreadable files.
    """
    raise NotImplementedError("Excel marker — see docs/TEMPLATE.md")
