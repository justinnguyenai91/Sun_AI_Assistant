# -*- coding: utf-8 -*-
"""MHM-P2a-v3 (23/10) — Y cua P2a (moi cot cua cay KG tu A: fk + cot nha may cua cha + PK hai phia; B chi tham chieu)
AP LEN cau truc P1 cuoi (B: kg.to_chuc.goc, canh suy tu 'chua'; loader nap_chat; ten_chuan; SCHEMA chat).

  1. Loi (cung chay o che do con P2AV3_CON=1 cho dot bien):
     - KG_TREE == ban viet tay cu; KG_NODE_SOURCE / CATALOG_UNIQUE (t_md_*) == PK trong A.
     - B doc qua nap_chat: khoa YAML trung -> MoHinhMienLoi (khong "khoa sau thang").
     - So ten qua ten_chuan: ten trung sau NFKC / casefold -> MoHinhMienLoi.
     - Phia CHA cua FK = PK trong A: doi ten PK cua process / line trong A (nhat quan) -> KG_TREE theo (o 3 va o 8).
     - Cung lop: B khai cot_nha_may_cha (du dung gia tri A); la_cuoi.cot chi mat o DJVN; A ban cu thieu `khoa`;
       A lech khoa giua TMS / DJVN -> MoHinhMienLoi.
  2. Dau-cuoi: cau chat -> POST /analyze (TestClient, MES gia, 0 LLM / DB) tren ban sao co A doi ten PK line: HTTP 200 +
     dung nhanh data_freshness; KG_TREE trong CUNG tien trinh lay ten PK moi; cay 'chua' cua B co Ca / thiet bi / kho.
     Ban sao B khai lai cot_nha_may_cha -> app khong len (MoHinhMienLoi), khong tra loi bang KG sai.
  3. Dot bien ma (ban sao trong mkdtemp, chay lai muc 1 o che do con): nap_chat -> yaml.safe_load; ten_chuan -> .lower();
     id cha KG_TREE theo ten loai thay vi PK; PK cua nut KG (sinh_node_source) theo ten; bo luat "canh A giua hai loai
     B dung phai co vai tro". Moi cai PHAI lam do.
Chay:  python tests/test_mhm_p2a_v3.py   (tu thu muc Backend).
"""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
from app.dw import build_core as bc  # noqa: E402
from app.dw import mo_hinh_mien as mhm  # noqa: E402

CON = os.environ.get("P2AV3_CON") == "1"
NM = ("TMS", "DJVN")
# Ban viet tay cu cua build_core.KG_TREE (truoc MHM-P1) — chep nguyen van
KG_TREE_CU = (
    ("plant", "t_md_plant", "plant_id", "factory_id", "factory_i_factory_code", "factory", "t_md_factory", "factory_id"),
    ("team", "t_md_team", "team_id", "plant_id", "plant_i_factory_code", "plant", "t_md_plant", "plant_id"),
    ("group", "t_md_group", "group_id", "team_id", "team_i_factory_code", "team", "t_md_team", "team_id"),
    ("part", "t_md_part", "part_id", "group_id", "group_i_factory_code", "group", "t_md_group", "group_id"),
    ("line", "t_md_line", "line_id", "part_id", "part_i_factory_code", "part", "t_md_part", "part_id"),
    ("process", "t_md_process", "process_id", "line_id", "line_i_factory_code", "line", "t_md_line", "line_id"),
    ("work_station", "t_md_work_station", "workstation_id", "process_id", "pr_i_factory_code", "process",
     "t_md_process", "process_id"),
    ("equipment", "t_md_equipment_id", "i_equipment_id_id", "i_equipment_workstation_id", "workstation_i_factory_code",
     "work_station", "t_md_work_station", "workstation_id"),
)

fails = 0
total = 0


def check(name, cond, chi_tiet=""):
    global fails, total
    total += 1
    if cond:
        print("OK  ", name)
    else:
        fails += 1
        print("SAI ", name, str(chi_tiet)[:300])


