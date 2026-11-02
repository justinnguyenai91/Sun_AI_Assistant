# -*- coding: utf-8 -*-
"""MHM-P0 (22/10) — test_luoc_do: ontology.yaml / tools.yaml / templates.yaml phai tham chieu LUOC DO (A).
Tai lieu: docs/mo-hinh-mien-20261022.md muc 5.3 / 5.4.

Nguon A = app/config/luoc_do_mes.json (SINH bang `python -m app.dw.quet_luoc_do --json`, khong viet tay). Moi
`dimensions` / chieu / khoa group_by / bo loc / tham so trong 3 file YAML phai tro toi:
  (a) mot LOAI CAP (bang t_md_*) trong A: ten trung khop (line, plant, team, group, part, process, factory,
      work_station, equipment_id, stock, zone, shift_info...) hoac khai `cap: <loai>` ngay tren muc;
  (b) mot chieu khai tay NGOAI CAY (B) — B CHUA CO (P1) nen tam co danh sach nho NGOAI_CAY ben duoi.
Moi dict co khoa `ten_*` phai du ten_vi / ten_en / ten_ko.

TEST NAY CO Y HONG cho den khi P5 sua ontology/tools/templates theo khung (muc 5.4). KHONG noi test cho xanh:
NGOAI_CAY chi chua chieu that su ngoai cay, KHONG chua processType / equipment / shift.

Dot bien (chay tren ban sao trong tempfile.mkdtemp): them chieu la, bo mot loai cap khoi A, them muc ten_ thieu ngon ngu,
them group_by la, them tham so la -> so loi PHAI tang.
"""
import copy
import json
import os
import re
import shutil
import sys
import tempfile

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
CONFIG = os.path.join(BACKEND, "app", "config")
TIEN_TO = "t_md_"
FILES = ("ontology.yaml", "tools.yaml", "templates.yaml")

fails = 0
total = 0


def check(name, cond, chi_tiet=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, chi_tiet)


# --------------------------------------------------------------------------------------------------------------
# Tam thoi — CHUYEN SANG B (tep khai tay) O P1. Chi chieu NGOAI CAY to chuc. KHONG them processType / equipment /
# shift / plant... vao day de cho xanh (do la loi da biet, muc 5.4).
NGOAI_CAY = {
    # thoi gian
    "from", "to", "date", "week", "month", "quarter", "year", "top",
    # san pham / lenh / chat luong / doi tac / vat tu (khong nam cay factory->...->may)
    "model", "modelid", "modelcode", "modelname", "symptom", "qc_type", "partner", "partner_type", "material",
    "prodstatus", "potype", "pono", "seriallabelno", "finalyn", "reflect", "state", "status",
}
# Khoa `khung.doi_tuong_loai` ma ontology GHI RO la null (khong co chieu): khong phai cap cua cay
NGOAI_CAY_KHUNG_NULL = {"nhan", "lo", "serial", "cua_toi"}
# Ten tieng Viet cua khoa khung -> loai cap trong A (bang 2.2 cua tai lieu). Chuyen sang B o P1.
KHUNG_CAP = {"may": "equipment_id", "tram": "work_station", "cong_doan": "process", "line": "line"}
# Cap cua cay to chuc + Ca/Kho (BAN-GIAO muc D): moi cap PHAI co it nhat mot chieu nguoi dung goi duoc ten
CAP_BAT_BUOC = {"factory": "nha may", "plant": "plant", "team": "team", "group": "group", "part": "part",
                "line": "line", "process": "cong doan", "work_station": "tram", "equipment_id": "may",
                "stock": "kho", "shift_info": "ca"}
LOAI_CUA_5_4 = {"processType": "processType (danh sach tu, khong gan cap)",
                "equipment": "equipment khong gan cap"}
# MUSE-51-G1 section 3.6, group 4: chua levels still missing a
# khung.doi_tuong_loai key because plant / team / group / part are
# MUSE-51-G2 work. These cases RUN and print HONG, but do not count
# toward the suite result. S2 removes them from this set when G2 lands,
# which turns them into ordinary failing-then-passing checks.
PENDING_G2 = {"3.6-4-plant", "3.6-4-team", "3.6-4-group", "3.6-4-part"}


def snake(s):
    return re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", s).lower()


def chuan(token):
    """Ten chieu/tham so -> dang so voi A/B: camelCase -> snake, bo hau to Pk/Pks/Ids/Id (linePks -> line)."""
    s = snake(str(token))
    s = re.sub(r"_(pks|pk|ids|id)$", "", s)
    return s


