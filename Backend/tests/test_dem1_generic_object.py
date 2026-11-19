# -*- coding: utf-8 -*-
"""DEM1-CUM-CHUNG-V1 (GS E136 viec 1) — phieu du_lieu con cum doi tuong
CHUNG sau buoc dien tu chu de du lieu thi phai hoi lai thieu doi tuong.

Ky vong (de bai + GS E136, viet bang loi):
- Phieu du_lieu (dang phieu moi) ma doi_tuong chi la cum chung (ten loai
  tu config + tu chi dinh / so dem tu config, _is_generic_object) va chu
  de du lieu truoc KHONG co doi tuong cung loai de dien -> phieu thanh
  hoi_lai thieu [doi_tuong]: kiem_khung tra None (hoi_lai khong co khung)
  va phieu bi ghi lai loai_cau=hoi_lai, missing=[doi_tuong]; ke hoach qua
  _validate la hoi lai (tool requires_one thi missing khoa cua tool, tool
  khac thi clarify).
- Chu de co doi tuong CUNG LOAI -> van dien nhu E117/E118 (khung data,
  phieu giu du_lieu).
- Cum co ten rieng -> khong doi duong cu.
- Dang khung cu (khong co loai_cau cap tren, hop dong cua test_b12_vet_v5)
  khong bi ghi lai.

Chay: python tests/test_dem1_generic_object.py (tu Backend). Phai DO tren
goc (cum chung khong chu de van ra khung data).
"""
import asyncio
import copy
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.hieu_cau import kiem_khung as _kk  # noqa: E402
from app.planner.ticket_adapter import to_legacy_obj  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


TRAM_NV = [{"nguyen_van": "tram han leadwire", "loai": "tram"}]
CTX_TRAM = {"factory_code": "TMS",
            "data_topic": {"last_entity": "serial_count", "doi_tuong": TRAM_NV}}
CTX_KHONG = {"factory_code": "TMS"}


def _ticket(tool="dem_serial", doi_tuong=None, tham_chieu="cau_truoc", chi_so=None):
    return {"loai_cau": "du_lieu", "cong_cu": tool,
            "chi_so": chi_so if chi_so is not None else ["so_serial"],
            "doi_tuong": doi_tuong or [], "tham_chieu": tham_chieu, "thieu": []}


def _run(ticket, cau, ctx):
    legacy = to_legacy_obj(copy.deepcopy(ticket))
    return legacy, _kk(legacy, cau, dict(ctx))


def _plan(legacy, cau, ctx):
    return ts._validate(ts._normalize_llm_obj(copy.deepcopy(legacy)), dict(ctx), None, cau)


# --- 1. Cum chung, khong chu de -> hoi_lai thieu doi_tuong (vi / en / ko) ----
CASES_HOI_LAI = [
    ("vi may", "máy đó hôm nay quét được bao nhiêu serial ?",
     [{"nguyen_van": "máy đó", "loai": "may"}], "dem_serial", None),
    ("vi tram, tool khong requires_one", "sản lượng của trạm này hôm nay là bao nhiêu ?",
     [{"nguyen_van": "trạm này", "loai": "tram"}], "san_luong", ["san_luong"]),
    ("en machine", "how many serials did this machine scan today ?",
     [{"nguyen_van": "this machine", "loai": "may"}], "dem_serial", None),
    ("ko equipment", "이 설비가 오늘 스캔한 시리얼은 몇 개예요 ?",
     [{"nguyen_van": "이 설비", "loai": "may"}], "dem_serial", None),
]
for _name, _cau, _dt, _tool, _cs in CASES_HOI_LAI:
    _legacy, _kh = _run(_ticket(tool=_tool, doi_tuong=_dt, chi_so=_cs), _cau, CTX_KHONG)
    check("%s: khung None (hoi_lai)" % _name, _kh is None, _kh)
    check("%s: phieu ghi lai hoi_lai" % _name, _legacy.get("loai_cau") == "hoi_lai", _legacy.get("loai_cau"))
    check("%s: missing [doi_tuong]" % _name, _legacy.get("missing") == ["doi_tuong"], _legacy.get("missing"))
# Ke hoach dau cuoi: dem_serial -> data thieu [may]; san_luong -> clarify.
_legacy, _ = _run(_ticket(doi_tuong=[{"nguyen_van": "máy đó", "loai": "may"}]),
                  "máy đó hôm nay quét được bao nhiêu serial ?", CTX_KHONG)
