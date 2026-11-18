# -*- coding: utf-8 -*-
"""E624 detail real path (GS E612 / E624): one fake LLM ticket carrying
the top-level boolean `detail` travels the whole real path, with NO
manual re-attach of the flag.

    ticket (detail: true, tham_chieu cau_truoc, tool dem_serial)
      -> ticket_adapter.to_legacy_obj   (detail should land in args)
      -> hieu_cau.kiem_khung            (frame args, _KHOA_ARGS has detail)
      -> tool_selector.select           (plan args, _validate keeps detail)
      -> app.py dem_serial branch       (service gets args = plan args)
      -> dem_serial_service.chay        (args.detail is True -> liet_ke)

The service side is faked by recording the exact args dict app.py would
hand to dem_serial_service.chay (app.py builds {"args": plan["args"]});
no MES call is made. Every other step is real code.

Finding on the base commit: the path is BROKEN at the FIRST step.
ticket_adapter has no `detail` handling at all (grep count 0): neither
_build_args nor _build_frame copies the ticket's top-level detail, so
the legacy obj carries no detail in args or frame, kiem_khung and
_validate never see it, and the plan reaches dem_serial with no detail
key -- the service counts only, exactly the 17/11 chat failure. The
downstream steps are intact (proven by probe: a legacy obj with
args.detail=True keeps it through kiem_khung and select). The
expectations below come from the brief, so the detail-true cases fail
on the base commit: they are the proof for CAN-S2, not a test bug
(same pattern as test_e624_dims_mode_real_path). V2 fix: _build_args
copies the ticket's detail into the legacy args when it is the bool
True and the chosen tool allows the detail arg.

Cases are hand-written phrasings in vi / en / ko, none copied from any
real chat sentence. Korean strings are unicode escapes.

Run: python tests/test_e624_detail_real_path.py (from Backend).
Last line "DAT - 0 loi / N ca" or "HONG - M loi / N ca".
"""
import asyncio
import copy
import io
import os
import sys
import types as _types

os.environ["TOOL_SCHEMA_ENABLED"] = "true"
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "REDIS_ENABLED": "false"})

# groq_keys.py is absent from this cut package (pre-existing; test_410a
# stubs it the same way). The stub only supplies import-time names; the
# selector call is answered by _fake_selector, every other LLM call raises.
async def _stub_async(payload, timeout=None, *a, **k):
    raise RuntimeError("e624 detail: no LLM call except tool selection")


_stub = _types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: True
_stub.chat_async = _stub_async
_stub.chat_sync = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("e624 detail: no sync LLM call"))
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub

import _fake_selector as fs  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

FAILS = []
TOTAL = [0]


def check(name, got, want):
    TOTAL[0] += 1
    if got != want:
        FAILS.append("%s: got %r want %r" % (name, got, want))

EMPTY_TIME = {k: "" for k in (
    "kieu", "nguyen_van", "don_vi", "vi_tri", "so_nguyen_van", "ngay_nguyen_van",
    "thang_nguyen_van", "nam_nguyen_van", "bat_dau", "ket_thuc", "gio_bat_dau_nguyen_van",
    "gio_ket_thuc_nguyen_van", "ca_nguyen_van", "tu_nguyen_van", "den_nguyen_van")}