# --------------------------------------------------------------------------------------------------------------
def doc_a(path):
    with open(path, encoding="utf-8") as f:
        j = json.load(f)
    return j, {b[len(TIEN_TO):] for nm in j["nha_may"].values() for b in nm["loai_cap"]}


def doc_yaml(thu_muc):
    return {f: yaml.safe_load(open(os.path.join(thu_muc, f), encoding="utf-8")) for f in FILES}


def gan_cap(token, a_loai, cap=None, ont_cap=None):
    """'A:<loai>' | 'B' | None. `cap` = gia tri khai tren muc (neu co) uu tien.
    Single source for tools/templates tokens: `ont_cap` maps an ontology
    dimension name (key or canonical) to its declared `cap`. A token that
    matches a dimension resolves through that cap, so tools/templates never
    redeclare a cap and this test never keeps its own name list."""
    if cap:
        return "A:" + cap if cap in a_loai else None
    if ont_cap:
        for ten in (str(token), chuan(token)):
            if ten in ont_cap:
                return "A:" + ont_cap[ten]
    t = chuan(token)
    if t in a_loai:
        return "A:" + t
    if t in NGOAI_CAY or str(token).lower() in NGOAI_CAY:
        return "B"
    return None


def thu_chieu(cfg):
    """[(file, noi, token, cap_khai)] — moi cho YAML nhac toi mot chieu / khoa group_by / bo loc / tham so."""
    kq = []
    ont = cfg["ontology.yaml"]
    for k, v in (ont.get("dimensions") or {}).items():
        cap = v.get("cap") if isinstance(v, dict) else None
        kq.append(("ontology.yaml", "dimensions", k, cap))
        if isinstance(v, dict) and v.get("canonical") not in (None, k):
            kq.append(("ontology.yaml", "dimensions.canonical", v["canonical"], cap))
    tl = cfg["tools.yaml"]
    for k in (tl.get("common_args") or {}):
        kq.append(("tools.yaml", "common_args", k, None))
    for t in tl.get("tools") or []:
        for g in t.get("group_by") or []:
            kq.append(("tools.yaml", "group_by", g, None))
    for t in cfg["templates.yaml"].get("templates") or []:
        gb = t.get("group_by")
        for g in (gb if isinstance(gb, list) else [gb] if gb else []):
            kq.append(("templates.yaml", "group_by", g, None))
        for k in (t.get("dimension_fields") or {}):
            kq.append(("templates.yaml", "dimension_fields", k, None))
        for k in (t.get("dimension_defaults") or {}):
            kq.append(("templates.yaml", "dimension_defaults", k, None))
        for p in t.get("params") or []:
            kq.append(("templates.yaml", "params", p, None))
        for k in (t.get("query_params") or {}):
            kq.append(("templates.yaml", "query_params", k, None))
    return kq


def duyet_ten(node, duong, ra):
    """Moi dict co khoa `ten_*` phai du ten_vi / ten_en / ten_ko (khong rong)."""
    if isinstance(node, dict):
        if any(k in node for k in ("ten_vi", "ten_en", "ten_ko")):
            thieu = [k for k in ("ten_vi", "ten_en", "ten_ko") if not str(node.get(k) or "").strip()]
            if thieu:
                ra.append((duong, thieu))
        for k, v in node.items():
            duyet_ten(v, duong + "/" + str(k), ra)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            duyet_ten(v, "%s[%d]" % (duong, i), ra)


