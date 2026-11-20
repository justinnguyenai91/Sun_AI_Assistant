# -*- coding: utf-8 -*-
"""MHM-P0 — TESTER doc lap (commit 2c8caefe, goc 17cf29a). Khong sua file cua coder.
Chay: python tests/test_mhm_p0_tester.py (tu Backend). Buoc nang (sinh lai JSON tu backup that, ~3,5-4 phut) CHI chay khi
dat bien SUN_P0_REGEN_DIR = thu muc da chua luoc_do_mes.json + phuluc.md sinh bang
  python -m app.dw.quet_luoc_do --backup TMS=... --backup DJVN=... --json <dir>/luoc_do_mes.json --so-sanh --ra <dir>/phuluc.md
(khong dat -> bo qua muc 1, in 'INFO BO QUA'). Khong noi DB, khong Groq. Ghi vao mkdtemp cua minh."""
import copy
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
ROOT = os.path.dirname(BACKEND)
sys.path.insert(0, BACKEND)
os.chdir(BACKEND)
CONFIG = os.path.join(BACKEND, "app", "config")
fails = 0
n = 0


def check(name, cond, chi_tiet=""):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name, chi_tiet)


def thong_tin(s):
    print("INFO", s)


A_PATH = os.path.join(CONFIG, "luoc_do_mes.json")
A = json.load(open(A_PATH, encoding="utf-8"))
DOC = open(os.path.join(ROOT, "docs", "mo-hinh-mien-20261022.md"), encoding="utf-8").read()
PHULUC = DOC[DOC.index("## Phụ lục A"):]

# ---------------------------------------------------------------- 1. sinh lai tu backup that
regen = os.environ.get("SUN_P0_REGEN_DIR")
if regen and os.path.exists(os.path.join(regen, "luoc_do_mes.json")):
    a = open(os.path.join(regen, "luoc_do_mes.json"), "rb").read()
    b = open(A_PATH, "rb").read()
    check("1: JSON sinh lai tu backup 2026-10-21_2200 GIONG TUNG BYTE voi app/config/luoc_do_mes.json", a == b)
    check("1: JSON sinh lai == JSON repo ve noi dung", json.loads(a) == A)
    md = open(os.path.join(regen, "phuluc.md"), encoding="utf-8").read()
    check("1: Markdown sinh lai == Phu luc A trong tai lieu (ca khoi)", md.strip() == PHULUC.strip())
    dm = [l.rstrip() for l in md.splitlines() if l.strip()]
    dp = [l.rstrip() for l in PHULUC.splitlines() if l.strip()]
    check("1: Markdown sinh lai == Phu luc A theo tung dong", dm == dp)
else:
    thong_tin("BO QUA muc 1 (khong co SUN_P0_REGEN_DIR)")

# ---------------------------------------------------------------- 2. cay / canh JSON doi chieu Phu luc A
dong_cay = re.findall(r"^( *)- \*\*(t_md_[a-z0-9_]+)", PHULUC.split("### A.2")[0], flags=re.M)
ngan, canh_pl = [], set()
for sp, ten in dong_cay:
    d = len(sp) // 2
    del ngan[d:]
    if ngan:
        canh_pl.add((ten, ngan[-1]))
    ngan.append(ten)
