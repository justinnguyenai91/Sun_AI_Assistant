# -*- coding: utf-8 -*-
"""MHM-CHO-HAN (chu SP 27/10): expiry is a config parameter, expiry and late replies are
logged, an unrelated reply ("thanks") is a new question.

Migrated from thu_ghep (KHOAN-E669-M4-P5CHO-LOI-THOI-V1): C4 (GS E422/E423)
removed thu_ghep; the merge decision is now read from the selector's ticket
by apply_ticket. Reply words below appear only as case labels; the ticket
carries the window (or its absence). The clock is passed as bay_gio, not
faked through gio_vn.

Dropped (b) — merge / no-merge by reply wording only, covered in
test_one_brain_ask_back_reply.py:
- boundary "vi: 2 phut ghep", "en/ko: dung 10'00 van ghep / 10'01 khong ghep /
  2 phut ghep" -> "a1 merge: ticket kept, waiting machine filled, window kept"
  (vi) and "d1 ko reply, window only -> merge" / "d2 en reply, window only
  -> merge, same ticket as ko" (ko/en);
- unrelated "en: thanks", "ko: thanks" -> "i ticket with kieu khong_co,
  no window -> new question".

Skipped (c) — the P4 composite-reader cases have no ticket equivalent; see
CAN-S2 (KHOAN-E669-M4-P5CHO-LOI-THOI-V1): thoi_gian_ghep.bat is no longer
consulted by apply_ticket.

Run: cd Backend && python3 tests/test_cho_bo_sung_han.py
"""
import logging
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.planner import cho_bo_sung as CB  # noqa: E402

VN = timezone(timedelta(hours=7))
T0 = datetime(2026, 10, 21, 15, 20, 40, tzinfo=VN)
CAU_GOC = "Đếm số serial đi qua máy EOLE 1"
EOLE = [{"nguyen_van": "máy EOLE 1", "loai": "may"}]
FROM = "2026-10-21T08:00:00+07:00"
TO = "2026-10-21T09:30:00+07:00"
LOI = []
SO_CA = [0]
SO_SKIP = [0]


def kiem(ten, dk, got=None):
    SO_CA[0] += 1
    if dk:
        print("OK  ", ten)
    else:
        print("SAI ", ten, "->", repr(got))
        LOI.append(ten)


def kiem_skip(ten, ly_do):
    SO_SKIP[0] += 1
    print("SKIP", ten, "->", ly_do)


def muc():
    return CB.ghi("dem_serial", CAU_GOC, "khung_gio", luc=T0)


def _ticket(tool="dem_serial", kind="data", tham_chieu=True, window=True,
            doi_tuong=None, missing=None):
    khung = {"tham_chieu_cau_truoc": tham_chieu}
    if window:
        khung["thoi_gian"] = {"kieu": "time_window", "from": FROM, "to": TO}
    else:
        khung["thoi_gian"] = {"kieu": "khong_co"}
    if doi_tuong is not None:
        khung["doi_tuong"] = doi_tuong
    return {"kind": kind, "tool": tool, "args": {},
            "missing": list(missing or []), "khung": khung}


def thu(ticket, sau_phut, sau_giay=0):
    """apply_ticket for a ticket arriving sau_phut minutes after the ask-back."""
    gia = T0 + timedelta(minutes=sau_phut, seconds=sau_giay)
    return CB.apply_ticket(muc(), ticket, bay_gio=gia, nha_may="TMS",
                           nha_may_goc="TMS", doi_tuong_cho=EOLE)


def _ghep(r):
    return (isinstance(r, dict) and r["khung"].get("doi_tuong") == EOLE
            and r["khung"].get("thoi_gian") == {"kieu": "time_window",
                                                "from": FROM, "to": TO})


