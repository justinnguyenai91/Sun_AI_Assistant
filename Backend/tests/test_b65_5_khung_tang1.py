# -*- coding: utf-8 -*-
"""B65-5 L2a phan A (tang 1) — khung hieu cau trong luot tool_select, KHONG doi hanh vi.
Ke hoach _data/bao_cao/B65-5-L2a-planner.md muc 3 (Coder A) + muc 5 (tang1 + dot bien 1, 2, 3, 4, 7, 8).
1. hop dong hieu_cau.kiem_khung: chuoi con, khong nhan so, khoa danh muc (ontology.khung), kieu sai, JSON rac.
2. 7 cau mau cua ke hoach (phan khung).
3. Co HIEU_CAU_KHUNG thieu / tat / gia tri la -> prompt + payload (max_tokens 512) giong TUNG BYTE ban goc f283844 (sha,
   cay goc xuat bang git archive vao mkdtemp, chay o tien trinh con) va select() tra plan y het.
4. Cung mot JSON LLM -> plan o che do tat / bong / bat nhu nhau (va nhu ban goc).
5. 429 / timeout / loi khac / khong key / JSON hong -> goi_tool_select.loi dung ma; select() -> None nhu cu.
6. Cache hit van co khung (khoa "khung:" + hash), select(luot=kq) khong goi LLM lan hai.
7. Cau 20.000 ky tu < 1 s; ContextVar khung_luot khong lan giua hai request song song; ontology nap duoc,
   parse_metrics / parse_group_by nhu ban goc.
8. Dot bien bat buoc 1, 2, 3, 4, 7, 8 (ban sao mkdtemp) -> moi cai lam do it nhat mot ca.
LLM gia (monkeypatch groq_keys.chat_async), Redis gia trong bo nho. 0 Groq / MES / DB.
Chay: python tests/test_b65_5_khung_tang1.py (tu Backend)."""
import asyncio
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
# Dot bien: chay lai file nay tren ban sao app/ da doi (B65_5_CAY), goc git van lay tu repo that (B65_5_ROOT)
CAY = os.environ.get("B65_5_CAY") or BACKEND
ROOT = os.environ.get("B65_5_ROOT") or os.path.abspath(os.path.join(BACKEND, ".."))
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


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


def kk(obj, cau, ctx=None, truoc=None):
    return hc.kiem_khung(obj, cau, ctx, truoc)


def obj_k(khung, tool=None, args=None, kind="data"):
    o = {"kind": kind, "khung": khung}
    if tool:
        o["tool"] = tool
    if args is not None:
        o["args"] = args
    return o


# ================================================================ 1. hop dong kiem_khung
check("1 khong co khung -> None", kk({"kind": "data", "tool": "san_luong"}, "sản lượng") is None)
for bad in (None, 5, "khong phai json", "[1,2]", b"\xff", [], {"khung": "x"}, {"khung": [1]}, {"khung": None}):
    check("1 JSON / kieu rac %r -> None, khong nem loi" % (str(bad)[:20],), kk(bad, "sản lượng") is None)
for lc in (None, "", "du_lieu", 3, ["data"], "DATA "):
    r = kk(obj_k({"loai_cau": lc}), "x")
    if lc == "DATA ":
        check("1 loai_cau hoa / cach -> data", (r or {}).get("kind") == "data", r)
    else:
        check("1 loai_cau sai %r -> None" % (lc,), r is None, r)
check("1 chuoi JSON hop le", (kk(json.dumps(obj_k({"loai_cau": "chat", "chu_the": "xa_giao"})), "cảm ơn") or {})
      .get("chu_the") == "xa_giao")