for nm, v in A["nha_may"].items():
    canh_j = {(c["con"], c["cha"]) for c in v["canh"]}
    vong = {("t_md_gr_planning", "t_md_purchase_gr_plan"), ("t_md_purchase_gr_plan", "t_md_gr_planning")}
    check("2: %s: canh trong cay Phu luc A.1 == canh JSON tru 1 vong 2 bang khong co goc (A.1 %d / JSON %d)" % (nm, len(canh_pl), len(canh_j)),
          canh_pl == canh_j - vong and vong <= canh_j, sorted(canh_pl ^ canh_j)[:6])
    thong_tin("2: vong gr_planning<->purchase_gr_plan co trong JSON nhung khong hien thi trong cay A.1 (khong goc): %s"
              % ("purchase_gr_plan" in PHULUC))
    cs = {(c["con"], c["cha"]): c for c in v["canh"]}
    chuoi = ["factory", "plant", "team", "group", "part", "line", "process", "work_station", "equipment_id"]
    ok = all(("t_md_" + chuoi[i + 1], "t_md_" + chuoi[i]) in cs for i in range(len(chuoi) - 1))
    check("2: %s: chuoi factory>plant>team>group>part>line>process>work_station>equipment_id du 8 canh" % nm, ok)
    check("2: %s: equipment_id co dung hai cha: equipment_code + work_station" % nm,
          {c["cha"] for c in v["canh"] if c["con"] == "t_md_equipment_id"} == {"t_md_equipment_code", "t_md_work_station"})
    check("2: %s: work_station noi cot process_id, equipment noi i_equipment_workstation_id (nguon fk)" % nm,
          cs[("t_md_work_station", "t_md_process")]["cot"] == ["process_id"]
          and cs[("t_md_equipment_id", "t_md_work_station")]["cot"] == ["i_equipment_workstation_id"]
          and cs[("t_md_equipment_id", "t_md_work_station")]["nguon"] == "fk")
    check("2: %s: kho stock>zone>bin, equipment_group>equipment_code>equipment_id" % nm,
          all(k in cs for k in (("t_md_zone", "t_md_stock"), ("t_md_bin", "t_md_zone"),
                                ("t_md_equipment_code", "t_md_equipment_group"),
                                ("t_md_equipment_id", "t_md_equipment_code"))))
    check("2: %s: khong loai cap nao la *_history; factory la goc" % nm,
          not [b for b in v["loai_cap"] if b.endswith("_history")] and v["loai_cap"]["t_md_factory"]["goc"] is True)
    check("2: %s: moi canh tro toi loai cap co that" % nm,
          all(c["con"] in v["loai_cap"] and c["cha"] in v["loai_cap"] for c in v["canh"]))
check("2: so canh 109, bo bac cau 44, history 104 (khop muc 1 tai lieu)",
      all(len(v["canh"]) == 109 and v["bo_bac_cau"] == 44 and v["bang_lich_su"] == 104 for v in A["nha_may"].values()))
check("2: nguon fk = 106 / ten = 3 (muc 1)", sum(c["nguon"] == "fk" for c in A["nha_may"]["TMS"]["canh"]) == 106
      and sum(c["nguon"] != "fk" for c in A["nha_may"]["TMS"]["canh"]) == 3)
check("2: JSON khong co dau thoi gian",
      not re.search(r"20\d\d-\d\d-\d\dT\d\d:", open(A_PATH, encoding="utf-8").read()))

# ---------------------------------------------------------------- 3. test_luoc_do: loi 5.4 + dot bien rieng
src = open(os.path.join(HERE, "test_luoc_do.py"), encoding="utf-8").read()
dau = src[:src.index("A_PATH = os.path.join(CONFIG")]
ns = {"__file__": os.path.join(HERE, "test_luoc_do.py"), "__name__": "ld_head"}
exec(compile(dau, "test_luoc_do_head", "exec"), ns)
kiem, doc_yaml = ns["kiem"], ns["doc_yaml"]
A_LOAI = {b[5:] for v in A["nha_may"].values() for b in v["loai_cap"]}
CFG = doc_yaml(CONFIG)
LOI = kiem(CFG, A, A_LOAI)
txt = "\n".join(LOI)
for ten, dau_ in (("processType dimensions", "dimensions `processType`"), ("processType params", "params `processType`"),
                  ("equipment dimension", "dimensions `equipment`"), ("equipment group_by", "group_by `equipment`"),
                  ("khung tram: equipment", "khung.doi_tuong_loai.tram: equipment"),
                  ("khung cong_doan: null", "khung.doi_tuong_loai.cong_doan: null"),
                  ("khung may: equipment", "khung.doi_tuong_loai.may: equipment"),
                  ("thieu plant", "cap `plant`"), ("thieu team", "cap `team`"), ("thieu group", "cap `group`"),
                  ("thieu part", "cap `part`"), ("thieu work_station", "cap `work_station`"),
                  ("thieu stock (kho)", "cap `stock`"), ("thieu shift_info (ca)", "cap `shift_info`"),
                  ("ten_ko thieu", "thieu ten_ko")):
    check("3: bao dung loi 5.4 '%s'" % ten, dau_ in txt)
check("3: tong 27 loi", len(LOI) == 27, len(LOI))
check("3: KHONG bao nham cap co chieu that (line/factory/process)",
      not re.search(r"thieu chieu cho cap `(line|factory|process)`", txt))
