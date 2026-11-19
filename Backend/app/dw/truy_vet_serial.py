# -*- coding: utf-8 -*-
"""KHOAN-412 (7.5) — TRACE ONE SERIAL -> ITS PRODUCTION CHAIN, on mes_core.

Pure like truy_vet.py: it never opens a connection; it receives the caller's `run(sql, params)`
(parameters $1..$n, returns a list of tuple rows in SELECT order; an empty string counts as NULL,
as with psql -A). Every number / set in the result comes from SQL; this module only joins the
steps and attaches shift / workers through one shared function.

Business rules (spec 4.12, GS E167/E168/E169, kho-du-lieu-MES section 1.I — no broader reading):
  * Chain head: line / PO / model from fact_production_order of the PO on the scan; lot = the
    label's own lot_no (fact_scan_all_process.lot_no already merges t_label.lot_no, falling back
    to t_label_detail.lot_no). Lot = YYMMDD (the actual occurrence day) + a sequence number;
    seq > the number of POs of the same model that day -> return the lot unchanged with the
    `lot_mismatch` flag, never auto-fix it, never conclude it is an error.
  * Stations the serial passed, in VN scan order: fact_scan_all_process.scan_time_vn is already
    i_scan_time + 7h in the warehouse (core_21) — it is NOT added again here.
  * A station's equipment only through dim_equipment.workstation_id. A station with no equipment
    row -> equipment None, the service says so; never infer equipment of the same process.
  * The shift of each scan: ONLY through app/planner/shift_frame.py (shift_at) on
    fact_work_calendar (fixed_start_at / fixed_end_at, VN time). Never read the scan's i_shift,
    never read the raw start_at, never use the scan day as the work day.
  * Workers: fact_shift_workforce, same process as the station + same work day + same shift code
    as the shift above; return worker name + employee code (worker_name / worker_code). Shift and
    workers go through ONE shared function shift_and_workers (GS E166). A station login account is
    never a worker: no SQL here reads an account column.
  * DJVN: only lines in the DECLARED list DJVN_SUPPORTED_LINES (truy_vet_serial.yaml, product
    owner 12/11 Q3: [ASSB, ARMB]; NO suffix rule) trace like TMS; any other line -> status
    'unsupported' (only box labels at Final, no box <-> serial mapping; never infer one).
  * PO count of day D = the number of DISTINCT po_id of the same model_code with a scan on day D
    in VN time (scan_time_vn::date, already +7h in the warehouse); plan_date is never used
    (S2 12/11).
  * E178: fact_scan_all_process keeps only scan_id + the new columns (serial_label_id, lot_no);
    po / station / process / line come through the scan_id join to fact_production_scan.
  * KHOAN-412-DOC-V1 (a): that join is a LEFT JOIN — fact_production_scan keeps only the
    final step, so a mid-station scan has no row there. Its workstation / process /
    line codes still come from fact_scan_all_process itself, while workstation_id /
    process_id / line_id / po_id are NULL for that scan; later steps say so instead
    of guessing, and the scan itself is never dropped.
"""
import datetime
import os

from app import yaml_chat
from app.dw import build_core as bc
from app.dw import truy_vet as tv
from app.planner import shift_frame

V = bc.SUN_CORE_VIEW  # merged two-factory view schema in sun_core; tests pass another schema
DJVN_FACTORY = "DJVN1"
_CFG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "truy_vet_serial.yaml")


def _load_djvn_supported_lines():
    with open(_CFG_PATH, encoding="utf-8") as f:
        cfg = yaml_chat.nap_chat(f) or {}
    return tuple(str(x).strip() for x in (cfg.get("djvn_supported_lines") or []) if str(x).strip())


DJVN_SUPPORTED_LINES = _load_djvn_supported_lines()


class TruyVetSerialError(ValueError):
    pass


_txt = tv._txt
_int = tv._int
_date = tv._date


