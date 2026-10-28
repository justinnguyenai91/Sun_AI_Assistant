# -*- coding: utf-8 -*-
"""MHM-P2a-v3 tester (24/10) - kiem DOC LAP hop dong (a): A (luoc_do_mes.json) la NGUON cot cay KG; B chi khai
`to_chuc.goc` + vai tro canh; B khai lai cot -> MoHinhMienLoi. Dau vao KHAC bo cua coder (canh / loai khac, thong diep
co tu khoa dung canh).

  1. A la nguon: doi cot fk / cot nha may cha cua 4 canh khac nhau, doi PK + cot nha may cua 3 loai khac -> KG_TREE,
     KG_NODE_SOURCE, CATALOG_UNIQUE va SQL canh cay (_kg_edge_src_sql, tien trinh rieng) THEO A.
  2. A lech giua TMS / DJVN, hai cot, thieu cot, cot ngoai bang con -> MoHinhMienLoi nhac dung canh / loai.
  3. B khai lai cot (6 cho khac nhau: to_chuc, canh chua / phan_loai / tham_chieu, kg.*, goc thieu) -> MoHinhMienLoi.
  4. Luat "canh A noi hai loai B dung phai co vai tro": bo TUNG canh B (moi vai tro) -> loi; them canh A moi giua hai loai
     B dung -> loi; canh A chi o mot nha may -> khong loi (thiet ke da neu, khoa bang ca ghi chu).
  5. Gom: khong con ten cot cay KG viet tay trong mo_hinh_mien.py / quet_luoc_do.py / vong lap _kg_edge_src_sql.
  6. Dau-cuoi: test_mhm_p2a_chat (POST /analyze that) xanh tren repo; do khi A doi cot canh cay; app khong len khi B khai lai.
     GHI RO: MHM duoc noi vao /analyze qua build_core (import luc chat); cau chat khong doc cot truc tiep.
  7. Dot bien ma (ban sao mkdtemp, chay lai muc 1-4 o che do con): moi cai PHAI do.
Chay:  python tests/test_mhm_p2a_v3_tester.py   (tu thu muc Backend).
"""
import copy
import inspect
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
from app.dw import build_core as bc  # noqa: E402
from app.dw import mo_hinh_mien as mhm  # noqa: E402

CON = os.environ.get("P2AV3T_CON") == "1"
NM = ("TMS", "DJVN")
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


tmp = tempfile.mkdtemp(prefix="mhm_p2a_v3t_")
A0 = mhm.nap_a()
B_TEXT = open(mhm.DUONG_B, encoding="utf-8").read()


def nap(a=None, b_text=None):
    d = tempfile.mkdtemp(dir=tmp)
    jb, ja = os.path.join(d, "b.yaml"), os.path.join(d, "a.json")
    open(jb, "w", encoding="utf-8").write(B_TEXT if b_text is None else b_text)
    json.dump(A0 if a is None else a, open(ja, "w", encoding="utf-8"), ensure_ascii=False)
    try:
        return mhm.nap_b(jb, ja), None
    except mhm.MoHinhMienLoi as e:
        return None, str(e)


def canh(a, cha, con, nms=NM):
    return [e for nm in nms for e in a["nha_may"][nm]["canh"] if e["cha"] == "t_md_" + cha and e["con"] == "t_md_" + con]


def lc(a, nm, loai):
    return a["nha_may"][nm]["loai_cap"]["t_md_" + loai]


def phai_loi(ten, mong, a=None, b_text=None):
    b, l = nap(a, b_text)
    check("%s -> MoHinhMienLoi nhac %r" % (ten, mong), b is None and l is not None and mong in l, l or "nap_b KHONG loi")


def khong_loi(ten, a=None, b_text=None):
    b, l = nap(a, b_text)
    check(ten, b is not None, l)
    return b