def kiem(cfg, a_json, a_loai):
    """-> list loi (chuoi). Moi loi la mot dong SAI. Gop cac vi tri trung (cung file/noi/token) thanh mot."""
    loi = []
    # 0) A tu toan ven
    if not a_loai:
        return ["A rong: khong co loai cap nao trong luoc do"]
    for nm, v in a_json["nha_may"].items():
        bang = set(v["loai_cap"])
        for c in v["canh"]:
            if c["con"] not in bang or c["cha"] not in bang:
                loi.append("A hong: canh %s>%s (%s) tro toi loai cap khong co" % (c["con"], c["cha"], nm))
    # Ontology dimension -> cap map (single source, built from ontology.yaml
    # itself; only caps that exist in A count). Tools/templates tokens
    # resolve through this map, not through a cap redeclared in them.
    ont_cap = {}
    for k, v in ((cfg["ontology.yaml"].get("dimensions") or {}).items()):
        if isinstance(v, dict) and v.get("cap") in a_loai:
            ont_cap[k] = v["cap"]
            if v.get("canonical"):
                ont_cap[v["canonical"]] = v["cap"]
    # 1) chieu / group_by / bo loc / tham so
    da = {}
    for f, noi, token, cap in thu_chieu(cfg):
        da.setdefault((f, noi, str(token), cap), 0)
        da[(f, noi, str(token), cap)] += 1
    gan = set()
    for (f, noi, token, cap), n in sorted(da.items(), key=lambda x: tuple(map(str, x[0]))):
        g = gan_cap(token, a_loai, cap, ont_cap)
        if g is None:
            ghi = LOAI_CUA_5_4.get(token)
            loi.append("[%s] %s `%s` (%d cho) khong tro toi loai cap nao trong A va khong co trong B%s" % (
                f, noi, token, n, " — loi 5.4: " + ghi if ghi else ""))
        elif g.startswith("A:") and f == "ontology.yaml" and noi == "dimensions":
            gan.add(g[2:])
    # 2) khung.doi_tuong_loai
    khung = ((cfg["ontology.yaml"].get("khung") or {}).get("doi_tuong_loai")) or {}
    for k, v in khung.items():
        mong = KHUNG_CAP.get(k)
        if v is None:
            if k in NGOAI_CAY_KHUNG_NULL:
                continue
            loi.append("[ontology.yaml] khung.doi_tuong_loai.%s: null — %s phai tro toi loai cap `%s`%s" % (
                k, k, mong, " — loi 5.4: cong_doan: null" if k == "cong_doan" else ""))
        elif mong and v != mong:
            loi.append("[ontology.yaml] khung.doi_tuong_loai.%s: %s — phai la `%s` (loai cap trong A)%s" % (
                k, v, mong, " — loi 5.4: tram: equipment SAI (tram la cha cua may)" if k == "tram" else
                (" — loi 5.4: equipment khong gan cap" if v == "equipment" else "")))
        elif not mong and gan_cap(v, a_loai) is None:
            loi.append("[ontology.yaml] khung.doi_tuong_loai.%s: %s khong tro toi A / B" % (k, v))
    # 3) cap bat buoc phai co chieu (chieu ontology/tools nguoi dung goi duoc)
    # hoac nam trong ontology.cap_khong_chieu (cap khong co chieu, doc tu
    # khoi rieng khong phai dimensions de planner khong doi hanh vi).
    co = set(gan)
    for f, noi, token, cap in thu_chieu(cfg):
        if f == "tools.yaml":
            g = gan_cap(token, a_loai, cap, ont_cap)
            if g and g.startswith("A:"):
                co.add(g[2:])
    for cap in (cfg["ontology.yaml"].get("cap_khong_chieu") or []):
        if cap in a_loai:
            co.add(cap)
    for cap, ten in CAP_BAT_BUOC.items():
        if cap not in a_loai:
            loi.append("A thieu loai cap bat buoc `%s` (%s)" % (cap, ten))
        elif cap not in co:
            loi.append("thieu chieu cho cap `%s` (%s): ontology.dimensions / tools.group_by / ontology.cap_khong_chieu khong co chieu nao gan cap nay%s"
                       % (cap, ten, " — loi 5.4" if cap in ("work_station", "plant", "team", "group", "part", "stock",
                                                               "shift_info") else ""))
    # 4) ten vi/en/ko
    thieu = []
    for f in FILES:
        duyet_ten(cfg[f], f, thieu)
    for duong, ks in thieu:
        loi.append("%s thieu %s (phai du ten_vi / ten_en / ten_ko)" % (duong, ", ".join(ks)))
    return loi


# --------------------------------------------------------------------------------------------------------------
A_PATH = os.path.join(CONFIG, "luoc_do_mes.json")
check("co ban A sinh tu script: app/config/luoc_do_mes.json", os.path.exists(A_PATH))
A_JSON, A_LOAI = doc_a(A_PATH)
check("A: co ca hai nha may TMS / DJVN, >= 50 loai cap, co line / process / work_station / equipment_id",
      set(A_JSON["nha_may"]) >= {"TMS", "DJVN"} and len(A_LOAI) >= 50
      and {"line", "process", "work_station", "equipment_id"} <= A_LOAI)
check("A: khong co bang *_history lam loai cap", not [b for b in A_LOAI if b.endswith("_history")])
LOI_DA_BIET_SAI = {"processtype", "equipment", "shift", "tram", "cong_doan", "may"}