check("1 chu_the cach_dung giu", kk(obj_k({"loai_cau": "chat", "chu_the": "cach_dung"}), "x")["chu_the"] == "cach_dung")
check("1 chu_the la -> khong_ro", kk(obj_k({"loai_cau": "chat", "chu_the": "bia"}), "x")["chu_the"] == "khong_ro")
# chi_so: metrics + chi_so_them; khoa la bo
r = kk(obj_k({"loai_cau": "data", "chi_so": ["so_serial", "so_luot_quet", "../etc", 5, "SO_SERIAL", "oee"]}), "x")
check("1 chi_so: metrics + chi_so_them, bo la / trung", r.get("chi_so") == ["so_serial", "so_luot_quet", "oee"], r)
check("1 chi_so sai kieu -> vang", "chi_so" not in kk(obj_k({"loai_cau": "data", "chi_so": "oee"}), "x"))
# doi_tuong: chuoi con, loai trong danh muc, khong toan so, <= 5
CAU_DT = "serial qua trạm EOLE và máy CAS01-110 hôm nay, 50153 cái"
r = kk(obj_k({"loai_cau": "data", "doi_tuong": [
    {"nguyen_van": "EOLE", "loai": "tram"}, {"nguyen_van": "CAS01-110", "loai": "may"},
    {"nguyen_van": "50153", "loai": "may"}, {"nguyen_van": "50 153", "loai": "may"},
    {"nguyen_van": "STATOR", "loai": "may"}, {"nguyen_van": "EOLE", "loai": "bia"}, {"nguyen_van": "eole", "loai": "tram"},
    "EOLE", None, {"nguyen_van": 5, "loai": "may"}]}), CAU_DT)
check("1 doi_tuong: chi EOLE/tram + CAS01-110/may", r.get("doi_tuong") == [
    {"nguyen_van": "EOLE", "loai": "tram"}, {"nguyen_van": "CAS01-110", "loai": "may"}], r.get("doi_tuong"))
check("1 doi_tuong toan so 50153 khong lot", "50153" not in json.dumps(r.get("doi_tuong")), r.get("doi_tuong"))
nhieu = [{"nguyen_van": "L%d" % i, "loai": "line"} for i in range(1, 10)]
r = kk(obj_k({"loai_cau": "data", "doi_tuong": nhieu}), " ".join("L%d" % i for i in range(1, 10)))
check("1 doi_tuong tran 5", len(r.get("doi_tuong") or []) == 5, r.get("doi_tuong"))
# pham_vi
CAU_PV = "nhập mua hàng TMS tháng 10"
PV_OK = {"loai_nhap": {"gia_tri": "mua", "nguyen_van": "mua hàng"}}
r = kk(obj_k({"loai_cau": "data", "pham_vi": PV_OK}, tool="nhap_kho"), CAU_PV)
check("1 pham_vi hop le giu", r.get("pham_vi") == PV_OK, r.get("pham_vi"))
for ten, pv, tool in (
        ("nguyen_van bia", {"loai_nhap": {"gia_tri": "mua", "nguyen_van": "mua sắm"}}, "nhap_kho"),
        # B65-5 schema: dang_chay nay LA khoa ontology (lich_san_xuat) -> mau khoa la doi ten
        ("khoa ngoai ontology", {"trang_thai_bia": {"gia_tri": "mua", "nguyen_van": "mua hàng"}}, "nhap_kho"),
        ("gia tri ngoai danh muc", {"loai_nhap": {"gia_tri": "PURCHASE", "nguyen_van": "mua hàng"}}, "nhap_kho"),
        ("cong cu khong nhan khoa", PV_OK, "xuat_kho"), ("khong co cong cu", PV_OK, None),
        ("gia tri sai kieu", {"loai_nhap": "mua"}, "nhap_kho"), ("pham_vi list", [PV_OK], "nhap_kho"),
        ("khong nguyen van, khong khung truoc", {"loai_nhap": {"gia_tri": "mua"}}, "nhap_kho")):
    r = kk(obj_k({"loai_cau": "data", "pham_vi": pv}, tool=tool), CAU_PV)
    check("1 pham_vi %s -> bo" % ten, "pham_vi" not in r, r.get("pham_vi"))
