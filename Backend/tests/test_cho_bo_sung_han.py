# -*- coding: utf-8 -*-
"""MHM-CHO-HAN (chu SP 27/10): expiry is a config parameter, expiry and late replies are
logged, an unrelated reply ("thanks") is a new question.

Run: cd Backend && ../.venv/bin/python tests/test_cho_bo_sung_han.py
Fake clock goes through gio_vn.bay_gio (the single clock of the product).
"""
import logging
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.dw import gio_vn  # noqa: E402
from app.planner import cho_bo_sung as CB  # noqa: E402
from app.planner import thoi_gian_ghep as TG  # noqa: E402

VN = timezone(timedelta(hours=7))
T0 = datetime(2026, 10, 21, 15, 20, 40, tzinfo=VN)
CAU_GOC = "Đếm số serial đi qua máy EOLE 1"
LOI = []
SO_CA = [0]


def kiem(ten, dk, got=None):
    SO_CA[0] += 1
    if dk:
        print("OK  ", ten)
    else:
        print("SAI ", ten, "->", repr(got))
        LOI.append(ten)


def muc():
    return CB.ghi("dem_serial", CAU_GOC, "khung_gio", luc=T0)


class Logs(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.msgs = []

    def emit(self, record):
        self.msgs.append(record.getMessage())


def thu(loi_dap, sau_phut, sau_giay=0):
    """thu_ghep with the clock faked through gio_vn.bay_gio (no bay_gio argument)."""
    gia = T0 + timedelta(minutes=sau_phut, seconds=sau_giay)
    with mock.patch.object(gio_vn, "bay_gio", return_value=gia):
        return CB.thu_ghep(muc(), loi_dap, nha_may="TMS", nha_may_goc="TMS")


def main():
    # 1. parameter comes from config, not from a constant in code
    kiem("config: het_han_phut = 10 doc tu cho_bo_sung.yaml", CB.het_han_phut() == 10, CB.het_han_phut())
    kiem("khong con hang so HET_HAN_PHUT trong code", not hasattr(CB, "HET_HAN_PHUT"))
    d = tempfile.mkdtemp()
    cu = CB._CONFIG
    try:
        p = Path(d) / "cho_bo_sung.yaml"
        p.write_text("het_han_phut: 3\n", encoding="utf-8")
        CB._CONFIG = p
        CB._CACHE["stamp"] = None
        kiem("doi config 3 phut -> han = 3", CB.het_han_phut() == 3)
        kiem("config 3 phut: 3'00 van ghep", thu("từ 8h đến 9h30", 3) == CAU_GOC + " từ 8h đến 9h30")
        kiem("config 3 phut: 3'01 khong ghep", thu("từ 8h đến 9h30", 3, 1) is None)
        for xau in ("het_han_phut: 0\n", "het_han_phut: abc\n", "khac: 1\n", "het_han_phut: true\n"):
            p.write_text(xau, encoding="utf-8")
            CB._CACHE["stamp"] = None
            try:
                CB.het_han_phut()
                ok = False
            except ValueError:
                ok = True
            kiem("config hong khong lui im lang: %r" % xau.strip(), ok)
    finally:
        CB._CONFIG = cu
        CB._CACHE["stamp"] = None

    # 2. exact boundary 10 minutes, vi / en / ko
    for ten, dap in (("vi", "từ 8h đến 9h30"), ("en", "from 8am to 9:30am"), ("ko", "8시부터 9시 30분까지")):
        kiem("%s: dung 10'00 van ghep" % ten, thu(dap, 10) == "%s %s" % (CAU_GOC, dap))
        kiem("%s: 10'01 khong ghep" % ten, thu(dap, 10, 1) is None)
        kiem("%s: 2 phut ghep" % ten, thu(dap, 2) == "%s %s" % (CAU_GOC, dap))

    # 3. unrelated reply within the window = new question (decided by the shared time reader)
    for ten, dap in (("vi", "cảm ơn"), ("en", "thanks"), ("ko", "고마워요"), ("vi", "ok"),
                     ("vi", "dừng máy hôm nay thế nào")):
        kiem("%s: cau khong lien quan %r trong han -> khong ghep" % (ten, dap), thu(dap, 1) is None)

    # 4. logging: expiry and late reply, each time; nothing when in time
    lg = logging.getLogger("app.planner.cho_bo_sung")
    h = Logs()
    lg.addHandler(h)
    cu_lv = lg.level
    lg.setLevel(logging.DEBUG)
    try:
        h.msgs.clear()
        thu("từ 8h đến 9h30", 5)
        kiem("trong han: khong log het han", not any("het han" in m for m in h.msgs), h.msgs)
        h.msgs.clear()
        thu("từ 8h đến 9h30", 11)
        het = [m for m in h.msgs if "het han cho" in m]
        muon = [m for m in h.msgs if "tra loi sau het han" in m]
        kiem("qua han: log het han cho (tool, tuoi, han)", len(het) == 1 and "dem_serial" in het[0] and "han=10" in het[0], h.msgs)
        kiem("qua han: log tra loi sau het han, co khung gio", len(muon) == 1 and "co_khung_gio=True" in muon[0], h.msgs)
        h.msgs.clear()
        thu("cảm ơn", 30)
        muon = [m for m in h.msgs if "tra loi sau het han" in m]
        kiem("qua han + cau khong lien quan: van log, co_khung_gio=False",
             len(muon) == 1 and "co_khung_gio=False" in muon[0], h.msgs)
        h.msgs.clear()
        thu("thanks", 11)
        thu("고마워요", 12)
        kiem("moi lan het han la mot cap log (2 lan -> 4 dong)", len(h.msgs) == 4, h.msgs)
    finally:
        lg.removeHandler(h)
        lg.setLevel(cu_lv)

    # 5. composite reader (P4) on: "since this morning" counts as a frame; off: unchanged
    with mock.patch.object(TG, "bat", return_value=True):
        for ten, dap in (("vi", "Từ sáng tới giờ"), ("en", "since this morning")):
            kiem("P4 bat: %s %r ghep" % (ten, dap), thu(dap, 1) == "%s %s" % (CAU_GOC, dap))
            kiem("P4 bat: %s %r qua han khong ghep" % (ten, dap), thu(dap, 11) is None)
    kiem("P4 tat (mac dinh): 'Từ sáng tới giờ' chua doc -> khong ghep", thu("Từ sáng tới giờ", 1) is None)

    print(("DAT" if not LOI else "CO LOI") + " — %d loi / %d ca" % (len(LOI), SO_CA[0]))
    sys.exit(1 if LOI else 0)


if __name__ == "__main__":
    main()
