"""Generate a guided Excel workbook from a template definition.

See docs/TEMPLATE.md. Output: a Data sheet (with Excel data-validation) + a
Petunjuk (guidance) sheet + a hidden template marker for re-upload detection.
"""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

DATA_SHEET = "Data"
GUIDE_SHEET = "Petunjuk"
META_SHEET = "__meta"
LAST_ROW = 5000  # data-validation range: rows 2..LAST_ROW

_HEADER_FONT = Font(bold=True)
_REQUIRED_FONT = Font(bold=True, color="FFFFFF")
_REQUIRED_FILL = PatternFill("solid", fgColor="C00000")
_OPTIONAL_FILL = PatternFill("solid", fgColor="D9D9D9")
_WRAP = Alignment(wrap_text=True, vertical="top")

_NUMBER_FORMATS = {"date": "yyyy-mm-dd", "currency": "#,##0.00", "text": "@"}
_TYPE_LABELS = {
    "date": "Tanggal",
    "number": "Angka",
    "currency": "Nominal (angka)",
    "text": "Teks",
    "bool": "Ya/Tidak",
}
_DECIMAL_LIMIT = 999_999_999_999_999  # bounds used when a numeric rule has no min/max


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
    out_path = Path(out_path)
    wb = Workbook()
    data = wb.active
    data.title = DATA_SHEET
    _build_data_sheet(data, fields)
    _build_guide_sheet(wb.create_sheet(GUIDE_SHEET), template, fields)

    meta = wb.create_sheet(META_SHEET)
    meta["A1"] = str(template["code"])
    meta["B1"] = int(template["version"])
    meta.sheet_state = "hidden"

    wb.active = 0
    wb.save(out_path)
    return out_path


def read_marker(path: str | Path) -> tuple[str, int] | None:
    """Return (template_code, version) from a workbook's hidden "__meta" sheet, else None.

    Must return None (not raise) for CSVs, non-template workbooks, or unreadable files.
    """
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except Exception:  # noqa: BLE001 - contract: never raise, any failure -> None
        return None
    try:
        if META_SHEET not in wb.sheetnames:
            return None
        ws = wb[META_SHEET]
        row = next(ws.iter_rows(min_row=1, max_row=1, max_col=2, values_only=True), None)
        if not row or len(row) < 2 or row[0] is None or row[1] is None:
            return None
        code = str(row[0]).strip()
        if not code:
            return None
        return code, int(row[1])
    except Exception:  # noqa: BLE001 - contract: never raise, any failure -> None
        return None
    finally:
        wb.close()


def _build_data_sheet(ws, fields: list[dict]) -> None:
    for col, field in enumerate(fields, start=1):
        letter = get_column_letter(col)
        cell = ws.cell(row=1, column=col, value=field["label"])
        required = bool(field.get("required"))
        cell.font = _REQUIRED_FONT if required else _HEADER_FONT
        cell.fill = _REQUIRED_FILL if required else _OPTIONAL_FILL
        cell.comment = Comment(_header_comment(field), "audit-analytics", width=300, height=120)

        width = max(len(str(field["label"])), len(str(field.get("example") or ""))) + 4
        ws.column_dimensions[letter].width = min(max(width, 12), 50)
        number_format = _NUMBER_FORMATS.get(field.get("data_type"))
        if number_format:
            ws.column_dimensions[letter].number_format = number_format

        dv = _data_validation(field)
        if dv is not None:
            ws.add_data_validation(dv)
            dv.add(f"{letter}2:{letter}{LAST_ROW}")

    ws.freeze_panes = "A2"


def _header_comment(field: dict) -> str:
    lines = []
    if field.get("required"):
        lines.append("WAJIB diisi.")
    if field.get("guidance"):
        lines.append(str(field["guidance"]))
    if field.get("example"):
        lines.append(f"Contoh: {field['example']}")
    return "\n".join(lines) or str(field["label"])