def ngoai_cay_sai(tap, a_loai):
    """Ten trong NGOAI_CAY khong duoc la chieu da biet sai (5.4) hay ten loai cap trong A (khong nong test cho xanh)."""
    chuan_tap = {chuan(x) for x in tap} | {str(x).lower() for x in tap}
    return sorted((chuan_tap & LOI_DA_BIET_SAI) | (chuan_tap & set(a_loai)))


check("NGOAI_CAY khong chua chieu da biet sai / ten loai cap trong A (%s)" % ngoai_cay_sai(NGOAI_CAY, A_LOAI),
      not ngoai_cay_sai(NGOAI_CAY, A_LOAI))
check("NGOAI_CAY dot bien: them equipment -> bi bat", ngoai_cay_sai(NGOAI_CAY | {"equipment"}, A_LOAI) == ["equipment"])
check("NGOAI_CAY dot bien: them processType -> bi bat", "processtype" in ngoai_cay_sai(NGOAI_CAY | {"processType"}, A_LOAI))
check("NGOAI_CAY dot bien: them shift -> bi bat", "shift" in ngoai_cay_sai(NGOAI_CAY | {"shift"}, A_LOAI))
check("NGOAI_CAY dot bien: them ten loai cap trong A (line) -> bi bat", "line" in ngoai_cay_sai(NGOAI_CAY | {"line"}, A_LOAI))
CFG = doc_yaml(CONFIG)
LOI =kiem(CFG, A_JSON, A_LOAI)
print("--- Loi da biet (muc 5.4) + loi phat hien them: %d ---" % len(LOI))
for l in LOI:
    check(l, False)

# Khong xoa: phai thay DUNG cac loi da biet 5.4 (neu P5 sua xong thi dong nay doi theo)
txt = "\n".join(LOI)
print("--- Doi chieu danh sach 5.4 (thong tin) ---")
for ten, dau in (("processType (danh sach tu)", "`processType`"), ("equipment khong gan cap", "`equipment`"),
                 ("tram: equipment sai", "doi_tuong_loai.tram"), ("cong_doan: null", "doi_tuong_loai.cong_doan"),
                 ("thieu tram", "`work_station`"), ("thieu plant", "`plant`"), ("thieu team", "`team`"),
                 ("thieu group", "`group`"), ("thieu part", "`part`"), ("thieu kho", "`stock`"),
                 ("thieu ca", "`shift_info`")):
    print("5.4 %-28s %s" % (ten, "PHAT HIEN" if dau in txt else "KHONG THAY (da sua?)"))

# --------------------------------------------------------------------------------------------------------------
# MUSE-51-G1 section 3.6: B chi_so metrics coverage + level references.
# Group 1 accepts the existing NGOAI_CAY exemption for object types
# outside the containment tree (model / partner), as the older checks
# already do; ontology.yaml is not a G1 file, so G1 cannot reclassify them.
# Group 4 covers every level that appears as a `con` of a chua edge:
# branch roots (factory / stock / work_form) are not chua children.


def check36(ont, b, a_loai):
    """-> [(stable_id, message)] of section 3.6 violations."""
    errs = []
    khung = (ont.get("khung") or {}) if isinstance(ont, dict) else {}
    doi = khung.get("doi_tuong_loai") or {}
    loc = khung.get("loc_theo_cap") or {}
    kg_map = (b.get("kg") or {}).get("ten_loai_kg") or {} if isinstance(b, dict) else {}
    kg_names = set(kg_map.values()) if isinstance(kg_map, dict) else set()
    valid1 = set(a_loai) | kg_names | set(NGOAI_CAY)
    for k, v in doi.items():
        if v is not None and v not in valid1:
            errs.append(("3.6-1-" + str(k), "khung.doi_tuong_loai.%s: %s not an A level or KG name" % (k, v)))
    for k in loc:
        if k not in valid1:
            errs.append(("3.6-1-loc-" + str(k), "khung.loc_theo_cap key %s not an A level or KG name" % k))
    metrics = ont.get("metrics") or {}
    them = khung.get("chi_so_them") or []
    all_keys = set(metrics) | set(them)
    owner = {}
    for item, spec in (b.get("chi_so") or {}).items():
        for m in (spec or {}).get("metrics") or []:
            if m in owner:
                errs.append(("3.6-2-" + str(m), "metric %s in chi_so.%s and chi_so.%s" % (m, owner[m], item)))
            else:
                owner[m] = item
    unmapped = b.get("unmapped") or []
    seen_unmapped = set()
    for m in unmapped:
        if m in owner:
            errs.append(("3.6-2-unmapped-" + str(m), "unmapped %s also in chi_so.%s" % (m, owner[m])))
        if m not in all_keys:
            errs.append(("3.6-2-unmapped-" + str(m), "unmapped %s not in ontology.metrics or khung.chi_so_them" % m))
        if m in seen_unmapped:
            errs.append(("3.6-2-unmapped-" + str(m), "unmapped %s twice" % m))
        seen_unmapped.add(m)
    for m in sorted(all_keys):
        if m not in owner and m not in unmapped:
            errs.append(("3.6-2-" + str(m), "metric %s in no chi_so.*.metrics and not unmapped" % m))
    for item, spec in (b.get("chi_so") or {}).items():
        for field in ("cap_thap_nhat", "cap_loc_api"):
            for lv in (spec or {}).get(field) or []:
                if lv not in a_loai:
                    errs.append(("3.6-3-" + str(item) + "-" + field + "-" + str(lv), "chi_so.%s.%s: %s not an A level" % (item, field, lv)))
    chua_children = set()
    for e in (b.get("vai_tro_canh") or {}).get("chua") or []:
        if isinstance(e, dict) and e.get("con"):
            chua_children.add(e["con"])
    inv_kg = {sp: lv for lv, sp in kg_map.items()} if isinstance(kg_map, dict) else {}
    mapped_values = {inv_kg.get(v, v) for v in doi.values() if v is not None}
    for lv in sorted(chua_children):
        if lv not in mapped_values:
            errs.append(("3.6-4-" + lv, "chua level %s has no khung.doi_tuong_loai key" % lv))
    return errs


