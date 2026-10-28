# -*- coding: utf-8 -*-
"""MHM-P1 vong 2 — TESTER DOC LAP LAN 2 (ca cua RIENG tester, khong dung test cua coder).
Tai lieu DUYET: docs/mo-hinh-mien-20261022.md muc 2, 4, 7, 8. B: app/config/mo_hinh_mien.yaml. Loader: app/dw/mo_hinh_mien.py.

  1. Ba muc chan cua vong 1, kiem lai bang ca khac:
     (1) HQ vs lr.LIVE: moi bien the cua B.hq.nha_may + vá lr.LIVE (them nha may thu 3) -> nap_b phai bao.
     (2) Ten vi/en/ko cho MOI loai B dung: xoa tung ten trong 19 ten; them loai-chua-co-ten o TUNG cho cua B
         (chi_so, luat.cap, luat.cay, canh moi o ca 3 vai tro, kg.*); thieu tung ngon ngu cua tung loai.
     (3) Dau-cuoi: cau chat -> /analyze (TestClient, MES gia, 0 LLM/DB): cau hoi "du lieu den khi nao" di nhanh data_freshness,
         nhanh do nap build_core -> nap_b luc import; ket qua == b10e6904 (tru gio), dong "DJVN dung MES that tu 06/2026" co mat
         (bang chung nap_b chay trong tien trinh server); B hong -> /analyze van 200 nhung mat dong do (INFO, ghi nhan).
  2. B doi chieu TUNG DONG voi tai lieu DUYET: bang 2.2, 2.3 PARSE TRUC TIEP TU FILE .md (khong chep tay); 2.1, 2.4, 4, 8 tu
     so lieu chep trong test. Muc B ngoai tai lieu duoc LIET KE bang INFO (khong lam do).
  3. `_kiem_truc`, cay rong, cap ngoai A, canh trung: ca cua rieng (xem bo `CA_PHAI_LOI`).
  4. Dot bien ma loader (ban sao trong mkdtemp): >= 14, moi cai PHAI lam bo `CA_PHAI_LOI` + ca tot do.
  Cho "LO" (nap_b khong bat) chi IN (INFO LO ...), khong lam do: la lo kiem, khong phai sai so lieu. Xem bao cao.
"""
import copy
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
REPO = os.path.dirname(BACKEND)
sys.path.insert(0, BACKEND)
from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
from app.dw import mo_hinh_mien as mhm  # noqa: E402

COMMIT_CU = "b10e6904"
DOC = os.path.join(REPO, "docs", "mo-hinh-mien-20261022.md")
fails = 0
total = 0


def check(name, cond, chi_tiet=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, chi_tiet)


B0 = yaml.safe_load(open(mhm.DUONG_B, encoding="utf-8"))
A0 = json.load(open(mhm.DUONG_A, encoding="utf-8"))
DOC_TXT = open(DOC, encoding="utf-8").read()
tmp = tempfile.mkdtemp(prefix="sun_test_mhm_p1_t2_")


# DOI CACH XAY (vong 3, de qua gioi han 300 s; khong doi ky vong): dung dumper C cua PyYAML neu co, va ghi A mot lan khi ca khong sua A.
_DUMPER = getattr(yaml, "CSafeDumper", yaml.SafeDumper)
_A_GOC = {}


def ghi(thu, b, a):
    jb, ja = os.path.join(thu, "b.yaml"), os.path.join(thu, "a.json")
    with open(jb, "w", encoding="utf-8") as f:
        yaml.dump(b, f, Dumper=_DUMPER, allow_unicode=True)
    if a == A0:
        if "duong" not in _A_GOC:
            _A_GOC["duong"] = os.path.join(tmp, "a_goc.json")
            with open(_A_GOC["duong"], "w", encoding="utf-8") as f:
                json.dump(A0, f, ensure_ascii=False)
        return jb, _A_GOC["duong"]
    with open(ja, "w", encoding="utf-8") as f:
        json.dump(a, f, ensure_ascii=False)
    return jb, ja


def thu(mod, sua_b=None, sua_a=None):
    """-> ('ok', b) | ('loi', thong_bao) | ('nem', ten_lop) khi nap_b cua `mod` nap ban sao da sua."""
    b, a = copy.deepcopy(B0), copy.deepcopy(A0)
    if sua_b:
        sua_b(b)
    if sua_a:
        sua_a(a)
    t = tempfile.mkdtemp(dir=tmp)
    jb, ja = ghi(t, b, a)
    try:
        return "ok", mod.nap_b(jb, ja)
    except mod.MoHinhMienLoi as e:
        return "loi", str(e)
    except Exception as e:  # noqa: BLE001
        return "nem", type(e).__name__


def lu(d, ma):
    return [x for x in d["luat"] if x.get("ma") == ma][0]


L4 = lambda d: lu(d, "L4")  # noqa: E731
VT = lambda d: d["vai_tro_canh"]  # noqa: E731
TRUC = lambda d: L4(d)["truc"]  # noqa: E731

# Loai cua A khong co ten trong B (dung de "them loai moi o tung cho")
LOAI_A = {nm: {t[len(mhm.TIEN_TO):] for t in d["loai_cap"]} for nm, d in A0["nha_may"].items()}
CHUNG = set.intersection(*LOAI_A.values())
KHONG_TEN = sorted(CHUNG - set(B0["ten_loai"]))
check("A co loai chua duoc dat ten (de thu 'them loai moi')", len(KHONG_TEN) >= 5, KHONG_TEN[:3])
X1, X2 = KHONG_TEN[0], KHONG_TEN[1]
# canh cua A (ca hai nha may) co dau nut KHONG co ten -> canh moi cho vai tro
CANH_CHUNG = None
cs = []
for nm, d in A0["nha_may"].items():
    cs.append({(e["cha"][5:], e["con"][5:]) for e in d["canh"] if e["cha"].startswith("t_md_") and e["con"].startswith("t_md_")})
CANH_A = set.intersection(*cs)
DA_KHAI = {(e["cha"], e["con"]) for v in VT(B0).values() for e in v}
CANH_MOI = sorted(e for e in CANH_A - DA_KHAI if e[0] in KHONG_TEN or e[1] in KHONG_TEN)
check("A co canh chua khai trong B va co dau nut khong ten", len(CANH_MOI) >= 3, CANH_MOI[:3])

# ======================================================================================================================
# CA PHAI LOI: (ten, sua_b, sua_a). nap_b PHAI nem MoHinhMienLoi (khong phai ngoai le khac). Dung cho test that VA dot bien.
# ======================================================================================================================
CA_PHAI_LOI = []


def a_canh(a, cha, con, nms=None):
    """MHM-P2a-v3: canh cha -> con (ten loai) trong A `a`, o moi nha may hoac `nms`."""
    return [e for nm, x in a["nha_may"].items() if nms is None or nm in nms for e in x["canh"]
            if e["cha"] == "t_md_" + cha and e["con"] == "t_md_" + con]


def pl(ten, sua_b=None, sua_a=None, tu_khoa=None):
    """tu_khoa: thong bao loi PHAI chua chuoi nay (MHM-P2b1: moi loai B nay deu la nut KG -> pha 3 cung bao; ca nao kiem
    rieng pha 1 (loai co trong A) phai neo dung thong bao pha 1, khong thi dot bien pha 1 song)."""
    CA_PHAI_LOI.append((ten, sua_b, sua_a, tu_khoa))


# ---- (1) HQ -----------------------------------------------------------------------------------------------------------
# DOI VI (vong 3, khong doi ky vong): B khong con khai hq.nha_may (1 nguon: lr.LIVE) nen B that khong co khoa nay; moi bien the CHEP lai
# danh sach vao B van PHAI loi -> bo mutator `d["hq"]["nha_may"].update/pop` (KeyError) thanh gan nguyen dict.
HQ_DUNG = {"TMS": "FAC01", "DJVN": "DJVN1"}
pl("HQ them nha may thu 3", lambda d: d["hq"].update(nha_may=dict(HQ_DUNG, X="FAC09")))
pl("HQ bo DJVN", lambda d: d["hq"].update(nha_may={"TMS": "FAC01"}))
pl("HQ bo TMS", lambda d: d["hq"].update(nha_may={"DJVN": "DJVN1"}))
pl("HQ hoan doi gia tri", lambda d: d["hq"].update(nha_may={"TMS": "DJVN1", "DJVN": "FAC01"}))
pl("HQ co ma _CLOUD", lambda d: d["hq"].update(nha_may=dict(HQ_DUNG, TMS="FAC01_CLOUD")))
pl("HQ ma khong dung hoa/thuong", lambda d: d["hq"].update(nha_may=dict(HQ_DUNG, DJVN="djvn1")))
pl("HQ gia tri co khoang trang", lambda d: d["hq"].update(nha_may=dict(HQ_DUNG, DJVN="DJVN1 ")))
pl("HQ khai dung y het LIVE (van la chep, khong duoc)", lambda d: d["hq"].update(nha_may=dict(HQ_DUNG)))
pl("HQ doi khoa (A/B)", lambda d: d["hq"].update(nha_may={"A": "FAC01", "B": "DJVN1"}))
pl("HQ nha_may la list", lambda d: d["hq"].update(nha_may=["FAC01", "DJVN1"]))
pl("HQ nha_may rong", lambda d: d["hq"].update(nha_may={}))
pl("HQ gia tri la so", lambda d: d["hq"].update(nha_may=dict(HQ_DUNG, DJVN=1)))
pl("HQ thieu ten_ko", lambda d: d["hq"].pop("ten_ko"))
pl("HQ ten_vi rong", lambda d: d["hq"].update(ten_vi=[]))
# ---- (2) ten --------------------------------------------------------------------------------------------------------
for k in sorted(B0["ten_loai"]):
    pl("xoa het ten cua %s (loai B van dung)" % k, lambda d, k=k: d["ten_loai"].pop(k))
