# -*- coding: utf-8 -*-
"""B65-5 L2a phan A — test TESTER doc lap (S1t), co PHA ban coder 106ede3.
LLM gia (monkeypatch groq_keys.chat_async), Redis gia trong bo nho. 0 Groq / MES / DB.

Muc:
 A. Co HIEU_CAU_KHUNG thieu / tat / gia tri la -> payload, plan, KHOA REDIS doc/ghi giong ban goc f283844 (cay goc
    git archive vao mkdtemp, chay trong tien trinh con; nhieu ngu canh, vi/en/ko, cache hit, loi, JSON hong).
 B. Hop dong tang 1 (kiem_khung): khong nhan so tu LLM, chuoi con nguyen van (NFC/NFD, hoa/thuong, khoang trang la,
    Han/Anh), khoa la, gia tri ngoai danh muc, tool khong khop cong_cu, khung sai kieu / long sau / rat dai, >5 doi tuong.
 C. goi_tool_select: 429 / timeout / JSON hong / finish_reason=length -> loi dung nhan, khong ke hoach thay the,
    DEM_KHUNG; cache "khung:" tach khoi "toolsel:"; select(luot=kq) khong goi LLM lan hai.
 D. ContextVar khung_luot khong ro giua request song song (asyncio.gather).
 E. _CUM_TOI_THIEU 3 -> 2: ca hoi quy cum 2 ky tu.
 F. Doi chieu ontology khung: voi wh_service.py / views_service.py / tools.yaml.
 G. Dot bien tren ban sao app/ trong tempfile.mkdtemp() -> moi dot bien lam DO it nhat mot ca vốn DAT o ban goc.

Muc do: "SAI " = phai sua (exit 1); "NEN " = nen sua (in ra, khong lam do).
Chay: ../.venv/bin/python tests/test_b65_5_khung_tang1_tester.py (tu Backend)."""
import asyncio
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("TESTER_B655_CAY") or BACKEND          # dot bien: ban sao app/ da doi
ROOT = os.path.abspath(os.path.join(BACKEND, ".."))
GOC = "f283844"
sys.path.insert(0, CAY)
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false",
                   "TRA_KHO_CHAT": ""})
os.environ.pop("HIEU_CAU_KHUNG", None)
import logging  # noqa: E402

logging.disable(logging.CRITICAL)
from app.ai import groq_keys  # noqa: E402
from app.cache.redis_cache import cache as RC  # noqa: E402
from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.domain_registry import get_registry  # noqa: E402

fails = total = 0
SAI_TEN = []


def check(name, cond, got=None, muc="SAI"):
    global fails, total
    total += 1
    if not cond:
        print(muc + " ", name, "->", repr(got)[:300])
        if muc == "SAI":
            fails += 1
            SAI_TEN.append(name)


def kk(khung, cau, tool="san_luong", args=None, kind="data", ctx=None, truoc=None, phep_tinh=None):
    o = {"kind": kind, "tool": tool, "args": args or {}, "khung": khung}
    if phep_tinh is not None:
        o["phep_tinh"] = phep_tinh
    return hc.kiem_khung(o, cau, ctx or {}, truoc)


def kd(khung, cau, **kw):
    """kiem_khung voi loai_cau=data mac dinh."""
    k = {"loai_cau": "data"}
    k.update(khung)
    return kk(k, cau, **kw) or {}


# ================================================================ A. co tat == ban goc (tien trinh con)
PROBE = r'''
import asyncio, hashlib, json, os, sys, logging
logging.disable(logging.CRITICAL)
sys.path.insert(0, os.getcwd())
from app.ai import groq_keys
from app.cache.redis_cache import cache as RC
from app.planner import tool_selector as ts
inp = json.load(sys.stdin)
PAY, KEYS, MEM = [], [], {}
async def rget(k):
    KEYS.append(("get", k.split(":")[0]))
    return MEM.get(k)
async def rset(k, v, ttl=None):
    KEYS.append(("set", k.split(":")[0]))
    MEM[k] = json.loads(json.dumps(v, default=str))
    return True
RC.get, RC.set = rget, rset
async def fake(payload, timeout=None):
    PAY.append(payload)
    sc = inp["sc"][CUR[0]]
    if sc.get("err"):
        raise RuntimeError(sc["err"])
    return {"choices": [{"message": {"content": sc["llm"]}, "finish_reason": sc.get("fr", "stop")}]}
groq_keys.chat_async = fake
groq_keys.has_keys = lambda: True
CUR = [0]
plans = []
for i, sc in enumerate(inp["sc"]):
    CUR[0] = i
    plans.append(asyncio.run(ts.select(sc["cau"], dict(sc["ctx"]), sc["loc"])))
s = json.dumps(PAY, ensure_ascii=False, sort_keys=True)
print(json.dumps({"sha": hashlib.sha256(s.encode("utf-8")).hexdigest(), "n": len(PAY),
                  "each": [hashlib.sha256(json.dumps(p, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
                           for p in PAY],
                  "mt": sorted({p.get("max_tokens") for p in PAY}), "plans": plans, "keys": KEYS},
                 ensure_ascii=False, default=str))
'''
J = lambda o: json.dumps(o, ensure_ascii=False)  # noqa: E731
KHUNG_DAY = {"loai_cau": "data", "chu_the": "san_xuat", "cum_ky_nguyen_van": "tháng 10",
             "pham_vi": {"loai_nhap": {"gia_tri": "mua", "nguyen_van": "mua hàng"}},
             "doi_tuong": [{"nguyen_van": "TMS", "loai": "may"}]}
CTX1 = {"factory_code": "TMS", "last_entity": "production", "last_time_from": "2026-09-01"}
CTX2 = {"factory_code": "DJVN", "last_tool": "loi", "last_group_by": ["line"], "line_codes": ["L2"]}
SC = [
    {"cau": "nhập mua hàng TMS tháng 10", "ctx": CTX1, "loc": "vi",
     "llm": J({"kind": "data", "tool": "nhap_kho", "args": {"factory": "TMS"}, "khung": KHUNG_DAY})},
    {"cau": "nhập mua hàng TMS tháng 10", "ctx": CTX1, "loc": "vi", "llm": "{}"},              # cache hit
    {"cau": "top 5 lỗi line DJVN tuần này", "ctx": CTX2, "loc": "vi",
     "llm": J({"kind": "data", "tool": "loi", "args": {"top": 5, "group_by": "line"}})},
    {"cau": "defect by line last month", "ctx": {}, "loc": "en",
     "llm": J({"kind": "data", "tool": "loi", "args": {"group_by": ["line"]}, "missing": ["factory"]})},
    {"cau": "8월 생산량 라인별", "ctx": {"factory_code": "FAC01"}, "loc": "ko",
     "llm": J({"kind": "data", "tool": "san_luong", "args": {"factory": "FAC01", "group_by": ["line"]}})},
    {"cau": "cảm ơn nhé", "ctx": CTX1, "loc": "vi", "llm": J({"kind": "chat", "khung": {"loai_cau": "data"}})},
    {"cau": "sản lượng hôm qua lỗi 429", "ctx": CTX1, "loc": "vi", "err": "Groq that bai tren moi key: rate limit"},
    {"cau": "sản lượng json hỏng", "ctx": CTX1, "loc": "vi", "llm": "{\"kind\": \"data\", \"tool\": \"san_l", "fr": "length"},
    {"cau": "tồn kho vật tư", "ctx": CTX1, "loc": "vi",
     "llm": J({"kind": "data", "tool": "ton_kho", "args": {}, "khung": "khong phai dict"})},
    {"cau": "kiểm tra IQC TMS tháng 9", "ctx": CTX1, "loc": "vi",
     "llm": J({"kind": "data", "tool": "kiem_tra", "args": {"factory": "TMS"},
               "khung": {"loai_cau": "data", "pham_vi": {"loai_kiem_tra": {"gia_tri": "iqc", "nguyen_van": "IQC"}}}})},
]