check("args: cum chung khong con la equipment", "equipment" not in (_legacy.get("args") or {}), _legacy.get("args"))
_p = _plan(_legacy, "máy đó hôm nay quét được bao nhiêu serial ?", CTX_KHONG)
check("plan dem_serial: thieu [may]", bool(_p) and _p.get("missing") == ["may"], _p)
_legacy, _ = _run(_ticket(tool="san_luong", chi_so=["san_luong"],
                          doi_tuong=[{"nguyen_van": "trạm này", "loai": "tram"}]),
                  "sản lượng của trạm này hôm nay là bao nhiêu ?", CTX_KHONG)
_p = _plan(_legacy, "sản lượng của trạm này hôm nay là bao nhiêu ?", CTX_KHONG)
check("plan san_luong: clarify", bool(_p) and _p.get("kind") == "clarify", _p)

# --- 2. Chu de cung loai -> van dien (B166 giu dat) ---------------------------
_legacy, _kh = _run(_ticket(doi_tuong=[{"nguyen_van": "trạm này", "loai": "tram"}]),
                    "vậy sản lượng của trạm này cũng không hỗ trợ hả ?", CTX_TRAM)
check("topic cung loai: khung data", bool(_kh) and _kh.get("kind") == "data", _kh)
check("topic cung loai: dien tram cua chu de", bool(_kh) and _kh.get("doi_tuong") == TRAM_NV,
      (_kh or {}).get("doi_tuong"))
check("topic cung loai: phieu giu du_lieu", _legacy.get("loai_cau") == "du_lieu", _legacy.get("loai_cau"))

# --- 3. Chu de khac loai -> khong dien duoc -> hoi_lai ------------------------
_legacy, _kh = _run(_ticket(doi_tuong=[{"nguyen_van": "máy đó", "loai": "may"}]),
                    "máy đó hôm nay quét được bao nhiêu serial ?", CTX_TRAM)
check("topic khac loai: khung None", _kh is None, _kh)
check("topic khac loai: phieu hoi_lai thieu doi_tuong",
      _legacy.get("loai_cau") == "hoi_lai" and _legacy.get("missing") == ["doi_tuong"], _legacy)

# --- 4. Ten rieng -> khong doi -------------------------------------------------
_legacy, _kh = _run(_ticket(doi_tuong=[{"nguyen_van": "máy CNC-05", "loai": "may"}]),
                    "máy CNC-05 hôm nay quét được bao nhiêu serial ?", CTX_KHONG)
check("ten rieng: khung data nhu cu", bool(_kh) and _kh.get("kind") == "data", _kh)
check("ten rieng: phieu giu du_lieu", _legacy.get("loai_cau") == "du_lieu", _legacy.get("loai_cau"))

# --- 5. Khong noi tiep cau truoc, cum chung, khong chu de -> van hoi_lai ------
_legacy, _kh = _run(_ticket(doi_tuong=[{"nguyen_van": "máy đó", "loai": "may"}], tham_chieu="khong"),
                    "máy đó hôm nay quét được bao nhiêu serial ?", CTX_KHONG)
check("luot dau cum chung: khung None", _kh is None, _kh)
check("luot dau cum chung: phieu hoi_lai", _legacy.get("loai_cau") == "hoi_lai", _legacy.get("loai_cau"))

# --- 6. Dang khung cu (hop dong v5): khong bi ghi lai --------------------------
_obj_cu = {"kind": "data", "tool": "dem_serial", "args": {},
           "khung": {"loai_cau": "data", "chu_the": "san_xuat",
                     "chi_so": ["so_luot_quet"],
                     "doi_tuong": [{"nguyen_van": "1 trạm", "loai": "tram"}],
                     "tham_chieu_cau_truoc": True, "thoi_gian": {"kieu": "khong_co"}}}
_kh = _kk(copy.deepcopy(_obj_cu), "vậy sản lượng của 1 trạm cũng không hỗ trợ hả ?", dict(CTX_KHONG))
check("dang cu: khung giu nguyen cum", bool(_kh) and _kh.get("doi_tuong") == [{"nguyen_van": "1 trạm", "loai": "tram"}], _kh)