for k in sorted(B0["ten_loai"]):
    for ng in mhm.NGON_NGU:
        pl("%s thieu %s" % (k, ng), lambda d, k=k, ng=ng: d["ten_loai"][k].pop(ng))
pl("ten_loai.plant = None", lambda d: d["ten_loai"].update(plant=None))
pl("ten_ko plant rong chuoi", lambda d: d["ten_loai"]["plant"].update(ten_ko=[""]))
pl("loai moi o chi_so.cap_thap_nhat", lambda d: d["chi_so"]["oee"]["cap_thap_nhat"].append(X1))
pl("loai moi o chi_so.cap_loc_api", lambda d: d["chi_so"]["oee"]["cap_loc_api"].append(X1))
pl("loai moi o luat.cap", lambda d: lu(d, "L2")["cap"].append(X1))
pl("loai moi o luat.cay (cap khac rong)", lambda d: lu(d, "L2").update(cay=[X1]))
pl("loai moi o kg.ten_loai_kg", lambda d: d["kg"]["ten_loai_kg"].update({X1: "x"}))
pl("loai moi o kg.la_cuoi (khoa)", lambda d: d["kg"]["la_cuoi"].update({X1: {"cot": "x"}}))
pl("loai moi o kg.la_cuoi.tu_cap_cha", lambda d: d["kg"]["la_cuoi"]["work_station"].update(tu_cap_cha=X1))
pl("loai moi o kg.la_cuoi.va_khong_co", lambda d: d["kg"]["la_cuoi"]["work_station"]["va_khong_co"].append(X1))
for i, (cha, con) in enumerate(CANH_MOI[:3]):
    for vai in mhm.VAI_TRO:
        pl("canh moi %s->%s o %s (dau nut khong ten)" % (cha, con, vai),
           lambda d, cha=cha, con=con, vai=vai: VT(d)[vai].append({"cha": cha, "con": con}))
    # MHM-P2a-v3: B khong giu cot (cot tu A) -> B khai lai cot_nha_may_cha = khoa la; loai khong ten o kg.to_chuc chi con o `goc`
    pl("loai dau nut khong ten %s o kg.to_chuc.cot_nha_may_cha (B khai lai: khoa la, cot lay tu A)" % (con if con in KHONG_TEN else cha),
       lambda d, cha=cha, con=con: d["kg"]["to_chuc"].update(cot_nha_may_cha={(con if con in KHONG_TEN else cha): "x"}))
    pl("loai dau nut khong ten %s o kg.to_chuc.goc" % (con if con in KHONG_TEN else cha),
       lambda d, cha=cha, con=con: d["kg"]["to_chuc"].update(goc=(con if con in KHONG_TEN else cha)))
# ---- (3) _kiem_truc (L4) -----------------------------------------------------------------------------------------------
pl("L4 bo truc", lambda d: L4(d).pop("truc"))
pl("L4 truc = None", lambda d: L4(d).update(truc=None))
pl("L4 truc = list", lambda d: L4(d).update(truc=[]))
pl("L4 truc them truc thu ba", lambda d: TRUC(d).update(x={"chi_so": ["oee"]}))
pl("L4 truc chi con san_xuat", lambda d: TRUC(d).pop("lich"))
pl("L4 truc chi con lich", lambda d: TRUC(d).pop("san_xuat"))
pl("L4 truc doi ten san_xuat -> sx", lambda d: TRUC(d).update(sx=TRUC(d).pop("san_xuat")))
pl("L4 truc.lich chi_so rong", lambda d: TRUC(d)["lich"].update(chi_so=[]))
pl("L4 truc.san_xuat chi_so rong", lambda d: TRUC(d)["san_xuat"].update(chi_so=[]))
pl("L4 truc.lich khong co chi_so", lambda d: TRUC(d)["lich"].pop("chi_so"))
pl("L4 truc.san_xuat chi_so la chuoi", lambda d: TRUC(d)["san_xuat"].update(chi_so="oee"))
pl("L4 truc.san_xuat = None", lambda d: TRUC(d).update(san_xuat=None))
pl("L4 chi_so la ten la", lambda d: TRUC(d)["lich"]["chi_so"].append("chi_so_la"))
pl("L4 oee o ca hai truc", lambda d: TRUC(d)["lich"]["chi_so"].append("oee"))
pl("L4 ton_kho o ca hai truc", lambda d: TRUC(d)["san_xuat"]["chi_so"].append("ton_kho"))
pl("L4 san_xuat bo gio_bat_dau_tu", lambda d: TRUC(d)["san_xuat"].pop("gio_bat_dau_tu"))
pl("L4 gio_bat_dau_tu = bang la", lambda d: TRUC(d)["san_xuat"].update(gio_bat_dau_tu="t_md_khong_co_bang"))
pl("L4 gio_bat_dau_tu thieu tien to", lambda d: TRUC(d)["san_xuat"].update(gio_bat_dau_tu="factory_configuration"))
pl("L4 gio_bat_dau_tu chi co o TMS", lambda d: TRUC(d)["san_xuat"].update(gio_bat_dau_tu="t_md_tms_only"),
   lambda a: a["nha_may"]["TMS"]["loai_cap"].update(t_md_tms_only=copy.deepcopy(a["nha_may"]["TMS"]["loai_cap"]["t_md_stock"])))
pl("L4 gio_bat_dau_tu chi co o DJVN", lambda d: TRUC(d)["san_xuat"].update(gio_bat_dau_tu="t_md_djvn_only"),
   lambda a: a["nha_may"]["DJVN"]["loai_cap"].update(t_md_djvn_only=copy.deepcopy(a["nha_may"]["DJVN"]["loai_cap"]["t_md_stock"])))
pl("L4 cay khong chua shift_info", lambda d: L4(d).update(cay=["stock"]))
pl("L4 cay tro factory", lambda d: L4(d).update(cay=["factory"]))
# ---- (4) cay rong / cap ngoai / cap ngoai cay -------------------------------------------------------------------------
pl("cay = []", lambda d: lu(d, "L1").update(cay=[]))
# vong 3: bo ca "cay bo han" — khoa `cay` da bo, B that khong co no (goc cay suy ra tu canh 'chua').
pl("cay = None", lambda d: lu(d, "L1").update(cay=None))
pl("cay la chuoi", lambda d: lu(d, "L1").update(cay="factory"))
pl("cay chua loai la", lambda d: lu(d, "L1").update(cay=["loai_la"]))
pl("cay sai goc (stock) cho L1", lambda d: lu(d, "L1").update(cay=["stock"]))
pl("cap chua loai ngoai A", lambda d: lu(d, "L1")["cap"].append("loai_la"))
pl("cap co vat tu (ngoai cay factory) o L1", lambda d: lu(d, "L1")["cap"].append("material_master"))
pl("cap co equipment_code (phan_loai) o L1", lambda d: lu(d, "L1")["cap"].append("equipment_code"))
# vong 3: bo ca "cap co bin o L2 (cay factory)" va "L6 cay chi factory" — can khoa `cay` tu dat de phan biet; bin thuoc cay stock hop le
# nen loader khong quyet duoc; phan "cap dung cay tai lieu" do muc 3 (doi chieu tai lieu) giu.
# chu SP chot Q3=b 24/10 (MHM-P2b1): detail_time KHONG vao KG, gio nghi la thuoc tinh cua ca -> canh shift_info->detail_time khong con trong B; dot bien chi con them detail_time vao cap L4.
pl("cap co detail_time o L4 (detail_time khong la loai B)", lambda d: L4(d)["cap"].append("detail_time"))
pl("L4 bo canh work_form->shift_info khoi chua", lambda d: VT(d)["chua"].remove({"cha": "work_form", "con": "shift_info"}))
# ---- (5) canh trung / vai tro -----------------------------------------------------------------------------------------
pl("canh trung chua+phan_loai", lambda d: VT(d)["phan_loai"].append({"cha": "stock", "con": "zone"}))
pl("canh trung chua+tham_chieu", lambda d: VT(d)["tham_chieu"].append({"cha": "plant", "con": "team"}))
pl("canh trung phan_loai+tham_chieu", lambda d: VT(d)["tham_chieu"].append({"cha": "equipment_code", "con": "equipment_id"}))
pl("canh trung trong cung chua", lambda d: VT(d)["chua"].append({"cha": "bin" if False else "zone", "con": "bin"}))
pl("canh trung o tham_chieu (2 lan)", lambda d: VT(d)["tham_chieu"].append({"cha": "stock", "con": "line"}))
pl("canh dao chieu (line->stock) khong co trong A", lambda d: VT(d)["tham_chieu"].append({"cha": "line", "con": "stock"}))
pl("canh bin->stock (vong) khong co trong A", lambda d: VT(d)["chua"].append({"cha": "bin", "con": "stock"}))
# ---- (6) A lech / kg ---------------------------------------------------------------------------------------------------
pl("A bo loai work_station o DJVN", sua_a=lambda a: a["nha_may"]["DJVN"]["loai_cap"].pop("t_md_work_station"),
   tu_khoa="loai 'work_station' khong co trong A (DJVN)")
