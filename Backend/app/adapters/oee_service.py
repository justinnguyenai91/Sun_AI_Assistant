"""
OEE / loss-time data service (adapter: "oee").

Combines four MES objects into loss-time and OEE views using the conventions
approved by the customer on 2026-08-21:
  - work-calendar/search        -> planned working minutes, grain process x date x shift
                                   (workTime already excludes rest time)
  - production/search-v2        -> LINE loss records (lossTime in SECONDS), grain workStation/process
  - loss-time/machine/search-v2 -> MACHINE loss records (lossTime in SECONDS), grain equipment
  - equipment-id/search-v2      -> machine master: equipment -> line / process
  - productionOrder/search      -> planQty theo planDate; tactTime (sec/unit) theo prodOrderNo
  - production-result/details/search (B08d, ScreenId PP01010101, displayType=actual,
                                   finalYn=Y, reflect=Y) -> tung luot quet o process cuoi:
                                   actualDate (= ngay san xuat, ca dem 00-06h VN thuoc ngay
                                   truoc), lineCode, prodOrderNo, serialQty, tactTime
  - process-defect/search-v2    -> defect qty (QC module) for Quality

Formulas (approved):
  OA  = (working - line_loss) / working
  OP  = sum(scan_qty * tactTime_PO / 60) / operating_minutes
  OQ  = (scan_qty - defect) / scan_qty
  OEE = OA * OP * OQ
B08d: san luong (actual_qty) = tong serialQty luot quet cuoi theo NGAY QUET (actualDate),
giong kho (fact_production_scan) — khong con dung actualQty cua lenh gan vao planDate
(lenh ke hoach 30/08 quet 02/09 truoc day bi don het vao 30/08 -> OP ngay lech). Tu 28/09
MES sua: displayType=actual loc from/to theo actualDate (displayType=plan loc theo planDate)
-> goi dung ky hoi, van loc lai actualDate phong thu (dong lech ngay chi dem vao log).
plan_qty van theo planDate; loi van theo defectDate.
Luot quet khong co tact -> OP cua nhom de trong (khong doan); du lieu quet / loi bi cat
-> OP/OQ de trong. OEE thang da dong so doc kho (B09), khong di duong nay.
Quyen MES can cho view oee: MD01010203, PP02030101, PP01010101, PP03020304.
Rules: machine loss is NOT added to line loss; working time is taken at process
grain (machine -> its process calendar; line -> per line x date x shift, deduped
across processes).

Views (fixed_params.view): loss_machine | loss_line | oee
Group dims supported: line, shift, equipment, process, month
"""
import math
import os
import re
import json
import time
import logging
import asyncio
import weakref
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple


from . import auth_plan, data_notes, mes_cau_hinh, mes_gateway, mes_token, phan_trang
from .errors import MesAuthError, la_loi_cau_hinh, la_loi_token
from app.dw import gio_vn  # B61: 'hom nay' la ngay VN, may 113 chay UTC
from app.planner import chi_so  # B65-1: OA / OP / OQ / OEE mot nguon cho moi duong
from app.ai import khung_tra_loi as ktl  # BAI56: moi cau ghi chu vi/en/ko nam o khung_tra_loi

logger = logging.getLogger(__name__)

# BAI 54 v4: token nguoi hoi KHONG con chep vao ContextVar rieng cua service (_REQ_TOKEN): ai dang hoi chi lay tu
# auth_plan (khai bao cua yeu cau), header Authorization dung o auth_plan.authorization.

CACHE_TTL = int(os.getenv("OEE_CACHE_TTL", "600"))
PAGE_SIZE = mes_cau_hinh.PAGE_SIZE  # one shared constant (mes_cau_hinh)
SCREEN_IDS = {
    "/work-calendar/search": "MD01010203",
    "/loss-time/machine/search-v2": "PP04010201",
    "/production/search-v2": "PP02030101",
    "/equipment-id/search-v2": "MD01040102",
    "/productionOrder/search": "PP01010101",
    "/process-defect/search-v2": "PP03020304",
    "/production-result/details/search": "PP01010101",
}
SCAN_PATH = "/production-result/details/search"
# Tham do 27/09: endpoint tra data la LIST, khong co totalElements/totalPages; MES BO QUA page/size
# (size=5000 va size=1000 deu tra du 4.295 dong TMS 01..02/08) -> mot lan goi la du, khong bi cat.
# Tu 28/09 (MES sua theo de nghi chu SP) displayType=actual loc from/to theo actualDate: dieu phoi
# kiem TMS 03/08 -> 18.964 dong, actualDate toan 08-03, planDate 08-01/03/04/07.


# B09d3: nhom duoc tren kho. Ca (kho ghi ma, API ghi ten) va cong doan (lich theo cong doan chua doi chieu) -> API.
DW_LOSS_DIMS = frozenset(("line", "equipment", "month"))
# B09d4: bang gop OEE chi co line x ngay -> nhom ca (va moi chieu khac) di API.
DW_OEE_DIMS = frozenset(("line", "month", "date"))


class _Rows(list):
    """Danh sach ban ghi kem so trang bi cat (0 = du) de _load biet ma de trong OP/OQ."""
    truncated = 0


# B60: danh sach line san luong sat thuc te nam trong ontology.yaml (nghiep vu, chu SP doi thi sua yaml, khong sua ma).
_ONTOLOGY_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "ontology.yaml")
_LINE_TIN_CAY: Optional[Dict[str, frozenset]] = None


def _doc_line_tin_cay() -> Dict[str, frozenset]:
    """Read the line_san_luong_sat_thuc_te key once. Missing file or wrong
    type -> {} (every line falls into the 'lech gio' group — the cautious
    note, never claiming a line is trusted when the list cannot be read).
    A syntax error or duplicate key raises YamlChatLoi."""
    global _LINE_TIN_CAY
    if _LINE_TIN_CAY is None:
        out: Dict[str, frozenset] = {}
        try:
            from app.yaml_chat import YamlChatLoi, nap_chat

            with open(_ONTOLOGY_PATH, "r", encoding="utf-8") as f:
                doc = nap_chat(f) or {}
            raw = doc.get("line_san_luong_sat_thuc_te") if isinstance(doc, dict) else None
            if not isinstance(raw, dict):
                raise ValueError("line_san_luong_sat_thuc_te")
            for fac, lines in raw.items():
                if not isinstance(fac, str) or not isinstance(lines, list):
                    continue
                out[fac.strip().upper()] = frozenset(
                    x.strip().upper() for x in lines if isinstance(x, str) and x.strip())
        except YamlChatLoi:
            raise
        except Exception as e:
            logger.warning("[OEE] khong doc duoc danh sach line san luong sat thuc te (%s) -> coi moi line la lech gio",
                           type(e).__name__)
            out = {}
        _LINE_TIN_CAY = out
    return _LINE_TIN_CAY


def _line_tin_cay(factory: Optional[str]) -> frozenset:
    """Line sat thuc te cua nha may. Chuan hoa qua factory_registry (TMS / FAC01_CLOUD -> FAC01) vi yaml khoa theo ma MES."""
    from app.planner.factory_registry import api_code

    return _doc_line_tin_cay().get(api_code(factory), frozenset())


def _op_vuot(v: Any) -> bool:
    # B53c2 — DIEM CHAN DUY NHAT cho moi quyet dinh 'vuot 100%' (OP/OA/OEE/OQ, moi duong:
    # B60, kho, _view_oee): so sanh tren round(v, 2) — dung so nguoi dung thay tren dong.
    # OP 100,004 hien '100,00' thi khong goi la vuot. bool / chuoi / NaN / inf khong phai
    # so doc duoc -> khong ghi chu (va khong nem khi so sanh voi chuoi).
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    return math.isfinite(v) and round(v, 2) > 100.0


def _ghi_chu_op_line(rows: List[Dict[str, Any]], factory: Optional[str]) -> None:
    """B60 — luat chu SP 07/10 (b)(c): OP > 100 % -> MOT ghi chu moi nhom line, khong doi so. Line sat thuc te: lech la
    hiem (co the su co he thong); line khac + moi line DJVN: lech gio do in tem / quet. Ghi chu khong neu so OP (so da
    co trong bang va trong ghi chu cu); nhieu dong cung line (theo ngay / thang) chi neu line mot lan."""
    tin = _line_tin_cay(factory)
    sat: List[str] = []
    khac: List[str] = []
    khac_khong_ro = False
    seen = set()
    for r in rows or []:
        if not isinstance(r, dict) or not _op_vuot(r.get("op_pct")):
            continue
        ln = r.get("line")
        code = ln.strip() if isinstance(ln, str) else ""
        if not code or code == "?":
            # Khong biet line -> khong the noi la line tin cay; van canh bao lech gio, khong bia ten line
            khac_khong_ro = True
            continue
        key = code.upper()
        if key in seen:
            continue
        seen.add(key)
        (sat if key in tin else khac).append(code)

    from app.planner.factory_registry import display_name

    fname = display_name(factory)

    def _ds(lines: List[str]) -> Any:
        shown = ", ".join(lines[:5])
        more = len(lines) - 5
        return lambda lg: shown + (ktl.cau("oee_them_line", lg, n=more) if more > 0 else "")

    if sat:
        data_notes.ghi_cau("oee_sat", f=fname, l=_ds(sat),
                           gop=_ly_do_gop("oee_gop_sat", list(sat)))  # B98 (c): ly do gop vao dong "Số vô lý" cung line
    if khac or khac_khong_ro:
        if khac:
            x = _lg("oee_khac_line", l=_ds(khac))
        else:
            x = _lg("oee_khac_dong")
        # lines rong (chi dong khong ro line) -> warnings() khong gop
        data_notes.ghi_cau("oee_khac", f=fname, x=x, gop=_ly_do_gop("oee_gop_khac", list(khac)))


def _shift_norm(name: Optional[str]) -> str:
    """Treat 'SHIFT 1 ( 12h)' and 'SHIFT 1' as the same shift for reporting."""
    return (name or "?").split("(")[0].strip().upper()

# PR-SCOPE: frame scope carried by the planner, same carrier order as wh_service
# (filters, then params, then the plan itself). Scope values are API codes from
# ontology khung.pham_vi gia_tri; the key name is resolved from the ontology.
def _scope_from_plan(plan: Any) -> Dict[str, Any]:
    """_scope dict from a plan, or {} when the frame carries no scope."""
    if not isinstance(plan, dict):
        return {}
    for src in (plan.get("filters"), plan.get("params") if isinstance(plan.get("params"), dict) else {}, plan):
        if isinstance(src, dict) and isinstance(src.get("_scope"), dict):
            return src["_scope"]
    return {}


# E312 (E554): which loss kind a question asks about is decided ONLY by
# ticket fields. Production loss and machine loss are mutually exclusive
# (kho-du-lieu-MES.md: production = a whole line stops, machine = one
# machine stops, never summed together), so the question text is never
# read here and there is no default kind. The ticket view decides
# first (templates.yaml declares fixed_params.view loss_machine /
# loss_line); only a view naming neither kind falls through to the
# other ticket fields.
_MACHINE_OBJECT_KINDS = frozenset(("may", "tram"))
_LINE_OBJECT_KINDS = frozenset(("line",))


def _loss_scope_from_plan(plan: Any, dims: Any, scope: Any) -> Optional[str]:
    """"machine" / "line" / None, from ticket fields only.

    The ticket view decides first: fixed_params.view loss_machine
    means machine loss, loss_line means line loss (the same view
    names execute() already uses). Only when the view names neither
    kind (e.g. oee) do the other ticket fields decide, in order: a
    resolved station / machine scope, a named equipment value in
    filters / args (station_query), group_by equipment, a
    khung.doi_tuong object of kind may / tram, then a line value in
    filters / args, group_by line, a khung.doi_tuong object of kind
    line. A machine signal wins when both kinds are present, as
    before. None means the ticket names neither kind, so the caller
    asks the user back.
    """
    if not isinstance(plan, dict):
        return None
    view = str((plan.get("fixed_params") or {}).get("view") or "")
    if view == "loss_machine":
        return "machine"
    if view == "loss_line":
        return "line"
    if isinstance(scope, dict) and scope.get("kind") == "scope":
        if scope.get("equipment_codes") or scope.get("station_codes"):
            return "machine"
    from app.adapters import station_scope as _ss
    if _ss.station_query(plan) is not None:
        return "machine"
    dim_list = [str(d) for d in (dims or [])]
    if "equipment" in dim_list:
        return "machine"
    khung = plan.get("khung") if isinstance(plan.get("khung"), dict) else {}
    items = khung.get("doi_tuong") if isinstance(khung.get("doi_tuong"), list) else []
    kinds = {str(it.get("loai") or "").strip()
             for it in items if isinstance(it, dict)}
    if kinds & _MACHINE_OBJECT_KINDS:
        return "machine"
    filters = plan.get("filters") if isinstance(plan.get("filters"), dict) else {}
    args = plan.get("args") if isinstance(plan.get("args"), dict) else {}
    for container in (filters, args):
        for key in ("line", "lineCode", "line_code"):
            value = container.get(key)
            if isinstance(value, str) and value.strip():
                return "line"
    if "line" in dim_list:
        return "line"
    if kinds & _LINE_OBJECT_KINDS:
        return "line"
    return None


