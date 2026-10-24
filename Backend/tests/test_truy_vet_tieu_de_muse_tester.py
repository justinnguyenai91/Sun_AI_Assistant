# -*- coding: utf-8 -*-
"""Tester MUSE-C5: so cu/moi _truy_vet_tables (cu = git show 8a61f62 vao mkdtemp) + ca pha tieu de bang nhan VT."""
import importlib.util
import os
import random
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from app import response_blocks as NEW  # noqa: E402
from app.adapters import truy_vet_service as tvs  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI  " + name)


repo = os.path.abspath(os.path.join(HERE, "..", ".."))
tmp = tempfile.mkdtemp()
try:
    src = subprocess.run(["git", "-C", repo, "show", "8a61f62:Backend/app/response_blocks.py"],
                         capture_output=True, text=True, check=True).stdout
    f = os.path.join(tmp, "rb_old.py")
    with open(f, "w", encoding="utf-8") as fh:
        fh.write(src)
    sp = importlib.util.spec_from_file_location("app.rb_old", f)
    OLD = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(OLD)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

VT_SEC = "truy_vet_nhan_vt"
OLD_VI = [v for (s, v, e) in NEW.TRACE_SECTIONS if s == VT_SEC][0]
OLD_EN = [e for (s, v, e) in NEW.TRACE_SECTIONS if s == VT_SEC][0]
NEU = {"vi": "Nhãn vật tư / lô", "en": "Material labels / lots"}
SECS = [s for (s, v, e) in NEW.TRACE_SECTIONS]
THANG = (tvs.DO_CHAC_VI["thang"], tvs.DO_CHAC_EN["thang"], "thang")
QUA_PO = (tvs.DO_CHAC_VI["qua_po"], tvs.DO_CHAC_EN["qua_po"], "qua_po")


# BAI56 v5 (tester sua, chi doi bang ten): ko truoc day lui ve tieu de en; nay co tieu de ko rieng (ktl.TIEU_DE_TRUY_VET,
# ktl.TIEU_DE_TRUY_VET_NHAN_VT_TRUNG_TINH). Quy tac CHON tieu de khong doi: tieu de ko ky vong = ban ko cua tieu de en cu.
from app.ai import khung_tra_loi as _ktl  # noqa: E402

KO_THEO_EN = {d["en"]: d["ko"] for d in _ktl.TIEU_DE_TRUY_VET.values()}
KO_THEO_EN[_ktl.TIEU_DE_TRUY_VET_NHAN_VT_TRUNG_TINH["en"]] = _ktl.TIEU_DE_TRUY_VET_NHAN_VT_TRUNG_TINH["ko"]


def _ko(t, loc):
    return KO_THEO_EN.get(t, t) if str(loc).lower().startswith("ko") else t


def tit(rows, locale="vi", sec=VT_SEC):
    ts = NEW._truy_vet_tables(rows, locale)
    full = [s for s in SECS if any(r.get("section") == s for r in rows)]
    return ts[full.index(sec)]["title"]


def vt(*certs, extra=None):
    out = []
    for i, c in enumerate(certs):
        r = {"section": VT_SEC, "label_code": "L%d" % i}
        if c != "ABSENT":
            r["certainty"] = c
        out.append(r)
    return out


# 1. so cu/moi: ngoai bang nhan_vt moi thu giong het; bang nhan_vt chi khac tieu de
rnd = random.Random(1018)
VALS = ["ABSENT", None, "", " ", "​", " " + THANG[0] + "\n", THANG[0], THANG[1], "thang", QUA_PO[0],
        QUA_PO[1], "qua_po", "theo_vat_tu", "la", 5, True, ["thang"], {"a": 1}, 0, 1.5]
