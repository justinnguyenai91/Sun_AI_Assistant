# -*- coding: utf-8 -*-
"""B65-3c luot 1 — test cua tester (pha). 0 Groq, 0 MES."""
import io, os, re, sys, shutil, tempfile, subprocess, math
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.ai import kiem_so as K, lich_ca as L, moc_noi_tai as MOC, nhan_dinh as N  # noqa

fails = 0
n = 0
from app.dw import gio_vn
HN = gio_vn.hom_nay().isoformat()
KY = (HN, HN)
HK = (gio_vn.hom_nay() - timedelta(days=6)).isoformat()


def check(name, cond, got=None):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI", name, "" if got is None else "-> %r" % (str(got)[:300],))


def nd_(rows, ky=KY, nm="FAC01"):
    return N.nhan_dinh(rows, ky=ky, nha_may=nm, nguong={})


def lich(*lines, dq=300, tg=660, tc=True):
    return {l: {"da_qua": dq, "tong_ngay": tg, "trong_ca": tc, "tang_ca": False} for l in lines}


def so_la(t, moc):
    return K.kiem(t, nguon={"nhan_dinh": [moc]})["so_la"]


def rows_line(spec):
    return [{"lineCode": l, "totalPlanQty": p, "totalActualQty": a} for l, p, a in spec]


# --- 1 tat ca line bang nhau, 2 line, 1 line
rows = rows_line([("A", 100, 50), ("B", 100, 50)])
nd = nd_(rows)
m = MOC.tinh_moc(rows, nd, lich("A", "B"))
check("t1 khong ngoai le", isinstance(m, dict) and "ke_hoach" in m, m)
check("t1 ngang_hang khong khi bang nhau (khong co chi so)", m["ngang_hang"]["co"] is False, m["ngang_hang"])
t = MOC.van_ban_moc(m)
check("t1 khong so la", not so_la(t, m), so_la(t, m))
check("t1 khong dat/khong dat", not re.search(r"(?<!lệ )\b(đạt|không đạt|pass|fail)\b(?! kế hoạch)", t, re.I), t)

# --- plan=0 co actual
rows = rows_line([("A", 0, 50), ("B", 0, 10)])
m = MOC.tinh_moc(rows, nd_(rows), lich("A", "B"))
check("plan0 ke_hoach co False", m["ke_hoach"]["co"] is False, m["ke_hoach"])
check("plan0 nhip khong co", not m["nhip"]["co"], m["nhip"])
check("plan0 van ban khong nem", isinstance(MOC.van_ban_moc(m), str))

# --- actual >> plan
rows = rows_line([("A", 100, 1000), ("B", 100, 20)])
m = MOC.tinh_moc(rows, nd_(rows), lich("A", "B"))
t = MOC.van_ban_moc(m)
check("vuot: co 'vuot kế hoạch'", m["ke_hoach"]["vuot"] is not None and "vượt kế hoạch" in t, t)
check("vuot: khong so la", not so_la(t, m), so_la(t, m))
check("vuot: nhip dau chenh khop", all((x["chenh"] > 0) == (x["nhip"] == "nhanh") for x in m["nhip"]["line"]), m["nhip"])

# --- lam tron 69,95
rows = rows_line([("A", 10000, 6995)])
m = MOC.tinh_moc(rows, nd_(rows), {"A": {"da_qua": 700, "tong_ngay": 1000, "trong_ca": True, "tang_ca": False}})
x = m["nhip"]["line"][0] if m["nhip"]["co"] else None
check("round: co nhip 1 line", x is not None, m["nhip"])
if x:
    t = MOC.van_ban_moc(m)
    check("round: dau nhip nhat quan voi chenh in ra", (x["chenh"] == 0) == (x["nhip"] == "đúng nhịp"), x)
    check("round: so la rong", not so_la(t, m), so_la(t, m))
    check("round: chenh = pct_kh-pct_phut", abs(x["chenh"] - (x["pct_kh"] - x["pct_phut"])) < 0.051, x)
