"""Isolated adapter for the equipment raw data API (source (ii), design 4.4 section 6 Q2).

The response shape of ``equipment-raw-data/search-v2`` is NOT known yet: it has
never been called. S2 will make about two narrow calls with a developer
account and record the shape (field names and types, no values) in the
TRA-LOI.md of package MUSE-M3-LEAD-44. Until that record exists this adapter
must not guess field names, so ``fetch_raw_serials`` always raises
``EqRawApiUnavailable`` and callers report source (ii) as unavailable for the
API part of a period (never as zero). When the shape is recorded, only this
file (and its test) changes: the contract below is what the rest of the code
depends on.

Contract: ``fetch_raw_serials(factory, equipment_ids, t0, t1)`` returns a
source dict in the scan_compare shape ``{"serials": int, "unlabeled": int,
"manual_rows": int, "manual_qty": number, "dropped_rows": int}`` where
serials is a DISTINCT serial count over the whole equipment set, or raises
``EqRawApiUnavailable`` when the API cannot answer.
"""


class EqRawApiUnavailable(Exception):
    """The equipment raw data API cannot answer (shape unknown or call failed)."""


async def fetch_raw_serials(factory, equipment_ids, t0, t1):
    """Fetch source (ii) counts from the MES equipment raw data API.

    Not implemented on purpose: the response shape is unknown until S2
    records it (see module docstring). Raising is the honest answer; turning
    this into a zero count would fabricate a number.
    """
    raise EqRawApiUnavailable("equipment raw data API response shape is not recorded yet")