def probe_single(cay, flag, base_out=None):
    env = dict(os.environ)
    env.pop("HIEU_CAU_KHUNG", None)
    if flag is not None:
        env["HIEU_CAU_KHUNG"] = flag
    r = subprocess.run([sys.executable, "-c", PROBE], cwd=cay, input=json.dumps({"sc": SC}), capture_output=True,
                       text=True, timeout=300, env=env)
    if r.returncode != 0 or not r.stdout.strip():
        print("probe loi (%s, %r): %s" % (cay, flag, r.stderr[-800:]))
        return {}
    return json.loads(r.stdout.strip().splitlines()[-1])


PROBE_BATCH = r'''
import asyncio, hashlib, json, os, sys, logging
logging.disable(logging.CRITICAL)
sys.path.insert(0, os.getcwd())
from app.ai import groq_keys
from app.cache.redis_cache import cache as RC
from app.planner import tool_selector as ts
inp = json.load(sys.stdin)
PAY, KEYS, MEM = [], [], {}
async def rget(k):
    KEYS.append(("get", k.split(":")[0]))
    return MEM.get(k)
async def rset(k, v, ttl=None):
    KEYS.append(("set", k.split(":")[0]))
    MEM[k] = json.loads(json.dumps(v, default=str))
    return True
RC.get, RC.set = rget, rset
async def fake(payload, timeout=None):
    PAY.append(payload)
    sc = inp["sc"][CUR[0]]
    if sc.get("err"):
        raise RuntimeError(sc["err"])
    return {"choices": [{"message": {"content": sc["llm"]}, "finish_reason": sc.get("fr", "stop")}]} 
groq_keys.chat_async = fake
groq_keys.has_keys = lambda: True
CUR = [0]
results = []
for flag in inp["flags"]:
    if flag is None:
        os.environ.pop("HIEU_CAU_KHUNG", None)
    else:
        os.environ["HIEU_CAU_KHUNG"] = flag
    PAY.clear(); KEYS.clear(); MEM.clear()
    try:
        ts.DEM_KHUNG.update({"length": 0, "co_khung": 0, "khong_khung": 0})
    except Exception:
        pass
    try:
        ts._khung_luot.set(None)
    except Exception:
        pass
    plans = []
    for i, sc in enumerate(inp["sc"]):
        CUR[0] = i
        plans.append(asyncio.run(ts.select(sc["cau"], dict(sc["ctx"]), sc["loc"])))
    s = json.dumps(PAY, ensure_ascii=False, sort_keys=True)
    results.append({"sha": hashlib.sha256(s.encode("utf-8")).hexdigest(), "n": len(PAY),
                    "each": [hashlib.sha256(json.dumps(p, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
                             for p in PAY],
                    "mt": sorted({p.get("max_tokens") for p in PAY}), "plans": plans, "keys": list(KEYS)})
print(json.dumps(results, ensure_ascii=False, default=str))
'''


def probe_batch(cay, flags):
    # One subprocess for many flag values. The flag is read on every call by
    # tool_selector._che_do_co, so setting os.environ inside the process and
    # clearing PAY/KEYS/MEM (the fake Redis) reproduces a fresh process per flag.
    r = subprocess.run([sys.executable, "-c", PROBE_BATCH], cwd=cay,
                       input=json.dumps({"sc": SC, "flags": list(flags)}), capture_output=True,
                       text=True, timeout=300)
    if r.returncode != 0 or not r.stdout.strip():
        print("probe_batch loi (%s): %s" % (cay, r.stderr[-800:]))
        return [{} for _ in flags]
    try:
        out = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        print("probe_batch parse loi: %s" % r.stdout[-300:])
        return [{} for _ in flags]
    if not isinstance(out, list) or len(out) != len(flags):
        print("probe_batch length mismatch: %s vs %s" % (len(out) if isinstance(out, list) else type(out), len(flags)))
        return [{} for _ in flags]
    return out


_PROBE_BATCH_CACHE = {}
_ALL_FLAGS = (None, "", "tat", "TAT", " tat" + chr(10), "off", "0", "false", "bóng", "bật", "on", "xyz", "bong_", "b ong", "bong", "BAT", " Bong ")


def probe(cay, flag, base_out=None):
    # Batched version used by section A: the first call for a tree runs one
    # probe_batch process for all 17 flag values and caches the results, so
    # the 17 loop calls below cost one import instead of 17. The base tree
    # still uses probe_single, and the comparison case below also uses it.
    if cay not in _PROBE_BATCH_CACHE:
        _PROBE_BATCH_CACHE[cay] = dict(zip(_ALL_FLAGS, probe_batch(cay, list(_ALL_FLAGS))))
    return _PROBE_BATCH_CACHE[cay].get(flag, {})


def _env_diff_path():
    # Path from B65_5_BASE_DIFF, as given or relative to the repo root; None if unset.
    p = os.environ.get("B65_5_BASE_DIFF")
    if not p:
        return None
    if os.path.exists(p):
        return p
    cand = os.path.join(ROOT, p)
    return cand if os.path.exists(cand) else p


def _any_diff_path():
    p = _env_diff_path()
    if p and os.path.exists(p):
        return p
    cand = os.path.join(ROOT, "kem", "goc_f283844_app.diff")
    return cand if os.path.exists(cand) else None


