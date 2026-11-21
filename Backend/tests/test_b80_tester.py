"""B80 tester S1t — ca pha cho khoa loc phan trang / state / order va _la_loi_ke_lai. 0 Groq / MES / DB.
Chay: python tests/test_b80_tester.py (tu Backend). Khong ghi dia."""
import copy
import io
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
for _k, _v in {"BACKEND": "groq", "API_KEYS": "khoa-thu-b80t", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
               "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
               "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
               "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b80:x@127.0.0.1:1/khong_co"}.items():
    os.environ.setdefault(_k, _v)

from datetime import datetime, timedelta, timezone  # noqa: E402
import app.app as A  # noqa: E402
from app.ai import nguong_gia_dinh as NG  # noqa: E402
from app.dw import gio_vn  # noqa: E402

# E881B: fixed clock (same pattern as tests/test_32r_acceptance.py:123).
# The top-N plan cases below ask for September, but with no frame reconcile
# drops the period and the engine defaults to the current month-to-date,
# which the open-period cut then trims at the working day (before 06:00 VN
# the working day is yesterday, so the cut marker _open_period_cut appears
# and the narrow-filter check fails). Pinning the shared clock after 06:00
# keeps the working day equal to the calendar day, so no cut happens.
VN = timezone(timedelta(hours=7))
PINNED_NOW = datetime(2026, 11, 20, 10, 30, tzinfo=VN)


class Clock:
    """Fixed clock through the single shared source (gio_vn.bay_gio)."""

    real = gio_vn.bay_gio
    now = PINNED_NOW

    @classmethod
    def on(cls, now=PINNED_NOW):
        cls.now = now
        gio_vn.bay_gio = lambda n=None: cls.now if n is None else cls.real(n)

    @classmethod
    def off(cls):
        gio_vn.bay_gio = cls.real


Clock.on()

fails = 0
n_ca = 0
B = {"factoryCode": "FAC01", "from": "2026-09-01", "to": "2026-09-30"}


