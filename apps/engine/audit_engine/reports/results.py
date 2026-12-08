"""Plain Excel export of a run: every finding of every test, one sheet per kind of result.

Unlike the KKP (kkp_je.py) it has no working-paper layout: flat tables to filter and pivot.
"""

from __future__ import annotations

import io
import json
import re

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

MAX_ROWS = 1_048_575  # Excel limit minus the header

_HEAD_FONT = Font(bold=True, color="FFFFFF")
_HEAD_FILL = PatternFill("solid", fgColor="14284B")
_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

TEST_NAMES = {
    "je_balance": "Keseimbangan jurnal",
    "je_risk_screening": "Penyaringan risiko K1–K11",
    "tb_rollforward": "Rollforward TB",
    "gl_running_balance": "Saldo berjalan GL",
    "contra_accounts": "Lawan akun",
}
SHEETS = {  # (test code, finding kind) -> sheet name
    ("je_balance", "unbalanced_journal"): "Jurnal tidak seimbang",
    ("je_risk_screening", "journal"): "Jurnal berisiko",
    ("tb_rollforward", "rollforward"): "Rollforward",
    ("gl_running_balance", "gl_balance"): "Saldo berjalan",
    ("gl_running_balance", "account_conflict"): "Konflik akun",
    ("contra_accounts", "contra_pair"): "Lawan akun",
}
LABELS = {
    "journal_no": "No Jurnal",
    "posting_date": "Tgl Posting",
    "criteria": "Kriteria",
    "criteria_count": "Jumlah Kriteria",
    "debit_total": "Total Debit",
    "debit_accounts": "Akun Debit",
    "credit_accounts": "Akun Kredit",
    "created_by": "User Pembuat",
    "approved_by": "User Penyetuju",
    "description": "Keterangan",
    "source": "Sumber",
    "debit": "Debit",
    "credit": "Kredit",
    "difference": "Selisih",
    "account": "No Akun",
    "accounts": "No Akun",
    "account_name": "Nama Akun",
    "opening": "Saldo Awal",
    "closing": "Saldo Akhir",
    "computed_closing": "Saldo Akhir Hitungan",
    "tb_closing": "Saldo Akhir TB",
    "in_tb": "Ada di TB",
    "status": "Status",
    "lines": "Jumlah Baris",
    "break_count": "Baris Putus",
    "breaks": "Rincian Putus",
    "debit_account": "Akun Debit",
    "debit_name": "Nama Akun Debit",
    "credit_account": "Akun Kredit",
    "credit_name": "Nama Akun Kredit",
    "journal_count": "Jumlah Jurnal",
    "uncertain_count": "Tidak Pasti",
    "debit_share": "Porsi Akun Debit",
    "credit_share": "Porsi Akun Kredit",
    "amount": "Nilai",
    "anomaly": "Anomali",
    "reasons": "Alasan",
    "account_no": "No Akun",
    "transaction_date": "Tgl Transaksi",
    "balance": "Saldo Akhir",
    "row_index": "Baris Data",
}


def _value(v):
    """Cell value: lists joined, nested objects as JSON, text never read as a formula."""
    if isinstance(v, (list, tuple)):
        if any(isinstance(x, (dict, list)) for x in v):
            v = json.dumps(v, ensure_ascii=False, default=str)
        else:
            v = ", ".join(str(x) for x in v)
    elif isinstance(v, dict):
        v = json.dumps(v, ensure_ascii=False, default=str)
    elif isinstance(v, bool):
        v = "Ya" if v else "Tidak"
    if isinstance(v, str):
        return _ILLEGAL.sub("", v)[:32_767]
    return v


