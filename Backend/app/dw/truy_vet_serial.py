# -*- coding: utf-8 -*-
"""KHOAN-412 (7.5) — TRUY VET MOT SERIAL -> CHUOI SAN XUAT, tren mes_core.

Thuan nhu truy_vet.py: khong tu mo ket noi, nhan `run(sql, params)` cua nguoi goi (tham so $1..$n,
tra danh sach dong tuple theo thu tu SELECT; chuoi rong coi la NULL nhu psql -A). Moi so / tap trong
ket qua deu tu SQL; module nay chi noi cac buoc va gan ca / nguoi bang ham dung chung.

Luat nghiep vu (de 4.12, GS E167/E168/E169, kho-du-lieu-MES muc 1.I — khong dien giai rong hon):
  * Dau chuoi: line / PO / ma hang tu fact_production_order cua PO tren luot quet; lo = lot_no cua
    chinh nhan (fact_scan_all_process.lot_no da gom t_label.lot_no, rong thi t_label_detail.lot_no).
    Lo = YYMMDD (ngay phat sinh thuc te) + so thu tu; seq > so PO cung ma hang trong ngay -> tra
    nguyen lo kem co `lot_lech`, KHONG tu sua, KHONG ket luan loi.
  * Tram serial da qua theo gio quet VN: fact_scan_all_process.scan_time_vn da la i_scan_time + 7h
    o kho (core_21) — o day khong cong lai.
  * May cua tram chi qua dim_equipment.workstation_id. Tram khong co dong may -> equipment None,
    dich vu noi ro; KHONG suy may cung cong doan.
  * Ca cua tung luot quet: CHI qua app/planner/shift_frame.py (shift_at) tren fact_work_calendar
    (fixed_start_at / fixed_end_at, gio VN). Khong doc i_shift cua luot quet, khong doc start_at
    tho, khong dung ngay quet lam ngay lam viec.
  * Nguoi lam: fact_shift_workforce, cung process cua tram + cung ngay lam viec + cung ma ca cua ca
    o tren; tra ten + ma nhan vien (worker_name / worker_code). Ca va nguoi di qua MOT ham dung
    chung ca_va_nguoi (GS E166). Tai khoan dang nhap tram khong bao gio la nguoi lam: khong cau SQL
    nao o day doc cot tai khoan.
  * DJVN: chi cac line trong DANH SACH KHAI BAO DJVN_SUPPORTED_LINES (truy_vet_serial.yaml,
    chu SP 12/11 Q3: [ASSB, ARMB]; KHONG dung luat hau to) truy vet nhu TMS; line khac ->
    trang_thai 'chua_ho_tro' (chi co tem box o Final, khong mapping box <-> serial; khong suy).
  * So PO trong ngay D = so po_id KHAC NHAU cung model_code co luot quet trong ngay D gio VN
    (scan_time_vn::date, da +7h o kho); KHONG dung plan_date (S2 12/11).
  * E178: fact_scan_all_process chi giu scan_id + cot moi (serial_label_id, lot_no);
    po/tram/process/line lay qua scan_id noi fact_production_scan.
"""
import datetime
import os

import yaml

from app.dw import build_core as bc
from app.dw import truy_vet as tv
from app.planner import shift_frame

V = bc.SUN_CORE_VIEW  # schema view gop hai nha may trong sun_core; test truyen schema khac
DJVN_FACTORY = "DJVN1"
_CFG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "truy_vet_serial.yaml")