# ============================================================================================ 1. A la nguon
b0 = khong_loi("1 nap_b repo (A + B that) khong loi")
CANH_CAY = [(e["cha"], e["con"]) for e in mhm.canh_to_chuc(b0)] if b0 else []
check("1 cay KG co >= 8 canh", len(CANH_CAY) >= 8, CANH_CAY)

# 1a. doi cot nha may cua cha / cot fk cua 4 canh khac nhau (moi lan MOT canh, ca hai nha may) -> dung 1 hang KG_TREE doi
for cha, con in (("plant", "team"), ("team", "group"), ("group", "part"), ("line", "process")):
    for truong in ("cot_nha_may", "cot"):
        a = copy.deepcopy(A0)
        ban_cot = lc(a, "TMS", con)["cot"]
        cu = canh(a, cha, con, ("TMS",))[0][truong][0]
        moi = [c for c in ban_cot if c not in (cu,) and c.startswith("i_") and c != "i_name"][0]
        for e in canh(a, cha, con):
            e[truong] = [moi]
        b, l = nap(a)
        if b is None:
            check("1a doi %s %s->%s sang %s: nap duoc" % (truong, cha, con, moi), False, l)
            continue
        kt = {(x[5], x[0]): x for x in mhm.sinh_kg_tree(b, mhm.sinh_node_source(b, bc.KG_NODE_KHAI))}
        x = kt[(cha, con)]
        khac = [k for k, y in kt.items() if k != (cha, con) and y != {(z[5], z[0]): z for z in bc.KG_TREE}[k]]
        check("1a doi %s canh %s->%s sang %s: hang KG_TREE mang cot moi (o %d), cac canh khac khong doi"
              % (truong, cha, con, moi, 3 if truong == "cot" else 4),
              x[3 if truong == "cot" else 4] == moi and not khac, (x, khac))

# 1b. doi PK (id) + cot nha may trong PK cua 3 loai khac: id nut, id cha trong KG_TREE, CATALOG_UNIQUE theo A
for loai, id_moi, nm_moi in (("team", "tm_pk", "tm_fc"), ("part", "pt_pk", "pt_fc"), ("process", "pc_pk", "pc_fc")):
    a = copy.deepcopy(A0)
    for nm in NM:
        v = lc(a, nm, loai)
        cu_id, cu_nm = v["khoa"][0], v["khoa_nha_may"][0]
        v["cot"] = [id_moi if c == cu_id else nm_moi if c == cu_nm else c for c in v["cot"]]
        v["khoa"], v["khoa_nha_may"] = [id_moi], [nm_moi]
    b, l = nap(a)
    check("1b doi PK %s (%s, %s): nap duoc" % (loai, id_moi, nm_moi), b is not None, l)
    if b is None:
        continue
    ns = mhm.sinh_node_source(b, bc.KG_NODE_KHAI)
    kt = mhm.sinh_kg_tree(b, ns)
    nut = [x for x in ns if x[1] == "public.t_md_" + loai][0]
    con_cua = [x for x in kt if x[5] == loai]
    check("1b %s: id nut KG (o 3) = %s" % (loai, id_moi), nut[2] == id_moi, nut)
    check("1b %s: id cha trong KG_TREE (o 8) cua moi con = %s" % (loai, id_moi), con_cua and all(x[7] == id_moi for x in con_cua), con_cua)
    check("1b %s: sinh_kg_nha_may = %s" % (loai, nm_moi), mhm.sinh_kg_nha_may(b)[loai] == nm_moi, mhm.sinh_kg_nha_may(b))
    check("1b %s: CATALOG_UNIQUE theo A" % loai, ("t_md_" + loai, id_moi, nm_moi) in mhm.khoa_cac_bang(b, bc.CATALOG_KHAI))