def _sheet(wb: Workbook, name: str, columns: list[str], rows) -> None:
    """Table with frozen, filterable header. ``rows``: iterable of value lists."""
    rows = [[_value(v) for v in r] for r in rows][:MAX_ROWS]
    ws = wb.create_sheet(name[:31])
    ws.freeze_panes = "A2"
    for i, c in enumerate(columns):
        longest = max((len(str(r[i])) for r in rows[:200] if r[i] is not None), default=0)
        ws.column_dimensions[get_column_letter(i + 1)].width = min(max(len(c), longest) + 3, 60)
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{len(rows) + 1}"
    head = []
    for c in columns:
        cell = WriteOnlyCell(ws, value=c)
        cell.font, cell.fill = _HEAD_FONT, _HEAD_FILL
        head.append(cell)
    ws.append(head)
    for r in rows:
        out = []
        for v in r:
            cell = WriteOnlyCell(ws, value=v)
            if isinstance(v, str):
                cell.data_type = "s"  # client text starting with "=" stays text
            elif isinstance(v, float):
                cell.number_format = "#,##0.00"
            out.append(cell)
        ws.append(out)


def build_results_xlsx(
    *, meta: list[tuple[str, object]], findings: list[dict], rows: list[dict], id_field: str | None
) -> bytes:
    """Workbook bytes.

    meta: (label, value) lines of the first sheet (client, file, hashes, ...).
    findings: persisted findings in order ``{test_code, severity, summary, row_refs, data}``.
    rows: the run's dataset rows ``{row_index, data}``; the lines of journals flagged by
        je_risk_screening go to sheet "Baris GL". id_field: key of the journal number.
    """
    wb = Workbook(write_only=True)
    summary = [["Info", k, None, v] for k, v in meta]
    groups: dict[tuple[str, str], list[dict]] = {}
    criteria: list[dict] = []
    for f in findings:
        data = f["data"] or {}
        kind = data.get("kind", "")
        if kind == "summary":
            test = TEST_NAMES.get(f["test_code"], f["test_code"])
            summary.append(["Hasil uji", test, f["severity"], f["summary"]])
            criteria = data.get("criteria") or criteria
        else:
            groups.setdefault((f["test_code"], kind), []).append(f)
    for (code, kind), items in groups.items():
        sheet = SHEETS.get((code, kind), code)
        summary.append(["Jumlah temuan", sheet, None, len(items)])
    _sheet(wb, "Ringkasan", ["Bagian", "Uraian", "Tingkat", "Nilai"], summary)

    if criteria:
        _sheet(
            wb,
            "Kriteria K1-K11",
            ["Kode", "Kriteria", "Dipakai", "Jumlah Jurnal", "Nilai Baris", "Catatan"],
            [
                [c["code"], c["label"], c["used"]]
                + ([c["journal_count"], c["line_value"]] if c["used"] else [None, None])
                + [
                    f"Tidak dapat diuji: {c['untestable']}"
                    if c.get("untestable")
                    else None
                    if c["used"]
                    else "Parameter belum diisi"
                ]
                for c in criteria
            ],
        )

    flagged: dict[int, dict] = {}
    for (code, kind), items in groups.items():
        keys = list(dict.fromkeys(k for f in items for k in (f["data"] or {}) if k != "kind"))
        keys = [k for k in keys if k != "top_journals"]  # nested drill-down of the dashboard
        _sheet(
            wb,
            SHEETS.get((code, kind), code),
            ["Tingkat", "Ringkasan", *(LABELS.get(k, k) for k in keys), "Baris Data"],
            (
                [f["severity"], f["summary"], *((f["data"] or {}).get(k) for k in keys)]
                + [f["row_refs"]]
                for f in items
            ),
        )
        if (code, kind) == ("je_risk_screening", "journal"):
            flagged = {ref: f["data"] for f in items for ref in f["row_refs"]}

    if flagged and id_field:
        hit = [r for r in rows if r["row_index"] in flagged]
        keys = [k for k in hit[0]["data"] if k != id_field] if hit else []
        _sheet(
            wb,
            "Baris GL jurnal berisiko",
            ["No Jurnal", "Kriteria", "Baris Data", *(LABELS.get(k, k) for k in keys)],
            (
                [r["data"].get(id_field), flagged[r["row_index"]]["criteria"], r["row_index"]]
                + [r["data"].get(k) for k in keys]
                for r in sorted(hit, key=lambda r: (str(r["data"].get(id_field)), r["row_index"]))
            ),
        )
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