TRUOC = {"pham_vi": {"loai_nhap": {"gia_tri": "mua", "nguyen_van": "mua hàng"}}}
r = kk(obj_k({"loai_cau": "data", "pham_vi": {"loai_nhap": {"gia_tri": "mua"}}}, tool="nhap_kho"), "vậy tuần này?", None, TRUOC)
check("1 pham_vi khong nguyen van + khung truoc dung -> giu", r.get("pham_vi") == {"loai_nhap": {"gia_tri": "mua"}}, r)
r = kk(obj_k({"loai_cau": "data", "pham_vi": {"loai_nhap": {"gia_tri": "san_xuat"}}}, tool="nhap_kho"), "vậy tuần này?",
       None, TRUOC)
check("1 pham_vi khong nguyen van + khung truoc KHAC gia tri -> bo", "pham_vi" not in r, r)
# hien_thi
r = kk(obj_k({"loai_cau": "data", "hien_thi": {"ten_ma": "TEN", "bieu_do": "radar", "cot": ["partner", "x", "oee"]}}),
       "hiển thị tên partner")
check("1 hien_thi: ten_ma giu, bieu_do la bo, cot loc", r.get("hien_thi") == {"ten_ma": "ten", "cot": ["partner", "oee"]},
      r.get("hien_thi"))
check("1 hien_thi sai kieu -> vang", "hien_thi" not in kk(obj_k({"loai_cau": "data", "hien_thi": "ten"}), "x"))
# chua_hieu
r = kk(obj_k({"loai_cau": "data", "chua_hieu": [{"nguyen_van": "từ sáng giờ", "loai": "ky"},
                                                  {"nguyen_van": "hôm kia", "loai": "ky"},
                                                  {"nguyen_van": "EOLE", "loai": "bia"}]}), "lỗi từ sáng giờ trạm EOLE")
check("1 chua_hieu: chuoi con + loai trong danh muc", r.get("chua_hieu") == [{"nguyen_van": "từ sáng giờ", "loai": "ky"}], r)
# so: top / muc_tieu chi khi canh tu khoa; args la bo; from/to bo
r = kk(obj_k({"loai_cau": "data"}, tool="loi", args={"top": 5, "gia_tri": 50153, "from": "2026-10-01"}), "lỗi line 5 tháng 5")
check("1 top 5 khong canh 'top' -> bo; khoa la / from bo", r["args"] == {}, r["args"])
r = kk(obj_k({"loai_cau": "data"}, tool="loi", args={"top": 5}), "top 5 lỗi tháng 9")
check("1 top 5 canh 'top' -> giu", r["args"].get("top") == 5, r["args"])
r = hc.kiem_yeu_cau({"kind": "data", "phep_tinh": {"loai": "con_thieu_ke_hoach", "muc_tieu": 9}}, "mục tiêu 95% line 9")
check("1 muc_tieu 9 khong canh 'muc tieu' / % -> bo", "phep_tinh" not in r, r)
r = hc.kiem_yeu_cau({"kind": "data", "phep_tinh": {"loai": "con_thieu_ke_hoach", "muc_tieu": 95}}, "mục tiêu 95% line 9")
check("1 muc_tieu 95 canh 'muc tieu' -> giu", (r.get("phep_tinh") or {}).get("muc_tieu") == 95, r)
r = hc.kiem_yeu_cau({"kind": "data", "phep_tinh": {"loai": "con_thieu_ke_hoach", "muc_tieu": 90}}, "đạt 90% chưa")
check("1 muc_tieu 90 dinh % -> giu", (r.get("phep_tinh") or {}).get("muc_tieu") == 90, r)
r = hc.kiem_yeu_cau({"kind": "data", "args": {"top": 3}}, "상위 3 라인")
check("1 top ko '상위 3' -> giu", r["args"].get("top") == 3, r["args"])
# cum 2 ky tu nhan, 1 ky tu bo, nua tu bo
for g, giu in (("T9", True), ("Q4", True), ("어제", True), ("t", False), ("th", False)):
    r = kk(obj_k({"loai_cau": "data", "cum_ky_nguyen_van": g}), "sản lượng thang T9 Q4 어제")
    check("1 cum %r -> %s" % (g, giu), ("cum_ky_nguyen_van" in r) == giu, r)