def _load_djvn_supported_lines():
    with open(_CFG_PATH, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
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
    process_code, line_id, line_code, po_id, lot_no, scan_type), theo gio quet VN tang dan."""
    return ("SELECT s.scan_time_vn, p.workstation_id, s.workstation_code, p.process_id, s.process_code, "
            "p.line_id, s.line_code, p.po_id, s.lot_no, s.scan_type FROM {v}.fact_scan_all_process s "
            "JOIN {v}.fact_production_scan p ON p.factory = s.factory AND p.scan_id = s.scan_id "
            "WHERE s.factory = $1::text AND s.serial_no = $2::text ORDER BY s.scan_time_vn, s.scan_id").format(v=v)


def sql_po_core(v=V):
    """$1 factory, $2 po_id -> (po_id, po_no, model_code, line_code, plan_date)."""
    return ("SELECT p.po_id, p.po_no, p.model_code, p.line_code, p.plan_date "
            "FROM {v}.fact_production_order p WHERE p.factory = $1::text AND p.po_id = $2::bigint").format(v=v)


def sql_equipment(v=V):
    """$1 factory, $2 bigint[] workstation_id -> (workstation_id, equipment_code, equipment_name).
    May cua tram CHI qua dim_equipment.workstation_id."""
    return ("SELECT e.workstation_id, e.equipment_code, e.equipment_name FROM {v}.dim_equipment e "
            "WHERE e.factory = $1::text AND e.workstation_id = ANY($2::bigint[]) "
            "ORDER BY e.workstation_id, e.equipment_code").format(v=v)


def sql_calendar(v=V):
    """$1 factory, $2 line_id, $3/$4 ngay (date) -> (date, shift, fixed_start_at, fixed_end_at,
    fixed_is_valid, is_valid, excluded, line_id, process_id) cua fact_work_calendar."""
    return ("SELECT c.date, c.shift, c.fixed_start_at, c.fixed_end_at, c.fixed_is_valid, c.is_valid, "
            "c.excluded, c.line_id, c.process_id FROM {v}.fact_work_calendar c "
            "WHERE c.factory = $1::text AND c.line_id = $2::bigint AND c.date BETWEEN $3::date AND $4::date "
            "ORDER BY c.date, c.fixed_start_at").format(v=v)


def sql_workforce(v=V):
    """$1 factory_code, $2 bigint[] process_id, $3/$4 ngay lam viec -> (process_id, work_date,
    shift_code, worker_code, worker_name) cua fact_shift_workforce. Chi hai cot nguoi da duyet."""
    return ("SELECT w.process_id, w.work_date, w.shift_code, w.worker_code, w.worker_name "
            "FROM {v}.fact_shift_workforce w WHERE w.factory = $1::text "
            "AND w.process_id = ANY($2::bigint[]) AND w.work_date BETWEEN $3::date AND $4::date "
            "ORDER BY w.work_date, w.shift_code, w.worker_code").format(v=v)


def sql_po_count(v=V):
    """$1 factory, $2 model_code, $3 ngay D -> so po_id KHAC NHAU cung model_code co luot quet
    trong ngay D gio VN (scan_time_vn::date; cot nay da +7h o kho). KHONG dung plan_date."""
    return ("SELECT count(DISTINCT p.po_id) FROM {v}.fact_scan_all_process s "
            "JOIN {v}.fact_production_scan p ON p.factory = s.factory AND p.scan_id = s.scan_id "
            "JOIN {v}.fact_production_order o ON o.factory = s.factory AND o.po_id = p.po_id "
            "WHERE s.factory = $1::text AND o.model_code = $2::text "
            "AND s.scan_time_vn::date = $3::date").format(v=v)


# ----------------------------------------------------------------------------- ca + nguoi (mot ham dung chung, GS E166)
def ca_va_nguoi(cal_rows, wf_rows, moment, *, line_id=None, process_id=None):
    """Gan mot moc thoi gian (gio VN) vao ca va nguoi duoc phan cong cua ca do.

    cal_rows: dong fact_work_calendar dang dict (khoa cua shift_frame: factory_code, line_id,
    process_id, date, shift, fixed_start_at, fixed_end_at, fixed_is_valid, is_valid, excluded).
    wf_rows: dong fact_shift_workforce dang dict (process_id, work_date, shift_code, worker_code,
    worker_name). Ca chi tu shift_frame.shift_at; nguoi chi khop khi cung process, cung ngay lam
    viec cua ca va cung ma ca. Tra {status, shift, work_date, workers, worker_status}:
    worker_status = 'ok' | 'none' (khong dong phan cong nao o process x ngay do) |
    'code_mismatch' (co phan cong o process x ngay do nhung khac ma ca — hai he ma ca) |
    'no_calendar' (khong lich ca -> khong neu ca, khong neu nguoi)."""
    r = shift_frame.shift_at(cal_rows, moment, line_id=line_id)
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


# ----------------------------------------------------------------------------- chuoi
def _lot_seq(lot):
    """Lo = YYMMDD + so thu tu -> (ngay cua lo, seq) hoac (None, None) khi lo khong dung dang nay."""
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


def chuoi(factory, run, ma, v=V):
    """Mot serial -> chuoi san xuat. Tra dict:
    {trang_thai: 'ok' | 'khong_tim_thay' | 'chua_ho_tro', factory, ma, ten: 'serial_no',
     dau: {line_code, line_id, po_code, model_code, lot_no, lot_seq, po_count, lot_lech},
     buoc: [{scan_time_vn, workstation_code, process_code, line_code, equipment, ca}],
     ly_do (khi trang_thai khac 'ok'), ghi_chu}."""
    factory, ma, _tran = tv.kiem(factory, ma, "serial_no")
    out = {"trang_thai": "ok", "factory": factory, "ma": ma, "ten": "serial_no",
           "dau": None, "buoc": [], "ghi_chu": []}
    rows = run(sql_scans(v), [factory, ma])
    scans = [{"scan_time_vn": _dt(r[0]), "workstation_id": _int(r[1]), "workstation_code": _txt(r[2]),
              "process_id": _int(r[3]), "process_code": _txt(r[4]), "line_id": _int(r[5]),
              "line_code": _txt(r[6]), "po_id": _int(r[7]), "lot_no": _txt(r[8]), "scan_type": _txt(r[9])}
             for r in rows]
    scans = [s for s in scans if s["scan_time_vn"] is not None]
    if not scans:
        out["trang_thai"] = "khong_tim_thay"
        out["ly_do"] = "khong co luot quet nao cua serial '%s' o %s" % (ma, factory)
        return out
    first = scans[0]
    po = None
    if first["po_id"] is not None:
        got = run(sql_po_core(v), [factory, first["po_id"]])
        if got:
            r = got[0]
            po = {"id": _int(r[0]), "code": _txt(r[1]), "model_code": _txt(r[2]), "line_code": _txt(r[3])}
    line_code = (po or {}).get("line_code") or first["line_code"]
    lot = first["lot_no"]
    lot_day, lot_seq = _lot_seq(lot)
    po_count = None
    if lot_seq is not None and po and po.get("model_code"):
        got = run(sql_po_count(v), [factory, po["model_code"], lot_day])
        po_count = _int(got[0][0]) if got else None
    out["dau"] = {"line_code": line_code, "line_id": first["line_id"],
                  "po_code": (po or {}).get("code"), "model_code": (po or {}).get("model_code"),
                  "lot_no": lot, "lot_seq": lot_seq, "po_count": po_count,
                  "lot_lech": bool(lot_seq is not None and po_count is not None and lot_seq > po_count)}
    if factory == DJVN_FACTORY and str(line_code or "") not in DJVN_SUPPORTED_LINES:
        out["trang_thai"] = "chua_ho_tro"
        out["ly_do"] = ("line %s chua ho tro truy vet serial: chi co tem box o Final, "
                        "khong co mapping box <-> serial" % (line_code or "?"))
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
                for r in run(sql_calendar(v), [factory, first["line_id"], d0, d1])]
    proc_ids = sorted({s["process_id"] for s in scans if s["process_id"] is not None})
    wf_rows = [{"process_id": _int(r[0]), "work_date": _date(r[1]), "shift_code": _txt(r[2]),
                "worker_code": _txt(r[3]), "worker_name": _txt(r[4])}
               for r in run(sql_workforce(v), [factory, proc_ids, min(days) - datetime.timedelta(days=1),
                                               max(days)])] if proc_ids else []
    for s in scans:
        ca = ca_va_nguoi(cal_rows, wf_rows, s["scan_time_vn"], line_id=first["line_id"],
                         process_id=s["process_id"])
        out["buoc"].append({"scan_time_vn": s["scan_time_vn"], "workstation_id": s["workstation_id"],
                            "workstation_code": s["workstation_code"], "process_id": s["process_id"],
                            "process_code": s["process_code"], "line_code": s["line_code"],
                            "equipment": eq.get(s["workstation_id"]), "ca": ca})
    return out