# --- 7. Muc helper --------------------------------------------------------------
_o = {"loai_cau": "du_lieu", "missing": []}
check("helper: cum chung -> True + ghi lai",
      hc._ask_back_for_generic_object(_o, {"doi_tuong": [{"nguyen_van": "máy đó", "loai": "may"}]}) is True
      and _o.get("loai_cau") == "hoi_lai" and _o.get("missing") == ["doi_tuong"], _o)
_o = {"loai_cau": "du_lieu", "missing": []}
check("helper: ten rieng -> False",
      hc._ask_back_for_generic_object(_o, {"doi_tuong": [{"nguyen_van": "máy CNC-05", "loai": "may"}]}) is False
      and _o.get("loai_cau") == "du_lieu", _o)
_o = {"loai_cau": "du_lieu", "missing": [], "args": {"equipment": "máy đó", "factory": "TMS"}}
check("helper: go args suy tu cum chung, giu args khac",
      hc._ask_back_for_generic_object(_o, {"doi_tuong": [{"nguyen_van": "máy đó", "loai": "may"}]}) is True
      and _o.get("args") == {"factory": "TMS"}, _o)
_o = {"loai_cau": "hoi_lai", "missing": ["doi_tuong"]}
check("helper: phieu hoi_lai san -> False (giu _object_only_clarify)",
      hc._ask_back_for_generic_object(_o, {"doi_tuong": [{"nguyen_van": "máy đó", "loai": "may"}]}) is False, _o)

# --- 8. V2: phieu hoi_lai + cum chung -> giu hoi_lai thieu doi tuong ---------
def _ticket_clarify(tool="dem_serial", doi_tuong=None, tham_chieu="khong", chi_so=None):
    return {"loai_cau": "hoi_lai", "cong_cu": tool,
            "chi_so": chi_so if chi_so is not None else ["so_serial"],
            "doi_tuong": doi_tuong or [], "tham_chieu": tham_chieu, "thieu": ["doi_tuong"]}


def _plan_select(ticket, cau, ctx):
    # Ca duong tool_selector.select nhu san xuat: kiem_khung truoc (nhu
    # goi_tool_select), roi select voi luot={obj} co san, khong goi LLM.
    legacy = to_legacy_obj(copy.deepcopy(ticket))
    kh = _kk(legacy, cau, dict(ctx))
    luot = {"obj": copy.deepcopy(legacy), "loi": None}
    if kh:
        luot["khung"] = kh
    _old_enabled = ts.ENABLED
    _old_khung = ts.khung_luot()
    ts.ENABLED = True
    ts._khung_luot.set(kh)
    try:
        return asyncio.run(ts.select(cau, dict(ctx), luot=luot))
    finally:
        ts.ENABLED = _old_enabled
        ts._khung_luot.set(_old_khung)


CASES_CLARIFY_GENERIC = [
    ("v2 vi may", "máy đó hôm nay quét được bao nhiêu serial ?",
     [{"nguyen_van": "máy đó", "loai": "may"}]),
    ("v2 en machine", "how many serials did this machine scan today ?",
     [{"nguyen_van": "this machine", "loai": "may"}]),
    ("v2 ko equipment", "이 설비가 오늘 스캔한 시리얼은 몇 개예요 ?",
     [{"nguyen_van": "이 설비", "loai": "may"}]),
]
for _name, _cau, _dt in CASES_CLARIFY_GENERIC:
    _legacy, _kh = _run(_ticket_clarify(doi_tuong=_dt), _cau, CTX_KHONG)
    check("%s: khung None" % _name, _kh is None, _kh)
    check("%s: phieu giu hoi_lai, missing giu [doi_tuong] khong dich (V3)" % _name,
          _legacy.get("loai_cau") == "hoi_lai" and _legacy.get("missing") == ["doi_tuong"], _legacy)
    check("%s: args khong con equipment tu cum chung" % _name,
          "equipment" not in (_legacy.get("args") or {}), _legacy.get("args"))
    check("%s: khung phieu khong con muc doi_tuong chung" % _name,
          not (_legacy.get("khung") or {}).get("doi_tuong"), _legacy.get("khung"))
    _p = _plan_select(_ticket_clarify(doi_tuong=_dt), _cau, CTX_KHONG)
    _p_rong = _plan_select(_ticket_clarify(doi_tuong=[]), _cau, CTX_KHONG)
    check("%s: plan qua select == phieu doi_tuong rong cung hinh dang (V3)" % _name,
          _p == _p_rong, (_p, _p_rong))
    check("%s: plan qua select khong phai data (V3)" % _name,
          bool(_p) and _p.get("kind") != "data", _p)

