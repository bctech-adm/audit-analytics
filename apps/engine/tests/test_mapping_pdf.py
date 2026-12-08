import json
from pathlib import Path

import pytest

from audit_engine.mapping.detector import suggest
from audit_engine.mapping.layout import apply_layout, detect_layout
from audit_engine.mapping.reader import read_grids
from audit_engine.mapping.transformer import transform

SEED = Path(__file__).parents[3] / "db" / "seed" / "templates"
GL = json.loads((SEED / "general-ledger.v2.json").read_text(encoding="utf-8"))["fields"]

# x positions: date, journal, account, description left aligned; amounts right aligned
COLS = [40, 110, 170, 220, 430, 520]
HEAD = ["Tanggal", "No Jurnal", "No Akun", "Keterangan", "Debit", "Kredit"]


def make_pdf(path, pages, rules=()):
    """Minimal PDF: pages = [[(x, y, text)]] in Courier 8 (4.8 pt per character)."""
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>",
    ]
    kids = []
    for items in pages:
        ops = [f"BT /F1 8 Tf {x} {y} Td ({t}) Tj ET" for x, y, t in items]
        ops += [f"{x0} {y0} m {x1} {y1} l S" for x0, y0, x1, y1 in rules]
        stream = "\n".join(ops)
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        objs.append(
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]"
            f" /Resources << /Font << /F1 3 0 R >> >> /Contents {len(objs)} 0 R >>"
        )
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offsets = "%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF"
    path.write_bytes(out.encode("latin-1"))
    return path


def line(y, values):
    """Place values in COLS; amounts right aligned to the column start + 60."""
    out = []
    for i, v in enumerate(values):
        if v:
            x = COLS[i] + 60 - 4.8 * len(v) if i >= 4 else COLS[i]
            out.append((x, y, v))
    return out


def ledger_pages():
    page1 = [(40, 750, "BUKU BESAR PT CONTOH")]
    page1 += line(720, HEAD)
    page1 += line(708, ["02/01/2024", "JV1", "1101", "Setoran modal pemegang", "1.000.000,50", "0"])
    page1 += line(699, [None, None, None, "saham tahap satu"])  # wrapped description
    page1 += line(684, ["02/01/2024", "JV1", "3101", "Modal", "0", "1.000.000,50"])
    page1 += [(40, 30, "Halaman 1 dari 2")]
    page2 = [(40, 750, "BUKU BESAR PT CONTOH")]
    page2 += line(720, HEAD)
    page2 += line(708, ["05/01/2024", "JV2", "6101", "Listrik", "250.000,00", "0"])
    page2 += line(696, ["05/01/2024", "JV2", "1101", "Listrik", "0", "250.000,00"])
    page2 += line(684, ["Total", None, None, None, "1.250.000,50", "1.250.000,50"])
    page2 += [(40, 30, "Halaman 2 dari 2")]
    return [page1, page2]


def test_borderless_ledger_over_two_pages(tmp_path):
    p = make_pdf(tmp_path / "gl.pdf", ledger_pages())
    grids, delimiter = read_grids(p)
    layout = detect_layout(grids, delimiter, GL, pdf=True)
    r = apply_layout(grids[""], layout)
    assert r.df.columns == HEAD
    assert r.df.rows() == [
        (
            "02/01/2024",
            "JV1",
            "1101",
            "Setoran modal pemegang saham tahap satu",
            "1.000.000,50",
            "0",
        ),
        ("02/01/2024", "JV1", "3101", "Modal", "0", "1.000.000,50"),
        ("05/01/2024", "JV2", "6101", "Listrik", "250.000,00", "0"),
        ("05/01/2024", "JV2", "1101", "Listrik", "0", "250.000,00"),
    ]
    reasons = [e["reason"] for e in r.excluded]
    assert reasons.count("total") == 1 and reasons.count("repeated_header") == 1
    assert reasons.count("text_only") == 3  # footer 1, title 2, footer 2
    sugs = [s for s in suggest(r.df.columns, r.df.to_dicts(), GL) if s.target_field]
    rules = [
        {"source_column": s.source_column, "target_field": s.target_field, "transform": s.transform}
        for s in sugs
    ]
    out = transform(r.df, rules)
    assert out["debit"].to_list() == ["1000000.5", "0.0", "250000.0", "0.0"]
    assert out["posting_date"][0] == "2024-01-02"


def test_ruled_table(tmp_path):
    ys = [730, 715, 700, 685]
    xs = [35, 105, 165, 215, 425, 515, 600]
    rules = [(xs[0], y, xs[-1], y) for y in ys] + [(x, ys[0], x, ys[-1]) for x in xs]
    items = [(40, 750, "BUKU BESAR")]
    items += line(719, HEAD)
    items += line(704, ["02/01/2024", "JV1", "1101", "Setor", "10,00", None])
    items += line(689, ["02/01/2024", "JV1", "3101", "Setor", None, "10,00"])
    grids, _ = read_grids(make_pdf(tmp_path / "r.pdf", [items], rules))
    assert grids[""] == [
        ["BUKU BESAR"],
        HEAD,
        ["02/01/2024", "JV1", "1101", "Setor", "10,00", None],
        ["02/01/2024", "JV1", "3101", "Setor", None, "10,00"],
    ]


def test_scan_and_damaged_files_are_rejected(tmp_path):
    with pytest.raises(ValueError, match="scan"):
        read_grids(make_pdf(tmp_path / "scan.pdf", [[]]))
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf")
    with pytest.raises(ValueError, match="tidak dapat dibuka"):
        read_grids(bad)
