# -*- coding: utf-8 -*-
"""E138-R1 V4 — (1) extract_and_save_context chi ghi factory_code khi phieu co span nha may;
(2) _factory_from_llm chuyen ve scope_filters.factory_from_llm, tool_selector chi goi;
(3) cau noi tiep chi doi ky khong bi gan tien to 'Chay lai cau truoc'.

Test E2E: TestClient /analyze nhieu luot cung phien (probe tests/_b102b_v4_probe.py, MES gia,
Planner + ContextManager that) + unit truc tiep cac ham doi. Dot bien phai bi bat
(ban sao trong mkdtemp, chay lai probe hoac unit tuy luat).

Chay: python tests/test_e138r1v4.py (tu Backend).
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
PROBE = os.path.join(HERE, "_b102b_v4_probe.py")
fails = total = 0


def check(name, cond, extra=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, ("| %s" % (extra,) if extra is not None else ""))


def chay_probe(backend, chon):
    r = subprocess.run([sys.executable, PROBE, backend, ",".join(chon)], cwd=backend, capture_output=True,
                       text=True, timeout=1500)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])["kq"]
    except Exception:  # noqa: BLE001
        print("GHI CHU probe %s loi: %s" % (backend, (r.stderr or "")[-1500:]))
        return {}


NAY = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
HQ = (NAY - timedelta(days=1)).isoformat()
HK = (NAY - timedelta(days=2)).isoformat()
T9 = "2026-09-01"
CHUOI = ["v4_ao_ctx_vi", "v4_askback_period_vi", "v4_period_change_vi"]


def L(kq, ten, i):
    try:
        return kq[ten][i]
    except Exception:  # noqa: BLE001
        return {}


def hosts(l):
    return sorted({g[0] for g in l.get("goi") or []})


def tu(l):
    return sorted({g[2] for g in l.get("goi") or [] if g[2]})


def ctx(l):
    return l.get("ctx") or {}


def kiem(kq, p=""):
    r = {}

    def c(ten, chuoi, cond, extra=None):
        check(p + ten, cond, extra)
        r.setdefault(chuoi, []).append(bool(cond))
    # (1) Nha may ao: phieu ghi FAC01 nhung khong span, khong neu trong cau, phien khong biet.
    h = "v4_ao_ctx_vi"
    c("V1 luot 1 hoi lai, chua goi MES", h, L(kq, h, 0).get("goi") == [])
    c("V1 (1) luot 1 khong ghi factory_code vao ngu canh", h,
      ctx(L(kq, h, 0)).get("factory_code") in (None, ""), ctx(L(kq, h, 0)))
    c("V1 luot 1 van ghi ky thang 9", h, ctx(L(kq, h, 0)).get("last_time_from") == T9, ctx(L(kq, h, 0)))
    # (1) Chuoi hoi lai: hoi nha may -> nguoi dung chi noi ky -> van hoi nha may, khong chay bang nha may doan.
    h = "v4_askback_period_vi"
    c("V2 luot 1 hoi lai, chua goi MES", h, L(kq, h, 0).get("goi") == [])
    c("V2 luot 2 chi noi ky van hoi lai, chua goi MES", h, L(kq, h, 1).get("goi") == [])
    c("V2 (1) luot 2 khong ghi factory_code", h,
      ctx(L(kq, h, 1)).get("factory_code") in (None, ""), ctx(L(kq, h, 1)))
    c("V2 luot 2 ghi ky hom qua", h, ctx(L(kq, h, 1)).get("last_time_from") == HQ, ctx(L(kq, h, 1)))
    # (3) Phien TMS: hom qua -> hom kia: chi ky doi, khong phai thu lai.
    h = "v4_period_change_vi"
    c("V3 luot 1 chay TMS hom qua", h, hosts(L(kq, h, 0)) == ["TMS"] and tu(L(kq, h, 0)) == [HQ],
      L(kq, h, 0).get("goi"))
    c("V3 (3) luot 2 chay TMS hom kia", h, hosts(L(kq, h, 1)) == ["TMS"] and tu(L(kq, h, 1)) == [HK],
      L(kq, h, 1).get("goi"))
    c("V3 (3) luot 2 khong tien to 'Chay lai cau truoc'", h,
      "Chạy lại câu trước" not in (L(kq, h, 1).get("chat_text") or ""), (L(kq, h, 1).get("chat_text") or "")[:200])
    c("V3 luot 2 ghi ky hom kia vao ngu canh", h, ctx(L(kq, h, 1)).get("last_time_from") == HK,
      ctx(L(kq, h, 1)))
    return r


def kiem_unit():
    """Unit truc tiep cac ham doi (khong qua probe): import cham nen goi khi can."""
    sys.path.insert(0, BACKEND)
    import asyncio
    from app.planner import context_manager as cm_mod
    from app.planner import rerun as rerun_mod
    from app.planner import scope_filters as sf_mod
    from app.planner import tool_selector as ts_mod

    # (2) Ham luat nha may chung + wrapper uy quyen. Ten nha may (TMS/DJVN) giai qua thuc_the ra ma API
    # da cau hinh (FAC01/DJVN1); ma da cau hinh giu nguyen nhu viet.
    check("U2 scope_filters.factory_from_llm('TMS')", sf_mod.factory_from_llm("TMS") == ("FAC01", False),
          sf_mod.factory_from_llm("TMS"))
    check("U2 scope_filters.factory_from_llm('DJVN')", sf_mod.factory_from_llm("DJVN") == ("DJVN1", False),
          sf_mod.factory_from_llm("DJVN"))
    check("U2 scope_filters.factory_from_llm('FAC01')", sf_mod.factory_from_llm("FAC01") == ("FAC01", False))
    check("U2 scope_filters.factory_from_llm('DJVN1')", sf_mod.factory_from_llm("DJVN1") == ("DJVN1", False))
    check("U2 scope_filters.factory_from_llm('')", sf_mod.factory_from_llm("") == ("", False))
    check("U2 scope_filters.factory_from_llm('XYZ-KHONG-CO') unknown",
          sf_mod.factory_from_llm("XYZ-KHONG-CO") == ("", True), sf_mod.factory_from_llm("XYZ-KHONG-CO"))
    check("U2 scope_filters.factory_from_llm('TMS+DJVN')",
          sf_mod.factory_from_llm("TMS+DJVN") == ("FAC01+DJVN1", False), sf_mod.factory_from_llm("TMS+DJVN"))
    check("U2 tool_selector._factory_from_llm('TMS') delegates",
          ts_mod._factory_from_llm("TMS") == ("FAC01", False), ts_mod._factory_from_llm("TMS"))

    # (3) plan_changes_parameter: chi chech lech duong moi chan note.
    _saved = {"last_time_from": HQ, "last_time_to": HQ, "factory_code": "TMS", "last_group_by": ["line"]}
    check("U3 doi ky -> True", rerun_mod.plan_changes_parameter(
        {"khung": {"thoi_gian": {"from": HK, "to": HK}}, "args": {}}, _saved) is True)
    check("U3 cung ky -> False", rerun_mod.plan_changes_parameter(
        {"khung": {"thoi_gian": {"from": HQ, "to": HQ}}, "args": {}}, _saved) is False)
    check("U3 khong co ky cu -> False (bo sung giu note)", rerun_mod.plan_changes_parameter(
        {"khung": {"thoi_gian": {"from": HK, "to": HK}}, "args": {}}, {}) is False)
    # Doi nha may / nhom mot minh KHONG chan note (bo sung chay lai cau truoc duoi nha may moi, E138-R1 B3).
    check("U3 doi nha may -> False (bo sung giu note)", rerun_mod.plan_changes_parameter(
        {"args": {"factory": "DJVN"}}, _saved) is False)
    check("U3 cung nha may -> False", rerun_mod.plan_changes_parameter(
        {"args": {"factory": "TMS"}}, _saved) is False)
    check("U3 doi nhom -> False (giu note)", rerun_mod.plan_changes_parameter(
        {"args": {"group_by": ["model"]}}, _saved) is False)
    check("U3 cung nhom -> False", rerun_mod.plan_changes_parameter(
        {"args": {"group_by": ["line"]}}, _saved) is False)

    # (1) extract_and_save_context truc tiep: cache gia + ghi updates, khong DB.
    class _CacheGia:
        def __init__(self):
            self.marks = []

        async def get_session_context(self, sid):
            return {}

        async def set_session_context(self, sid, data):
            return None

        async def get_data_topic(self, sid):
            return None

        async def set_data_topic(self, sid, data):
            return None

        async def danh_dau_chua_co_so(self, sid, mark):
            self.marks.append((sid, dict(mark)))

    class _CtxGhi(cm_mod.ContextManager):
        def __init__(self):
            super().__init__()
            self.ghi = {}

        async def update_context(self, sid, updates):
            self.ghi.setdefault(sid, {}).update(dict(updates))

    def _u(sem, exe):
        async def _goi():
            ghi = _CtxGhi()
            old = cm_mod.cache
            cm_mod.cache = _CacheGia()
            try:
                await ghi.extract_and_save_context("v4-unit", sem, exe)
                return dict(ghi.ghi.get("v4-unit") or {})
            finally:
                cm_mod.cache = old
        return asyncio.run(_goi())

    _trace = {"entity": "truy_vet", "filters": {"factoryCode": "TMS", "from": HK, "to": HK}}
    _r = _u({}, _trace)
    check("U1 truy_vet khong span khong ghi factory_code", "factory_code" not in _r, _r)
    _scan = {"entity": "scan_count", "filters": {"factoryCode": "TMS", "from": HK, "to": HK}}
    _r = _u({}, _scan)
    check("U1 scan khong span khong ghi factory_code", "factory_code" not in _r, _r)
    _kho = {"entity": "warehouse", "filters": {"factoryCode": "TMS", "from": HK, "to": HK}}
    _r = _u({}, _kho)
    check("U1 kho khong span khong ghi factory_code", "factory_code" not in _r, _r)
    _params = {"entity": "production", "params": {"factoryCode": "TMS"}, "filters": {}}
    _r = _u({}, _params)
    check("U1 params fallback khong span khong ghi factory_code", "factory_code" not in _r, _r)
    _span = {"khung": {"nha_may_nguyen_van": "TMS"}}
    _r = _u(_span, {"entity": "production", "filters": {"factoryCode": "TMS", "from": HK, "to": HK}})
    check("U1 co span ghi factory_code (filters)", _r.get("factory_code") == "TMS", _r)
    _r = _u(_span, {"entity": "production", "params": {"factoryCode": "DJVN"}, "filters": {}})
    check("U1 co span ghi factory_code (params)", _r.get("factory_code") == "DJVN", _r)
    _r = _u({"khung": {"nha_may_nguyen_van": ["TMS"]}},
            {"entity": "production", "filters": {"factoryCode": "TMS", "from": HK, "to": HK}})
    check("U1 span dang list ghi factory_code", _r.get("factory_code") == "TMS", _r)


if os.environ.get("V4_ONLY_UNITS"):
    kiem_unit()
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)


kq_moi = chay_probe(BACKEND, CHUOI)
check("probe cay hien tai chay duoc", bool(kq_moi))
kiem(kq_moi)
kiem_unit()

# ---------------------------------------------------------------- dot bien (ban sao trong mkdtemp)
SF, CM, TS, APP = ("app/planner/scope_filters.py", "app/planner/context_manager.py",
                   "app/planner/tool_selector.py", "app/app.py")
DOT_BIEN_PROBE = {
    # M1: bo cong span trong extract -> luot hoi lai ao ghi factory_code (V1 (1) do).
    "cong span (1)": ([(CM, "if _la_du_lieu and _has_span and filters.get(\"factoryCode\"):",
                        "if _la_du_lieu and filters.get(\"factoryCode\"):")
                       , (CM, "if _la_du_lieu and _has_span and _params.get(\"factoryCode\"):",
                         "if _la_du_lieu and _params.get(\"factoryCode\"):")],
                      ["v4_ao_ctx_vi"]),
    # M3: bo chan doi tham so o app -> luot doi ky lai bi gan note (V3 (3) do).
    "bo chan doi tham so (3)": ([(APP, "((_ticket_refers and not _rerun_note_mod.plan_changes_parameter(tool_plan, saved_ctx or {})) or _rerun_note_mod.is_rerun(user_input))",
                                  "(_ticket_refers or _rerun_note_mod.is_rerun(user_input))")],
                                 ["v4_period_change_vi"]),
}
DOT_BIEN_UNITS = {
    # M2a: ham luat chung tra sai ma da cau hinh -> unit (2) do.
    "ham luat nha may chung tra sai (2)": [(SF, "    if is_factory_code(fac):\n        return fac, False",
                                            "    if is_factory_code(fac):\n        return \"\", True")],
    # M2b: wrapper khong uy quyen -> unit (2) do.
    "wrapper khong uy quyen (2)": [(TS, "    return factory_from_llm(raw)", "    return \"\", False")],
}


def _sao_chep_va_sua(sua):
    d = tempfile.mkdtemp(prefix="b102bv4_db_")
    ban = os.path.join(d, "Backend")
    shutil.copytree(BACKEND, ban, ignore=shutil.ignore_patterns(".env*", "__pycache__", "*.pyc"))
    ok = True
    for (fl, a, b, *n) in sua:
        pth = os.path.join(ban, fl)
        s = open(pth, encoding="utf-8").read()
        ok = ok and s.count(a) == (n[0] if n else 1)
        open(pth, "w", encoding="utf-8").write(s.replace(a, b))
    return d, ban, ok


for ten_db, (sua, chon) in DOT_BIEN_PROBE.items():
    d, ban, ok = _sao_chep_va_sua(sua)
    try:
        check("dot bien %r: chuoi goc co dung 1 lan" % ten_db, ok)
        kq_db = chay_probe(ban, chon)
        _in = sys.stdout
        sys.stdout = io.StringIO()
        f_truoc = fails
        res = kiem(kq_db, "DB ")
        sys.stdout = _in
        do = [c for c in chon if not all(res.get(c, [False]))]
        fails = f_truoc
        total -= sum(len(v) for v in res.values())
        check("dot bien %r bi bat (do %s)" % (ten_db, do), bool(do) and len(kq_db) == len(chon))
    finally:
        shutil.rmtree(d, ignore_errors=True)

for ten_db, sua in DOT_BIEN_UNITS.items():
    d, ban, ok = _sao_chep_va_sua(sua)
    try:
        check("dot bien %r: chuoi goc co dung 1 lan" % ten_db, ok)
        _env = dict(os.environ, V4_ONLY_UNITS="1")
        _r = subprocess.run([sys.executable, os.path.join(ban, "tests", "test_e138r1v4.py")],
                            cwd=ban, capture_output=True, text=True, timeout=600, env=_env)
        check("dot bien %r bi bat (unit rc=%s)" % (ten_db, _r.returncode), _r.returncode != 0,
              (_r.stdout or "")[-500:])
    finally:
        shutil.rmtree(d, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