BASE = {"loai_cau": "du_lieu", "cong_cu": "dem_serial", "chi_so": ["so_serial"], "y_dinh": "",
        "nha_may": "", "nha_may_nguyen_van": "", "doi_tuong": [], "pham_vi": [], "chia_theo": [],
        "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
        "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
        "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []}, "tham_chieu": "", "thieu": [],
        "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}
WIN = dict(EMPTY_TIME, kieu="trong_ngay", nguyen_van="tu 8 gio den 10 gio", vi_tri="nay",
           bat_dau="gio", ket_thuc="gio", gio_bat_dau_nguyen_van="8 gio",
           gio_ket_thuc_nguyen_van="10 gio")
NO_TIME = dict(EMPTY_TIME, kieu="khong_co")
CTX = {"factory_code": "FAC01"}
CUR = {"tk": None}
fs.install(lambda q: CUR["tk"])


def ticket(**kw):
    t = copy.deepcopy(BASE)
    t.update(kw)
    return t


def run_turn(sentence, tk, locale="vi"):
    """One turn through the real path. Returns observations: adapter args
    detail, frame args detail, plan, and the args the fake service
    received (exactly what app.py passes for a dem_serial plan:
    plan["args"]; None when the plan is not dem_serial)."""
    obj = ta.to_legacy_obj(copy.deepcopy(tk))
    adapter_detail = (obj.get("args") or {}).get("detail")
    frame = kiem_khung(obj, sentence, dict(CTX))
    frame_detail = ((frame or {}).get("args") or {}).get("detail")
    CUR["tk"] = tk
    plan = asyncio.run(ts.select(sentence, dict(CTX), locale)) or {}
    svc_args = plan.get("args") if plan.get("tool") == "dem_serial" else None
    print("CASE ticket detail=%r tool=%r ref=%r | adapter args detail=%r | frame args detail=%r "
          "| plan tool=%r args=%r | service detail=%r"
          % (tk.get("detail"), tk.get("cong_cu"), tk.get("tham_chieu") or None,
             adapter_detail, frame_detail, plan.get("tool"), plan.get("args"),
             (svc_args or {}).get("detail") if svc_args is not None else None))
    return {"adapter_detail": adapter_detail, "frame_detail": frame_detail,
            "plan": plan, "svc_args": svc_args}


# --- previous turn (fake record): one dem_serial count, 1 machine + window.
Q_COUNT = "hom nay tu 8 gio den 10 gio may plasma 1 dem duoc bao nhieu serial"
prev = run_turn(Q_COUNT, ticket(doi_tuong=[{"loai": "may", "nguyen_van": "may plasma 1"}],
                                thoi_gian=WIN))
check("prev-tool", prev["plan"].get("tool"), "dem_serial")
check("prev-equipment", (prev["plan"].get("args") or {}).get("equipment"), "MAY PLASMA 1")
check("prev-window", bool((prev["plan"].get("args") or {}).get("time_window")), True)
check("prev-no-detail", (prev["svc_args"] or {}).get("detail"), None)

# --- follow-up: detail true, vi / en / ko -> listing key must reach the service.
FU = [
    ("fu-vi", "cho xem tung con serial mot luot di", "vi"),
    ("fu-en", "list every single serial one by one please", "en"),
    ("fu-ko", "\uc2dc\ub9ac\uc5bc \ubaa9\ub85d\uc744 \uc804\ubd80 \ubcf4\uc5ec\uc918", "ko"),
]
for name, sentence, locale in FU:
    r = run_turn(sentence, ticket(tham_chieu="cau_truoc", detail=True, thoi_gian=NO_TIME), locale)
    check(name + "-adapter", r["adapter_detail"], True)
    check(name + "-frame", r["frame_detail"], True)
    check(name + "-tool", r["plan"].get("tool"), "dem_serial")
    check(name + "-service-detail", (r["svc_args"] or {}).get("detail"), True)

# --- follow-up: detail false / missing -> exactly the root behaviour (count only).
base = run_turn(FU[0][1], ticket(tham_chieu="cau_truoc", thoi_gian=NO_TIME))
for name, kw in (("fu-false", {"detail": False}), ("fu-missing", {})):
    r = run_turn(FU[0][1], ticket(tham_chieu="cau_truoc", thoi_gian=NO_TIME, **kw))
    check(name + "-tool", r["plan"].get("tool"), "dem_serial")
    check(name + "-service-detail", (r["svc_args"] or {}).get("detail"), None)
    check(name + "-same-as-root", r["plan"].get("args"), base["plan"].get("args"))

# --- detail true but another tool -> nothing new switches on for dem_serial.
r = run_turn("san luong hom nay cua nha may la bao nhieu",
             ticket(cong_cu="san_luong", chi_so=["actual_production_qty"], detail=True,
                    thoi_gian=NO_TIME))
check("other-tool-not-dem-serial", r["plan"].get("tool") != "dem_serial", True)
check("other-tool-no-service", r["svc_args"], None)
# san_luong DOES allow detail in tools.yaml (it lists single orders), so
# the adapter copies the flag for it too; the not-allowed gate is pinned
# by the oee case below, whose tool has no detail arg at all.
check("other-tool-adapter", r["adapter_detail"], True)

# --- detail true + a tool that does not allow detail -> not in args.
r = run_turn("oee hom nay cua nha may la bao nhieu",
             ticket(cong_cu="oee", chi_so=["oee"], detail=True, thoi_gian=NO_TIME))
check("oee-adapter", r["adapter_detail"], None)

# --- detail as a string / int is not the bool True -> never in args.
for name, bad in (("fu-str", "true"), ("fu-int", 1)):
    r = run_turn(FU[0][1], ticket(tham_chieu="cau_truoc", detail=bad, thoi_gian=NO_TIME))
    check(name + "-adapter", r["adapter_detail"], None)
    check(name + "-service-detail", (r["svc_args"] or {}).get("detail"), None)

# --- first turn: detail true + machine + window in the SAME ticket.
# Brief: record the actual behaviour. On the base commit the plan keeps
# the machine and the window but drops detail, so the service would
# count only -- the checks below pin the brief behaviour (detail on).
first = run_turn(Q_COUNT, ticket(doi_tuong=[{"loai": "may", "nguyen_van": "may plasma 1"}],
                                 thoi_gian=WIN, detail=True))
check("first-tool", first["plan"].get("tool"), "dem_serial")
check("first-equipment", (first["plan"].get("args") or {}).get("equipment"), "MAY PLASMA 1")
check("first-window", bool((first["plan"].get("args") or {}).get("time_window")), True)
check("first-adapter", first["adapter_detail"], True)
check("first-frame", first["frame_detail"], True)
check("first-service-detail", (first["svc_args"] or {}).get("detail"), True)

# --- first turn in en / ko: same ticket shape, detail must also land.
FIRST_I18N = [
    ("first-en", "today from 8 to 10 how many serials did plasma machine 1 count", "en"),
    ("first-ko", "\uc624\ub298 8\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0 \uc2dc\ub9ac\uc5bc \uba87 \uac1c", "ko"),
]
for name, sentence, locale in FIRST_I18N:
    r = run_turn(sentence, ticket(doi_tuong=[{"loai": "may", "nguyen_van": "may plasma 1"}],
                                  thoi_gian=WIN, detail=True), locale)
    check(name + "-adapter", r["adapter_detail"], True)
    check(name + "-frame", r["frame_detail"], True)
    check(name + "-service-detail", (r["svc_args"] or {}).get("detail"), True)

if FAILS:
    print("HONG - %d loi / %d ca" % (len(FAILS), TOTAL[0]))
    for fail in FAILS:
        print("  SAI: " + fail)
else:
    print("DAT - 0 loi / %d ca" % TOTAL[0])