# ============================================================================================ 2. A hong
a = copy.deepcopy(A0)
canh(a, "group", "part", ("DJVN",))[0]["cot"] = ["part_id"] if lc(a, "DJVN", "part")["cot"] else []
phai_loi("2 fk group->part khac giua TMS / DJVN", "group -> part", a=a)
a = copy.deepcopy(A0)
canh(a, "plant", "team", ("DJVN",))[0]["cot_nha_may"] = ["i_factory_code"]
phai_loi("2 cot nha may cha plant->team khac giua nha may", "plant -> team", a=a)
a = copy.deepcopy(A0)
lc(a, "TMS", "part")["khoa_nha_may"] = ["i_code"]
phai_loi("2 khoa_nha_may cua part khac giua nha may", "part", a=a)
a = copy.deepcopy(A0)
for e in canh(a, "team", "group"):
    e["cot_nha_may"] = e["cot_nha_may"] + ["i_factory_code"]
phai_loi("2 canh team->group co HAI cot nha may", "team -> group", a=a)
a = copy.deepcopy(A0)
for e in canh(a, "line", "process"):
    e["cot"] = ["zz_khong_co_trong_bang"]
phai_loi("2 fk line->process la cot khong co trong bang con", "zz_khong_co_trong_bang", a=a)
a = copy.deepcopy(A0)
for e in canh(a, "work_station", "equipment_id", ("TMS",)):
    e.pop("cot")
phai_loi("2 TMS canh work_station->equipment_id mat truong cot (A cu)", "work_station -> equipment_id", a=a)
a = copy.deepcopy(A0)
for nm in NM:
    for e in a["nha_may"][nm]["canh"]:
        e.pop("cot_nha_may", None)
phai_loi("2 A ban cu: moi canh mat cot_nha_may", "sinh lai A", a=a)

# ============================================================================================ 3. B khong khai cot
KHOA = "pr_i_factory_code"
phai_loi("3 B kg.to_chuc.cot_nha_may_cha", "cot_nha_may_cha",
         b_text=B_TEXT.replace("    goc: factory\n", "    goc: factory\n    cot_nha_may_cha: {line: %s}\n" % KHOA, 1))
for vai, cha, con in (("chua", "team", "group"), ("phan_loai", "equipment_code", "equipment_id"), ("tham_chieu", "stock", "line")):
    t = B_TEXT.replace("{cha: %s, con: %s}" % (cha, con), "{cha: %s, con: %s, cot_nha_may_cha: %s}" % (cha, con, KHOA), 1)
    check("3 B co canh %s %s->%s de sua" % (vai, cha, con), t != B_TEXT)
    phai_loi("3 B khai cot_nha_may_cha trong canh %s %s->%s" % (vai, cha, con), "cot_nha_may_cha", b_text=t)
t = B_TEXT.replace("{cha: team, con: group}", "{cha: team, con: group, cot: team_id}", 1)
phai_loi("3 B khai `cot` (fk) trong canh chua team->group", "cot", b_text=t)
phai_loi("3 B bo kg.to_chuc.goc", "goc", b_text=B_TEXT.replace("    goc: factory\n", "", 1))
phai_loi("3 B kg.to_chuc.goc la loai khong ton tai", "zz_loai", b_text=B_TEXT.replace("goc: factory", "goc: zz_loai", 1))

# ============================================================================================ 4. luat canh khong vai tro
canh_b = [(vai, e["cha"], e["con"]) for vai in mhm.VAI_TRO for e in b0["vai_tro_canh"][vai]] if b0 else []
check("4 B that: >= 14 canh vai tro (ca 3 vai)", len(canh_b) >= 14 and {v for v, _, _ in canh_b} == set(mhm.VAI_TRO), canh_b)
co_luat = 0
for vai, cha, con in canh_b:
    t = re.sub(r"^[ ]*- \{cha: %s, con: %s\}[^\n]*\n" % (cha, con), "", B_TEXT, count=1, flags=re.M)
    if t == B_TEXT:
        check("4 tim duoc dong canh %s %s->%s trong B de bo" % (vai, cha, con), False)
        continue
    b, l = nap(b_text=t)
    check("4 bo canh %s %s->%s khoi B -> nap_b phai loi (khong im lang)" % (vai, cha, con), b is None, "nap_b KHONG loi")
    if l and ("canh A %s -> %s" % (cha, con)) in l:
        co_luat += 1