_PHAM_VI_GIA_TRI: Optional[Dict[str, Any]] = None


def _pham_vi_gia_tri() -> Dict[str, Any]:
    """Ontology khung.pham_vi tables, read once (key -> {gia_tri: {name: API code}})."""
    global _PHAM_VI_GIA_TRI
    if _PHAM_VI_GIA_TRI is None:
        try:
            from app.yaml_chat import YamlChatLoi, nap_chat
            with open(_ONTOLOGY_PATH, "r", encoding="utf-8") as f:
                doc = nap_chat(f) or {}
            _PHAM_VI_GIA_TRI = (doc.get("khung") or {}).get("pham_vi") or {}
        except YamlChatLoi:
            raise
        except Exception:
            _PHAM_VI_GIA_TRI = {}
    return _PHAM_VI_GIA_TRI


def _scope_key(scope_key: str, api_code: Any) -> Optional[str]:
    """Key name of an ontology gia_tri API code, or None when unknown."""
    if api_code is None:
        return None
    values = (_pham_vi_gia_tri().get(scope_key) or {}).get("gia_tri") or {}
    for name, code in values.items():
        if code is not None and str(code) == str(api_code):
            return str(name)
    return None


def _shift_name_for_key(key: Optional[str]) -> Optional[str]:
    """MES shift name for an 8-hour shift key (ca_1 -> SHIFT 1). 12-hour and
    overtime keys have no distinct name in the loss data (_shift_norm merges
    the 12-hour name into the 8-hour one), so they return None."""
    if key in ("ca_1", "ca_2", "ca_3"):
        return "SHIFT " + key.split("_")[1]
    return None



def _month(d: Optional[str]) -> str:
    return str(d or "")[:7]


def _fmt_min(m: float, dec: str) -> str:
    """Phut lich cho ghi chu: 450.0 -> '450', 450.5 -> '450,5' (vi) / '450.5' (en)."""
    s = "%.1f" % m
    s = s[:-2] if s.endswith(".0") else s
    return s.replace(".", dec)


_LG = ("vi", "en", "ko")


def _dec(lg: str) -> str:
    """Dau thap phan theo ngon ngu: vi dau phay, en / ko dau cham (so trong ghi chu)."""
    return "," if ktl.ngon_ngu(lg) == 0 else "."


def _pc(v: float, lg: str) -> str:
    return ("%.2f" % v).replace(".", _dec(lg))


def _lg(ma: str, **kw: Any) -> Any:
    """Cau cua catalog khung_tra_loi thanh ham(lg): tham so la ham(lg) thi tinh theo tung ngon ngu."""
    return lambda lg: ktl.cau(ma, lg, **{k: (v(lg) if callable(v) else v) for k, v in kw.items()})


def _ba(fn: Any) -> Tuple[str, str, str]:
    """ham(lg) -> (vi, en, ko)."""
    return tuple(fn(g) for g in _LG)  # type: ignore[return-value]


def _ly_do_gop(ma: str, lines: List[str]) -> Dict[str, Any]:
    """Thong tin gop B98 (c): ly do theo line (vai "ly_do") voi van ban vi/en/ko lay tu catalog."""
    return {"vai": "ly_do", "lines": lines, "vi": ktl.cau(ma, "vi"), "en": ktl.cau(ma, "en"), "ko": ktl.cau(ma, "ko")}


def _tron2(v: Optional[float]) -> Optional[float]:
    return round(v, 2) if v is not None else None


def _am_vi_en(g: str, chi: str, v: Optional[float], phan: List[Tuple[str, float]], ds: List[Any]) -> None:
    """B65-1 vong sua (luat 5): OA / OQ tinh tu lich / phut dung / san luong / loi AM van hien so; them mot cau
    neu dung phan am de ghi chu. phan = [(ma cau ten phan, gia tri)]; chi cac phan < 0 duoc neu. ds nhan ham(lg)."""
    am = [(ma, x) for ma, x in phan if x < 0]
    if v is None or not am:
        return
    ds.append(lambda lg: ktl.cau("oee_am_dong", lg, g=g, chi=chi, v=_pc(v, lg), ds=", ".join(
        ktl.cau("oee_am_phan", lg, t=ktl.cau(ma, lg), x=_fmt_min(x, _dec(lg))) for ma, x in am)))


def _ghi_chu_am(ds: List[Any]) -> None:
    """Gop cac nhom co OA / OQ tinh tu so am thanh MOT ghi chu "Số vô lý", toi da 5 nhom nhu over_groups."""
    if not ds:
        return
    more = len(ds) - 5
    data_notes.ghi_cau("oee_vo_ly_am", x=lambda lg: "; ".join(f(lg) for f in ds[:5]) + (
        ktl.cau("oee_them_nhom", lg, n=more) if more > 0 else ""))


def _num(v: Any) -> Optional[float]:
    """So duong hoac None: tact 0 / rong / chuoi rac khong duoc coi la tact that.
    MUSE-C30: doc qua chi_so.so (mot nguon), chi giu ngu nghia rieng la > 0.
    """
    f = chi_so.so(v)
    return f if f is not None and f > 0 else None


# Luat chu SP 20/09 (kho-du-lieu-MES.md): doan dung am hoac dai hon 24 gio la loi he thong MES -> loai khoi bao cao.
# Cung nguong voi kho (core_40_loss.sql is_valid): dung 0 va dung 86400 giay VAN hop le.
_LOSS_MAX_SEC = 86400.0


def _loss_sec_ok(v: Any) -> Optional[float]:
    """lossTime (giay) hop le -> float; am, > 24 gio, rong, rac, bool, NaN/inf -> None.
    Truoc day None/rong bi tinh 0 phut va van +1 loss_count; kho coi NULL la khong hop le -> giong kho."""
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v.strip() if isinstance(v, str) else v)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(f) or f < 0 or f > _LOSS_MAX_SEC:
        return None
    return f


def _loss_raw(v: Any) -> Optional[float]:
    """So doc duoc cua mot doan bi loai (de cong phut vao ghi chu); rong / rac / NaN / inf -> None (khong cong)."""
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v.strip() if isinstance(v, str) else v)
    except (TypeError, ValueError, OverflowError):
        return None
    return f if math.isfinite(f) else None


def _ghi_chu_loss_bad(data: Dict[str, Any], scope: str, factory: str) -> None:
    """Ghi chu so doan dung bi loai cua DUNG scope dang hoi (dung may / dung line khong cong chung, luat chu SP).
    Goi o execute sau moi lan _load nen van con khi _fetch_all tra tu cache."""
    n, mins = (data.get("loss_bad") or {}).get(scope, (0, 0.0))
    if not n:
        return
    from app.planner.factory_registry import display_name
    fname = display_name(factory)
    kind = "oee_dung_may" if scope == "machine" else "oee_dung_line"
    data_notes.ghi_cau("oee_dung_khong_hl", f=fname, kind=lambda lg: ktl.cau(kind, lg), n=n,
                       m=lambda lg: _fmt_min(mins, _dec(lg)))


# Chuoi so luong chi nhan dang thap phan ASCII tron: float() cua Python con doc '1e3', '1_000',
# chu so Unicode ('٥') -> doan so, trai luat "khong doan"
_QTY_RE = re.compile(r"[+-]?[0-9]+(\.[0-9]+)?")


def _qty(v: Any) -> Optional[float]:
    """So luong luot quet: so / chuoi so ('5', ' 5 ', '5.0') -> float; bool, rong, rac, NaN/inf, qua lon -> None."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, str):
        v = v.strip()
        if not _QTY_RE.fullmatch(v):
            return None
    elif not isinstance(v, (int, float)):
        return None
    try:
        f = float(v)
    except (OverflowError, ValueError):
        return None  # vd so nguyen 10**400
    return f if math.isfinite(f) else None


# E928: the permanent per-instance cache is gone; the one shared TTL memo
# lives in app.ai.day_start (get/set/clear_cached_factory_day_start), so a
# factory that changes its start hour is picked up after the TTL instead of
# only after a restart.


def filter_loss_data(data, scope):
    """Keep only the loss rows of the resolved stations / machines (E46/E47).

    mc_loss rows carry an equipment code, line_loss rows a process code,
    defect rows a workstation code. A list whose rows carry none of its
    dimension at all is left alone (fail open, like apply_scope_filters):
    dropping it would turn "the source has no station column" into zero.
    """
    from app.adapters import station_scope as _ss
    if not isinstance(data, dict) or not isinstance(scope, dict) or scope.get("kind") != "scope":
        return data
    out = dict(data)
    if "mc_loss" in data:
        out["mc_loss"] = _ss.filter_rows(data.get("mc_loss") or [], scope,
                                         station_key="", equipment_key="equipment")
    if "line_loss" in data:
        out["line_loss"] = _ss.filter_rows(data.get("line_loss") or [], scope,
                                           station_key="", equipment_key="", process_key="process")
    if "defects" in data:
        out["defects"] = _ss.filter_rows(data.get("defects") or [], scope,
                                         station_key="workstation_code", equipment_key="")
    return out


def _is_station_scope(scope):
    """True when the resolved scope names stations, not only machines.
    station_codes alone cannot tell them apart: a machine scope also
    carries its parent station's code."""
    if not isinstance(scope, dict) or scope.get("kind") != "scope":
        return False
    return any(isinstance(n, dict) and n.get("node_type") == "work_station"
               for n in scope.get("nodes") or [])


def _is_machine_scope(scope):
    """True when the resolved scope names machines only (E959)."""
    if not isinstance(scope, dict) or scope.get("kind") != "scope":
        return False
    nodes = [n for n in scope.get("nodes") or [] if isinstance(n, dict)]
    return bool(nodes) and all(n.get("node_type") == "equipment_id" for n in nodes)


def _scope_station_nodes(scope):
    """Station nodes a scope answers with (E959): a machine scope's
    parent stations, a station scope's stations, else []."""
    parents = (scope or {}).get("parent_station_nodes")
    if isinstance(parents, list) and parents:
        return parents
    return [n for n in (scope or {}).get("nodes") or []
            if isinstance(n, dict) and n.get("node_type") == "work_station"]


def _station_names(scope):
    """Station names/codes of a scope, upper-cased (API scan rows carry
    the station NAME in 'workstation', B08d fixture). A machine scope
    joins on its parent station (E959)."""
    names = set()
    for n in _scope_station_nodes(scope):
        if not isinstance(n, dict) or n.get("node_type") != "work_station":
            continue
        for v in (n.get("name"), n.get("code")):
            if isinstance(v, str) and v.strip():
                names.add(v.strip().upper())
    return names


def _station_label(scope):
    """(name, code) of the first station node of a scope, or (None, None).
    The aggregate row of a station OEE names the station it is about
    (E942 V2, b3), using the existing row keys 'station' (station name,
    columns.py) and 'workstation_code' (station code, as on defect rows).
    A machine scope labels its parent station (E959)."""
    for n in _scope_station_nodes(scope):
        if not isinstance(n, dict) or n.get("node_type") != "work_station":
            continue
        name = str(n.get("name") or "").strip() or None
        code = str(n.get("code") or "").strip() or None
        return name, code
    return None, None


