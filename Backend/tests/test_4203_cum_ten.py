# -*- coding: utf-8 -*-
"""KHOAN-4203-CUM-TEN-SUA-V1 (GS E529/E534/E544): CT-1811-01 — an ask-back
for the missing time window (khung_gio) whose reply ticket carries ONLY a
concrete window: no reference to the previous question, no object. The
name phrase of the waiting question (station 'Plasma Cleaning 1') is saved
in previous_question.params and loaded back as doi_tuong_cho, but the old
gate in cho_bo_sung.apply_ticket treated the window-only ticket as a new
question, so the turn asked 'Which machine...?' again.

Law (GS E544): the window-only ticket merges only when every other gate
already passes (waiting item unexpired, same factory, kind data, same
tool, waiting slot is khung_gio, ticket fills that slot with a concrete
window) and it names NO object; the merge fills doi_tuong from the waiting
question and rewrites no ticket field, tham_chieu_cau_truoc included.

Integration harness mirrors test_e201_ask_back_context (its head is exec'd
below, the pattern test_e201_station_suggest uses for its e2e case): fake
selector tickets scripted by hand, fake MES / catalogue. The catalogue is
replaced with two one-machine stations. Hangul uses unicode escapes.
Unit cases call apply_ticket directly for the reverse gates.

Run: cd Backend && python3 tests/test_4203_cum_ten.py
"""
import os
import sys
from datetime import timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "test_e201_ask_back_context.py"), encoding="utf-8").read()
CUT = SRC.index("\ntry:\n    logging")
NS = {"__name__": "e201ctx4203", "__file__": os.path.join(HERE, "test_e201_ask_back_context.py")}
exec(compile(SRC[:CUT], "test_e201_ask_back_context(head)", "exec"), NS)  # noqa: S102
# E624: pin the VN clock to 10:00 on the current VN day so this file does
# not depend on the machine time: before 06:00 the morning shift frame is
# not open yet and the "from this morning to now" turn takes another branch.
_GIO_VN_4203 = NS["gio_vn"]
_REAL_BAY_GIO_4203 = _GIO_VN_4203.bay_gio
_REAL_HOM_NAY_4203 = _GIO_VN_4203.hom_nay
_FIXED_NOW_4203 = _REAL_BAY_GIO_4203().replace(hour=10, minute=0, second=0, microsecond=0)
_FIXED_DAY_4203 = _FIXED_NOW_4203.date()
_GIO_VN_4203.bay_gio = lambda now=None: _FIXED_NOW_4203 if now is None else _REAL_BAY_GIO_4203(now)
_GIO_VN_4203.hom_nay = lambda now=None: _FIXED_DAY_4203 if now is None else _REAL_HOM_NAY_4203(now)

check = NS["check"]
ask = NS["ask"]
_reset = NS["_reset"]
_rec = NS["_rec"]
_win = NS["_win"]
_frame = NS["_intraday_frame"]
fs = NS["fs"]
tt = NS["tt"]
SCAN_ROWS = NS["SCAN_ROWS"]
MES_ROWS = NS["MES_ROWS"]

PLASMA_ST = [{"nguyen_van": "Plasma Cleaning 1", "loai": "may"}]
LASER_ST = [{"nguyen_van": "Laser Cut 1", "loai": "may"}]
_MACHINES = [
    {"factory": "TMS", "equipment_code": "TMS-023-0001", "equipment_name": "PC1-010",
     "equipment_class_name": "Plasma Cleaning M/C", "state": "RUNNING",
     "workstation_name": "Plasma Cleaning 1"},
    {"factory": "TMS", "equipment_code": "TMS-099-0009", "equipment_name": "LS9-010",
     "equipment_class_name": "Laser M/C", "state": "RUNNING",
     "workstation_name": "Laser Cut 1"},
]


async def _my_machines(factory):
    return [dict(m) for m in _MACHINES]


def _l1():
    return fs.data("dem_serial", {"factory": "TMS"}, doi_tuong=PLASMA_ST)


def _l2(phrase):
    return fs.data("dem_serial", {"factory": "TMS", "time_window": _win("dau_ca", phrase)},
                   period=_frame("dau_ca", phrase), tham_chieu_cau_truoc=False)


def _l2_laser(phrase):
    t = _l2(phrase)
    t["khung"]["doi_tuong"] = LASER_ST
    return t


KO_L1 = "Plasma Cleaning 1\uc744 \ud1b5\uacfc\ud55c \uc2dc\ub9ac\uc5bc \uc218\ub294?"
KO_L2 = "\uc624\ub298 \uc544\uce68\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0"
TICKETS = {
    "how many serials passed through Plasma Cleaning 1?": _l1(),
    "from this morning to now": _l2("from this morning to now"),
    "bao nhieu so serial di qua Plasma Cleaning 1?": _l1(),
    "tu sang gio": _l2("tu sang gio"),
    KO_L1: _l1(),
    KO_L2: _l2(KO_L2),
    "from this morning to now at Laser Cut 1": _l2_laser("from this morning to now"),
}


def reply_for(q):
    return TICKETS.get(q)


def _rows(b):
    return (b.get("planner_result") or {}).get("data") or []