# ----------------------------------------------------------------------------- SQL
def sql_scans(v=V):
    """$1 factory, $2 serial_no -> (scan_time_vn, workstation_id, workstation_code, process_id,
    process_code, line_id, line_code, po_id, lot_no, scan_type), in ascending VN scan time."""
    return ("SELECT s.scan_time_vn, p.workstation_id, s.workstation_code, p.process_id, s.process_code, "
            "p.line_id, s.line_code, p.po_id, s.lot_no, s.scan_type FROM {v}.fact_scan_all_process s "
            "LEFT JOIN {v}.fact_production_scan p ON p.factory = s.factory AND p.scan_id = s.scan_id "
            "WHERE s.factory = $1::text AND s.serial_no = $2::text ORDER BY s.scan_time_vn, s.scan_id").format(v=v)


def sql_po_core(v=V):
    """$1 factory, $2 po_id -> (po_id, po_no, model_code, line_code, plan_date)."""
    return ("SELECT p.po_id, p.po_no, p.model_code, p.line_code, p.plan_date "
            "FROM {v}.fact_production_order p WHERE p.factory = $1::text AND p.po_id = $2::bigint").format(v=v)


def sql_equipment(v=V):
    """$1 factory, $2 bigint[] workstation_id -> (workstation_id, equipment_code, equipment_name).
    A station's equipment ONLY through dim_equipment.workstation_id."""
    return ("SELECT e.workstation_id, e.equipment_code, e.equipment_name FROM {v}.dim_equipment e "
            "WHERE e.factory = $1::text AND e.workstation_id = ANY($2::bigint[]) "
            "ORDER BY e.workstation_id, e.equipment_code").format(v=v)


def sql_calendar(v=V):
    """$1 factory, $2 line_id, $3/$4 dates -> (date, shift, fixed_start_at, fixed_end_at,
    fixed_is_valid, is_valid, excluded, line_id, process_id) of fact_work_calendar."""
    return ("SELECT c.date, c.shift, c.fixed_start_at, c.fixed_end_at, c.fixed_is_valid, c.is_valid, "
            "c.excluded, c.line_id, c.process_id FROM {v}.fact_work_calendar c "
            "WHERE c.factory = $1::text AND c.line_id = $2::bigint AND c.date BETWEEN $3::date AND $4::date "
            "ORDER BY c.date, c.fixed_start_at").format(v=v)


def sql_workforce(v=V):
    """$1 factory_code, $2 bigint[] process_id, $3/$4 work dates -> (process_id, work_date,
    shift_code, worker_code, worker_name) of fact_shift_workforce. Only the two approved person columns."""
    return ("SELECT w.process_id, w.work_date, w.shift_code, w.worker_code, w.worker_name "
            "FROM {v}.fact_shift_workforce w WHERE w.factory = $1::text "
            "AND w.process_id = ANY($2::bigint[]) AND w.work_date BETWEEN $3::date AND $4::date "
            "ORDER BY w.work_date, w.shift_code, w.worker_code").format(v=v)


def sql_po_count(v=V):
    """$1 factory, $2 model_code, $3 day D -> number of DISTINCT po_id of the same model with a
    scan on day D in VN time (scan_time_vn::date; that column is already +7h in the warehouse).
    plan_date is never used."""
    return ("SELECT count(DISTINCT p.po_id) FROM {v}.fact_scan_all_process s "
            "JOIN {v}.fact_production_scan p ON p.factory = s.factory AND p.scan_id = s.scan_id "
            "JOIN {v}.fact_production_order o ON o.factory = s.factory AND o.po_id = p.po_id "
            "WHERE s.factory = $1::text AND o.model_code = $2::text "
            "AND s.scan_time_vn::date = $3::date").format(v=v)