def check(ten, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", ten, "->", repr(got)[:200])


def hep(**kw):
    return A._khoa_loc_hep(dict(B, **kw))


# --- 1. page / pageNumber: chi {0, 1, "", None} (va chuoi so tuong duong) la trung lap
for key in ("page", "pageNumber", "PAGE", "PageNumber"):
    for v in (0, 1, "0", "1", " 1 ", "01", "+1", "", "  ", None):
        check("page %s=%r trung lap" % (key, v), hep(**{key: v}) == [], hep(**{key: v}))
    for v in (1.0, 0.0, True, False, -1, 2, "2", 1000, "abc", "1.0", float("nan"), float("inf"), [1], {"a": 1}, b"1", "١٠"):
        check("page %s=%r hep" % (key, v), hep(**{key: v}) == [key], hep(**{key: v}))
# --- 2. offset
for v in (0, "0", "", None):
    check("offset=%r trung lap" % (v,), hep(offset=v) == [])
for v in (1, "1", -1, 1000, 0.0, True, False, "x", float("nan")):
    check("offset=%r hep" % (v,), hep(offset=v) == ["offset"], hep(offset=v))
# --- 3. size / pageSize / limit >= 1000 trung lap; con lai hep
for key in ("size", "pageSize", "limit", "SIZE", "PageSize", "Limit"):
    for v in (1000, 1001, 5000, 10 ** 9, "1000", " 5000 ", "", None):
        check("%s=%r trung lap" % (key, v), hep(**{key: v}) == [], hep(**{key: v}))
    for v in (999, 1, 0, -1, -5000, "999", "-1000", 1e3, 1000.0, "1e3", "1000.0", float("nan"), float("inf"), True, False,
              "abc", [1000], {"n": 1000}, b"1000", 999.99):
        check("%s=%r hep" % (key, v), hep(**{key: v}) == [key], hep(**{key: v}))
# so khong lo -> khong crash, hep
check("size 5000 chu so -> hep", hep(size="9" * 5000) in ([], ["size"]))
# --- 4. state / order
for key in ("state", "STATE", "order", "Order"):
    for v in ("OPEN", 0, 1, "1", False, True, ["a"]):
        check("%s=%r hep" % (key, v), hep(**{key: v}) == [key], hep(**{key: v}))
    for v in ("", "  ", None, [], {}):
        check("%s=%r rong" % (key, v), hep(**{key: v}) == [])
# --- 5. nhieu khoa phan trang cung luc: bao dung khoa hep, sap xep
check("nhieu khoa", hep(page=1, limit=10, offset=0, size=5000, state="x") == ["limit", "state"], hep(page=1, limit=10, state="x", size=5000))
check("loc la None/list/str khong dict", all(A._khoa_loc_hep(x) == [] for x in (None, [], "x", 5)))
# khoa orderBy/sort van trung lap (co dinh B80 khong doi)
check("sort/orderBy van trung lap", hep(sort="a", orderBy="b", sortBy="c", sortOrder="d") == [])

# --- 6. plan that "top N" offline: limit khong lot vao filters -> van co lich su
from app.planner import tool_selector as TS  # noqa: E402
from app.planner.decision_engine import DecisionEngine  # noqa: E402
for txt in ("top 5 line OEE thấp nhất TMS tháng 9", "top 3 lỗi nhiều nhất TMS tháng 9", "top 5 line sản lượng cao nhất TMS tháng 9"):
    ent, tool = (("oee", "oee") if "OEE" in txt else ("defect", "loi") if "lỗi" in txt else ("production", "san_luong"))
    plan = {"kind": "data", "tool": tool, "entity": ent,
            "args": {"factory": "TMS", "group_by": ["line"], "from": "2026-09-01", "to": "2026-09-30", "top": 5}}
    try:
        plan = TS.reconcile_with_text(plan, txt, {})
        ep = DecisionEngine().decide(copy.deepcopy(TS.to_semantic_plan(plan, txt)))
        check("top-N %r: filters khong co khoa hep" % txt, A._khoa_loc_hep(ep.get("filters")) == [], ep.get("filters"))
    except Exception as e:  # noqa: BLE001
        check("top-N %r dung plan duoc" % txt, False, repr(e))

# --- 7. b2 _la_loi_ke_lai theo lop
def luu(cau):
    l = NG.phan_tich(cau)
    return bool(l and l.get("loai") == "dat" and not A._la_loi_ke_lai(cau, NG._chuan))


for c in ("sếp bảo target OEE 90%", "SẾP BẢO TARGET OEE 90%", "Sếp bảo target OEE 90%.", "sep bao target OEE 90%",
          "giám đốc muốn ngưỡng OEE 90%", "quản lý cho biết target OEE 90%", "trưởng line nói target OEE 90%"):
    check("b2 ke lai %r -> khong luu" % c, not luu(c))
for c in ("đặt ngưỡng OEE 90%", "dat nguong OEE 90%", "Đặt target OEE 90%", "target OEE 90%", "Set OEE target to 90%",
          "OEE 목표를 90%로 설정", "sếp bảo anh lưu ngưỡng OEE 90%", "sếp bảo đặt target OEE 90%",
          "sếp bảo hãy đặt target OEE 90%", "sếp nói: đặt target OEE 90% nhé", "sếp bảo ngưỡng OEE 90%, đặt giúp anh",
          "giám đốc bảo mình đặt ngưỡng OEE 90%", "sếp yêu cầu đặt ngưỡng OEE 90%", "sếp yêu cầu, đặt ngưỡng 90%"):
    check("b2 lenh that %r -> van luu (hoac hoi_lai), khong bi bat nham" % c, not A._la_loi_ke_lai(c, NG._chuan))
# khong phai chuoi / rong / rat dai / chuan nem loi: khong crash, False
for x in (None, "", "   ", 0, ["sếp bảo"], "sếp bảo " * 500):
    try:
        A._la_loi_ke_lai(x, NG._chuan)
        check("b2 dau vao la %r khong crash" % (str(x)[:20],), True)
    except Exception as e:  # noqa: BLE001
        check("b2 dau vao la %r khong crash" % (str(x)[:20],), False, repr(e))


def _no(_):
    raise RuntimeError("x")


check("b2 ham chuan nem loi -> False", A._la_loi_ke_lai("sếp bảo target OEE 90%", _no) is False)
# cau hoi (khong phai lenh dat) khong bi anh huong: phan_tich tra None
for c in ("sếp hỏi OEE TMS tháng 9 có đạt target 90% không", "OEE TMS tháng 9 bao nhiêu?"):
    l = NG.phan_tich(c)
    check("b2 cau hoi %r khong luu" % c, not (l and l.get("loai") == "dat"), l)

# --- 8. templates.yaml that: moi fixed_params phan trang trung lap; moi pageSize/size >= 1000 (khong mat lich su duong thuong)
import yaml  # noqa: E402
with open(os.path.join(os.path.dirname(__file__), "..", "app", "config", "templates.yaml"), encoding="utf-8") as f:
    _raw = f.read()
sizes = [int(m) for m in re.findall(r"^\s*(?:pageSize|size):\s*(\d+)\s*$", _raw, re.M)]
check("templates.yaml co pageSize/size", len(sizes) >= 8, sizes)
check("templates.yaml moi pageSize/size >= 1000", all(s >= 1000 for s in sizes), sorted(set(sizes)))
check("templates.yaml moi pageNumber/page = 0", all(int(m) == 0 for m in re.findall(r"^\s*(?:pageNumber|page):\s*(-?\d+)\s*$", _raw, re.M)))

Clock.off()
print("DAT — 0 loi / %d ca" % n_ca if not fails else "HONG — %d loi / %d ca" % (fails, n_ca))
sys.exit(1 if fails else 0)