def _scope_has_station(scope):
    """True when a scope answers with station figures (E959): a station
    scope, or a machine scope with a parent station."""
    if _is_station_scope(scope):
        return True
    return _is_machine_scope(scope) and bool((scope or {}).get("parent_station_codes"))


def _station_filter_scope(scope):
    """Scope to filter OEE data with (E959): a machine scope filters
    machine loss by the parent station's machines, not only the named
    machine, so the station aggregate keeps every machine's loss."""
    if not _is_machine_scope(scope):
        return scope
    codes = scope.get("station_equipment_codes")
    if not codes:
        return scope
    out = dict(scope)
    out["equipment_codes"] = list(codes)
    return out


# E942 V3 (3): note when a station scope carries no machine list, so the
# station total can only count the machines that stopped in the period.
# Key proposed for ontology.yaml khung.cau_chung (S2 adds it at merge,
# GS E946) — the test monkeypatches ktl._CAU with the triple below;
# until the key exists, the guard skips the note instead of raising
# KeyError (ktl.cau raises for a missing key), numbers stay correct.
# vi: "Chưa rõ danh sách máy của trạm này: tổng OEE chỉ tính các máy đã dừng trong kỳ, máy không dừng có thể chưa được tính."
# en: "The station's machine list is not known: the OEE total only counts machines that stopped in the period; machines that did not stop may not be counted."
# ko: "이 스테이션의 설비 목록을 알 수 없습니다: OEE 합계는 해당 기간에 정지한 설비만 포함하며, 정지하지 않은 설비는 포함되지 않았을 수 있습니다."
_OEE_TRAM_THIEU_MAY = "oee_tram_thieu_may"


def _ghi_chu_tram_thieu_may() -> None:
    if _OEE_TRAM_THIEU_MAY in ktl._CAU:
        data_notes.ghi_cau(_OEE_TRAM_THIEU_MAY, dau=True)


def filter_oee_station_data(data, scope):
    """Keep only the OEE data of the resolved stations (E942/E943).
    Scans filter by the station NAME; machine loss by equipment code,
    line loss by process code and defects by workstation code (all
    through the shared filter_rows). Calendar minutes filter by the
    stations' process codes. When the scans carry no station field at
    all, the data is returned unchanged and the caller notes that the
    figures are line figures, not the station's.
    Returns (data, filtered): filtered is False when nothing could be
    filtered by station. A machine scope with a parent station filters
    to that station (E959)."""
    if not isinstance(data, dict) or not _scope_has_station(scope):
        return data, False
    scans = data.get("scans") or []
    if not any(isinstance(r, dict) and r.get("workstation") for r in scans):
        return data, False
    from app.adapters import station_scope as _ss
    out = dict(data)
    names = _station_names(scope)
    out["scans"] = [r for r in scans
                    if str(r.get("workstation") or "").strip().upper() in names]
    out = filter_loss_data(out, _station_filter_scope(scope))
    proc = {str(c).upper() for c in scope.get("process_codes") or []}
    if proc:
        out["cal_proc"] = {k: v for k, v in (data.get("cal_proc") or {}).items()
                           if str(k[0] or "").upper() in proc}
    return out, True