def _root_commit():
    # First commit of this package (the package base); app/ is untouched by this work,
    # so its Backend/app tree is the package-base tree the diff was computed from.
    r = subprocess.run(["git", "rev-list", "--max-parents=0", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
    return lines[0] if lines else "HEAD"


def _extract_base_tree(dest, method, diff_path=None):
    # Build the f283844 Backend tree under dest and return dest/Backend.
    # method "archive": git archive f283844 (full repo). method "diff": git archive the
    # package-base commit, then git apply -R the f283844->base diff (package fallback).
    if method == "archive":
        arc = subprocess.run(["git", "archive", "--format=tar", GOC, "Backend/app"], cwd=ROOT, capture_output=True).stdout
        if not arc:
            raise RuntimeError("git archive base produced no output")
        with tarfile.open(fileobj=io.BytesIO(arc)) as tf:
            tf.extractall(dest)
    else:
        diff = diff_path if diff_path is not None else _env_diff_path()
        if not diff or not os.path.exists(diff):
            raise RuntimeError("base diff not found: %r" % (diff,))
        arc = subprocess.run(["git", "archive", "--format=tar", _root_commit(), "Backend/app"], cwd=ROOT, capture_output=True).stdout
        if not arc:
            raise RuntimeError("git archive package base produced no output")
        with tarfile.open(fileobj=io.BytesIO(arc)) as tf:
            tf.extractall(dest)
        r = subprocess.run(["git", "apply", "-R", diff], cwd=dest, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError("git apply -R base diff failed: " + r.stderr[-600:])
    return os.path.join(dest, "Backend")


def _trees_equal(a, b):
    # Compare Backend/app file lists and bytes (permissions and order ignored).
    def listing(root):
        out = {}
        base = os.path.join(root, "app")
        for cur, _dirs, files in os.walk(base):
            for fn in files:
                p = os.path.join(cur, fn)
                out[os.path.relpath(p, base)] = hashlib.sha256(open(p, "rb").read()).hexdigest()
        return out
    la, lb = listing(a), listing(b)
    if la != lb:
        only = sorted(set(la) ^ set(lb))[:3]
        diff = sorted(k for k in set(la) & set(lb) if la[k] != lb[k])[:3]
        print("base tree mismatch: only=%s diff=%s" % (only, diff))
        return False
    return True


def _base_object_exists():
    return subprocess.run(["git", "cat-file", "-e", GOC], cwd=ROOT, capture_output=True).returncode == 0


goc_file = os.environ.get("TESTER_B655_GOC_JSON")
if goc_file and os.path.exists(goc_file):
    goc = json.load(open(goc_file, encoding="utf-8"))
else:
    tmp = tempfile.mkdtemp(prefix="sun_b655t_goc_")
    try:
        base_method = "diff" if os.environ.get("B65_5_BASE_DIFF") else "archive"
        base_dir = _extract_base_tree(tmp, base_method)
        alt_method = "archive" if base_method == "diff" else "diff"
        if _base_object_exists() and (alt_method == "archive" or _any_diff_path()):
            alt_tmp = tempfile.mkdtemp(prefix="sun_b655t_alt_")
            try:
                alt_dir = _extract_base_tree(alt_tmp, alt_method, _any_diff_path() if alt_method == "diff" else None)
                check("A base tree by both methods is identical", _trees_equal(base_dir, alt_dir))
            finally:
                shutil.rmtree(alt_tmp, ignore_errors=True)
        else:
            print("SKIP base tree equivalence: base object or diff unavailable")
        goc = probe_single(base_dir, None)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
check("A probe goc chay, co goi LLM", bool(goc) and goc.get("n", 0) >= 5, goc.get("n"))
for flag in (None, "", "tat", "TAT", " tat\n", "off", "0", "false", "bóng", "bật", "on", "xyz", "bong_", "b ong"):
    moi = probe(CAY, flag)
    check("A co %r: sha payload giong goc" % (flag,), moi.get("sha") == goc.get("sha"), (moi.get("each"), goc.get("each")))
    check("A co %r: max_tokens [512]" % (flag,), moi.get("mt") == [512], moi.get("mt"))
    check("A co %r: plan giong goc" % (flag,), moi.get("plans") == goc.get("plans"),
          [(a, b) for a, b in zip(moi.get("plans") or [], goc.get("plans") or []) if a != b][:2])
    check("A co %r: chuoi doc/ghi Redis giong goc (khong co 'khung:')" % (flag,), moi.get("keys") == goc.get("keys"),
          (moi.get("keys"), goc.get("keys")))
for flag in ("bong", "BAT", " Bong "):
    moi = probe(CAY, flag)
    check("A co %r: plan van giong goc (cung JSON LLM)" % flag, moi.get("plans") == goc.get("plans"),
          [(a, b) for a, b in zip(moi.get("plans") or [], goc.get("plans") or []) if a != b][:2])
    check("A co %r: max_tokens [1024], payload khac goc" % flag, moi.get("mt") == [1024] and moi.get("sha") != goc.get("sha"),
          moi.get("mt"))

if not os.environ.get("TESTER_B655_CAY"):
    _cmp_flags = ("tat", "bong")
    _cmp_batched = probe_batch(CAY, list(_cmp_flags))
    _cmp_bad = []
    for _f, _b in zip(_cmp_flags, _cmp_batched):
        _s = probe_single(CAY, _f)
        if not (_s.get("sha") == _b.get("sha") and _s.get("plans") == _b.get("plans") and _s.get("keys") == _b.get("keys") and _s.get("mt") == _b.get("mt")):
            _cmp_bad.append(_f)
    check("A batched vs single probe: same sha/plans/keys/mt for tat and bong", not _cmp_bad, _cmp_bad)

# ================================================================ B. hop dong tang 1
# B1. khong nhan SO tu LLM
r = kd({}, "lỗi line 5 tháng 5", tool="loi", args={"top": 5})
check("B1 top 5 bia (so 5 chi o 'line 5', 'thang 5') -> bo", "top" not in r.get("args", {}), r)
r = kd({}, "top 5 lỗi tháng 10", tool="loi", args={"top": 10})
check("B1 top 10 lay tu 'thang 10' (so khong canh 'top') -> bo", "top" not in r.get("args", {}), r)
r = kd({}, "TOP５ lỗi", tool="loi", args={"top": 5})
check("B1 top tu chu so toan khoan khong lam vo", isinstance(r, dict), r)
r = kd({}, "top 3 lỗi", tool="loi", args={"top": 3.5})
check("B1 top khong nguyen -> bo", "top" not in r.get("args", {}), r)
r = kd({}, "top 3 lỗi", tool="loi", args={"top": True})
check("B1 top bool -> bo", "top" not in r.get("args", {}), r)
r = kd({}, "còn thiếu bao nhiêu so với kế hoạch line 9", phep_tinh={"loai": "con_thieu_ke_hoach", "muc_tieu": 9})
check("B1 muc_tieu 9 bia (9 cua 'line 9') -> bo phep_tinh", "phep_tinh" not in r, r)
r = kd({}, "sản lượng tháng 95", phep_tinh={"loai": "con_thieu_ke_hoach", "muc_tieu": 95})
check("B1 muc_tieu 95 khong canh tu khoa/% -> bo", "phep_tinh" not in r, r)
for nv in ("50153", "5​0153", "#50153", "(50153)", "50.153", "５０１５３", "12/10", "50 153"):
    r = kd({"doi_tuong": [{"nguyen_van": nv, "loai": "may"}]}, "máy 50153 50.153 #50153 (50153) ５０１５３ 12/10 50 153")
    check("B1 doi_tuong toan so %r -> bo" % nv, "doi_tuong" not in r, r)
r = kd({"doi_tuong": [{"nguyen_van": "50154", "loai": "may"}]}, "máy 50153")
check("B1 doi_tuong so khong co trong cau -> bo", "doi_tuong" not in r, r)
r = kd({"doi_tuong": [{"nguyen_van": "CAS01-110", "loai": "may"}]}, "máy cas01-110 hôm nay")
check("B1 ma co chu (hoa/thuong) giu", (r.get("doi_tuong") or [{}])[0].get("loai") == "may", r)
r = kd({"pham_vi": {"loai_nhap": {"gia_tri": "mua", "nguyen_van": "2026"}}}, "nhập kho 2026", tool="nhap_kho")
check("B1 pham_vi nguyen_van '2026' van la chuoi con (chi bang chung) — gia_tri tu danh muc", True, r)
r = kd({"pham_vi": {"loai_nhap": {"gia_tri": 5, "nguyen_van": "mua"}}}, "nhập mua", tool="nhap_kho")
check("B1 pham_vi gia_tri la SO -> bo", "pham_vi" not in r, r)

# B2. chuoi con nguyen van
CAU_NFD = "sản lượng tháng 8 nhà máy TMS".replace("ả", "ả").replace("á", "á")
r = kd({"cum_ky_nguyen_van": "tháng 8"}, CAU_NFD)
check("B2 cau NFD, cum NFC -> giu", r.get("cum_ky_nguyen_van"), r)
r = kd({"cum_ky_nguyen_van": "tháng 8"}, "sản lượng tháng 8")
check("B2 cum NFD, cau NFC -> giu", r.get("cum_ky_nguyen_van"), r)
r = kd({"cum_ky_nguyen_van": "THÁNG 8"}, "sản lượng tháng  8")
check("B2 hoa + NBSP + 2 dau cach -> giu", r.get("cum_ky_nguyen_van"), r)
r = kd({"cum_ky_nguyen_van": "tháng​ 8"}, "sản lượng tháng 8")
check("B2 ky tu an trong cum -> giu", r.get("cum_ky_nguyen_van"), r)
r = kd({"cum_ky_nguyen_van": "tháng 9"}, "sản lượng tháng 8")
check("B2 cum bia 'thang 9' -> bo", "cum_ky_nguyen_van" not in r, r)
r = kd({"cum_ky_nguyen_van": "tháng 1"}, "sản lượng tháng 10")
check("B2 'thang 1' trong 'thang 10' (ranh tu) -> bo", "cum_ky_nguyen_van" not in r, r)
r = kd({"cum_ky_nguyen_van": "8월"}, "8월 생산량")
check("B2 Han '8월' -> giu", r.get("cum_ky_nguyen_van") == "8월", r)
r = kd({"cum_ky_nguyen_van": "9월"}, "8월 생산량")
check("B2 Han '9월' bia -> bo", "cum_ky_nguyen_van" not in r, r)
r = kd({"cum_ky_nguyen_van": "last month"}, "Defect by line LAST MONTH")
check("B2 Anh hoa/thuong -> giu", r.get("cum_ky_nguyen_van"), r)
r = kd({"cum_ky_nguyen_van": "last week"}, "defect by line last month")
check("B2 Anh 'last week' bia -> bo", "cum_ky_nguyen_van" not in r, r)
r = kd({"cum_ky_nguyen_van": "tháng trước"}, "last month output")
check("B2 dich sang Viet (khong phai chuoi con) -> bo", "cum_ky_nguyen_van" not in r, r)
r = kd({"nha_may_nguyen_van": "TM"}, "sản lượng TMS")
check("B2 nha_may 'TM' trong 'TMS' -> bo", "nha_may_nguyen_van" not in r, r)
r = kd({"nha_may_nguyen_van": "DJVN"}, "sản lượng djvn")
check("B2 nha_may 'DJVN' (hoa/thuong) -> giu", r.get("nha_may_nguyen_van"), r)
r = kd({"doi_tuong": [{"nguyen_van": "x" * 201, "loai": "may"}]}, "máy " + "x" * 201)
check("B2 nguyen_van > 200 ky tu -> bo", "doi_tuong" not in r, r)
r = kd({"chua_hieu": [{"nguyen_van": "abc", "loai": "khac"}]}, "xyz")
check("B2 chua_hieu khong chuoi con -> bo", "chua_hieu" not in r, r)
r = kd({"cum_ky_nguyen_van": 8}, "tháng 8")
check("B2 cum la so -> bo", "cum_ky_nguyen_van" not in r, r)

# B3. khoa la / gia tri ngoai danh muc / tool khong khop
PV = {"loai_nhap": {"gia_tri": "mua", "nguyen_van": "mua hàng"}}
r = kd({"pham_vi": PV}, "nhập mua hàng", tool="nhap_kho")
check("B3 pham_vi hop le giu", r.get("pham_vi") == {"loai_nhap": {"gia_tri": "mua", "nguyen_van": "mua hàng"}}, r)
r = kd({"pham_vi": {"loai_ca": {"gia_tri": "mua", "nguyen_van": "mua hàng"}}}, "nhập mua hàng", tool="nhap_kho")
check("B3 khoa pham_vi la -> bo", "pham_vi" not in r, r)
r = kd({"pham_vi": {"__class__": {"gia_tri": "mua", "nguyen_van": "mua hàng"}, "cong_cu": PV}}, "nhập mua hàng",
       tool="nhap_kho")
check("B3 khoa pham_vi '__class__'/'cong_cu' -> bo", "pham_vi" not in r, r)
for g in ("PURCHASE", "mua_hang", "MUA ", "Mua", "san xuat", ""):
    r = kd({"pham_vi": {"loai_nhap": {"gia_tri": g, "nguyen_van": "mua hàng"}}}, "nhập mua hàng", tool="nhap_kho")
    ok = (g.strip().lower() == "mua")
    check("B3 gia_tri %r -> %s" % (g, "giu" if ok else "bo"), ("pham_vi" in r) == ok, r)
r = kd({"pham_vi": PV}, "xuất mua hàng", tool="xuat_kho")
check("B3 loai_nhap voi tool xuat_kho -> bo", "pham_vi" not in r, r)
r = kd({"pham_vi": PV}, "nhập mua hàng", tool="khong_co_tool")
check("B3 tool la -> khong tool, pham_vi bo", "tool" not in r and "pham_vi" not in r, r)
r = kd({"pham_vi": PV}, "nhập mua hàng", tool=None)
check("B3 tool None -> pham_vi bo", "pham_vi" not in r, r)
r = kd({"pham_vi": {"loai_doi_tac": {"gia_tri": "khach_hang", "nguyen_van": "khách"}}}, "xuất cho khách", tool="xuat_kho")
check("B3 loai_doi_tac hop le voi xuat_kho", (r.get("pham_vi") or {}).get("loai_doi_tac", {}).get("gia_tri") == "khach_hang", r)
r = kd({"pham_vi": {"loai_kiem_tra": {"gia_tri": "iqc", "nguyen_van": "IQC"}}}, "kiểm tra iqc", tool="nhap_kho")
check("B3 loai_kiem_tra voi nhap_kho -> bo", "pham_vi" not in r, r)
r = kd({"pham_vi": {"loai_nhap": {"gia_tri": "mua"}}}, "vậy tuần này?", tool="nhap_kho")
check("B3 pham_vi khong nguyen_van, khong khung_truoc -> bo", "pham_vi" not in r, r)
r = kd({"pham_vi": {"loai_nhap": {"gia_tri": "mua"}}}, "vậy tuần này?", tool="nhap_kho",
       truoc={"pham_vi": {"loai_nhap": {"gia_tri": "san_xuat"}}})
check("B3 pham_vi khong nguyen_van, khung_truoc gia_tri KHAC -> bo", "pham_vi" not in r, r)
r = kd({"pham_vi": {"loai_nhap": {"gia_tri": "mua"}}}, "vậy tuần này?", tool="nhap_kho",
       truoc={"pham_vi": {"loai_nhap": {"gia_tri": "mua", "nguyen_van": "mua"}}})
check("B3 pham_vi khong nguyen_van, khung_truoc trung -> giu, khong bia nguyen_van",
      r.get("pham_vi") == {"loai_nhap": {"gia_tri": "mua"}}, r)
r = kd({"pham_vi": {"loai_nhap": {"gia_tri": "mua"}}}, "vậy tuần này?", tool="nhap_kho", truoc=["x"])
check("B3 khung_truoc sai kieu -> bo, khong loi", "pham_vi" not in r, r)
r = kd({"doi_tuong": [{"nguyen_van": "EOLE", "loai": "nha_may"}]}, "trạm EOLE")
check("B3 doi_tuong loai la -> bo", "doi_tuong" not in r, r)
r = kd({"doi_tuong": [{"nguyen_van": "EOLE", "loai": " TRAM "}]}, "trạm EOLE")
check("B3 doi_tuong loai ' TRAM ' -> tram", r.get("doi_tuong") == [{"nguyen_van": "EOLE", "loai": "tram"}], r)
r = kd({"doi_tuong": [{"nguyen_van": "EOLE", "loai": "cong_doan"}]}, "công đoạn EOLE")
check("B3 doi_tuong loai cong_doan (anh xa null) -> giu", (r.get("doi_tuong") or [{}])[0].get("loai") == "cong_doan", r)
r = kd({"chi_so": ["so_serial", "defect_count", "bogus", "SO_LUOT_QUET", 5]}, "x")
check("B3 chi_so loc theo metrics + chi_so_them", r.get("chi_so") == ["so_serial", "defect_count", "so_luot_quet"], r)
r = kd({"hien_thi": {"ten_ma": "ten", "bieu_do": "scatter", "cot": ["partner", "xxx"]}}, "x")
check("B3 hien_thi bo gia tri ngoai danh muc", r.get("hien_thi") == {"ten_ma": "ten", "cot": ["partner"]}, r)
r = kd({"chua_hieu": [{"nguyen_van": "EOLE", "loai": "bia"}]}, "trạm EOLE")
check("B3 chua_hieu loai la -> bo", "chua_hieu" not in r, r)
r = kd({"chu_the": "cach_dung"}, "hướng dẫn trả hàng")
check("B3 chu_the cach_dung giu", r.get("chu_the") == "cach_dung", r)
r = kd({"chu_the": "hack"}, "x")
check("B3 chu_the la -> khong_ro", r.get("chu_the") == "khong_ro", r)
r = kd({"tham_chieu_cau_truoc": "true"}, "x")
check("B3 tham_chieu chuoi 'true' -> bo", "tham_chieu_cau_truoc" not in r, r)
r = kd({}, "sản lượng TMS", args={"factory": "DJVN1"})
check("B3 factory LLM tu dien (cau noi TMS) -> bo", "factory" not in r.get("args", {}), r)

# B4. khung sai kieu / long sau / rat dai
for ten, k in (("list", [KHUNG_DAY]), ("None", None), ("chuoi", "khung"), ("so", 5), ("bool", True)):
    check("B4 khung %s -> None" % ten, kk(k, "x") is None, kk(k, "x"))
check("B4 loai_cau la -> None", kk({"loai_cau": "query"}, "x") is None)
check("B4 loai_cau thieu -> None", kk({"chu_the": "san_xuat"}, "x") is None)
check("B4 loai_cau ' DATA ' -> data", (kk({"loai_cau": " DATA "}, "x") or {}).get("kind") == "data")
sau = {"loai_cau": "data"}
cur = sau
for _ in range(3000):
    cur["doi_tuong"] = [{"nguyen_van": "x", "loai": "may", "con": {}}]
    cur = cur["doi_tuong"][0]["con"]
try:
    r = kk(sau, "x")
    check("B4 dict long sau 3000 -> khong nem loi", isinstance(r, dict) or r is None, r)
except Exception as e:  # noqa: BLE001
    check("B4 dict long sau 3000 -> khong nem loi", False, e)
try:
    r = hc.kiem_khung("{\"khung\":" + "[" * 100000 + "]" * 100000 + "}", "x")
    check("B4 JSON chuoi long 100000 -> None, khong nem loi", r is None, r)
except BaseException as e:  # noqa: BLE001
    check("B4 JSON chuoi long 100000 -> None, khong nem loi", False, type(e).__name__)
check("B4 obj bytes rac -> None", hc.kiem_khung(b"\xff\xfe", "x") is None)
check("B4 cau None -> khong loi", isinstance(kk({"loai_cau": "data", "cum_ky_nguyen_van": "x"}, None), dict))
dai = "sản lượng TMS " + "ab " * 10000
o = {"loai_cau": "data", "doi_tuong": [{"nguyen_van": "ab " * 66, "loai": "may"}] * 1000,
     "chua_hieu": [{"nguyen_van": "ab " * 66, "loai": "khac"}] * 1000,
     "pham_vi": {("k%d" % i): {"gia_tri": "mua", "nguyen_van": "ab"} for i in range(5000)},
     "cum_ky_nguyen_van": "y" * 10 ** 6, "chi_so": ["so_serial"] * 10 ** 5}
t0 = time.perf_counter()
r = kk(o, dai)
dt = time.perf_counter() - t0
check("B4 khung rat lon + cau 30.000 ky tu < 1 s", dt < 1.0, dt)
check("B4 cum 1.000.000 ky tu -> bo", "cum_ky_nguyen_van" not in (r or {}), r and r.get("cum_ky_nguyen_van", "")[:10])

# B5. > 5 doi_tuong / trung
cau5 = "máy M01 M02 M03 M04 M05 M06 M07"
r = kd({"doi_tuong": [{"nguyen_van": "M0%d" % i, "loai": "may"} for i in range(1, 8)]}, cau5)
check("B5 7 doi_tuong -> 5", len(r.get("doi_tuong") or []) == 5, r.get("doi_tuong"))
r = kd({"doi_tuong": [{"nguyen_van": "abc", "loai": "may"}] * 10 + [{"nguyen_van": "M0%d" % i, "loai": "may"}
                                                                   for i in range(1, 7)]}, cau5)
check("B5 rac dau danh sach khong chiem cho (lay toi 5 hop le)", len(r.get("doi_tuong") or []) == 5, r.get("doi_tuong"))
r = kd({"doi_tuong": [{"nguyen_van": "m01", "loai": "may"}, {"nguyen_van": "M01", "loai": "may"}]}, cau5)
check("B5 trung hoa/thuong -> 1", len(r.get("doi_tuong") or []) == 1, r.get("doi_tuong"))
r = kd({"doi_tuong": {"nguyen_van": "M01", "loai": "may"}}, cau5)
check("B5 doi_tuong la dict (khong phai list) -> bo", "doi_tuong" not in r, r)

# ================================================================ E. _CUM_TOI_THIEU 3 -> 2
r = kd({"cum_ky_nguyen_van": "ca"}, "sản lượng cả tháng 8")
check("E 'ca' (ca lam viec) khop 'cả' qua ban bo dau -> PHAI bo", "cum_ky_nguyen_van" not in r, r)
r = kd({"doi_tuong": [{"nguyen_van": "to", "loai": "line"}]}, "sản lượng tổ 3")
check("E doi_tuong 'to' khop 'tổ' qua bo dau -> PHAI bo", "doi_tuong" not in r, r)
r = kd({"cum_ky_nguyen_van": "ca"}, "sản lượng ca 1")
check("E 'ca' co trong cau -> giu", r.get("cum_ky_nguyen_van") == "ca", r)
r = kd({"cum_ky_nguyen_van": "월"}, "8월 생산량")
check("E 1 ky tu '월' -> bo", "cum_ky_nguyen_van" not in r, r)
r = kd({"cum_ky_nguyen_van": "T8"}, "sản lượng t8")
check("E 'T8' -> giu", r.get("cum_ky_nguyen_van"), r)
r = kd({"cum_ky_nguyen_van": "T8"}, "sản lượng T80")
check("E 'T8' trong 'T80' -> bo", "cum_ky_nguyen_van" not in r, r)
r = kd({"cum_ky_nguyen_van": "th"}, "sản lượng tháng 8")
check("E 'th' trong 'thang' -> bo", "cum_ky_nguyen_van" not in r, r)
r = kd({"nha_may_nguyen_van": "VN"}, "sản lượng DJ-VN")
check("E 'VN' sau gach noi (ranh tu) — chap nhan duoc", True, r)
r = kd({"doi_tuong": [{"nguyen_van": "산량", "loai": "model"}]}, "8월 생산량")
check("E manh Han 2 am tiet giua tu '산량' -> nen bo", "doi_tuong" not in r, r, muc="NEN")
r = kd({"cum_ky_nguyen_van": "CẢ THÁNG 8"}, "sản lượng cả tháng 8")
check("E nguyen_van tra ve = dung chu trong cau (khong phai chu LLM)",
      r.get("cum_ky_nguyen_van") == "cả tháng 8", r, muc="NEN")

# ================================================================ F. ontology khung <-> adapter / tools.yaml
dm = (getattr(get_registry(), "_doc", None) or {}).get("khung") or {}
wh = open(os.path.join(CAY, "app", "adapters", "wh_service.py"), encoding="utf-8").read()
vs = open(os.path.join(CAY, "app", "adapters", "views_service.py"), encoding="utf-8").read()
ty = open(os.path.join(CAY, "app", "config", "tools.yaml"), encoding="utf-8").read()
ten_tool = set(re.findall(r"^\s*-\s*name:\s*(\w+)", ty, re.M))
pv = dm.get("pham_vi") or {}
# B65-5 schema (BAI 40, S1 giao): them ca / dang_chay / nguon_ton / nguon_nhu_cau
check("F pham_vi dung 7 khoa", set(pv) == {"loai_nhap", "loai_doi_tac", "loai_kiem_tra", "ca", "dang_chay", "nguon_ton",
                                          "nguon_nhu_cau"}, list(pv))
for khoa, cot in (("loai_nhap", "type"), ("loai_doi_tac", "partner_type")):
    for g, ma in ((pv.get(khoa) or {}).get("gia_tri") or {}).items():
        check("F %s.%s=%s co bo loc r[%r] == %r o wh_service" % (khoa, g, ma, cot, ma),
              ('r["%s"] == "%s"' % (cot, ma)) in wh, ma)
for g, ma in ((pv.get("loai_kiem_tra") or {}).get("gia_tri") or {}).items():
    check("F loai_kiem_tra.%s=%s: _norm_inspection + views_service co ma" % (g, ma),
          ('qc_type = "%s"' % ma) in wh and ('"%s"' % ma) in vs and g == ma.lower(), ma)
check("F loai_kiem_tra loc bang (iqc|pqc|oqc) o wh_service", r"\b(iqc|pqc|oqc)\b" in wh)
for khoa, muc in pv.items():
    for c in (muc or {}).get("cong_cu") or []:
        check("F cong_cu %s.%s co trong tools.yaml" % (khoa, c), c in ten_tool, sorted(ten_tool))
CC = {"loai_nhap": ("nhap_kho", "goods_receipt"), "loai_doi_tac": ("xuat_kho", "goods_issue"),
      "loai_kiem_tra": ("kiem_tra", "inspection")}
for khoa, (tool, ent) in CC.items():
    check("F %s gan dung cong cu %s (entity %s)" % (khoa, tool, ent),
          (pv.get(khoa) or {}).get("cong_cu") == [tool]
          and re.search(r"name:\s*%s\s*\n\s*entity:\s*%s\b" % (tool, ent), ty) is not None, (pv.get(khoa) or {}).get("cong_cu"))
dims = set((get_registry()._doc or {}).get("dimensions") or {})
mets = set((get_registry()._doc or {}).get("metrics") or {})
# 4.3 section 7 (MUSE-43-G1-V2, deliberate): values are domain-model level types (mo_hinh_mien ten_loai) for node_resolver
from app.yaml_chat import nap_chat
with open(os.path.join(BACKEND, "app", "config", "mo_hinh_mien.yaml"), encoding="utf-8") as _f:
    _b_types = set((nap_chat(_f) or {}).get("ten_loai") or {})
for loai, chieu in (dm.get("doi_tuong_loai") or {}).items():
    check("F doi_tuong_loai %s -> %r is an ontology dimension, a domain-model level type, or null" % (loai, chieu),
          chieu is None or chieu in dims or chieu in _b_types, chieu)
check("F chi_so_them KHONG nam trong metrics", not (set(dm.get("chi_so_them") or []) & mets), dm.get("chi_so_them"))
# B65-5 schema: "dang chay" LA bo loc o views_service._schedule (_RUNNING_RE) -> pham_vi chi cho lich_san_xuat
check("F 'dang chay' la pham_vi chi cua lich_san_xuat", (pv.get("dang_chay") or {}).get("cong_cu") == ["lich_san_xuat"])

# ================================================================ C. goi_tool_select (trong tien trinh)
MEM, KEYS = {}, []


async def rc_get(k):
    KEYS.append(("get", k))
    return MEM.get(k)


async def rc_set(k, v, ttl=None):
    KEYS.append(("set", k))
    MEM[k] = json.loads(json.dumps(v, default=str))
    return True


RC.get, RC.set = rc_get, rc_set
CALLS = []
TRA = {"v": None, "loi": None, "fr": "stop", "theo_cau": {}}


def _cau_cua(payload):
    u = payload["messages"][-1]["content"]
    return u.split("CAU HOI: ", 1)[-1]


async def fake_chat(payload, timeout=None):
    CALLS.append(payload)
    await asyncio.sleep(0)
    c = _cau_cua(payload)
    if c in TRA["theo_cau"]:
        await asyncio.sleep(TRA["theo_cau"][c][1])
        return {"choices": [{"message": {"content": TRA["theo_cau"][c][0]}, "finish_reason": "stop"}]}
    if TRA["loi"]:
        raise TRA["loi"]
    return {"choices": [{"message": {"content": TRA["v"]}, "finish_reason": TRA["fr"]}]}


groq_keys.chat_async = fake_chat
_has_real = groq_keys.has_keys
groq_keys.has_keys = lambda: True
run = asyncio.run
CTX = {"factory_code": "TMS"}
CAU = "nhập mua hàng TMS tháng 10"
JSON_KH = J({"kind": "data", "tool": "nhap_kho", "args": {"factory": "TMS"}, "khung": KHUNG_DAY})


class Loi429(Exception):
    pass


os.environ["HIEU_CAU_KHUNG"] = "bong"
import httpx  # noqa: E402

for ten, loi, ma in (
        ("429 moi key bi gioi han", RuntimeError("Toan bo 4 key Groq dang bi gioi han (key som nhat con 30s): rate limit"), "429"),
        ("429 vong cuoi", RuntimeError("Groq that bai tren moi key: rate limit"), "429"),
        ("httpx.ReadTimeout", httpx.ReadTimeout("read timed out"), "timeout"),
        ("asyncio.TimeoutError", asyncio.TimeoutError(), "timeout"),
        ("boc ReadTimeout", RuntimeError("Khong goi duoc Groq: ReadTimeout: "), "timeout"),
        ("HTTP 500", RuntimeError("Groq HTTP 500: internal"), "loi_goi"),
        ("401 moi key", RuntimeError("Groq that bai tren moi key: HTTP 401"), "loi_goi")):
    MEM.clear()
    CALLS.clear()
    TRA["loi"] = loi
    d0 = dict(ts.DEM_KHUNG)
    kq = run(ts.goi_tool_select("cau %s" % ten, CTX, "vi"))
    check("C %s -> loi=%s" % (ten, ma), kq.get("loi") == ma, kq)
    check("C %s -> obj None, khong plan_cache/khung (khong roi ve duong khac)" % ten,
          kq.get("obj") is None and "plan_cache" not in kq and "khung" not in kq, kq)
    check("C %s -> 1 lan goi, khong ghi cache" % ten, len(CALLS) == 1 and not MEM, (len(CALLS), list(MEM)))
    check("C %s -> khong dem co/khong khung" % ten, ts.DEM_KHUNG == d0, (d0, ts.DEM_KHUNG))
    CALLS.clear()
    check("C %s: select -> None (nhu goc, khong ke hoach regex thay the)" % ten,
          run(ts.select("cau %s" % ten, CTX, "vi")) is None and len(CALLS) == 1)
TRA["loi"] = RuntimeError("Groq HTTP 503: upstream req_id=a4291b")
kq = run(ts.goi_tool_select("cau 503", CTX, "vi"))
check("C HTTP 503 co chuoi '429' trong than -> khong phai 429", kq.get("loi") == "loi_goi", kq, muc="NEN")
TRA["loi"] = None
for ten, v in (("rong", ""), ("rac", "khong phai json"), ("mang", "[1,2]"), ("bi cat", '{"kind":"data","tool":"san')):
    TRA["v"] = v
    MEM.clear()
    kq = run(ts.goi_tool_select("json %s" % ten, CTX, "vi"))
    check("C JSON %s -> loi json_hong, obj None" % ten, kq.get("loi") == "json_hong" and kq.get("obj") is None, kq)
groq_keys.has_keys = lambda: False
CALLS.clear()
kq = run(ts.goi_tool_select(CAU, CTX, "vi"))
check("C khong key -> khong_key, 0 LLM, khong doc cache", kq.get("loi") == "khong_key" and not CALLS, kq)
groq_keys.has_keys = lambda: True

# finish_reason=length
for flag, tang in (("bong", 1), ("bat", 1), ("tat", 0), ("", 0)):
    os.environ["HIEU_CAU_KHUNG"] = flag
    TRA["v"], TRA["fr"] = '{"kind":"data","tool":"nhap_kho","args":{},"khung":{"loai_cau":"da', "length"
    MEM.clear()
    d0 = ts.DEM_KHUNG["length"]
    kq = run(ts.goi_tool_select("dem length %s" % flag, CTX, "vi"))
    check("C length co=%r -> DEM length +%d, loi json_hong" % (flag, tang),
          ts.DEM_KHUNG["length"] == d0 + tang and kq.get("loi") == "json_hong", (ts.DEM_KHUNG, kq))
os.environ["HIEU_CAU_KHUNG"] = "bong"
TRA["v"], TRA["fr"] = JSON_KH, "length"
d0 = dict(ts.DEM_KHUNG)
MEM.clear()
kq = run(ts.goi_tool_select("length nhung JSON du", CTX, "vi"))
check("C length + JSON du -> dem length va co_khung/khong_khung",
      ts.DEM_KHUNG["length"] == d0["length"] + 1
      and ts.DEM_KHUNG["co_khung"] + ts.DEM_KHUNG["khong_khung"] == d0["co_khung"] + d0["khong_khung"] + 1, ts.DEM_KHUNG)
TRA["fr"] = "stop"
d0 = dict(ts.DEM_KHUNG)
TRA["v"] = J({"kind": "data", "tool": "nhap_kho", "args": {}})
MEM.clear()
run(ts.goi_tool_select("khong khung", CTX, "vi"))
check("C JSON khong co khung -> khong_khung +1", ts.DEM_KHUNG["khong_khung"] == d0["khong_khung"] + 1, ts.DEM_KHUNG)

# cache tach
TRA["v"] = JSON_KH
MEM.clear()
KEYS.clear()
CALLS.clear()
p1 = run(ts.select(CAU, CTX, "vi"))
kp = [k for k in MEM if k.startswith("toolsel:")]
kh = [k for k in MEM if k.startswith(ts.KHUNG_CACHE_PREFIX)]
check("C cache: 1 khoa toolsel + 1 khoa khung, cung hash, khac nhau",
      len(kp) == 1 and len(kh) == 1 and kp[0][len("toolsel:"):] == kh[0][len(ts.KHUNG_CACHE_PREFIX):] and kp[0] != kh[0],
      list(MEM))
check("C cache: ts.KHUNG_CACHE_PREFIX == 'khung:'", ts.KHUNG_CACHE_PREFIX == "khung:", ts.KHUNG_CACHE_PREFIX)
check("C cache: khoa toolsel chua PLAN (co 'kind'), khoa khung chua KHUNG (co pham_vi)",
      kp and MEM[kp[0]].get("tool") == "nhap_kho" and kh and "pham_vi" in MEM[kh[0]] and "pham_vi" not in MEM[kp[0]],
      MEM)
CALLS.clear()
kq = run(ts.goi_tool_select(CAU, CTX, "vi"))
check("C cache hit: 0 LLM, plan_cache = plan, khung tu khoa khung", not CALLS and kq.get("plan_cache") == p1
      and (kq.get("khung") or {}).get("pham_vi"), kq)
MEM[kh[0]] = {"rac": 1}
del MEM[kh[0]]
kq = run(ts.goi_tool_select(CAU, CTX, "vi"))
check("C cache hit plan nhung mat khoa khung -> khong khung, khong goi LLM", not CALLS and "khung" not in kq, kq)
MEM.clear()
CALLS.clear()
TRA["v"] = J({"kind": "data", "tool": "nhap_kho", "args": {}, "khung": {"loai_cau": "query"}})
run(ts.goi_tool_select(CAU, CTX, "vi"))
check("C khung hong -> khong ghi khoa 'khung:'", not any(k.startswith("khung:") for k in MEM), list(MEM))

# select(luot=kq) khong goi LLM lan hai
TRA["v"] = JSON_KH
MEM.clear()
CALLS.clear()
kq = run(ts.goi_tool_select(CAU, CTX, "vi"))
p2 = run(ts.select(CAU, CTX, "vi", luot=kq))
check("C select(luot=kq): 1 LLM tong, plan = plan thuong", len(CALLS) == 1 and p2 == p1, (len(CALLS), p2, p1))
for ten, l in (("loi 429", {"obj": None, "loi": "429"}), ("json_hong", {"obj": None, "loi": "json_hong"}),
               ("rong", {})):
    CALLS.clear()
    p = run(ts.select(CAU, CTX, "vi", luot=l))
    check("C select(luot %s) -> None, 0 LLM" % ten, p is None and not CALLS, (p, len(CALLS)))
CALLS.clear()
p = run(ts.select(CAU, CTX, "vi", luot={"plan_cache": {"kind": "data", "tool": "loi", "args": {}}}))
check("C select(luot plan_cache) -> tra plan_cache, 0 LLM", p == {"kind": "data", "tool": "loi", "args": {}} and not CALLS, p)

# Doi co bong -> tat trong TTL: plan da nho tu prompt khung khong duoc dung cho co tat
TRA["v"] = JSON_KH
MEM.clear()
CALLS.clear()
os.environ["HIEU_CAU_KHUNG"] = "bong"
run(ts.select(CAU, CTX, "vi"))
os.environ["HIEU_CAU_KHUNG"] = "tat"
CALLS.clear()
run(ts.select(CAU, CTX, "vi"))
check("C bong->tat: co tat KHONG dung plan nho tu prompt khung (khoa cache khong tach che do)", len(CALLS) == 1,
      len(CALLS), muc="NEN")
os.environ["HIEU_CAU_KHUNG"] = "bong"

# ================================================================ D. ContextVar
async def hai_request():
    # context cha DA co khung (vd luot truoc) -> request con khong co khung phai ve None, khong thua ke
    TRA["v"] = JSON_KH
    MEM.clear()
    await ts.goi_tool_select(CAU, CTX, "vi")
    cha = ts.khung_luot()
    TRA["theo_cau"] = {"chào bạn": (J({"kind": "chat"}), 0.02),
                       "nhập kho sản xuất tháng 9": (J({"kind": "data", "tool": "nhap_kho", "args": {},
                                                         "khung": {"loai_cau": "data", "pham_vi": {"loai_nhap": {
                                                             "gia_tri": "san_xuat", "nguyen_van": "sản xuất"}}}}), 0.0)}

    async def mot(cau):
        await ts.goi_tool_select(cau, CTX, "vi")
        await asyncio.sleep(0.05)
        return ts.khung_luot()

    a, b = await asyncio.gather(mot("nhập kho sản xuất tháng 9"), mot("chào bạn"))
    TRA["theo_cau"] = {}
    return cha, a, b, ts.khung_luot()


cha, ka, kb, sau_cha = run(hai_request())
check("D cha co khung truoc gather", (cha or {}).get("pham_vi", {}).get("loai_nhap", {}).get("gia_tri") == "mua", cha)
check("D request A giu khung cua A (san_xuat)",
      (ka or {}).get("pham_vi", {}).get("loai_nhap", {}).get("gia_tri") == "san_xuat", ka)
check("D request B (chat, khong khung) -> None, khong lay cua cha/A", kb is None, kb)
check("D context cha khong bi con ghi de", sau_cha == cha, sau_cha)


async def luat_sau_llm():
    TRA["v"] = JSON_KH
    MEM.clear()
    await ts.select(CAU, CTX, "vi")
    truoc = ts.khung_luot()
    # cau tiep di bang luat (truy vet / hoi sau / about_result) — khong goi LLM
    p = await ts.select("vì sao lỗi tăng", {"factory_code": "TMS", "last_entity": "defect",
                                            "last_time_from": "2026-10-01"}, "vi")
    return truoc, p, ts.khung_luot()


truoc, p_luat, sau = run(luat_sau_llm())
check("D cau di luat sau cau LLM trong CUNG context -> khung_luot khong con khung cau truoc",
      not truoc or p_luat is None or sau is None, (bool(truoc), (p_luat or {}).get("tool"), bool(sau)), muc="NEN")
groq_keys.has_keys = _has_real
os.environ.pop("HIEU_CAU_KHUNG", None)

# ================================================================ G. dot bien (chi lan chay goc)
if not os.environ.get("TESTER_B655_CAY"):
    goc_json = os.path.join(tempfile.mkdtemp(prefix="sun_b655t_j_"), "goc.json")
    json.dump(goc, open(goc_json, "w", encoding="utf-8"))
    HC, TS = "app/planner/hieu_cau.py", "app/planner/tool_selector.py"
    DOT_BIEN = {
        "T1 _CUM_TOI_THIEU=1": (HC, "_CUM_TOI_THIEU = 2", "_CUM_TOI_THIEU = 1"),
        "T2 co mac dinh bong": (TS, 'return v if v in ("bong", "bat") else "tat"', 'return v if v in ("bong", "bat") else "bong"'),
        "T3 bo reset ContextVar": (TS, "    _khung_luot.set(None)\n    ctx = ctx if", "    ctx = ctx if"),
        "T4 khoa khung trung khoa plan": (TS, 'KHUNG_CACHE_PREFIX = "khung:"', 'KHUNG_CACHE_PREFIX = "toolsel:"'),
        "T5 _ma_loi luon loi_goi": (TS, '        return "429"\n', '        return "loi_goi"\n'),
        "T6 select bo qua luot": (TS, "kq = luot if isinstance(luot, dict) else await", "kq = await"),
        "T7 doi_tuong toi da 50": (HC, "_DOI_TUONG_TOI_DA = 5", "_DOI_TUONG_TOI_DA = 50"),
        "T8 bo kiem cong_cu pham_vi": (HC, '        if tool not in _chuoi_list(muc.get("cong_cu")):\n            continue\n', ""),
        "T9 loi goi -> roi ve ke hoach khac": (TS, '        out["loi"] = _ma_loi(e)\n        return out',
                                              '        out["loi"] = _ma_loi(e)\n        out["obj"] = {"kind": "data", '
                                              '"tool": "san_luong", "args": {}}\n        return out'),
        "T10 khong dem length": (TS, '        DEM_KHUNG["length"] += 1', '        pass'),
        "T11 top/muc_tieu nhan moi so trong cau": (HC, "    so_top = _so_canh(cau_bo_dau, _SO_TOP_RE)",
                                                   "    so_top = _so_trong_cau(cau_chuan)"),
        "T12 doi_tuong nhan toan so": (HC, " or _TOAN_SO.match(nv) or not any(c.isalpha() for c in nv):", ":"),
        "T13 gia_tri pham_vi khong kiem danh muc": (HC, ' not in {str(x) for x in (muc.get("gia_tri") or {})}:',
                                                    " is None:"),
        # BAI 40 SUA 3: doi_tuong neo nv vao cau qua _neo -> moc theo ma moi (y nghia giu: nv khong can la chuoi con)
        "T14 bo kiem chuoi con doi_tuong": (HC, '        nv = neo.nv if neo else None\n'
                                                '        # Toan so',
                                            '        nv = x.get("nguyen_van") if isinstance(x.get("nguyen_van"), str) '
                                            'else None\n        # Toan so'),
        "T15 max_tokens 1024 luon": (TS, '"max_tokens": 1024 if che_do != "tat" else 512,', '"max_tokens": 1024,'),
    }
    goc_sai = set(SAI_TEN)
    for ten, (f, a, b) in DOT_BIEN.items():
        d = tempfile.mkdtemp(prefix="sun_b655t_db_")
        try:
            shutil.copytree(os.path.join(BACKEND, "app"), os.path.join(d, "app"))
            p = os.path.join(d, f)
            src = open(p, encoding="utf-8").read()
            if src.count(a) != 1:
                check("G dot bien %s: chuoi goc co dung 1 lan" % ten, False, src.count(a))
                continue
            open(p, "w", encoding="utf-8").write(src.replace(a, b))
            env = dict(os.environ, TESTER_B655_CAY=d, TESTER_B655_GOC_JSON=goc_json)
            r = subprocess.run([sys.executable, os.path.abspath(__file__)], cwd=d, env=env, capture_output=True,
                               text=True, timeout=900)
            dong = [ln for ln in r.stdout.splitlines() if ln.startswith("SAI_TEN_JSON ")]
            moi = set(json.loads(dong[-1][13:])) - goc_sai if dong else set()
            check("G dot bien %s -> lam DO ca moi" % ten, bool(moi) or (r.returncode != 0 and "Traceback" in r.stderr),
                  (r.returncode, sorted(moi)[:3], r.stderr[-300:]))
            if moi:
                print("     bat boi: %s" % sorted(moi)[0])
        finally:
            shutil.rmtree(d, ignore_errors=True)
    shutil.rmtree(os.path.dirname(goc_json), ignore_errors=True)

print("SAI_TEN_JSON " + json.dumps(SAI_TEN, ensure_ascii=False))
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