def _ct(tag, sid, q1, q2):
    _reset(sid)
    SCAN_ROWS[0] = NS["_scan_rows"](3)
    MES_ROWS[0] = NS["_prod_rows"]()
    c1, b1 = ask(q1, reply_for, sid)
    check("%s L1 asks khung_gio (%s %s)" % (tag, c1, b1.get("missing")),
          c1 == 200 and b1.get("missing") == ["khung_gio"]
          and _rec(sid, 0).get("asked_back_missing") == ["khung_gio"])
    c2, b2 = ask(q2, reply_for, sid)
    rows = _rows(b2)
    check("%s L2 does not ask machine again (%s %s)" % (tag, c2, b2.get("missing")),
          c2 == 200 and (b2.get("intent") or {}).get("source") == "dem_serial"
          and b2.get("missing") != ["may"])
    check("%s L2 counts the waiting station machine (%s)" % (tag, rows),
          len(rows) == 1 and rows[0].get("may") == "TMS-023-0001"
          and rows[0].get("so_serial") == 3)
    check("%s L2 record keeps 'Plasma Cleaning 1' (%s)" % (tag, _rec(sid, 1).get("doi_tuong")),
          any("plasma cleaning 1" in str(d.get("nguyen_van") or "").lower()
              for d in (_rec(sid, 1).get("doi_tuong") or []) if isinstance(d, dict)))


def _ct_laser():
    sid = "c4203-laser"
    _reset(sid)
    SCAN_ROWS[0] = NS["_scan_rows"](3)
    MES_ROWS[0] = NS["_prod_rows"]()
    ask("how many serials passed through Plasma Cleaning 1?", reply_for, sid)
    c2, b2 = ask("from this morning to now at Laser Cut 1", reply_for, sid)
    rows = _rows(b2)
    check("DIFF L2 naming another station runs that station, no inheritance (%s %s)" % (c2, rows),
          c2 == 200 and len(rows) == 1 and rows[0].get("may") == "TMS-099-0009")

# ---- unit layer: apply_ticket gates for the reverse cases ----
from app.planner import cho_bo_sung as CB  # noqa: E402

BAY_GIO = NS["gio_vn"].bay_gio()
FROM = "2026-10-21T08:00:00+07:00"
TO = "2026-10-21T09:30:00+07:00"


def _muc(**kw):
    d = {"tool": "dem_serial", "cau_goc": "count serials through Plasma Cleaning 1",
         "thieu": "khung_gio", "luc": BAY_GIO.isoformat()}
    d.update(kw)
    return d


def _tk(tool="dem_serial", kind="data", ref=False, window=True, doi_tuong=None, missing=None):
    khung = {"tham_chieu_cau_truoc": ref}
    khung["thoi_gian"] = ({"kieu": "time_window", "from": FROM, "to": TO} if window
                          else {"kieu": "khong_co"})
    if doi_tuong is not None:
        khung["doi_tuong"] = doi_tuong
    return {"kind": kind, "tool": tool, "args": {}, "missing": list(missing or []), "khung": khung}


def _apply(ticket, muc=None, cho=PLASMA_ST, bay_gio=None, fac="TMS"):
    return CB.apply_ticket(muc if muc is not None else _muc(), ticket,
                           bay_gio=bay_gio or BAY_GIO, nha_may=fac, nha_may_goc="TMS",
                           doi_tuong_cho=cho)


def _ck(name, cond, got=None):
    if not cond:
        print("got:", repr(got))
    check(name, cond)


def _units():
    t = _tk()
    r = _apply(t)
    _ck("U1 window-only merges: waiting object filled, window kept",
          isinstance(r, dict) and r["khung"].get("doi_tuong") == PLASMA_ST
          and r["khung"]["thoi_gian"] == {"kieu": "time_window", "from": FROM, "to": TO}, r)
    _ck("U1 E544: tham_chieu_cau_truoc NOT rewritten (stays False)",
          isinstance(r, dict) and r["khung"].get("tham_chieu_cau_truoc") is False, r)
    _ck("U1 input ticket not mutated", "doi_tuong" not in t["khung"], t)
    _ck("U2 L1 named no object -> no fill, new question", _apply(_tk(), cho=[]) is None)
    _ck("U3 ticket names a different station -> new question", _apply(_tk(doi_tuong=LASER_ST)) is None)
    _ck("U4 ticket names even the same object (not window-only) -> new question",
          _apply(_tk(doi_tuong=PLASMA_ST)) is None)
    _ck("U5 different tool -> new question", _apply(_tk(tool="san_luong")) is None)
    _ck("U6a kind about_result (trend-style) -> new question", _apply(_tk(kind="about_result")) is None)
    _ck("U6b kind chat -> new question", _apply(_tk(kind="chat")) is None)
    _ck("U7 expired waiting item -> new question",
          _apply(_tk(), bay_gio=BAY_GIO + timedelta(minutes=30)) is None)
    _ck("U8 waiting slot is 'may', not khung_gio -> old behaviour (new question)",
          _apply(_tk(), muc=_muc(thieu="may")) is None)
    _ck("U9 different factory -> new question", _apply(_tk(), fac="DJVN") is None)
    _ck("U10 no concrete window -> new question", _apply(_tk(window=False)) is None)
    _ck("U11 window still in missing -> new question", _apply(_tk(missing=["thoi_gian"])) is None)
    r12 = _apply(_tk(ref=True))
    _ck("U12 classic referred merge still works", isinstance(r12, dict)
          and r12["khung"].get("doi_tuong") == PLASMA_ST, r12)


def main():
    import logging
    logging.getLogger().setLevel(logging.WARNING)
    NS["install"]()
    tt.nap_danh_muc_may = _my_machines
    try:
        _ct("CT-EN", "c4203-en", "how many serials passed through Plasma Cleaning 1?",
            "from this morning to now")
        _ct("CT-VI", "c4203-vi", "bao nhieu so serial di qua Plasma Cleaning 1?", "tu sang gio")
        _ct("CT-KO", "c4203-ko", KO_L1, KO_L2)
        _ct_laser()
        _units()
    finally:
        NS["restore"]()
    print("%s — %d loi / %d ca" % ("CO LOI" if NS["fails"] else "DAT", NS["fails"], NS["total"]))
    sys.exit(1 if NS["fails"] else 0)


if __name__ == "__main__":
    main()