tmp = tempfile.mkdtemp(prefix="mhm_p2a_v3_")
A0 = mhm.nap_a()
B_TEXT = open(mhm.DUONG_B, encoding="utf-8").read()


def nap(a=None, b_text=None):
    """nap_b tren ban sao A / B (van ban) -> (b, None) | (None, thong bao MoHinhMienLoi)."""
    d = tempfile.mkdtemp(dir=tmp)
    jb, ja = os.path.join(d, "b.yaml"), os.path.join(d, "a.json")
    with open(jb, "w", encoding="utf-8") as f:
        f.write(B_TEXT if b_text is None else b_text)
    with open(ja, "w", encoding="utf-8") as f:
        json.dump(A0 if a is None else a, f, ensure_ascii=False)
    try:
        return mhm.nap_b(jb, ja), None
    except mhm.MoHinhMienLoi as e:
        return None, str(e)


def lc(a, nm, loai):
    return a["nha_may"][nm]["loai_cap"]["t_md_" + loai]


def doi_pk(loai, moi, chi_nm=NM):
    """Doi ten cot id (PK) cua t_md_<loai> trong A, nhat quan (cot + khoa), nhu MES doi ten roi sinh lai A."""
    def sua(a):
        for nm in chi_nm:
            v = lc(a, nm, loai)
            cu = v["khoa"][0]
            v["cot"] = [moi if c == cu else c for c in v["cot"]]
            v["khoa"] = [moi]
        return a
    return sua


def phai_loi(ten, mong, a=None, b_text=None):
    b, l = nap(a, b_text)
    check("%s -> MoHinhMienLoi (nhac %r)" % (ten, mong), b is None and l is not None and mong in l, l or "nap_b KHONG loi")


# ================================================================================================ 1. loi
b0, l0 = nap()
check("1 nap_b A + B repo khong loi", b0 is not None, l0)
# MHM-P2b1: KG_TREE = cay to chuc (8 hang dau, == ban cu tung o) + cay moi theo B kg.rel (kiem o test_mhm_p2b1)
check("1 KG_TREE (build_core): phan cay to chuc == ban viet tay cu", bc.KG_TREE[:len(KG_TREE_CU)] == KG_TREE_CU, bc.KG_TREE)
if b0 is not None:
    check("1 KG_TREE sinh tu ban sao == build_core, phan cay to chuc == ban viet tay cu",
          mhm.sinh_kg_tree(b0, bc.KG_NODE_SOURCE) == bc.KG_TREE and bc.KG_TREE[:len(KG_TREE_CU)] == KG_TREE_CU)
ns = {x[1]: x[2] for x in bc.KG_NODE_SOURCE}
for bang, cot in ns.items():
    t = bang.split(".", 1)[-1]
    if t.startswith("t_md_"):
        check("1 KG_NODE_SOURCE %s: cot id == PK trong A (%s)" % (t, cot),
              all(A0["nha_may"][nm]["loai_cap"][t]["khoa"] == [cot] for nm in NM))
for t, i, f in bc.CATALOG_UNIQUE:
    if t.startswith("t_md_"):
        check("1 CATALOG_UNIQUE %s == PK trong A" % t,
              all((A0["nha_may"][nm]["loai_cap"][t]["khoa"], A0["nha_may"][nm]["loai_cap"][t]["khoa_nha_may"]) == ([i], [f])
                  for nm in NM))

# B doc qua nap_chat (khoa trung la loi) — dung cau truc P1 cuoi
phai_loi("1 B kg.to_chuc.goc khai hai lan (YAML trung khoa)", "trung",
         b_text=B_TEXT.replace("  to_chuc:\n    goc: factory\n", "  to_chuc:\n    goc: factory\n    goc: plant\n", 1))
phai_loi("1 B kg.la_cuoi.process khai hai lan (YAML trung khoa)", "trung",
         b_text=B_TEXT.replace('    process: {cot: final_yn, gia_tri: "Y"}\n',
                               '    process: {cot: final_yn, gia_tri: "Y"}\n    process: {cot: final_yn, gia_tri: "N"}\n', 1))
