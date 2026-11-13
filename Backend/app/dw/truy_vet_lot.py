# -*- coding: utf-8 -*-
"""KHOAN-76 (7.6) — LOT EXPANSION on mes_core, data layer only (no chat wiring yet).

Pure like truy_vet_serial: it never opens a connection; it receives the caller's
`run(sql, params)` (parameters $1..$n, returns a list of tuple rows in SELECT order;
an empty string counts as NULL, as with psql -A). Every number / set in the result
comes from SQL; this module only re-checks the lot string through
truy_vet_serial._lot_seq (reused, not copied) and derives the sequence-gap flag by
comparing the real sequences SQL returned with the contiguous range 1..max.

Business rules (kho-du-lieu-MES section 1 Q2 + DO-4-1, GS E160/E200):
  * A serial's lot lives in fact_serial_lot (core_94): the label's own lot_no first,
    the print batch's lot_no only when the label's is empty; lot_source says which.
  * "Same lot" = same lot_no AND same model_code — a lot sequence is unique only
    within one model on one day — so serials_in_lot always filters on both.
  * A sequence jump (e.g. 1, 2, 9) is only FLAGGED (flag seq_jump, with the real
    sequence list attached): it usually is a special manual correction. It is never
    an error verdict and the skipped numbers are never claimed to be missing goods.
  * A malformed lot stays verbatim with the khong_dung_dang flag; its date / seq
    stay None — a malformed lot is never parsed into a guessed date.
  * Per-serial defect: the core warehouse exposes NO serial-attributed defect
    column (fact_defect keeps register_mode and a label count, not which label),
    so has_defect is None (unknown), never an invented False. Filed as CAN-S2
    [KHOAN-76]; the last-station / last-scan-time part below IS attributable, from
    fact_scan_all_process (scan_time_vn is already Vietnam time in the warehouse).
"""
from app.dw import truy_vet as tv
from app.dw import truy_vet_serial as tvse

V = tvse.V  # merged two-factory view schema in sun_core; tests pass another schema

_txt = tv._txt
_int = tv._int
_date = tv._date
_dt = tvse._dt

FLAG_MALFORMED = "khong_dung_dang"
FLAG_SEQ_JUMP = "seq_jump"
DEFAULT_LIMIT = 500
MAX_LIMIT = 5000
DEFECT_UNKNOWN_NOTE = ("has_defect=None: the core warehouse has no serial-attributed "
                       "defect column (fact_defect keeps register_mode + label count only)")


class LotError(ValueError):
    pass


def _bool(v):
    if isinstance(v, str):
        return v.strip().lower() in ("t", "true", "yes", "1")
    return bool(v)


# ----------------------------------------------------------------------------- SQL
def sql_lot_of(v=V):
    """$1 factory, $2 serial -> (factory, serial, lot_no, lot_source, model_code,
    lot_date, lot_seq, well_formed) of fact_serial_lot; no row = the serial has no label."""
    return ("SELECT l.factory, l.serial, l.lot_no, l.lot_source, l.model_code, l.lot_date, "
            "l.lot_seq, l.well_formed FROM {v}.fact_serial_lot l "
            "WHERE l.factory = $1::text AND l.serial = $2::text").format(v=v)


def sql_serials_in_lot(v=V):
    """$1 factory, $2 lot_no, $3 model_code, $4 limit -> (serial, last workstation_code,
    last scan_time_vn) for the serials of ONE lot of ONE model (both conditions: a lot
    sequence is unique only within a model). The last station comes from
    fact_scan_all_process, latest scan_time_vn (already Vietnam time) per serial."""
    return ("SELECT l.serial, s.workstation_code, s.scan_time_vn FROM {v}.fact_serial_lot l "
            "LEFT JOIN LATERAL (SELECT a.workstation_code, a.scan_time_vn "
            "FROM {v}.fact_scan_all_process a WHERE a.factory = l.factory AND a.serial_no = l.serial "
            "ORDER BY a.scan_time_vn DESC, a.scan_id DESC LIMIT 1) s ON true "
            "WHERE l.factory = $1::text AND l.lot_no = $2::text AND l.model_code = $3::text "
            "ORDER BY l.serial LIMIT $4::int").format(v=v)