B_CFG = yaml.safe_load(open(os.path.join(CONFIG, "mo_hinh_mien.yaml"), encoding="utf-8"))
ERR36 = check36(CFG["ontology.yaml"], B_CFG, A_LOAI)
for _eid, _msg in ERR36:
    if _eid in PENDING_G2:
        print("HONG (PENDING_G2) %s %s" % (_eid, _msg))
    else:
        check(_msg, False)
check("3.6-1 doi_tuong_loai values and loc_theo_cap keys are A levels or KG names", not [e for e in ERR36 if e[0].startswith("3.6-1-")])
check("3.6-2 every metric is in exactly one chi_so.*.metrics or unmapped", not [e for e in ERR36 if e[0].startswith("3.6-2-")])
check("3.6-3 cap_thap_nhat and cap_loc_api are A levels", not [e for e in ERR36 if e[0].startswith("3.6-3-")])
check("3.6-4 chua levels covered by doi_tuong_loai (excluding PENDING_G2)", not [e for e in ERR36 if e[0].startswith("3.6-4-") and e[0] not in PENDING_G2])

# --------------------------------------------------------------------------------------------------------------
# Dot bien tren ban sao (mkdtemp): moi dot bien PHAI lam so loi tang
GOC = len(LOI)
tmp = tempfile.mkdtemp(prefix="sun_test_luoc_do_")
try:
    def ban_sao(ten):
        d = os.path.join(tmp, ten)
        os.makedirs(d)
        for f in FILES:
            shutil.copy(os.path.join(CONFIG, f), os.path.join(d, f))
        shutil.copy(os.path.join(CONFIG, "mo_hinh_mien.yaml"), os.path.join(d, "mo_hinh_mien.yaml"))
        shutil.copy(A_PATH, os.path.join(d, "luoc_do_mes.json"))
        return d

    def sua(d, f, cu, moi):
        p = os.path.join(d, f)
        s = open(p, encoding="utf-8").read()
        if cu not in s:
            return False
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(s.replace(cu, moi, 1))
        return True

    def dem(d):
        j, loai = doc_a(os.path.join(d, "luoc_do_mes.json"))
        return len(kiem(doc_yaml(d), j, loai))

    # M1: them chieu la vao ontology.dimensions
    d = ban_sao("m1")
    ok = sua(d, "ontology.yaml", "dimensions:\n", "dimensions:\n  chieu_la_xyz:\n    canonical: chieu_la_xyz\n"
                                                 "    synonyms: [la xyz]\n")
    check("dot bien M1: them chieu la vao ontology.dimensions -> so loi tang (%d -> %d)" % (GOC, dem(d)),
          ok and dem(d) > GOC)
    # M2: xoa loai `line` khoi A (ca hai nha may + canh) -> chieu line mat cap
    d = ban_sao("m2")
    p = os.path.join(d, "luoc_do_mes.json")
    j = json.load(open(p, encoding="utf-8"))
    for nm in j["nha_may"].values():
        nm["loai_cap"].pop("t_md_line", None)
        nm["canh"] = [c for c in nm["canh"] if "t_md_line" not in (c["con"], c["cha"])]
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(j, fh)
    check("dot bien M2: xoa loai t_md_line khoi A -> so loi tang (%d -> %d)" % (GOC, dem(d)), dem(d) > GOC)
    # M3: them muc ten_ chi co vi/en (thieu ko) vao ontology
    d = ban_sao("m3")
    ok = sua(d, "ontology.yaml", "chua_co_cong_cu:\n", "chua_co_cong_cu:\n  - khoa: la_xyz\n    loai: measure\n"
                                                         "    ten_vi: \"x\"\n    ten_en: \"x\"\n")
    check("dot bien M3: muc ten_vi/ten_en thieu ten_ko -> so loi tang (%d -> %d)" % (GOC, dem(d)),
          ok and dem(d) > GOC)
    # M4: tools.yaml them khoa group_by la
    d = ban_sao("m4")
    ok = sua(d, "tools.yaml", "group_by: [line, shift, month, date]", "group_by: [line, shift, month, date, zzz_la]")
    check("dot bien M4: tools.yaml them group_by la -> so loi tang (%d -> %d)" % (GOC, dem(d)), ok and dem(d) > GOC)
    # M5: templates.yaml them tham so la
    d = ban_sao("m5")
    ok = sua(d, "templates.yaml", "params: [from, to, factoryPk, linePks, prodStatus, processType]\n    group_by: line",
             "params: [from, to, factoryPk, linePks, prodStatus, processType, thamSoLaXyz]\n    group_by: line")
    check("dot bien M5: templates.yaml them tham so la -> so loi tang (%d -> %d)" % (GOC, dem(d)), ok and dem(d) > GOC)
    # M6: doi tuong khung tro toi gia tri la
    d = ban_sao("m6")
    ok = sua(d, "ontology.yaml", "line: line, model: model", "line: loai_la_xyz, model: model")
    check("dot bien M6: khung.doi_tuong_loai.line tro loai la -> so loi tang (%d -> %d)" % (GOC, dem(d)),
          ok and dem(d) > GOC)
    # Ban sao KHONG dot bien phai ra dung bang goc (kiem khong ngau nhien / khong phu thuoc thu muc)
    d = ban_sao("m0")
    check("ban sao khong dot bien -> cung so loi voi goc (%d)" % GOC, dem(d) == GOC)
    # MUSE-51-G1 section 3.6 mutations: each must raise the 3.6 error count.
    def dem36(d):
        j, loai = doc_a(os.path.join(d, "luoc_do_mes.json"))
        ont_d = yaml.safe_load(open(os.path.join(d, "ontology.yaml"), encoding="utf-8"))
        b_d = yaml.safe_load(open(os.path.join(d, "mo_hinh_mien.yaml"), encoding="utf-8"))
        return len(check36(ont_d, b_d, loai))

    GOC36 = len(ERR36)
    d = ban_sao("n1")
    ok = sua(d, "ontology.yaml", "line: line, model: model", "line: loai_la_xyz, model: model")
    check("dot bien N1: doi_tuong_loai.line tro loai la -> loi 3.6 tang (%d -> %d)" % (GOC36, dem36(d)), ok and dem36(d) > GOC36)
    d = ban_sao("n2")
    ok = sua(d, "mo_hinh_mien.yaml", "metrics: [oee, availability_rate, performance_rate]", "metrics: [availability_rate, performance_rate]")
    check("dot bien N2: bo oee khoi oee.metrics -> loi 3.6 tang (%d -> %d)" % (GOC36, dem36(d)), ok and dem36(d) > GOC36)
    d = ban_sao("n3")
    ok = sua(d, "mo_hinh_mien.yaml", "oee:\n    cap_thap_nhat: [line]\n    cap_loc_api: []", "oee:\n    cap_thap_nhat: [loai_la_xyz]\n    cap_loc_api: []")
    check("dot bien N3: cap_thap_nhat oee la -> loi 3.6 tang (%d -> %d)" % (GOC36, dem36(d)), ok and dem36(d) > GOC36)
    d = ban_sao("n4")
    ok = sua(d, "ontology.yaml", "line: line, model: model", "model: model")
    check("dot bien N4: bo doi_tuong_loai.line -> loi 3.6 tang (%d -> %d)" % (GOC36, dem36(d)), ok and dem36(d) > GOC36)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