# So ten qua ten_chuan (NFKC + casefold): .lower() khong gop duoc hai ten nay
phai_loi("1 ten_en plant = 'ｆａｃｔｏｒｙ' (full-width) trung factory", "ten_en",
         b_text=B_TEXT.replace("  plant: {ten_vi: [xưởng], ten_en: [plant],", "  plant: {ten_vi: [xưởng], ten_en: [ｆａｃｔｏｒｙ],", 1))
phai_loi("1 ten_vi team = 'NHA\\u0300 MA\\u0301Y' (NFD + hoa) trung factory", "ten_vi",
         b_text=B_TEXT.replace("  team: {ten_vi: [", "  team: {ten_vi: [NHÀ MÁY, ", 1))

# Phia CHA cua FK = PK trong A (khong theo ten loai)
for loai, moi in (("process", "process_pk"), ("line", "lid_moi"), ("work_station", "ws_pk")):
    b, l = nap(a=doi_pk(loai, moi)(copy.deepcopy(A0)))
    try:
        kt = mhm.sinh_kg_tree(b, mhm.sinh_node_source(b, bc.KG_NODE_KHAI)) if b else ()
    except mhm.MoHinhMienLoi as e:   # NODE_SOURCE lech A -> sinh_kg_tree tu choi: cung la SAI cua muc nay
        kt, l = (), str(e)
    d = {x[0]: x for x in kt}
    con = [x for x in kt if x[5] == loai]
    check("1 doi ten PK %s -> %s trong A: id nut %s (o 3) va id cha cua con (o 8) theo A" % (loai, moi, loai),
          bool(d) and d[loai][2] == moi and con and all(x[7] == moi for x in con), kt or l)
    check("1 doi ten PK %s: CATALOG_UNIQUE theo A" % loai,
          b is not None and ("t_md_" + loai, moi, "i_factory_code") in mhm.khoa_cac_bang(b, bc.CATALOG_KHAI))

# Cung lop (dau vao khac ca da giao)
phai_loi("1 B kg.to_chuc khai cot_nha_may_cha (dung gia tri A)", "cot_nha_may_cha",
         b_text=B_TEXT.replace("  to_chuc:\n    goc: factory\n",
                               "  to_chuc:\n    goc: factory\n    cot_nha_may_cha: {process: pr_i_factory_code}\n", 1))
a = copy.deepcopy(A0)
lc(a, "DJVN", "process")["cot"].remove("final_yn")
phai_loi("1 A DJVN mat final_yn (TMS con)", "DJVN", a=a)
a = copy.deepcopy(A0)
for nm in NM:
    lc(a, nm, "team").pop("khoa")
phai_loi("1 A ban cu khong giu khoa cua team", "missing", a=a)
phai_loi("1 A PK work_station khac giua TMS / DJVN", "non-unique across factories",
         a=doi_pk("work_station", "ws_djvn", chi_nm=("DJVN",))(copy.deepcopy(A0)))
a = copy.deepcopy(A0)
for nm in NM:
    lc(a, nm, "line")["khoa"] = ["line_id", "part_id"]
phai_loi("1 A PK line hai cot (khong phai mot)", "non-unique", a=a)

# Cot nha may cha khong con o B -> cay dut giua chung (truoc chi lo qua cot_nha_may_cha thua) phai bao truc tiep: moi canh
# A giua hai loai B dung phai co vai tro
for cha, con, vai in (("process", "work_station", "chua"), ("line", "process", "chua"), ("stock", "line", "tham_chieu")):
    t = B_TEXT.replace("    - {cha: %s, con: %s}" % (cha, con), "", 1)
    if t == B_TEXT:
        check("1 B co canh %s %s -> %s de bo" % (vai, cha, con), False)
        continue
    phai_loi("1 B bo canh %s %s -> %s (canh A con, hai loai van dung)" % (vai, cha, con), "%s -> %s" % (cha, con), b_text=t)