# V3 them ca: hoi_lai cum chung + tool co requires_one + khong chu de
# -> plan qua select KHONG phai data, bang dung phieu doi_tuong rong.
_p = _plan_select(_ticket_clarify(doi_tuong=[{"nguyen_van": "máy đó", "loai": "may"}]),
                  "máy đó hôm nay quét được bao nhiêu serial ?", CTX_KHONG)
_p_rong = _plan_select(_ticket_clarify(doi_tuong=[]),
                       "máy đó hôm nay quét được bao nhiêu serial ?", CTX_KHONG)
check("v3 requires_one khong chu de: plan khong phai data", bool(_p) and _p.get("kind") != "data", _p)
check("v3 requires_one khong chu de: plan == phieu doi_tuong rong", _p == _p_rong, (_p, _p_rong))

# Dang quyet duoc (manh noi tiep): phieu cum chung == phieu doi_tuong rong
_p_chung = _plan_select(_ticket_clarify(doi_tuong=[{"nguyen_van": "máy đó", "loai": "may"}],
                                        tham_chieu="cau_truoc"), "máy đó", CTX_KHONG)
_p_rong = _plan_select(_ticket_clarify(doi_tuong=[], tham_chieu="cau_truoc"), "máy đó", CTX_KHONG)
check("v3 manh noi tiep: plan cum chung == plan doi_tuong rong qua select",
      _p_chung == _p_rong, (_p_chung, _p_rong))

# hoi_lai cum chung, tool khong requires_one -> plan clarify
_legacy, _kh = _run(_ticket_clarify(tool="san_luong", chi_so=["san_luong"],
                                    doi_tuong=[{"nguyen_van": "trạm này", "loai": "tram"}]),
                    "sản lượng của trạm này hôm nay là bao nhiêu ?", CTX_KHONG)
_p = _plan(_legacy, "sản lượng của trạm này hôm nay là bao nhiêu ?", CTX_KHONG)
check("v2 hoi_lai tram chung san_luong: plan clarify", bool(_p) and _p.get("kind") == "clarify", _p)

# hoi_lai cum chung noi tiep cau truoc, chu de khong dien duoc -> van thieu
_legacy, _kh = _run(_ticket_clarify(doi_tuong=[{"nguyen_van": "máy đó", "loai": "may"}],
                                    tham_chieu="cau_truoc"),
                    "máy đó hôm nay quét được bao nhiêu serial ?", CTX_KHONG)
check("v2 hoi_lai noi tiep cum chung: khung None", _kh is None, _kh)
_p = _plan_select(_ticket_clarify(doi_tuong=[{"nguyen_van": "máy đó", "loai": "may"}],
                                  tham_chieu="cau_truoc"),
                  "máy đó hôm nay quét được bao nhiêu serial ?", CTX_KHONG)
_p_rong = _plan_select(_ticket_clarify(doi_tuong=[], tham_chieu="cau_truoc"),
                       "máy đó hôm nay quét được bao nhiêu serial ?", CTX_KHONG)
# E300 (E637): the live select returns the ask-back as a data plan with missing ['may'],
# not a clarify plan; both sides are that same plan, so equality alone passed while the
# kind check failed. The meaning kept: the turn still asks back for the machine.
check("v3 hoi_lai noi tiep cum chung: plan == phieu doi_tuong rong qua select",
      _p == _p_rong and bool(_p) and _p.get("kind") == "data" and _p.get("missing") == ["may"],
      (_p, _p_rong))
# E300 reverse: an empty-object continuation still asks back for the machine.
check("v3 nguoc: phieu doi_tuong rong noi tiep van hoi lai may",
      bool(_p_rong) and _p_rong.get("kind") == "data" and _p_rong.get("missing") == ["may"], _p_rong)

# hoi_lai + ten rieng -> giu duong cu (args giu, plan data khong missing)
_legacy, _kh = _run(_ticket_clarify(doi_tuong=[{"nguyen_van": "máy CNC-05", "loai": "may"}]),
                    "máy CNC-05 hôm nay quét được bao nhiêu serial ?", CTX_KHONG)
check("v2 hoi_lai ten rieng: args giu equipment",
      (_legacy.get("args") or {}).get("equipment") == "máy CNC-05", _legacy.get("args"))