# ================================================================ 2. 7 cau mau
MAU = [
    ("từ sáng giờ", obj_k({"loai_cau": "data", "chu_the": "san_xuat", "tham_chieu_cau_truoc": True,
                           "cum_ky_nguyen_van": "từ sáng giờ"}),
     lambda r: r["kind"] == "data" and r.get("tham_chieu_cau_truoc") is True and r.get("cum_ky_nguyen_van") == "từ sáng giờ"),
    ("serial qua trạm EOLE hôm nay", obj_k({"loai_cau": "data", "chu_the": "san_xuat", "chi_so": ["so_serial"],
                                           "doi_tuong": [{"nguyen_van": "EOLE", "loai": "tram"}],
                                           "cum_ky_nguyen_van": "hôm nay"}, tool="dem_serial"),
     lambda r: r.get("tool") == "dem_serial" and r.get("chi_so") == ["so_serial"]
     and r.get("doi_tuong") == [{"nguyen_van": "EOLE", "loai": "tram"}] and r.get("cum_ky_nguyen_van") == "hôm nay"),
    ("nhập mua hàng TMS tháng 10", obj_k({"loai_cau": "data", "chu_the": "san_xuat", "pham_vi": PV_OK,
                                         "nha_may_nguyen_van": "TMS", "cum_ky_nguyen_van": "tháng 10"},
                                        tool="nhap_kho", args={"factory": "FAC01"}),
     lambda r: r.get("tool") == "nhap_kho" and r.get("pham_vi") == PV_OK and r["args"].get("factory") == "FAC01"),
    ("vậy tuần này?", obj_k({"loai_cau": "data", "chu_the": "san_xuat", "tham_chieu_cau_truoc": True,
                             "cum_ky_nguyen_van": "tuần này", "pham_vi": {"loai_nhap": {"gia_tri": "mua"}}},
                            tool="nhap_kho"),
     lambda r: r.get("tham_chieu_cau_truoc") is True and r.get("cum_ky_nguyen_van") == "tuần này"
     and r.get("pham_vi") == {"loai_nhap": {"gia_tri": "mua"}}),
    ("hiển thị tên partner", obj_k({"loai_cau": "data", "chu_the": "san_xuat",
                                    "hien_thi": {"ten_ma": "ten", "cot": ["partner"]}}),
     lambda r: r.get("hien_thi") == {"ten_ma": "ten", "cot": ["partner"]}),
    ("bao nhiêu số serial được sản xuất hôm nay từng line",
     obj_k({"loai_cau": "data", "chu_the": "san_xuat", "chi_so": ["so_serial"], "chieu": ["line"],
            "cum_ky_nguyen_van": "hôm nay"}, tool="dem_serial"),
     lambda r: r.get("chi_so") == ["so_serial"] and r.get("chieu") == ["line"] and r.get("tool") == "dem_serial"),
    ("hướng dẫn trả hàng", obj_k({"loai_cau": "chat", "chu_the": "cach_dung"}, kind="chat"),
     lambda r: r["kind"] == "chat" and r["chu_the"] == "cach_dung"),
]
for cau, o, ok in MAU:
    r = kk(o, cau, {}, TRUOC if cau == "vậy tuần này?" else None)
    check("2 cau mau %r" % cau, bool(r) and ok(r), r)

# ================================================================ 3-4. so voi ban goc (tien trinh con)
CAU_SO = ["sản lượng TMS tháng 9", "lỗi top 5 line DJVN hôm qua", "tồn kho vật tư", "cảm ơn nhé", "OEE line 2 tuần này",
          "nhập mua hàng TMS tháng 10", "vì sao thấp vậy", "output of line 2 last month", "생산량 라인 2"]