# ================================================================================================ 2. dau-cuoi /analyze
PROBE = r'''# -*- coding: utf-8 -*-
import json, os, sys
BACKEND = os.path.abspath(sys.argv[1])
for k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")]:
    os.environ.pop(k, None)
os.environ.update({"EXTERNAL_API_BASE_URL": "http://mes-gia.invalid", "EXTERNAL_API_TOKEN": "x", "OEE_API_TOKEN": "x",
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "API_KEYS": "khoa-probe-p2av3", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "false",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b:x@127.0.0.1:1/khong_co"})
sys.path.insert(0, BACKEND)
os.chdir(BACKEND)
from fastapi.testclient import TestClient
import app.app as A
c = TestClient(A.app)
out = []
for loc, q in json.loads(sys.argv[2]):
    r = c.post("/analyze", json={"input": q, "context": {"locale": loc}}, headers={"Authorization": "Bearer khoa-probe-p2av3"})
    j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    out.append({"q": q, "http": r.status_code, "intent": (j.get("intent") or {}).get("intent")})
from app.dw import build_core as bc
print("KQ=" + json.dumps({"kq": out, "tree": bc.KG_TREE, "chua": bc.MO_HINH_MIEN["vai_tro_canh"]["chua"],
                          "ten": {k: v["ten_vi"] for k, v in bc.MO_HINH_MIEN["ten_loai"].items()}}, ensure_ascii=False))
'''