khac = 0
for i in range(800):
    rows = []
    for sec in rnd.sample(SECS, rnd.randint(1, 6)):
        for k in range(rnd.randint(1, 3)):
            r = {"section": sec, "po_code": "PO%d" % k, "label_code": "L%d" % k}
            c = rnd.choice(VALS)
            if c != "ABSENT":
                r["certainty"] = c
            rows.append(r)
    for loc in ("vi", "en", None, "ko", "VI"):
        a, b = OLD._truy_vet_tables(rows, loc), NEW._truy_vet_tables(rows, loc)
        if len(a) != len(b):
            khac += 1
            check("rand %d so bang khac" % i, False)
            continue
        for x, y in zip(a, b):
            xt, yt = x.pop("title"), y.pop("title")
            xt = _ko(xt, loc)
            if str(loc).lower().startswith("ko"):
                # BAI56 v5: nhan cot ko nay la tieng Han (truoc: en). So phan con lai bo truong `label`; nhan ko phai la
                # nhan cua khoa (columns.nhan) — kiem rieng, khong bo qua.
                from app import columns as _col  # noqa: E402
                check("rand %d nhan cot ko == columns.nhan(khoa,'ko')" % i,
                      all(c["label"] == _col.nhan(c["key"], "ko", "truy_vet") for c in y["columns"]))
                x["columns"] = [{k: v for k, v in c.items() if k != "label"} for c in x["columns"]]
                y["columns"] = [{k: v for k, v in c.items() if k != "label"} for c in y["columns"]]
            if x != y:
                khac += 1
                check("rand %d bang khac ngoai tieu de %r" % (i, rows), False)
            if xt != yt and xt not in (OLD_VI, _ko(OLD_EN, loc), OLD_EN):
                check("rand %d tieu de section khac bi doi: %r -> %r" % (i, xt, yt), False)
            if xt != yt:
                vi = str(loc or "vi").lower().startswith("vi")
                check("rand %d tieu de doi khong phai trung tinh dung: %r" % (i, yt),
                      yt == (_ko(NEU["en"], loc) if str(loc).lower().startswith("ko") else NEU["vi" if vi else "en"]))
check("so cu/moi: 0 bang khac ngoai tieu de", khac == 0)

# 2. quy tac tieu de
for loc, k in (("vi", "vi"), ("en", "en"), (None, "vi"), ("ko", "en"), ("", "vi"), ("VI-VN", "vi")):
    old = _ko(OLD_VI if k == "vi" else OLD_EN, loc)
    neu = _ko(NEU[k], loc)
    check("xuoi absent %r" % (loc,), tit(vt("ABSENT", "ABSENT"), loc) == neu)
    check("qua_po %r" % (loc,), tit(vt(QUA_PO[0], QUA_PO[0]), loc) == old)
    check("lan %r" % (loc,), tit(vt("ABSENT", QUA_PO[1]), loc) == old)
for c in THANG:
    for loc in ("vi", "en"):
        check("thang %r %s" % (c, loc), tit(vt(c, c), loc) == NEU[loc])
check("thang vi trong bang en", tit(vt(THANG[0], THANG[0]), "en") == NEU["en"])
check("thang en trong bang vi", tit(vt(THANG[1]), "vi") == NEU["vi"])
check("thang lan absent", tit(vt(THANG[0], "ABSENT", None, ""), "vi") == NEU["vi"])
check("thang lan qua_po -> cu", tit(vt(THANG[0], QUA_PO[0]), "vi") == OLD_VI)
for bad in (5, True, False, ["thang"], {"a": 1}, 0, 1.5, b"thang"):
    check("sai kieu %r -> cu" % (bad,), tit(vt(bad), "vi") == OLD_VI)
for c, kq in (("  thang \n", NEU["vi"]), ("\tthang", NEU["vi"]), (" thang ", NEU["vi"]),
              ("​thang", OLD_VI), ("thang​", OLD_VI), ("th​ang", OLD_VI), ("﻿thang", OLD_VI),
              ("THANG", OLD_VI), ("Thang", OLD_VI), ("​", OLD_VI), ("   ", NEU["vi"]), ("", NEU["vi"])):
    check("khoang trang/an %r" % (c,), tit(vt(c), "vi") == kq)
check("gia tri la", tit(vt("la"), "vi") == OLD_VI)
check("ca mot dong la giua nhieu thang -> cu", tit(vt(*([THANG[0]] * 20 + ["la"])), "vi") == OLD_VI)
check("1 dong qua_po cuoi 1000 dong thang -> cu", tit(vt(*(["ABSENT"] * 1000 + [QUA_PO[0]])), "vi") == OLD_VI)
# section khac: tieu de khong doi du certainty la gi
for sec in SECS:
    if sec == VT_SEC:
        continue
    for c in ("ABSENT", THANG[0], QUA_PO[0], "la", 5):
        rows = [{"section": sec, "x": 1} | ({} if c == "ABSENT" else {"certainty": c})]
        rows += vt("ABSENT")
        for loc in ("vi", "en"):
            exp = [(v if loc == "vi" else e) for (s, v, e) in NEW.TRACE_SECTIONS if s == sec][0]
            check("section %s giu tieu de (%s,%r)" % (sec, loc, c), tit(rows, loc, sec) == exp)