# ----------------------------------------------------------------------------- shift + workers (one shared function, GS E166)
def shift_and_workers(cal_rows, wf_rows, moment, *, line_id=None, process_id=None, day_start=None):
    """Attach one moment (VN time) to its shift and to the workers assigned to that shift.

    cal_rows: fact_work_calendar rows as dicts (the shift_frame keys: factory_code, line_id,
    process_id, date, shift, fixed_start_at, fixed_end_at, fixed_is_valid, is_valid, excluded).
    wf_rows: fact_shift_workforce rows as dicts (process_id, work_date, shift_code, worker_code,
    worker_name). The shift comes only from shift_frame.shift_at; a worker matches only on the
    same process, the shift's work date and the same shift code. Returns
    {status, shift, work_date, workers, worker_status}:
    worker_status = 'ok' | 'none' (no assignment row for that process x day) |
    'code_mismatch' (assignments exist for that process x day but under another shift code —
    two shift-code systems) | 'no_calendar' (no shift calendar -> name neither shift nor workers).

    Law C (GS E719): when the caller also read the Factory Configuration day start
    (`day_start`, the (hour, source) pair of dem_serial_service.factory_day_start), the K1
    start of a neighbouring no-calendar day is passed to shift_at, and a moment at or after
    the capped counting end is no longer attached to the previous shift: it falls in the
    next day's K1 frame, which this module does not name, so it reports 'no_calendar' like
    a moment with no calendar at all. Without `day_start` the owner law of 31/10 is unchanged."""
    k1_next = None
    when = _dt(moment)
    if when is not None and when.tzinfo is not None:
        when = when.replace(tzinfo=None)
    if day_start is not None and when is not None:
        for frame_day in (when.date() - datetime.timedelta(days=1), when.date()):
            k1_next = shift_frame.law_c_k1_start(day_start, cal_rows, frame_day, line_id=line_id)
            if k1_next is not None:
                break
    r = shift_frame.shift_at(cal_rows, moment, line_id=line_id, next_day_k1_start=k1_next)
    if (k1_next is not None and when is not None and r["status"] == shift_frame.STATUS_OK
            and r["end"] is not None and when >= r["end"]):
        return {"status": shift_frame.STATUS_NO_CALENDAR, "shift": None, "work_date": None,
                "workers": [], "worker_status": "no_calendar"}
    out = {"status": r["status"], "shift": r["shift"], "work_date": r["work_date"],
           "workers": [], "worker_status": None}
    if r["status"] != shift_frame.STATUS_OK or not r["shift"] or not r["work_date"]:
        out["worker_status"] = "no_calendar" if r["status"] == shift_frame.STATUS_NO_CALENDAR else None
        return out
    wd = datetime.date.fromisoformat(r["work_date"])
    same = [w for w in wf_rows if w.get("process_id") == process_id and w.get("work_date") == wd]
    hit = [w for w in same if w.get("shift_code") == r["shift"]]
    out["workers"] = [{"worker_code": w.get("worker_code"), "worker_name": w.get("worker_name")} for w in hit]
    out["worker_status"] = "ok" if hit else ("code_mismatch" if same else "none")
    return out


# ----------------------------------------------------------------------------- chain
def _lot_seq(lot):
    """Lot = YYMMDD + sequence -> (lot day, seq), or (None, None) when the lot is not in that shape."""
    s = str(lot or "").strip()
    if len(s) < 7 or not s[:6].isdigit() or not s[6:].isdigit():
        return None, None
    try:
        day = datetime.date(2000 + int(s[:2]), int(s[2:4]), int(s[4:6]))
    except ValueError:
        return None, None
    return day, int(s[6:])


def _dt(v):
    if isinstance(v, datetime.datetime):
        return v
    if isinstance(v, str) and v:
        return datetime.datetime.fromisoformat(v)
    return None


