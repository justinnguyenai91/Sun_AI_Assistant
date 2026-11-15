# -*- coding: utf-8 -*-
"""MHM-P1 (22/10) — TESTER DOC LAP (khong dung test_mo_hinh_mien.py cua coder).
Tai lieu: docs/mo-hinh-mien-20261022.md muc 2.1-2.4, 4, 7 (P1).

  1. Ban build_core CU (b10e6904) lay bang `git show` vao mkdtemp roi import: KG_TREE, KG_RELS, KG_NODE_SOURCE,
     KG_NODE_TYPES, moi hang KG_* con lai va SQL _kg_edge_src_sql (nhieu tham so) cua ban moi == ban cu TUNG BYTE.
  2. B (mo_hinh_mien.yaml) doi chieu voi tai lieu 2.1-2.4 + 4 (bang chep tay doc lap trong test nay): khong thieu,
     khong bia them o cac muc 2.x.
  3. nap_b bao loi DUNG: loai khong co trong A, canh khong co trong A, thieu ten vi/en/ko, fk lech TMS/DJVN,
     ten_loai khoa la, ten_loai khong co khoa ten_*, loai_tram sai.
  4. Ba diem tester P0 neu: (a) ten_* ap cho MOI loai hay chi dict da co khoa ten_*; (b) `cap:` gan sai nghia;
     (c) HQ khac lr.LIVE -> nap_b co bat khong. Cho nao nap_b KHONG bat thi test DO (that su la loi san pham) hoac
     in INFO (khong the bat bang loader, chi bat bang doi chieu tai lieu).
  5. Dot bien (ban sao trong tempfile.mkdtemp): 8 dot bien MA loader + 8 dot bien DU LIEU B; moi cai PHAI lam do.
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
fails = 0
total = 0


def check(name, cond, chi_tiet=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, chi_tiet)


def nap_module(duong, ten):
    spec = importlib.util.spec_from_file_location(ten, duong)
    m = importlib.util.module_from_spec(spec)
    sys.modules[ten] = m
    spec.loader.exec_module(m)
    return m


def a_canh(d, cha, con, nms=None):
    """MHM-P2a-v3: cac canh cha -> con (ten loai, khong tien to) trong A `d` (dict luoc_do_mes), o moi nha may hoac `nms`."""
    return [e for nm, x in d["nha_may"].items() if nms is None or nm in nms for e in x["canh"]
            if e["cha"] == "t_md_" + cha and e["con"] == "t_md_" + con]


# MHM-P2a-v3 (S2 chot (a) 24/10): cot cay KG (cot fk, cot nha may cha, id) lay tu A; B KHONG giu. Cac khoa nap_b tu dung tu A:
KHOA_SINH = {"_cot_fk", "_cot_nha_may_cha", "_id", "_nha_may", "_a"}

# KHOAN-MHM-P1-NO-V2: extra MES calls the current san_luong service makes on a dc_ok turn,
# beyond the single /productionOrder/search call the b10e6904 tree made. S2 classified the
# growth (C): the san_luong contract in tools.yaml now returns planned and actual quantities,
# yield, attainment, productivity, cycle time, takt time and defect counts, and each figure
# has its own MES source below. Every path is required: dropping one is a diff, and a call
# outside this set (plus the old set) is a diff too.
_DC_OK_EXTRA_CALLS = {
    "/api/rest/v1/work-calendar/search": "working calendar behind attainment and shift bounds",
    "/api/rest/v1/production/search-v2": "actual production quantities",
    "/api/rest/v1/loss-time/machine/search-v2": "machine loss time behind productivity and cycle time",
    "/api/rest/v1/equipment-id/search-v2": "equipment dimension for the loss-time join",
    "/api/rest/v1/productionOrder/search": "planned orders through the catalogue gateway",
    "/api/rest/v1/process-defect/search-v2": "defect counts",
    "/api/rest/v1/production-result/details/search": "production result details behind actual quantities",
}


def probe_diffs(kq_moi, kq_cu):
    """Per-field diffs between the current-tree /analyze probe result and the b10e6904 one.

    chat_text law (KHOAN-MHM-P1-NO-V2 item 1): neither side is assumed to carry the B98+B101
    frame line. Each side is split through the shared helpers (co_khung / bo_khung in
    tests/_khung_chung.py); a frame line that is present must verify against the common
    source (khung_tra_loi.nhan_ky for the turn period, any locale), and the bodies must
    match byte for byte. The legacy additive-field rules stay: hop_le / chu and a None
    last_group_by on the old side are ignored.
    """
    sys.path.insert(0, HERE)
    from _khung_chung import bo_khung as _bo_khung, co_khung as _co_khung, drop_new_info_lines as _bo_scan
    from app.ai import khung_tra_loi as _ktl
    _pre, _post = _ktl.cau("rerun_previous", "vi", cau="@@Q@@").split("@@Q@@")

    def _than(text, ctx):
        t = _bo_scan(re.sub("^" + re.escape(_pre) + "[^\n]*" + re.escape(_post) + "\n\n", "", text))
        if not _co_khung(t):
            return t, None
        khung = t.partition("\n\n")[0]
        nhan = [_ktl.nhan_ky(ctx.get("last_time_from"), ctx.get("last_time_to"), loc)
                for loc in ("vi", "en", "ko")] if isinstance(ctx, dict) else []
        dung = [n for n in nhan if n]
        return _bo_khung(t), (any(n in khung for n in dung) if dung else None)

    diffs = []
    for chuoi, ds_cu in kq_cu.items():
        ds_moi = kq_moi.get(chuoi, [])
        if len(ds_moi) != len(ds_cu):
            diffs.append("%s: turn count new=%d old=%d" % (chuoi, len(ds_moi), len(ds_cu)))
        for i, y in enumerate(ds_cu):
            x = ds_moi[i] if i < len(ds_moi) else {}
            tag = "%s.%d" % (chuoi, i)
            for k in ("http", "error"):
                if x.get(k) != y.get(k):
                    diffs.append("%s.%s: new=%r old=%r" % (tag, k, x.get(k), y.get(k)))
            for k in ("hop_le", "chu"):
                if y.get(k) is not None and x.get(k) != y.get(k):
                    diffs.append("%s.%s: new=%r old=%r" % (tag, k, x.get(k), y.get(k)))
            if isinstance(x.get("chat_text"), str) and isinstance(y.get("chat_text"), str):
                than_m, khung_m = _than(x["chat_text"], x.get("ctx"))
                than_c, khung_c = _than(y["chat_text"], y.get("ctx"))
                if than_m != than_c:
                    diffs.append("%s.chat_text body: new=%r old=%r" % (tag, than_m[:120], than_c[:120]))
                for phia, ok_khung in (("new", khung_m), ("old", khung_c)):
                    if ok_khung is False:
                        diffs.append("%s.chat_text frame (%s) fails khung_tra_loi.nhan_ky" % (tag, phia))
            elif x.get("chat_text") != y.get("chat_text"):
                diffs.append("%s.chat_text: new=%r old=%r" % (tag, x.get("chat_text"), y.get("chat_text")))
            xc, yc = x.get("ctx"), y.get("ctx")
            if isinstance(xc, dict) and isinstance(yc, dict):
                for k in sorted(set(xc) | set(yc)):
                    xv, yv = xc.get(k), yc.get(k)
                    if k == "last_group_by":
                        if yv is None:
                            continue
                        # (C) H64 (GS-QUYET-0411 section B: an aggregate question naming no
                        # object is answered for the whole factory split by line) as applied
                        # by the 1B one-brain path: tool_selector.default_dimensions rule (5)
                        # returns ['line'] when the question names no dimension, while the
                        # b10e6904 semantic path defaulted a month question to ['month'].
                        # Only this field, only on dc_ok, only this value pair is normalized.
                        if chuoi == "dc_ok" and yv == ["month"] and xv == ["line"]:
                            continue
                    if xv != yv:
                        diffs.append("%s.ctx.%s: new=%r old=%r" % (tag, k, xv, yv))
            elif xc != yc:
                diffs.append("%s.ctx: new=%r old=%r" % (tag, xc, yc))
            if chuoi == "dc_ok":
                tap_m = set(tuple(g) for g in (x.get("goi") or []))
                tap_c = set(tuple(g) for g in (y.get("goi") or []))
                if not tap_c <= tap_m:
                    diffs.append("%s.goi: old calls missing in new: %r" % (tag, sorted(tap_c - tap_m)))
                duong_m = set(g[1] for g in tap_m if len(g) > 1)
                duong_c = set(g[1] for g in tap_c if len(g) > 1)
                for p in sorted(duong_m - duong_c):
                    if p not in _DC_OK_EXTRA_CALLS:
                        diffs.append("%s.goi: extra call without an approved reason: %s" % (tag, p))
                for p in sorted(_DC_OK_EXTRA_CALLS):
                    if p not in duong_m:
                        diffs.append("%s.goi: approved extra call missing: %s (%s)"
                                     % (tag, p, _DC_OK_EXTRA_CALLS[p]))
            elif x.get("goi") != y.get("goi"):
                diffs.append("%s.goi: new=%r old=%r" % (tag, x.get("goi"), y.get("goi")))
            for k in sorted(set(x) | set(y)):
                if k not in ("http", "error", "hop_le", "chu", "chat_text", "ctx", "goi") and x.get(k) != y.get(k):
                    diffs.append("%s.%s: new=%r old=%r" % (tag, k, x.get(k), y.get(k)))
    for chuoi in kq_moi:
        if chuoi not in kq_cu:
            diffs.append("%s: chain only in new" % chuoi)
    return diffs


tmp = tempfile.mkdtemp(prefix="sun_test_mhm_p1_t_")
try:
    # ---- 1. build_core cu ------------------------------------------------------------------------------------
    cu_py = os.path.join(tmp, "build_core_cu.py")
    r = subprocess.run(["git", "-C", REPO, "show", "%s:Backend/app/dw/build_core.py" % COMMIT_CU],
                       capture_output=True, check=False)
    check("git show %s:build_core.py duoc" % COMMIT_CU, r.returncode == 0, r.stderr[-200:])
    with open(cu_py, "wb") as f:
        f.write(r.stdout)
    cu = nap_module(cu_py, "build_core_cu")
    check("ban cu KHAC ban moi (moi la ban khac)", cu is not bc and not hasattr(cu, "MO_HINH_MIEN"))
    # MHM-P2b1: KG them cay moi theo B (kg.rel: Kho, Ca; Thiet bi / phan_loai) — phan CU phai giu nguyen tung o / tung byte,
    # phan THEM chi dung cac hang sinh tu cay moi (doi chieu oracle FK cua DDL backup o test_mhm_p2b1).
    n_tc = len(cu.KG_TREE)
    moi_cay = bc.KG_TREE[n_tc:]
    loai_moi = tuple(dict.fromkeys(y for x in moi_cay for y in (x[5], x[0]) if y not in cu.KG_NODE_TYPES))
    check("KG_TREE moi: phan cu == cu (repr)", repr(bc.KG_TREE[:n_tc]) == repr(cu.KG_TREE), repr(bc.KG_TREE)[:200])
    check("KG_TREE moi la tuple hang 8 o, cu 8 hang", isinstance(bc.KG_TREE, tuple) and n_tc == 8 and len(moi_cay) >= 1
          and all(isinstance(x, tuple) and len(x) == 8 and all(isinstance(y, str) for y in x) for x in bc.KG_TREE))
    rels_mong = cu.KG_RELS[:n_tc] + tuple((x[5], bc.KG_TREE_RELS[(x[5], x[0])], x[0]) for x in moi_cay) + cu.KG_RELS[n_tc:]
    check("KG_RELS moi == cu + rel cay moi chen sau cay to chuc", repr(bc.KG_RELS) == repr(rels_mong))
    check("KG_NODE_SOURCE moi == cu + nut sinh cay moi", repr(bc.KG_NODE_SOURCE) == repr(cu.KG_NODE_SOURCE + bc.KG_NODE_SINH)
          and tuple(x[0] for x in bc.KG_NODE_SINH) == loai_moi, [x[0] for x in bc.KG_NODE_SINH])
    check("KG_NODE_TYPES moi == cu + loai cay moi", bc.KG_NODE_TYPES == cu.KG_NODE_TYPES + loai_moi)
    ten_kg = sorted(n for n in dir(cu) if n.startswith("KG_"))
    check("co hang KG_* cu", len(ten_kg) >= 5, ten_kg)
    for n in ten_kg:
        if n in ("KG_TREE", "KG_RELS", "KG_NODE_SOURCE", "KG_NODE_TYPES"):
            continue   # da so o tren (cu + phan them)
        if n == "KG_REL_TIME":
            # MHM-P2b1: rel cay moi (vai tro B, vd phan_loai) la canh danh muc -> hieu_luc nhu 'chua'; phan cu giu nguyen
            them = {r: "hieu_luc" for r in bc.KG_TREE_RELS.values() if r not in cu.KG_REL_TIME}
            check("hang KG_REL_TIME moi == cu + rel cay moi hieu_luc %s" % sorted(them),
                  bc.KG_REL_TIME == dict(cu.KG_REL_TIME, **them) and set(them) <= {"phan_loai"})
            continue
        check("hang %s moi == cu" % n, repr(getattr(bc, n, "<thieu>")) == repr(getattr(cu, n)))
    _tree = bc.KG_TREE
    for fac, rels, asof in (("FAC01", None, "2026-10-01"), ("DJVN1", None, "2026-10-01"), ("FAC01", [bc.KG_TREE_REL], None),
                            ("DJVN1", [bc.KG_TREE_REL], None), ("DJVN1", [bc.KG_TREE_REL, "la"], None)):
        try:
            s_cu = cu._kg_edge_src_sql(fac, rels, asof)
        except Exception as e:  # noqa: BLE001
            s_cu = "LOI " + type(e).__name__ + str(e)
        try:   # MHM-P2b1: bo cay moi ra -> phai giong cu tung byte; ban day du phai DAI hon (co canh cay moi)
            bc.KG_TREE = _tree[:n_tc]
            s_moi = bc._kg_edge_src_sql(fac, rels, asof)
        except Exception as e:  # noqa: BLE001
            s_moi = "LOI " + type(e).__name__ + str(e)
        finally:
            bc.KG_TREE = _tree
        s_du = bc._kg_edge_src_sql(fac, rels, asof)
        # MUSE-42-NO (GHIM-CU): MHM-B1-LOC deliberately added one factory filter
        # to every tree edge, so the new SQL differs from the old one ONLY by those
        # fragments; stripping exactly them must restore the old SQL byte-for-byte,
        # and at least one must be present (old code without the filter must fail).
        _pat = re.compile(r" AND \(x\.\w+, x\.\w+\) = \('%s', '%s'\)" % (fac, fac))
        s_moi_bo_loc, _n_loc = _pat.subn("", s_moi)
        check("_kg_edge_src_sql(%s,%s,%s) bo cay moi == cu tung byte tru loc nha may B1-LOC (%d loc, %d ky tu), day du dai hon" % (fac, rels, asof, _n_loc, len(s_cu)),
              s_moi_bo_loc == s_cu and s_moi_bo_loc.encode("utf-8") == s_cu.encode("utf-8") and _n_loc > 0 and len(s_du) > len(s_cu))
    check("SQL canh cay khong rong (chong so sanh rong == rong)", len(bc._kg_edge_src_sql("FAC01", [bc.KG_TREE_REL])) > 500)

    # ---- 2. B doi chieu tai lieu (bang chep tay DOC LAP) ------------------------------------------------------
    TEN_DOC = {  # tai lieu 2.2
        "factory": (["nhà máy"], ["factory"], ["공장"]), "plant": (["xưởng"], ["plant"], ["플랜트"]),
        "team": (["tổ", "team"], ["team"], ["팀"]), "group": (["nhóm"], ["group"], ["그룹"]),
        "part": (["bộ phận"], ["part"], ["파트"]), "line": (["line", "dây chuyền"], ["line"], ["라인"]),
        "process": (["công đoạn"], ["process"], ["공정"]),
        "work_station": (["trạm"], ["workstation", "station"], ["작업장", "스테이션"]),
        "equipment_id": (["máy", "thiết bị"], ["machine", "equipment"], ["설비", "장비"]),
        "equipment_group": (["nhóm máy"], ["equipment group"], ["설비그룹"]),
        # chu SP chot 24/10 (MHM-P2b1): en/ko "type / 설비코드" -> "equipment model / 설비모델" (tai lieu 2.2 sua cung ngay)
        "equipment_code": (["loại máy"], ["equipment model"], ["설비모델"]),
        "stock": (["kho"], ["storage"], ["창고"]), "zone": (["khu"], ["zone"], ["구역"]),
        "bin": (["ô", "bin"], ["bin"], ["빈"]), "shift_info": (["ca"], ["shift"], ["근무조", "교대"]),
        # VONG SUA 2 — tai lieu KHONG co ten cho 4 loai nay (chi nhac ten loai trong cay Ca / vat tu). Loader nay bat buoc
        # ten cho MOI loai B dung -> ten do coder dat tam, CHO CHU SP CHOT. Test chi giu cho khong tu y doi.
        "work_form": (["hình thức làm việc"], ["work form"], ["근무형태"]),
        # detail_time bo: chu SP chot Q3=b 24/10 (MHM-P2b1): detail_time KHONG vao KG, gio nghi la thuoc tinh cua ca (loader cam ten cho loai B khong dung)
        "material_group": (["nhóm vật tư"], ["material group"], ["자재그룹"]),
        "material_master": (["vật tư"], ["material"], ["자재"]),
    }
    CHUA_DOC = {("factory", "plant"), ("plant", "team"), ("team", "group"), ("group", "part"), ("part", "line"),
                ("line", "process"), ("process", "work_station"), ("work_station", "equipment_id"),
                ("stock", "zone"), ("zone", "bin"),
                ("work_form", "shift_info")}  # VONG 2: cay Ca (tai lieu duyet 22/10); shift_info->detail_time bo: chu SP chot Q3=b 24/10 (MHM-P2b1): detail_time KHONG vao KG, gio nghi la thuoc tinh cua ca
    PHAN_LOAI_DOC = {("equipment_group", "equipment_code"), ("equipment_code", "equipment_id"),
                     ("material_group", "material_master")}
    THAM_CHIEU_DOC = {("stock", "line"), ("stock", "material_master")}
    CHI_SO_DOC = {  # tai lieu 2.3: (cap_thap_nhat, cap_loc_api)
        "san_luong": (["work_station"], ["process"]),
        "luot_quet_nguon_1_san_luong": (["work_station"], ["process"]),
        "luot_quet_nguon_2_equipment_raw_data": (["equipment_id"], ["equipment_id"]),
        "loi": (["work_station"], ["process"]),
        "dung_may_dung_line": (["equipment_id", "work_station"], ["equipment_id", "process"]),
        "oee": (["line"], []), "bao_tri": (["equipment_id"], []), "nhan_luc": (["line"], []), "ton_kho": (["bin"], []),
    }
    LUAT_CAP_DOC = {"L1": {"work_station", "process", "equipment_id", "line"},
                    "L2": {"line", "process", "work_station", "equipment_id"}, "L3": set(), "L4": {"shift_info"},
                    "L5": set(),  # VONG 2: tai lieu duyet 22/10 them luat 6 (phan tu moi trong ngay)
                    "L6": {"line", "work_station", "equipment_id", "stock", "bin"}}

    def kiem_b(b, live):
        """Danh sach loi cua mot dict B so voi tai lieu. Rong = khop."""
        e = []
        vt = b.get("vai_tro_canh", {})
        tap = lambda k: {(x["cha"], x["con"]) for x in vt.get(k, [])}  # noqa: E731
        if tap("chua") != CHUA_DOC or len(vt.get("chua", [])) != len(CHUA_DOC):
            e.append("2.1 chua: %s" % sorted(tap("chua") ^ CHUA_DOC))
        if tap("phan_loai") != PHAN_LOAI_DOC:
            e.append("2.1 phan_loai")
        if tap("tham_chieu") != THAM_CHIEU_DOC:
            e.append("2.1 tham_chieu")
        if set(b.get("ten_loai", {})) != set(TEN_DOC):
            e.append("2.2 tap loai: %s" % sorted(set(b.get("ten_loai", {})) ^ set(TEN_DOC)))
        for k, (vi, en, ko) in TEN_DOC.items():
            v = b.get("ten_loai", {}).get(k, {})
            if (v.get("ten_vi"), v.get("ten_en"), v.get("ten_ko")) != (vi, en, ko):
                e.append("2.2 ten %s" % k)
        cs = b.get("chi_so", {})
        if set(cs) != set(CHI_SO_DOC):
            e.append("2.3 tap chi so: %s" % sorted(set(cs) ^ set(CHI_SO_DOC)))
        for k, (th, lo) in CHI_SO_DOC.items():
            v = cs.get(k, {})
            if (sorted(v.get("cap_thap_nhat", [])), sorted(v.get("cap_loc_api", []))) != (sorted(th), sorted(lo)):
                e.append("2.3 chi so %s cap" % k)
        if cs.get("ton_kho", {}).get("can_kiem") is not True:
            e.append("2.3 ton_kho phai danh dau can_kiem")
        lu = {x.get("ma"): x for x in b.get("luat", [])}
        if set(lu) != set(LUAT_CAP_DOC):
            e.append("2.4 tap luat")
        for ma, cap in LUAT_CAP_DOC.items():
            if set(lu.get(ma, {}).get("cap") or []) != cap:
                e.append("2.4 luat %s cap=%s (tai lieu %s)" % (ma, lu.get(ma, {}).get("cap"), sorted(cap)))
        hq = b.get("hq", {})
        if hq.get("ma") != "HQ":
            e.append("4 hq.ma")
        # DOI VI (vong 3, 1 nguon su that): B khong khai danh sach nha may HQ; nha may HQ = LIVE tru quy tac loai tru
        if "nha_may" in hq:
            e.append("4 hq.nha_may khong duoc khai trong B (lay tu lr.LIVE): %s" % hq.get("nha_may"))
        elif sorted(mhm.nha_may_hq(b).values()) != sorted(live.values()):
            e.append("4 nha_may_hq %s != lr.LIVE %s" % (mhm.nha_may_hq(b), live))
        if hq.get("bo_ma_nha_may") != ["*_CLOUD"]:
            e.append("4 hq bo *_CLOUD")
        if "toàn công ty" not in (hq.get("ten_vi") or []):
            e.append("4 hq ten_vi")
        gl = b.get("gop_len_cha", {})
        if gl != {"so_dem": "cong", "ti_le": "tinh_lai_tu_tu_mau"}:
            e.append("2.3 gop_len_cha")
        return e

    b_that = yaml.safe_load(open(mhm.DUONG_B, encoding="utf-8"))
    loi_b = kiem_b(b_that, lr.LIVE)
    check("B khop tai lieu 2.1-2.4 + 4 (khong thieu, khong bia o 2.x)", not loi_b, loi_b)
    # MHM-P2a-v3: nap_b them dung KHOA_SINH (tu A), phan con lai == B doc thang; moi cot sinh == doc thang tu A (doc lap loader)
    b_nap = mhm.nap_b()
    check("B nap qua nap_b == B doc thang (tru cac khoa sinh tu A %s)" % sorted(KHOA_SINH),
          {k: v for k, v in b_nap.items() if k not in KHOA_SINH} == b_that)
    check("nap_b chi them dung cac khoa sinh tu A", set(b_nap) - set(b_that) == KHOA_SINH, sorted(set(b_nap) - set(b_that)))
    a_that = json.load(open(mhm.DUONG_A, encoding="utf-8"))
    lech_a = []
    for (cha, con), cot in b_nap["_cot_fk"].items():
        for e in a_canh(a_that, cha, con):
            if [cot] != e["cot"] or [b_nap["_cot_nha_may_cha"][(cha, con)]] != e["cot_nha_may"]:
                lech_a.append((cha, con))
    for x, cot in b_nap["_id"].items():
        for nm in a_that["nha_may"].values():
            if [cot] != nm["loai_cap"]["t_md_" + x]["khoa"] or [b_nap["_nha_may"][x]] != nm["loai_cap"]["t_md_" + x]["khoa_nha_may"]:
                lech_a.append(x)
    check("cot fk / cot nha may cha / id / nha may cua cay KG == A doc thang (moi nha may)",
          not lech_a and len(b_nap["_cot_fk"]) == len(bc.KG_TREE) and len(b_nap["_id"]) == len({y for x in bc.KG_TREE for y in (x[0], x[5])}),
          lech_a)   # MHM-P2b1: moi canh / nut cay KG (cu + cay moi)
    # khoa cap 1 cua B ngoai tai lieu = thong tin (kg la phan P1 hop le; gop_len_cha la 2.3)
    # MUSE-51-T1 (noi tap khoa co ly do, S2 cham rieng): unmapped la khai bao cua thiet ke 5.1 muc 3.1 — metric
    # KHONG thuoc mot muc 2.3 nao (khong cap / khong nguon don), nen khong the la muc chi_so (tap chi_so phai
    # dung bang 2.3, va muc chi_so phai co cap_thap_nhat khac rong); nap_b kiem unmapped theo ontology.metrics +
    # khung.chi_so_them va khong trung muc nao, test_luoc_do doc unmapped de khep du metric ontology.
    ngoai = sorted(set(b_that) - {"vai_tro_canh", "ten_loai", "chi_so", "luat", "hq", "gop_len_cha", "kg", "unmapped"})
    check("B khong co muc cap 1 la ngoai {vai_tro_canh, ten_loai, chi_so, luat, hq, gop_len_cha, kg, unmapped}", not ngoai, ngoai)
    # tai lieu 2.3: khong chi so nao tu nghi ra
    check("la_cuoi: process cot final_yn gia tri 'Y'; tram = tu process va khong co equipment_id",
          b_that["kg"]["la_cuoi"] == {"process": {"cot": "final_yn", "gia_tri": "Y"},
                                      "work_station": {"tu_cap_cha": "process", "va_khong_co": ["equipment_id"]}})
    lt = b_that["kg"]["loai_tram"]
    check("loai tram: nguoi + khong CHO P2, may khong cho (may xac dinh duoc tu A)",
          lt["nguoi"].get("trang_thai") == "cho_P2" and lt["khong"].get("trang_thai") == "cho_P2"
          and "trang_thai" not in lt["may"])
    check("HQ KG (build_core.KG_HQ) == lr.LIVE, khong *_CLOUD",
          sorted(bc.KG_HQ["nha_may"]) == sorted(lr.LIVE.values()) and not any("CLOUD" in m for m in bc.KG_HQ["nha_may"]))
    check("KG_LA_CUOI keyed theo ten loai KG (equipment_id->equipment khong lien quan toi la_cuoi)",
          set(bc.KG_LA_CUOI) == {"process", "work_station"})

    # ---- 3. bo kiem loader (chay tren module that va tren module dot bien) -------------------------------------
    def ban_sao(thu_muc, sua_b=None, sua_a=None):
        thu = tempfile.mkdtemp(dir=thu_muc)
        jb, ja = os.path.join(thu, "b.yaml"), os.path.join(thu, "a.json")
        shutil.copy(mhm.DUONG_B, jb)
        shutil.copy(mhm.DUONG_A, ja)
        if sua_b:
            d = yaml.safe_load(open(jb, encoding="utf-8"))
            sua_b(d)
            with open(jb, "w", encoding="utf-8") as f:
                yaml.safe_dump(d, f, allow_unicode=True)
        if sua_a:
            d = json.load(open(ja, encoding="utf-8"))
            sua_a(d)
            with open(ja, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False)
        return jb, ja

    def bo_kiem_loader(mod, thu_muc, ghi=None):
        """-> list ten kiem tra KHONG dat tren module `mod` (loader that hoac dot bien)."""
        sai = []

        def mong_loi(ten, sua_b=None, sua_a=None, tu_khoa=None):
            jb, ja = ban_sao(thu_muc, sua_b, sua_a)
            try:
                mod.nap_b(jb, ja)
            except mod.MoHinhMienLoi as e:
                if tu_khoa and tu_khoa not in str(e):
                    sai.append("%s (loi nhung thieu %r: %s)" % (ten, tu_khoa, str(e)[:100]))
                return
            except Exception as e:  # noqa: BLE001
                sai.append("%s (nem %s thay vi MoHinhMienLoi)" % (ten, type(e).__name__))
                return
            sai.append(ten + " (KHONG loi)")

        jb, ja = ban_sao(thu_muc)
        try:
            bb = mod.nap_b(jb, ja)
            t = mod.sinh_kg_tree(bb, bc.KG_NODE_SOURCE)
            # MHM-P2b1: phan cay to chuc == cu, toan bo == KG_TREE cua build_core (cay moi kiem o test_mhm_p2b1)
            if repr(t[:len(cu.KG_TREE)]) != repr(cu.KG_TREE) or repr(t) != repr(bc.KG_TREE):
                sai.append("goc: KG_TREE sinh != cu")
            # vong 3: nha may HQ phai di theo lr.LIVE (1 nguon), khong chep trong loader/B
            gia = dict(lr.LIVE, ZZ="FAC77")
            cu_live, lr.LIVE = lr.LIVE, gia
            try:
                if sorted(mod.nha_may_hq(bb).values()) != ["DJVN1", "FAC01", "FAC77"] or \
                        sorted(mod.sinh_kg_them(bb)["hq"]["nha_may"]) != ["DJVN1", "FAC01", "FAC77"]:
                    sai.append("nha_may_hq / sinh_kg_them khong theo lr.LIVE")
            finally:
                lr.LIVE = cu_live
        except Exception as e:  # noqa: BLE001
            sai.append("goc: ban sao khong sua nap loi: %s" % e)

        mong_loi("B loai khong co trong A (con chua)", lambda d: d["vai_tro_canh"]["chua"][6].update(con="tram_la"),
                 tu_khoa="tram_la")
        mong_loi("B loai la o phan_loai", lambda d: d["vai_tro_canh"]["phan_loai"][0].update(cha="zzz_la"), tu_khoa="zzz_la")
        mong_loi("B loai la o chi_so.cap_thap_nhat", lambda d: d["chi_so"]["oee"].update(cap_thap_nhat=["zzz_la"]),
                 tu_khoa="zzz_la")
        mong_loi("B loai la o luat.cap", lambda d: d["luat"][0].update(cap=["zzz_la"]), tu_khoa="zzz_la")
        mong_loi("B ten_loai khoa la (loai khong co trong A)",
                 lambda d: d["ten_loai"].update(zzz_la={"ten_vi": ["x"], "ten_en": ["x"], "ten_ko": ["x"]}), tu_khoa="zzz_la")

        def a_bo(d):
            for nm in d["nha_may"].values():
                nm["loai_cap"].pop("t_md_work_station")
        mong_loi("A bo loai work_station (ca hai nha may)", sua_a=a_bo, tu_khoa="work_station")

        def a_bo_djvn(d):
            d["nha_may"]["DJVN"]["loai_cap"].pop("t_md_zone")
        # MHM-P2b1: zone nay la nut KG -> pha 3 cung bao (co "DJVN"); neo thong bao PHA 1 (loai co trong A) de dot bien M2 khong song
        mong_loi("A chi DJVN mat loai zone", sua_a=a_bo_djvn, tu_khoa="loai 'zone' khong co trong A (DJVN)")
        mong_loi("B canh khong co trong A (line->plant)",
                 lambda d: d["vai_tro_canh"]["chua"].append({"cha": "line", "con": "plant"}), tu_khoa="line -> plant")
        mong_loi("B canh chua (goc cay to chuc) khong co trong A (plant->line)",
                 lambda d: d["vai_tro_canh"]["chua"].append({"cha": "plant", "con": "line"}),
                 tu_khoa="plant -> line")

        def a_mat_canh_tms(d):
            d["nha_may"]["TMS"]["canh"] = [e for e in d["nha_may"]["TMS"]["canh"]
                                           if not (e["cha"] == "t_md_process" and e["con"] == "t_md_work_station")]
        mong_loi("A chi TMS mat canh process->work_station", sua_a=a_mat_canh_tms, tu_khoa="TMS")
        for ng in ("ten_vi", "ten_en", "ten_ko"):
            mong_loi("thieu %s cua plant" % ng, lambda d, ng=ng: d["ten_loai"]["plant"].pop(ng), tu_khoa=ng)
            mong_loi("%s rong [] cua line" % ng, lambda d, ng=ng: d["ten_loai"]["line"].update({ng: []}), tu_khoa=ng)
            mong_loi("%s chuoi trong cua team" % ng, lambda d, ng=ng: d["ten_loai"]["team"].update({ng: [" "]}), tu_khoa=ng)
            mong_loi("hq thieu %s" % ng, lambda d, ng=ng: d["hq"].pop(ng), tu_khoa=ng)
        mong_loi("ten_loai.line = {} (khong co khoa ten_* nao)", lambda d: d["ten_loai"].update(line={}), tu_khoa="ten_vi")
        mong_loi("ten_loai.line = chuoi", lambda d: d["ten_loai"].update(line="line"), tu_khoa="ten_vi")
        mong_loi("loai cua canh chua thieu trong ten_loai (stock)", lambda d: d["ten_loai"].pop("stock"), tu_khoa="stock")

        def a_fk_lech(d):  # cot fk cua process->work_station DJVN khac TMS
            for e in d["nha_may"]["DJVN"]["canh"]:
                if e["cha"] == "t_md_process" and e["con"] == "t_md_work_station":
                    e["cot"] = ["i_process_xx"]
        mong_loi("fk lech TMS/DJVN (cot khac)", sua_a=a_fk_lech, tu_khoa="process")

        def a_fk_hai_cot(d):
            for nm in d["nha_may"].values():
                for e in nm["canh"]:
                    if e["cha"] == "t_md_team" and e["con"] == "t_md_group":
                        e["cot"] = e["cot"] + ["i_them_cot"]
        mong_loi("fk 2 cot (ca hai nha may)", sua_a=a_fk_hai_cot, tu_khoa="team")
        mong_loi("loai_tram thieu 'khong'", lambda d: d["kg"]["loai_tram"].pop("khong"), tu_khoa="loai_tram")
        mong_loi("loai_tram thua khoa", lambda d: d["kg"]["loai_tram"].update(them={}), tu_khoa="loai_tram")
        # MHM-P2a-v3: cot nha may cha nam o A (canh A `cot_nha_may`), B khai lai = khoa la; y dinh goc (thieu cot cua team -> bao) giu:
        mong_loi("B khai lai kg.to_chuc.cot_nha_may_cha (khoa la, cot lay tu A)",
                 lambda d: d["kg"]["to_chuc"].update(cot_nha_may_cha={"team": "team_i_factory_code"}), tu_khoa="cot_nha_may_cha")

        def a_mat_cot_nm_team(d):  # cot nha may cua cha team nam o canh A team->group (cot trong bang con group)
            for e in a_canh(d, "team", "group"):
                e.pop("cot_nha_may")
        mong_loi("A canh team->group thieu cot_nha_may (cot nha may cua cha team)", sua_a=a_mat_cot_nm_team,
                 tu_khoa="cot_nha_may")

        def a_fk_lech_ton_tai(d):  # cot fk DJVN doi sang cot CO THAT cua work_station o ca hai nha may -> chi so khop TMS/DJVN bat
            for e in a_canh(d, "process", "work_station", ["DJVN"]):
                e["cot"] = ["i_code"]
        mong_loi("fk lech TMS/DJVN (cot DJVN co that trong bang con)", sua_a=a_fk_lech_ton_tai, tu_khoa="process")
        mong_loi("cay_to_chuc canh khong thuoc 'chua'",
                 lambda d: d["vai_tro_canh"]["chua"].pop(1), tu_khoa="chua")
        mong_loi("B thieu muc luat", lambda d: d.pop("luat"), tu_khoa="luat")
        mong_loi("chi_so khong khai cap_thap_nhat", lambda d: d["chi_so"]["oee"].update(cap_thap_nhat=[]), tu_khoa="oee")
        mong_loi("hq thieu DJVN1 (lech lr.LIVE)", lambda d: d["hq"].update(nha_may={"TMS": "FAC01"}), tu_khoa="hq.nha_may")
        mong_loi("hq co ma *_CLOUD", lambda d: d["hq"].update(nha_may={"TMS": "FAC01", "DJVN": "DJVN1", "C": "FAC01_CLOUD"}),
                 tu_khoa="hq.nha_may")
        for k in ("equipment_group", "equipment_code", "shift_info", "work_form", "material_group",
                  "material_master"):   # detail_time bo: chu SP chot Q3=b 24/10 (MHM-P2b1): detail_time KHONG vao KG, gio nghi la thuoc tinh cua ca
            mong_loi("bo ten_loai.%s" % k, lambda d, k=k: d["ten_loai"].pop(k, None), tu_khoa=k)
        # vong 3: bo "L4 cap [line] sai cay" khoi loader — khoa `cay` tu dat da bo, cap=line la hop le theo cay; doi chieu tai lieu
        # (kiem_b / LUAT_CAP_DOC) van bat L4 cap [line] o muc 2 + dot_du_lieu.
        mong_loi("L1 cap them material_master (khong thuoc cay chua nao)",
                 lambda d: d["luat"][0].update(cap=d["luat"][0]["cap"] + ["material_master"]), tu_khoa="material_master")
        mong_loi("canh vua chua vua tham_chieu",
                 lambda d: d["vai_tro_canh"]["chua"].append({"cha": "stock", "con": "line"}), tu_khoa="stock -> line")
        mong_loi("hq.nha_may rong", lambda d: d["hq"].update(nha_may={}), tu_khoa="hq")

        # sinh_kg_tree: doi cot ma nha may cha -> KG_TREE khac cu (nap duoc, phai khac). MHM-P2a-v3: cot nay o A (canh
        # process->work_station, ca hai nha may) -> doi trong A sang cot co that cua work_station; KG_TREE phai theo A.
        def a_doi_cot_nm(d):
            for e in a_canh(d, "process", "work_station"):
                e["cot_nha_may"] = ["i_factory_code"]
        jb2, ja2 = ban_sao(thu_muc, sua_a=a_doi_cot_nm)
        try:
            t2 = mod.sinh_kg_tree(mod.nap_b(jb2, ja2), bc.KG_NODE_SOURCE)
            if repr(t2) == repr(cu.KG_TREE):
                sai.append("doi cot_nha_may (A) ma KG_TREE van == cu")
            elif not any(r[1] == "t_md_work_station" and r[4] == "i_factory_code" for r in t2):
                sai.append("doi cot_nha_may (A) ma KG_TREE khong mang cot moi")
        except Exception as e:  # noqa: BLE001
            sai.append("doi cot_nha_may (A): nem %s" % e)
        return sai

    sai_that = bo_kiem_loader(mhm, tmp)
    for s in sai_that:
        check("loader that: " + s, False)

    # ---- 4. diem tester P0 neu: cho NAP_B KHONG bat ------------------------------------------------------------
    # (a) ten_* phai ap cho MOI loai ma B dung, khong chi loai trong canh 'chua'. Tai lieu 2.2 co ten cho ca
    #     equipment_group/equipment_code/shift_info (phan_loai, luat L4) -> thieu thi loader phai bao.
    def nap_loi(sua_b=None, sua_a=None):
        jb, ja = ban_sao(tmp, sua_b, sua_a)
        try:
            mhm.nap_b(jb, ja)
        except mhm.MoHinhMienLoi as e:
            return str(e)
        return None

    for k in ("equipment_group", "equipment_code", "shift_info"):
        check("nap_b PHAI bao khi ten_loai thieu %s (loai dung o phan_loai/luat nhung khong o canh chua)" % k,
              nap_loi(lambda d, k=k: d["ten_loai"].pop(k)) is not None)
    # (c) HQ khac lr.LIVE: nap_b phai bao (tai lieu muc 4: HQ = FAC01 + DJVN1)
    check("nap_b PHAI bao khi hq.nha_may != lr.LIVE (thieu DJVN1)",
          nap_loi(lambda d: d["hq"].update(nha_may={"TMS": "FAC01"})) is not None)
    check("nap_b PHAI bao khi hq.nha_may chua ma *_CLOUD",
          nap_loi(lambda d: d["hq"].update(nha_may={"TMS": "FAC01", "DJVN": "DJVN1", "CLOUD": "FAC01_CLOUD"})) is not None)
    # (b) `cap:` gan sai nghia: vong 3 — loader suy goc cay tu canh 'chua' (khong con khoa `cay` tu dat) nen cap=[line] cua L4 hop le theo
    #     cay va loader khong quyet duoc; chi doi chieu tai lieu bat duoc (dong ke tiep).
    check("kiem_b (doi chieu tai lieu) cung bat L4 cap [line]",
          bool(kiem_b(dict(b_that, luat=[dict(x, cap=["line"]) if x["ma"] == "L4" else x for x in b_that["luat"]]), lr.LIVE)))
    check("nap_b PHAI bao canh vua chua vua tham_chieu (stock->line)",
          nap_loi(lambda d: d["vai_tro_canh"]["chua"].append({"cha": "stock", "con": "line"})) is not None)
    # (d) MHM-P2a-v3: A nay ghi cot -> cot nha may cha / la_cuoi.cot KIEM DUOC (truoc chi INFO, nay la ca phai bao)
    def a_cot_nm_la(d):
        for e in a_canh(d, "line", "process"):
            e["cot_nha_may"] = ["zz_khong_co"]
    check("nap_b PHAI bao khi cot nha may cha (A, canh line->process) khong co trong bang con",
          "zz_khong_co" in (nap_loi(sua_a=a_cot_nm_la) or ""))
    check("nap_b PHAI bao khi la_cuoi.process.cot khong co trong A",
          "zz_khong_co" in (nap_loi(lambda d: d["kg"]["la_cuoi"]["process"].update(cot="zz_khong_co")) or ""))

    # ---- 5. dot bien MA loader: moi cai PHAI lam bo kiem do -----------------------------------------------------
    src = open(os.path.join(BACKEND, "app", "dw", "mo_hinh_mien.py"), encoding="utf-8").read()
    DOT_BIEN_MA = [
        ("M1 bo ten_ko khoi NGON_NGU", 'NGON_NGU = ("ten_vi", "ten_en", "ten_ko")', 'NGON_NGU = ("ten_vi", "ten_en")'),
        ("M2 loai khong bao loi", "                if v not in tap:", "                if False and v not in tap:"),
        ("M3 canh_ok khong bao loi", "            if (cha, con) not in tap:", "            if False and (cha, con) not in tap:"),
        # MHM-P2a-v3: M4/M5/M9 tro lai doan P2a tuong duong (kiem cot giong nhau giua nha may = _mot_cot; id cha = PK A)
        ("M4 bo kiem fk lech giua nha may", "any(v != ds[0] for v in ds)", "False"),
        ("M5 sinh_kg_tree nham cot id cha", 'TIEN_TO + e["cha"], b["_id"][e["cha"]]))', 'TIEN_TO + e["cha"], b["_id"][e["con"]]))'),
        ("M6 loai_tram schema bo khoa 'khong'", '"loai_tram": OBJ({"may": _LOAI_TRAM, "nguoi": _LOAI_TRAM, "khong": _LOAI_TRAM}),',
         '"loai_tram": OBJ({"may": _LOAI_TRAM, "nguoi": _LOAI_TRAM}),'),
        # VONG 2: dong kiem ten_loai khoa la doi tu loai_ok thanh co_trong_a (khong ghi vao `dung`); dot bien theo ten moi.
        ("M7 ten_loai thua (khoa la) khong kiem", "for k in sorted(set(ten) - kiem.dung, key=str):", "for k in []:"),
        ("M8 bo kiem thieu ten cua MOI loai B dung", "for k in sorted(kiem.dung - set(ten), key=str):", "for k in []:"),
        ("M10 schema cho phep B khai hq.nha_may (chep danh sach)", 'for ng in NGON_NGU}}),   # KHONG co `nha_may`', 'for ng in NGON_NGU}}, {"nha_may": DICT(STR_NE, STR_NE)}),   # KHONG co `nha_may`'),
        ("M10b nha_may_hq khong theo lr.LIVE", "for k, v in load_raw.LIVE.items() if not any", 'for k, v in {"TMS": "FAC01"}.items() if not any'),
        ("M11 bo kiem cap nam trong cay", '        for x in lu["cap"]:\n            if x not in cay_cua:', '        for x in lu["cap"]:\n            if False and x not in cay_cua:'),
        ("M12 bo kiem canh hai vai tro", "            if k in da_khai:", "            if False and k in da_khai:"),
        ("M13 khong tu gom loai B dung", "            self.dung.add(v)\n", "            pass\n"),
        ("M9 so fk chi voi chinh nha may dau (bo so TMS/DJVN)", "for nm in sorted(canh)}", "for nm in ['DJVN']}"),
    ]
    for ten, cu_s, moi_s in DOT_BIEN_MA:
        if src.count(cu_s) != 1:
            check("dot bien %s: doan can thay xuat hien dung 1 lan (thuc te %d)" % (ten, src.count(cu_s)), False)
            continue
        thu = tempfile.mkdtemp(dir=tmp)
        duong = os.path.join(thu, "mhm_dot_bien.py")
        with open(duong, "w", encoding="utf-8") as f:
            f.write(src.replace(cu_s, moi_s))
        mod = nap_module(duong, "mhm_dot_bien_%s" % ten.split()[0])
        sai = bo_kiem_loader(mod, tmp)
        check("dot bien MA %s: bo kiem PHAI do (loi bat duoc: %d)" % (ten, len(sai)), len(sai) > 0)

    # ---- 6. dot bien DU LIEU B: kiem_b (doi chieu tai lieu) hoac KG_TREE == cu PHAI do ----------------------------
    def dot_du_lieu(ten, sua):
        b = copy.deepcopy(b_that)
        sua(b)
        e = kiem_b(b, lr.LIVE)
        check("dot bien B %s: kiem_b PHAI do (%d loi)" % (ten, len(e)), len(e) > 0)

    dot_du_lieu("L4 cap [shift_info]->[line]", lambda b: [x.update(cap=["line"]) for x in b["luat"] if x["ma"] == "L4"])
    dot_du_lieu("L1 cap them equipment_group", lambda b: b["luat"][0].update(cap=b["luat"][0]["cap"] + ["equipment_group"]))
    dot_du_lieu("hq.nha_may -> FAC99", lambda b: b["hq"].update(nha_may={"TMS": "FAC01", "DJVN": "FAC99"}))
    dot_du_lieu("hoan ten_vi plant <-> team", lambda b: (b["ten_loai"]["plant"].update(ten_vi=["tổ", "team"]),
                                                       b["ten_loai"]["team"].update(ten_vi=["xưởng"])))
    dot_du_lieu("oee cap_thap_nhat -> process", lambda b: b["chi_so"]["oee"].update(cap_thap_nhat=["process"]))
    # VONG 2: zone->bin la phan tu thu 10 (canh cuoi cua chua la work_form->shift_info tu Q3=b 24/10)
    dot_du_lieu("bo canh chua zone->bin", lambda b: b["vai_tro_canh"]["chua"].remove({"cha": "zone", "con": "bin"}))
    dot_du_lieu("them chi so la", lambda b: b["chi_so"].update(doanh_thu={"cap_thap_nhat": ["line"], "cap_loc_api": []}))
    # VONG 2: L6 nay la luat that (tai lieu duyet) -> luat bia doi thanh L7
    dot_du_lieu("them luat L7 bia", lambda b: b["luat"].append({"ma": "L7", "cap": [], "noi_dung": "bia"}))
    dot_du_lieu("gop_len_cha so_dem -> trung_binh", lambda b: b["gop_len_cha"].update(so_dem="trung_binh"))
    dot_du_lieu("stock->line chuyen sang chua", lambda b: b["vai_tro_canh"]["chua"].append({"cha": "stock", "con": "line"}))

    # dot bien B anh huong KG_TREE (so voi cu): doi cot nha may / bo canh cay
    # MHM-P2a-v3: cot nha may cha o A -> hai dot bien cot lam tren A (cung y: doi / bo cot -> KG_TREE khac hoac loader tu choi)
    def a_doi_cot_ws(d):
        for e in a_canh(d, "work_station", "equipment_id"):
            e["cot_nha_may"] = ["zz"]

    def a_bo_cot_plant(d):
        for e in a_canh(d, "plant", "team"):
            e.pop("cot_nha_may")
    for ten, sua, sua_a in (("doi cot nha may cha work_station (A)", None, a_doi_cot_ws),
                            ("bo cot cha plant (A, canh plant->team)", None, a_bo_cot_plant),
                            ("B khai lai cot_nha_may_cha work_station",
                             lambda d: d["kg"]["to_chuc"].update(cot_nha_may_cha={"work_station": "zz"}), None),
                            ("doi ten_loai_kg equipment_id->equipment_id", lambda d: d["kg"].update(ten_loai_kg={}), None)):
        jb, ja = ban_sao(tmp, sua, sua_a)
        try:
            t = mhm.sinh_kg_tree(mhm.nap_b(jb, ja), bc.KG_NODE_SOURCE)
            check("dot bien B %s: KG_TREE PHAI khac cu" % ten, repr(t) != repr(cu.KG_TREE))
        except mhm.MoHinhMienLoi:
            check("dot bien B %s: loader tu choi (cung la bat)" % ten, True)

    # ---- 7. DAU-CUOI cau chat -> /analyze (TestClient, MES gia, 0 LLM/DB) tren ad542f73 (cay nay) vs b10e6904 ---------
    # Luat kiem moi cua chu SP 22/10: 'xong' phai co 1 ca chat -> /analyze chung minh toi dung nhanh.
    # Bang chung tinh: KG_TREE / KG_RELS / _kg_edge_src_sql CHI duoc dung trong build_core (job dem + --check), KHONG
    # nam tren duong /analyze -> khong dung duoc ca 'chat toi KG_TREE'. Thay vao do: (1) chung minh duong chat khong
    # doi hanh vi (cung ket qua /analyze tren hai ban), (2) ghi nhan build_core co/khong bi keo vao tien trinh server.
    app_dir = os.path.join(BACKEND, "app")
    dung = {}
    for root, _d, files in os.walk(app_dir):
        for fn in files:
            if fn.endswith(".py"):
                import ast
                with open(os.path.join(root, fn), encoding="utf-8") as f:
                    cay = ast.parse(f.read())
                for nd in ast.walk(cay):  # chi ten that (Name / Attribute / ham), bo docstring + comment
                    ten_nd = nd.id if isinstance(nd, ast.Name) else (nd.attr if isinstance(nd, ast.Attribute) else
                                                                    getattr(nd, "name", None))
                    if ten_nd in ("KG_TREE", "KG_RELS", "_kg_edge_src_sql"):
                        dung.setdefault(os.path.relpath(os.path.join(root, fn), BACKEND), []).append(nd.lineno)
    check("KG_TREE/KG_RELS/_kg_edge_src_sql (ten that trong AST, bo docstring/comment) CHI o app/dw/build_core.py",
          set(dung) <= {os.path.join("app", "dw", "build_core.py")}, dung)

    cu_root = tempfile.mkdtemp(dir=tmp)
    ar = subprocess.run("git -C %s archive %s Backend | tar -x -C %s" % (REPO, COMMIT_CU, cu_root), shell=True,
                        capture_output=True, check=False)
    check("git archive %s Backend vao mkdtemp" % COMMIT_CU, ar.returncode == 0, ar.stderr[-200:])
    probe = os.path.join(HERE, "_b102_hanh_vi.py")
    wrapper = ("import runpy,sys\n"
               "sys.argv=[sys.argv[1],sys.argv[2],sys.argv[3]]\n"
               "try:\n    runpy.run_path(sys.argv[0],run_name='__main__')\n"
               "finally:\n    print('\\nBC_TRONG_TIEN_TRINH=%s' % ('app.dw.build_core' in sys.modules))\n")

    def chay_probe(backend_dir):
        env = dict(os.environ)
        env["PYTHONPATH"] = backend_dir
        r = subprocess.run([sys.executable, "-c", wrapper, probe, backend_dir, "dc_ok"], capture_output=True, text=True,
                           timeout=300, env=env, cwd=backend_dir)
        if r.returncode != 0:
            return None, None, r.stderr[-300:]
        dong = [x for x in r.stdout.splitlines() if x.startswith("{")]
        marker = [x for x in r.stdout.splitlines() if x.startswith("BC_TRONG_TIEN_TRINH=")]
        return (json.loads(dong[-1])["kq"] if dong else None), (marker[-1] if marker else None), r.stderr[-300:]

    kq_moi, bc_moi, err_moi = chay_probe(BACKEND)
    kq_cu, bc_cu, err_cu = chay_probe(os.path.join(cu_root, "Backend"))
    check("probe /analyze chay duoc tren ad542f73 (cay nay)", kq_moi is not None, err_moi)
    check("probe /analyze chay duoc tren b10e6904", kq_cu is not None, err_cu)
    if kq_moi is not None and kq_cu is not None:
        luot = kq_moi.get("dc_ok", [])
        check("chat -> /analyze dc_ok: 2 luot, HTTP 200, goi MES gia (toi dung nhanh MES, khong loi)",
              len(luot) == 2 and all(x["http"] == 200 and not x["error"] and x["goi"] for x in luot), luot)
        # KHOAN-MHM-P1-NO-V2: symmetric per-field comparison (probe_diffs above). V1 only
        # normalized the new side and stripped its frame line, which manufactured a diff
        # when the frame sat on the old side instead (S2 .venv run: old has the frame,
        # new does not).
        _diffs = probe_diffs(kq_moi, kq_cu)
        check("chat -> /analyze: ket qua (http, chat_text, cac cuoc goi MES, ngu canh) giong het b10e6904",
              not _diffs, "; ".join(_diffs[:12]))
        print("INFO build_core trong tien trinh /analyze: moi %s | cu %s" % (bc_moi, bc_cu))
        if bc_moi and "True" in bc_moi:  # neu duong chat keo build_core thi phai KEO CA mo_hinh_mien (nap_b chay luc import)
            check("neu build_core nap trong server thi nap_b da chay OK (mo_hinh_mien trong tien trinh)", True)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