class OeeService:
    def __init__(self) -> None:
        self._cache: Dict[Tuple, Tuple[float, Any]] = {}
        # BAI 54 v7: URL MES doc o MOT noi (mes_cau_hinh, chung voi adapter + chot mang)
        from app.adapters import mes_cau_hinh
        self._base_urls = mes_cau_hinh.ban_do_url_nha_may(os.environ)
        try:
            self._defaults = json.loads(os.getenv("MES_FACTORY_DEFAULT_PARAMS") or "{}")
        except Exception:
            self._defaults = {}
        self._prefix = os.getenv("EXTERNAL_API_PREFIX", "/api/rest/v1")
        self._token = mes_token.dich_vu_token("oee", os.getenv("OEE_API_TOKEN") or os.getenv("EXTERNAL_API_TOKEN") or "")
        self._feature_code = os.getenv("OEE_FEATURE_CODE", "user.get")

    # ------------------------------------------------------------------ HTTP
    def _headers(self, path: str, token: Optional[str] = None) -> Dict[str, str]:
        return {
            "Authorization": auth_plan.authorization(self._token, token),  # BAI 54 v4: MOT ham dung header
            "FeatureCode": self._feature_code,
            "Feature-Code": self._feature_code,
            "ScreenId": SCREEN_IDS.get(path, "PP01010101"),
            "Accept": "application/json",
            "Referer": "http://113.161.32.179:9080/",
            "User-Agent": "Mozilla/5.0 (sun-mes-assistant)",
        }

    async def _fetch_all(self, factory: str, path: str, params: Dict[str, Any], token: Optional[str] = None) -> List[dict]:
        # Token khac nhau = pham vi quyen khac nhau -> khong duoc dung chung cache.
        # BAI 41 SUA: dung header TRUOC khi tra cache — token nguoi hoi co gui ma hong -> TokenHong, KHONG bao gio doc /
        # ghi cache khoa "-" (khoa "-" chi cua token dich vu khi nguoi hoi khong gui token). Khoa tinh tu token DA chuan
        # hoa ma header dung ("Bearer\tTOK-A" -> khoa cua TOK-A).
        # BAI 54 v4: khoa tu CUNG nguon voi header (token_nguoi_hoi = khai bao); chua khai / hong da nem o _headers.
        headers = self._headers(path, token)
        _tok = auth_plan.khoa_token(auth_plan.token_nguoi_hoi())  # None (dich vu) -> "-"
        key = (factory, path, json.dumps(params, sort_keys=True), _tok)
        now = time.time()
        # E941: a Factory Configuration read is not answer data — it only
        # supplies the day-start hour — so it must not mark the API origin.
        # The path check lives here, the one shared fetch entry point, so
        # both config callers (factory_start_hour and the
        # dem_serial_service fallback) are covered without touching them.
        from app.adapters import dem_serial_service as _dss_cfg
        is_config = path == _dss_cfg.FACTORY_CONFIG_PATH
        hit = self._cache.get(key)
        if hit and now - hit[0] < CACHE_TTL:
            data_notes.mark_fetch(hit[0])
            if not is_config:
                data_notes.mark_origin(data_notes.ORIGIN_API)
            if len(hit) > 2 and hit[2]:
                data_notes.mark_truncated(path, max(1, int(hit[2])), None,
                                          hit[3] if len(hit) > 3 else data_notes.REASON_CAP)
            return hit[1]
        base = (self._base_urls.get(factory.upper()) or os.getenv("EXTERNAL_API_BASE_URL") or "").rstrip("/")
        url = f"{base}{self._prefix}{path}"
        items: List[dict] = _Rows()
        max_pages = phan_trang.doc_tran_trang(os.getenv("MES_MAX_PAGES"))
        page = 0
        truncated = 0
        reason = data_notes.REASON_CAP
        tong = None  # B72b: totalPages lon nhat da doc o cac trang truoc
        while True:
            q = {**params, "page": page, "size": PAGE_SIZE}
            # E941: the gateway marks ORIGIN_API only for cacheable reads, so a
            # config read goes through uncacheable and never marks the origin;
            # this method's own cache above still applies to config reads.
            resp = await mes_gateway.request("GET", url, params=q, headers=headers, timeout=120, cacheable=not is_config)
            if resp.status_code in (401, 403, 601):
                raise mes_gateway.loi_quyen(resp, path)  # B93d: khong mang than MES vao thong diep loi
            if not 200 <= resp.status_code < 300:
                # B93b: MES/may B tra 404/5xx/599 -> HTTPStatusError co ma + URL (bo query) -> app.py tra cau B93
                # "MES chua tra duoc du lieu (loi N)" (truoc day 5xx thanh ConnectError -> cau "khong ket noi duoc",
                # giu cau do cho loi mang / timeout that). Trang sau loi cung nem: khong tra nua bang.
                logger.warning("[OEE] %s factory=%s trang %d: MES tra %d", path, factory, page, resp.status_code)
                raise mes_gateway.loi_http(resp.status_code, url, "GET", "MES %s tra ma %d" % (path, resp.status_code))
            d = resp.json()
            if isinstance(d, dict) and "data" not in d and "content" not in d:
                # B72b: body vo ngoai cung o trang giua ma cac trang truoc da bao con trang sau -> cat + ghi chu
                tong = phan_trang.doc_tong_nho(tong, d)
                if page > 0 and phan_trang.cat_giua(page, d, tong):
                    logger.warning("[OEE] %s factory=%s: trang %d body vo, tong trang da biet %d -> cat", path, factory, page, tong)
                    truncated = page + 1
                    reason = data_notes.REASON_UNREADABLE
                    data_notes.mark_truncated(path, page + 1, tong, data_notes.REASON_UNREADABLE)
                    break
                # Body la (vd {"status": ..., "message": ...}) khong phai ban ghi: truoc day bi nhet vao
                # danh sach nhu mot dong -> _load doc ra rong / sai am tham
                logger.warning("[OEE] %s factory=%s: body khong co data/content (khoa: %s) -> 0 dong",
                               path, factory, sorted(d)[:8])
                break
            data = d.get("data", d) if isinstance(d, dict) else d
            if data is None or (isinstance(data, list) and not data):
                # {"data": null} / []: MES khong co du lieu, khong phai mot ban ghi None. B72b: nhung neu cac
                # trang truoc da bao con trang sau thi day la trang hong giua chung -> cat + ghi chu
                if phan_trang.cat_giua(page, data, tong):
                    logger.warning("[OEE] %s factory=%s: trang %d rong, tong trang da biet %d -> cat",
                                   path, factory, page, tong)
                    truncated = page + 1
                    reason = data_notes.REASON_UNREADABLE
                    data_notes.mark_truncated(path, page + 1, tong, data_notes.REASON_UNREADABLE)
                break
            if isinstance(data, list):
                # Phan tu khong phai dict lam _load vang AttributeError o .get()
                items.extend(x for x in data if isinstance(x, dict))
                break
            content = data.get("content") if isinstance(data, dict) else None
            if not isinstance(content, list):
                tong = phan_trang.doc_tong_nho(tong, data)  # vo mang tp lon hon thi lay so do
                if phan_trang.cat_giua(page, data, tong):
                    # B72: vo trang giua chung (totalPages cho biet con trang sau) -> cat, khong tra nhu du
                    logger.warning("[OEE] %s factory=%s: trang %d la vo, totalPages cho biet con trang sau -> cat",
                                   path, factory, page)
                    truncated = page + 1
                    reason = data_notes.REASON_UNREADABLE
                    data_notes.mark_truncated(path, page + 1, tong, data_notes.REASON_UNREADABLE)
                    break
                # Bo han nhanh "ban ghi don trong data" (B08e1 vong 3): ca 7 endpoint OEE deu tra list hoac
                # trang co content; con vo trang ({}, {"totalPages": 0}, {"content": null}...) thi khong
                # phan biet duoc voi ban ghi -> nhet vao la scan_rows = 1, OP 0% gia + ghi chu "bo 1/1" sai
                logger.warning("[OEE] %s factory=%s: data khong co content dang list (%s) -> 0 dong",
                               path, factory, sorted(data)[:8] if isinstance(data, dict) else type(data).__name__)
                break
            items.extend(x for x in content if isinstance(x, dict))
            tp = phan_trang.doc_tong_trang(data.get("totalPages"))
            so = sum(1 for x in content if isinstance(x, dict))
            # B72b: trang rong khong mang totalPages thi dung tong da nho o trang truoc (trang co dong: giu luat cu)
            tong = phan_trang.doc_tong_nho(tong, data)
            if so == 0:
                tp = tong
            b = phan_trang.buoc_tiep(page, tp, so, max_pages, PAGE_SIZE)
            if b == "het":
                break
            if b == "tiep":
                page += 1
                continue
            if b == "tran":
                logger.warning("[OEE] %s: page cap %d hit, result truncated", path, max_pages)
                truncated = max_pages
                reason = data_notes.REASON_CAP
                data_notes.mark_truncated(path, max_pages, tp)
                break
            logger.warning("[OEE] %s factory=%s: khong doc duoc totalPages, trang day (%d dong) -> cat",
                           path, factory, so)
            truncated = page + 1
            reason = data_notes.REASON_UNREADABLE
            data_notes.mark_truncated(path, page + 1, tp, data_notes.REASON_UNREADABLE)
            break
        items.truncated = truncated
        self._cache[key] = (now, items, truncated, reason)
        logger.info(f"[OEE] {path} factory={factory} -> {len(items)} records")
        return items

    async def factory_start_hour(self, factory: str, token: Optional[str] = None) -> Optional[str]:
        """Production-day start hour 'HH:MM' of one factory from the MES
        Factory Configuration (GET /factory-configuration/search, row code
        ST00000001 'Factory Start Hour of Day', paramValue 'HH:MM:SS').
        Read once per factory and workday, in the shared TTL memo of
        app.ai.day_start; failures are not cached. None on any error or
        when the row is missing — callers fall back to the yaml default
        (dem_serial_service.factory_day_start)."""
        key = str(factory or "").strip().upper()
        from app.ai import day_start as _ds_memo

        cached = _ds_memo.get_cached_factory_day_start(self, key)
        if cached is not None:
            return cached[0]
        from app.adapters import dem_serial_service as _dss
        from app.planner.factory_registry import api_code

        mes_code = api_code(factory)
        fdef = self._defaults.get(key) or {}
        params = {"factoryCode": mes_code, "factoryPks": fdef.get("factoryPks") or f"{mes_code}-6"}
        try:
            items = await self._fetch_all(factory, _dss.FACTORY_CONFIG_PATH, params, token=token)
        except auth_plan.LOI_KHAI_BAO:
            raise
        except Exception as e:  # noqa: BLE001 — configuration is auxiliary: error -> caller fallback
            logger.info("[FactoryConfig] %s: could not read (%s)", factory, type(e).__name__)
            return None
        hour = _dss.parse_factory_start_hour(list(items or []))
        if hour:
            _ds_memo.set_cached_factory_day_start(self, key, (hour, _dss.SOURCE_FACTORY_CONFIG))
        return hour

    async def lich_hom_nay(self, factory: str, ngay_sx: Any, token: Optional[str] = None,
                       bao_loi: bool = False) -> Optional[Dict[str, Any]]:
        """B65-3: lich ca cua MOT ngay SX (lich_ca.doan_tu_api) cho du bao cuoi ca. Mot luot /work-calendar/search
        (from = to = ngay SX); cache cua _fetch_all khoa theo tham so nen ngay khac la khoa khac.
        Loi MES / thieu quyen MD01010203 / ngay rac -> None (nguoi goi noi ly do, khong du bao).
        bao_loi=True (B75, chi _nhip_cho_bang): MES loi -> {"_loi": "mes"}, MesAuthError -> {"_loi": "quyen"}
        thay cho None, de moc nhip ghi dung ly do; mac dinh False giu nguyen hanh vi cu."""
        from app.ai import lich_ca
        from app.planner.factory_registry import api_code

        d = lich_ca.doc_ngay(ngay_sx)
        if d is None or not factory:
            return None
        fdef = self._defaults.get(str(factory).upper()) or {}
        mes_code = api_code(factory)
        common = {"factoryCode": mes_code, "factoryPks": fdef.get("factoryPks") or f"{mes_code}-6"}
        try:
            items = await self._fetch_all(factory, "/work-calendar/search",
                                          {**common, "from": d.isoformat(), "to": d.isoformat()}, token=token)
        except auth_plan.LOI_KHAI_BAO:
            raise  # BAI 54 v4: chua khai / tron quyen la loi cua MA, khong phai "MES loi" -> noi len
            # BAI 54 v5: dung TRUOC MesAuthError: TokenHong (khai bao hong) la MesAuthError, dat sau thi bi doi thanh {'_loi': 'token'}
        except MesAuthError as e:
            # B62d: luong phu nen khong nem lai, chi ghi nhan token hay quyen de van hanh phan biet
            # B77: token het han / hong (la_loi_token: TokenHong, 401/601) != thieu quyen (403) -> ghi chu dung ly do
            # B82: 601 do FeatureCode / cau hinh Sun (la_loi_cau_hinh) KHONG phai token het han -> "mes" (loi he thong)
            _ld = "mes" if la_loi_cau_hinh(e) else ("token" if la_loi_token(e) else "quyen")
            logger.info("[LichCa] %s: MES tu choi (%s)", factory, _ld)
            return {"_loi": _ld} if bao_loi else None
        except Exception as e:  # noqa: BLE001 — du bao la phan phu, MES loi thi bo
            logger.warning("[LichCa] %s: khong lay duoc lich ca (%s)", factory, type(e).__name__)
            return {"_loi": "mes"} if bao_loi else None
        return lich_ca.doan_tu_api(list(items or []), d)

    # ------------------------------------------------------------------ loading
    async def _load(self, factory: str, date_from: str, date_to: str, need_scan: bool = True) -> Dict[str, Any]:
        fdef = self._defaults.get(factory.upper()) or {}
        # factory = routing key (TMS/FAC01_PROD/...); MES chỉ hiểu mã gốc FAC01/DJVN1.
        from app.planner.factory_registry import api_code
        mes_code = api_code(factory)
        fpks = fdef.get("factoryPks") or f"{mes_code}-6"
        common = {"factoryCode": mes_code, "factoryPks": fpks}
        rng = {"from": date_from, "to": date_to}
        d_from, d_to = str(date_from)[:10], str(date_to)[:10]

        async def _no_scan():
            return _Rows()

        # Luot quet nang (~1,5 KB/dong, khong phan trang) -> chi tai khi view oee can san luong
        scan_call = (self._fetch_all(factory, SCAN_PATH,
                                     {**common, "from": d_from, "to": d_to, "displayType": "actual",
                                      "finalYn": "Y", "reflect": "Y", "state": "RUNNING"})
                     if need_scan else _no_scan())
        cal, loss_line, loss_mc, equip, po, pdef, scan = await asyncio.gather(
            self._fetch_all(factory, "/work-calendar/search", {**common, **rng}),
            self._fetch_all(factory, "/production/search-v2", {**common, **rng}),
            self._fetch_all(factory, "/loss-time/machine/search-v2", {**common, **rng}),
            self._fetch_all(factory, "/equipment-id/search-v2", {**common, "state": "RUNNING"}),
            # factoryCode phai la MA MES (FAC01/DJVN1) nhu cac loi goi khac.
            # Dung khoa dinh tuyen (TMS/FAC01_CLOUD) o day khien MES tra ve 0 lenh
            # san xuat -> OP/OQ/OEE deu rong trong khi OA van co, rat kho phat hien.
            self._fetch_all(factory, "/productionOrder/search",
                            {**common, "factoryPk": fpks, "state": "RUNNING", **rng}),
            self._fetch_all(factory, "/process-defect/search-v2", {**common, **rng}),
            scan_call,
        )

        proc_line: Dict[str, str] = {}
        # calendar segments -> (process, date, shift) minutes (segments within a shift add up)
        cal_proc: Dict[Tuple[str, str, str], float] = defaultdict(float)
        cal_thieu = 0
        cal_tong = 0
        for it in cal:
            for s in it.get("workCalendarSummaryItem") or []:
                p = s.get("process") or {}
                pc = p.get("code")
                ln = (p.get("line") or {}).get("code")
                if pc and ln:
                    proc_line[pc] = ln
                if pc:
                    sh = _shift_norm((s.get("shift") or {}).get("name"))
                    m = chi_so.so(s.get("workTime"))
                    cal_tong += 1
                    if m is None:
                        cal_thieu += 1
                    else:
                        cal_proc[(pc, s.get("workDate") or "", sh)] += m

        eq_info: Dict[str, Tuple[Any, Any, Any]] = {}
        for e in equip:
            eq_info[e.get("code")] = (
                e.get("name"),
                (e.get("equipmentLine") or {}).get("code"),
                (e.get("equipmentProcess") or {}).get("code"),
            )

        # Doan dung khong hop le dem theo scope (production = dung line, machine = dung may): bo truoc moi buoc khac
        # (ke ca proc_line) de nhom chi co doan sai khong hien thanh dong 0 phut gia, giong kho (bad_* tach rieng)
        loss_bad = {"production": [0, 0.0], "machine": [0, 0.0]}

        def _bad(scope: str, raw: Any) -> None:
            loss_bad[scope][0] += 1
            f = _loss_raw(raw)
            if f is not None:
                loss_bad[scope][1] += f / 60.0

        line_loss = []
        for it in loss_line:
            sec = _loss_sec_ok(it.get("lossTime"))
            if sec is None:
                _bad("production", it.get("lossTime"))
                continue
            p = ((it.get("workStation") or {}).get("process") or {})
            pc = p.get("code")
            ln = (p.get("line") or {}).get("code") or proc_line.get(pc) or "?"
            if pc and ln != "?":
                proc_line.setdefault(pc, ln)
            lc = it.get("lossCause") or {}
            lm = lc.get("lossMaster") or {}
            line_loss.append({
                "line": ln, "process": pc, "date": it.get("lossDate") or "",
                "shift": _shift_norm((it.get("shift") or {}).get("name")),
                "minutes": sec / 60.0,
                "productive": (lc.get("productivity") == "Y"),
                "classification": (lm.get("classification") or {}).get("name"),
                "loss_cls": (lm.get("lossCls") or {}).get("name"),
                "reason": it.get("reason"),
            })

        mc_loss = []
        for it in loss_mc:
            sec = _loss_sec_ok(it.get("lossTime"))
            if sec is None:
                _bad("machine", it.get("lossTime"))
                continue
            e = it.get("equipmentID") or {}
            code = e.get("code")
            name, ln, pc = eq_info.get(code, (e.get("name"), None, None))
            if not pc:
                pc = ((e.get("equipmentWorkStation") or {}).get("process") or {}).get("code")
            if not ln:
                ln = proc_line.get(pc)
            mc_loss.append({
                "equipment": code, "equipment_name": name or e.get("name"), "line": ln or "?", "process": pc,
                "date": it.get("lossDate") or "", "shift": _shift_norm((it.get("shift") or {}).get("name")),
                "minutes": sec / 60.0,
            })
        for scope, (n, m) in loss_bad.items():
            if n:
                logger.warning("[OEE] %s %s..%s: loai %d doan dung %s khong hop le (am / > 24h / khong doc duoc,"
                               " %.1f phut)", factory, d_from, d_to, n, scope, m)

        # Lenh chi con cho ke hoach (theo planDate) va tact theo so lenh
        po_rows = []
        po_thieu = 0
        po_tong = 0
        po_tact: Dict[str, float] = {}
        for r in po:
            p = chi_so.so(r.get("planQty"))
            po_tong += 1
            if p is None:
                po_thieu += 1
            po_rows.append({
                "line": (r.get("line") or {}).get("code") or "?", "date": r.get("planDate") or "",
                "plan": p,
            })
            t = _num(r.get("tactTime"))
            if r.get("prodOrderNo") and t:
                po_tact[str(r.get("prodOrderNo"))] = t

        # San luong theo ngay quet. MES da loc actualDate (28/09); van loc lai phong thu: neu MES quay
        # ve loc planDate thi so ngay se lech am tham -> dem dong lech vao log, khong tinh
        scans = []
        off_range = 0
        bad_qty = 0
        valid = 0  # mau so ghi chu: chi dong da qua loc finalYn / huy, khong phai moi dong MES tra
        for r in scan:
            if str(r.get("finalYn") or "Y").upper() != "Y":
                continue  # MES da loc finalYn=Y; giu de khong dem tram giua neu tham so bi bo qua
            if r.get("cancelReason") or r.get("cancelDetail"):
                continue  # kho bo luot huy (i_cancel_time) -> bo theo cung luat
            valid += 1
            d = str(r.get("actualDate") or "")[:10]
            if not d or not (d_from <= d <= d_to):
                off_range += 1
                continue
            # Cong nguyen so MES nhu kho (sum qty), khong loc am / 0; so khong doc duoc thi dem ra
            # ghi chu chu khong lang le tinh 0
            q = _qty(r.get("serialQty"))
            if q is None:
                bad_qty += 1
                continue
            po_no = str(r.get("prodOrderNo") or "")
            # Tact cua DUNG lenh: uu tien productionOrder; lenh ngoai khoang ke hoach thi MES da
            # tra san tactTime cua lenh trong chinh dong quet (khong can goi them)
            t = po_tact.get(po_no) or _num(r.get("tactTime"))
            scans.append({"line": r.get("lineCode") or "?", "date": d, "po": po_no, "qty": q,
                          "ideal_minutes": q * t / 60.0 if t else 0.0, "no_tact_qty": 0.0 if t else q,
                          "workstation": r.get("workstation")})  # E942: keep the station NAME for the station filter
        # Neu ten nha may: hoi hai nha may trong mot cau thi nguoi doc phai biet ghi chu cua ben nao
        from app.planner.factory_registry import display_name
        fname = display_name(factory)
        if off_range:
            logger.warning("[OEE] %s %s..%s: %d/%d luot quet actualDate ngoai ky (MES khong loc theo ngay quet?)"
                           " -> bo", factory, d_from, d_to, off_range, valid)
            data_notes.ghi_cau("oee_scan_ngoai_ky", f=fname, a=off_range, b=valid)
        if bad_qty:
            logger.warning("[OEE] %s %s..%s: %d luot quet serialQty khong doc duoc -> bo",
                           factory, d_from, d_to, bad_qty)
            data_notes.ghi_cau("oee_scan_qty_hong", f=fname, n=bad_qty)

        if cal_thieu:
            logger.warning("[OEE] %s %s..%s: %d/%d doan lich khong co thoi luong doc duoc -> bo",
                           factory, d_from, d_to, cal_thieu, cal_tong)
            # BAI 56: cau nguoi dung doc chi dung o khung_tra_loi (vi/en/ko); o day chi dua ma + so dem
            data_notes.ghi_cau("oee_lich_thieu_tg", f=fname, n=cal_thieu, m=cal_tong)
        if po_thieu:
            logger.warning("[OEE] %s %s..%s: %d/%d lenh san xuat thieu so ke hoach -> bo",
                           factory, d_from, d_to, po_thieu, po_tong)
            data_notes.ghi_cau("oee_lenh_thieu_kh", f=fname, n=po_thieu, m=po_tong)

        defects = []
        for rec in pdef:
            x = rec.get("processDefect") or {}
            ln = (((x.get("workStation") or {}).get("process") or {}).get("line") or {}).get("code") or "?"
            q = x.get("defectQty")
            # E942: lift the station code (same source as the defect lift
            # in mes_api_adapter) so the station filter can keep it.
            _ws = x.get("workStation") or {}
            _ws_code = _ws.get("code") if isinstance(_ws, dict) else None
            defects.append({"line": ln, "date": x.get("defectDate") or "",
                            "qty": float(q) if isinstance(q, (int, float)) else 1.0,
                            "workstation_code": str(_ws_code) if _ws_code else None})

        return {"cal_proc": cal_proc, "proc_line": proc_line, "line_loss": line_loss, "mc_loss": mc_loss,
                "cal_thieu": (cal_thieu, cal_tong),
                "po_thieu": (po_thieu, po_tong),
                "po": po_rows, "defects": defects, "scans": scans, "scan_off_range": off_range,
                "scan_rows": len(scan),
                "loss_bad": {k: (v[0], v[1]) for k, v in loss_bad.items()},
                "scan_truncated": bool(getattr(scan, "truncated", 0)),
                "defect_truncated": bool(getattr(pdef, "truncated", 0))}

    # ------------------------------------------------------------------ B09d3: kho
    async def _load_dw(self, plan: Dict[str, Any], factory: str, date_from: str, date_to: str, view: str,
                       dims: List[str], index_loader: Any = None) -> Optional[Dict[str, Any]]:
        """Dung may / dung line tu kho (facts_daily_loss + fact_work_calendar) khi [from, to] nam tron trong thang
        lich da dong. Tra dung dict cua _load (cal_proc, proc_line, line_loss, mc_loss) de _view_loss_* chay nhu voi
        API; None = khong du dieu kien / kho loi / kho thieu thang -> _load (API).

        Cong chung voi lenh SX / loi (B09d1, B09d2): DW_READ_ENABLED, thang da dong, supply_service._dw_checked
        (token dung nha may, routing production). Moi lan mot scope: loss_machine -> 'machine', loss_line ->
        'production'; khong bao gio cong hai scope. Nhom theo ca / cong doan -> API: ca cua kho la ma, API la ten,
        va lich theo cong doan cua kho chua doi chieu voi API."""
        from datetime import date as _date, datetime as _dt

        if not set(dims) <= DW_LOSS_DIMS:
            return None
        routing = (plan.get("filters") or {}).get("factoryCode")
        if not isinstance(routing, str) or not routing.strip():
            return None
        try:
            d_from = _date.fromisoformat(str(date_from or "")[:10])
            d_to = _date.fromisoformat(str(date_to or "")[:10])
        except ValueError:
            return None
        if d_from > d_to:
            return None
        from . import dw_reader

        if not dw_reader.enabled():
            return None
        # Loc som theo dong ho: thang chua qua het thi chac chan mo -> API, khoi kiem token
        now = gio_vn.bay_gio()
        if not all(gio_vn.thang_da_qua(m, now) for m in dw_reader.months_between(d_from, d_to)):
            return None
        scope = "machine" if view == "loss_machine" else "production"

        async def period(code: str, _month: str):
            return await dw_reader.calendar_range_closed(code, d_from, d_to)

        async def read(code: str, _month: str):
            return await dw_reader.loss_range(code, scope, d_from, d_to)

        from .mes_api_adapter import _dw_months_missing
        from .supply_service import get_supply_service

        try:
            res = await get_supply_service()._dw_checked(plan, routing, d_to.strftime("%Y-%m"), read, period)
        except auth_plan.LOI_KHAI_BAO:
            raise  # BAI 54 v5: chua khai / tron / token hong (khai bao) khong phai "MES tu choi" -> noi len, khong lui API
        except MesAuthError as e:
            # B62d2: kiem token cho DUONG KHO ma MES tu choi (401/601/TokenHong/403) -> bo ket qua kho, lui ve API (luat B09d);
            # API se bao dung nhan token_het_han neu token that su hong. Chi them nhan vao log.
            nhan = "token" if la_loi_token(e) else "quyen"
            logger.info("[DW] dung %s: MES tu choi (%s) khi kiem -> duong API", scope, nhan)
            return None
        if res is None:
            return None
        code, rng, got = res
        rows, cal = got.get("rows") or [], got.get("cal") or []
        # E46/E47 (M2, V2): keep only the rows of the named station /
        # machine (loss rows carry workstation_code + equipment_code).
        # execute() usually stashed the scope already; a direct call
        # resolves it here. Clarify ends with None and the note, no MES.
        # E46/E47 (M2, V2): resolve fresh from the plan every time (see
        # _defect_from_dw: a stashed scope may belong to another question
        # when the caller reuses the plan dict).
        from app.adapters import station_scope as _ss
        _scope = await _ss.resolve_for_plan(plan, index_loader=index_loader)
        if isinstance(_scope, dict) and _scope.get("kind") == "clarify":
            from app.adapters import station_scope as _ss
            _ss.note_clarify(_scope)
            return None
        if isinstance(_scope, dict):
            from app.adapters import station_scope as _ss
            rows = _ss.filter_rows(rows, _scope)
        if not rows:
            # Kho rong (vd DJVN chua co dung line) khong phai "khong dung": tra 0 la noi doi -> API
            logger.warning("[DW] dung %s %s %s..%s: kho khong co dong -> duong API", scope, code, d_from, d_to)
            return None
        miss = _dw_months_missing(d_from, d_to, (r["date"] for r in rows))
        miss_cal = _dw_months_missing(d_from, d_to, (r["date"] for r in cal))
        if miss or miss_cal:
            logger.warning("[DW] dung %s %s %s..%s: kho thieu thang dung %s / lich %s -> duong API", scope, code,
                           d_from, d_to, miss, miss_cal)
            return None

        proc_line: Dict[str, str] = {}
        cal_proc: Dict[Tuple[str, str, str], float] = defaultdict(float)
        for c in cal:
            pc, ln = c["process_code"], c["line_code"]
            if pc and ln:
                proc_line[pc] = ln
            if pc:
                cal_proc[(pc, c["date"], _shift_norm(c["shift"]))] += c["minutes"]
        line_loss, mc_loss = [], []
        for r in rows:
            pc = r["process_code"] or None
            ln = r["line_code"] or proc_line.get(pc) or "?"
            if scope == "production":
                if pc and ln != "?":
                    proc_line.setdefault(pc, ln)
                line_loss.append({"line": ln, "process": pc, "date": r["date"], "shift": "?",
                                  "minutes": r["minutes"], "productive": r["productive"], "classification": None,
                                  "loss_cls": None, "reason": None, "count": r["count"]})
            else:
                mc_loss.append({"equipment": r["equipment_code"] or None,
                                "equipment_name": r["equipment_name"] or None, "line": ln, "process": pc,
                                "date": r["date"], "shift": "?", "minutes": r["minutes"], "count": r["count"]})

        plan["dw_source"] = "sun_core"
        from app.planner.factory_registry import display_name
        fname = display_name(routing)
        snap = got.get("snapshot") or rng.get("snapshot") or ""
        # B54s (sau B54a1): block source phai noi "kho, ban sao ngay ..." nhu cac duong kho khac
        data_notes.mark_origin(data_notes.ORIGIN_KHO, snap)
        frm_s, to_s = d_from.strftime("%d/%m/%Y"), d_to.strftime("%d/%m/%Y")
        kind = "oee_dung_may" if scope == "machine" else "oee_dung_line"
        bad, bad_min, cal_bad = int(got.get("bad_rows") or 0), float(got.get("bad_minutes") or 0.0), \
            int(got.get("cal_bad") or 0)
        data_notes.ghi_cau("oee_kho_dung", f=fname, kind=lambda lg: ktl.cau(kind, lg), a=frm_s, b=to_s,
                           snap=lambda lg: snap or ktl.cau("mes_ngay_khong_ro", lg), code=code, bad=bad,
                           m=lambda lg: _fmt_min(bad_min, _dec(lg)), cal=cal_bad)
        logger.info("[DW] dung %s %s (%s) %s..%s: %d nhom, loai %d doan (ban sao %s)", scope, code, routing,
                    d_from, d_to, len(rows), bad, snap or "?")
        return {"cal_proc": cal_proc, "proc_line": proc_line, "line_loss": line_loss, "mc_loss": mc_loss,
                "po": [], "defects": [], "scans": [], "scan_off_range": 0, "scan_rows": 0,
                "scan_truncated": False, "defect_truncated": False}

    async def _load_dw_oee(self, plan: Dict[str, Any], factory: str, date_from: str, date_to: str,
                           dims: List[str]) -> Optional[Dict[str, Any]]:
        """B09d4: OEE tu kho (facts_daily_line_oee) khi [from, to] nam tron trong thang lich da dong. Dung dung dict
        cua _load de _view_oee chay KHONG DOI (cong tu / mau theo nhom roi moi chia, OP > 100 % giu so, thieu tact ->
        OP trong); None = khong du dieu kien / kho loi / kho thieu cot B08b / thieu thang -> _load (API).

        Cong chung B09d1..B09d3: DW_READ_ENABLED, thang da dong, supply_service._dw_checked (token dung nha may,
        routing production). Kho chi co line x ngay -> nhom ca di API. Khoa lich (line, ngay, '?'): process gia = ma
        line, nen _line_work lay max mot khoa = dung work_minutes cua kho (lich process cuoi)."""
        from datetime import date as _date, datetime as _dt

        if not set(dims) <= DW_OEE_DIMS:
            return None
        routing = (plan.get("filters") or {}).get("factoryCode")
        if not isinstance(routing, str) or not routing.strip():
            return None
        try:
            d_from = _date.fromisoformat(str(date_from or "")[:10])
            d_to = _date.fromisoformat(str(date_to or "")[:10])
        except ValueError:
            return None
        if d_from > d_to:
            return None
        from . import dw_reader

        if not dw_reader.enabled():
            return None
        now = gio_vn.bay_gio()
        if not all(gio_vn.thang_da_qua(m, now) for m in dw_reader.months_between(d_from, d_to)):
            return None

        async def period(code: str, _month: str):
            return await dw_reader.calendar_range_closed(code, d_from, d_to)

        async def read(code: str, _month: str):
            return await dw_reader.oee_range(code, d_from, d_to)

        from .mes_api_adapter import _dw_months_missing
        from .supply_service import get_supply_service

        try:
            res = await get_supply_service()._dw_checked(plan, routing, d_to.strftime("%Y-%m"), read, period)
        except auth_plan.LOI_KHAI_BAO:
            raise  # BAI 54 v5: chua khai / tron / token hong (khai bao) khong phai "MES tu choi" -> noi len, khong lui API
        except MesAuthError as e:
            # B62d2: kiem token cho DUONG KHO ma MES tu choi (401/601/TokenHong/403) -> bo ket qua kho, lui ve API (luat B09d);
            # API se bao dung nhan token_het_han neu token that su hong. Chi them nhan vao log.
            nhan = "token" if la_loi_token(e) else "quyen"
            logger.info("[DW] OEE: MES tu choi (%s) khi kiem -> duong API", nhan)
            return None
        if res is None:
            return None
        code, rng, got = res
        rows = got.get("rows") or []
        if not rows:
            logger.warning("[DW] OEE %s %s..%s: kho khong co dong -> duong API", code, d_from, d_to)
            return None
        miss = _dw_months_missing(d_from, d_to, (r["date"] for r in rows))
        if miss:
            # vd DJVN truoc go-live 06/2026: kho cat dong truoc moc, API van co -> tra 0 la noi doi
            logger.warning("[DW] OEE %s %s..%s: kho thieu thang %s -> duong API", code, d_from, d_to, miss)
            return None
        # B65-3d L3b: doi ten cot kho -> ten chuan cua chi_so (cung bang anh xa voi gop) truoc khi dung
        rows = chi_so.chuan_kho(rows)
        scan_rows = sum(1 for r in rows if r["actual_qty"] > 0)
        if not scan_rows:
            # Ca khoang khong co san luong: _view_oee se ghi "co the thieu quyen PP01010101" — sai voi kho -> API
            logger.warning("[DW] OEE %s %s..%s: kho khong co san luong -> duong API", code, d_from, d_to)
            return None

        cal_proc: Dict[Tuple[str, str, str], float] = defaultdict(float)
        proc_line: Dict[str, str] = {}
        line_loss, scans, defects = [], [], []
        no_tact_total = 0.0
        for r in rows:
            ln = r["line_code"] or "?"
            d = r["date"]
            if r["work_minutes"] is not None:
                # Khong lich giu ngoai cal_proc (khong phai 0 phut): nhom chi co ngay khong lich -> OA trong
                proc_line[ln] = ln
                cal_proc[(ln, d, "?")] += r["work_minutes"]
            if r["loss_minutes"]:
                line_loss.append({"line": ln, "process": None, "date": d, "shift": "?",
                                  "minutes": r["loss_minutes"], "productive": True, "classification": None,
                                  "loss_cls": None, "reason": None})
            if r["actual_qty"] or r["ideal_minutes"] or r["no_tact_qty"]:
                scans.append({"line": ln, "date": d, "po": "", "qty": r["actual_qty"],
                              "ideal_minutes": r["ideal_minutes"], "no_tact_qty": r["no_tact_qty"]})
                no_tact_total += r["no_tact_qty"]
            if r["defect_qty"]:
                defects.append({"line": ln, "date": d, "qty": r["defect_qty"]})

        plan["dw_source"] = "sun_core"
        from app.planner.factory_registry import display_name
        fname = display_name(routing)
        snap = got.get("snapshot") or rng.get("snapshot") or ""
        # B09e1: duong OEE kho thieu origin -> block source khong noi "kho, ban sao ngay ..." nhu 5 duong kho khac
        data_notes.mark_origin(data_notes.ORIGIN_KHO, snap)
        frm_s, to_s = d_from.strftime("%d/%m/%Y"), d_to.strftime("%d/%m/%Y")
        data_notes.ghi_cau("oee_kho_oee", f=fname, a=frm_s, b=to_s,
                           snap=lambda lg: snap or ktl.cau("mes_ngay_khong_ro", lg), code=code)
        if no_tact_total > 0:
            nv = ("%.3f" % no_tact_total).rstrip("0").rstrip(".")
            data_notes.ghi_cau("oee_kho_no_tact", f=fname, n=lambda lg: nv.replace(".", _dec(lg)))
        logger.info("[DW] OEE %s (%s) %s..%s: %d dong line x ngay, %s sp khong tact (ban sao %s)", code, routing,
                    d_from, d_to, len(rows), no_tact_total, snap or "?")
        return {"cal_proc": cal_proc, "proc_line": proc_line, "line_loss": line_loss, "mc_loss": [],
                "po": [], "defects": defects, "scans": scans, "scan_off_range": 0, "scan_rows": scan_rows,
                "scan_truncated": False, "defect_truncated": False, "dw_oee": True}

    @staticmethod
    def _dw_oee_after(rows: List[Dict[str, Any]], fname: str) -> None:
        """Sau _view_oee tren so kho: plan_qty khong co trong bang gop -> None (0 la noi doi); OP > 100 % giu so
        (luat H13: tact luon la giay, khong doi don vi) + ghi chu bat thuong theo so lieu."""
        over = []
        for r in rows:
            r["plan_qty"] = None
            op = r.get("op_pct")
            if _op_vuot(op):
                g = " / ".join(str(r.get(d)) for d in ("line", "month", "date") if d in r)
                over.append((g, op))
        if over:
            shown = over[:5]
            more = len(over) - len(shown)
            def tv(lg: str) -> str:
                return "; ".join(ktl.cau("oee_item_op", lg, g=g, v=_pc(v, lg)) for g, v in shown)

            # B98 (c): cung co che gop voi "Số vô lý" / B60 — ly do theo line (so da nam trong dong "Số vô lý" cung
            # line; khong co dong do thi ghi chu nay hien nguyen van nhu cu, kem so)
            lines_dw: List[str] = []
            for r in rows:
                op = r.get("op_pct")
                ln = str(r.get("line") or "").strip()
                if _op_vuot(op) and ln and ln not in lines_dw:
                    lines_dw.append(ln)
            data_notes.ghi_cau("oee_kho_op_vuot", f=fname, x=tv,
                               more=lambda lg: ktl.cau("oee_them_nhom", lg, n=more) if more else "",
                               gop=_ly_do_gop("oee_gop_kho", lines_dw))

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _key(rec: Dict[str, Any], dims: List[str]) -> Tuple:
        out = []
        for d in dims:
            if d == "month":
                out.append(_month(rec.get("date")))
            elif d == "date":
                # Lich lam viec, loss time va lenh SX co the ghi ngay khac dinh dang
                # (co/khong co gio) -> chuan hoa de ghep dung ngay.
                out.append(str(rec.get("date") or "")[:10])
            else:
                out.append(rec.get(d))
        return tuple(out)

    def _line_work(self, data: Dict[str, Any], dims: List[str]):
        """Working minutes per group at LINE grain: dedupe across processes per (line, date, shift)."""
        per: Dict[Tuple, float] = {}
        for (pc, d, sh), m in data["cal_proc"].items():
            ln = data["proc_line"].get(pc)
            if not ln:
                continue
            k = (ln, d, sh)
            per[k] = max(per.get(k, 0.0), m)
        work: Dict[Tuple, float] = defaultdict(float)
        days: Dict[Tuple, set] = defaultdict(set)
        for (ln, d, sh), m in per.items():
            k = self._key({"line": ln, "date": d, "shift": sh}, dims)
            work[k] += m
            days[k].add(d)
        return work, days

    def _proc_work(self, data: Dict[str, Any], dims: List[str]):
        work: Dict[Tuple, float] = defaultdict(float)
        days: Dict[Tuple, set] = defaultdict(set)
        for (pc, d, sh), m in data["cal_proc"].items():
            k = self._key({"process": pc, "line": data["proc_line"].get(pc), "date": d, "shift": sh}, dims)
            work[k] += m
            days[k].add(d)
        return work, days

    # ------------------------------------------------------------------ views
    def _view_loss_line(self, data, dims):
        dims = [d for d in dims if d in ("line", "shift", "month", "process")] or ["line"]
        work, days = self._proc_work(data, dims) if "process" in dims else self._line_work(data, dims)
        loss = defaultdict(float)
        lossp = defaultdict(float)
        cnt = defaultdict(int)
        for r in data["line_loss"]:
            k = self._key(r, dims)
            loss[k] += r["minutes"]
            # B09d3: ban ghi kho la nhom da gop (count = so doan that); ban ghi API la mot doan
            cnt[k] += r.get("count", 1)
            if r["productive"]:
                lossp[k] += r["minutes"]
        rows = []
        am: List[Any] = []
        for k in sorted(set(work) | set(loss), key=lambda x: tuple(str(v) for v in x)):
            w = work.get(k, 0.0)
            l = loss.get(k, 0.0)
            row = dict(zip(dims, k))
            av = _tron2(chi_so.oa(w, l))
            row.update({
                "loss_count": cnt.get(k, 0),
                "loss_minutes": round(l, 1),
                "loss_productive_minutes": round(lossp.get(k, 0.0), 1),
                "work_minutes": round(w, 1),
                "work_days": len(days.get(k, ())),
                "availability_pct": av,
            })
            rows.append(row)
            _am_vi_en(" / ".join(str(v) for v in k), "OA", av,
                      [("oee_p_lich", w), ("oee_p_dung", l)], am)
        _ghi_chu_am(am)
        return rows

    @staticmethod
    def _machine_work_minutes(data, process, shift=None, month_date=None):
        """Planned minutes of ONE machine: its process calendar (cal_proc
        is per process, not per machine), over the whole period / shifts
        being filtered. A shift / month restricts only when the caller
        passes one (the per-(equipment, shift) detail groups do; the
        per-equipment detail and the station aggregate do not, so a
        machine that stopped in shift 1 still counts shift 2's calendar).
        The single shared computation for a machine's planned time (E942
        V3): _view_loss_machine and _station_oee_aggregate both use it."""
        w = 0.0
        for (pc, d, sh), m in (data.get("cal_proc") or {}).items():
            if pc != process:
                continue
            if shift is not None and sh != shift:
                continue
            if month_date is not None and _month(d) != _month(month_date):
                continue
            w += m
        return w

    def _view_loss_machine(self, data, dims):
        dims = [d for d in dims if d in ("equipment", "line", "shift", "month", "process")] or ["equipment"]
        if "equipment" not in dims:
            dims = ["equipment"] + dims
        loss = defaultdict(float)
        cnt = defaultdict(int)
        meta: Dict[Tuple, Dict[str, Any]] = {}
        for r in data["mc_loss"]:
            k = self._key(r, dims)
            loss[k] += r["minutes"]
            cnt[k] += r.get("count", 1)
            meta[k] = r
        rows = []
        am: List[Any] = []
        for k, l in sorted(loss.items(), key=lambda x: -x[1]):
            r = meta[k]
            # working minutes = the machine's process calendar, restricted to the group's shift/month
            w = self._machine_work_minutes(
                data, r["process"],
                shift=r["shift"] if "shift" in dims else None,
                month_date=r["date"] if "month" in dims else None)
            row = dict(zip(dims, k))
            row.update({
                "equipment_name": r["equipment_name"], "line": r["line"], "process": r["process"],
                "loss_count": cnt[k], "loss_minutes": round(l, 1), "work_minutes": round(w, 1),
                "availability_pct": _tron2(chi_so.oa(w, l)),
            })
            rows.append(row)
            _am_vi_en(" / ".join(str(v) for v in k), "OA", row["availability_pct"],
                      [("oee_p_lich", w), ("oee_p_dung", l)], am)
        _ghi_chu_am(am)
        return rows

    def _view_oee(self, data, dims):
        dims = [d for d in dims if d in ("line", "shift", "month", "date")] or ["line"]
        if "line" not in dims:
            dims = ["line"] + dims
        work, days = self._line_work(data, dims)
        loss = defaultdict(float)
        for r in data["line_loss"]:
            loss[self._key(r, dims)] += r["minutes"]
        # PO and defects have no shift -> OP/OQ only when shift is not requested
        po_dims = [d for d in dims if d != "shift"]
        actual = defaultdict(float)
        ideal = defaultdict(float)
        no_tact = defaultdict(float)
        plan = defaultdict(float)
        dq = defaultdict(float)
        # B53a4: so ngay co luot quet cung khoa san luong -> ghi chu OP > 100% so duoc voi so ngay lich
        scan_days: Dict[Tuple, set] = defaultdict(set)
        for r in data["scans"]:
            k = self._key(r, po_dims)
            scan_days[k].add(str(r.get("date") or "")[:10])
            actual[k] += r["qty"]
            ideal[k] += r["ideal_minutes"]
            no_tact[k] += r["no_tact_qty"]
        for r in data["po"]:
            if r["plan"] is None:
                continue
            plan[self._key(r, po_dims)] += r["plan"]
        for r in data["defects"]:
            dq[self._key(r, po_dims)] += r["qty"]
        scan_cut, defect_cut = data.get("scan_truncated"), data.get("defect_truncated")
        by_shift = "shift" in dims
        # 0 dong quet ma lich co gio lam: MES tra rong khi token thieu quyen PP01010101 HOAC that su chua
        # quet -> khong phan biet duoc, nen OP de trong thay vi 0% gia va chi noi "co the"
        no_scan = (not data.get("scan_rows", len(data["scans"])) and not scan_cut
                   and sum(work.values()) > 0)
        no_tact_groups: List[str] = []
        over_groups: List[Tuple[str, str, str, str]] = []  # (vi, en, ko, nguyen nhan) moi nhom OP/OEE > 100%
        over_lines: List[Any] = []  # B98: line cua tung muc over_groups (cung thu tu)
        am: List[Any] = []  # ham(lg) moi nhom co OA / OQ tinh tu so am
        if scan_cut:
            data_notes.ghi_cau("oee_scan_cut")
        elif defect_cut:
            data_notes.ghi_cau("oee_defect_cut")
        if no_scan:
            data_notes.ghi_cau("oee_no_scan")
        if by_shift and work:
            data_notes.ghi_cau("oee_by_shift")
        rows = []
        # Theo ca: khoa san luong khong co ca -> khong duoc them dong "line khong ca" lac vao bang
        keys = set(work) if by_shift else set(work) | set(actual)
        for k in sorted(keys, key=lambda x: tuple(str(v) for v in x)):
            w = work.get(k, 0.0)
            l = loss.get(k, 0.0)
            oper = w - l
            pk = tuple(v for d, v in zip(dims, k) if d != "shift")
            a = actual.get(pk, 0.0)
            im = ideal.get(pk, 0.0)
            d_ = dq.get(pk, 0.0)
            oa = chi_so.oa(w, l)
            op = chi_so.op(im, oper) if "shift" not in dims else None
            # Mot phan san luong khong co tact -> ideal thieu -> OP thap gia: de trong, khong doan tact
            if no_tact.get(pk, 0.0) > 0 and op is not None:
                op = None
                g = " / ".join(str(v) for v in pk)
                if g not in no_tact_groups:
                    no_tact_groups.append(g)
            if scan_cut or no_scan:
                op = None
            if op is None and "shift" not in dims and oper > 0 and not math.isfinite(im):
                # ideal tran float (tact x so luong qua lon): chi_so.op da tra None (khong doan so), chi con ghi log
                logger.warning("[OEE] OP khong huu han cho %s (ideal=%r, oper=%r) -> de trong", k, im, oper)
            # OP > 100%: thoi gian chay ly thuyet vuot ca thoi gian van hanh theo
            # lich. Thuong la lich lam viec thieu ngay, NHUNG cung co the la cai
            # tien san xuat chay nhanh hon tact chuan — khong tu ket luan duoc.
            # Van TRA RA con so that; phan nhan xet se noi ro day la bat thuong
            # va moi nguoi dung bo sung lich lam viec de tinh lai. Giau so di thi
            # khong ai biet dung sai, cung khong so sanh duoc truoc/sau khi sua.
            if _op_vuot(op):
                logger.info(
                    "OP=%.1f%% cho %s: lich lam viec %.0f phut < %.0f phut can de "
                    "lam ra san luong da ghi nhan -> tra ra kem canh bao du lieu",
                    op, k, oper, im)
            oq = chi_so.oq(a, d_) if (not scan_cut and not defect_cut and not by_shift) else None
            oee = chi_so.oee(oa, op, oq)
            # B53a4: giu nguyen so (quy tac 5) nhung ghi chu co dinh moi luot — loi binh cua LLM khong chac
            # xuat hien. So trong ghi chu = so tren dong (cung lam tron), so ngay/phut lay tu lich va luot quet
            # OEE = OA x OP x OQ: OP vuot thi OEE vuot theo -> chi neu OP; OEE chi neu rieng khi OP <= 100
            # (OA > 100 do loss am)
            # B53c2(1): so sanh tren so DA lam tron 2 nhu tren dong — OP 100,004 hien "100,00" thi khong goi la vuot
            over = [(n, round(v, 2)) for n, v in (("OP", op), ("OEE", oee))
                    if _op_vuot(v)][:1]
            if over:
                g = " / ".join(str(v) for v in pk)
                # B98 (c): line cua nhom (moi nhanh duoi them dung MOT muc over_groups) de warnings() gop ly do B60
                over_lines.append(pk[po_dims.index("line")] if "line" in po_dims else None)
                nd, ns = len(days.get(k, ())), len(scan_days.get(pk, ()))
                ovr = list(over)
                oa2, oq2 = _tron2(oa), _tron2(oq)
                lien = "oee_lien_nhung" if ns > nd else "oee_lien_phay"

                def _mv(lg: str, ovr: Any = ovr) -> str:
                    return ", ".join("%s %s%%" % (n, _pc(v, lg)) for n, v in ovr)

                if over[0][0] == "OEE" and _op_vuot(oa2):
                    # B53c2(2): OP <= 100 ma OEE vuot -> OA > 100 vi tong phut dung am, khong phai do lich thieu
                    over_groups.append(_ba(_lg("oee_nhom_loss", g=g, m=_mv, v=lambda lg: _pc(oa2, lg),
                                               x=lambda lg: _fmt_min(l, _dec(lg)))) + ("loss",))
                elif over[0][0] == "OEE" and _op_vuot(oq2):
                    # Tuong tu: OQ > 100 chi khi so loi am
                    over_groups.append(_ba(_lg("oee_nhom_loi", g=g, m=_mv, v=lambda lg: _pc(oq2, lg),
                                               x=lambda lg: _fmt_min(d_, _dec(lg)))) + ("loi",))
                else:
                    over_groups.append(_ba(_lg("oee_nhom_lich", g=g, m=_mv, nd=nd, ns=ns,
                                               w=lambda lg: _fmt_min(w, _dec(lg)),
                                               lien=lambda lg: ktl.cau(lien, lg))) + ("lich",))
            # B65-1 vong sua: OA / OQ tinh tu phan am van hien (luat 5) — ghi chu neu nhom chua duoc over_groups neu
            # dung nguyen nhan do (OEE > 100 vi loss / loi am)
            da_neu = over_groups[-1][3] if over else None
            gk = " / ".join(str(v) for v in k)
            if da_neu != "loss":
                _am_vi_en(gk, "OA", _tron2(oa), [("oee_p_lich", w), ("oee_p_dung", l)], am)
            if da_neu != "loi" and oq is not None:
                _am_vi_en(gk, "OQ", _tron2(oq), [("oee_p_sl", a), ("oee_p_loi", d_)], am)
            row = dict(zip(dims, k))
            # Dong theo ca: so cua ca line lap lai o moi ca trong nhu so cua ca -> de trong
            row.update({
                "work_minutes": round(w, 1), "loss_minutes": round(l, 1), "operating_minutes": round(oper, 1),
                "work_days": len(days.get(k, ())),
                "oa_pct": round(oa, 2) if oa is not None else None,
                "actual_qty": None if by_shift else a,
                "plan_qty": None if by_shift else plan.get(pk),
                "ideal_minutes": None if by_shift else round(im, 1),
                "op_pct": round(op, 2) if op is not None else None,
                "defect_count": None if by_shift else d_,
                "oq_pct": round(oq, 2) if oq is not None else None,
                "oee_pct": round(oee, 2) if oee is not None else None,
            })
            rows.append(row)
        if no_tact_groups:
            # Gop mot dong: bang theo ngay co the co hang chuc nhom thieu tact
            shown = ", ".join(no_tact_groups[:5]) + (" …" if len(no_tact_groups) > 5 else "")
            data_notes.ghi_cau("oee_op_trong_nhom", n=len(no_tact_groups), g=shown)
        if over_groups:
            # Gop mot dong, toi da 5 nhom: bang theo ngay co the co hang chuc nhom vuot 100%
            more = len(over_groups) - 5
            # B53c2(2): loi dan theo dung nguyen nhan cua cac nhom co mat (ca nhom bi cat sau 5 van tinh)
            nn = {c[3] for c in over_groups}
            ck_ma = [m for c, m in (("lich", "oee_ck_lich"), ("loss", "oee_ck_loss"), ("loi", "oee_ck_loi")) if c in nn]

            def _ck(lg: str) -> str:
                return ktl.cau("oee_va", lg).join(ktl.cau(m, lg) for m in ck_ma)

            def _them(lg: str) -> str:
                return ktl.cau("oee_them_nhom", lg, n=more) if more > 0 else ""

            def _tv(lg: str) -> str:
                return "; ".join(x[_LG.index(lg)] for x in over_groups[:5]) + _them(lg)

            data_notes.ghi_cau("oee_vo_ly", x=_tv, ck=_ck,
                               gop={"vai": "so",
                                    "muc": [(ln, x[0], x[1], x[2]) for ln, x in zip(over_lines, over_groups[:5])],
                                    "them": _ba(_them),
                                    "dau": _ba(lambda lg: ktl.cau("oee_vo_ly_dau", lg)),
                                    "duoi": _ba(lambda lg: ktl.cau("oee_vo_ly_duoi", lg, ck=_ck(lg)))})
        _ghi_chu_am(am)
        return rows

    def _station_oee_aggregate(self, rows, detail, scope, data=None):
        """Recompute the single OEE aggregate row of a station from its
        per-machine detail rows (E942 V2, GS E943; V3 machine set).

        _view_oee takes planned time once per line (its calendar is
        deduped by line in _line_work) while it sums the loss of every
        machine of the station, so a two-machine station came out below
        both machines (OA 50.0 under 87.5 / 62.5). Every component is
        summed over the machines first and the ratios are taken after:
        total planned = sum of the machines' work_minutes, total loss =
        sum of their loss_minutes, operating = planned - loss, OP =
        ideal minutes / operating, OQ from the station-filtered actual
        / defect totals already on the aggregate row, OEE = OA * OP *
        OQ with the existing chi_so formulas. Ratios are never
        averaged. A ratio _view_oee left blank (no tact, truncated
        scans, by-shift) stays blank. The aggregate row is also labelled
        with the station it is about (b3).

        V3 machine set: the station's machines from the KG scope
        (scope.equipment_codes) UNION the machines with a (station-
        filtered) loss row. The detail rows are the per-equipment
        _view_loss_machine rows, so each machine's planned time is the
        process calendar over the whole period / shifts being filtered
        — a machine that stopped in shift 1 still counts shift 2's
        calendar (V2 grouped by (equipment, shift) and lost it). A
        machine of the station with no loss row has no detail row, but
        it still has planned time: its loss is 0 and its planned time
        comes from the same _machine_work_minutes computation, for the
        station's single process (scope.process_codes, else the process
        of the detail rows); when no single process can be named, that
        machine contributes nothing rather than a guessed calendar.
        V4: a machine with no loss row only joins the set while it is in
        scope.running_equipment_codes (RUNNING now); a machine with a loss
        row always joins, whatever its current state (the KG is last
        night's snapshot), and a scope without that key keeps the V3 set.
        Only a single aggregate row with positive total planned time is
        recomputed; anything else is returned unchanged.
        """
        if len(rows) != 1:
            return rows
        agg = rows[0]
        if not isinstance(agg, dict) or "oee_pct" not in agg:
            return rows
        detail = [r for r in (detail or []) if isinstance(r, dict)]
        total_work = sum(float(r.get("work_minutes") or 0.0) for r in detail)
        total_loss = sum(float(r.get("loss_minutes") or 0.0) for r in detail)
        if data is not None:
            have = {str(r.get("equipment") or "").upper() for r in detail if r.get("equipment")}
            # E959: the machine set is the parent station's machines
            # (station_equipment_codes) for a machine scope, the scope's
            # own machines otherwise; an old scope without that key falls
            # back to equipment_codes.
            _scope_machines = (scope or {}).get("station_equipment_codes") \
                or (scope or {}).get("equipment_codes") or []
            machines = []
            for code in list(_scope_machines) + \
                    [r.get("equipment") for r in detail if r.get("equipment")]:
                code = str(code or "").strip()
                if code and code.upper() not in {str(m).upper() for m in machines}:
                    machines.append(code)
            missing = [c for c in machines if c.upper() not in have]
            _running_key = "parent_running_equipment_codes" \
                if isinstance(scope, dict) and "parent_running_equipment_codes" in scope \
                else "running_equipment_codes"
            if isinstance(scope, dict) and _running_key in scope:
                # E942 V4: a zero-loss machine only adds planned time while
                # it is RUNNING. A machine with a loss row is in `have`, so
                # it is never filtered here even when DELETED / HIDDEN (the
                # KG is last night's snapshot). A scope without the key
                # (old / fake scope) keeps the V3 behaviour.
                _running = {str(c).upper() for c in scope.get(_running_key) or []}
                missing = [c for c in missing if c.upper() in _running]
            if missing:
                proc = None
                scope_procs = {str(c).upper() for c in (scope or {}).get("process_codes") or []
                               if str(c or "").strip()}
                if len(scope_procs) == 1:
                    proc = next(iter(scope_procs))
                    # cal_proc keys keep the source case; match case-insensitively
                    proc = next((k[0] for k in (data.get("cal_proc") or {}) if str(k[0]).upper() == proc), proc)
                else:
                    detail_procs = {r.get("process") for r in detail if r.get("process")}
                    if len(detail_procs) == 1:
                        proc = next(iter(detail_procs))
                if proc is not None:
                    for _code in missing:
                        total_work += self._machine_work_minutes(data, proc)
        if total_work <= 0:
            return rows
        operating = total_work - total_loss
        oa = chi_so.oa(total_work, total_loss)
        op = chi_so.op(agg.get("ideal_minutes"), operating) \
            if agg.get("op_pct") is not None else None
        oq = chi_so.oq(agg.get("actual_qty"), agg.get("defect_count")) \
            if agg.get("oq_pct") is not None else None
        oee = chi_so.oee(oa, op, oq)
        agg.update({
            "work_minutes": round(total_work, 1),
            "loss_minutes": round(total_loss, 1),
            "operating_minutes": round(operating, 1),
            "oa_pct": _tron2(oa),
            "op_pct": _tron2(op),
            "oq_pct": _tron2(oq),
            "oee_pct": _tron2(oee),
        })
        name, code = _station_label(scope)
        if name is not None:
            agg["station"] = name
        if code is not None:
            agg["workstation_code"] = code
        return rows

    # ------------------------------------------------------------------ entry
    async def execute(self, plan: Dict[str, Any]) -> List[Dict[str, Any]]:
        # BAI 54 v4: plan khong con la nguon token; header moi luot MES dung o auth_plan.authorization (bao dam). Doc
        # khai bao o DAU cua chi de bao som: chua khai / hong noi TRUOC loi tham so (ThieuNhaMay...), khong chep di dau.
        # E46/E47/E50 (M2, V2): a named station / machine in a loss
        # question is resolved through the shared KG resolver before any
        # token check, so a near name / not-in-catalogue question ends
        # with the suggestion instead of a whole-factory loss table.
        # The scope is stashed for _load_dw and the filter below.
        _scope = None
        # E942: the OEE view goes through the same gate as loss (a missing
        # view is an OEE question, like view computed below). Clarify ends
        # the question with the suggestion before any token check, so a
        # not-in-catalogue station makes 0 MES data calls.
        if str((plan.get("fixed_params") or {}).get("view") or "oee") in ("loss_line", "loss_machine", "oee"):
            from app.adapters import station_scope as _ss
            _scope = await _ss.resolve_for_plan(plan)
            if isinstance(_scope, dict) and _scope.get("kind") == "clarify":
                _ss.note_clarify(_scope)
                return []
            # E959: a specific-machine OEE question is answered with its
            # parent station's figures, so a machine scope is kept for
            # the filter below; a machine with no parent station has no
            # station figure and ends here with the no-parent note.
            if str((plan.get("fixed_params") or {}).get("view") or "oee") == "oee" \
                    and _is_machine_scope(_scope) and not _ss.has_parent_station(_scope):
                _ss.note_machine_no_parent(_scope)
                return []
        auth_plan.token_nguoi_hoi()
        filters = plan.get("filters") or {}
        # B10g: thieu nha may -> ThieuNhaMay (app hoi lai), khong lui ve FAC01 = MES TEST
        from app.planner.factory_registry import routing_key_bat_buoc
        factory = routing_key_bat_buoc(filters.get("factoryCode"), plan.get("factoryCode"))
        date_from = str(filters.get("from") or "")
        date_to = str(filters.get("to") or "")
        if not date_from or not date_to:
            # Unparseable/missing range: default to the current month instead of failing.
            dau, today = gio_vn.ky_mac_dinh()
            date_from = date_from or dau.isoformat()
            date_to = date_to or today.isoformat()
            logger.info("[OEE] missing time range, defaulting to current month %s..%s", date_from, date_to)
        view = str((plan.get("fixed_params") or {}).get("view") or "oee")
        gb = plan.get("group_by")
        dims = [gb] if isinstance(gb, str) else [str(x) for x in (gb or [])]
        dims = ["process" if d == "processType" else d for d in dims]
        # E740: the loss view comes from the ticket only
        # (fixed_params.view). The question text is never read here
        # (E312 / V5 / E554: one ticket decides the loss kind).
        # A loss_line ticket still gains a "line" dim when dims name
        # neither a line nor a process; that comes from the ticket
        # view, not from the wording.
        if view == "loss_line":
            if "line" not in dims and "process" not in dims:
                dims = ["line"] + dims
        data = None
        if view in ("loss_line", "loss_machine") and filters.get("from") and filters.get("to"):
            # B09d3: thang lich da dong -> kho (0 luot MES lay du lieu); khong du dieu kien -> API nhu cu.
            # from/to rong da bi doi thanh thang hien tai o tren (thang mo) -> khong bao gio vao kho.
            data = await self._load_dw(plan, factory, date_from, date_to, view, dims)
        elif view == "oee" and filters.get("from") and filters.get("to"):
            # B09d4: OEE thang lich da dong -> kho (cung cong voi dung may / dung line); khong du dieu kien -> API.
            data = await self._load_dw_oee(plan, factory, date_from, date_to, dims)
        if data is None:
            data = await self._load(factory, date_from, date_to, need_scan=view not in ("loss_line", "loss_machine"))
            # B09d3b: dung may chi ghi chu cho cau dung may; OA (view oee) va dung line dung doan dung line
            _ghi_chu_loss_bad(data, "machine" if view == "loss_machine" else "production", factory)
        # E46/E47 (M2, V2): filter the loaded loss data by the resolved
        # stations / machines. The DW path already filtered its raw rows;
        # the API path has not, so this is where its rows are kept.
        if isinstance(_scope, dict) and view in ("loss_line", "loss_machine"):
            data = filter_loss_data(data, _scope)
        # E942/E943: a named station filters the OEE view to the station's
        # machines. Warehouse OEE is line x date grain and carries no
        # station dimension, so it stays a line figure with the note.
        station_filtered = False
        if isinstance(_scope, dict) and view == "oee":
            if data.get("dw_oee"):
                data_notes.ghi_cau("scope_tram_chua_loc", dau=True)
            else:
                data, station_filtered = filter_oee_station_data(data, _scope)
                if not station_filtered:
                    data_notes.ghi_cau("scope_tram_chua_loc", dau=True)
                elif _is_machine_scope(_scope):
                    # E959: the filtered ratios are the parent station's
                    # figures for a machine question; say so first.
                    from app.adapters import station_scope as _ss
                    _ss.note_machine_to_station(_scope, "oee")
        # E959 V2: name the level the loss_machine table is about BEFORE
        # any other first-note of this turn (the shift note below), so the
        # level label is the first sentence of the answer (GS E959 (b)).
        # It only needs the plan, and clarify / no-parent turns already
        # returned above, so recording it here changes no other path.
        if view == "loss_machine":
            from app.adapters import station_scope as _ss
            _ss.note_loss_level(plan)
        # PR-SCOPE: shift scope (ontology ca).
        # - oee view: output/plan/defects are not split by shift (_view_oee
        #   leaves OP/OQ/OEE blank on shift rows), so the OEE figure cannot
        #   be filtered by shift -> note, never the whole-period figure.
        # - loss views: loss rows carry a real shift name on the API path,
        #   so an 8-hour shift filters by name; the warehouse path stores
        #   shift "?" and 12-hour/overtime keys have no distinct name, so
        #   those note instead of filtering.
        _ca_code = _scope_from_plan(plan).get("ca")
        _ca_key = _scope_key("ca", _ca_code) if _ca_code is not None else None
        _ca_shift = _shift_name_for_key(_ca_key) if _ca_key else None
        _ca_filter = (
            view in ("loss_line", "loss_machine")
            and _ca_shift is not None
            and not plan.get("dw_source")
        )
        if _ca_code is not None and not _ca_filter:
            data_notes.ghi_cau("scope_ca_chua_loc", dau=True)
        if _ca_filter and "shift" not in dims:
            dims = dims + ["shift"]
        # E942 V2/V3: per-machine detail of a filtered station OEE,
        # computed once here so the aggregate below and the detail rows
        # at the end share the same rows (a second call would duplicate
        # its notes). V3: detail is per equipment, exactly as the
        # original _view_loss_machine(data, ["equipment"]) — each
        # machine's planned time is its process calendar over the whole
        # period / shifts, NOT only the shift it stopped in (V2 grouped
        # by (equipment, shift) and lost the other shifts' calendar).
        # The aggregate adds the planned time of station machines with
        # no loss row (scope.equipment_codes); with no machine list in
        # the scope it counts only the machines that stopped, and notes
        # that (V3 (3)).
        station_detail: List[Dict[str, Any]] = []
        if view == "loss_machine":
            rows = self._view_loss_machine(data, dims)
        elif view == "loss_line":
            rows = self._view_loss_line(data, dims)
        else:
            rows = self._view_oee(data, dims)
            if view == "oee" and station_filtered:
                # E942 V4: an old / fake scope without running_equipment_codes
                # also notes, since its zero-loss machines cannot be told
                # apart from deleted ones (V3 behaviour, note as in (3)).
                if not (isinstance(_scope, dict) and _scope.get("equipment_codes")) or \
                        (isinstance(_scope, dict) and "running_equipment_codes" not in _scope):
                    _ghi_chu_tram_thieu_may()
                station_detail = self._view_loss_machine(data, ["equipment"])
                rows = self._station_oee_aggregate(rows, station_detail, _scope, data)
            if data.get("dw_oee"):
                from app.planner.factory_registry import display_name
                self._dw_oee_after(rows, display_name(factory))
            if view == "oee":
                _ghi_chu_op_line(rows, factory)
        if _ca_filter:
            rows = [r for r in rows if r.get("shift") == _ca_shift]
        # E942/E943: per-machine detail for a filtered station OEE. The
        # aggregate above already sums the filtered components before
        # taking ratios (never a plain average of per-machine ratios).
        # The detail rows are the per-equipment rows the aggregate was
        # summed from, plus (V3) the planned time of station machines
        # with no loss row, which have no detail row of their own.
        if view == "oee" and station_filtered:
            # E959: a machine question keeps only its own machine's
            # downtime detail row; the aggregate above is still the
            # parent station's (both machines' loss is in it).
            if _is_machine_scope(_scope):
                _wanted = {str(c).upper() for c in _scope.get("equipment_codes") or []}
                station_detail = [r for r in station_detail
                                  if str(r.get("equipment") or "").upper() in _wanted]
            rows = rows + station_detail
        for r in rows:
            r.setdefault("factoryCode", factory)
        return rows


_service: Optional[OeeService] = None


def get_oee_service() -> OeeService:
    global _service
    if _service is None:
        _service = OeeService()
    return _service