rows = rows_line([("A", 10000, 7004)])
m = MOC.tinh_moc(rows, nd_(rows), {"A": {"da_qua": 700, "tong_ngay": 1000, "trong_ca": True, "tang_ca": False}})
x = m["nhip"]["line"][0]
check("round2: chenh 0,04 -> dung nhip, khong noi 'nhanh hon 0'", not (x["nhip"] == "nhanh" and x["chenh"] == 0), x)

# --- DJVN, ky dong, ky nhieu ngay
rows = rows_line([("A", 100, 50), ("B", 100, 60)])
for nm in ("DJVN1", "DJVN", "djvn1"):
    m = MOC.tinh_moc(rows, nd_(rows, nm=nm), lich("A", "B"))
    check("djvn %s khong nhip" % nm, not (m["nhip"] or {}).get("co"), m["nhip"])
m = MOC.tinh_moc(rows, nd_(rows, ky=("2026-09-01", "2026-09-30")), lich("A", "B"))
check("ky dong nhip None", m["nhip"] is None, m["nhip"])
t = MOC.van_ban_moc(m)
check("ky dong khong chu Nhip", "Nhịp" not in t and "pace" not in t.lower(), t)
m = MOC.tinh_moc(rows, nd_(rows, ky=(HK, HN)), lich("A", "B"))
check("ky mo nhieu ngay bo nhip", not (m["nhip"] or {}).get("co"), m["nhip"])
# ky mo nhung nd khong co ky
nd = nd_(rows); nd2 = dict(nd); nd2["ky"] = None
m = MOC.tinh_moc(rows, nd2, lich("A", "B"))
check("nd.ky None khong nem", isinstance(m, dict))
# nd co ky nhieu ngay o dang list
nd3 = dict(nd); nd3["ky"] = [HK, HN]
m = MOC.tinh_moc(rows, nd3, lich("A", "B"))
check("ky list nhieu ngay bo nhip", not (m["nhip"] or {}).get("co"), m["nhip"])

# --- nha may la
for nm in (None, "", "XYZ9", 5, ["FAC01"]):
    m = MOC.tinh_moc(rows, nd_(rows, nm=nm), lich("A", "B"))
    check("nm la %r khong nem / khong nhip" % (nm,), isinstance(m, dict) and not (m.get("nhip") or {}).get("co"), m)

# --- line trung ten khac ma: khoa line uu tien lineCode
rows = [{"lineCode": "A1", "lineName": "L1", "totalPlanQty": 100, "totalActualQty": 50},
        {"lineCode": "A2", "lineName": "L1", "totalPlanQty": 100, "totalActualQty": 80}]
m = MOC.tinh_moc(rows, nd_(rows), lich("A1", "A2"))
check("2 ma cung ten: 2 line rieng", len(m["nhip"]["line"]) == 2, m["nhip"])
# line khac hoa thuong
rows = rows_line([("sa01", 100, 50), ("SA01 ", 100, 60)])
m = MOC.tinh_moc(rows, nd_(rows), lich("SA01"))
check("sa01 / 'SA01 ' gop 1 line", m["nhip"]["so_line_bang"] == 1, m["nhip"])
# line la so / bool / None
for lv in (1, True, None, "", "  ", {"a": 1}):
    rows = [{"lineCode": lv, "totalPlanQty": 100, "totalActualQty": 50}, {"lineCode": "A", "totalPlanQty": 100, "totalActualQty": 50}]
    m = MOC.tinh_moc(rows, nd_(rows), lich("A", "1"))
    check("line gia tri la %r khong nem" % (lv,), isinstance(m, dict) and "nhip" in m, m)
    MOC.van_ban_moc(m)

# --- 500 line + tran ky tu
spec = [("L%03d" % i, 100 + i, 40 + (i % 90)) for i in range(500)]
rows = rows_line(spec)
nd = nd_(rows)
m = MOC.tinh_moc(rows, nd, lich(*[s[0] for s in spec]))
t = MOC.van_ban_moc(m)
check("500 line <= 900 ky tu", len(t) <= MOC.VAN_BAN_MOC_TOI_DA, len(t))
check("500 line so la rong", not so_la(t, m), so_la(t, m))
check("500 line con_lai dung", m["nhip"]["con_lai"] == len(m["nhip"]["line"]) - MOC.MAX_LINE_NHIP, m["nhip"].get("con_lai"))
t_en = MOC.van_ban_moc(m, "en")
check("500 line en <= 900", len(t_en) <= 900, len(t_en))
for vi in ("vi", "en", "ko", "", None, 0, 3, True):
    tt = MOC.van_ban_moc(m, vi)
    check("ngon ngu %r <=900 so la rong" % (vi,), len(tt) <= 900 and not so_la(tt, m), len(tt))