LLM_JSON = [
    {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}},
    {"kind": "data", "tool": "loi", "args": {"factory": "DJVN", "top": 5, "group_by": ["line"]},
     "khung": {"loai_cau": "chat", "chu_the": "san_xuat", "chi_so": ["defect_qty"]}},       # khung.loai_cau KHAC kind
    {"kind": "data", "tool": "ton_kho", "args": {}, "missing": ["factory"]},
    {"kind": "chat", "khung": {"loai_cau": "data"}},                                         # khung.loai_cau KHAC kind
    {"kind": "data", "tool": "oee", "args": {"line": "2"}},
    {"kind": "data", "tool": "nhap_kho", "args": {"factory": "TMS"},
     "khung": {"loai_cau": "data", "pham_vi": PV_OK}},
    {"kind": "about_result"},
    {"kind": "data", "tool": "san_luong", "args": {"line": "2", "from": "2026-09-01", "to": "2026-09-30"}},
    {"kind": "data", "tool": "san_luong", "args": {}},
]
PROBE = r'''
import asyncio, hashlib, json, os, sys, logging
logging.disable(logging.CRITICAL)
sys.path.insert(0, os.getcwd())
from app.ai import groq_keys
from app.planner import tool_selector as ts
from app.planner.domain_registry import get_registry
inp = json.load(sys.stdin)
PAY = []
async def fake(payload, timeout=None):
    PAY.append(payload)
    return {"choices": [{"message": {"content": json.dumps(inp["llm"][len(PAY) - 1], ensure_ascii=False)},
                         "finish_reason": "stop"}]}
groq_keys.chat_async = fake
groq_keys.has_keys = lambda: True
ctx = {"factory_code": "TMS", "last_entity": "production", "last_time_from": "2026-09-01"}
plans = [asyncio.run(ts.select(c, dict(ctx), "vi")) for c in inp["cau"]]
R = get_registry()
s = json.dumps(PAY, ensure_ascii=False, sort_keys=True)
print(json.dumps({"sha": hashlib.sha256(s.encode("utf-8")).hexdigest(), "n": len(PAY),
                  "max_tokens": sorted({p.get("max_tokens") for p in PAY}),
                  "sys0": PAY[0]["messages"][0]["content"] if PAY else "",
                  "plans": plans, "metrics": [R.parse_metrics(c) for c in inp["cau"]],
                  "gb": [R.parse_group_by(c) for c in inp["cau"]]}, ensure_ascii=False, default=str))
'''


def chay(cay, khung=None):
    env = dict(os.environ)
    env.pop("HIEU_CAU_KHUNG", None)
    if khung is not None:
        env["HIEU_CAU_KHUNG"] = khung
    r = subprocess.run([sys.executable, "-c", PROBE], cwd=cay, input=json.dumps({"cau": CAU_SO, "llm": LLM_JSON}),
                       capture_output=True, text=True, timeout=300, env=env)
    if r.returncode != 0 or not r.stdout.strip():
        print("probe loi (%s, %s): %s" % (cay, khung, r.stderr[-600:]))
        return {}
    return json.loads(r.stdout.strip().splitlines()[-1])


