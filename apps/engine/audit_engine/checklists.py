"""Engagement stages and stage checklists (C1). Pure.

A fixed, versioned SA-based checklist: each item belongs to one stage; its state is a working-paper
entry (kind checklist, ref = item code). Moving to `reporting` with required items of the earlier
stages still open is a warning the caller may override with a logged reason.
"""

from __future__ import annotations

STAGES = ["acceptance", "planning", "risk", "response", "reporting", "archived"]
STAGE_LABELS = {
    "acceptance": "Penerimaan perikatan",
    "planning": "Perencanaan",
    "risk": "Penilaian risiko",
    "response": "Respons risiko",
    "reporting": "Pelaporan",
    "archived": "Arsip",
}
GATED_STAGE = "reporting"
VERSION = "sa-2026.1"
CLOSED = ("done", "na")

RSK_3 = "Risiko signifikan dan risiko kecurangan (termasuk pengabaian pengendalian) diidentifikasi"
# (code, stage, text, SA reference, required)
_ITEMS = [
    ("acc-1", "acceptance", "Independensi dan etika tim perikatan dievaluasi", "SA 220", True),
    ("acc-2", "acceptance", "Penerimaan / keberlanjutan klien dievaluasi", "SA 220", True),
    ("acc-3", "acceptance", "Komunikasi dengan auditor pendahulu (perikatan tahun pertama)",
     "SA 510", False),
    ("acc-4", "acceptance", "Surat perikatan disepakati dan ditandatangani", "SA 210", True),
    ("pln-1", "planning", "Pemahaman entitas dan lingkungannya didokumentasikan", "SA 315", True),
    ("pln-2", "planning", "Materialitas dan materialitas pelaksanaan ditetapkan", "SA 320", True),
    ("pln-3", "planning", "Strategi audit menyeluruh dan rencana audit disusun", "SA 300", True),
    ("pln-4", "planning", "Prosedur analitis tahap perencanaan dilaksanakan", "SA 315", True),
    ("pln-5", "planning", "Diskusi tim tentang kerentanan terhadap kecurangan", "SA 240", True),
    ("rsk-1", "risk", "Risiko salah saji material dinilai per akun dan asersi", "SA 315", True),
    ("rsk-2", "risk", "Pemahaman pengendalian internal yang relevan", "SA 315", True),
    ("rsk-3", "risk", RSK_3, "SA 240", True),
    ("rsk-4", "risk", "Pihak berelasi dan transaksinya diidentifikasi", "SA 550", True),
    ("rsp-1", "response", "Respons atas risiko yang dinilai dirancang dan dilaksanakan", "SA 330",
     True),
    ("rsp-2", "response", "Pengujian ayat jurnal atas pengabaian pengendalian oleh manajemen",
     "SA 240", True),
    ("rsp-3", "response", "Konfirmasi eksternal", "SA 505", False),
    ("rsp-4", "response", "Salah saji yang teridentifikasi dievaluasi (SAD)", "SA 450", True),
    ("rsp-5", "response", "Peristiwa kemudian ditelaah", "SA 560", True),
    ("rsp-6", "response", "Asumsi kelangsungan usaha dievaluasi", "SA 570", True),
    ("rpt-1", "reporting", "Representasi tertulis manajemen diperoleh", "SA 580", True),
    ("rpt-2", "reporting", "Komunikasi dengan pihak yang bertanggung jawab atas tata kelola",
     "SA 260", True),
    ("rpt-3", "reporting", "Penelaahan pengendalian mutu perikatan (bila diwajibkan)", "SA 220",
     False),
    ("rpt-4", "reporting", "Opini dirumuskan dan laporan auditor diterbitkan", "SA 700", True),
]  # fmt: skip
ITEMS: list[dict] = [
    {"code": c, "stage": s, "text": t, "sa": sa, "required": r} for c, s, t, sa, r in _ITEMS
]
ITEM_CODES = {i["code"] for i in ITEMS}


def open_required(statuses: dict[str, str], target: str) -> list[str]:
    """Codes of required items still open that block moving to `target`.

    Only `reporting` (and later) is gated, by the items of the stages before it.
    statuses: {item code: status}; a missing code is open."""
    if STAGES.index(target) < STAGES.index(GATED_STAGE):
        return []
    before = set(STAGES[: STAGES.index(GATED_STAGE)])
    return [
        i["code"]
        for i in ITEMS
        if i["required"] and i["stage"] in before and statuses.get(i["code"]) not in CLOSED
    ]
