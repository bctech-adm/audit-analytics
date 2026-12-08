"""KKP Uji Jurnal (journal-entry testing working paper) as .xlsx. Pure: inputs -> bytes.

Layout follows docs/sample data/Contoh Isian KKP Uji Jurnal: JE-0 memo, JE-1 process
understanding (auditor input), JE-2 integrity +
rollforward, JE-3 screening, JE-4/JE-5 attribute testing (auditor input), JE-6 findings
register (auditor input), Data_GL with K1–K11 flags, Legenda. Analytics come from a finished
audit run; yellow cells are for the auditor.
"""

from __future__ import annotations

import io
from datetime import date, datetime

import polars as pl
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.worksheet import Worksheet

from audit_engine.je1 import ASPECTS as JE1_ASPECTS
from audit_engine.je1 import EVIDENCE as JE1_EVIDENCE
from audit_engine.tests.je_risk_screening import CODES, CRITERIA, screen_lines

MONEY = "#,##0;(#,##0);-"
TITLE = Font(bold=True, size=13)
BOLD = Font(bold=True)
HEAD_FILL = PatternFill("solid", fgColor="1F3864")
HEAD_FONT = Font(bold=True, color="FFFFFF")
INPUT_FILL = PatternFill("solid", fgColor="FFF2CC")  # yellow: auditor input
AUTO_FILL = PatternFill("solid", fgColor="DDEBF7")  # light blue: computed flags
ERR_FONT = Font(bold=True, color="C00000")
WRAP = Alignment(wrap_text=True, vertical="top")
ATTRS = ["A. Dok. Pendukung", "B. Otorisasi", "C. Akun & Periode Tepat", "D. Nilai Akurat",
         "E. Rasional Bisnis"]  # fmt: skip
TICKS = '"✓,✗,N/A"'
TABLE_ROWS = 50  # pre-formatted input rows in JE-4/5/6


def _title(ws: Worksheet, title: str, note: str = "") -> None:
    ws["A1"] = title
    ws["A1"].font = TITLE
    if note:
        ws["A2"] = note
        ws["A2"].alignment = WRAP
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=8)
        ws.row_dimensions[2].height = 32


def _header(ws: Worksheet, row: int, labels: list[str]) -> None:
    for i, label in enumerate(labels, 1):
        c = ws.cell(row, i, label)
        c.fill, c.font, c.alignment = HEAD_FILL, HEAD_FONT, WRAP


def _kv(ws: Worksheet, row: int, label: str, value, money: bool = False, inp: bool = False):
    ws.cell(row, 1, label).font = BOLD
    c = ws.cell(row, 2, value)
    c.alignment = WRAP
    if money:
        c.number_format = MONEY
    if inp:
        c.fill = INPUT_FILL
    return c