tmp = tempfile.mkdtemp(prefix="sun_b655_")
try:
    arc = subprocess.run(["git", "archive", "--format=tar", GOC, "Backend/app"], cwd=ROOT, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(arc)) as tf:
        tf.extractall(tmp)
    goc = chay(os.path.join(tmp, "Backend"))
    check("3 probe ban goc chay (co cau di luat, khong goi LLM)", bool(goc) and 0 < goc.get("n", 0) <= len(CAU_SO), goc.get("n"))
    for che_do in (None, "tat", "TAT ", "xyz", ""):
        moi = chay(CAY, che_do)
        check("3 co %r: payload giong tung byte ban goc (sha)" % (che_do,), moi.get("sha") == goc.get("sha"),
              (moi.get("sha"), goc.get("sha")))
        check("3 co %r: max_tokens 512" % (che_do,), moi.get("max_tokens") == [512], moi.get("max_tokens"))
        check("3 co %r: plan y het ban goc" % (che_do,), moi.get("plans") == goc.get("plans"),
              [(a, b) for a, b in zip(moi.get("plans") or [], goc.get("plans") or []) if a != b][:2])
    check("3 ontology them khung: parse_metrics / parse_group_by nhu ban goc",
          moi.get("metrics") == goc.get("metrics") and moi.get("gb") == goc.get("gb"), (moi.get("metrics"), goc.get("metrics")))
    for che_do in ("bong", "bat"):
        moi = chay(CAY, che_do)
        check("4 co %s: cung JSON LLM -> plan nhu ban goc / che do tat" % che_do, moi.get("plans") == goc.get("plans"),
              [(a, b) for a, b in zip(moi.get("plans") or [], goc.get("plans") or []) if a != b][:2])
        check("4 co %s: max_tokens 1024" % che_do, moi.get("max_tokens") == [1024], moi.get("max_tokens"))
        s0 = moi.get("sys0") or ""
        check("4 co %s: prompt co luat khung + danh muc ontology, mau JSON cu dung dau" % che_do,
              "\"khung\"" in s0 and "loai_nhap=mua/san_xuat" in s0 and s0.startswith(goc.get("sys0", "")[:400])
              and goc.get("sys0", "").split("CONG CU:")[0] in s0, s0[:200])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ================================================================ 5-7. trong tien trinh: LLM gia + Redis gia
MEM = {}


async def rc_get(k):
    return MEM.get(k)


async def rc_set(k, v, ttl=None):
    MEM[k] = json.loads(json.dumps(v, default=str))
    return True


RC.get, RC.set = rc_get, rc_set
CALLS = []
TRA = {"v": None, "loi": None, "fr": "stop"}


async def fake_chat(payload, timeout=None):
    CALLS.append(payload)
    if TRA["loi"]:
        raise TRA["loi"]
    return {"choices": [{"message": {"content": TRA["v"]}, "finish_reason": TRA["fr"]}]}


groq_keys.chat_async = fake_chat
_has_real = groq_keys.has_keys
groq_keys.has_keys = lambda: True
CTX = {"factory_code": "TMS"}
JSON_KH = json.dumps({"kind": "data", "tool": "nhap_kho", "args": {"factory": "TMS"},
                      "khung": {"loai_cau": "data", "chu_the": "san_xuat", "pham_vi": PV_OK,
                                "cum_ky_nguyen_van": "tháng 10"}}, ensure_ascii=False)


def run(coro):
    return asyncio.run(coro)


os.environ["HIEU_CAU_KHUNG"] = "bong"
for ten, loi, ma in (("429 moi key", RuntimeError("Toan bo 3 key Groq dang bi gioi han (key som nhat con 40s): rate limit"),
                      "429"),
                     ("429 vong cuoi", RuntimeError("Groq that bai tren moi key: rate limit"), "429"),
                     ("timeout", RuntimeError("Khong goi duoc Groq: ReadTimeout: "), "timeout"),
                     ("TimeoutError", TimeoutError(), "timeout"),
                     ("HTTP 500", RuntimeError("Groq HTTP 500: x"), "loi_goi")):
    MEM.clear()
    TRA["loi"] = loi
    kq = run(ts.goi_tool_select("cau loi %s" % ten, CTX, "vi"))
    check("5 %s -> loi=%s, obj None" % (ten, ma), kq.get("loi") == ma and kq.get("obj") is None, kq)
    check("5 %s: select -> None nhu cu" % ten, run(ts.select("cau loi %s" % ten, CTX, "vi")) is None)
TRA["loi"] = None
TRA["v"] = "khong phai json"
kq = run(ts.goi_tool_select("json hong", CTX, "vi"))
check("5 JSON hong -> loi json_hong", kq.get("loi") == "json_hong", kq)
groq_keys.has_keys = lambda: False
CALLS.clear()
kq = run(ts.goi_tool_select("khong key", CTX, "vi"))
check("5 khong key -> loi khong_key, 0 LLM", kq.get("loi") == "khong_key" and not CALLS, kq)
groq_keys.has_keys = lambda: True