NC = {x.lower() for x in ns["NGOAI_CAY"]} | {x.lower() for x in ns["NGOAI_CAY_KHUNG_NULL"]}
chuan_a = {ns["chuan"](x) for x in A_LOAI} | {x.lower() for x in A_LOAI}
check("3: NGOAI_CAY khong trung ten loai cap nao trong A (%s)" % sorted(NC & chuan_a), not (NC & chuan_a))
check("3: NGOAI_CAY khong co processType / equipment / shift / tram / plant / kho / ca ...",
      not (NC & {"processtype", "process_type", "equipment", "shift", "tram", "plant", "team", "group", "part", "kho", "ca",
                 "station", "workstation", "work_station", "stock", "zone", "line", "factory", "process"}))


def chay(mut_cfg=None, mut_a=None):
    c, a = copy.deepcopy(CFG), copy.deepcopy(A)
    if mut_cfg:
        mut_cfg(c)
    if mut_a:
        mut_a(a)
    loai = {b[5:] for v in a["nha_may"].values() for b in v["loai_cap"]}
    return kiem(c, a, loai)


def doi_ten_a(cu, moi):
    def f(a):
        s = json.dumps(a).replace('"%s"' % cu, '"%s"' % moi)
        a.clear()
        a.update(json.loads(s))
    return f


m = chay(mut_a=doi_ten_a("t_md_work_station", "t_md_workstation"))
check("3-DB1: doi ten loai t_md_work_station trong JSON -> 'A thieu loai cap bat buoc work_station'",
      any(l.startswith("A thieu loai cap bat buoc `work_station`") for l in m) and not any("A hong" in l for l in m))
m = chay(mut_a=doi_ten_a("t_md_process", "t_md_proc"))
check("3-DB2: doi ten t_md_process -> 'A thieu loai cap bat buoc process'",
      any(l.startswith("A thieu loai cap bat buoc `process`") for l in m))
m = chay(mut_a=doi_ten_a("t_md_line", "t_md_dayChuyen"))
check("3-DB3: doi ten t_md_line -> A thieu line + so loi tang",
      len(m) > len(LOI) and any(l.startswith("A thieu loai cap bat buoc `line`") for l in m))


def them_cap(cap):
    def f(c):
        c["ontology.yaml"]["dimensions"]["zz_dim"] = {"canonical": "zz_dim", "cap": cap}
    return f


m = chay(mut_cfg=them_cap("loai_la_xyz"))
check("3-DB4: `cap: loai_la_xyz` (khong co trong A) -> bi bao", any("`zz_dim`" in l for l in m) and len(m) > len(LOI))
m = chay(mut_cfg=them_cap("t_md_line"))
check("3-DB5: `cap: t_md_line` (co tien to) -> bi bao", any("`zz_dim`" in l for l in m))
m = chay(mut_cfg=them_cap("line"))
check("3-DB6: `cap: line` (loai co that trong A) -> duoc chap nhan (co che khai thang)", not any("`zz_dim`" in l for l in m))


def them_ngoai_cay(*ten):
    cu = set(ns["NGOAI_CAY"])
    ns["NGOAI_CAY"].update(ten)
    try:
        return kiem(CFG, A, A_LOAI)
    finally:
        ns["NGOAI_CAY"].clear()
        ns["NGOAI_CAY"].update(cu)


m = them_ngoai_cay("plant", "team", "group", "part", "work_station", "stock", "shift_info")
check("3-DB7: them ten cap that vao NGOAI_CAY khong lam het loi 'thieu chieu' (A duoc xet truoc)", len(m) == len(LOI),
      (len(LOI), len(m)))
m = them_ngoai_cay("processtype", "equipment", "shift")
thong_tin("3-DB8 HAN CHE: them processtype/equipment/shift vao NGOAI_CAY (sua file test) lam loi giam %d -> %d; "
          "test_luoc_do KHONG tu kiem NGOAI_CAY (chi nho review)" % (len(LOI), len(m)))


def xoa_ten(c):
    for e in c["ontology.yaml"]["chua_co_cong_cu"]:
        e["ten_ko"] = e.get("ten_ko") or "x"
    c["ontology.yaml"]["chua_co_cong_cu"][0]["ten_en"] = ""


base_dien = chay(mut_cfg=lambda c: [e.__setitem__("ten_ko", "x") for e in c["ontology.yaml"]["chua_co_cong_cu"]])
m = chay(mut_cfg=xoa_ten)
check("3-DB9: dien du 3 ten (-3) roi xoa ten_en 1 muc (+1) -> 'thieu ten_en'",
      len(base_dien) == len(LOI) - 3 and len(m) == len(base_dien) + 1 and any("thieu ten_en" in l for l in m))