pl("A bo loai work_form o TMS", sua_a=lambda a: a["nha_may"]["TMS"]["loai_cap"].pop("t_md_work_form"),
   tu_khoa="loai 'work_form' khong co trong A (TMS)")
pl("A TMS mat canh work_form->shift_info", sua_a=lambda a: a["nha_may"]["TMS"].update(
    canh=[e for e in a["nha_may"]["TMS"]["canh"] if not (e["cha"] == "t_md_work_form" and e["con"] == "t_md_shift_info")]))
pl("A DJVN mat canh stock->line", sua_a=lambda a: a["nha_may"]["DJVN"].update(
    canh=[e for e in a["nha_may"]["DJVN"]["canh"] if not (e["cha"] == "t_md_stock" and e["con"] == "t_md_line")]))
pl("kg.loai_tram thieu 'khong'", lambda d: d["kg"]["loai_tram"].pop("khong"))
# MHM-P2a-v3: cot nha may cha cua factory nam o A (canh factory->plant `cot_nha_may`); B khai cot = khoa la
pl("kg.to_chuc thieu cot_nha_may_cha cua factory (A TMS: canh factory->plant mat cot_nha_may)",
   sua_a=lambda a: [e.pop("cot_nha_may") for e in a_canh(a, "factory", "plant", ["TMS"])])
pl("kg.to_chuc co cot cho cha khong thuoc cay (equipment_group) (B khai lai: khoa la)",
   lambda d: d["kg"]["to_chuc"].update(cot_nha_may_cha={"equipment_group": "x"}))
pl("thieu muc chi_so", lambda d: d.pop("chi_so"))
pl("chi_so.oee khong co cap thap nhat", lambda d: d["chi_so"]["oee"].update(cap_thap_nhat=[]))
pl("chi_so.oee cap_loc_api khong phai list", lambda d: d["chi_so"]["oee"].update(cap_loc_api="line"))

# ---- (7) vong 3: cac "LO" cua vong 2 nay la nhiem vu cua loader (chuyen tu muc LO/INFO sang CA_PHAI_LOI) ------------------------------
pl("A mat nha may DJVN (A khong con khoa == lr.LIVE)", sua_a=lambda a: a["nha_may"].pop("DJVN"))
pl("A them nha may la", sua_a=lambda a: a["nha_may"].update(X9=copy.deepcopy(a["nha_may"]["TMS"])))
pl("A DJVN mat bang factory_configuration", sua_a=lambda a: a["nha_may"]["DJVN"]["loai_cap"].pop("t_md_factory_configuration"))
pl("A TMS mat bang factory_configuration", sua_a=lambda a: a["nha_may"]["TMS"]["loai_cap"].pop("t_md_factory_configuration"))
pl("luat.cay (khoa tu dat) co ten LA", lambda d: lu(d, "L3").update(cay=["ten_la"]))
pl("luat.cay (khoa tu dat) co loai-chua-co-ten", lambda d: lu(d, "L3").update(cay=[X1]))
pl("to_chuc.cot_nha_may_cha rong (B khai lai: khoa la)", lambda d: d["kg"]["to_chuc"].update(cot_nha_may_cha={}))
pl("to_chuc bo cot cua process (process->work_station) (A DJVN: canh mat cot_nha_may)",
   sua_a=lambda a: [e.pop("cot_nha_may") for e in a_canh(a, "process", "work_station", ["DJVN"])])
pl("to_chuc cot cua process (A) khac giua TMS/DJVN (DJVN = cot co that cua work_station)",
   sua_a=lambda a: [e.update(cot_nha_may=["i_factory_code"]) for e in a_canh(a, "process", "work_station", ["DJVN"])])
pl("to_chuc cot fk process->work_station (A) khong co trong bang con",
   sua_a=lambda a: [e.update(cot=["zz_khong_co"]) for e in a_canh(a, "process", "work_station")])
pl("to_chuc PK cua line (A) khac giua TMS/DJVN",
   sua_a=lambda a: a["nha_may"]["DJVN"]["loai_cap"]["t_md_line"].update(khoa=["i_code"]))
pl("equipment_id co 2 cha 'chua'",
   lambda d: (VT(d)["phan_loai"].remove({"cha": "equipment_code", "con": "equipment_id"}),
              VT(d)["chua"].append({"cha": "equipment_code", "con": "equipment_id"})))
pl("xoa het luat L4", lambda d: d["luat"].remove(L4(d)))
pl("L4 doi ma -> L4x va bo truc", lambda d: (lambda x: (x.pop("truc"), x.update(ma="L4x")))(L4(d)))
pl("gio_bat_dau_tu = t_md_stock (bang ton tai nhung khong phai factory_configuration)",
   lambda d: TRUC(d)["san_xuat"].update(gio_bat_dau_tu="t_md_stock"))
pl("chi_so moi khong gan truc ngay", lambda d: d["chi_so"].update(moi={"cap_thap_nhat": ["line"], "cap_loc_api": []}))
pl("hq.ma sai", lambda d: d["hq"].update(ma="XX"))
pl("hq.bo_ma_nha_may rong", lambda d: d["hq"].update(bo_ma_nha_may=[]))
pl("hq.bo_ma_nha_may loai het nha may", lambda d: d["hq"].update(bo_ma_nha_may=["*"]))
pl("hai luat cung ma L1", lambda d: d["luat"].append(copy.deepcopy(lu(d, "L1"))))
pl("ten_vi trung giua 2 loai", lambda d: d["ten_loai"]["plant"].update(ten_vi=["nhà máy"]))
pl("ten_vi la so [123]", lambda d: d["ten_loai"]["plant"].update(ten_vi=[123]))
pl("luat.cap = null", lambda d: lu(d, "L1").update(cap=None))
pl("khoa la 'loai' o luat (ten loai khong qua kiem)", lambda d: lu(d, "L3").update(loai=[X1]))
pl("khoa la o goc B", lambda d: d.update(khoa_la=1))
pl("khoa la o chi_so.oee", lambda d: d["chi_so"]["oee"].update(khoa_la=1))
pl("khoa la o luat L1", lambda d: lu(d, "L1").update(khoa_la=1))
pl("khoa la o hq", lambda d: d["hq"].update(khoa_la=1))
pl("khoa la o kg.to_chuc", lambda d: d["kg"]["to_chuc"].update(khoa_la=1))
pl("khoa la o ten_loai.plant", lambda d: d["ten_loai"]["plant"].update(ten_zh=["x"]))
pl("ten_loai co ten cho loai B khong dung", lambda d: d["ten_loai"].update({X1: {"ten_vi": ["x"], "ten_en": ["x"], "ten_ko": ["x"]}}))
pl("kg.to_chuc.goc khong phai goc cay chua (plant)", lambda d: d["kg"]["to_chuc"].update(goc="plant"))
# MHM-P2a-v3: "bo cot cua factory" lam tren A (cot o A); goc sai van PHAI bao du A mat cot cua factory
pl("kg.to_chuc.goc = plant va A bo luon cot cua factory (cay con lai van 'hop le' nhung goc khong phai goc cay chua)",
   lambda d: d["kg"]["to_chuc"].update(goc="plant"),
   lambda a: [e.pop("cot_nha_may") for e in a_canh(a, "factory", "plant")])
pl("kg.to_chuc.goc = work_station (cot cua work_station tu A)", lambda d: d["kg"]["to_chuc"].update(goc="work_station"))
pl("kg.to_chuc.goc = work_station va B khai lai cot cua work_station", lambda d: d["kg"]["to_chuc"].update(
    goc="work_station", cot_nha_may_cha={"work_station": "workstation_i_factory_code"}))