# finish_reason=length duoc dem
TRA["v"], TRA["fr"] = JSON_KH, "length"
d0 = ts.DEM_KHUNG["length"]
run(ts.goi_tool_select("dem length", CTX, "vi"))
check("5 finish_reason=length duoc dem", ts.DEM_KHUNG["length"] == d0 + 1, ts.DEM_KHUNG)
TRA["fr"] = "stop"

# 6. cache
MEM.clear()
CALLS.clear()
CAU6 = "nhập mua hàng TMS tháng 10"
async def select_va_khung(*a, **kw):
    """asyncio.run chay trong context SAO CHEP -> doc khung_luot ngay trong coroutine (nhu app doc trong request)."""
    p = await ts.select(*a, **kw)
    return p, ts.khung_luot()


async def goi_va_khung(*a):
    kq = await ts.goi_tool_select(*a)
    return kq, ts.khung_luot()


p1, k1 = run(select_va_khung(CAU6, CTX, "vi"))
check("6 luot dau: 1 LLM, plan nhap_kho, khung co pham_vi", len(CALLS) == 1 and (p1 or {}).get("tool") == "nhap_kho"
      and (k1 or {}).get("pham_vi") == PV_OK, (len(CALLS), p1, k1))
check("6 khung luu khoa 'khung:'", any(k.startswith(ts.KHUNG_CACHE_PREFIX) for k in MEM), list(MEM))
kq, kh = run(goi_va_khung(CAU6, CTX, "vi"))
check("6 cache hit: 0 LLM them, tu_cache, van co khung", len(CALLS) == 1 and kq.get("tu_cache") is True
      and (kq.get("khung") or {}).get("pham_vi") == PV_OK and (kh or {}).get("pham_vi") == PV_OK, kq)
check("6 cache hit: select tra dung plan", run(ts.select(CAU6, CTX, "vi")) == p1 and len(CALLS) == 1)
MEM.clear()
CALLS.clear()
kq = run(ts.goi_tool_select(CAU6, CTX, "vi"))
p2 = run(ts.select(CAU6, CTX, "vi", luot=kq))
check("6 select(luot=kq): khong goi LLM lan hai, plan nhu thuong", len(CALLS) == 1 and p2 == p1, (len(CALLS), p2))
p3 = run(ts.select(CAU6, CTX, "vi", luot={"obj": None, "loi": "429"}))
check("6 select(luot loi) -> None, 0 LLM", p3 is None and len(CALLS) == 1, (p3, len(CALLS)))
os.environ["HIEU_CAU_KHUNG"] = "tat"
MEM.clear()
CALLS.clear()
_, kh = run(select_va_khung(CAU6, CTX, "vi"))
check("6 co tat: khong luu khoa 'khung:', khung_luot None",
      not any(k.startswith(ts.KHUNG_CACHE_PREFIX) for k in MEM) and kh is None, list(MEM))
os.environ["HIEU_CAU_KHUNG"] = "bong"

# 7. hieu nang + ContextVar
dai = "sản lượng TMS tháng 10 " + "x" * 20000
o = json.loads(JSON_KH)
o["khung"]["doi_tuong"] = [{"nguyen_van": "x" * 150, "loai": "may"}] * 20
o["khung"]["chua_hieu"] = [{"nguyen_van": "x" * 199, "loai": "khac"}] * 20
t0 = time.perf_counter()
kk(o, dai, CTX)
hc.kiem_yeu_cau({"kind": "data", "args": {"top": 5}, "phep_tinh": {"loai": "con_thieu_ke_hoach", "muc_tieu": 9}},
                "top " * 5000 + "mục tiêu " * 2000 + "9 %")
check("7 cau 20.000 ky tu < 1 s", time.perf_counter() - t0 < 1.0, time.perf_counter() - t0)