# --- bang production-result nhieu ten cot
for kh_c, sl_c in (("planQty", "actualQty"), ("plan_qty", "actual_qty"), ("totalPlanQty", "actualQty")):
    rows = [{"lineCode": "A", kh_c: 200, sl_c: 100, "oee": 70}, {"lineCode": "B", kh_c: 100, sl_c: 80, "oee": 90}]
    m = MOC.tinh_moc(rows, nd_(rows), lich("A", "B"))
    check("cot %s/%s ke hoach 180/300" % (kh_c, sl_c), m["ke_hoach"].get("thuc_te") == 180 and m["ke_hoach"].get("ke_hoach") == 300, m["ke_hoach"])
    t = MOC.van_ban_moc(m)
    check("cot %s so la" % kh_c, not so_la(t, m), so_la(t, m))
# KH o cot la (khong nhan ra) -> khong co
rows = [{"lineCode": "A", "target": 200, "totalActualQty": 100}]
m = MOC.tinh_moc(rows, nd_(rows), lich("A"))
check("cot KH la -> khong ke hoach", not m["ke_hoach"]["co"], m["ke_hoach"])
# so dang chuoi
rows = [{"lineCode": "A", "totalPlanQty": "1.000", "totalActualQty": "500"}, {"lineCode": "B", "totalPlanQty": "2,5", "totalActualQty": "1"}]
m = MOC.tinh_moc(rows, nd_(rows), lich("A", "B"))
check("chuoi so khong nem", isinstance(m, dict))
t = MOC.van_ban_moc(m)
check("chuoi so: so la rong", not so_la(t, m), so_la(t, m))
for bad in (float("nan"), float("inf"), -5, None, "abc", True, [1]):
    rows = [{"lineCode": "A", "totalPlanQty": bad, "totalActualQty": 5}, {"lineCode": "B", "totalPlanQty": 100, "totalActualQty": 50}]
    m = MOC.tinh_moc(rows, nd_(rows), lich("A", "B"))
    t = MOC.van_ban_moc(m)
    check("KH %r khong nem/khong so la" % (bad,), isinstance(m, dict) and not so_la(t, m), so_la(t, m))
# ket qua bang rong / khong dict
for rr in ([], None, "x", [1, 2], [{}], [None]):
    m = MOC.tinh_moc(rr, nd_(rr if isinstance(rr, list) else []), lich("A"))
    check("rows %r" % (rr,), isinstance(m, dict) and isinstance(MOC.van_ban_moc(m), str))
check("nd None", MOC.tinh_moc(rows, None, lich("A")) is not None)
check("van_ban_moc(rac)", all(MOC.van_ban_moc(x) == "" for x in (None, {}, [], "x", 5, {"ke_hoach": 3, "nhip": "x", "ngang_hang": []})))

# --- ngang hang: bang that: oee cao_tot, defect thap_tot, chieu chua ro; so la khop
rows = [{"lineCode": "A", "totalPlanQty": 100, "totalActualQty": 90, "totalDefectQty": 5, "oee": 80.5},
        {"lineCode": "B", "totalPlanQty": 100, "totalActualQty": 50, "totalDefectQty": 20, "oee": 60.25},
        {"lineCode": "C", "totalPlanQty": 100, "totalActualQty": 70, "totalDefectQty": 1, "oee": 71.0}]
nd = nd_(rows)
m = MOC.tinh_moc(rows, nd, lich("A", "B", "C"))
for v in ("vi", "en"):
    t = MOC.van_ban_moc(m, v)
    check("ngang hang %s so la" % v, not so_la(t, m), so_la(t, m))
    check("ngang hang %s khong 'đạt'" % v, not re.search(r"(?<!lệ )\b(đạt|không đạt|pass|fail|achiev)(?! kế hoạch)", t, re.I), t)