def xoa_key(c):
    del c["ontology.yaml"]["chua_co_cong_cu"][0]["ten_vi"]


check("3-DB10: xoa han khoa ten_vi cua 1 muc -> 'thieu ten_vi'", any("thieu ten_vi" in l for l in chay(mut_cfg=xoa_key)))


def khung_tram(v):
    def f(c):
        c["ontology.yaml"]["khung"]["doi_tuong_loai"]["tram"] = v
    return f


check("3-DB11: khung.tram: work_station -> het loi tram; tram: line (sai) -> van loi",
      not any("doi_tuong_loai.tram" in l for l in chay(mut_cfg=khung_tram("work_station")))
      and any("doi_tuong_loai.tram" in l for l in chay(mut_cfg=khung_tram("line"))))


def them_chieu(c):
    d = c["ontology.yaml"]["dimensions"]
    for k in ("plant", "team", "group", "part", "work_station", "stock", "shift_info"):
        d[k] = {"canonical": k}


m = chay(mut_cfg=them_chieu)
check("3-DB12: them 7 chieu dung ten cap -> 7 loi 'thieu chieu' mat (duong sua P5 khong can noi test)",
      not any("thieu chieu cho cap" in l and any("`%s`" % k in l for k in ("plant", "team", "group", "part", "work_station",
                                                                         "stock", "shift_info")) for l in m)
      and len(m) <= len(LOI) - 7)


def canh_ma(a):
    for v in a["nha_may"].values():
        v["canh"].append({"con": "t_md_ghost", "cha": "t_md_line", "cot": ["x"], "nguon": "fk"})


check("3-DB13: canh JSON tro toi loai khong co -> 'A hong'", any(l.startswith("A hong") for l in chay(mut_a=canh_ma)))


def a_rong(a):
    for v in a["nha_may"].values():
        v["loai_cap"].clear()
        v["canh"].clear()


check("3-DB14: A rong -> 'A rong'", chay(mut_a=a_rong) == ["A rong: khong co loai cap nao trong luoc do"])

# ---------------------------------------------------------------- so_sanh
from app.dw import quet_luoc_do as q  # noqa: E402

check("3b: so_sanh(repo, repo) == []", q.so_sanh(A, A) == [])
b = copy.deepcopy(A)
b["nha_may"]["TMS"]["canh"] = [c for c in b["nha_may"]["TMS"]["canh"]
                               if (c["con"], c["cha"]) != ("t_md_work_station", "t_md_process")]
r = q.so_sanh(A, b)
check("3b: bo canh work_station>process -> 'mat canh' dung nha may (%s)" % r,
      len(r) == 1 and r[0].startswith("TMS: mat canh t_md_work_station>t_md_process"))
b = copy.deepcopy(A)
b["nha_may"]["DJVN"]["canh"][0]["nguon"] = "ten"
check("3b: doi nguon fk->ten bi bat (them canh + mat canh)", len(q.so_sanh(A, b)) == 2)
# MHM-P2a-v3 (S2 chot (a) 24/10): A la nguon cot cay KG (MHM-P2a) -> doi COT khoa cua canh PHAI bao (P2a chat hon P0:
# truoc "khong bao" vi A chua giu cot). So dong van khong bao (dem dong troi theo ngay, khong phai luoc do).
b = copy.deepcopy(A)
b["nha_may"]["TMS"]["canh"][0]["cot"] = ["cot_khac"]
b["nha_may"]["TMS"]["loai_cap"]["t_md_line"]["so_dong"] = 99999
r = q.so_sanh(A, b)
e0 = A["nha_may"]["TMS"]["canh"][0]
check("3b: doi ten COT khoa canh -> bao DUNG 1 dong 'doi cot canh' dung nha may/canh; so dong khong bi bao (%s)" % r,
      len(r) == 1 and r[0].startswith("TMS: doi cot canh %s>%s cot " % (e0["con"], e0["cha"])) and "cot_khac" in r[0])
b = copy.deepcopy(A)
b["nha_may"]["DJVN"]["canh"][0]["cot_nha_may"] = ["cot_khac"]
r = q.so_sanh(A, b)
check("3b: doi COT nha may cha cua canh -> bao DUNG 1 dong cho DJVN (%s)" % r,
      len(r) == 1 and r[0].startswith("DJVN: doi cot canh") and "cot_nha_may" in r[0])