def sql_lot_seqs(v=V):
    """$1 factory, $2 model_code, $3 lot_date -> the real lot_seq values present that day
    for that model (well-formed lots only), ascending."""
    return ("SELECT DISTINCT l.lot_seq FROM {v}.fact_serial_lot l "
            "WHERE l.factory = $1::text AND l.model_code = $2::text AND l.lot_date = $3::date "
            "AND l.well_formed AND l.lot_seq IS NOT NULL ORDER BY l.lot_seq").format(v=v)


# ----------------------------------------------------------------------------- readers
def _lot_record(r):
    lot = _txt(r[2])
    wf = _bool(r[7])
    day, seq = _date(r[5]), _int(r[6])
    parsed_day, parsed_seq = tvse._lot_seq(lot)
    if wf:
        # The warehouse columns are the truth; the shared parser only fills a gap.
        day = day if day is not None else parsed_day
        seq = seq if seq is not None else parsed_seq
    else:
        # A malformed lot is never parsed into a date / sequence, whatever the row says.
        day, seq = None, None
    return {"factory": _txt(r[0]), "serial": _txt(r[1]), "lot_no": lot,
            "lot_source": _txt(r[3]), "model_code": _txt(r[4]), "lot_date": day,
            "lot_seq": seq, "well_formed": wf,
            "flags": [] if wf else [FLAG_MALFORMED]}


def lot_of(factory, run, serial, v=V):
    """One serial -> its lot record (the fact_serial_lot row as a dict), or None when
    the serial has no label in the warehouse (not an error)."""
    factory, serial, _tran = tv.kiem(factory, serial, "serial_no")
    rows = run(sql_lot_of(v), [factory, serial])
    if not rows:
        return None
    return _lot_record(rows[0])


def serials_in_lot(factory, run, lot_no, model_code, limit=DEFAULT_LIMIT, v=V):
    """The serials of one lot of one model, each with its last scanned station and
    last scan time (Vietnam time, as stored). Returns {factory, lot_no, model_code,
    count, limit, serials: [{serial, last_workstation_code, last_scan_time_vn,
    has_defect}], notes}. has_defect is None (unknown) — see the module docstring."""
    factory, lot_no, limit = tv.kiem(factory, lot_no, "lot_no", limit)
    tv._kiem_ma(model_code, "model_code")
    rows = run(sql_serials_in_lot(v), [factory, lot_no, model_code, limit])
    serials = [{"serial": _txt(r[0]), "last_workstation_code": _txt(r[1]),
                "last_scan_time_vn": _dt(r[2]), "has_defect": None} for r in rows]
    return {"factory": factory, "lot_no": lot_no, "model_code": model_code,
            "count": len(serials), "limit": limit, "serials": serials,
            "notes": [DEFECT_UNKNOWN_NOTE]}


def seq_gaps(factory, run, model_code, lot_date, v=V):
    """The real lot sequences of one model on one lot day, plus the jump flag.
    Returns {factory, model_code, lot_date, seqs, has_gap, flags}: has_gap is True
    when the real sequences are not exactly 1..max; the flag is a warning only —
    the skipped numbers are NOT claimed to be missing goods."""
    factory, model_code, _tran = tv.kiem(factory, model_code, "model_code")
    day = _date(lot_date)
    if day is None:
        raise LotError("lot_date phai la ngay hop le: %r" % (lot_date,))
    rows = run(sql_lot_seqs(v), [factory, model_code, day])
    seqs = sorted({s for s in (_int(r[0]) for r in rows) if s is not None})
    has_gap = bool(seqs) and seqs != list(range(1, seqs[-1] + 1))
    return {"factory": factory, "model_code": model_code, "lot_date": day,
            "seqs": seqs, "has_gap": has_gap,
            "flags": [FLAG_SEQ_JUMP] if has_gap else []}