def ban_sao(ten, sua_a=None, sua_b=None):
    dst = os.path.join(tmp, ten, "Backend")
    shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("__pycache__", ".env*", "*.log", "chat_test_log_*"))
    if sua_a:
        p = os.path.join(dst, "app", "config", "luoc_do_mes.json")
        a = json.load(open(p, encoding="utf-8"))
        sua_a(a)
        json.dump(a, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    if sua_b:
        p = os.path.join(dst, "app", "config", "mo_hinh_mien.yaml")
        t = open(p, encoding="utf-8").read()
        t2 = sua_b(t)
        assert t2 != t, ten
        open(p, "w", encoding="utf-8").write(t2)
    return dst


if not CON:
    probe = os.path.join(tmp, "probe.py")
    with open(probe, "w", encoding="utf-8") as f:
        f.write(PROBE)
    CAU = [("vi", "dữ liệu của DJVN được cập nhật tới ngày nào"), ("en", "how fresh is the TMS data?")]
    dirs = {"pk_moi": ban_sao("pk_moi", sua_a=doi_pk("line", "lid_moi")),
            "b_khai_lai": ban_sao("b_khai_lai", sua_b=lambda t: t.replace(
                "  to_chuc:\n    goc: factory\n", "  to_chuc:\n    goc: factory\n    cot_nha_may_cha: {line: line_i_factory_code}\n", 1))}
    kq = {}
    for k, dst in dirs.items():
        r = subprocess.run([sys.executable, probe, dst, json.dumps(CAU)], capture_output=True, text=True, cwd=dst,
                           env=dict(os.environ, PYTHONPATH=dst), timeout=600)
        dd = [x for x in r.stdout.splitlines() if x.startswith("KQ=")]
        kq[k] = (json.loads(dd[-1][3:]), "") if r.returncode == 0 and dd else (None, r.stderr[-1500:])
    r, e = kq["pk_moi"]
    check("2 e2e [A doi ten PK line] app len", r is not None, e[-400:])
    if r:
        for x in r["kq"]:
            check("2 e2e %r: HTTP 200 + nhanh data_freshness" % x["q"][:30], x["http"] == 200 and x["intent"] == "data_freshness",
                  (x["http"], x["intent"]))
        t = {x[0]: x for x in r["tree"]}
        check("2 e2e KG_TREE cung tien trinh: id nut line + id cha cua process = PK moi trong A",
              t.get("line", [None] * 8)[2] == "lid_moi" and t.get("process", [None] * 8)[7] == "lid_moi", r["tree"])
        # Duong to chuc lien mach factory -> ... -> may (thiet bi): moi canh cha la con cua canh truoc
        # MHM-P2b1: 8 hang dau = cay to chuc; sau do la cay moi (Kho / Ca ...) -> xet duong tren phan to chuc
        duong = [x[0] for x in r["tree"][:8]]
        check("2 e2e KG_TREE: duong lien mach toi equipment (thiet bi)", duong[-1] == "equipment"
              and all(r["tree"][i][5] == r["tree"][i - 1][0] for i in range(1, 8)), duong)
        chua = {(x["cha"], x["con"]) for x in r["chua"]}
        check("2 e2e B cay 'chua': Ca (work_form->shift_info), thiet bi (work_station->equipment_id), kho (stock->zone)",
              {("work_form", "shift_info"), ("work_station", "equipment_id"), ("stock", "zone")} <= chua, sorted(chua))
        check("2 e2e ten vi Ca / thiet bi / kho co trong B nap cua app",
              all(r["ten"].get(k) for k in ("shift_info", "equipment_id", "stock")), r["ten"])
    r, e = kq["b_khai_lai"]
    check("2 e2e [B khai lai cot_nha_may_cha] app KHONG len, nhac MoHinhMienLoi + cot_nha_may_cha (fail-closed)",
          r is None and "MoHinhMienLoi" in e and "cot_nha_may_cha" in e, e[-400:])

# ================================================================================================ 3. dot bien ma
if not CON:
    DOT = (
        ("nap_b doc B bang yaml.safe_load thay vi nap_chat", "            b = nap_chat(f)",
         "            b = __import__('yaml').safe_load(f)"),
        ("ten_chuan -> .lower()",
         'return " ".join(unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", x.translate(_BO_VO_HINH)).casefold()).split())',
         "return x.strip().lower()"),
        ("id cha KG_TREE theo ten loai thay vi PK", 'TIEN_TO + e["cha"], b["_id"][e["cha"]]))',
         'TIEN_TO + e["cha"], {"work_station": "workstation_id"}.get(e["cha"], e["cha"] + "_id")))'),
        ("id nut KG (sinh_node_source) theo ten loai thay vi PK", 'cot_id, l = _cot_khoa_a(b["_a"], loai, "khoa")',
         'cot_id, l = {"work_station": "workstation_id", "equipment_id": "i_equipment_id_id", "material_master": '
         '"i_material_master_id", "defect_symptom_detail": "i_symptom_detail_id"}.get(loai, loai + "_id"), None'),
        ("canh A giua hai loai B dung khong vai tro khong bi bao",
         "        if k[0] in kiem.dung and k[1] in kiem.dung and k not in da_khai:", "        if False:"),
    )
    for ten, cu, moi in DOT:
        dst = ban_sao("dot_%d" % DOT.index((ten, cu, moi)))
        p = os.path.join(dst, "app", "dw", "mo_hinh_mien.py")
        s = open(p, encoding="utf-8").read()
        if s.count(cu) != 1:
            check("3 dot bien '%s': doan sua xuat hien dung 1 lan" % ten, False, s.count(cu))
            continue
        open(p, "w", encoding="utf-8").write(s.replace(cu, moi))
        r = subprocess.run([sys.executable, "tests/test_mhm_p2a_v3.py"], cwd=dst, capture_output=True, text=True,
                           env=dict(os.environ, P2AV3_CON="1"), timeout=600)
        sai = [x for x in r.stdout.splitlines() if x.startswith("SAI")]
        check("3 dot bien '%s' -> muc 1 DO (%d SAI)" % (ten, len(sai)), r.returncode != 0, r.stdout[-300:] + r.stderr[-300:])
        if sai:
            print("      vd:", sai[0][:160])

shutil.rmtree(tmp, ignore_errors=True)
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