check("4 >= 8 canh bo ra dung thong diep luat 'canh A ... chua co vai tro'", co_luat >= 8, co_luat)
# them canh A MOI (ca hai nha may) giua hai loai B dung
for cha, con in (("shift_info", "line"), ("equipment_id", "stock"), ("plant", "work_station")):
    a = copy.deepcopy(A0)
    for nm in NM:
        a["nha_may"][nm]["canh"].append({"cha": "t_md_" + cha, "con": "t_md_" + con, "cot": ["i_code"],
                                         "cot_nha_may": ["i_factory_code"], "nguon": "fk"})
    phai_loi("4 A them canh %s->%s (ca hai nha may) ma B khong khai vai tro" % (cha, con), "canh A %s -> %s" % (cha, con), a=a)
# canh chi o MOT nha may: B khong khai duoc (canh_ok doi o moi nha may) -> thiet ke: bo qua
a = copy.deepcopy(A0)
a["nha_may"]["TMS"]["canh"].append({"cha": "t_md_shift_info", "con": "t_md_line", "cot": ["i_code"],
                                    "cot_nha_may": ["i_factory_code"], "nguon": "fk"})
khong_loi("4 canh A chi o TMS (khong co o DJVN): khong loi (thiet ke da neu trong ma; xem bao cao: khoang trong 1 nha may)", a=a)
# loai KHONG dung trong B -> canh A khong can vai tro
a = copy.deepcopy(A0)
for nm in NM:
    a["nha_may"][nm]["loai_cap"]["t_md_zz_la"] = {"cot": ["i_code", "i_factory_code"], "goc": False, "kho": True, "khoa": ["i_code"],
                                                  "khoa_nha_may": ["i_factory_code"], "le": False, "so_dong": 1}
    a["nha_may"][nm]["canh"].append({"cha": "t_md_zz_la", "con": "t_md_line", "cot": ["i_code"],
                                     "cot_nha_may": ["i_factory_code"], "nguon": "fk"})
khong_loi("4 canh A toi loai B KHONG dung: khong ep vai tro", a=a)

# ============================================================================================ 5. gom (khong con cot viet tay)
COT_CAY = {x[3] for x in bc.KG_TREE} | {x[4] for x in bc.KG_TREE}
for tep in ("mo_hinh_mien.py", "quet_luoc_do.py"):
    s = open(os.path.join(BACKEND, "app", "dw", tep), encoding="utf-8").read()
    s_code = "\n".join(re.sub(r"#.*$", "", ln) for ln in s.splitlines())
    s_code = re.sub(r'"""(.|\n)*?"""', "", s_code)
    thay = sorted(c for c in COT_CAY if re.search(r"""["']%s["']""" % re.escape(c), s_code))
    check("5 %s khong chua ten cot cay KG viet tay (%d ten kiem)" % (tep, len(COT_CAY)), not thay, thay)
src_sql = inspect.getsource(bc._kg_edge_src_sql)
i0 = src_sql.index("for c_t, c_tab, c_id, c_pid, c_pfc, p_t, p_tab, p_id in KG_TREE:")
# MHM-P2b1: rel cua tung hang tu KG_TREE_RELS; duoi vong (tiep theo la canh bom_con) = loc nha may moi canh cay,
# ke ca cay to chuc (MHM-B1-LOC: khong con tap ngoai le KG_TREE_LOC).
i1 = src_sql.index('parts.append(("bom_con"', i0)
vong = src_sql[i0:i1]
check("5 vong lap canh cay trong _kg_edge_src_sql khong viet tay 'i_factory_code'", "i_factory_code" not in vong
      and "KG_TREE_NHA_MAY" in vong, vong[-400:])
check("5 B khong co khoa cot_nha_may_cha / cot_fk", not re.search(r"cot_nha_may_cha|cot_fk", re.sub(r"#[^\n]*", "", B_TEXT)))