# ---- (8) vong 4: ten trung sau KHI CHUAN HOA (NFD/NFC, hoa-thuong, rong, NFKC) — cung mot ham chuan hoa -------------------------
import unicodedata as _ud  # noqa: E402
_CHUAN = {
    "NFD": lambda x: _ud.normalize("NFD", x),
    "HOA": lambda x: x.upper(),
    "khoang trang": lambda x: "  " + x + " ",
    "NFD+HOA+trang": lambda x: " " + _ud.normalize("NFD", x).upper() + "  ",
    "NFKC do rong": lambda x: "".join(chr(ord(c) + 0xFEE0) if "a" <= c <= "z" else c for c in x),
}
for _ten, _f in _CHUAN.items():
    pl("ten_loai.team.ten_vi trung ten_loai.factory sau chuan hoa (%s)" % _ten,
       lambda d, _f=_f: d["ten_loai"]["team"]["ten_vi"].append(_f(d["ten_loai"]["factory"]["ten_vi"][0])))
pl("ten_ko NFD trung nhau giua hai loai", lambda d: d["ten_loai"]["group"]["ten_ko"].append(_ud.normalize("NFD", d["ten_loai"]["plant"]["ten_ko"][0])))

# Ca tot (khong duoc loi) — de dot bien "luon loi" khong qua cua:
KT_B0 = bc.KG_TREE


# vong 4: YAML co khoa trung PHAI bi tu choi (khong "khoa sau thang") — sua thang tren VAN BAN B that: (ten, doan goc, doan moi)
KHOA_TRUNG_VAN_BAN = [
    ("khoa trung o goc B (hq: hai lan)", "\nhq:\n", "\nhq:\n  ma: HQ\nhq:\n"),
    ("khoa trung long sau (kg.to_chuc.goc hai lan)", "    goc: factory\n", "    goc: factory\n    goc: factory\n"),
    ("khoa trung trong phan tu cua list-of-dict (chua[0].cha hai lan)", "{cha: factory, con: plant}", "{cha: factory, cha: factory, con: plant}"),
    ("khoa trung o ten_loai (plant hai lan)", "  plant: {ten_vi: [xưởng]", "  plant: {ten_vi: [x]}\n  plant: {ten_vi: [xưởng]"),
]


def bo_kiem(mod, som=False):
    """-> danh sach ca KHONG dat tren `mod` (loader that hoac ban dot bien). som=True: dung ngay o ca hong dau tien (dot bien chi can
    1 ca bat duoc de coi la 'bi bat'; ket luan 'bi bat / song' khong doi)."""
    sai = []
    kq, b = thu(mod)
    if kq != "ok":
        return ["ca tot (B that) khong nap duoc: %s %s" % (kq, str(b)[:120])]
    try:
        if repr(mod.sinh_kg_tree(b, bc.KG_NODE_SOURCE)) != repr(KT_B0):
            sai.append("ca tot: KG_TREE sinh != KG_TREE hien hanh")
    except Exception as e:  # noqa: BLE001
        sai.append("ca tot: sinh_kg_tree loi %s" % type(e).__name__)
    # vong 3: nha may HQ theo lr.LIVE (1 nguon), khong chep trong loader/B
    gia, lr.LIVE = lr.LIVE, dict(lr.LIVE, ZZ="FAC77")
    try:
        if sorted(mod.nha_may_hq(b).values()) != ["DJVN1", "FAC01", "FAC77"] or \
                sorted(mod.sinh_kg_them(b)["hq"]["nha_may"]) != ["DJVN1", "FAC01", "FAC77"]:
            sai.append("nha_may_hq / sinh_kg_them khong theo lr.LIVE")
    finally:
        lr.LIVE = gia
    # vong 4: thu tu canh cay to chuc la ham thuan cua `chua` + goc (duyet sau, anh em theo thu tu khai) — thu tren cay co nhanh
    try:
        gia_b = {"vai_tro_canh": {"chua": [{"cha": "A", "con": "B"}, {"cha": "A", "con": "C"}, {"cha": "C", "con": "D"},
                                           {"cha": "B", "con": "E"}, {"cha": "Z", "con": "Y"}]},
                 "kg": {"to_chuc": {"goc": "A"}}}  # MHM-P2a-v3: B khong giu cot -> canh chi {cha, con}
        if [tuple(sorted(e.items())) for e in mod.canh_to_chuc(gia_b)] != \
                [(("cha", x), ("con", y)) for x, y in (("A", "B"), ("A", "C"), ("B", "E"), ("C", "D"))]:
            sai.append("canh_to_chuc: thu tu/pham vi canh khong dung (duyet sau tu goc, bo cay khac)")
    except Exception as e:  # noqa: BLE001
        sai.append("canh_to_chuc nem %s" % type(e).__name__)
    if sai and som:
        return sai
    for ten, cu_t, moi_t in KHOA_TRUNG_VAN_BAN:
        t = tempfile.mkdtemp(dir=tmp)
        jb = os.path.join(t, "b.yaml")
        van_ban = open(mhm.DUONG_B, encoding="utf-8").read()
        assert van_ban.count(cu_t) == 1, ten
        open(jb, "w", encoding="utf-8").write(van_ban.replace(cu_t, moi_t))
        try:
            mod.nap_b(jb)
            sai.append("%s (KHONG loi)" % ten)
        except mod.MoHinhMienLoi as e:
            if "trung khoa" not in str(e):
                sai.append("%s (loi nhung khong noi 'trung khoa': %s)" % (ten, str(e)[:80]))
        except Exception as e:  # noqa: BLE001
            sai.append("%s (nem %s)" % (ten, type(e).__name__))
        if sai and som:
            return sai
    for ten, sb, sa, tk in CA_PHAI_LOI:
        kq, b = thu(mod, sb, sa)
        if kq != "loi" or (tk and tk not in b):
            sai.append("%s (%s)" % (ten, "KHONG loi" if kq == "ok" else "thieu %r" % tk if kq == "loi" else "nem " + str(b)))
            if som:
                break
    return sai


def nap_mod(duong, ten):
    spec = importlib.util.spec_from_file_location(ten, duong)
    m = importlib.util.module_from_spec(spec)
    sys.modules[ten] = m
    spec.loader.exec_module(m)
    return m


