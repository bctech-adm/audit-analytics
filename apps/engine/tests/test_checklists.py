"""C1 stage gate: moving to reporting needs every required pre-reporting item closed."""

from audit_engine.checklists import ITEMS, STAGES, open_required

REQUIRED_BEFORE = [i["code"] for i in ITEMS
                   if i["required"] and STAGES.index(i["stage"]) < STAGES.index("reporting")]  # fmt: skip


def test_codes_unique_and_stages_known():
    assert len({i["code"] for i in ITEMS}) == len(ITEMS)
    assert {i["stage"] for i in ITEMS} <= set(STAGES)


def test_earlier_stages_are_not_gated():
    assert open_required({}, "planning") == []
    assert open_required({}, "response") == []


def test_reporting_lists_open_required_items():
    assert open_required({}, "reporting") == REQUIRED_BEFORE
    statuses = {c: "done" for c in REQUIRED_BEFORE}
    statuses["acc-1"] = "na"
    statuses["pln-2"] = "open"
    assert open_required(statuses, "reporting") == ["pln-2"]
    assert open_required(statuses, "archived") == ["pln-2"]


def test_optional_and_reporting_items_do_not_block():
    statuses = {c: "done" for c in REQUIRED_BEFORE}
    assert open_required(statuses, "reporting") == []  # acc-3, rsp-3, rpt-* still open