b = copy.deepcopy(A)
b["nha_may"]["TMS"]["loai_cap"]["t_md_line"]["so_dong"] = 99999
check("3b: chi doi so dong -> khong bi bao", q.so_sanh(A, b) == [])

# ---------------------------------------------------------------- 4. job_dem
from app.dw import job_dem as jd  # noqa: E402

check("4: quet_luoc_do tuy chon, ngoai BUOC_KHO, han 1800 rieng",
      jd.LUOC_DO_STEP in jd.BUOC_TUY_CHON and jd.LUOC_DO_STEP not in jd.BUOC_KHO and jd.LUOC_DO_TIMEOUT == 1800
      and jd.LUOC_DO_TIMEOUT not in (jd.CANH_BAO_TIMEOUT, jd.STEP_TIMEOUT) and jd.CANH_BAO_TIMEOUT == 900)
check("4: STEPS 15, quet_luoc_do ngay truoc don_dep, don_dep cuoi", len(jd.STEPS) == 15
      and [s.name for s in jd.STEPS][-2:] == ["quet_luoc_do", "don_dep"])
tj = open(os.path.join(HERE, "test_job_dem.py"), encoding="utf-8").read()
dau_j = tj[:tj.index("\ne = Env()")].replace('sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")', "")
nj = {"__name__": "jd_head"}
exec(compile(dau_j, "test_job_dem_head", "exec"), nj)
Env, ALL = nj["Env"], nj["ALL"]


def chay_job(ma=None, ngu=None, **kw):
    e = Env()
    try:
        rc, lines = e.run(ma=ma, ngu=ngu, **kw)
        js = e.jsonl()
        tot = [r for r in js if r["buoc"] == "(tong)"][-1]
        buoc = [t["buoc"] for t in e.traces()]
        rep = open(os.path.join(e.logs, "bao-cao.md"), encoding="utf-8").read()
        rec = [r for r in js if r["buoc"] == "quet_luoc_do"]
        tot["canh_bao"] = [w for w in tot["canh_bao"] if w.startswith("canh bao sang") or "qua gio" in w]
        return rc, lines, tot, buoc, rep, rec
    finally:
        e.close()


for ma in (6, 2, 1, 139):
    rc, lines, tot, buoc, rep, rec = chay_job(ma={"quet_luoc_do": ma})
    check("4: quet_luoc_do ma %d -> job ma 0, khong HONG, don_dep chay (cuoi STEPS), keep cuoi dem (rc=%s hong=%s)" % (ma, rc, tot["hong"]),
          rc == 0 and tot["hong"] is None and buoc == ALL + ["load_raw"])
    check("4: ma %d -> dung 1 canh bao (%s)" % (ma, tot["canh_bao"]),
          len(tot["canh_bao"]) == 1 and tot["canh_bao"][0].startswith("canh bao sang: ma %d" % ma))
    check("4: ma %d -> dong KET QUA cuoi: 'canh bao sang: ma %d' dung 1 lan, DU 14 buoc" % (ma, ma),
          lines[-1].count("canh bao sang: ma %d" % ma) == 1 and lines[-1].startswith("KET QUA: DU 14 buoc"), lines[-1])
    check("4: ma %d -> bao-cao.md muc moi nhat nhac canh bao <= 1 lan" % ma,
          rep.split("\n## ")[1].count("canh bao sang: ma %d" % ma) <= 1 if "\n## " in rep else True)
    check("4: ma %d -> JSONL quet_luoc_do: ma dung, co canh_bao_sang_loi, khong co canh_bao_sang" % ma,
          len(rec) == 1 and rec[0]["ma"] == ma and "canh_bao_sang_loi" in rec[0] and "canh_bao_sang" not in rec[0])

rc, lines, tot, buoc, rep, rec = chay_job()
check("4: ma 0 -> khong canh bao, DU 15 buoc", rc == 0 and lines[-1].startswith("KET QUA: DU 15 buoc") and not tot["canh_bao"])