# ============================================================================================ 6. dau-cuoi
PROBE = r'''# -*- coding: utf-8 -*-
import json, os, sys
sys.path.insert(0, os.getcwd())
from app.dw import build_core as bc
print("KQ=" + json.dumps({"tree": bc.KG_TREE, "nm": bc.KG_TREE_NHA_MAY, "sql": bc._kg_edge_src_sql("FAC01", as_of="2026-10-01"),
                          "cat": [list(x) for x in bc.CATALOG_UNIQUE if x[0] == "t_md_team"]}, ensure_ascii=False))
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


def chay(dst, *argv, timeout=900):
    return subprocess.run([sys.executable] + list(argv), cwd=dst, capture_output=True, text=True, timeout=timeout,
                          env=dict(os.environ, PYTHONPATH=dst))


def doi_team_nm(a):  # PK team: cot nha may -> tm_fc (ca hai nha may)
    for nm in NM:
        v = lc(a, nm, "team")
        v["cot"] = ["tm_fc" if c == "i_factory_code" else c for c in v["cot"]]
        v["khoa_nha_may"] = ["tm_fc"]


if True:
    pr = os.path.join(tmp, "probe.py")
    open(pr, "w", encoding="utf-8").write(PROBE)
if not CON:
    r = chay(BACKEND, "tests/test_mhm_p2a_chat.py")
    check("6 e2e: cau chat -> POST /analyze that -> hoi_sau -> SQL KG (test_mhm_p2a_chat) xanh tren repo", r.returncode == 0,
          r.stdout[-300:] + r.stderr[-300:])
if True:
    # SQL canh cay theo A (tien trinh rieng, A doi cot nha may trong PK team) - chay ca o che do con (cho dot bien X8)
    dst = ban_sao("sql_team", sua_a=doi_team_nm)
    r = chay(dst, pr)
    dd = [x for x in r.stdout.splitlines() if x.startswith("KQ=")]
    kq = json.loads(dd[-1][3:]) if r.returncode == 0 and dd else None
    check("6 e2e: app len voi A doi cot nha may PK team", kq is not None, r.stderr[-400:])
    if kq:
        check("6 e2e: SQL canh cay phia cha team dung (y.team_id, y.tm_fc) (khong i_factory_code cung)",
              "(y.team_id, y.tm_fc)" in kq["sql"], re.findall(r"\(y\.team_id[^)]*\)", kq["sql"]))
        check("6 e2e: CATALOG_UNIQUE team theo A", ["t_md_team", "team_id", "tm_fc"] in kq["cat"], kq["cat"])
        check("6 e2e: KG_TREE_NHA_MAY[team] = tm_fc", kq["nm"].get("team") == "tm_fc", kq["nm"])
if not CON:
    # A doi cot canh cay -> chat do (du lieu A dung duoc thi chat THEO A, vet SQL doi)
    dst = ban_sao("chat_a", sua_a=lambda a: [e.update(cot_nha_may=["i_factory_code"]) for e in canh(a, "plant", "team")])
    r = chay(dst, "tests/test_mhm_p2a_chat.py")
    check("6 e2e: A doi cot_nha_may canh plant->team -> test_mhm_p2a_chat DO (SQL doi)", r.returncode != 0
          and any(x.startswith("SAI") for x in r.stdout.splitlines()), r.stdout[-200:])
    # B khai lai -> app khong len
    dst = ban_sao("b_khai_lai", sua_b=lambda t: t.replace("    goc: factory\n", "    goc: factory\n    cot_nha_may_cha: {team: tm_fc}\n", 1))
    r = chay(dst, pr)
    check("6 e2e: B khai lai cot_nha_may_cha -> import build_core (app) loi MoHinhMienLoi, khong len", r.returncode != 0
          and "MoHinhMienLoi" in r.stderr and "cot_nha_may_cha" in r.stderr, r.stderr[-300:])
    # Ca -> Thiet bi -> Kho: duong cay toi thiet bi + B co Ca, kho
    # MHM-P2b1: cay to chuc = 8 hang dau KG_TREE; Kho / Ca nay la canh KG that (khong chi khai trong B)
    duong = [x[0] for x in bc.KG_TREE[:8]]
    canh_kg = {(x[5], x[0]) for x in bc.KG_TREE}
    check("6 KG co Ca / Thiet bi / Kho: cay toi equipment, B chua work_form->shift_info, stock->zone, KG co hai canh do",
          duong[-1] == "equipment" and {("work_form", "shift_info"), ("stock", "zone")} <= canh_kg and ("work_form", "shift_info") in {(e["cha"], e["con"]) for e in b0["vai_tro_canh"]["chua"]}
          and ("stock", "zone") in {(e["cha"], e["con"]) for e in b0["vai_tro_canh"]["chua"]}, duong)

# ============================================================================================ 7. dot bien ma
if not CON:
    DOT = (
        ("X1 _mot_cot khong kiem 'mot cot'", "if len(ds[0]) != 1 or any(v != ds[0] for v in ds):",
         "if any(v != ds[0] for v in ds):"),
        ("X2 cot nha may cha lay nham cot fk", 'b["_cot_nha_may_cha"][k], p,', 'b["_cot_fk"][k], p,'),
        ("X3 sinh_kg_nha_may viet tay i_factory_code", "return {ten_kg(b, loai): cot for loai, cot in b[\"_nha_may\"].items()}",
         'return {ten_kg(b, loai): "i_factory_code" for loai, cot in b["_nha_may"].items()}'),
        ("X4 _cot_canh_a chi doc nha may dau (bo so TMS/DJVN)", "for nm in sorted(canh)}, \"canh %s -> %s\"",
         "for nm in sorted(canh)[:1]}, \"canh %s -> %s\""),
        ("X5 SCHEMA cho B khai lai cot_nha_may_cha", '"to_chuc": OBJ({"goc": LOAI}),',
         '"to_chuc": OBJ({"goc": LOAI}, {"cot_nha_may_cha": DICT(STR_NE, STR_NE)}),'),
        ("X6 luat canh A: giao -> hop (canh mot nha may cung phai vai tro)",
         "for k in sorted(set.intersection(*(set(t) for t in canh.values()))):",
         "for k in sorted(set.union(*(set(t) for t in canh.values()))):"),
        ("X7 _thieu_cot khong kiem cot ton tai trong bang con", "if cot not in ((d[\"loai_cap\"].get(TIEN_TO + loai) or {}).get(\"cot\") or [])]",
         "if False]"),
        ("X8 build_core: SQL canh cay phia cha viet tay i_factory_code", "pnm=KG_TREE_NHA_MAY[p_t]", 'pnm="i_factory_code"'),
    )
    for ten, cu, moi in DOT:
        dst = ban_sao("dot_%s" % ten.split()[0])
        tep = os.path.join(dst, "app", "dw", "build_core.py" if ten.startswith("X8") else "mo_hinh_mien.py")
        s = open(tep, encoding="utf-8").read()
        if s.count(cu) != 1:
            check("7 dot bien '%s': doan sua xuat hien dung 1 lan" % ten, False, s.count(cu))
            continue
        open(tep, "w", encoding="utf-8").write(s.replace(cu, moi))
        r = subprocess.run([sys.executable, "tests/test_mhm_p2a_v3_tester.py"], cwd=dst, capture_output=True, text=True,
                           env=dict(os.environ, P2AV3T_CON="1", PYTHONPATH=dst), timeout=1200)
        sai = [x for x in r.stdout.splitlines() if x.startswith("SAI")]
        check("7 dot bien '%s' -> bo do (%d SAI)" % (ten, len(sai)), r.returncode != 0 and (sai or "Traceback" in r.stderr),
              r.stdout[-200:] + r.stderr[-200:])
        if sai:
            print("      vd:", sai[0][:160])
        shutil.rmtree(os.path.dirname(dst), ignore_errors=True)

shutil.rmtree(tmp, ignore_errors=True)
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