async def hai_request():
    async def mot(cau, tre):
        await asyncio.sleep(tre)
        await ts.goi_tool_select(cau, CTX, "vi")
        await asyncio.sleep(0.05)
        return ts.khung_luot()

    TRA["v"] = JSON_KH
    MEM.clear()
    a = asyncio.create_task(mot(CAU6, 0))
    # request thu hai: JSON khong co khung -> khung_luot cua no None, khong lay khung cua request kia
    await asyncio.sleep(0.01)
    TRA["v"] = json.dumps({"kind": "chat"})
    b = asyncio.create_task(mot("chào bạn", 0))
    return await a, await b


ka, kb = run(hai_request())
check("7 ContextVar: request A giu khung cua A", (ka or {}).get("pham_vi") == PV_OK, ka)
check("7 ContextVar: request B khong lay khung cua A", kb is None, kb)
groq_keys.has_keys = _has_real
os.environ.pop("HIEU_CAU_KHUNG", None)

# ================================================================ 8. dot bien (chi o lan chay goc)
if not os.environ.get("B65_5_CAY") and fails:
    print("BO QUA dot bien: test goc dang HONG")
elif not os.environ.get("B65_5_CAY"):
    DOT_BIEN = {
        "1 bo kiem chuoi con pham_vi": ("app/planner/hieu_cau.py",
                                        'nv = _la_chuoi_con(gt.get("nguyen_van"), cau_chuan, cau_bo_dau)',
                                        'nv = gt.get("nguyen_van") if isinstance(gt.get("nguyen_van"), str) else None'),
        "2 khoa pham_vi ngoai ontology lot": ("app/planner/hieu_cau.py",
                                              "        if not isinstance(muc, dict) or not isinstance(gt, dict):\n"
                                              "            continue\n",
                                              "        if not isinstance(gt, dict):\n            continue\n"
                                              "        if not isinstance(muc, dict):\n"
                                              "            muc = {\"cong_cu\": [tool], \"gia_tri\": "
                                              "{str(gt.get(\"gia_tri\")).strip().lower(): 1}}\n"),
        "3 co tat ma prompt doi 1 byte": ("app/planner/tool_selector.py", 'if khung else "")', 'if khung else " ")'),
        "4 _validate doc khung.loai_cau": ("app/planner/tool_selector.py",
                                           'kind = str(obj.get("kind") or "").strip().lower()',
                                           'kind = str((obj.get("khung") if isinstance(obj.get("khung"), dict) else {})'
                                           '.get("loai_cau") or obj.get("kind") or "").strip().lower()'),
        "7 doi_tuong 50153 lot": ("app/planner/hieu_cau.py",
                                  "if not nv or loai not in loai_ok or _TOAN_SO.match(nv) or not any(c.isalpha() for c in nv):",
                                  "if not nv or loai not in loai_ok:"),
        "8 max_tokens 1024 khi co tat": ("app/planner/tool_selector.py", '"max_tokens": 1024 if che_do != "tat" else 512,',
                                         '"max_tokens": 1024,'),
    }
    for ten, (f, a, b) in DOT_BIEN.items():
        d = tempfile.mkdtemp(prefix="sun_b655_db_")
        try:
            shutil.copytree(os.path.join(BACKEND, "app"), os.path.join(d, "app"))
            p = os.path.join(d, f)
            src = open(p, encoding="utf-8").read()
            if src.count(a) != 1:
                check("8 dot bien %s: chuoi goc co dung 1 lan" % ten, False, src.count(a))
                continue
            open(p, "w", encoding="utf-8").write(src.replace(a, b))
            env = dict(os.environ, B65_5_CAY=d, B65_5_ROOT=ROOT)
            r = subprocess.run([sys.executable, os.path.abspath(__file__)], cwd=d, env=env, capture_output=True,
                               text=True, timeout=600)
            check("8 dot bien %s -> test do" % ten, r.returncode != 0 and "SAI " in r.stdout,
                  (r.returncode, r.stdout[-300:], r.stderr[-300:]))
        finally:
            shutil.rmtree(d, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