for e in m["ngang_hang"]["chi_so"]:
    if e["chieu"] == "chua_ro":
        check("chua_ro khong tot_nhat", "tot_nhat" not in e and "kem_nhat" not in e, e)
    if e["chieu"] == "cao_tot":
        check("cao_tot: tot = cao", e["tot_nhat"] == e["cao_nhat"], e)
    if e["chieu"] == "thap_tot":
        check("thap_tot: tot = thap", e["tot_nhat"] == e["thap_nhat"], e)
t = MOC.van_ban_moc(m)
for l in t.split("\n"):
    if "chưa rõ chiều tốt" in l:
        check("chua_ro dong khong 'tốt nhất'", "tốt nhất" not in l.split("—")[1] if "—" in l else True, l)
# (1) tren/duoi voi muc chung gom dong bat thuong
rows = [{"lineCode": "A", "totalPlanQty": 100, "totalActualQty": 90, "totalDefectQty": 1},
        {"lineCode": "B", "totalPlanQty": 100, "totalActualQty": 80, "totalDefectQty": 2},
        {"lineCode": "C", "totalPlanQty": 100, "totalActualQty": 10, "totalDefectQty": 90, "oee": 250}]
nd = nd_(rows)
m = MOC.tinh_moc(rows, nd, None)
for e in m["ngang_hang"]["chi_so"]:
    if e.get("muc_chung") is not None:
        vals = [v for _, v, _ in e["cao_nhat"] + e["thap_nhat"]]
        check("(1) tren+duoi <= so_dong", e["tren"] + e["duoi"] <= e["so_dong"], e)
print("INFO bat_thuong:", nd.get("bat_thuong"), "muc chung:", [(e["chi_so"], e["muc_chung"], e.get("tren"), e.get("duoi")) for e in m["ngang_hang"]["chi_so"]])

# --- 3 chi_so: dong bat thuong khong vao xep hang
rows = [{"lineCode": "A", "totalPlanQty": 100, "totalActualQty": 90, "oee": 80},
        {"lineCode": "B", "totalPlanQty": 100, "totalActualQty": 80, "oee": 70},
        {"lineCode": "C", "totalPlanQty": 100, "totalActualQty": 80, "oee": 999}]
nd = nd_(rows)
m = MOC.tinh_moc(rows, nd, None)
txt = str(m["ngang_hang"])
check("oee 999 bat thuong khong vao ngang hang", "999" not in txt or not any(b.get("chi_so") == "oee" for b in nd["bat_thuong"]) , (nd["bat_thuong"], txt))

# --- goi_y_nguong
for x in (None, {}, [], "x", {"tong": 5}, {"moc": {"ngang_hang": 3}}, {"tong": {"oee": {"gop": True, "gia_tri": "x"}}, "so_dong": 3}):
    try:
        r = MOC.goi_y_nguong(x)
        check("goi_y %r list" % (x,), isinstance(r, list))
    except Exception as e:
        check("goi_y %r nem %r" % (x, e), False)

# --- lich_ca.nhip_ngay: bien / tz / rac
UTC = timezone.utc
goc = datetime(2026, 10, 15, 23, 0, tzinfo=UTC)
doan = [{"line": "A", "tu": 0.0, "den": 660.0, "bat_dau": goc, "ca": "1", "tang_ca": False}]
vn = timezone(timedelta(hours=7))
now0 = datetime(2026, 10, 16, 6, 0, tzinfo=vn)
r = L.nhip_ngay(doan, now0)
check("nhip_ngay dung gio bat dau ca", r.get("A") is not None and r["A"]["da_qua"] == 0 and r["A"]["trong_ca"] is True, r)
r = L.nhip_ngay(doan, now0 - timedelta(minutes=1))
check("truoc ngay SX -> {}", r == {}, r)
r = L.nhip_ngay(doan, datetime(2026, 10, 16, 17, 0, tzinfo=vn))
check("dung het ca 660", r.get("A") and r["A"]["da_qua"] == 660 and r["A"]["trong_ca"] is False, r)
r = L.nhip_ngay(doan, datetime(2026, 10, 16, 6, 0))
check("naive -> {}", r == {}, r)
r = L.nhip_ngay(doan, datetime(2026, 10, 16, 0, 0, tzinfo=UTC) + timedelta(hours=1))
check("UTC cung moc ngay SX (01:00Z=08:00VN) trong ca", r.get("A", {}).get("trong_ca") is True, r)
for rac in (None, [], {}, "x", 5, {"doan": None}, [None], [{"line": "A"}], [{"line": "A", "tu": float("nan"), "den": 5, "bat_dau": goc}]):
    try:
        r = L.nhip_ngay(rac, now0)
        check("nhip_ngay rac %r dict" % (rac,), isinstance(r, dict))
    except Exception as e:
        check("nhip_ngay rac %r nem %r" % (rac, e), False)