class Logs(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.msgs = []

    def emit(self, record):
        self.msgs.append(record.getMessage())


def main():
    # 1. parameter comes from config, not from a constant in code
    kiem("config: het_han_phut = 10 doc tu cho_bo_sung.yaml", CB.het_han_phut() == 10, CB.het_han_phut())
    kiem("khong con hang so HET_HAN_PHUT trong code", not hasattr(CB, "HET_HAN_PHUT"))
    d = tempfile.mkdtemp()
    cu = CB._CONFIG
    dem = [0]

    def _ghi_config(text):
        # Fresh path per write: nap_chat caches parsed docs by
        # (realpath, mtime_ns, size), so rewriting the same path with the
        # same size inside one mtime tick would serve the stale doc.
        dem[0] += 1
        p = Path(d) / ("cho_bo_sung_%d.yaml" % dem[0])
        p.write_text(text, encoding="utf-8")
        CB._CONFIG = p
        CB._CACHE["stamp"] = None

    try:
        _ghi_config("het_han_phut: 3\n")
        kiem("doi config 3 phut -> han = 3", CB.het_han_phut() == 3)
        kiem("config 3 phut: 3'00 van ghep", _ghep(thu(_ticket(), 3)))
        kiem("config 3 phut: 3'01 khong ghep", thu(_ticket(), 3, 1) is None)
        for xau in ("het_han_phut: 0\n", "het_han_phut: abc\n", "khac: 1\n", "het_han_phut: true\n"):
            _ghi_config(xau)
            try:
                CB.het_han_phut()
                ok = False
            except ValueError:
                ok = True
            kiem("config hong khong lui im lang: %r" % xau.strip(), ok)
    finally:
        CB._CONFIG = cu
        CB._CACHE["stamp"] = None

    # 2. exact boundary 10 minutes (vi ticket pair; en/ko wording variants dropped, see docstring)
    kiem("vi: dung 10'00 van ghep", _ghep(thu(_ticket(), 10)))
    kiem("vi: 10'01 khong ghep", thu(_ticket(), 10, 1) is None)

    # 3. unrelated reply within the window = new question (ticket carries no window)
    kiem("vi: cau khong lien quan 'cảm ơn' trong han -> khong ghep", thu(_ticket(window=False), 1) is None)
    kiem("vi: cau khong lien quan 'ok' trong han -> khong ghep", thu(_ticket(window=False), 1) is None)
    kiem("vi: cau khong lien quan 'dừng máy hôm nay thế nào' trong han -> khong ghep",
         thu(_ticket(kind="chat", window=False), 1) is None)

    # 4. logging: expiry and late reply, each time; nothing when in time
    lg = logging.getLogger("app.planner.cho_bo_sung")
    h = Logs()
    lg.addHandler(h)
    cu_lv = lg.level
    lg.setLevel(logging.DEBUG)
    try:
        h.msgs.clear()
        thu(_ticket(), 5)
        kiem("trong han: khong log het han", not any("wait expired" in m for m in h.msgs), h.msgs)
        h.msgs.clear()
        thu(_ticket(), 11)
        het = [m for m in h.msgs if "wait expired" in m]
        muon = [m for m in h.msgs if "late reply" in m]
        kiem("qua han: log het han cho (tool, tuoi, han)", len(het) == 1 and "dem_serial" in het[0] and "limit=10" in het[0], h.msgs)
        kiem("qua han: log tra loi sau het han, co khung gio", len(muon) == 1 and "has_time_window=True" in muon[0], h.msgs)
        h.msgs.clear()
        thu(_ticket(window=False), 30)
        muon = [m for m in h.msgs if "late reply" in m]
        kiem("qua han + cau khong lien quan: van log, co_khung_gio=False",
             len(muon) == 1 and "has_time_window=False" in muon[0], h.msgs)
        h.msgs.clear()
        thu(_ticket(window=False), 11)
        thu(_ticket(window=False), 12)
        kiem("moi lan het han la mot cap log (2 lan -> 4 dong)", len(h.msgs) == 4, h.msgs)
    finally:
        lg.removeHandler(h)
        lg.setLevel(cu_lv)

    # 5. P4 composite reader: only the off-case survives as a no-window ticket;
    # the on-cases need thu_ghep + thoi_gian_ghep.bat, both gone in C4 -> skip, CAN-S2.
    kiem_skip("P4 bat: vi 'Từ sáng tới giờ' ghep", "thu_ghep/thoi_gian_ghep.bat gone in C4 (GS E422/E423); no ticket equivalent; CAN-S2")
    kiem_skip("P4 bat: vi 'Từ sáng tới giờ' qua han khong ghep", "same as above; CAN-S2")
    kiem_skip("P4 bat: en 'since this morning' ghep", "same as above; CAN-S2")
    kiem_skip("P4 bat: en 'since this morning' qua han khong ghep", "same as above; CAN-S2")
    kiem("P4 tat (mac dinh): 'Từ sáng tới giờ' chua doc -> khong ghep", thu(_ticket(window=False), 1) is None)

    print("%s — %d loi / %d ca, %d skip" % ("DAT" if not LOI else "HONG", len(LOI), SO_CA[0], SO_SKIP[0]))
    sys.exit(1 if LOI else 0)


if __name__ == "__main__":
    main()