_p = _plan(_legacy, "máy CNC-05 hôm nay quét được bao nhiêu serial ?", CTX_KHONG)
check("v2 hoi_lai ten rieng: plan data khong missing nhu cu",
      bool(_p) and _p.get("kind") == "data" and not _p.get("missing"), _p)

# hoi_lai cum chung noi tiep + chu de CUNG LOAI -> van dien (B166 giu)
_legacy, _kh = _run(_ticket_clarify(doi_tuong=[{"nguyen_van": "trạm này", "loai": "tram"}],
                                    tham_chieu="cau_truoc"),
                    "trạm này hôm nay quét được bao nhiêu serial ?", CTX_TRAM)
check("v2 hoi_lai topic cung loai: khung data dien tram chu de",
      bool(_kh) and _kh.get("kind") == "data" and _kh.get("doi_tuong") == TRAM_NV, _kh)
_p = ts._validate(ts._normalize_llm_obj(copy.deepcopy(_legacy)), dict(CTX_TRAM), _kh,
                  "trạm này hôm nay quét được bao nhiêu serial ?")
check("v2 hoi_lai topic cung loai: plan data khong missing",
      bool(_p) and _p.get("kind") == "data" and not _p.get("missing"), _p)

# Muc helper V2
_o = {"loai_cau": "hoi_lai", "tool": "dem_serial", "missing": ["doi_tuong"], "args": {"equipment": "máy đó", "factory": "TMS"}}
_f = {"doi_tuong": [{"nguyen_van": "máy đó", "loai": "may"}]}
check("helper v3: hoi_lai cum chung -> True + go args, bo muc khung, missing giu [doi_tuong]",
      hc._keep_ask_back_for_generic_object(_o, _f) is True
      and _o.get("args") == {"factory": "TMS"} and _o.get("missing") == ["doi_tuong"] and not _f.get("doi_tuong"), _o)
_o = {"loai_cau": "hoi_lai", "missing": ["doi_tuong"], "args": {"equipment": "máy CNC-05"}}
check("helper v2: ten rieng -> False, args giu",
      hc._keep_ask_back_for_generic_object(_o, {"doi_tuong": [{"nguyen_van": "máy CNC-05", "loai": "may"}]}) is False
      and _o.get("args") == {"equipment": "máy CNC-05"}, _o)
_o = {"loai_cau": "du_lieu", "missing": ["doi_tuong"], "args": {"equipment": "máy đó"}}
check("helper v2: phieu du_lieu -> False (duong V1 rieng)",
      hc._keep_ask_back_for_generic_object(_o, {"doi_tuong": [{"nguyen_van": "máy đó", "loai": "may"}]}) is False, _o)

# --- 9. SUA (GS E484 (a)/(b)): generic object + known tool -----------------
# Hand tickets in du_lieu shape, as in probe2_select.py (KHOANH): kiem_khung
# rewrites them to hoi_lai missing [doi_tuong], then select() decides.
# (a) needs the frame to still name the generic object, so these cases use
# _ticket (du_lieu); (b) also covers the hoi_lai shape, so that case uses
# _ticket_clarify. Red on base: (a) -> clarify [topic]; (b) -> clarify [topic].
_OBJECT_ARG_KEYS = ("equipment", "line", "process", "model", "code", "stock")


def _factory_wide(plan, tool):
    # Factory-wide scope marker: a data plan for the tool, factory in args,
    # no object filter arg. The factory already reaches the answer through
    # the existing machinery (response_blocks._source_block factory+scope;
    # synthesis.resolved_ticket_summary "nha may %(factory)s").
    _args = (plan or {}).get("args") or {}
    return (bool(plan) and plan.get("kind") == "data" and plan.get("tool") == tool
            and _args.get("factory") == "TMS"
            and not any(_args.get(_k) for _k in _OBJECT_ARG_KEYS)
            and not (plan.get("missing") or []))