def _data_validation(field: dict) -> DataValidation | None:
    rules = field.get("rules") or {}
    dtype = field.get("data_type")
    allowed = rules.get("in")
    if allowed:
        items = [str(v) for v in allowed]
        formula = '"' + ",".join(items) + '"'
        # Excel list literals cannot contain commas/quotes and are capped at 255 chars.
        if any("," in v or '"' in v for v in items) or len(formula) > 257:
            return None
        return DataValidation(
            type="list",
            formula1=formula,
            allow_blank=True,
            showErrorMessage=True,
            errorTitle="Nilai tidak valid",
            error=f"Pilih salah satu: {', '.join(items)}",
        )
    if dtype in ("number", "currency"):
        lo, hi = rules.get("min"), rules.get("max")
        if lo is not None and hi is not None:
            op, f1, f2 = "between", lo, hi
        elif lo is not None:
            op, f1, f2 = "greaterThanOrEqual", lo, None
        elif hi is not None:
            op, f1, f2 = "lessThanOrEqual", hi, None
        else:
            op, f1, f2 = "between", -_DECIMAL_LIMIT, _DECIMAL_LIMIT
        bounded = lo is not None or hi is not None
        return DataValidation(
            type="decimal",
            operator=op,
            formula1=str(f1),
            formula2=None if f2 is None else str(f2),
            allow_blank=True,
            showErrorMessage=True,
            errorTitle="Nilai tidak valid",
            error="Isi dengan angka" + (f" ({_rules_text(rules)})" if bounded else "") + ".",
        )
    if dtype == "date":
        # Excel serial 1 (1900-01-01) .. 2958465 (9999-12-31): any real date.
        return DataValidation(
            type="date",
            operator="between",
            formula1="1",
            formula2="2958465",
            allow_blank=True,
            showErrorMessage=True,
            errorTitle="Tanggal tidak valid",
            error="Isi dengan tanggal (format yyyy-mm-dd).",
        )
    return None


def _rules_text(rules: dict) -> str:
    parts = []
    if "in" in rules:
        parts.append("Pilihan: " + ", ".join(str(v) for v in rules["in"]))
    if "min" in rules:
        parts.append(f"Minimal {rules['min']}")
    if "max" in rules:
        parts.append(f"Maksimal {rules['max']}")
    if "regex" in rules:
        parts.append(f"Pola: {rules['regex']}")
    if "date_format" in rules:
        parts.append(f"Format tanggal: {rules['date_format']}")
    known = {"in", "min", "max", "regex", "date_format"}
    parts.extend(f"{k}: {rules[k]}" for k in sorted(rules) if k not in known)
    return "; ".join(parts)


def _build_guide_sheet(ws, template: dict, fields: list[dict]) -> None:
    ws["A1"] = f"{template.get('name') or template['code']} (versi {int(template['version'])})"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = template.get("description") or ""
    ws["A3"] = (
        "Isi data pada sheet 'Data' mulai baris 2. Jangan ubah judul kolom. "
        "Kolom berwarna merah wajib diisi."
    )

    headers = ["Kolom", "Kunci", "Tipe", "Wajib", "Unik", "Aturan", "Petunjuk", "Contoh"]
    widths = [24, 20, 16, 8, 8, 30, 50, 24]
    header_row = 5
    for col, (title, width) in enumerate(zip(headers, widths, strict=True), start=1):
        cell = ws.cell(row=header_row, column=col, value=title)
        cell.font = _HEADER_FONT
        cell.fill = _OPTIONAL_FILL
        ws.column_dimensions[get_column_letter(col)].width = width

    for i, field in enumerate(fields, start=header_row + 1):
        values = [
            field["label"],
            field["key"],
            _TYPE_LABELS.get(field.get("data_type"), str(field.get("data_type") or "")),
            "Ya" if field.get("required") else "Tidak",
            "Ya" if field.get("unique") else "Tidak",
            _rules_text(field.get("rules") or {}),
            field.get("guidance") or "",
            "" if field.get("example") is None else str(field["example"]),
        ]
        for col, value in enumerate(values, start=1):
            ws.cell(row=i, column=col, value=value).alignment = _WRAP

    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)