cu = (jd.LUOC_DO_TIMEOUT, jd.CANH_BAO_TIMEOUT, jd.HEARTBEAT)
jd.HEARTBEAT = 1
try:
    jd.LUOC_DO_TIMEOUT, jd.CANH_BAO_TIMEOUT = 2, 60
    rc, lines, tot, buoc, rep, rec = chay_job(ngu={"quet_luoc_do": 6})
    check("4: quet_luoc_do ngu 6 s, han 2 s -> 'qua gio 2 s' canh bao, job ma 0, don_dep chay (cuoi STEPS), keep cuoi dem (%s)" % tot["canh_bao"],
          rc == 0 and tot["hong"] is None and buoc[-2:] == ["don_dep", "load_raw"] and any("qua gio 2 s" in w for w in tot["canh_bao"]))
    jd.LUOC_DO_TIMEOUT, jd.CANH_BAO_TIMEOUT = 60, 1
    rc, lines, tot, buoc, rep, rec = chay_job(ngu={"quet_luoc_do": 3})
    check("4: han rieng 60 s cua quet_luoc_do khong bi CANH_BAO_TIMEOUT=1 ghi de", rc == 0 and not tot["canh_bao"]
          and lines[-1].startswith("KET QUA: DU 15"), tot["canh_bao"])
    rc, lines, tot, buoc, rep, rec = chay_job(ngu={"bat_thuong": 3})
    check("4: bat_thuong van dung CANH_BAO_TIMEOUT (1 s)", any("qua gio 1 s" in w for w in tot["canh_bao"]))
finally:
    jd.LUOC_DO_TIMEOUT, jd.CANH_BAO_TIMEOUT, jd.HEARTBEAT = cu

rc, lines, tot, buoc, rep, rec = chay_job(ma={"check_api": 2})
check("4: check_api hong -> quet_luoc_do + don_dep van chay, job ma 1", rc == 1 and buoc[-2:] == ["quet_luoc_do", "don_dep"])
rc, lines, tot, buoc, rep, rec = chay_job(ma={"build_core": 1})
check("4: build_core (buoc kho) hong -> dung truoc quet_luoc_do (khong quet khi kho hong)", rc == 1 and "quet_luoc_do" not in buoc)
rc, lines, tot, buoc, rep, rec = chay_job(ma={"quet_luoc_do": 6, "bat_thuong": 1})
check("4: quet_luoc_do ma 6 + bat_thuong ma 1 -> 2 canh bao rieng, DU 13 buoc (%s)" % tot["canh_bao"],
      rc == 0 and len(tot["canh_bao"]) == 2 and lines[-1].startswith("KET QUA: DU 13 buoc"))
src_jd = open(os.path.join(BACKEND, "app", "dw", "job_dem.py"), encoding="utf-8").read()
check("4: job_dem truyen --json {log_dir}/luoc_do_mes.json --so-sanh",
      '("--json", "{log_dir}/luoc_do_mes.json", "--so-sanh")' in src_jd)

# ---------------------------------------------------------------- 5. test phu thuoc so buoc job_dem
pthuoc = []
for f in sorted(os.listdir(HERE)):
    if f.endswith(".py") and f != "test_mhm_p0_tester.py":
        t = open(os.path.join(HERE, f), encoding="utf-8", errors="replace").read()
        if "job_dem" in t and re.search(r'STEPS|"don_dep"\]|== 1[34]\b|DU 1[34] buoc|BUOC_TUY_CHON', t):
            pthuoc.append(f)
thong_tin("test co the phu thuoc so buoc job_dem: %s" % pthuoc)
for f in ("test_b05j.py", "test_tester_b05.py"):
    r = subprocess.run([sys.executable, os.path.join("tests", f)], capture_output=True, text=True, timeout=900, cwd=BACKEND)
    check("5: %s (phu thuoc 14 buoc) PHAI DAT, thuc te: %s" % (f, (r.stdout.strip().splitlines() or ["?"])[-1][:80]),
          r.returncode == 0)

# ---------------------------------------------------------------- 6. byte dieu khien trong diff
d = subprocess.run(["git", "diff", "17cf29a..2c8caefe"], capture_output=True, cwd=BACKEND).stdout
if d:
    bad = [l[:80] for l in d.split(b"\n") if re.search(rb"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]|\r", l)]
    check("6: diff 17cf29a..2c8caefe khong co byte dieu khien / CR (%d dong)" % len(bad), not bad, bad[:3])
    rd = subprocess.run(["git", "diff", "17cf29a..2c8caefe", "--", "tests/run_all.py"], capture_output=True, cwd=BACKEND).stdout
    check("6: run_all.py chi them dong, khong xoa/doi dong cu",
          not [l for l in rd.split(b"\n") if l.startswith(b"-") and not l.startswith(b"---")])
else:
    thong_tin("BO QUA muc 6")

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