for now in (None, "x", 5, goc.date()):
    try:
        check("nhip_ngay now %r {}" % (now,), L.nhip_ngay(doan, now) == {})
    except Exception as e:
        check("nhip_ngay now %r nem" % (now,), False, e)
# nan tu: nan trong so sanh
try:
    r = L.nhip_ngay([{"line": "A", "tu": float("nan"), "den": 660.0, "bat_dau": goc}], now0)
    check("tu NaN khong NaN trong ket qua", all(not (isinstance(v, float) and math.isnan(v)) for x in r.values() for v in x.values()), r)
except Exception as e:
    check("tu NaN nem", False, e)
# nhip tu lich nhieu ngay (2 moc)
d2 = doan + [{"line": "B", "tu": 0.0, "den": 660.0, "bat_dau": goc + timedelta(days=1), "ca": "1"}]
check("lich 2 moc ngay -> {}", L.nhip_ngay(d2, now0) == {})
# da_qua>tong (OT)
# nhip voi lich hong
for nl in (None, [], "x", {"A": 5}, {"A": {"da_qua": "x", "tong_ngay": None, "trong_ca": True}}, {"A": {"da_qua": float("nan"), "tong_ngay": 5, "trong_ca": True}},
           {"A": {"da_qua": -1, "tong_ngay": 5, "trong_ca": True}}, {"A": {"da_qua": 10, "tong_ngay": 5, "trong_ca": True}},
           {"A": {"da_qua": 5, "tong_ngay": 5, "trong_ca": "true"}}):
    rows = rows_line([("A", 100, 50), ("B", 100, 50)])
    m = MOC.tinh_moc(rows, nd_(rows), nl)
    t = MOC.van_ban_moc(m)
    check("nhip_line hong %r" % (str(nl)[:40],), isinstance(m, dict) and not so_la(t, m), so_la(t, m))
    check("nhip_line hong %r khong nhip co" % (str(nl)[:40],), not (m["nhip"] or {}).get("co") or nl == {"A": {"da_qua": 5, "tong_ngay": 5, "trong_ca": "true"}} and False, m["nhip"])

# --- so VN: dau cham nghin / phay thap phan trong van ban, tap_hop_le
rows = rows_line([("A", 123456, 78901), ("B", 99999, 12345)])
m = MOC.tinh_moc(rows, nd_(rows), lich("A", "B"))
for v in ("vi", "en"):
    t = MOC.van_ban_moc(m, v)
    check("so lon %s so la rong" % v, not so_la(t, m), (so_la(t, m), t))
t = MOC.van_ban_moc(m, "vi")
check("vi co dau cham nghin 123.456", "123.456" in t, t)
t = MOC.van_ban_moc(m, "en")
check("en co dau phay nghin 123,456", "123,456" in t, t)