# (a) ton_kho + bare kind word (vi / en / ko) -> data/ton_kho factory-wide
for _name, _cau, _dt in [
    ("sua vi ton_kho/kho", "tồn kho trong kho là bao nhiêu ?",
     [{"nguyen_van": "kho", "loai": "kho"}]),
    ("sua en ton_kho/stock", "how much stock is there ?",
     [{"nguyen_van": "stock", "loai": "kho"}]),
    ("sua ko ton_kho/changgo", "\ucc3d\uace0\uc5d0 \uc7ac\uace0\uac00 \uc5bc\ub9c8\ub098 \uc788\uc5b4\uc694 ?",
     [{"nguyen_van": "\ucc3d\uace0", "loai": "kho"}]),
]:
    _p = _plan_select(_ticket(tool="ton_kho", chi_so=["ton_kho"], doi_tuong=_dt), _cau, CTX_KHONG)
    check("%s: data ton_kho factory-wide" % _name, _factory_wide(_p, "ton_kho"), _p)

# (a) san_luong + bare kind word (vi / en / ko) -> data/san_luong factory-wide
for _name, _cau, _dt in [
    ("sua vi san_luong/line", "sản lượng của line hôm nay là bao nhiêu ?",
     [{"nguyen_van": "line", "loai": "line"}]),
    ("sua en san_luong/line", "how much did the line produce today ?",
     [{"nguyen_van": "line", "loai": "line"}]),
    ("sua ko san_luong/line", "\ub77c\uc778\uc758 \uc624\ub298 \uc0dd\uc0b0\ub7c9\uc740 \uc5bc\ub9c8\uc608\uc694 ?",
     [{"nguyen_van": "\ub77c\uc778", "loai": "line"}]),
]:
    _p = _plan_select(_ticket(tool="san_luong", chi_so=["san_luong"], doi_tuong=_dt), _cau, CTX_KHONG)
    check("%s: data san_luong factory-wide" % _name, _factory_wide(_p, "san_luong"), _p)

# (b) dem_serial + tram (vi / en / ko), hoi_lai shape -> clarify missing [may], never topic
for _name, _cau, _dt in [
    ("sua vi dem_serial/tram", "trạm hôm nay quét được bao nhiêu serial ?",
     [{"nguyen_van": "trạm", "loai": "tram"}]),
    ("sua en dem_serial/station", "how many serials did the station scan today ?",
     [{"nguyen_van": "station", "loai": "tram"}]),
    ("sua ko dem_serial/station", "\uc2a4\ud14c\uc774\uc158\uc774 \uc624\ub298 \uc2a4\uce94\ud55c \uc2dc\ub9ac\uc5bc\uc740 \uba87 \uac1c\uc608\uc694 ?",
     [{"nguyen_van": "\uc2a4\ud14c\uc774\uc158", "loai": "tram"}]),
]:
    _p = _plan_select(_ticket_clarify(doi_tuong=_dt), _cau, CTX_KHONG)
    check("%s: clarify missing [may]" % _name, bool(_p) and _p.get("kind") == "clarify" and _p.get("missing") == ["may"], _p)
    check("%s: no topic" % _name, bool(_p) and "topic" not in (_p.get("missing") or []), _p)

# (b) du_lieu shape keeps the old path: _validate translates to data missing [may]
_legacy, _ = _run(_ticket(doi_tuong=[{"nguyen_van": "trạm", "loai": "tram"}]),
                  "trạm hôm nay quét được bao nhiêu serial ?", CTX_KHONG)
_p = _plan(_legacy, "trạm hôm nay quét được bao nhiêu serial ?", CTX_KHONG)
check("sua vi dem_serial/tram du_lieu: _validate thieu [may]", bool(_p) and _p.get("missing") == ["may"], _p)

# (a) gate: a kind word WITH a determiner still points at one object -> ask back
_p = _plan_select(_ticket(tool="san_luong", chi_so=["san_luong"],
                          doi_tuong=[{"nguyen_van": "trạm này", "loai": "tram"}]),
                  "sản lượng của trạm này hôm nay là bao nhiêu ?", CTX_KHONG)
check("sua: kind word + determiner -> still clarify", bool(_p) and _p.get("kind") == "clarify", _p)

# Real code keeps the old path through select()
_p = _plan_select(_ticket(doi_tuong=[{"nguyen_van": "TMS-022-0001", "loai": "may"}]),
                  "máy TMS-022-0001 hôm nay quét được bao nhiêu serial ?", CTX_KHONG)
check("sua: real machine code -> data keeps equipment",
      bool(_p) and _p.get("kind") == "data" and (_p.get("args") or {}).get("equipment") == "TMS-022-0001", _p)

print("DEM1_GENERIC_OBJECT: %d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