def serial_chain(factory, run, ma, v=V, day_start=None):
    """One serial -> its production chain. Returns a dict:
    {status: 'ok' | 'not_found' | 'unsupported', factory, serial_no, code_kind: 'serial_no',
     header: {line_code, line_id, po_code, model_code, lot_no, lot_seq, po_count, lot_mismatch},
     steps: [{scan_time_vn, workstation_code, process_code, line_code, equipment, shift}],
     reason (when status is not 'ok'), notes}."""
    factory, ma, _tran = tv.kiem(factory, ma, "serial_no")
    out = {"status": "ok", "factory": factory, "serial_no": ma, "code_kind": "serial_no",
           "header": None, "steps": [], "notes": []}
    rows = run(sql_scans(v), [factory, ma])
    scans = [{"scan_time_vn": _dt(r[0]), "workstation_id": _int(r[1]), "workstation_code": _txt(r[2]),
              "process_id": _int(r[3]), "process_code": _txt(r[4]), "line_id": _int(r[5]),
              "line_code": _txt(r[6]), "po_id": _int(r[7]), "lot_no": _txt(r[8]), "scan_type": _txt(r[9])}
             for r in rows]
    scans = [s for s in scans if s["scan_time_vn"] is not None]
    if not scans:
        out["status"] = "not_found"
        out["reason"] = "no scan of serial '%s' at %s" % (ma, factory)
        return out
    first = scans[0]
    # KHOAN-412-DOC-V1 (a): the PO comes from the first scan (in time order) that
    # has one — a mid-station scan has no fact_production_scan row, so its po_id
    # is NULL and must not hide the PO of a later scan. No scan with a PO -> no PO.
    po = None
    for _s in scans:
        if _s["po_id"] is not None:
            got = run(sql_po_core(v), [factory, _s["po_id"]])
            if got:
                r = got[0]
                po = {"id": _int(r[0]), "code": _txt(r[1]), "model_code": _txt(r[2]), "line_code": _txt(r[3])}
            break
    line_code = (po or {}).get("line_code") or first["line_code"]
    # The chain line id is the first non-NULL one: the calendar is fetched once
    # for the chain's line, and a leading mid-station scan must not lose the shift.
    chain_line_id = next((s["line_id"] for s in scans if s["line_id"] is not None), None)
    lot = first["lot_no"]
    lot_day, lot_seq = _lot_seq(lot)
    po_count = None
    if lot_seq is not None and po and po.get("model_code"):
        got = run(sql_po_count(v), [factory, po["model_code"], lot_day])
        po_count = _int(got[0][0]) if got else None
    out["header"] = {"line_code": line_code, "line_id": chain_line_id,
                  "po_code": (po or {}).get("code"), "model_code": (po or {}).get("model_code"),
                  "lot_no": lot, "lot_seq": lot_seq, "po_count": po_count,
                  "lot_mismatch": bool(lot_seq is not None and po_count is not None and lot_seq > po_count)}
    if factory == DJVN_FACTORY and str(line_code or "") not in DJVN_SUPPORTED_LINES:
        out["status"] = "unsupported"
        out["reason"] = ("line %s does not support serial trace yet: only box labels at Final, "
                        "no box <-> serial mapping" % (line_code or "?"))
        return out
    ws_ids = sorted({s["workstation_id"] for s in scans if s["workstation_id"] is not None})
    eq = {}
    if ws_ids:
        for r in run(sql_equipment(v), [factory, ws_ids]):
            eq.setdefault(_int(r[0]), {"code": _txt(r[1]), "name": _txt(r[2])})
    days = [s["scan_time_vn"].date() for s in scans]
    d0, d1 = min(days) - datetime.timedelta(days=1), max(days) + datetime.timedelta(days=1)
    cal_rows = [{"factory_code": factory, "date": _date(r[0]), "shift": _txt(r[1]),
                 "fixed_start_at": _dt(r[2]), "fixed_end_at": _dt(r[3]), "fixed_is_valid": bool(r[4]),
                 "is_valid": bool(r[5]), "excluded": bool(r[6]), "line_id": _int(r[7]),
                 "process_id": _int(r[8])}
                for r in run(sql_calendar(v), [factory, chain_line_id, d0, d1])]
    proc_ids = sorted({s["process_id"] for s in scans if s["process_id"] is not None})
    wf_rows = [{"process_id": _int(r[0]), "work_date": _date(r[1]), "shift_code": _txt(r[2]),
                "worker_code": _txt(r[3]), "worker_name": _txt(r[4])}
               for r in run(sql_workforce(v), [factory, proc_ids, min(days) - datetime.timedelta(days=1),
                                               max(days)])] if proc_ids else []
    for s in scans:
        shift_info = shift_and_workers(cal_rows, wf_rows, s["scan_time_vn"], line_id=chain_line_id,
                         process_id=s["process_id"], day_start=day_start)
        out["steps"].append({"scan_time_vn": s["scan_time_vn"], "workstation_id": s["workstation_id"],
                            "workstation_code": s["workstation_code"], "process_id": s["process_id"],
                            "process_code": s["process_code"], "line_code": s["line_code"],
                            "equipment": eq.get(s["workstation_id"]), "shift": shift_info})
    return out