try:
    # ==================================================================================================================
    # 1. Bo CA_PHAI_LOI tren loader THAT
    # ==================================================================================================================
    sai = bo_kiem(mhm)
    check("loader that: %d ca phai loi deu bi bat, ca tot nap duoc" % len(CA_PHAI_LOI), not sai, sai)
    check("co du ca (HQ>=10, ten>=60, truc>=15, cay/cap>=10, canh trung>=5)", len(CA_PHAI_LOI) >= 140, len(CA_PHAI_LOI))

    # (1) vá lr.LIVE: them nha may thu 3 -> B (2 nha may) phai bi bat; doi gia tri -> bat
    live0 = dict(lr.LIVE)
    try:
        lr.LIVE["X3"] = "FAC77"
        kq, _ = thu(mhm)
        check("vá lr.LIVE them nha may thu 3 -> nap_b phai bao (HQ khong con == LIVE)", kq == "loi", kq)
    finally:
        lr.LIVE.clear()
        lr.LIVE.update(live0)
    try:
        lr.LIVE["DJVN"] = "DJVN2"
        kq, _ = thu(mhm)
        # DOI VI (vong 3): B khong con chep ma nha may nen DOI GIA TRI LIVE khong lam B lech; HQ phai THEO LIVE (truoc: nap_b bao do B chep).
        check("vá lr.LIVE DJVN -> DJVN2 -> nap_b nap duoc va nha_may_hq theo LIVE", kq == "ok" and
              sorted(mhm.nha_may_hq(_).values()) == ["DJVN2", "FAC01"], (kq, _ if kq != "ok" else mhm.nha_may_hq(_)))
    finally:
        lr.LIVE.clear()
        lr.LIVE.update(live0)
    kq, _ = thu(mhm)
    check("sau khi tra lr.LIVE nap_b lai nap duoc", kq == "ok" and lr.LIVE == live0, kq)
    check("A co dung khoa nha may == lr.LIVE (tien de)", set(A0["nha_may"]) == set(lr.LIVE), (set(A0["nha_may"]), set(lr.LIVE)))

    # ---- KG sinh ra: moi ten loai trong ten_loai deu duoc B dung (khong ten thua)
    kq, b = thu(mhm)
    tat_ca = json.dumps({k: v for k, v in B0.items() if k not in ("ten_loai", "hq")}, ensure_ascii=False)
    for k in B0["ten_loai"]:
        check("ten_loai.%s duoc B dung o dau do (khong ten thua)" % k, re.search(r"\b%s\b" % re.escape(k), tat_ca) is not None)
    # kien truc ten: khong hai loai trung ten_vi / ten_en / ten_ko (tang 1 se nhap nhang)
    for ng in mhm.NGON_NGU:
        dem = {}
        for k, v in B0["ten_loai"].items():
            for x in v[ng]:
                dem.setdefault(x.lower(), []).append(k)
        trung = {x: ks for x, ks in dem.items() if len(ks) > 1}
        check("ten_loai: khong hai loai chung mot %s" % ng, not trung, trung)

    # ==================================================================================================================
    # 2. Doi chieu TUNG DONG voi tai lieu DUYET (parse truc tiep file .md)
    # ==================================================================================================================
    def bang(muc_dau, muc_cuoi):
        s = DOC_TXT[DOC_TXT.index(muc_dau):DOC_TXT.index(muc_cuoi)]
        return [[c.strip() for c in l.strip().strip("|").split("|")] for l in s.splitlines()
                if l.startswith("|") and not l.startswith("|---")]

    # --- 2.2
    rows22 = [r for r in bang("### 2.2", "### 2.3") if len(r) == 4 and r[0] not in ("Loại", "HQ (nút ảo)")]
    doc_ten = {}
    ALT = lambda s: [x.strip() for x in re.split(r"\s*[,/()]\s*", s) if x.strip()]  # noqa: E731
    for loai, vi, en, ko in rows22:
        if "/" in loai:   # hang gop: 'equipment_group / code' ; 'stock / zone / bin'
            ten_l = [x.strip() for x in loai.split("/")]
            ten_l = [x if x in B0["ten_loai"] else "equipment_" + x for x in ten_l]
            cot = [[x.strip() for x in c.split("/")] for c in (vi, en, ko)]
            check("2.2 hang gop %s: so ten == so loai" % loai, all(len(c) == len(ten_l) for c in cot), cot)
            for i, k in enumerate(ten_l):
                doc_ten[k] = (ALT(cot[0][i]), [cot[1][i]], [cot[2][i]])
        else:
            doc_ten[loai] = (ALT(vi), ALT(en) if loai not in ("work_station", "equipment_id") else [x.strip() for x in en.split(",")],
                             [x.strip() for x in ko.split(",")])
    # 2.2: vi cua team la 'tổ / team' ; line 'line, dây chuyền' ; shift 'ca'
    check("2.2 doc co 15 loai (tru hq)", len(doc_ten) == 15, sorted(doc_ten))
    for k, (vi, en, ko) in doc_ten.items():
        v = B0["ten_loai"].get(k)
        check("2.2 %s co trong B" % k, v is not None)
        if v is None:
            continue
        check("2.2 %s vi: B %s == doc %s" % (k, v["ten_vi"], vi), v["ten_vi"] == vi)
        check("2.2 %s en: B %s == doc %s" % (k, v["ten_en"], en), v["ten_en"] == en)
        check("2.2 %s ko: B %s == doc %s" % (k, v["ten_ko"], ko), v["ten_ko"] == ko)
    ngoai_doc = sorted(set(B0["ten_loai"]) - set(doc_ten))
    # detail_time bo: chu SP chot Q3=b 24/10 (MHM-P2b1): detail_time KHONG vao KG, gio nghi la thuoc tinh cua ca
    check("ten_loai ngoai bang 2.2 CHI la 3 loai da biet", ngoai_doc == ["material_group", "material_master", "work_form"], ngoai_doc)
    hq22 = [r for r in bang("### 2.2", "### 2.3") if r[0] == "HQ (nút ảo)"]
    check("2.2 hang HQ: toàn công ty / company-wide / 전사", hq22 and hq22[0][1:] == ["toàn công ty", "company-wide", "전사"], hq22)
    check("B.hq ten == bang 2.2", [B0["hq"]["ten_vi"], B0["hq"]["ten_en"], B0["hq"]["ten_ko"]] == [["toàn công ty"], ["company-wide"], ["전사"]])

    # --- 2.3 (parse bang)
    KHOA_CS = {"Sản lượng": "san_luong", "Lượt quét, nguồn 1: sản lượng": "luot_quet_nguon_1_san_luong",
               "Lượt quét, nguồn 2: equipment raw data": "luot_quet_nguon_2_equipment_raw_data", "Lỗi": "loi",
               "Dừng máy / dừng line": "dung_may_dung_line", "OEE": "oee", "Bảo trì": "bao_tri", "Nhân lực": "nhan_luc",
               "Tồn kho": "ton_kho"}
    TOKEN = [("trạm", "work_station"), ("process", "process"), ("máy", "equipment_id"), ("line", "line"), ("bin", "bin")]

    def cap_tu_o(o):
        o = re.sub(r"`[^`]*`|\([^)]*\)", " ", o.replace("**", "")).split("rồi")[0]
        return sorted(v for t, v in TOKEN if re.search(r"(?<![\w])%s(?![\w])" % t, o))

    rows23 = [r for r in bang("### 2.3", "### 2.4") if len(r) == 4 and r[0] != "Chỉ số"]
    check("2.3 doc co 9 chi so", len(rows23) == 9, len(rows23))
    check("B.chi_so == 9 chi so cua doc", set(B0["chi_so"]) == set(KHOA_CS.values()))
    for r in rows23:
        ten = r[0].replace("**", "")
        k = KHOA_CS[ten]
        v = B0["chi_so"][k]
        check("2.3 %s cap_thap_nhat: B %s == doc %s" % (k, v["cap_thap_nhat"], cap_tu_o(r[1])), sorted(v["cap_thap_nhat"]) == cap_tu_o(r[1]))
        check("2.3 %s cap_loc_api: B %s == doc %s" % (k, v["cap_loc_api"], cap_tu_o(r[2])), sorted(v["cap_loc_api"]) == cap_tu_o(r[2]))
        cell = " ".join(r[1:]).replace("**", "")
        for f in ("nguon", "ghi_chu"):
            t = v.get(f, "")
            for manh in [x for x in re.split(r";\s*", t) if x]:
                manh = re.sub(r"^API:\s*", "", manh)
                check("2.3 %s.%s: manh %r co trong dong doc" % (k, f, manh[:40]), manh in cell or manh in r[3].replace("**", ""))
        if k != "ton_kho":
            check("2.3 %s nguon == cot 4 cua doc" % k, v.get("nguon", "") == r[3].replace("**", ""), (v.get("nguon"), r[3]))
    check("2.3 ton_kho can_kiem (doc: 'cần kiểm')", B0["chi_so"]["ton_kho"].get("can_kiem") is True)
    check("2.3 gop_len_cha: so dem cong; ti le tinh lai tu tu/mau",
          B0["gop_len_cha"] == {"so_dem": "cong", "ti_le": "tinh_lai_tu_tu_mau"} and "tính lại từ tử / mẫu" in DOC_TXT)

    # --- 2.1 (so lieu chep tu doc)
    CHUA = {("factory", "plant"), ("plant", "team"), ("team", "group"), ("group", "part"), ("part", "line"),
            ("line", "process"), ("process", "work_station"), ("work_station", "equipment_id"), ("stock", "zone"),
            ("zone", "bin")}
    CAY_CA = {("work_form", "shift_info")}   # shift_info->detail_time bo: chu SP chot Q3=b 24/10 (MHM-P2b1): detail_time KHONG vao KG, gio nghi la thuoc tinh cua ca
    got = {(e["cha"], e["con"]) for e in VT(B0)["chua"]}
    check("2.1 chua == doc (factory..may; stock->zone->bin)", CHUA <= got, sorted(CHUA - got))
    check("2.1 chua con lai chi la cay Ca (doc dau trang + L4)", got - CHUA == CAY_CA, sorted(got - CHUA))
    check("2.1 phan_loai == doc", {(e["cha"], e["con"]) for e in VT(B0)["phan_loai"]} ==
          {("equipment_group", "equipment_code"), ("equipment_code", "equipment_id"), ("material_group", "material_master")})
    check("2.1 tham_chieu == doc (line->stock, vat tu->stock; cha la stock theo A)",
          {(e["cha"], e["con"]) for e in VT(B0)["tham_chieu"]} == {("stock", "line"), ("stock", "material_master")})
    check("doc dau trang nhac cay Ca work_form -> shift_info (Q3=b 24/10: detail_time la thuoc tinh ca)",
          "- work_form → shift_info (cây Ca" in DOC_TXT and "detail_time KHÔNG phải cấp" in DOC_TXT)

    # --- 2.4 luat: cap theo van ban, B.noi_dung chua cac cau KHOA cua doc
    CAP_DOC = {"L1": {"work_station", "process", "equipment_id", "line"}, "L2": {"line", "process", "work_station", "equipment_id"},
               "L3": set(), "L4": {"shift_info"}, "L5": set(), "L6": {"line", "work_station", "equipment_id", "stock", "bin"}}
    check("2.4 B co dung 6 luat L1..L6", [x["ma"] for x in B0["luat"]] == list(CAP_DOC), [x["ma"] for x in B0["luat"]])
    for x in B0["luat"]:
        check("2.4 %s cap == doc" % x["ma"], set(x.get("cap") or []) == CAP_DOC[x["ma"]])
    CAU_KHOA = {
        "L1": ["t_md_equipment_id.i_equipment_workstation_id", "MANUAL", "final_yn=Y"],
        "L2": ["DISTINCT serial", "cả hai số và mức lệch", "Không phán đạt / không đạt khi chưa có ngưỡng", "Không bao giờ trả lượt quét bằng lỗi / OEE / dừng máy"],
        "L3": ["22:00 hôm qua", "kỳ đã đóng", "ghép hai phần"],
        "L4": ["06:00 → 06:00", "00:00 → 24:00", "t_md_factory_configuration", "không có lịch ca"],
        "L6": ["đúng loại cấp", "danh mục MES (API)", "chưa có trong danh mục tới tối qua", "Không đoán"],
    }
    plain = DOC_TXT.replace("**", "").replace("`", "")
    for ma, cum in CAU_KHOA.items():
        nd = " ".join(lu(B0, ma)["noi_dung"].split()).replace("`", "")
        for c in cum:
            check("2.4 %s: cau khoa %r co o ca B.noi_dung va doc" % (ma, c[:30]), c.replace("`", "") in nd and c.replace("`", "") in plain)
    # --- 4 / 8
    check("muc 4: bo *_CLOUD, ten, kem so tung nha may", B0["hq"]["bo_ma_nha_may"] == ["*_CLOUD"] and "kem so" not in "x" and "Luôn kèm số từng nhà máy" in DOC_TXT)
    check("muc 4: HQ = lr.LIVE tru *_CLOUD (FAC01 + DJVN1); B khong chep danh sach", "nha_may" not in B0["hq"] and mhm.nha_may_hq(B0) == lr.LIVE == {"TMS": "FAC01", "DJVN": "DJVN1"})
    check("muc 8 #6 thu tu KG Ca -> Thiet bi -> Kho (P2, khong thuoc B)", "Ca → Thiết bị → Kho" in DOC_TXT)
    lt = B0["kg"]["loai_tram"]
    check("muc 8 #2 loai tram: nguoi = khong may + MANUAL; khong = khong may + khong quet",
          "MANUAL" in lt["nguoi"]["dieu_kien"] and "không có máy" in lt["nguoi"]["dieu_kien"])

    # ==================================================================================================================
    # 3. MUC B NGOAI TAI LIEU (INFO) + kiem chung co ly
    # ==================================================================================================================
    print("INFO B-ngoai-tai-lieu #1: ten 4 loai %s (khong co trong bang 2.2) — xem bang MES trong bao cao" % ngoai_doc)
    luat4 = lu(B0, "L4")
    sx = set(TRUC(B0)["san_xuat"]["chi_so"])
    check("L4.truc.san_xuat == 5 chi so doc liet ke (san luong, loi, dung may, OEE, luot quet x2)",
          sx == {"san_luong", "luot_quet_nguon_1_san_luong", "luot_quet_nguon_2_equipment_raw_data", "loi", "dung_may_dung_line", "oee"}, sx)
    check("L4.truc.lich == ton_kho + nhom_khac mua_hang (doc: 'Kho, mua hàng')",
          TRUC(B0)["lich"]["chi_so"] == ["ton_kho"] and TRUC(B0)["lich"]["nhom_khac"] == ["mua_hang"])
    chua_truc = sorted(set(B0["chi_so"]) - sx - set(TRUC(B0)["lich"]["chi_so"]))
    print("INFO B-ngoai-tai-lieu #2: chi so KHONG gan truc ngay nao (tai lieu cung khong noi): %s" % chua_truc)
    check("chi so khong gan truc chi la bao_tri va nhan_luc", chua_truc == ["bao_tri", "nhan_luc"], chua_truc)
    print("INFO B-ngoai-tai-lieu #3: gio_bat_dau_tu / nhom_khac:mua_hang / khoa `cay` cua luat — khong co trong tai lieu duoi dang khoa")
    # `cay` doc lap: cap phai nam trong cay tinh bang CANH CUA A (khong phai chua cua B) + cay toi thieu
    def xuong(goc, canh_dung):
        thay, cho = set(), list(goc)
        while cho:
            x = cho.pop()
            if x not in thay:
                thay.add(x)
                cho.extend(c for (p, c) in canh_dung if p == x)
        return thay

    # vong 3: khoa `cay` bo; goc cay = loai khong co cha 'chua' (suy tu B.chua), cap phai nam duoi MOT goc theo canh A
    chua_b = [(e["cha"], e["con"]) for e in VT(B0)["chua"]]
    GOC = sorted({p for p, _c in chua_b} - {c for _p, c in chua_b})
    check("goc cay 'chua' suy ra = factory, stock, work_form", GOC == ["factory", "stock", "work_form"], GOC)
    for x in B0["luat"]:
        if not x.get("cap"):
            continue
        phu = {r: xuong([r], CANH_A) for r in GOC}
        check("luat %s: moi cap nam duoi mot goc cay (theo canh A, doc lap voi B.chua)" % x["ma"],
              all(any(c in phu[r] for r in GOC) for c in x["cap"]), x["cap"])
    check("shift_info nam duoi work_form theo A", "shift_info" in xuong(["work_form"], CANH_A))
    check("khong khoa `cay` o luat nao", all("cay" not in x for x in B0["luat"]))

    # ==================================================================================================================
    # 4. DAU-CUOI: cau chat -> /analyze
    # ==================================================================================================================
    probe_py = os.path.join(tmp, "probe_analyze.py")
    with open(probe_py, "w", encoding="utf-8") as f:
        f.write(r'''# -*- coding: utf-8 -*-
import json, os, sys
BACKEND = os.path.abspath(sys.argv[1])
for k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")]:
    os.environ.pop(k, None)
os.environ.update({"EXTERNAL_API_BASE_URL": "http://mes-gia.invalid", "EXTERNAL_API_TOKEN": "x", "OEE_API_TOKEN": "x",
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "API_KEYS": "khoa-probe-t2", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "false",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b:x@127.0.0.1:1/khong_co"})
sys.path.insert(0, BACKEND)
os.chdir(BACKEND)
from fastapi.testclient import TestClient
import app.app as A
c = TestClient(A.app)
out = []
for loc, q in json.loads(sys.argv[2]):
    r = c.post("/analyze", json={"input": q, "context": {"locale": loc}}, headers={"Authorization": "Bearer khoa-probe-t2"})
    j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    out.append({"loc": loc, "q": q, "http": r.status_code, "intent": (j.get("intent") or {}).get("intent"),
                "chat": (j.get("chat_text") or "")})
print("KQ=" + json.dumps({"kq": out, "bc": "app.dw.build_core" in sys.modules, "mhm": "app.dw.mo_hinh_mien" in sys.modules},
                         ensure_ascii=False))
''')
    CAU = [("vi", "dữ liệu của DJVN cập nhật khi nào"), ("vi", "dữ liệu mới nhất của TMS đến ngày nào?"),
           ("en", "how recent is the DJVN data?"), ("ko", "DJVN 데이터는 언제까지 있어요?")]

    def chay_nhieu(thu_muc_backend):
        """Chay probe tren NHIEU cay Backend DONG THOI (moi cay 1 tien trinh, 1 lan khoi dong app cho ca 4 cau) roi gom ket qua.
        (Doi cach XAY test de qua 300 s khi may nang: truoc day 3 lan khoi dong app noi tiep; ky vong khong doi.)"""
        tien = []
        for bd in thu_muc_backend:
            env = dict(os.environ)
            env["PYTHONPATH"] = bd
            tien.append(subprocess.Popen([sys.executable, probe_py, bd, json.dumps(CAU)], stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE, text=True, env=env, cwd=bd))
        kq = []
        for t in tien:
            try:
                out, err = t.communicate(timeout=300)
            except subprocess.TimeoutExpired:
                t.kill()
                out, err = t.communicate()
                kq.append((None, "het gio 300 s"))
                continue
            dong = [x for x in out.splitlines() if x.startswith("KQ=")]
            kq.append((None, err[-300:]) if t.returncode != 0 or not dong else (json.loads(dong[-1][3:]), ""))
        return kq

    def chuan(kq):  # bo gio hoi (dong 'tinh den HH:MM') de so sanh
        return [dict(x, chat=re.sub(r"\d\d:\d\d", "HH:MM", x["chat"])) for x in kq["kq"]]

    cu_root = tempfile.mkdtemp(dir=tmp)
    ar = subprocess.run("git -C %s archive %s Backend | tar -x -C %s" % (REPO, COMMIT_CU, cu_root), shell=True,
                        capture_output=True, check=False)
    check("git archive %s Backend" % COMMIT_CU, ar.returncode == 0, ar.stderr[-200:])
    # B hong trong ban sao: /analyze KHONG 500, nhung moc go-live mat (INFO — ghi nhan hanh vi, khong sua)
    hong = os.path.join(tmp, "hong")
    shutil.copytree(BACKEND, hong, ignore=shutil.ignore_patterns("tests", "__pycache__", ".venv", "*.log", "*.pyc"))
    yb = os.path.join(hong, "app", "config", "mo_hinh_mien.yaml")
    d = yaml.safe_load(open(yb, encoding="utf-8"))
    d["hq"]["nha_may"] = {"TMS": "FAC01", "DJVN": "DJVN9"}   # B chep danh sach nha may (bi cam)
    with open(yb, "w", encoding="utf-8") as f:
        yaml.safe_dump(d, f, allow_unicode=True)
    (kq_moi, e1), (kq_cu, e2), (kq_h, e3) = chay_nhieu([BACKEND, os.path.join(cu_root, "Backend"), hong])
    check("probe /analyze chay duoc tren cay nay", kq_moi is not None, e1)
    check("probe /analyze chay duoc tren %s" % COMMIT_CU, kq_cu is not None, e2)
    if kq_moi and kq_cu:
        for x in kq_moi["kq"]:
            check("chat->/analyze [%s] %r: HTTP 200, intent data_freshness" % (x["loc"], x["q"][:30]),
                  x["http"] == 200 and x["intent"] == "data_freshness", (x["http"], x["intent"]))
        check("chat->/analyze: 4 cau == %s (tru gio hoi)" % COMMIT_CU, chuan(kq_moi) == chuan(kq_cu),
              json.dumps(chuan(kq_moi), ensure_ascii=False)[:400])
        check("nhanh moi: build_core + mo_hinh_mien nam trong tien trinh /analyze (nap_b da chay luc import)",
              kq_moi["bc"] and kq_moi["mhm"], (kq_moi["bc"], kq_moi["mhm"]))
        for x in kq_moi["kq"]:
            if "DJVN" in x["q"]:
                check("[%s] cau tra loi DJVN co moc 06/2026 (tu build_core.GO_LIVE_MONTH => nap_b OK)" % x["loc"], "06/2026" in x["chat"], x["chat"][-160:])
        check("B hong (HQ lech LIVE) trong ban sao: /analyze van tra loi duoc (probe chay)", kq_h is not None, e3)
        if kq_h:
            ok200 = all(x["http"] == 200 for x in kq_h["kq"])
            mat = [x for x in kq_h["kq"] if "DJVN" in x["q"] and "06/2026" not in x["chat"]]
            check("B hong: /analyze KHONG tra loi sai (HTTP 500 hoac thieu moc, khong bia)", (not ok200) or len(mat) >= 2,
                  [x["http"] for x in kq_h["kq"]])
            print("INFO B hong (HQ lech LIVE) trong ban sao: HTTP %s — nap_b ne MoHinhMienLoi luc import build_core "
                  "(data_freshness -> dw_reader -> hoi_sau -> build_core) => cau 'du lieu den khi nao' 500, fail-closed" %
                  [x["http"] for x in kq_h["kq"]])

    # ==================================================================================================================
    # 5. DOT BIEN MA loader (>= 14) — ban sao mo_hinh_mien.py trong mkdtemp; moi cai PHAI lam do bo_kiem
    # ==================================================================================================================
    goc = open(os.path.join(BACKEND, "app", "dw", "mo_hinh_mien.py"), encoding="utf-8").read()
    # VONG 3: loader viet lai thanh SCHEMA + duyet chung; neo (chuoi can thay) tro vao ma moi, MOI dot bien van PHAI lam do bo_kiem.
    # Doi neo vi ma doi (khong ha ky vong). D9/D14 cu (cay rong) het y nghia vi khoa `cay` bo -> thay bang D9 (chi so chua gan truc).
    DOT_BIEN = [
        ("D1 schema cho phep B khai hq.nha_may", 'for ng in NGON_NGU}}),   # KHONG co `nha_may`', 'for ng in NGON_NGU}}, {"nha_may": DICT(STR_NE, STR_NE)}),   # KHONG co `nha_may`'),
        ("D2 nha_may_hq khong theo lr.LIVE", "for k, v in load_raw.LIVE.items() if not any", 'for k, v in {"TMS": "FAC01"}.items() if not any'),
        ("D3 truc chi duyet san_xuat (bo truc lich khoi vong gan)", 'TRUC_NGAY = ("san_xuat", "lich")', 'TRUC_NGAY = ("san_xuat",)'),
        ("D4 chi so o hai truc khong bi bao", "                if x in o_dau:", "                if False:"),
        ("D5 chi so khong co trong chi_so cua B khong bi bao", '                if x not in b["chi_so"]:', "                if False:"),
        ("D6 bo kiem gio_bat_dau_tu co trong A", "            elif any(v[len(TIEN_TO):] not in tap for tap in self.loai_a.values()):", "            elif False:"),
        ("D7 gio_bat_dau_tu chi can co o nha may dau", "            elif any(v[len(TIEN_TO):] not in tap for tap in self.loai_a.values()):",
         "            elif any(v[len(TIEN_TO):] not in tap for tap in list(self.loai_a.values())[:1]):"),
        ("D8 L4 khong bat buoc khai truc", 'if not l4 or "truc" not in l4[0]:', "if False:"),
        ("D9 chi so chua gan truc khong bi bao", 'for x in sorted(set(b["chi_so"]) - set(o_dau)):', "for x in []:"),
        ("D10 cap ngoai cay khong bi bao", '        for x in lu["cap"]:\n            if x not in cay_cua:', '        for x in lu["cap"]:\n            if False and x not in cay_cua:'),
        ("D11 cay 'chua' khong di xuong con", "cho.extend(con_cua.get(x, ()))", "cho.extend(())"),
        ("D12 canh trung vai tro khong bi bao", "            if k in da_khai:", "            if False:"),
        ("D13 ten thieu cho loai B dung khong bi bao", "for k in sorted(kiem.dung - set(ten), key=str):", "for k in []:"),
        ("D14 loai co hai cha 'chua' khong bi bao", "        if len(chas) > 1:", "        if False:"),
        ("D15 loai o chi_so.cap_thap_nhat khong tinh la 'dung'", '"cap_thap_nhat": LIST(LOAI, True)', '"cap_thap_nhat": LIST(STR_NE, True)'),
        ("D16 chi kiem ten_vi, bo ten_ko", 'NGON_NGU = ("ten_vi", "ten_en", "ten_ko")', 'NGON_NGU = ("ten_vi", "ten_en")'),
        ("D17 A chi kiem nha may dau (loai)", "            for nm, tap in self.loai_a.items():\n                if v not in tap:",
         "            for nm, tap in list(self.loai_a.items())[:1]:\n                if v not in tap:"),
        ("D18 canh chi kiem nha may dau", "        for nm, tap in canh.items():\n            if (cha, con) not in tap:",
         "        for nm, tap in list(canh.items())[:1]:\n            if (cha, con) not in tap:"),
        ("D19 kg.to_chuc.goc khong phai goc cay chua khong bi bao (vong 4: truoc la 'canh khong thuoc chua'; MHM-P2a-v3: neo theo bien goc_tc)", '    if goc_tc not in goc:', "    if False:"),
        ("D20 loai_tram schema bo khoa 'khong'", '"loai_tram": OBJ({"may": _LOAI_TRAM, "nguoi": _LOAI_TRAM, "khong": _LOAI_TRAM}),',
         '"loai_tram": OBJ({"may": _LOAI_TRAM, "nguoi": _LOAI_TRAM}),'),
        ("D21 tien to t_md_ doi", 'TIEN_TO = "t_md_"', 'TIEN_TO = "t_mx_"'),
        ("D22 ten rong chuoi duoc chap nhan", 'self.loi.append("%s: non-empty string required" % duong)', "pass"),
        ("D23b khoa la khong bi bao", "            if kk not in bat_buoc and kk not in tuy_chon:", "            if False:"),
        ("D24 kieu list khong kiem (nem ngoai le tran)", '            if not isinstance(v, list):\n                return self.loi.append("%s phai la danh sach" % duong)',
         "            if False:\n                pass"),
        # MHM-P2a-v3: D25/D32/D36 tro lai doan P2a tuong duong (cot tu A o pha 3; B khai cot = khoa la o SCHEMA)
        ("D25 to_chuc thieu cot cua cha khong bi bao (P2a: canh A thieu cot o pha 3 khong bao)",
         '            if l:\n                loi.append("kg (cay KG): " + l)\n            else:\n                b[dich][k] = cot',
         '            if False:\n                pass\n            else:\n                b[dich][k] = cot'),
        ("D32 to_chuc co cot thua cho loai khong la cha khong bi bao (P2a: SCHEMA cho B khai lai cot_nha_may_cha)",
         '"to_chuc": OBJ({"goc": LOAI}),', '"to_chuc": OBJ({"goc": LOAI}, {"cot_nha_may_cha": DICT(STR_NE, STR_NE)}),'),
        ("D33 YAML khoa trung lai bi nuot (loader thuong)", "            b = nap_chat(f)", "            b = __import__('yaml').safe_load(f)"),
        # vong 5 (coder): ten_chuan them bo ky tu rong 0 + gop khoang trang -> chi doi CHUOI NEO (dong return moi); dot bien giu nguyen
        # vong 5c (S2): thu tu bo vo hinh -> NFKC -> casefold -> NFKC -> lai chi doi CHUOI NEO; dot bien giu nguyen
        ("D34 ten trung chi so voi strip().lower() (khong NFKC)", 'return " ".join(unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", x.translate(_BO_VO_HINH)).casefold()).split())', "return x.strip().lower()"),
        ("D35 ten trung chi NFC (khong NFKC/casefold)", 'return " ".join(unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", x.translate(_BO_VO_HINH)).casefold()).split())', 'return unicodedata.normalize("NFC", x).strip()'),
        ("D36 canh to chuc khong theo goc (lay moi canh chua)", '[b["kg"]["to_chuc"]["goc"]])]', '[e["cha"] for e in b["vai_tro_canh"]["chua"]])]'),   # MHM-P2b1: canh_to_chuc goi _duyet_sau
        ("D37 canh to chuc theo thu tu khai (khong duyet sau): bo reversed", "cho.extend(reversed(con_cua.get(x, ())))", "cho.extend(con_cua.get(x, ()))"),
        ("D26 A.nha_may khong can == lr.LIVE", 'if set(a["nha_may"]) != set(load_raw.LIVE):', "if False:"),
        ("D27 khong tu gom loai B dung", "            self.dung.add(v)\n", "            pass\n"),
        ("D28 luat trung ma khong bi bao", '    for ma in sorted({m for m in ma_luat if ma_luat.count(m) > 1}):', "    for ma in []:"),
        ("D29 ten trung giua hai loai khong bi bao", "            if len(ks) > 1:\n                loi.append(\"ten_loai:", "            if False:\n                loi.append(\"ten_loai:"),
        ("D30 bo_ma_nha_may loai het nha may khong bi bao", "    if not nha_may_hq(b):", "    if False:"),
        ("D31 ten_loai thua khong bi bao", "        for k in sorted(set(ten) - kiem.dung, key=str):", "        for k in []:"),
    ]
    kq_dot = []
    for ten, cu_, moi in DOT_BIEN:
        check("%s: chuoi goc ton tai dung 1 lan" % ten, goc.count(cu_) == 1, goc.count(cu_))
        if goc.count(cu_) != 1:
            continue
        thu_muc = tempfile.mkdtemp(dir=tmp)
        duong = os.path.join(thu_muc, "mhm_dot_bien.py")
        with open(duong, "w", encoding="utf-8") as f:
            f.write(goc.replace(cu_, moi))
        try:
            m = nap_mod(duong, "mhm_dot_bien_%d" % len(kq_dot))
            sai = bo_kiem(m, som=True)
        except Exception as e:  # noqa: BLE001
            sai = ["module khong nap/chay: %s" % type(e).__name__]
        kq_dot.append((ten, len(sai)))
        check("%s -> bo kiem PHAI do (bat duoc)" % ten, bool(sai), "SONG: dot bien khong bi bat")
    print("INFO dot bien ma loader: %d/%d bi bat; song: %s" % (sum(1 for _, n in kq_dot if n), len(kq_dot),
                                                              [t for t, n in kq_dot if not n]))
    # sinh_kg_tree: dot bien nho -> KG_TREE khac
    # MHM-P2a-v3: neo D23 tro lai dong sinh_kg_tree P2a (cot tu A); dot bien giu nguyen: doi loai con <-> cha
    cu_ = 'kq.append((c, TIEN_TO + e["con"], b["_id"][e["con"]], b["_cot_fk"][k], b["_cot_nha_may_cha"][k], p,'
    check("D23 chuoi sinh_kg_tree ton tai", goc.count(cu_) == 1)
    thu_muc = tempfile.mkdtemp(dir=tmp)
    duong = os.path.join(thu_muc, "mhm_d23.py")
    with open(duong, "w", encoding="utf-8") as f:
        f.write(goc.replace(cu_, cu_.replace("((c, TIEN_TO", "((p, TIEN_TO")))
    m = nap_mod(duong, "mhm_d23")
    kq, b = thu(m)
    check("D23 sinh_kg_tree doi loai con <-> cha -> KG_TREE != hien hanh (bi bat)",
          kq == "ok" and repr(m.sinh_kg_tree(b, bc.KG_NODE_SOURCE)) != repr(KT_B0))

    # ==================================================================================================================
    # 6. LO KIEM (INFO) — nap_b khong bat; khong lam do (khong sai so lieu hien tai) nhung can biet
    # ==================================================================================================================
    LO = [
        ("A mat nha may DJVN (A khong con khoa == lr.LIVE)", None, lambda a: a["nha_may"].pop("DJVN")),
        ("luat.cay co ten LA khi cap rong (L3.cay=['ten_la'])", lambda d: lu(d, "L3").update(cay=["ten_la"]), None),
        ("luat.cay co loai-chua-co-ten khi cap rong", lambda d: lu(d, "L3").update(cay=[X1]), None),
        ("to_chuc.cot_nha_may_cha rong (B khai lai)", lambda d: d["kg"]["to_chuc"].update(cot_nha_may_cha={}), None),
        ("to_chuc bo cot cua process (A: canh process->work_station mat cot_nha_may)", None,
         lambda a: [e.pop("cot_nha_may") for e in a_canh(a, "process", "work_station")]),
        ("equipment_id co 2 cha 'chua' (them equipment_code->equipment_id vao chua)",
         lambda d: (VT(d)["phan_loai"].remove({"cha": "equipment_code", "con": "equipment_id"}),
                    VT(d)["chua"].append({"cha": "equipment_code", "con": "equipment_id"})), None),
        ("xoa het luat L4", lambda d: d["luat"].remove(L4(d)), None),
        ("L4 doi ma -> L4x va bo truc", lambda d: (lambda x: (x.pop("truc"), x.update(ma="L4x")))(L4(d)), None),
        ("chi so oee chuyen tu truc san_xuat sang lich",
         lambda d: (TRUC(d)["san_xuat"]["chi_so"].remove("oee"), TRUC(d)["lich"]["chi_so"].append("oee")), None),
        ("gio_bat_dau_tu = t_md_stock (bang ton tai nhung khong phai factory_configuration)",
         lambda d: TRUC(d)["san_xuat"].update(gio_bat_dau_tu="t_md_stock"), None),
        ("chi_so moi khong gan truc ngay", lambda d: d["chi_so"].update(moi={"cap_thap_nhat": ["line"], "cap_loc_api": []}), None),
        ("hq.ma sai", lambda d: d["hq"].update(ma="XX"), None),
        ("hq.bo_ma_nha_may rong", lambda d: d["hq"].update(bo_ma_nha_may=[]), None),
        ("hai luat cung ma L1", lambda d: d["luat"].append(copy.deepcopy(lu(d, "L1"))), None),
        ("ten_vi trung giua 2 loai", lambda d: d["ten_loai"]["plant"].update(ten_vi=["nhà máy"]), None),
        ("ten_vi la so [123]", lambda d: d["ten_loai"]["plant"].update(ten_vi=[123]), None),
        ("luat.cap = null", lambda d: lu(d, "L1").update(cap=None), None),
        ("khoa la 'loai' o luat (ten loai khong qua kiem)", lambda d: lu(d, "L3").update(loai=[X1]), None),
    ]
    for ten, sb, sa in LO:
        kq, r = thu(mhm, sb, sa)
        print("INFO %s %s -> %s" % ("LO (nap_b KHONG bat)" if kq == "ok" else "ok (nap_b bat)", ten, kq if kq != "loi" else "loi"))
    NEM = [("L4 gio_bat_dau_tu la list", lambda d: TRUC(d)["san_xuat"].update(gio_bat_dau_tu=["t_md_factory_configuration"])),
           ("L4 chi_so chua phan tu list", lambda d: TRUC(d)["lich"]["chi_so"].append(["oee"])),
           ("luat.cap chua phan tu list", lambda d: lu(d, "L1")["cap"].append(["x"])),
           ("canh thieu 'con'", lambda d: VT(d)["chua"].append({"cha": "plant"})),
           ("canh la chuoi", lambda d: VT(d)["chua"].append("plant->team")),
           ("chi_so.oee = None", lambda d: d["chi_so"].update(oee=None)),
           ("phan tu luat la chuoi", lambda d: d["luat"].append("L9"))]
    for ten, sb in NEM:
        kq, r = thu(mhm, sb)
        print("INFO dau vao la: %s -> %s %s" % (ten, kq, r if kq == "nem" else ""))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