# bang rong
check("rong -> khong ve", NEW._truy_vet_tables([], "vi") == [])
check("chi section khac, khong co bang nhan_vt", all(t["title"] != NEU["vi"] for t in NEW._truy_vet_tables([{"section": "truy_vet_po", "po_code": "A"}], "vi")))
# import hong / DO_CHAC hong
orig = (tvs.DO_CHAC_VI, tvs.DO_CHAC_EN)
try:
    tvs.DO_CHAC_VI = None
    check("DO_CHAC_VI None -> cu", tit(vt("ABSENT"), "vi") == OLD_VI)
    tvs.DO_CHAC_VI, tvs.DO_CHAC_EN = orig[0], None
    check("DO_CHAC_EN None -> cu", tit(vt("ABSENT"), "en") == OLD_EN)
    tvs.DO_CHAC_VI, tvs.DO_CHAC_EN = {}, {}
    check("DO_CHAC rong, certainty 'thang' chuoi -> trung tinh/cu khong van", tit(vt("thang"), "vi") in (NEU["vi"], OLD_VI))
    check("DO_CHAC rong + khong certainty -> khong van", tit(vt("ABSENT"), "vi") in (NEU["vi"], OLD_VI))
finally:
    tvs.DO_CHAC_VI, tvs.DO_CHAC_EN = orig
# dong khong phai dict: hanh vi nhu cu (van hoac khong, giong cu)
for rows in ([None], ["x", {"section": VT_SEC}], [5, {"section": VT_SEC, "certainty": None}]):
    res = []
    for M in (OLD, NEW):
        try:
            M._truy_vet_tables(rows, "vi")
            res.append("ok")
        except Exception as e:  # noqa: BLE001
            res.append(type(e).__name__)
    check("dong khong phai dict %r cu==moi %r" % (rows, res), res[0] == res[1])
# vong qua phang_hoa that, ca hai chieu, ca hai ngon ngu
for vi, loc in ((True, "vi"), (False, "en")):
    ng = {"chieu": "nguoc", "nhan_vt": {"do_chac": "qua_po", "nut": [{"code": "V1", "lot_no": "1"}, {"code": "V2"}]},
          "po": {"do_chac": "thang", "nut": [{"id": 1, "code": "PO1"}]}, "nhan_sp": {"nut": [{"code": "S", "po_id": 1}]}}
    xu = {"chieu": "xuoi", "nhan_vt": {"nut": [{"code": "V1", "lot_no": "1"}]},
          "po": {"do_chac": "thang", "nut": [{"id": 1, "code": "PO1"}]}, "nhan_sp": {"nut": []}}
    xu2 = {"chieu": "xuoi", "nhan_vt": {"do_chac": "thang", "nut": [{"code": "V1"}]}, "po": {"nut": []}, "nhan_sp": {"nut": []}}
    check("phang_hoa nguoc %s -> cu" % loc, tit(tvs.phang_hoa(ng, vi), loc) == (OLD_VI if vi else OLD_EN))
    check("phang_hoa xuoi %s -> trung tinh" % loc, tit(tvs.phang_hoa(xu, vi), loc) == NEU[loc])
    check("phang_hoa xuoi thang %s -> trung tinh" % loc, tit(tvs.phang_hoa(xu2, vi), loc) == NEU[loc])
    # chieu nguoc nhung chu locale lech (phang vi, ve en)
    check("phang vi ve en: nguoc van cu", tit(tvs.phang_hoa(ng, True), "en") == OLD_EN)
    # du lieu cua bang khong doi
    a, b = OLD._truy_vet_tables(tvs.phang_hoa(ng, vi), loc), NEW._truy_vet_tables(tvs.phang_hoa(ng, vi), loc)
    check("nguoc: bang giong het cu %s" % loc, a == b)
# TRACE_SECTIONS khong doi
check("TRACE_SECTIONS giu nguyen", NEW.TRACE_SECTIONS == OLD.TRACE_SECTIONS)
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
