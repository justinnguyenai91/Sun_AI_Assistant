# -*- coding: utf-8 -*-
"""Shared rule for the new docs_not_received column (KHOAN-WH-COT-CHUANHAP-V2).

The warehouse view adds docs_not_received to every _view_grgi row (design 3258,
GS E264 rule I.Q14): the column counts, per result group, the planned documents
that have not been received/issued even once. A row counts as not received when
its actual_qty is None or 0 and its status is not a cancelled status (code
D019006 / name CANCELLED in lookup.yaml prod_status). The planned status is not
a criterion.

The tests in this package compare new output against old snapshots that lack
the column, so they strip the column before comparing and check it separately
with this independent re-implementation of the rule. One rule lives here only.
"""

CANCELLED_STATUSES = {"D019006", "CANCELLED"}
UNRECEIVED_COLUMN = "docs_not_received"


def not_received(row):
    """True when one normalised row has not been received/issued even once."""
    actual = row.get("actual_qty")
    if actual is not None and actual != 0:
        return False
    return str(row.get("status") or "").strip().upper() not in CANCELLED_STATUSES


def strip_unreceived_row(row):
    """One row without the new column."""
    return {k: v for k, v in row.items() if k != UNRECEIVED_COLUMN}


def strip_unreceived(rows):
    """Rows without the new column (old snapshots have no such column)."""
    return [strip_unreceived_row(r) for r in rows]


def unreceived_matches_rule(rows_in, new_view, old_view):
    """True when every result row carries the rule's count for its group.

    Group keys are taken from the old row (the effective dims); month/date are
    derived from plan_date.
    """
    numeric = {"docs", "plan_qty", "actual_qty", "fulfillment_pct"}
    for out, old in zip(new_view, old_view):
        dims = [k for k in old if k not in numeric]
        count = 0
        for r in rows_in:
            ok = True
            for d in dims:
                if d == "month":
                    value = str(r.get("plan_date") or "")[:7]
                elif d == "date":
                    value = r.get("plan_date")
                else:
                    value = r.get(d, "")
                if value != out[d]:
                    ok = False
                    break
            if ok and not_received(r):
                count += 1
        if out.get(UNRECEIVED_COLUMN) != count:
            return False
    return True


def strip_unreceived_json(text):
    """A result JSON string without the new column, in canonical form.

    Non-JSON input is returned unchanged.
    """
    import json

    try:
        data = json.loads(text)
    except Exception:  # noqa: BLE001 - non-JSON result (EXC:...) stays as-is
        return text

    def strip(value):
        if isinstance(value, dict):
            return {k: strip(v) for k, v in value.items() if k != UNRECEIVED_COLUMN}
        if isinstance(value, list):
            return [strip(v) for v in value]
        return value

    return json.dumps(strip(data), sort_keys=True, default=str, ensure_ascii=True)


def collect_unreceived_values(text):
    """Every docs_not_received value in a result JSON string, in document order."""
    import json

    try:
        data = json.loads(text)
    except Exception:  # noqa: BLE001
        return []
    out = []

    def collect(value):
        if isinstance(value, dict):
            if "docs" in value:
                out.append(value.get(UNRECEIVED_COLUMN))
            for v in value.values():
                collect(v)
        elif isinstance(value, list):
            for v in value:
                collect(v)

    collect(data)
    return out