def _widths(ws: Worksheet, widths: list[int]) -> None:
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _dropdown(ws: Worksheet, formula: str, ref: str) -> None:
    dv = DataValidation(type="list", formula1=formula, allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(ref)


def _summary(findings: list[dict]) -> dict:
    return next((f["data"] for f in findings if f["data"].get("kind") == "summary"), {})


def _of_kind(findings: list[dict], kind: str) -> list[dict]:
    return [f["data"] for f in findings if f["data"].get("kind") == kind]


def build_kkp_je(
    *,
    engagement: dict,
    gl: pl.DataFrame,
    gl_roles: dict,
    findings: dict[str, list[dict]],
    screening_params: dict,
    provenance: dict,
    workpaper: dict[str, list[dict]] | None = None,
    evidence: list[dict] | None = None,
    tickmarks: dict | None = None,
) -> bytes:
    """Build the KKP workbook.

    engagement: client_name, period_start, period_end, balance_date, overall_materiality,
        performance_materiality.
    gl: the run's GL frame (typed, with row_index); gl_roles: its template roles.
    findings: persisted findings of the run by test_code, each ``{severity, summary, data}``.
    screening_params: the je_risk_screening params recorded on the run.
    provenance: run_id, filename, file_sha256, dataset_sha256, tb_dataset_sha256, generated_at.
    workpaper: current auditor entries by kind (memo, je1, je_test, topside, finding, signoff),
        each ``{ref, data}``; filled into JE-0/1/4/5/6 instead of leaving the yellow cells empty.
    evidence: attachments linked to JE-4/5/6 refs; given → a "Bukti" sheet lists them.
    tickmarks: A3 legend, marks and cross-refs (reports.tickmarks); given → a "Tick mark" column
        on JE-4/5/6 and the engagement legend + cross-refs on "Legenda".
    """
    from audit_engine.reports.tickmarks import legend_section, marks_text

    wb = Workbook()
    bal = _summary(findings.get("je_balance", []))
    rf_sum = _summary(findings.get("tb_rollforward", []))
    scr = _summary(findings.get("je_risk_screening", []))
    journals = _of_kind(findings.get("je_risk_screening", []), "journal")
    wp = workpaper or {}
    memo = (wp.get("memo") or [{"data": {}}])[0]["data"]

    _je0(wb.active, engagement, bal, rf_sum, scr, provenance, memo, wp.get("signoff", []))
    _je1(wb.create_sheet("JE-1"), wp.get("je1", []))
    _je2(wb.create_sheet("JE-2"), bal, findings)
    if findings.get("gl_running_balance"):
        _je2b(wb.create_sheet("JE-2B"), findings["gl_running_balance"])
    _je3(wb.create_sheet("JE-3"), scr, screening_params)
    _je3b(wb.create_sheet("JE-3B"), findings.get("contra_accounts", []))
    _je4(
        wb.create_sheet("JE-4"),
        journals,
        scr.get("priority_min_criteria", 2),
        wp.get("je_test", []),
    )
    _je5(wb.create_sheet("JE-5"), memo, wp.get("topside", []))
    _je6(wb.create_sheet("JE-6"), wp.get("finding", []))
    if tickmarks is not None:  # last column of each table: marks per item
        for name, kind, hrow, col, refcol in (("JE-4", "je_test", 9, 20, 2),
                                              ("JE-5", "topside", 11, 18, 2),
                                              ("JE-6", "finding", 8, 12, 1)):  # fmt: skip
            ws = wb[name]
            c = ws.cell(hrow, col, "Tick mark")
            c.fill, c.font, c.alignment = HEAD_FILL, HEAD_FONT, WRAP
            ws.column_dimensions[c.column_letter].width = 24
            r = hrow + 1
            while ws.cell(r, refcol).value not in (None, ""):
                ws.cell(r, col, marks_text(tickmarks, f"{kind}:{ws.cell(r, refcol).value}"))
                r += 1
    if evidence is not None:
        from audit_engine.reports.evidence import evidence_sheet

        evidence_sheet(wb.create_sheet("Bukti"), evidence)
    _data_gl(wb.create_sheet("Data_GL"), gl, gl_roles, screening_params)
    _legend(wb.create_sheet("Legenda"))
    if tickmarks is not None:
        legend_section(wb["Legenda"], 17, tickmarks)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _fmt_date(d) -> str:
    if isinstance(d, (date, datetime)):
        return d.strftime("%d/%m/%Y")
    return str(d or "")


def _je0(ws, eng, bal, rf, scr, prov, memo, signoffs) -> None:
    ws.title = "JE-0"
    _title(ws, "KERTAS KERJA UJI JURNAL", "JE-0 — Memo Ringkasan")
    _kv(ws, 4, "Nama Klien", eng["client_name"])
    _kv(
        ws, 5, "Periode Audit", f"{_fmt_date(eng['period_start'])} – {_fmt_date(eng['period_end'])}"
    )
    _kv(ws, 6, "Tanggal Neraca", _fmt_date(eng["balance_date"]))
    _kv(ws, 7, "Materialitas Keseluruhan (Rp)", eng.get("overall_materiality"), money=True)
    _kv(ws, 8, "Materialitas Pelaksanaan (Rp)", eng.get("performance_materiality"), money=True)
    _kv(ws, 9, "Indeks KK Penilaian Risiko Terkait", memo.get("risk_ref") or None, inp=True)

    ws["A11"] = "TUJUAN & CAKUPAN"
    ws["A11"].font = BOLD
    _kv(ws, 12, "Tujuan prosedur", "Merespons risiko pengabaian pengendalian oleh manajemen "
        "(management override) sesuai SA 240, dengan menguji ketepatan jurnal yang dicatat di "
        "buku besar dan penyesuaian lain dalam penyusunan laporan keuangan.")  # fmt: skip
    _kv(ws, 13, "Cakupan", memo.get("scope") or None, inp=True)

    ws["A15"] = "SUMBER DATA & PENDEKATAN"
    ws["A15"].font = BOLD
    _kv(ws, 16, "Sistem / aplikasi", memo.get("system") or None, inp=True)
    _kv(ws, 17, "Nama file data GL", prov.get("filename"))
    _kv(ws, 18, "Tanggal ekstraksi & diekstrak oleh", memo.get("extraction") or None, inp=True)
    _kv(ws, 19, "Alat analitik", memo.get("analytics_tool") or None, inp=True)
    _kv(ws, 20, "Pendekatan", memo.get("approach") or None, inp=True)
    _kv(ws, 21, "SHA-256 file asli (otomatis)", prov.get("file_sha256"))
    _kv(ws, 22, "SHA-256 dataset GL (diverifikasi saat run)", prov.get("dataset_sha256"))
    _kv(ws, 23, "SHA-256 dataset TB", prov.get("tb_dataset_sha256") or "— (TB tidak diunggah)")
    _kv(ws, 24, "ID audit run", prov.get("run_id"))
    _kv(ws, 25, "Dihasilkan", prov.get("generated_at"))

    ws["A27"] = "RINGKASAN HASIL (otomatis)"
    ws["A27"].font = BOLD
    _kv(ws, 28, "Jumlah nomor jurnal dalam populasi", bal.get("journal_count"))
    if bal.get("derived_journal_count"):
        _kv(ws, 26, "Catatan nomor jurnal", f"{bal['derived_journal_count']} nomor jurnal (AUTO-…) "
            "dibentuk sistem karena data klien tidak memuat No Jurnal; keseimbangan per jurnal "
            "bergantung pada aturan pengelompokan yang dikonfirmasi auditor.")  # fmt: skip
    _kv(ws, 29, "Kesimpulan integritas data (JE-2)", "='JE-2'!B12")
    _kv(ws, 30, "Kesimpulan rollforward (JE-2)", "='JE-2'!B13")
    _kv(ws, 31, "Jurnal terkena ≥1 kriteria risiko (JE-3)", scr.get("flagged_journals"))
    _kv(ws, 32, f"Jurnal terkena ≥{scr.get('priority_min_criteria', 2)} kriteria (prioritas)",
        scr.get("priority_journals"))  # fmt: skip
    _kv(ws, 33, "Jurnal diuji (JE-4)", "='JE-4'!B4")
    _kv(ws, 34, "Jurnal top-side / konsolidasi diuji (JE-5)", "='JE-5'!B8")
    _kv(ws, 35, "Jumlah temuan (JE-6)", "='JE-6'!B4")
    _kv(ws, 36, "Temuan berupa indikasi kecurangan (JE-6)", "='JE-6'!B6")

    ws["A38"] = "KESIMPULAN"
    ws["A38"].font = BOLD
    _kv(ws, 39, "Kesimpulan auditor", memo.get("conclusion") or None, inp=True)
    ws.row_dimensions[39].height = 60

    _header(ws, 41, ["PENYUSUNAN & REVIEW", "Nama / Paraf", "Tanggal"])
    for i, who in enumerate(["Disusun oleh", "Direviu oleh (Senior)", "Direviu oleh (Manajer)",
                             "Direviu oleh (Partner)", "Direviu oleh (EQR, jika ada)"]):  # fmt: skip
        ws.cell(42 + i, 1, who)
        ws.cell(42 + i, 2).fill = INPUT_FILL
        ws.cell(42 + i, 3).fill = INPUT_FILL
    roles = ["prepared", "senior", "manager", "partner", "eqr"]
    for so in signoffs:
        if so["ref"] in roles:
            r = 42 + roles.index(so["ref"])
            stale = " (kedaluwarsa - ada perubahan sesudah paraf)" if so.get("stale") else ""
            ws.cell(r, 2, so["data"]["name"] + stale)
            ws.cell(r, 3, so["data"]["date"])
    _widths(ws, [44, 80, 14])


def _je1(ws, entries: list[dict]) -> None:
    _title(ws, "JE-1 — Pemahaman Proses Jurnal & Pengendaliannya",
           "Didokumentasikan dari inquiry dan walkthrough. Bagian ini menjadi dasar penentuan "
           "karakteristik \"jurnal tidak biasa\" (JE-3) dan penilaian risiko pengabaian "
           "pengendalian oleh manajemen.")  # fmt: skip
    _header(ws, 4, ["No", "Aspek", "Uraian Hasil Pemahaman", "Sumber Bukti",
                    "Pihak Diwawancarai (Nama / Jabatan / Tgl)", "Ada Kelemahan?", "Ref. KK"])  # fmt: skip
    by_ref = {e["ref"]: e["data"] for e in entries}
    end = 4 + len(JE1_ASPECTS)
    for r, (ref, aspect) in enumerate(JE1_ASPECTS.items(), 5):
        d = by_ref.get(ref, {})
        vals = [int(ref), aspect, d.get("description"), d.get("evidence"), d.get("interviewee"),
                d.get("weakness"), d.get("wp_ref")]  # fmt: skip
        for k, v in enumerate(vals, 1):
            c = ws.cell(r, k, v if v not in ("", None) else None)
            c.alignment = WRAP
            if k > 2:
                c.fill = INPUT_FILL
    _dropdown(ws, '"' + ",".join(JE1_EVIDENCE) + '"', f"D5:D{end}")
    _dropdown(ws, '"Ya,Tidak"', f"F5:F{end}")
    ws.freeze_panes = "C5"
    _widths(ws, [5, 40, 70, 14, 30, 12, 12])


def _je2(ws, bal, findings) -> None:
    _title(ws, "JE-2 — Perolehan Data & Uji Kelengkapan Populasi",
           "Dihitung otomatis dari data GL dan TB yang diunggah. Konvensi saldo: debit (+), "
           "kredit (–).")  # fmt: skip
    ws["A3"] = "A. UJI INTEGRITAS DATA"
    ws["A3"].font = BOLD
    _kv(ws, 4, "Total Debit (Rp)", bal.get("total_debit"), money=True)
    _kv(ws, 5, "Total Kredit (Rp)", bal.get("total_credit"), money=True)
    _kv(ws, 6, "Selisih Debit – Kredit (Rp)", bal.get("difference"), money=True)
    _kv(ws, 7, "Jumlah baris data", bal.get("row_count"))
    _kv(ws, 8, "Jumlah nomor jurnal unik", bal.get("journal_count"))
    _kv(ws, 9, "Tanggal posting paling awal", bal.get("first_posting"))
    _kv(ws, 10, "Tanggal posting paling akhir", bal.get("last_posting"))
    _kv(ws, 11, "Jurnal tidak seimbang (Dr ≠ Cr per nomor jurnal)", bal.get("unbalanced_count"))
    bal_f = next((f for f in findings.get("je_balance", []) if f["data"].get("kind") == "summary"),
                 None)  # fmt: skip
    _kv(ws, 12, "Kesimpulan integritas data", bal_f["summary"] if bal_f else "Belum diuji")
    rf_f = next(
        (f for f in findings.get("tb_rollforward", []) if f["data"].get("kind") == "summary"), None
    )
    _kv(ws, 13, "Kesimpulan rollforward",
        rf_f["summary"] if rf_f else "Tidak dapat diuji: TB belum tersedia. Kelengkapan populasi GL belum terbukti.")  # fmt: skip
    gl_f = next((f for f in findings.get("gl_running_balance", [])
                 if f["data"].get("kind") == "summary"), None)  # fmt: skip
    if gl_f:
        _kv(ws, 14, "Saldo berjalan GL (bukan pengganti TB)", f"{gl_f['summary']} (rincian: JE-2B)")
    for r in (12, 13):
        f = bal_f if r == 12 else rf_f
        if f and f["severity"] == "error":
            ws.cell(r, 2).font = ERR_FONT

    ws["A15"] = "B. ROLLFORWARD SALDO PER AKUN (TB awal + mutasi = TB akhir)"
    ws["A15"].font = BOLD
    cols = ["No Akun", "Nama Akun", "Saldo Awal (TB awal periode)", "Mutasi Debit (GL)",
            "Mutasi Kredit (GL)", "Saldo Akhir Hitungan", "Saldo Akhir per TB", "Selisih",
            "Penjelasan Selisih"]  # fmt: skip
    _header(ws, 16, cols)
    rows = _of_kind(findings.get("tb_rollforward", []), "rollforward")
    r = 17
    for d in rows:
        vals = [d["account"], d["account_name"], d["opening"], d["debit"], d["credit"],
                d["computed_closing"], d["tb_closing"], d["difference"]]  # fmt: skip
        for i, v in enumerate(vals, 1):
            c = ws.cell(r, i, v)
            if i >= 3:
                c.number_format = MONEY
        if abs(d["difference"] or 0) >= 1 or not d["in_tb"]:
            ws.cell(r, 8).font = ERR_FONT
        ws.cell(r, 9).fill = INPUT_FILL
        r += 1
    if rows:
        ws.cell(r, 1, "TOTAL").font = BOLD
        for i in range(3, 9):
            col = get_column_letter(i)
            c = ws.cell(r, i, f"=SUM({col}17:{col}{r - 1})")
            c.number_format, c.font = MONEY, BOLD
    _widths(ws, [44, 34, 20, 20, 20, 20, 20, 16, 40])


def _je2b(ws, findings: list[dict]) -> None:
    _title(ws, "JE-2B — Konsistensi Saldo Berjalan Buku Besar",
           "Saldo sebelumnya + debit – kredit = saldo akhir, per akun. Hanya membuktikan "
           "konsistensi di dalam file klien; tidak menggantikan rollforward ke TB.")  # fmt: skip
    _kv(ws, 3, "Kesimpulan", next(f["summary"] for f in findings if f["data"]["kind"] == "summary"))
    _header(ws, 5, ["No Akun", "Nama Akun", "Saldo Awal (tersirat)", "Mutasi Debit",
                    "Mutasi Kredit", "Saldo Akhir", "Status", "Baris Putus",
                    "Penjelasan Auditor"])  # fmt: skip
    label = {"ok": "Konsisten", "reordered": "Urutan berubah, lengkap", "break": "Putus"}
    r = 6
    for d in _of_kind(findings, "gl_balance"):
        vals = [", ".join(d["accounts"]), d["account_name"], d["opening"], d["debit"],
                d["credit"], d["closing"], label[d["status"]], d["break_count"]]  # fmt: skip
        for i, v in enumerate(vals, 1):
            c = ws.cell(r, i, v)
            if 3 <= i <= 6:
                c.number_format = MONEY
        if d["status"] == "break":
            ws.cell(r, 7).font = ERR_FONT
        if d["status"] != "ok":
            ws.cell(r, 9).fill = INPUT_FILL
        r += 1
    conflicts = [f for f in findings if f["data"]["kind"] == "account_conflict"]
    if conflicts:
        ws.cell(r + 1, 1, "KONFLIK NOMOR / NAMA AKUN").font = BOLD
        for i, f in enumerate(conflicts, r + 2):
            ws.cell(i, 1, f["summary"])
            ws.cell(i, 9).fill = INPUT_FILL
    _widths(ws, [20, 40, 22, 22, 22, 22, 24, 12, 50])


def _je3(ws, scr, p) -> None:
    _title(ws, "JE-3 — Kriteria Risiko & Hasil Penyaringan",
           "Kriteria dikaitkan dengan penilaian risiko kecurangan klien (SA 240). Jumlah & nilai "
           "dihitung otomatis dari flag K1–K11 per baris di Data_GL.")  # fmt: skip
    _header(ws, 3, ["PARAMETER PENYARINGAN", "Nilai"])
    pairs = "; ".join(
        f"Dr {x['debit_prefix']}* – Cr {x['credit_prefix']}* ({x.get('label', '')})"
        for x in p.get("account_pairs", [])
    )
    params = [
        ("Awalan no. akun pendapatan (K1)", ", ".join(p.get("revenue_prefixes", []))),
        ("Awal window akhir periode (K2)", p.get("window_start")),
        ("Akhir window / setelah tutup buku (K2)", p.get("window_end")),
        ("User tidak biasa (K3)", ", ".join(p.get("unusual_users", []))),
        ("Kelipatan angka bulat (Rp) (K5)", p.get("round_multiple")),
        ("Awalan no. akun estimasi (K7)", ", ".join(p.get("estimate_prefixes", []))),
        ("Materialitas pelaksanaan (Rp) (K9)", p.get("performance_materiality")),
        ("Kombinasi akun tidak lazim (K10)", pairs),
        ("Lawan akun anomali (K11)", _k11_params(p)),
    ]
    for i, (k, v) in enumerate(params, 4):
        _kv(ws, i, k, v if v not in ("", None) else "— (kriteria tidak dipakai)",
            money=isinstance(v, (int, float)))  # fmt: skip
    _kv(ws, 13, "Jurnal terkena ≥1 kriteria", scr.get("flagged_journals"))
    _kv(ws, 14, f"Jurnal terkena ≥{scr.get('priority_min_criteria', 2)} kriteria — prioritas uji "
        "100%", scr.get("priority_journals"))  # fmt: skip

    ws["A16"] = "HASIL PENYARINGAN PER KRITERIA"
    ws["A16"].font = BOLD
    _header(ws, 17, ["Kode", "Kriteria", "Dipakai?", "Jumlah Jurnal", "Nilai Baris Terkena (Rp)",
                     "Alasan Risiko / Catatan"])  # fmt: skip
    for i, c in enumerate(scr.get("criteria", []), 18):
        ws.cell(i, 1, c["code"])
        ws.cell(i, 2, c["label"])
        ws.cell(i, 3, "Ya" if c["used"] else "Tidak")
        ws.cell(i, 6).fill = INPUT_FILL
        if c.get("untestable"):  # no count: 0 would read as "tested, nothing found"
            ws.cell(i, 4, "Tidak dapat diuji").font = ERR_FONT
            ws.cell(i, 6, f"Tidak dapat diuji: {c['untestable']}")
            continue
        ws.cell(i, 4, c["journal_count"])
        ws.cell(i, 5, c["line_value"]).number_format = MONEY
        if c["code"] == "K11" and c["used"]:
            ws.cell(i, 6, "Cakupan dan keterbatasan uji: lihat JE-3B")
    _widths(ws, [44, 60, 10, 14, 24, 50])


def _k11_params(p: dict) -> str:
    parts = []
    if p.get("contra_max_journals"):
        parts.append(
            f"Jarang: ≤{p['contra_max_journals']} jurnal dan "
            f"≤{p.get('contra_max_share', 0.05):.1%} jurnal kedua akun"
        )
    if p.get("contra_rule_set") == "id-1":
        if amap := p.get("account_map"):
            text = f"Aturan baku standar Indonesia (id-1), {len(amap)} akun dipetakan"
            if off := p.get("disabled_rules"):
                text += "; dinonaktifkan: " + "; ".join(
                    f"Dr {r['debit']} – Cr {r['credit']} ({r['reason']})" for r in off
                )
            parts.append(text)
    elif cats := p.get("account_categories"):
        parts.append(
            "Aturan baku, kategori: " + "; ".join(f"{k} {', '.join(v)}" for k, v in cats.items())
        )
    return ". ".join(parts)


def _je3b(ws, findings: list[dict]) -> None:
    _title(ws, "JE-3B — Lawan Akun Anomali",
           "Pasangan akun debit–kredit yang jarang di GL klien atau tidak lazim menurut aturan "
           "baku. Dihitung otomatis; penilaian diisi auditor.")  # fmt: skip
    s = _summary(findings)
    if not s:
        _kv(ws, 4, "Kesimpulan", "Belum diuji pada run ini")
        _widths(ws, [44, 60])
        return
    _kv(ws, 4, "Kesimpulan", next(f["summary"] for f in findings if f["data"] is s))
    _kv(ws, 5, "Jumlah pasangan akun", s["pair_count"])
    flagged = s["anomaly_count"]
    if s["untestable"]:
        flagged = "Tidak dapat diuji"
    elif not (s["rarity_used"] or s["rules_used"]):
        flagged = "Tidak dipakai"
    _kv(ws, 6, "Pasangan anomali", flagged)
    _kv(ws, 7, "Pasangan tanpa cukup riwayat untuk uji kejarangan", s["unjudged_pair_count"])
    _kv(ws, 8, "Jurnal tanpa lawan akun (satu sisi)", s["no_contra_journals"])
    rules = "Dipakai"
    if not s["rules_used"]:
        rules = "Tidak dipakai: kategori akun belum diisi"
    elif not s["rules_apply"]:
        rules = "Tidak dapat diuji: kategori akun tidak cocok dengan akun di GL"
    elif s.get("unmapped_account_count"):  # absent in runs from before the account map
        rules += (
            f"; {s['unmapped_account_count']} dari {s['account_count']} akun belum dipetakan "
            f"({s['unmapped_value_share']:.1%} nilai) dan tidak dinilai aturan"
        )
    _kv(ws, 9, "Aturan baku", rules)
    _kv(ws, 10, "Catatan", "Tidak pasti = jurnal dengan beberapa akun di kedua sisi; nilai "
        "dialokasikan proporsional. Aturan baku pada jurnal tidak pasti tidak memicu K11.")  # fmt: skip
    if s["derived_journal_count"]:
        _kv(ws, 11, "Catatan nomor jurnal", f"{s['derived_journal_count']} nomor jurnal (AUTO-…) "
            "dibentuk sistem; pasangan akun bergantung pada aturan pengelompokan.")  # fmt: skip
    _header(ws, 13, ["Akun Debit", "Nama Akun Debit", "Akun Kredit", "Nama Akun Kredit",
                     "Jumlah Jurnal", "Jurnal Tidak Pasti", "Nilai (Rp)", "Alasan",
                     "Jurnal (maks. 20 terbesar)", "Penilaian Auditor"])  # fmt: skip
    rows = [d for d in _of_kind(findings, "contra_pair") if d["anomaly"]]
    for r, d in enumerate(rows, 14):
        vals = [d["debit_account"], d["debit_name"], d["credit_account"], d["credit_name"],
                d["journal_count"], d["uncertain_count"], d["amount"], "; ".join(d["reasons"]),
                ", ".join(j["journal_no"] for j in d["top_journals"])]  # fmt: skip
        for k, v in enumerate(vals, 1):
            ws.cell(r, k, v)
        ws.cell(r, 7).number_format = MONEY
        ws.cell(r, 10).fill = INPUT_FILL
    _widths(ws, [44, 34, 14, 34, 14, 14, 20, 44, 50, 40])


def _je4(ws, journals: list[dict], prio: int, tests: list[dict]) -> None:
    _title(ws, "JE-4 — Pengujian Jurnal Terpilih",
           f"Pemilihan berbasis risiko (targeted selection). Jurnal yang terkena ≥{prio} kriteria "
           "diprioritaskan untuk diuji 100% (sudah terisi otomatis, urut jumlah kriteria). "
           "Isi atribut A–E dengan ✓ / ✗ / N/A.")  # fmt: skip
    by_no = {t["ref"]: t["data"] for t in tests}
    rows = [j for j in journals if j["criteria_count"] >= prio]
    listed = {j["journal_no"] for j in rows}
    for ref, d in by_no.items():  # tested journals below the priority threshold
        if ref not in listed:
            snap = d.get("snapshot", {})
            rows.append({**snap, "journal_no": ref, "debit_total": snap.get("value")})
    end = 9 + max(TABLE_ROWS, len(rows))
    _kv(ws, 4, "Jumlah jurnal diuji", f"=COUNTA(B10:B{end})")
    _kv(ws, 5, "Total nilai diuji (Rp)", f"=SUM(F10:F{end})", money=True)
    _kv(
        ws, 6, "Cakupan atas total debit populasi", "=IFERROR(B5/'JE-2'!B4,0)"
    ).number_format = "0.0%"
    _kv(ws, 7, "Jumlah pengecualian", f'=COUNTIF(R10:R{end},"Pengecualian")')
    cols = ["No", "No Jurnal", "Tgl Posting", "Akun Debit", "Akun Kredit", "Nilai (Rp)",
            "Kriteria Terkena (K1–K11)", "User Pembuat", "Penyetuju", *ATTRS,
            "Reversal Awal Periode Berikut?", "Dokumen Diperiksa / Keterangan", "Ref. KK Akun",
            "Hasil (auto)", "Ref. Temuan (JE-6)"]  # fmt: skip
    _header(ws, 9, cols)
    for i, j in enumerate(rows):
        r = 10 + i
        vals = [i + 1, j["journal_no"], j.get("posting_date"),
                ", ".join(j.get("debit_accounts") or []), ", ".join(j.get("credit_accounts") or []),
                j.get("debit_total"), ", ".join(j.get("criteria") or []),
                j.get("created_by"), j.get("approved_by")]  # fmt: skip
        t = by_no.get(j["journal_no"])
        if t:
            a = t.get("attributes", {})
            vals += [*(a.get(k) for k in "ABCDE"), t.get("reversal"), t.get("documents"),
                     t.get("wp_ref"), None, t.get("finding_ref")]  # fmt: skip
        for k, v in enumerate(vals, 1):
            if k != 18 and v not in (None, ""):
                ws.cell(r, k, v)
        ws.cell(r, 6).number_format = MONEY
    for r in range(10, end + 1):
        for k in range(10, 18):  # J..Q auditor input; R = formula
            ws.cell(r, k).fill = INPUT_FILL
        ws.cell(r, 19).fill = INPUT_FILL
        ws.cell(r, 18, f'=IF(B{r}="","",IF(COUNTIF(J{r}:N{r},"✗")>0,"Pengecualian",'
                f'IF(COUNTA(J{r}:N{r})=5,"Memuaskan","Belum selesai")))')  # fmt: skip
    _dropdown(ws, TICKS, f"J10:N{end}")
    _dropdown(ws, '"Ya,Tidak"', f"O10:O{end}")
    _widths(ws, [5, 12, 12, 24, 24, 16, 22, 12, 12, 10, 10, 10, 10, 10, 12, 50, 14, 14, 12])


def _je5(ws, memo: dict, topside: list[dict]) -> None:
    _title(ws, "JE-5 — Jurnal Penyesuaian Akhir Periode, Top-side & Konsolidasi",
           "Jurnal di luar GL sistem tidak tertangkap di Data_GL. Minta daftar lengkapnya dari "
           "klien dan uji dengan atribut yang sama seperti JE-4.")  # fmt: skip
    _kv(
        ws,
        4,
        "Laba sebelum pajak per TB sistem (Rp)",
        memo.get("profit_per_tb"),
        money=True,
        inp=True,
    )
    _kv(ws, 5, "Penyesuaian top-side / konsolidasi – net ke laba (Rp)", memo.get("topside_net"),
        money=True, inp=True)  # fmt: skip
    _kv(ws, 6, "Laba sebelum pajak per laporan keuangan (Rp)", memo.get("profit_per_fs"), money=True,
        inp=True)  # fmt: skip
    _kv(ws, 7, "Selisih (harus nol)", "=B4+B5-B6", money=True)
    end = 11 + TABLE_ROWS
    _kv(ws, 8, "Jumlah jurnal diuji", f"=COUNTA(B12:B{end})")
    _kv(ws, 9, "Jumlah pengecualian", f'=COUNTIF(P12:P{end},"Pengecualian")')
    _header(ws, 11, ["No", "No Jurnal / Ref", "Jenis", "Uraian", "Akun Debit", "Akun Kredit",
                     "Nilai (Rp)", "Dibuat oleh", "Disetujui oleh", *ATTRS, "Keterangan",
                     "Hasil (auto)", "Ref. Temuan (JE-6)"])  # fmt: skip
    for r in range(12, end + 1):
        for k in [*range(1, 16), 17]:
            ws.cell(r, k).fill = INPUT_FILL
        ws.cell(r, 7).number_format = MONEY
        ws.cell(r, 16, f'=IF(B{r}="","",IF(COUNTIF(J{r}:N{r},"✗")>0,"Pengecualian",'
                f'IF(COUNTA(J{r}:N{r})=5,"Memuaskan","Belum selesai")))')  # fmt: skip
    for i, t in enumerate(topside):
        d, a = t["data"], t["data"].get("attributes", {})
        vals = [i + 1, t["ref"], d.get("type"), d.get("description"), d.get("debit_account"),
                d.get("credit_account"), d.get("amount"), d.get("made_by"), d.get("approved_by"),
                *(a.get(k) for k in "ABCDE"), d.get("notes"), None, d.get("finding_ref")]  # fmt: skip
        for k, v in enumerate(vals, 1):
            if k != 16 and v not in (None, ""):
                ws.cell(12 + i, k, v)
    _dropdown(ws, '"Penyesuaian akhir periode,Top-side,Reklasifikasi,Eliminasi konsolidasi"',
              f"C12:C{end}")  # fmt: skip
    _dropdown(ws, TICKS, f"J12:N{end}")
    _widths(ws, [5, 14, 20, 40, 22, 22, 16, 14, 14, 10, 10, 10, 10, 10, 40, 14, 12])


def _je6(ws, findings: list[dict]) -> None:
    _title(ws, "JE-6 — Ringkasan Temuan & Tindak Lanjut",
           "Indikasi kecurangan: evaluasi dampaknya terhadap penilaian risiko dan keandalan "
           "representasi manajemen; komunikasikan ke TCWG (SA 240/260).")  # fmt: skip
    end = 8 + TABLE_ROWS
    _kv(ws, 4, "Jumlah temuan", f"=COUNTA(D9:D{end})")
    _kv(ws, 5, "Total salah saji (Rp)", f"=SUM(F9:F{end})", money=True)
    _kv(ws, 6, "Temuan indikasi kecurangan", f'=COUNTIF(E9:E{end},"Indikasi kecurangan")')
    _header(ws, 8, ["No", "Ref. Jurnal", "Indeks Sumber", "Uraian Temuan", "Kategori",
                    "Nilai Salah Saji (Rp)", "Asersi Terdampak", "Tindak Lanjut",
                    "Dikomunikasikan via", "Tanggapan Manajemen", "Status"])  # fmt: skip
    for r in range(9, end + 1):
        for k in range(1, 12):
            ws.cell(r, k).fill = INPUT_FILL
        ws.cell(r, 6).number_format = MONEY
    for i, f in enumerate(findings):
        d = f["data"]
        vals = [f["ref"], d.get("journal_ref"), d.get("source"), d.get("description"),
                d.get("category"), d.get("misstatement"), d.get("assertions"), d.get("follow_up"),
                d.get("communicated_via"), d.get("management_response"), d.get("status")]  # fmt: skip
        for k, v in enumerate(vals, 1):
            if v not in (None, ""):
                ws.cell(9 + i, k, v)
    _dropdown(ws, '"JE-4,JE-5,Lainnya"', f"C9:C{end}")
    _dropdown(ws, '"Salah saji,Defisiensi pengendalian,Indikasi kecurangan,Lainnya"', f"E9:E{end}")
    _dropdown(ws, '"SAD – usulan koreksi (SA 450),Management letter (SA 265),'
              'Komunikasi TCWG (SA 260/240),Tidak perlu"', f"I9:I{end}")  # fmt: skip
    _dropdown(ws, '"Terbuka,Selesai"', f"K9:K{end}")
    _widths(ws, [5, 12, 12, 60, 22, 18, 30, 50, 28, 40, 10])


def _data_gl(ws, gl: pl.DataFrame, roles: dict, params: dict) -> None:
    lines = screen_lines(gl, roles, params).sort("row_index")
    src = [
        ("No Jurnal", "id"), ("Tgl Transaksi", "transaction_date"), ("Tgl Posting", "date"),
        ("No Akun", "account"), ("Nama Akun", "account_name"), ("Debit", "debit"),
        ("Kredit", "credit"), ("Keterangan", "description"), ("User Pembuat", "created_by"),
        ("User Penyetuju", "approved_by"), ("Sumber (Manual/Otomatis)", "source"),
    ]  # fmt: skip
    labels = dict(CRITERIA)
    flag_cols = [f"{c} {labels[c][:28]}" for c in CODES]
    _header(ws, 1, [s for s, _ in src] + ["Nilai Baris (auto)", *flag_cols, "Jml Kriteria"])
    cols = [roles.get(role) for _, role in src]
    data = lines.select(
        *[pl.col(c) if c else pl.lit(None).alias(f"__blank{i}") for i, c in enumerate(cols)],
        "line_value",
        *CODES,
        "criteria_count",
    )
    n_src = len(src)
    for r, row in enumerate(data.iter_rows(), 2):
        for k, v in enumerate(row, 1):
            c = ws.cell(r, k, v)
            if k in (6, 7, n_src + 1):
                c.number_format = MONEY
            elif k in (2, 3) and v is not None:
                c.number_format = "dd/mm/yyyy"
            if k > n_src:
                c.fill = AUTO_FILL
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = f"A1:{get_column_letter(n_src + len(CODES) + 2)}{max(2, data.height + 1)}"
    _widths(ws, [12, 12, 12, 9, 30, 16, 16, 36, 12, 12, 12, 16] + [9] * (len(CODES) + 1))


def _legend(ws) -> None:
    ws["A1"] = "Legenda Tick Mark & Atribut Pengujian"
    ws["A1"].font = TITLE
    _header(ws, 3, ["Kode", "Arti", "Jenis"])
    rows = [
        ("✓", "Sesuai / diperiksa tanpa pengecualian", "Tick mark"),
        ("✗", "Pengecualian – lihat JE-6", "Tick mark"),
        ("N/A", "Tidak relevan untuk jurnal ini", "Tick mark"),
        ("A", "Dokumen pendukung ada dan memadai (kontrak, faktur, memo perhitungan)", "Atribut"),
        ("B", "Diotorisasi oleh pejabat berwenang sesuai matriks otorisasi", "Atribut"),
        ("C", "Akun dan periode tepat sesuai SAK dan pisah batas", "Atribut"),
        ("D", "Nilai akurat – dihitung ulang / dicocokkan ke dokumen", "Atribut"),
        ("E", "Rasional bisnis wajar – dikonfirmasi ke pihak selain pembuat jurnal", "Atribut"),
        ("Kuning", "Sel input yang diisi auditor", "Warna"),
        ("Biru muda", "Kolom flag otomatis di Data_GL (jangan ditimpa)", "Warna"),
    ]
    for i, row in enumerate(rows, 4):
        for k, v in enumerate(row, 1):
            ws.cell(i, k, v)
    ws["A13"].fill = INPUT_FILL
    ws["A14"].fill = AUTO_FILL
    _widths(ws, [12, 80, 12])