# --- dot bien (mkdtemp): ban sao module
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "ai", "moc_noi_tai.py"), encoding="utf-8").read()
tmp = tempfile.mkdtemp()
try:
    import importlib.util
    def mutant(ten, a, b):
        assert a in src, ten
        p = os.path.join(tmp, ten + ".py")
        open(p, "w", encoding="utf-8").write(src.replace(a, b, 1))
        sp = importlib.util.spec_from_file_location("mut_" + ten, p)
        mod = importlib.util.module_from_spec(sp); sp.loader.exec_module(mod)
        return mod

    def kich_ban(M):
        """Tra ve danh sach 'sai' (mutant bi bat neu khong rong)."""
        sai = []
        rows = rows_line([("A", 100, 90), ("B", 300, 30)])
        nd = nd_(rows)
        nl = lich("A", "B")
        m = M.tinh_moc(rows, nd, nl)
        x = {l["ten"]: l for l in (m["nhip"] or {}).get("line", [])}
        if not x or x["A"]["nhip"] != "nhanh" or x["B"]["nhip"] != "chậm":
            sai.append("dau nhip")
        cb = (m["nhip"] or {}).get("ca_bang")
        if not cb or abs(cb["pct_kh"] - 30.0) > 0.11:
            sai.append("sigma/sigma ca bang %r" % (cb and cb["pct_kh"]))
        for nm in ("DJVN1",):
            m2 = M.tinh_moc(rows, nd_(rows, nm=nm), nl)
            if (m2["nhip"] or {}).get("co"):
                sai.append("djvn co nhip")
        m3 = M.tinh_moc(rows, nd_(rows, ky=("2026-09-01", "2026-09-30")), nl)
        if m3["nhip"] is not None:
            sai.append("ky dong co nhip")
        m4 = M.tinh_moc(rows, nd_(rows, ky=(HK, HN)), nl)
        if (m4["nhip"] or {}).get("co"):
            sai.append("nhieu ngay co nhip")
        rr = [{"lineCode": "A", "totalPlanQty": 100, "totalActualQty": 90, "oee": 80, "totalDefectQty": 1},
              {"lineCode": "B", "totalPlanQty": 100, "totalActualQty": 80, "oee": 60, "totalDefectQty": 9}]
        m5 = M.tinh_moc(rr, nd_(rr), None)
        for e in m5["ngang_hang"]["chi_so"]:
            if e.get("tot_nhat") and e["tot_nhat"][0][0] != "A":
                sai.append("chieu " + e["chi_so"])
        # bat thuong
        rb = [{"lineCode": "A", "totalPlanQty": 100, "totalActualQty": 90, "totalDefectQty": 1}, {"lineCode": "B", "totalPlanQty": 100, "totalActualQty": 80, "totalDefectQty": 2},
              {"lineCode": "C", "totalPlanQty": 100, "totalActualQty": 10, "totalDefectQty": 90}]
        ndb = nd_(rb)
        mb = M.tinh_moc(rb, ndb, nl | lich("C"))
        if ndb.get("bat_thuong") and mb["ke_hoach"]["so_dong"] != 2:
            sai.append("bo co bat thuong")
        t = M.van_ban_moc(m3)
        if re.search(r"(?<!lệ )\b(đạt|không đạt)\b(?! kế hoạch)", M.van_ban_moc(m)):
            sai.append("chu dat")
        return sai

    check("goc khong sai kich ban", kich_ban(MOC) == [], kich_ban(MOC))
    muts = {
        "bo_loc_djvn": ('if nm not in phep_tinh.NHA_MAY_DU_BAO:', 'if False:'),
        "bo_ky_mo": ('if moc["ky_mo"]:', 'if True:'),
        "bo_ky_nhieu": ('if d_from and d_to and d_from != d_to:', 'if False:'),
        "doi_chieu_nhip": ('if chenh > 0:\n        return NHIP_NHANH', 'if chenh < 0:\n        return NHIP_NHANH'),
        "tb_cong": ('return chi_so.ty_le(sum(t for t, _ in cap), sum(m for _, m in cap))',
                    'return sum(100.0 * t / m for t, m in cap) / len(cap)'),
        "bo_bat_thuong": ('        if i in bt:\n            out["so_bo"] += 1\n            continue', '        if False:\n            continue'),
        "doi_chieu_ngang": ('e["tot_nhat"], e["kem_nhat"] = cn, tn', 'e["tot_nhat"], e["kem_nhat"] = tn, cn'),
    }
    for ten, (a, b) in muts.items():
        try:
            M = mutant(ten, a, b)
            s = kich_ban(M)
            check("dot bien %s bi bat" % ten, bool(s), s)
        except AssertionError:
            print("INFO mutant %s: mau khong tim thay" % ten)
        except Exception as e:
            check("dot bien %s nem %r (bi bat gian tiep)" % (ten, type(e).__name__), True)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# Log canh bao (stderr) phai ra truoc dong ket qua: run_all lay dong ket qua CUOI
sys.stderr.flush()
sys.stdout.flush()
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
