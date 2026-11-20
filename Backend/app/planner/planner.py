import asyncio
import logging
import re
import os
import math
import contextvars
import contextlib
import copy
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Tuple
from . import lookup
from . import chi_so as _chi_so  # B65-1: doc so khi xep hang cung mot nguon voi cac chi so
from app.dw import gio_vn  # B61: 'hom nay' la ngay VN, may 113 chay UTC
from .scope_filters import apply_scope_filters
from ..adapters import auth_plan as _auth_plan  # BAI 54 v4: LOI_KHAI_BAO khong bi nuot o luong phu


def _chia_nhieu_line(rows: Any, execution_plan: Any) -> Any:
    """B65-7b (P1): cau >= 2 line -> dong MES chia theo tung line (khong cong chung). Khong co _nhieu_line -> nguyen."""
    nl = execution_plan.get("_nhieu_line") if isinstance(execution_plan, dict) else None
    if not nl:
        return rows
    from .nhieu_line_noi import ap_vao_ket_qua

    return ap_vao_ket_qua(rows, nl)


def _doi_chieu_luot(request: Any, execution_plan: Any, data: Any) -> None:
    """B107 (GS E816/E817): reconcile the ticket frame against the plan that
    ran and the MES rows that came back; every mismatch becomes ONE data
    note. Speech only: no figure, plan or tool call is changed. Runs right
    after the data phase, so the notes the data phase already recorded
    (nhieu_line, scope filters) are visible and never said twice."""
    # B107 V2 (S2): this step is speech only, so a malformed frame / plan /
    # rows shape must never break the answer itself: any error inside is
    # logged and the turn continues with its data unchanged.
    try:
        tp = request.get("_tool_plan") if isinstance(request, dict) else None
        if not isinstance(tp, dict):
            return
        khung = tp.get("khung")
        if not isinstance(khung, dict) or not khung:
            return
        rows: List[Any] = []
        if isinstance(data, list):
            rows = data
        elif isinstance(data, dict):
            for payload in data.values():
                if isinstance(payload, dict) and isinstance(payload.get("rows"), list):
                    rows.extend(payload["rows"])
        from . import reconcile as _rc
        from ..adapters import data_notes as _dn

        ctx = request.get("context") if isinstance(request, dict) else None
        ctx = ctx if isinstance(ctx, dict) else {}
        ep = execution_plan if isinstance(execution_plan, dict) else {}
        plan = {"args": tp.get("args"), "time_result": tp.get("time_result"),
                "filters": ep.get("filters"),
                "session_factory": ctx.get("factoryCode") or ctx.get("factory")}
        covered = set()
        if ep.get("range_clamped"):
            covered.add("cat_pham_vi")
        if ep.get("time_defaulted"):
            covered.add("mac_dinh_ky")
        texts = [str(x) for note in _dn.snapshot().get("notes") or []
                 for x in (note if isinstance(note, (list, tuple)) else (note,))]
        _rc.reconcile_turn(khung, plan, rows, covered=covered, note_texts=texts)
    except Exception as e:  # noqa: BLE001 - speech-only step, see above
        logger.warning("B107 doi chieu bo qua vi loi: %s", e)


def _factory_scope_codes(tool_plan: Any) -> List[str]:
    """API codes of a combined factory scope the model wrote in plan args.factory
    (\"FAC01+DJVN1\", factory_registry.scope_values / KHOAN-B8 round 1), in written
    order. A single or absent factory -> []. Splitting only: permission and
    per-factory execution live in Planner._execute_factory_scope."""
    if not isinstance(tool_plan, dict):
        return []
    args = tool_plan.get("args") if isinstance(tool_plan.get("args"), dict) else {}
    raw = args.get("factory")
    if not isinstance(raw, str) or "+" not in raw:
        return []
    from .factory_registry import api_code

    out: List[str] = []
    for part in raw.split("+"):
        code = api_code(part.strip()).strip().upper()
        if code and code not in out:
            out.append(code)
    return out if len(out) > 1 else []


def _safe_get_path(obj: Any, path: str):
    if obj is None or not path:
        return None
    cur = obj
    for part in str(path).split("."):
        if cur is None:
            return None
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return cur


def _safe_number(v: Any) -> float | None:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        s = str(v).strip().replace(",", "")
        if not s:
            return None
        return float(s)
    except Exception:
        return None


def _safe_eval_formula(formula: str, variables: Dict[str, Any]) -> float | None:
    """Safely evaluate a simple arithmetic formula using provided variables.

    Supported: +, -, *, /, parentheses, numeric literals, variable names.
    """
    import ast
    import operator as op

    if not isinstance(formula, str) or not formula.strip():
        return None

    allowed_ops = {
        ast.Add: op.add,
        ast.Sub: op.sub,
        ast.Mult: op.mul,
        ast.Div: op.truediv,
        ast.USub: op.neg,
        ast.UAdd: op.pos,
    }

    def _eval(node):
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Num):
            return float(node.n)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            v = variables.get(node.id)
            return float(v) if isinstance(v, (int, float)) else (float(v) if _safe_number(v) is not None else 0.0)
        if isinstance(node, ast.BinOp) and type(node.op) in allowed_ops:
            left = _eval(node.left)
            right = _eval(node.right)
            try:
                return allowed_ops[type(node.op)](left, right)
            except ZeroDivisionError:
                return None
        if isinstance(node, ast.UnaryOp) and type(node.op) in allowed_ops:
            return allowed_ops[type(node.op)](_eval(node.operand))
        raise ValueError("Unsupported expression")

    try:
        tree = ast.parse(formula, mode="eval")
        return _eval(tree)
    except Exception:
        return None


def _load_ontology_metrics() -> Dict[str, Any]:
    from app.yaml_chat import nap_chat

    path = os.path.join(os.path.dirname(__file__), "..", "config", "ontology.yaml")
    try:
        with open(path, "r", encoding="utf-8") as f:
            doc = nap_chat(f) or {}
    except OSError:
        return {}
    metrics = doc.get("metrics")
    return metrics if isinstance(metrics, dict) else {}


def _is_computed_metric(metric_def: Any) -> bool:
    return isinstance(metric_def, dict) and isinstance(metric_def.get("formula"), str) and bool(metric_def.get("formula").strip())


def _resolve_metric_dependencies(requested: list[str], metrics_cfg: Dict[str, Any]) -> tuple[list[str], list[str]]:
    """Return (base_metrics, computed_metrics) needed for requested metrics."""
    base: list[str] = []
    computed: list[str] = []

    seen: set[str] = set()

    def visit(metric_id: str):
        mid = str(metric_id).strip()
        if not mid or mid in seen:
            return
        seen.add(mid)

        mdef = metrics_cfg.get(mid) if isinstance(metrics_cfg, dict) else None
        if _is_computed_metric(mdef):
            deps = mdef.get("depends_on") or []
            if isinstance(deps, list):
                for d in deps:
                    visit(str(d))
            if mid not in computed:
                computed.append(mid)
        else:
            if mid not in base:
                base.append(mid)

    for m in requested or []:
        visit(m)

    return base, computed


logger = logging.getLogger(__name__)

# B102 (BAI 47 G2): ke hoach planner DA CHOT cua luot (semantic_plan, execution_plan), ghi TRUOC khi doc du lieu. Loi
# MES (599/404/401/mat ket noi) nem ra sau buoc chot -> app.py van luu ngu canh da hieu (ky, nha may, chu de, chieu
# nhom) tu chinh ke hoach nay qua context_manager.extract_and_save_context, cung ham duong thanh cong dung. Truoc day
# ngu canh chi luu khi MES tra loi -> cau tiep "thế còn DJVN?" mat "hôm nay", hoi lai ky / ke thua luot cu.
# Gia tri la dict giu cho (mo_ke_hoach_luot dat moi luot): Task con (asyncio) chep context nhung chung dict.
_ke_hoach_luot: contextvars.ContextVar[Dict[str, Any] | None] = contextvars.ContextVar("sun_ke_hoach_luot", default=None)


def mo_ke_hoach_luot() -> Dict[str, Any]:
    """Mo cho ghi ke hoach cho MOT lan goi planner (app.py goi ngay truoc planner.execute). Moi lan mo la cho moi:
    phan 2..N cua cau nhieu phan / luot sau khong doc nham ke hoach cua lan truoc."""
    cho: Dict[str, Any] = {}
    _ke_hoach_luot.set(cho)
    return cho


# Khoa trong execution_plan: danh sach nha may cua CA yeu cau (chi do planner dat khi cau nhieu nha may). Khong dung
# filters.factoryCodes vi bo loc co the mang factoryCodes thua ke tu ngu canh o cau mot nha may.
PHAM_VI_NHA_MAY = "_pham_vi_nha_may"


def _cho_luot() -> Any:
    return _ke_hoach_luot.get()


def _ghi_ke_hoach_luot(semantic_plan: Any, execution_plan: Any) -> None:
    cho = _cho_luot()
    if isinstance(cho, dict) and isinstance(semantic_plan, dict) and isinstance(execution_plan, dict):
        # Ke hoach cuoi cung da chot (tra_kho chon lai API -> lan 2 la ke hoach dang chay khi MES loi)
        cho["ke_hoach"] = (semantic_plan, execution_plan)
        # B102b v2: nho ke hoach TUNG nha may (ghi de cung nha may: tra_kho chon lai API) cho cau nhieu nha may
        fc = str(((execution_plan.get("filters") or {}).get("factoryCode")) or "").strip().upper()
        if fc:
            cho.setdefault("theo_nm", {})[fc] = (semantic_plan, execution_plan)


def _chot_ke_hoach_nhieu_nha_may(codes: list) -> None:
    """Cau nhieu nha may: ke hoach luot = ke hoach cua nha may DAU (nhu truoc) kem DANH SACH nha may cua CA yeu cau
    (khoa PHAM_VI_NHA_MAY cua ke hoach thuc thi) de ngu canh nho dung pham vi cau, khong chi nha may vong lap chot sau cung."""
    cho = _cho_luot()
    if not isinstance(cho, dict):
        return
    theo = cho.get("theo_nm") or {}
    ds = [str(c).strip().upper() for c in codes if str(c).strip()]
    co = [theo[c] for c in ds if c in theo]
    if not co:
        return
    sem, exe = co[0]
    exe2 = dict(exe)
    exe2[PHAM_VI_NHA_MAY] = ds
    cho["ke_hoach"] = (sem, exe2)


def ke_hoach_luot(cho: Any) -> Tuple[Dict[str, Any], Dict[str, Any]] | None:
    """(semantic_plan, execution_plan) da chot trong cho `cho`; chua chot (loi truoc buoc quyet dinh) -> None."""
    kh = cho.get("ke_hoach") if isinstance(cho, dict) else None
    return kh if isinstance(kh, tuple) and len(kh) == 2 else None


def _iso_sang_ngay_vn(s: str) -> str | None:
    """Moc ISO (MES tra UTC 'Z', thieu mui gio coi la UTC) -> ngay VN 'YYYY-MM-DD'; hong -> None.
    B64-2: truoc day doc env do lech gio (APP_/LOCAL_), thieu env thi lech 0 nen may thieu env gom don 04:19 VN vao ngay hom truoc."""
    try:
        iso = s[:-1] + "+00:00" if s.endswith("Z") else s
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(gio_vn.VN).date().isoformat()
    except Exception:
        return None


# MES audit/system fields that must never reach the chat table.
_HIDDEN_ROW_FIELDS = {
    "version", "dteLogI", "usrLogI", "dteLogU", "usrLogU", "pk", "factoryPk",
    "state", "approval", "teco", "tecoRemark", "htmlContent", "attachedFileIds",
    "attachedFilePks", "attachedFiles", "attachedDocuments", "shippingForecast",
    "boxLabelDetail", "purchaseOrderDetail", "grplanning", "repairAttachedFileIds",
    "repairAttachedFilePks", "repairAttachedFiles",
}


def _flatten_value(v):
    """Nested MES objects render as raw JSON in the UI: keep the readable part."""
    if isinstance(v, dict):
        for key in ("name", "code", "englishName", "nationalName", "label"):
            val = v.get(key)
            if isinstance(val, (str, int, float)) and str(val).strip():
                return val
        return None
    if isinstance(v, list):
        parts = [_flatten_value(x) for x in v]
        parts = [str(p) for p in parts if p not in (None, "")]
        return ", ".join(parts) if parts else None
    return v


# Cot ma noi bo <-> cot nhan de doc. Co nhan thi khong hien ma.
_CODE_TO_LABEL_FIELD = {
    "productionStatusCodes": "productionStatusLabels",
    "productionStatusCode": "productionStatusLabel",
    "processTypes": "processTypeLabels",
    "processTypeCode": "processTypeLabel",
}


def _has_value(v):
    if v is None:
        return False
    if isinstance(v, (list, tuple, set, dict, str)):
        return len(v) > 0
    return True


def _drop_redundant_codes(row: dict) -> dict:
    """Bo cot common code khi da co cot nhan tuong ung co du lieu."""
    if not isinstance(row, dict):
        return row
    drop = {code for code, label in _CODE_TO_LABEL_FIELD.items()
            if code in row and _has_value(row.get(label))}
    return {k: v for k, v in row.items() if k not in drop} if drop else row


def _sanitize_rows(rows):
    """Drop audit columns and flatten nested objects before the rows hit the UI.

    Defensive: a template that returns raw MES records used to dump
    version/dteLogI/pk and JSON blobs straight into the chat table.
    """
    if not isinstance(rows, list):
        return rows
    out = []
    for r in rows:
        if not isinstance(r, dict):
            out.append(r)
            continue
        clean = {}
        for k, v in r.items():
            if k in _HIDDEN_ROW_FIELDS:
                continue
            fv = _flatten_value(v)
            if fv is None and isinstance(v, (dict, list)):
                continue  # unreadable nested object -> drop instead of dumping JSON
            clean[k] = fv
        if clean:
            out.append(_drop_redundant_codes(clean))
    return out


def apply_display_columns(rows, display):
    """Hide one side of every code/name column pair, in this one place (1B-G6b).

    Every tool result row passes through Planner._data_phase, which calls
    this helper, so no service hides columns itself. Pairs are found
    generically: a *_name column pairs with the same base column (partner /
    partner_name) or with base_code (material_code / material_name).
    display is {"name_code": "ten" | "ma" | "ca_hai"} (or the mode string).
    "ten" drops the code column only when every row carries a non-blank
    name; a single row without a name keeps both columns for the whole
    table (never invent a name). "ma" drops the name column. Any other
    mode, or no pair, leaves the rows unchanged. Input rows are not mutated.
    """
    if not isinstance(rows, list) or not rows:
        return rows
    mode = display.get("name_code") if isinstance(display, dict) else display
    mode = str(mode).strip().lower() if isinstance(mode, str) else ""
    if mode not in ("ten", "ma"):
        return rows
    dict_rows = [r for r in rows if isinstance(r, dict)]
    if not dict_rows:
        return rows
    keys = set()
    for r in dict_rows:
        keys.update(r.keys())
    pairs = []
    for name_col in sorted(k for k in keys if isinstance(k, str) and k.endswith("_name")):
        base = name_col[:-5]
        if base in keys:
            pairs.append((base, name_col))
        elif base + "_code" in keys:
            pairs.append((base + "_code", name_col))
    if not pairs:
        return rows
    drop = set()
    if mode == "ma":
        drop = {name_col for _code_col, name_col in pairs}
    else:
        for code_col, name_col in pairs:
            if all(isinstance(r.get(name_col), str) and r.get(name_col).strip() for r in dict_rows):
                drop.add(code_col)
    if not drop:
        return rows
    return [{k: v for k, v in r.items() if k not in drop} if isinstance(r, dict) else r for r in rows]


# (nha may, tu, den) -> moc monotonic duoc phep thu ghep OEE lai.
# Dat khi lan ghep truoc qua cham; xoa khi tac vu ham nong o nen da xong.
_OEE_SLOW_UNTIL: Dict[tuple, float] = {}
_OEE_SLOW_COOLDOWN = float(os.getenv("PROD_TABLE_REAL_OEE_COOLDOWN", "300"))

# Metric ids of the OEE tool (tools.yaml: oee, metrics): the user asked for OEE
# when the plan names one of them. OA/OP/OQ have no short ids in ontology.yaml
# metrics; their canonical ids are availability_rate / performance_rate /
# quality_rate (ontology.yaml metrics).
_OEE_METRICS = ("oee", "availability_rate", "performance_rate", "quality_rate")

_PO_SEARCH = "/productionOrder/search"


# Ten chieu chuan cua nhanh gop lenh SX. Khong lower() tron: "processType"/"prodStatus" la camelCase,
# lower() se bien chung thanh chieu la.
_PO_DIMS = {d.lower(): d for d in ("line", "month", "year", "quarter", "week", "date", "prodStatus", "model",
                                   "processType", "shift", "symptom")}


def _norm_dim(x: Any) -> str:
    """B09d2d: "Month", " month" + ZWSP, "MONTH" -> "month". Dung cung bo ky tu vo hinh voi token MES
    (str.strip() khong cat ZWSP/BOM) de mot chieu dan tu clipboard khong bi coi la chieu la.
    Ten khong nam trong _PO_DIMS giu nguyen chu hoa/thuong nhu truoc."""
    from app.adapters.mes_token import _EDGE
    s = str(x).strip(_EDGE)
    return _PO_DIMS.get(s.lower(), s)


# B09d2d: cot ty le / trung binh cua dong dien thang thieu phai la None ("khong co du lieu"), khong phai 0%:
# 0% dat ke hoach nghia la co ke hoach ma khong lam, con thang thieu la khong co gi de chia.
_RATE_KEY_RE = re.compile(r"(_percent|_pct|rate|ratio|ppm|%)\s*$|^avg", re.IGNORECASE)


# Cot chieu (lineCode, modelName, processTypeName, productionStatus...): gia tri la nhan, khong phai so.
# Khong dung startswith tron: "lineCount" la cot dem, phai ra 0.
_DIM_KEY_RE = re.compile(r"^(line|model|processtype|prodstatus|productionstatus|shift|symptom)_?(code|name|id)?$")


def _order_desc(ob: Any) -> bool:
    """B09d2d: mot noi duy nhat doc chieu cua order_by. _apply_order_by va buoc dien thang truoc day tu doc
    voi mac dinh khac nhau (thieu direction: mot ben giam, mot ben tang) -> dien xong dao nguoc thu tu.
    Thieu / None / "" / "descending" -> giam (mac dinh cu cua _apply_order_by).
    B09d2f: moi chuoi bat dau bang "asc" sau khi bo bien (ca NBSP/ZWSP/BOM dan tu clipboard), khong phan biet
    hoa/thuong, la tang: truoc day "ascending" bi coi la giam -> nguoi hoi "tang dan" nhan bang dao nguoc."""
    if not isinstance(ob, dict):
        return True
    from app.adapters.mes_token import _EDGE
    return not str(ob.get("direction") or "desc").strip(_EDGE).lower().startswith("asc")


def _khop_field(field: Any, rows: Any) -> Any:
    """B09d2f: ten cot cua order_by -> khoa that trong dong. LLM/resolver ghi "Month", " month", "OEE" trong khi
    dong mang "month"/"oee"; truoc day so khop chinh xac -> moi dong deu thieu khoa -> khong sap ma khong ai biet.
    Thu nguyen van, roi qua _norm_dim (bo bien + ten chieu lenh SX), roi lower() tren hop khoa cua MOI dong dict:
    chi xet dong dau thi dong tong / dong ghi chu thieu cot dung dau lam ca bang khong sap.
    Khong khop -> None (nguoi goi giu thu tu goc)."""
    if not isinstance(field, str) or not field or not isinstance(rows, list):
        return None
    # dict.fromkeys: giu thu tu xuat hien -> hai khoa trung khi lower() thi khoa gap truoc thang, nhu ban cu.
    keys = dict.fromkeys(k for r in rows if isinstance(r, dict) for k in r.keys())
    if not keys:
        return None
    if field in keys:
        return field
    k = _norm_dim(field)
    if k in keys:
        return k
    thap: Dict[str, Any] = {}
    for x in keys:
        thap.setdefault(str(x).lower(), x)
    if k.lower() not in thap:
        return _khop_field_ontology(field, keys, thap)
    return thap.get(k.lower())


def _khop_field_ontology(field: str, keys: Dict[Any, Any], thap: Dict[str, Any]) -> Any:
    """B09d2h: resolver/tool_selector ghi ten metric chuan (defect_count, actual_production_qty, plan_qty) nhung
    dong da gom (nhanh line / group_by list) mang totalDefectQty/totalActualQty/totalPlanQty -> khong khop ->
    "top N" tra du dong. Doc source_fields cua metric trong ontology (cung nguon voi fallback measure) thay vi
    chep bang alias rieng. Chi chay SAU ba buoc khop truc tiep: cot that cung ten luon thang alias.
    Metric khong co trong ontology / khong source field nao co trong dong -> None (luat 5, khong doan)."""
    want = field.strip().lower()
    if not want:
        return None
    mdef = None
    for name, spec in _load_ontology_metrics().items():
        if str(name).lower() == want:
            mdef = spec
            break
    src = mdef.get("source_fields") if isinstance(mdef, dict) else None
    if not isinstance(src, list):
        return None
    for s in src:
        if not isinstance(s, str):
            continue
        if s in keys:
            return s
        hit = thap.get(s.lower())
        if hit is not None:
            return hit
    return None


def _sap_theo(rows: Any, ob: Any) -> Tuple[Any, bool]:
    """B09d2f: sap theo order_by, tra (dong, da_sap_that). Nguoi goi can biet da sap that hay chua de quyet co
    cat limit: cat N dong dau cua bang chua sap la bia "top N" (luat 5).
    Chia 3 nhom roi ghep so + chuoi + thieu: mot khoa duy nhat lan float/str lam sorted() nem TypeError ->
    truoc day ca bang giu thu tu goc ma limit van cat ("N/A" giua cot OEE -> top 1 ra dong dau)."""
    if not isinstance(rows, list) or not rows or not isinstance(ob, dict):
        return rows, False
    field = _khop_field(ob.get("field"), rows)
    if field is None:
        if ob.get("field"):
            logger.info("order_by: khong co cot %r trong dong -> giu thu tu goc", ob.get("field"))
        return rows, False
    reverse = _order_desc(ob)
    so: List[Tuple[float, Any]] = []
    chu: List[Tuple[str, Any]] = []
    thieu: List[Any] = []
    for r in rows:
        if not isinstance(r, dict):
            thieu.append(r)
            continue
        v = r.get(field)
        f = None
        # "" / chi khoang trang la o trong, khong phai nhan -> thieu, khong dung truoc moi chuoi khi sap tang.
        if v is not None and not (isinstance(v, str) and not v.strip()):
            try:
                # Decimal, "1,200", "95.5" deu la so; bool la int (luat cu giu nguyen).
                # B65-1 (B09d2fv): chuoi doc qua chi_so -> "95,5" = 95.5 (truoc day bo phay ra 955, xep sai hang),
                # "95%" / ZWSP la so. chi_so khong doc duoc ma float() doc duoc ("nan", "inf") -> giu luat cu.
                if isinstance(v, str):
                    f = _chi_so.so_bang(v)
                    if f is None:
                        f = float(v)
                else:
                    f = float(v) if isinstance(v, (int, float)) else float(str(v).replace(",", ""))
            except Exception:
                chu.append((str(v), r))
                continue
        # NaN so sanh luon False -> sorted() xep lung tung ca cac dong khac; coi nhu thieu, xuong cuoi.
        if f is None or math.isnan(f):
            thieu.append(r)
        else:
            so.append((f, r))
    if not so and not chu:
        # Cot co ma moi gia tri deu thieu: "sap" ra thu tu goc -> khong duoc coi la da sap.
        logger.info("order_by: cot %r khong co gia tri nao -> giu thu tu goc", field)
        return rows, False
    try:
        # sorted() on dinh, ke ca reverse=True -> dong bang nhau giu thu tu goc.
        so_s = sorted(so, key=lambda t: t[0], reverse=reverse)
        chu_s = sorted(chu, key=lambda t: t[0], reverse=reverse)
    except Exception as e:
        logger.warning("Khong sap duoc theo %r (%s: %s) -> giu thu tu goc", field, type(e).__name__, e)
        return rows, False
    return [r for _, r in so_s] + [r for _, r in chu_s] + thieu, True


def _apply_order_by(rows: Any, ob: Any) -> Any:
    """Sap dong theo order_by {"field", "direction"}. Mot ban cap module cho moi nhanh cua _response_phase:
    truoc day hai ban long trong _response_phase lam ten nay thanh bien cuc bo cua ca ham -> nhanh adapter goi
    truoc khi dinh nghia -> UnboundLocalError bi `except: pass` nuot, cau "top 1 OEE" ra du moi dong."""
    return _sap_theo(rows, ob)[0]


def _sap_roi_cat(rows: Any, ob: Any, lim: Any) -> Any:
    """B09d2f: chi cat limit khi da sap that. tool_selector dat limit tu "top" ma khong dat order_by; cat N dong
    dau theo thu tu adapter tra (thuong la theo ten line) la bia "top N" -> tra du dong, LLM tu doc."""
    rows, ok = _sap_theo(rows, ob)
    if ok:
        return _apply_limit(rows, lim)
    if isinstance(rows, list) and len(_apply_limit(rows, lim)) < len(rows):
        logger.info("limit %r bo qua: chua sap duoc theo order_by %r -> tra du %d dong", lim, ob, len(rows))
    return rows


def _apply_limit(rows: Any, lim: Any) -> Any:
    """Cat N dong dau. 0 / am / khong doc duoc / None -> khong cat; True -> 1 (int(True), luat cu giu nguyen)."""
    if not isinstance(rows, list) or not rows:
        return rows
    try:
        n = int(lim)
    except Exception:
        return rows
    if n <= 0:
        return rows
    return rows[:n]


def _is_dim_key(k: Any) -> bool:
    s = str(k).strip().lower()
    return s in _PO_DIMS or bool(_DIM_KEY_RE.match(s))


def _zero_month_row(template: Dict[str, Any], month: str) -> Dict[str, Any]:
    """Dong cho thang thieu, dung tu tung khoa cua khuon thay vi template.copy(): truoc day dong dien chep
    lineCode/modelCode cua dong dau va giu % dat = 0. Giu du khoa (gia tri None) de bang/FE khong lech cot."""
    out: Dict[str, Any] = {}
    for k, v in template.items():
        if k == "month":
            out[k] = month
        elif k == "factoryCode":
            out[k] = v
        elif _is_dim_key(k):
            # Cot chieu (year tu extract_year la int) khong phai so luong: 0 o day la nam bia. year suy dung tu
            # thang; cac chieu khac (quarter, week, line...) khong suy chac duoc dinh dang -> None.
            if str(k).strip().lower() == "year":
                try:
                    out[k] = int(month[:4]) if isinstance(v, (int, float)) and not isinstance(v, bool) else month[:4]
                except (TypeError, ValueError):
                    out[k] = None
            else:
                out[k] = None
        elif _RATE_KEY_RE.search(str(k)):
            out[k] = None
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            out[k] = 0
        else:
            # chuoi (lineCode, modelName, date, week, "12.5%"...), dict, bool: khong co gi de chep cho thang trong
            out[k] = None
    out["month"] = month
    return out

class Planner:
    """
    Planner orchestrates execution flow:
    request -> semantic -> decision -> data -> response

    - No business logic
    - No KPI knowledge
    - No SQL
    """

    def __init__(
        self,
        semantic_resolver,
        decision_engine,
        data_adapter,
    ):
        # E312: the regex resolver module is deleted; this slot is kept
        # for call-site compatibility only (app.py builds Planner(None, ...)
        # and the slot is always None at runtime). Nothing calls it.
        self.semantic_resolver = semantic_resolver
        self.decision_engine = decision_engine
        self.data_adapter = data_adapter

    @staticmethod
    def _redact_for_log(obj: Any) -> Any:
        """Best-effort redaction for logs (never include tokens)."""
        try:
            if isinstance(obj, dict):
                out: Dict[str, Any] = {}
                for k, v in obj.items():
                    key = str(k)
                    key_lc = key.lower()

                    # Always redact auth blocks.
                    if key_lc == "auth":
                        out[key] = {"redacted": True}
                        continue

                    # Common token keys (context or otherwise).
                    from app.adapters.mes_token import la_khoa_bi_mat as _la_bm
                    if _la_bm(key):
                        out[key] = "***"
                        continue

                    if isinstance(v, dict):
                        out[key] = Planner._redact_for_log(v)
                    elif isinstance(v, list):
                        out[key] = [Planner._redact_for_log(x) for x in v]
                    else:
                        out[key] = v
                return out
            if isinstance(obj, list):
                return [Planner._redact_for_log(x) for x in obj]
        except Exception:
            return {"redacted": True}
        return obj

    async def execute(self, request: Dict[str, Any]) -> Dict[str, Any]:
        """
        Main orchestration entrypoint.

        BAI 54 v3: cua vao thu hai (ngoai app._analyze_chinh) -> khai nguoi hoi tu request["context"] qua CUNG helper
        auth_plan.nguoi_hoi (long trong /analyze: idempotent, cua ngoai thang). Request khong co context dict = KHONG
        khai -> luot MES nem ChuaKhaiNguoiHoi, khong lui im lang ve token dich vu.
        """
        from ..adapters import auth_plan

        ctx = request.get("context") if isinstance(request, dict) else None
        with auth_plan.nguoi_hoi(ctx) if isinstance(ctx, dict) else contextlib.nullcontext():
            return await self._execute_khai(request)

    async def _execute_khai(self, request: Dict[str, Any]) -> Dict[str, Any]:
        logger.info("Planner.start", extra={"request": self._redact_for_log(request)})

        # Multi-factory execution: run the same request per factory and merge.
        ctx = request.get("context") if isinstance(request, dict) else None
        if not isinstance(ctx, dict):
            ctx = {}

        # KHOAN-B8 round 2 (owner rule H62): a combined factory scope written in
        # the plan itself runs per permitted factory with separate results; it
        # takes precedence over the context factoryCodes fan-out below.
        _scope = _factory_scope_codes(request.get("_tool_plan") if isinstance(request, dict) else None)
        if len(_scope) > 1:
            return await self._execute_factory_scope(request, _scope)

        raw_codes = ctx.get("factoryCodes")
        codes: list[str] = []
        if isinstance(raw_codes, str):
            # e.g. "FAC01, DJVN1"
            parts = [p.strip() for p in raw_codes.replace(";", ",").split(",")]
            codes = [p for p in parts if p]
        elif isinstance(raw_codes, list):
            for x in raw_codes:
                s = str(x).strip()
                if s:
                    codes.append(s)

        # de-dup, preserve order
        seen: set[str] = set()
        codes = [c for c in codes if not (c in seen or seen.add(c))]

        # Keep only codes configured as factories: the frontend's factory regex
        # over-matches line/model codes (MO01, BA00...), which would fan out
        # doomed per-"factory" MES requests.
        try:
            # BAI 54 v7: URL MES doc o MOT noi (mes_cau_hinh, chung voi adapter + chot mang)
            from app.adapters import mes_cau_hinh
            known = set(mes_cau_hinh.ban_do_url_nha_may(os.environ))
            if known:
                dropped = [c for c in codes if c.strip().upper() not in known]
                if dropped:
                    codes = [c for c in codes if c.strip().upper() in known]
                    logger.info(f"Multi-factory: ignoring non-factory codes {dropped}")
        except Exception:
            pass

        if len(codes) > 1:
            merged_rows: list[dict] = []
            first_response: Dict[str, Any] | None = None
            errors: list[str] = []

            for fc in codes:
                req2 = copy.deepcopy(request)
                ctx2 = req2.get("context") if isinstance(req2, dict) else None
                if not isinstance(ctx2, dict):
                    ctx2 = {}
                ctx2["factoryCode"] = fc
                ctx2.pop("factoryCodes", None)
                req2["context"] = ctx2
                # 1B: the selector plan may carry the factory it copied from the session context (one code); in a
                # multi-factory run each pass is about its own factory, so that copy must not pin every pass to it.
                tp2 = req2.get("_tool_plan") if isinstance(req2, dict) else None
                if isinstance(tp2, dict) and isinstance(tp2.get("args"), dict) and tp2["args"].get("factory"):
                    tp2["args"]["factory"] = fc

                try:
                    resp = await self._execute_single(req2)
                    if first_response is None and isinstance(resp, dict):
                        first_response = dict(resp)

                    rows = resp.get("data") if isinstance(resp, dict) else None
                    if isinstance(rows, list):
                        for r in rows:
                            if isinstance(r, dict) and "factoryCode" not in r:
                                r["factoryCode"] = fc
                            if isinstance(r, dict):
                                merged_rows.append(r)
                except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
                    raise
                except Exception as e:
                    logger.warning(f"Multi-factory: failed to fetch data for {fc}: {e}")
                    errors.append(f"{fc}: {str(e)}")
                    continue

            # B102b v2: ngu canh luot = ke hoach cua CA yeu cau (moi nha may), khong phai nha may vong lap chot sau cung
            _chot_ke_hoach_nhieu_nha_may(codes)
            out = first_response or {"data": [], "count": 0}
            out["data"] = merged_rows
            out["count"] = len(merged_rows)
            if errors and not merged_rows:
                # All factories failed
                raise RuntimeError(f"All factories failed: {'; '.join(errors)}")
            elif errors:
                # Some factories failed - add warning to response
                out["warnings"] = errors
            return out

        # Single-factory / normal execution
        return await self._execute_single(request)

    async def _execute_factory_scope(self, request: Dict[str, Any], scope: List[str]) -> Dict[str, Any]:
        """KHOAN-B8 round 2 (owner rule H62 + the asker's MES-token policy): run a
        combined-scope plan once per permitted factory, results separate.

        Permission is anchored on the asker's SESSION factory
        (context.factoryCode, the factory of the MES token they are logged
        in with), never on scope order: permitted is the session factory
        plus the other factories the one existing source
        thuc_the.nha_may_co_quyen(session factory) confirms for the token
        (the same source the 5.1 frame path uses via app._nha_may_co_quyen).
        With no session factory, no scope factory counts as the asker's
        own. A factory outside that set is never queried: it is named in
        denied_factories and in a frame_51_no_permission note, and none of its
        figures can appear. Parts stay separate in factory_parts; the flat
        data list only concatenates the per-factory rows (each already tagged
        with its factoryCode by _execute_single), it never sums them."""
        from . import thuc_the as _tt_scope
        from ..adapters import data_notes as _dn_scope

        _tp = request.get("_tool_plan") if isinstance(request, dict) else None
        _args = _tp.get("args") if isinstance(_tp, dict) and isinstance(_tp.get("args"), dict) else {}
        _ctx_scope = request.get("context") if isinstance(request, dict) else None
        _session_raw = _ctx_scope.get("factoryCode") if isinstance(_ctx_scope, dict) else None
        _session = ""
        if isinstance(_session_raw, str) and _session_raw.strip():
            from .factory_registry import api_code as _api_code_scope

            _session = _api_code_scope(_session_raw.strip()).strip().upper()
        if _session:
            _others = await _tt_scope.nha_may_co_quyen(_session, _args)
            _permitted_set = {_session} | {str(x).strip().upper() for x in (_others or [])}
        else:
            # No session factory: nothing counts as the asker's own and the
            # permission source is anchored on a session factory, so no
            # scope factory is permitted here (fail closed, never guessed).
            _permitted_set = set()
        _permitted = [f for f in scope if f in _permitted_set]
        _denied = [f for f in scope if f not in _permitted_set]

        _parts: List[Dict[str, Any]] = []
        _first: Dict[str, Any] | None = None
        for _fc in _permitted:
            _req2 = copy.deepcopy(request)
            _ctx2 = _req2.get("context") if isinstance(_req2, dict) else None
            if not isinstance(_ctx2, dict):
                _ctx2 = {}
            _ctx2["factoryCode"] = _fc
            _ctx2.pop("factoryCodes", None)
            _req2["context"] = _ctx2
            _tp2 = _req2.get("_tool_plan") if isinstance(_req2, dict) else None
            if isinstance(_tp2, dict) and isinstance(_tp2.get("args"), dict):
                _tp2["args"]["factory"] = _fc
            _resp = await self._execute_single(_req2)
            _rows = _resp.get("data") if isinstance(_resp, dict) else None
            _rows = list(_rows) if isinstance(_rows, list) else []
            _parts.append({"factory": _fc, "data": _rows, "count": len(_rows)})
            if _first is None and isinstance(_resp, dict):
                _first = dict(_resp)
        for _f in _denied:
            _dn_scope.ghi_cau("frame_51_no_permission", factory=_tt_scope.ten_hien_thi(_f))
        _out = _first if _first is not None else {"data": [], "count": 0}
        _out["data"] = [r for p in _parts for r in p["data"]]
        _out["count"] = len(_out["data"])
        _out["factory_parts"] = _parts
        if _denied:
            _out["denied_factories"] = _denied
        return _out

    async def _execute_single(self, request: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a single-factory request through semantic->decision->data->response."""

        # 1. Semantic resolution
        semantic_plan = self._semantic_phase(request)

        # 2. Decision phase
        execution_plan = self._decision_phase(semantic_plan)

        # 2.5 KPI dynamic composition (config-driven)
        # If the user requests computed KPIs (ontology.metrics.*.formula), auto-build a computed plan
        # that fetches required base metrics and evaluates formulas. No per-KPI code required.
        execution_plan = self._maybe_build_dynamic_computed_plan(execution_plan)
        # B65-7b (P1): ghi nho cau nhieu line de _data_phase chia dong theo tung line (sau khi ke hoach da chot)
        if isinstance(execution_plan, dict) and isinstance(request.get("_nhieu_line"), dict):
            execution_plan["_nhieu_line"] = request["_nhieu_line"]
        # KHOAN-GAN-NHAT (GS E249): force day grain BEFORE the MES call so the fetched
        # rows carry a date column (wh adapter chi tra "date" khi dims co date; mes
        # adapter rows da co "date"). Computed plans (type=computed) giu nguyen grain.
        _latest_day = self._latest_day_flag(request)
        if _latest_day and isinstance(execution_plan, dict) \
                and str(execution_plan.get("type") or "").lower() != "computed":
            _gb = execution_plan.get("group_by")
            if isinstance(_gb, list):
                if "date" not in _gb:
                    execution_plan["group_by"] = [*_gb, "date"]
            elif isinstance(_gb, str):
                execution_plan["group_by"] = [_gb, "date"] if _gb else ["date"]
            elif _gb is None:
                execution_plan["group_by"] = ["date"]
        _ghi_ke_hoach_luot(semantic_plan, execution_plan)

        # 3. Data access phase
        data = await self._data_phase(execution_plan)
        _doi_chieu_luot(request, execution_plan, data)  # B107: one reconcile step, speech only

        # 4. Response (pass execution_plan so we can perform aggregations)
        response = self._response_phase(data, execution_plan)

        # KHOAN-GAN-NHAT (GS E249): loc ve ngay gan nhat co du lieu NGAY SAU _response_phase,
        # TRUOC _fill_missing_periods (dien thang trong se them lai cac ky khac; dong 0 dien
        # them co the mang ngay lon hon ngay that). Luot 1 ngay khong co ky trong de dien.
        _latest_day_marker = None
        if _latest_day:
            response, _latest_day_marker = self._filter_latest_day(response)
            # KHOAN-GAN-NHAT-V4 (GS E266): latest TRONG ky ghi ro ma trong ky rong -> app.py
            # phai noi ro ky nao. Mang latest_within + cua so da chay theo marker (chi khi
            # rong that; khong cot ngay thi giu hanh vi cu, khong phai rong-trong-ky).
            if isinstance(_latest_day_marker, dict) and _latest_day_marker.get("day") is None \
                    and not _latest_day_marker.get("no_date_column"):
                _within = self._latest_within_flag(request)
                if _within:
                    _latest_day_marker["latest_within"] = _within
                    _fs_m = execution_plan.get("filters") if isinstance(execution_plan, dict) else None
                    if isinstance(_fs_m, dict) and _fs_m.get("from") and _fs_m.get("to"):
                        _latest_day_marker["from"] = str(_fs_m["from"])[:10]
                        _latest_day_marker["to"] = str(_fs_m["to"])[:10]
        # 4.5 Fill missing periods in time range queries
        if not _latest_day:
            response = self._fill_missing_periods(response, execution_plan)

        # 4.55 An common code (D019002, D014006...) khi da co nhan de doc.
        # Dat o day chu khong trong _sanitize_rows vi nhanh gom theo line tra ve
        # thang, khong di qua bo lam sach -> truoc day van lo ma ra bang.
        try:
            _rows = response.get("data") if isinstance(response, dict) else None
            if isinstance(_rows, list):
                response["data"] = [_drop_redundant_codes(r) if isinstance(r, dict) else r
                                    for r in _rows]
        except Exception as e:
            logger.warning("Khong an duoc common code: %s", e)

        # 4.6 OEE THAT (OA x OP x OQ) tu work-calendar + loss-time, thay cho
        # con so uoc tinh sai truoc day. Chi chay khi bang co chieu line.
        response = await self._attach_real_oee(response, execution_plan)

        # Add plans to response for context extraction
        response["_semantic_plan"] = semantic_plan
        response["_execution_plan"] = execution_plan
        if isinstance(execution_plan, dict) and execution_plan.get("range_clamped"):
            response["range_clamped"] = execution_plan["range_clamped"]
        if isinstance(execution_plan, dict) and execution_plan.get("time_defaulted"):
            response["time_defaulted"] = execution_plan["time_defaulted"]
        if _latest_day_marker is not None:
            response["latest_day_with_data"] = _latest_day_marker

        # If a factoryCode is provided via context, surface it as a column for UI grouping.
        try:
            ctx = request.get("context") if isinstance(request, dict) else None
            # Nha may THUC SU da truy van (nguoi dung doi bang loi: "how about DJVN ?")
            # uu tien hon nha may trong context cu — tung gan nhan TMS cho du lieu DJVN.
            _ef = (execution_plan.get("filters") or {}) if isinstance(execution_plan, dict) else {}
            fc = _ef.get("factoryCode") or (ctx.get("factoryCode") if isinstance(ctx, dict) else None)
            rows = response.get("data") if isinstance(response, dict) else None
            if fc and isinstance(rows, list):
                for r in rows:
                    if isinstance(r, dict) and "factoryCode" not in r:
                        r["factoryCode"] = str(fc)
        except Exception:
            pass

        try:
            rc = response.get("count") if isinstance(response, dict) else None
        except Exception:
            rc = None
        logger.info("Planner.done", extra={"row_count": rc})

        return response

    @staticmethod
    def _latest_day_flag(request: Dict[str, Any]) -> bool:
        """KHOAN-GAN-NHAT: the turn asks for the nearest day WITH data (GS E249).
        Flag rides on _tool_plan.time_result.do_chi_tiet, set by doi_moc (frame path)
        or by tool_selector.reconcile_with_text (deterministic find() path)."""
        try:
            _tp = request.get("_tool_plan") if isinstance(request, dict) else None
            _tr = _tp.get("time_result") if isinstance(_tp, dict) else None
            return isinstance(_tr, dict) and _tr.get("do_chi_tiet") == "latest_day_with_data"
        except Exception:
            return False

    @staticmethod
    def _latest_within_flag(request: Dict[str, Any]):
        """KHOAN-GAN-NHAT-V4 (GS E266): key cua ky ghi ro ma 'gan nhat' bi gioi han trong do
        (time_result.latest_within, dat boi doi_moc / reconcile_with_text); None khi 'gan
        nhat' tran (lui 90 ngay)."""
        try:
            _tp = request.get("_tool_plan") if isinstance(request, dict) else None
            _tr = _tp.get("time_result") if isinstance(_tp, dict) else None
            if isinstance(_tr, dict) and _tr.get("do_chi_tiet") == "latest_day_with_data":
                _w = _tr.get("latest_within")
                return str(_w) if isinstance(_w, str) and _w.strip() else None
            return None
        except Exception:
            return None

    @staticmethod
    def _filter_latest_day(response: Dict[str, Any]):
        """KHOAN-GAN-NHAT: keep only the rows of the largest day that has records.
        Date column is "date" (wh/mes/views adapters), fallback "plan_date".
        Returns (response, marker). No row has a parseable date -> rows untouched,
        marker {"day": None, "no_date_column": True}; empty data -> {"day": None}."""
        _marker = {"day": None}
        try:
            _rows = response.get("data") if isinstance(response, dict) else None
            if not isinstance(_rows, list) or not _rows:
                return response, _marker
            _row_days = {}
            for _i, _r in enumerate(_rows):
                if not isinstance(_r, dict):
                    continue
                _v = _r.get("date") or _r.get("plan_date")
                if _v is None:
                    continue
                try:
                    _d = datetime.fromisoformat(str(_v)[:10]).date()
                except (ValueError, TypeError):
                    continue
                _row_days[_i] = _d
            if not _row_days:
                _marker["no_date_column"] = True
                return response, _marker
            _max = max(_row_days.values())
            response["data"] = [_r for _i, _r in enumerate(_rows) if _row_days.get(_i) == _max]
            response["count"] = len(response["data"])
            _marker["day"] = _max.isoformat()
            return response, _marker
        except Exception as e:
            logger.warning("Khong loc duoc ngay gan nhat: %s", e)
            return response, _marker

    async def _attach_real_oee(self, response: Dict[str, Any], execution_plan: Dict[str, Any]) -> Dict[str, Any]:
        """Ghep OA/OP/OQ/OEE thuc te vao bang san luong da gom theo line.

        Vi sao: MES khong tra ve OEE. Truoc day planner tu bia bang cach gia dinh
        Availability = 100%, tuc la coi nhu may khong bao gio dung -> con so vo nghia.
        OEE dung phai lay thoi gian lam viec theo lich (/work-calendar) tru thoi gian
        dung (/loss-time) -> OA; san luong x tact / thoi gian van hanh -> OP;
        (thuc te - loi) / thuc te -> OQ.

        Khong ap dat: nha may nao khong co du lieu lich lam viec thi bang giu nguyen,
        khong them cot rong va khong doan bua.
        """
        if os.getenv("PROD_TABLE_REAL_OEE", "true").strip().lower() not in ("1", "true", "yes"):
            return response
        if not isinstance(response, dict) or not isinstance(execution_plan, dict):
            return response
        rows = response.get("data")
        if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
            return response
        if str(execution_plan.get("entity") or "") != "production":
            return response
        # Bang OEE that thi khong can ghep them
        if any(k in rows[0] for k in ("oee_pct", "oa_pct")):
            return response

        line_key = next((k for k in ("lineCode", "line", "line_code") if k in rows[0]), None)
        if not line_key:
            return response
        filters = execution_plan.get("filters") or {}
        date_from, date_to = str(filters.get("from") or ""), str(filters.get("to") or "")
        if not date_from or not date_to:
            return response
        factory = str(filters.get("factoryCode") or "")
        if not factory:
            return response

        # Khoang cang dai, OeeService cang phai tai nhieu du lieu tho:
        # 1 thang ~1 giay, 3 thang ~45 giay. Cot OEE la phan bo sung, khong
        # duoc lam cham cau hoi san luong thuong ngay.
        # Tam thoi mo het: nguoi dung can so lieu day du. Viec chan theo
        # thoi gian se lam o mot lop rieng - van chinh duoc bang bien moi truong.
        max_days = int(os.getenv("PROD_TABLE_REAL_OEE_MAX_DAYS", "3660"))
        try:
            from datetime import date as _d
            span = (_d.fromisoformat(date_to[:10]) - _d.fromisoformat(date_from[:10])).days + 1
        except ValueError:
            return response
        if span > max_days:
            logger.info(
                "Bo qua ghep OEE: khoang %d ngay > %d (hoi rieng 'OEE theo line' neu can)",
                span, max_days)
            return response

        month_key = next((k for k in ("month", "planMonth") if k in rows[0]), None)
        # Bang theo NGAY: ghep OEE cua dung ngay do. Truoc day khoa chi co line ->
        # 30 dong cua MO01 cung mang OP trung binh ca thang, nhin nhu so tung ngay.
        day_key = None if month_key else next((k for k in ("date", "planDate") if k in rows[0]), None)
        if day_key:
            month_key = day_key
        dims = ["line"] + ((["date"] if day_key else ["month"]) if month_key else [])
        import time as _time

        from app.adapters.oee_service import get_oee_service

        slow_key = (factory, date_from, date_to)
        if _OEE_SLOW_UNTIL.get(slow_key, 0.0) > _time.monotonic():
            # Lan truoc qua cham va cache chua san sang -> dung thu lai, tra bang ngay.
            return response

        oee_plan = {
            "filters": {"factoryCode": factory, "from": date_from, "to": date_to},
            "group_by": dims,
            "fixed_params": {"view": "oee"},
        }
        # The user asked for OEE (or one of its parts) when the plan names one
        # of the OEE metrics; otherwise the graft is only a bonus column and
        # gets a short wait. Read from the plan fields, never from the raw wording.
        _asked_oee = any(
            str(m).strip().lower() in _OEE_METRICS
            for _field in ("frame_metrics", "metrics")
            for m in (execution_plan.get(_field) or [])
            if isinstance(m, str)
        )
        budget = float(os.getenv("PROD_TABLE_REAL_OEE_TIMEOUT", "180" if _asked_oee else "90"))
        try:
            oee_rows = await asyncio.wait_for(get_oee_service().execute(oee_plan), timeout=budget)
        except asyncio.TimeoutError:
            # Tra bang ngay, dong thoi ham nong cache de lan hoi sau co cot OEE.
            logger.info(
                "Ghep OEE qua %.0fs (%s %s..%s) -> tra bang truoc, ham nong cache o nen",
                budget, factory, date_from, date_to)
            _OEE_SLOW_UNTIL[slow_key] = _time.monotonic() + _OEE_SLOW_COOLDOWN

            async def _warm():
                try:
                    await get_oee_service().execute(oee_plan)
                    # Du lieu da nam trong cache: cho phep ghep lai ngay lan sau.
                    _OEE_SLOW_UNTIL.pop(slow_key, None)
                    logger.info("Ham nong OEE xong (%s %s..%s), lan hoi sau se co cot OEE",
                                factory, date_from, date_to)
                except Exception as we:
                    logger.info("Ham nong OEE that bai: %s", we)

            try:
                asyncio.create_task(_warm())
            except RuntimeError:
                pass
            return response
        except _auth_plan.LOI_KHAI_BAO:
            raise  # BAI 54 v4: chua khai / tron quyen la loi cua MA -> noi len, khong thanh ghi chu "MES loi"
        except Exception as e:
            logger.warning("Khong ghep duoc OEE that (bo qua): %s: %s", type(e).__name__, e)
            # B62d: luong phu (khong chan bang san luong) -> giu nuot, chi them nhan token/quyen de van hanh phan biet
            from app.adapters.errors import MesAuthError as _MAE, la_loi_token as _llt
            if isinstance(e, _MAE):
                logger.info("[OEE] ghep OEE that: MES tu choi (%s)", "oee_token" if _llt(e) else "oee_quyen")
                # BAI 54: MES tu choi token NGUOI HOI cho luot phu -> bo cot, KHONG lui ve token dich vu (token lay qua
                # auth_plan.token_nguoi_hoi: yeu cau co token thi luot nao cung la token do). Ghi chu dung ly do (B93).
                from app.adapters import data_notes as _dn
                from app.adapters.errors import la_loi_cau_hinh as _llch
                if _llch(e):
                    pass  # B82: 601 do cau hinh Sun, khong phai quyen / token cua nguoi hoi -> ghi chu "MES loi" chung o duoi
                else:
                    # BAI 56 (gop sun/job): cau vi/en/ko o khung_tra_loi
                    from app.ai import khung_tra_loi as _ktl
                    _ma = "oee_ghep_token" if _llt(e) else "oee_ghep_quyen"
                    _dn.mark_note(_ktl.cau(_ma, "vi"), _ktl.cau(_ma, "en"), _ktl.cau(_ma, "ko"))
                if not _llch(e):
                    return response
            # Bang thieu cot OEE ma khong noi gi thi nguoi doc tuong nha may khong co OEE; chi tiet loi
            # (URL, token...) chi o log, khong dua ra man hinh
            from app.adapters import data_notes
            data_notes.ghi_cau("pl_oee_loi")
            return response

        index = {}
        for r in oee_rows or []:
            # Truoc day bo ca dong khi oee_pct rong. Nay OP co the bi bo rieng
            # (lich lam viec thieu ngay) trong khi OA/OQ van dung -> giu lai
            # dong nao con it nhat mot chi so hop le, gan tung cot mot.
            if not isinstance(r, dict) or all(
                    r.get(f) is None for f in ("oa_pct", "op_pct", "oq_pct", "oee_pct")):
                continue
            _pk = "date" if day_key else "month"
            key = (str(r.get("line") or ""), str(r.get(_pk) or "")[:10]) if month_key else (str(r.get("line") or ""),)
            index[key] = r
        if not index:
            logger.info("Nha may %s chua co du lieu lich lam viec/loss time -> khong hien OEE", factory)
            return response

        matched = 0
        for row in rows:
            if not isinstance(row, dict):
                continue
            key = ((str(row.get(line_key) or ""), str(row.get(month_key) or "")[:10 if day_key else 7])
                   if month_key else (str(row.get(line_key) or ""),))
            src = index.get(key)
            if not src:
                continue
            matched += 1
            row["OA %"] = src.get("oa_pct")
            row["OP %"] = src.get("op_pct")
            row["OQ %"] = src.get("oq_pct")
            row["OEE %"] = src.get("oee_pct")
        logger.info("Ghep OEE that cho %d/%d dong (nha may %s)", matched, len(rows), factory)
        return response

    def _fill_missing_periods(self, response: Dict[str, Any], execution_plan: Dict[str, Any]) -> Dict[str, Any]:
        """Fill missing months/dates in time range queries with zero values."""
        _truoc_cat, self._truoc_cat = getattr(self, "_truoc_cat", None), None
        try:
            # Composite adapters carry their own column contract; injecting the
            # production-shaped zero rows (totalActualQty...) corrupts their result.
            # B11b2: hoi_sau cung vay (dong nghi pham khong co cot thang, bu dong 0 = nghi pham gia).
            # B10s2b1: tra_kho cung vay (cot do LLM dat ten, bu dong 0 = so bia).
            if str(execution_plan.get("adapter") or "").lower() in ("oee", "wh", "supply", "views", "hoi_sau",
                                                                    "tra_kho"):
                return response
            # Only fill for time range queries with month grouping
            group_by = execution_plan.get("group_by")
            # B09d2d: chuan hoa giong _normalize_group_by cua _response_phase ("Month", ZWSP -> "month"), chi cho
            # lenh SX; endpoint khac giu so khop chinh xac vi _response_phase cua chung khong doi chuoi -> dong tho,
            # dien them dong "month" vao bang tho la sai.
            if execution_plan.get("endpoint") == _PO_SEARCH:
                if isinstance(group_by, str):
                    group_by = [p for p in (_norm_dim(s) for s in group_by.split(",")) if p]
                elif isinstance(group_by, list):
                    group_by = [_norm_dim(s) for s in group_by]
            if not group_by or (isinstance(group_by, list) and "month" not in group_by) or (isinstance(group_by, str) and group_by != "month"):
                return response
            # B09d2d: co limit hoac sap theo cot khac month = cau top-N -> dong 0 chen vao se vuot limit va bi
            # sap lai theo thang, pha thu tu. Doi lai: "thang thap nhat" khong thay thang trong (ghi de-xuat).
            # B65-1 (B09d2dv, vong sua): cau xep hang chi xep + cat tren dong that; thang trong neu rieng (ghi chu +
            # thang_khong_du_lieu), khong chen dong 0. Khong co bang truoc cat (goi thang, chua sap that) -> None,
            # giu luat cu ben duoi.
            _xh = self._dien_thang_xep_hang(response, execution_plan, _truoc_cat)
            if _xh is not None:
                return _xh
            _lim = execution_plan.get("limit")
            # limit=True: _apply_limit coi la 1 -> cung la cau top-N, khong dien.
            if _lim is True:
                return response
            try:
                if _lim is not None and not isinstance(_lim, bool) and int(_lim) > 0:
                    return response
            except (TypeError, ValueError):
                pass
            _ob = execution_plan.get("order_by")
            _ob_field = _ob.get("field") if isinstance(_ob, dict) else _ob
            if _ob_field and (not isinstance(_ob_field, str) or _norm_dim(_ob_field) != "month"):
                return response
            # Sap lai sau khi dien phai giu chieu nguoi hoi: "month desc" ma tra 10,11,12,01 la sai thu tu.
            # Dang {"field": "month"}: _apply_order_by da sap -> doc chieu cung ham voi no. Dang khac
            # ({"column": ...}) buoc truoc khong sap -> chi giam khi nguoi hoi ghi ro "desc" nhu cu.
            if isinstance(_ob, dict) and isinstance(_ob.get("field"), str) and _ob.get("field"):
                _desc = _order_desc(_ob)
            else:
                _desc = isinstance(_ob, dict) and str(_ob.get("direction") or "").strip().lower() == "desc"

            # Date range might be at top level or in filters
            filters = execution_plan.get("filters") or {}
            from_date = execution_plan.get("from") or filters.get("from")
            to_date = execution_plan.get("to") or filters.get("to")
            if not from_date or not to_date:
                return response
            
            rows = response.get("data")
            if not isinstance(rows, list):
                rows = []
                response["data"] = rows
            
            # Parse date range
            from datetime import datetime
            from_dt = datetime.strptime(from_date[:7], "%Y-%m")  # YYYY-MM
            to_dt = datetime.strptime(to_date[:7], "%Y-%m")
            
            # Generate all months in range
            current = from_dt
            all_months = []
            while current <= to_dt:
                all_months.append(f"{current.year:04d}-{current.month:02d}")
                # Next month
                if current.month == 12:
                    current = current.replace(year=current.year + 1, month=1)
                else:
                    current = current.replace(month=current.month + 1)
            
            # Find existing months in response
            existing_months = set()
            for row in rows:
                if isinstance(row, dict):
                    month = row.get("month")
                    if month:
                        existing_months.add(str(month)[:7])

            # B09d2d/B09d2e: khong co thang nao that thi khong co gi de "dien cho du":
            #  - rows rong / khong co dong dict: dien thang toan 0 la bia so (luat 5); de rong, duong sau bao
            #    "khong co du lieu".
            #  - co dong ma khong dong nao mang month (vd dong loi /process-defect de ngay o defectDate): moi
            #    thang deu bi coi la thieu -> chen dong 0 cho chinh thang dang co loi that.
            if not existing_months:
                return response

            # B09d2d: so theo TAP thang, khong dem: dong thang lech UTC (vd 2025-09 khi hoi 10..01) lam so thang
            # bang nhau du thang 12 van thieu -> truoc day khong dien.
            # Never fabricate rows for months that have not happened yet ("no data" must stay "no data").
            from datetime import date as _date
            current_month = gio_vn.hom_nay().strftime("%Y-%m")
            missing = [m for m in all_months if m <= current_month and m not in existing_months]
            if missing:
                # existing_months khac rong -> chac chan co dong dict lam khuon
                template = next(r for r in rows if isinstance(r, dict))
                for month in missing:
                    rows.append(_zero_month_row(template, month))
                # B09d2f: dong dien trong bang trong y het dong that co so 0 -> nguoi doc tuong thang do lam 0 cai.
                # Bao bang ghi chu co dinh (app.py gan vao dau cau tra loi, khong qua LLM) va mot khoa meta
                # cua response; khong them cot vao dong de khong lech hop dong cot voi FE.
                from app.adapters import data_notes
                _ds = ", ".join(missing)
                data_notes.ghi_cau("pl_thang_trong_pad", ds=_ds)
                response["thang_khong_du_lieu"] = list(missing)

                # month None/rong (planDate hong) nam cuoi; truoc day so None voi chuoi -> TypeError, nuot mat
                # ca buoc sap. Phan tu khong phai dict cung xuong cuoi thay vi lam vo .get.
                # Sort on dinh 2 luot: luot 1 theo thang (dao neu desc), luot 2 day dong khong co thang xuong
                # cuoi ma khong dao chung theo desc.
                def _mval(x):
                    m = x.get("month") if isinstance(x, dict) else None
                    return str(m) if m else ""
                rows.sort(key=_mval, reverse=_desc)
                rows.sort(key=lambda x: not _mval(x))
                response["data"] = rows
                response["count"] = len(rows)
                logger.info(f"Filled {len(missing)} missing months in range {from_date} to {to_date}")
        
        except Exception as e:
            logger.warning(f"Failed to fill missing periods: {e}")

        return response

    def _dien_thang_xep_hang(self, response: Dict[str, Any], execution_plan: Dict[str, Any],
                             truoc_cat: Any) -> Any:
        """B65-1 (B09d2dv): neu rieng thang thieu cho cau xep hang / top-N (limit, order_by cot khac month).

        Bang trong response da bi cat limit -> thang bi cat trong giong thang khong co du lieu. Thang thieu tinh
        tren bang DAY DU truoc khi cat (_response_phase ghi o self._truoc_cat). Thang thieu KHONG thanh dong 0 trong
        bang xep hang (vong sua: dong 0 tung bi chon la "thap nhat"); chi ghi chu + khoa thang_khong_du_lieu.
        Tra None (nguoi goi giu luat cu: khong dien) khi khong phai cau top-N, khi khong co bang truoc cat cua
        CHINH response nay (goi thang), khi bang chua sap that (luc do limit cung khong cat), hoac khong thieu."""
        lim = execution_plan.get("limit")
        ob = execution_plan.get("order_by")
        co_lim = lim is True
        if not co_lim and lim is not None and not isinstance(lim, bool):
            try:
                co_lim = int(lim) > 0
            except (TypeError, ValueError, OverflowError):
                co_lim = False
        cot = ob.get("field") if isinstance(ob, dict) else ob
        khac_thang = bool(cot) and (not isinstance(cot, str) or _norm_dim(cot) != "month")
        if not (co_lim or khac_thang):
            return None
        if not (isinstance(truoc_cat, tuple) and len(truoc_cat) == 2 and isinstance(response, dict)
                and truoc_cat[0] is response.get("data")):
            return None
        du = truoc_cat[1]
        if not isinstance(du, list) or not _sap_theo(du, ob)[1]:
            return None
        filters = execution_plan.get("filters") or {}
        tu = execution_plan.get("from") or filters.get("from")
        den = execution_plan.get("to") or filters.get("to")
        if not tu or not den:
            return None
        try:
            a = datetime.strptime(str(tu)[:7], "%Y-%m")
            b = datetime.strptime(str(den)[:7], "%Y-%m")
        except ValueError:
            return None
        cac_thang = []
        y, m = a.year, a.month
        while (y, m) <= (b.year, b.month):
            cac_thang.append("%04d-%02d" % (y, m))
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        co = {str(r.get("month"))[:7] for r in du if isinstance(r, dict) and r.get("month")}
        if not co:
            # Khong co thang that nao -> dien la bia so (luat 5), nhu nhanh thuong.
            return None
        nay = gio_vn.hom_nay().strftime("%Y-%m")
        vang = [t for t in cac_thang if t <= nay and t not in co]
        if not vang:
            return None
        # B65-1 vong sua: dong dien 0 KHONG duoc vao xep hang — truoc day sap chung voi dong that nen top-N tang
        # dan chon thang trong lam "thap nhat" (0 khong phai so do, luat 5). Bang giu nguyen phan da sap + cat tren
        # dong that; thang trong chi neu rieng (ghi chu + khoa meta), khong chen dong.
        from app.adapters import data_notes
        ds = ", ".join(vang)
        data_notes.ghi_cau("pl_thang_trong_xh", ds=ds)
        response["thang_khong_du_lieu"] = list(vang)
        logger.info("Xep hang: %d thang khong co du lieu (%s) neu rieng, khong xep", len(vang), ds)
        return response

    def _maybe_build_dynamic_computed_plan(self, execution_plan: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(execution_plan, dict):
            return execution_plan
        if str(execution_plan.get("type") or "").lower() == "computed":
            return execution_plan

        requested = execution_plan.get("metrics")
        if not isinstance(requested, list) or not requested:
            return execution_plan

        metrics_cfg = _load_ontology_metrics()
        if not metrics_cfg:
            return execution_plan

        base_metrics, computed_metrics = _resolve_metric_dependencies(requested, metrics_cfg)
        if not computed_metrics:
            return execution_plan

        # Build computed plan with one step per required base metric.
        steps = []
        for bm in base_metrics:
            mdef = metrics_cfg.get(bm) if isinstance(metrics_cfg, dict) else None
            entity = None
            if isinstance(mdef, dict):
                entity = mdef.get("entity")
            steps.append({"template_metric": bm, "entity": entity, "as": bm})

        # The response phase can infer variables mapping from depends_on if not supplied.
        formula_specs = [{"metric": cm} for cm in computed_metrics]

        out = {
            "type": "computed",
            "entity": execution_plan.get("entity"),
            "action": execution_plan.get("action"),
            "group_by": execution_plan.get("group_by") or ["date"],
            "filters": dict(execution_plan.get("filters") or {}),
            "metrics": requested,
            "base_metrics": base_metrics,
            "steps": steps,
            "formula": formula_specs,
            "viz": execution_plan.get("viz") or "table",
        }

        return out

    # ------------------------------------------------------------------
    # Internal phases (kept explicit for debuggability)
    # ------------------------------------------------------------------

    def _semantic_phase(self, request: Dict[str, Any]) -> Dict[str, Any]:
        logger.debug("Planner.semantic.start")
        # G2: ke hoach da duoc lop schema chon va kiem hop le -> dung thang,
        # khong chay lai loat regex doan chu de/thoi gian/chieu nhom.
        tp = request.get("_tool_plan") if isinstance(request, dict) else None
        if isinstance(tp, dict) and tp.get("entity"):
            from . import tool_selector

            ctx = request.get("context") or {}
            if not isinstance(ctx, dict):
                ctx = {}  # Planner co the bi goi thang (khong qua app.py) voi context hong
            # BAI 54 v4: KHONG chep token nguoi hoi vao plan (vong 3 chon token tu ctx roi chep vao plan["auth"] = nguon
            # thu hai). Token MES chi lay tu khai bao auth_plan.nguoi_hoi (Planner.execute / _analyze_chinh).
            plan = tool_selector.to_semantic_plan(tp, str(request.get("original_input")
                                                          or request.get("user_input") or ""))
            # Nha may co the den tu context cua trang MES chu khong tu cau hoi.
            if not (plan["params"].get("factoryCode")):
                fc = ctx.get("factoryCode") or ctx.get("factory")
                if fc:
                    plan["params"]["factoryCode"] = str(fc).upper()
            self._merge_ten_goi(plan, request)
            logger.info("[Schema] dung ke hoach tu schema: %s %s", plan["entity"], sorted(plan["params"]))
            return plan
        # GO-FB-PLANNER (E564/E565): no schema ticket, no regex fallback.
        # The request is not understood: ask back with the existing
        # catalog entry instead of answering from a guessed plan.
        from app.ai.khung_tra_loi import CauLoi

        raise CauLoi.tu_ma("llm_unclear", "no_tool_plan")

    @staticmethod
    def _merge_ten_goi(plan: Dict[str, Any], request: Dict[str, Any]) -> None:
        """B07b: ma tu ten goi da duyet (app.py tra truoc) vao params. setdefault: ma nguoi dung go thang
        ("line CA01") van thang. Co lineCode thi bo lineName: "line rotor a" de lai lineName='rotor' se loc
        lan theo ten (ca ROTOR ASS'Y - B) chen len ma RA01.

        B07b2: khoa ten goi BO vi cau neu >= 2 ma ("line CA01 va line motor") -> go ca khoa do lan cac khoa anh em
        resolver tu doc tu cau (_LINE_RE ra lineCode=CA01, _LINE_NAME_RE ra lineName='rotor'): khong thi bang chi con
        mot line trong khi ghi chu noi "toan nha may". Ghi chu tao O DAY tu bo loc cuoi cung, khong tu doan."""
        tg = request.get("_ten_goi") if isinstance(request, dict) else None
        if not isinstance(plan, dict):
            return
        params = plan.get("params")
        bo = Planner._ten_goi_bo(request, params if isinstance(params, dict) else {})
        if not isinstance(params, dict):
            if not tg and not bo:
                return
            params = plan["params"] = {}
        from .ten_goi_map import KHOA_ANH_EM, _co_trong_cau, chuan, ghi_chu_nhieu_ma, la_ma_bi_cat, la_ten_cua_ma

        for khoa in bo:
            for k in KHOA_ANH_EM.get(khoa, (khoa,)):
                params.pop(k, None)
        if isinstance(tg, dict):
            # Cung thu tu nha may voi _ten_goi_bo / app.py: nha may nguoi dung go (params) truoc context cua phien.
            # Khong co nha may -> la_ten_cua_ma xet moi nha may nhu truoc.
            _ctx = request.get("context") if isinstance(request.get("context"), dict) else {}
            fac = params.get("factoryCode") or _ctx.get("factoryCode") or _ctx.get("factory")
            # B55a: khoa den tu ho so ca nhan ("chuyen toi"). Gia tri co san KHONG nam trong cau nguoi dung go = LLM /
            # resolver tu dat tu cum "chuyen toi" (lineName="toi") -> thay bang ma ho so. Ma go thang van giu.
            ca_nhan = request.get("_ca_nhan") if isinstance(request.get("_ca_nhan"), list) else []
            cau = str(request.get("original_input") or request.get("user_input") or "")
            for k, v in tg.items():
                if not v or k in bo:
                    continue
                # Gia tri co san la TEN cua chinh ma ten goi tim duoc (LLM: model="ROTOR BELL") -> thay bang ma; loc
                # nguyen ma theo ten ra 0 dong. Gia tri la ma nguoi dung go (khac ten) thi van giu (setdefault).
                if k in params and la_ten_cua_ma(params[k], k, v, factory=fac):
                    params[k] = v
                # B07c1: LLM cat duoi ma ("line ass b" -> 'ASS', can ASSB) -> loc ra 0 dong im lang. Chi thay khi gia tri
                # la tien to cua ma ten goi va khong phai ma khac cua nha may; ma that nguoi go (CA01, ARMA) van giu.
                elif k in params and la_ma_bi_cat(params[k], k, v, factory=fac):
                    params[k] = v
                # None / chuoi rong: setdefault giu nguyen gia tri rong -> mat ma ten goi
                elif params.get(k) is None or (isinstance(params.get(k), str) and not params[k].strip()):
                    params[k] = v
                elif k in ca_nhan and params.get(k) and not _co_trong_cau(str(params[k]), chuan(cau)):
                    params[k] = v
                else:
                    params.setdefault(k, v)
        ma_go = request.get("_ma_go") if isinstance(request, dict) else None
        if isinstance(ma_go, dict) and ma_go:
            Planner._ap_ma_go(params, ma_go, bo)
        if params.get("lineCode"):
            params.pop("lineName", None)
        # B65-7b (P1): cau >= 2 line o cong cu ho tro -> tach tung line, nen lineCode KHONG con la "chua tach" (khong
        # ghi chu (a) cho khoa nay; khoa khac nhu modelCode van ghi). linePks chi dat khi MOI line deu co PK that.
        nhieu = request.get("_nhieu_line") if isinstance(request, dict) else None
        if isinstance(nhieu, dict) and isinstance(nhieu.get("lines"), list) and len(nhieu["lines"]) >= 2:
            params.pop("lineCode", None)
            params.pop("lineName", None)
            params["lineCodes"] = list(nhieu["lines"])
            pkd = nhieu.get("pk") if isinstance(nhieu.get("pk"), dict) else {}
            if all(pkd.get(m) for m in nhieu["lines"]):
                params["linePks"] = ",".join(str(pkd[m]) for m in nhieu["lines"])
            else:
                params.pop("linePks", None)
            bo = {k: v for k, v in bo.items() if k != "lineCode"}
        if bo:
            from app.adapters import data_notes

            ctx = request.get("context") if isinstance(request.get("context"), dict) else {}
            for vi, en, ko in ghi_chu_nhieu_ma(bo, params, ctx.get("factoryCode"), co_ko=True):
                data_notes.mark_note(vi, en, ko, dau=True)

    @staticmethod
    def _ap_ma_go(params: Dict[str, Any], ma_go: Dict[str, Any], bo: Any = None) -> None:
        """B65-7 luot 2 (hoi thoai 1861): {ma nguoi dung go: khoa bo loc} da KIEM trong danh muc kho (app.py) thang
        loai LLM / resolver doan theo hinh dang ma — "g5592-ra0-cw" la model, LLM dat lineCode -> 0 dong.
        Ma do nam o khoa loai khac -> go; khoa dung chi dat khi loai do co DUNG mot ma go va khong thuoc khoa bo
        (>= 2 ma cung loai: khong lay mot ma lang le — _merge_ten_goi / ghi chu nhieu ma lo)."""
        from .ten_goi_map import KHOA_ANH_EM

        def _k(v: Any) -> str:
            return re.sub(r"[^A-Za-z0-9]", "", str(v or "")).upper()

        theo_khoa: Dict[str, List[str]] = {}
        for ma, khoa in ma_go.items():
            if isinstance(ma, str) and ma.strip() and khoa in KHOA_ANH_EM:
                theo_khoa.setdefault(khoa, []).append(ma.strip())
        for khoa, ds in theo_khoa.items():
            ks = {_k(x) for x in ds}
            for khac, anh_em in KHOA_ANH_EM.items():
                if khac == khoa:
                    continue
                for k2 in anh_em:
                    v = params.get(k2)
                    if isinstance(v, str) and _k(v) in ks:
                        logger.info("[MaGo] %s=%s la %s theo danh muc -> bo", k2, v, khoa)
                        params.pop(k2, None)
                    elif isinstance(v, list):
                        con = [x for x in v if _k(x) not in ks]
                        if len(con) != len(v):
                            if con:
                                params[k2] = con
                            else:
                                params.pop(k2, None)
            if len(ks) == 1 and khoa not in (bo or {}):
                params[khoa] = ds[0]

    @staticmethod
    def _ten_goi_bo(request: Any, params: Dict[str, Any]) -> Dict[str, List[str]]:
        """{key: [code...]} set keys. app.py ALWAYS supplies _ten_goi_bo (even empty), so the chat path never
        recomputes it from the sentence. A direct Planner caller without _ten_goi_bo gets {} here (plus typed
        codes merged by _gop_ma_go_thang); name lookup from the sentence is app.py's job, not Planner's."""
        if not isinstance(request, dict):
            return {}
        text = request.get("original_input") or request.get("user_input")
        if "_ten_goi_bo" in request:
            bo = request.get("_ten_goi_bo")
            bo = bo if isinstance(bo, dict) else {}
        else:
            bo = {}
        return Planner._gop_ma_go_thang(bo, text, request.get("_ma_go"))

    @staticmethod
    def _gop_ma_go_thang(bo: Any, text: Any, ma_go: Any = None) -> Dict[str, List[str]]:
        """B07f: ten_goi chi biet TEN goi -> "line CA01 va line MO01" (hai MA go thang) khong vao khoa bo, resolver
        lay CA01 va MO01 mat im lang. Gop ma go thang vao bo: khoa co >= 2 ma go thang, hoac khoa da bo vi ten goi
        (them ca ma go thang le, de ghi chu neu du). Chi nhan khoa trong KHOA_ANH_EM + gia tri list: khoa la
        (factoryCode) se bi _merge_ten_goi go khoi params; chuoi "CA01" list() ra tung ky tu."""
        from .scope_filters import extract_multi_codes
        from .ten_goi_map import KHOA_ANH_EM

        out: Dict[str, List[str]] = {}
        if isinstance(bo, dict):
            for k, v in bo.items():
                if str(k) in KHOA_ANH_EM and isinstance(v, (list, tuple)):
                    ma = [str(x).strip().upper() for x in v if str(x or "").strip()]
                    if ma:
                        out[str(k)] = list(dict.fromkeys(ma))
        if isinstance(ma_go, dict) and ma_go:
            # B65-7 luot 4: ma go DA KIEM trong danh muc kho (app.py _kiem_ma_go) -> >= 2 ma cung khoa la nguoi dung
            # neu that, du noi bang "hoac" / "so voi" / "vs" / "과" (extract_multi_codes chi doc va / and / ","
            # nen truoc day giu lang le ma dau).
            from .thuc_the import ma_nhieu_cung_khoa

            chon = [{"ma": m, "khoa": k} for m, k in ma_go.items() if isinstance(m, str)]
            for k, codes in ma_nhieu_cung_khoa({"chon": chon}).items():
                if k in KHOA_ANH_EM:
                    out[k] = list(dict.fromkeys(out.get(k, []) + [c.upper() for c in codes]))
        if not text:
            return out
        for k, codes in extract_multi_codes(str(text), toi_thieu=1).items():
            if k not in KHOA_ANH_EM or (k not in out and len(codes) < 2):
                continue
            out[k] = list(dict.fromkeys(out.get(k, []) + codes))
        return out

    def _decision_phase(self, semantic_plan: Dict[str, Any]) -> Dict[str, Any]:
        logger.debug("Planner.decision.start")
        result = self.decision_engine.decide(semantic_plan)
        logger.debug("Planner.decision.done", extra={"execution_plan": self._redact_for_log(result)})
        return result

    async def _data_phase(self, execution_plan: Dict[str, Any]):
        logger.debug("Planner.data.start")
        # Computed template: run steps and return named payloads
        if str(execution_plan.get("type") or "").lower() == "computed":
            steps = execution_plan.get("steps") or []
            if not isinstance(steps, list) or not steps:
                return {"__computed__": []}

            results: Dict[str, Any] = {}
            for step in steps:
                if not isinstance(step, dict):
                    continue
                tid = step.get("template_id")
                alias = step.get("as") or tid

                # Dynamic computed plan: step might specify a metric instead of a template_id.
                step_metric = step.get("template_metric")
                step_entity = step.get("entity")
                if not tid and step_metric:
                    # Force QueryBuilder selection by metric
                    subplan = {
                        "entity": (step_entity or execution_plan.get("entity")),
                        "action": execution_plan.get("action"),
                        "group_by": execution_plan.get("group_by"),
                        "filters": dict(execution_plan.get("filters") or {}),
                        "metrics": [str(step_metric)],
                    }
                    # BAI 54 v3 (cung luat "thieu thi im lang"): QueryBuilder loi KHONG nuot -> truoc day subplan khong
                    # endpoint di tiep (POST /report, nay MesChuaCoApi) giau loi ma thanh "chua co API". Duong chinh
                    # (decision_engine) cung khong boc try.
                    from .query_builder import QueryBuilder

                    subplan = QueryBuilder().build(subplan)

                    # Guard: the selected template may lack a measure block (or carry one
                    # for a different metric) — then aggregation would COUNT ROWS instead of
                    # summing the metric field. Fall back to ontology source_fields.
                    # BAI 54 v3: khong nuot loi o day — nuot thi buoc nay DEM DONG thay vi cong truong, so sai im lang.
                    mdef = _load_ontology_metrics().get(str(step_metric)) or {}
                    src_fields = mdef.get("source_fields")
                    meas = subplan.get("measure")
                    meas_var = str(meas.get("var") or "") if isinstance(meas, dict) else ""
                    if src_fields and meas_var != str(step_metric):
                        subplan["measure"] = {"var": str(step_metric), "op": "sum", "field": list(src_fields)}
                        logger.info(
                            f"Step '{step_metric}': template {subplan.get('template_id')} has no matching measure; "
                            f"using ontology source_fields {src_fields}"
                        )

                    rows = await self.data_adapter.execute(subplan)
                    results[str(alias or step_metric)] = {"rows": rows, "plan": subplan}
                    continue

                if not tid:
                    continue

                # Subplan: same filters/group_by as parent, but force template_id
                subplan = {
                    "entity": execution_plan.get("entity"),
                    "action": execution_plan.get("action"),
                    "group_by": execution_plan.get("group_by"),
                    "filters": dict(execution_plan.get("filters") or {}),
                    "metrics": None,
                    "template_id": tid,
                }
                # Let QueryBuilder enrich method/endpoint/query mapping (loi -> noi ra, xem buoc metric o tren)
                from .query_builder import QueryBuilder

                subplan = QueryBuilder().build(subplan)

                rows = await self.data_adapter.execute(subplan)
                await self._learn_line_names_if_needed(rows, subplan)
                rows = apply_scope_filters(rows, subplan.get("filters") or {})
                rows = _chia_nhieu_line(rows, execution_plan)
                if (subplan.get("filters") or {}).get("lineCodes"):
                    execution_plan.setdefault("filters", {})["lineCodes"] = subplan["filters"]["lineCodes"]
                results[str(alias)] = {"rows": rows, "plan": subplan}

            logger.debug("Planner.data.done", extra={"computed_steps": list(results.keys())})
            return results

        result = await self.data_adapter.execute(execution_plan)
        await self._learn_line_names_if_needed(result, execution_plan)
        # Inline scope ("line CA01", "máy X") is applied on rows: not every MES
        # endpoint accepts it as a query param, and the OEE service aggregates locally.
        result = apply_scope_filters(result, execution_plan.get("filters") or {})
        result = _chia_nhieu_line(result, execution_plan)
        # 1B-G6b: the single name/code hiding point for every tool result,
        # before the response (and answer blocks) are built from these rows.
        _display = (execution_plan.get("filters") or {}).get("_display") if isinstance(execution_plan, dict) else None
        result = apply_display_columns(result, _display)
        logger.debug("Planner.data.done", extra={"rows": len(result)})
        return result

    async def _learn_line_names_if_needed(self, rows, plan) -> None:
        """Nguoi dung goi line bang ten ma bang chi co ma: hoc ten tu bang san luong.

        Chi goi them MES khi that su can (co ten line, chua doi duoc ra ma).
        """
        from .scope_filters import learn_line_names, resolve_line_name

        f = (plan or {}).get("filters") or {}
        word = f.get("lineName")
        if not word or f.get("lineCode"):
            return
        learn_line_names(rows, f.get("factoryCode"))
        if resolve_line_name(word, f.get("factoryCode")):
            return
        if isinstance(rows, list) and any(isinstance(r, dict) and r.get("lineName") for r in rows):
            return  # bang da co ten line, loc truc tiep duoc
        try:
            from .query_builder import QueryBuilder

            probe = QueryBuilder().build({
                "entity": "production", "action": "statistic", "group_by": ["line"],
                "filters": {k: f.get(k) for k in ("factoryCode", "from", "to") if f.get(k)},
                "metrics": None, "template_id": "prod.stat.line",
            })
            learn_line_names(await self.data_adapter.execute(probe), f.get("factoryCode"))
            logger.info("Hoc ten line cho %s de loc %r: %s", f.get("factoryCode"), word,
                        resolve_line_name(word, f.get("factoryCode")))
        except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
            raise
        except Exception as e:
            logger.warning("Khong hoc duoc ten line (%s): %s", type(e).__name__, e)

    def _response_phase(self, data, execution_plan=None):
        logger.debug("Planner.response.start")
        # B65-1 (B09d2dv): bang truoc khi cat limit, cho _fill_missing_periods; xoa o dau moi lan de khong mang
        # bang cua cau truoc sang.
        self._truoc_cat = None
        # "Liet ke PO..." (action=query) muon DANH SACH ban ghi, khong phai so tong hop.
        # Sanitizer da bo cot audit va lam phang object nen bang van doc duoc.
        if isinstance(execution_plan, dict) and str(execution_plan.get("action") or "").lower() == "query":
            rows = data if isinstance(data, list) else []
            max_rows = int(os.getenv("LIST_MAX_ROWS", "1000"))
            if len(rows) > max_rows:
                logger.info("List query truncated: %d -> %d rows", len(rows), max_rows)
                rows = rows[:max_rows]
            return {"data": _sanitize_rows(rows), "count": len(rows)}
        # Rows from composite adapters (e.g. OEE service) are already aggregated
        # and carry their own column contract -> pass through untouched.
        # B11b2: hoi_sau tra dong phang nhieu bang (cot section) -> khong duoc gop lai
        ad = str((execution_plan or {}).get("adapter") or "").lower() if isinstance(execution_plan, dict) else ""
        if ad in ("oee", "wh", "supply", "views", "hoi_sau", "tra_kho"):
            rows = data if isinstance(data, list) else []
            # B09d2f: hoi_sau tra nhieu section lien nhau (nghi pham, lenh, loi...) -> sap/cat chung se tron va
            # cat mat ca section; giu nguyen nhu adapter tra.
            if ad == "hoi_sau":
                return {"data": rows, "count": len(rows)}
            # B10s2b1: tra_kho da sap / LIMIT trong SQL; order_by / limit cua ke hoach dat theo ten cot API, khong
            # khop cot SQL -> giu nguyen thu tu kho tra.
            if ad == "tra_kho":
                return {"data": rows, "count": len(rows)}
            # Hai ham cap module tu nuot loi sap (logger.warning) -> khong boc `except: pass`: truoc day chinh
            # lop boc nay giau UnboundLocalError suot tu khi them nhanh, limit/order_by cua adapter khong bao gio chay.
            # Chi cat khi da sap that (khong order_by / cot khong khop -> tra du dong, khong bia top N).
            rows = _sap_roi_cat(rows, execution_plan.get("order_by"), execution_plan.get("limit"))
            return {"data": rows, "count": len(rows)}
        # Computed response
        if execution_plan and str(execution_plan.get("type") or "").lower() == "computed":
            metrics_cfg = _load_ontology_metrics()
            formula_spec_raw = execution_plan.get("formula") or {}
            formula_specs = formula_spec_raw if isinstance(formula_spec_raw, list) else [formula_spec_raw]

            order_by = (execution_plan or {}).get("order_by")
            limit = (execution_plan or {}).get("limit")

            debug_steps_stats: Dict[str, Any] = {}
            debug_agg = str(os.getenv("PLANNER_DEBUG_AGG", "")).strip().lower() in ("1", "true", "yes", "on")
            debug_info = None
            if debug_agg and isinstance(data, dict):
                debug_info = {
                    "group_by": execution_plan.get("group_by"),
                    "steps": {
                        str(alias): {
                            "rows_in": len(payload.get("rows") or []) if isinstance(payload, dict) and isinstance(payload.get("rows"), list) else 0,
                            "template_id": (payload.get("plan") or {}).get("template_id") if isinstance(payload, dict) else None,
                            "endpoint": (payload.get("plan") or {}).get("endpoint") if isinstance(payload, dict) else None,
                            "method": (payload.get("plan") or {}).get("method") if isinstance(payload, dict) else None,
                            "sample_date_fields": (
                                {
                                    k: (payload.get("rows")[0].get(k) if isinstance(payload.get("rows"), list) and payload.get("rows") and isinstance(payload.get("rows")[0], dict) else None)
                                    for k in ("date", "actualDate", "actual_date", "occurDate", "planDate", "createdAt")
                                }
                                if isinstance(payload, dict)
                                else None
                            ),
                        }
                        for alias, payload in (data or {}).items()
                        if isinstance(alias, (str, int))
                    },
                }

            # Aggregate each step to a per-group series using template-driven measure + dimension_fields
            group_by = execution_plan.get("group_by")
            if isinstance(group_by, str):
                group_dims = [group_by.strip()] if group_by.strip() else ["date"]
            elif isinstance(group_by, list) and group_by:
                group_dims = [str(x).strip() for x in group_by if str(x).strip()] or ["date"]
            else:
                group_dims = ["date"]

            # Aggregate each step to a per-date series using template-driven measure + dimension_fields
            def _normalize_date_value(raw: Any) -> str:
                s = str(raw).strip() if raw is not None else ""
                if not s:
                    return ""

                # Common non-ISO forms
                try:
                    import re

                    # YYYYMMDD -> YYYY-MM-DD
                    if re.fullmatch(r"\d{8}", s):
                        return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"

                    # YYYY-MM-DD HH:MM:SS or YYYY/MM/DD HH:MM:SS -> take date part
                    if " " in s:
                        s = s.split(" ", 1)[0].strip()

                    # YYYY/MM/DD -> YYYY-MM-DD
                    m = re.match(r"^(\d{4})[/-](\d{2})[/-](\d{2})", s)
                    if m:
                        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
                except Exception:
                    pass

                # If already a date string, keep it.
                if len(s) >= 10 and (s[4:5] in ("-", "/")) and (s[7:8] in ("-", "/")):
                    if len(s) == 10:
                        return s.replace("/", "-")

                # Moc ISO (thuong UTC 'Z') -> ngay VN
                if "T" in s:
                    d_vn = _iso_sang_ngay_vn(s)
                    if d_vn:
                        return d_vn

                # Fallback: best-effort YYYY-MM-DD prefix
                return s[:10].replace("/", "-")

            # E138-C5B: defect code/name per group key, for the separate
            # defectCode/defectName columns of the line x defect-code table.
            # The symptom dimension itself keeps its combined "CODE - NAME"
            # value, so existing symptom tables are unchanged.
            step_symptom_parts: Dict[tuple, Dict[str, Any]] = {}

            def aggregate_step(step_alias: str, step_payload: dict) -> Dict[tuple, float]:
                plan = (step_payload or {}).get("plan") or {}
                rows = (step_payload or {}).get("rows") or []
                if not isinstance(rows, list) or not rows:
                    return {}

                debug_agg = str(os.getenv("PLANNER_DEBUG_AGG", "")).strip().lower() in ("1", "true", "yes", "on")
                total_rows = len(rows)
                skipped_missing_key = 0
                derived_time_dim = 0

                # Debug: capture a single sample derivation attempt to explain why time dims may not be derived.
                sample_time_debug = None

                dim_fields = plan.get("dimension_fields") or {}
                if not isinstance(dim_fields, dict):
                    dim_fields = {}

                dim_defaults = plan.get("dimension_defaults") or {}
                if not isinstance(dim_defaults, dict):
                    dim_defaults = {}

                def _candidates_for_dim(dim: str) -> list[str]:
                    c = dim_fields.get(dim)
                    if isinstance(c, list) and c:
                        return [str(x) for x in c if str(x).strip()]
                    # sensible fallbacks
                    if dim == "date":
                        return ["date", "actualDate", "occurDate", "planDate", "createdAt"]
                    return [dim]

                def _derive_dim_from_date(dim: str, raw_date: Any) -> str | None:
                    if raw_date is None:
                        return None
                    d = _normalize_date_value(raw_date)
                    if not d:
                        return None
                    try:
                        dt = datetime.fromisoformat(d)
                    except Exception:
                        return None

                    if dim == "month":
                        return f"{dt.year:04d}-{dt.month:02d}"
                    if dim == "year":
                        return str(dt.year)
                    if dim == "quarter":
                        q = (dt.month - 1) // 3 + 1
                        return f"{dt.year:04d}-Q{q}"
                    if dim == "week":
                        iso_year, iso_week, _ = dt.isocalendar()
                        return f"{iso_year:04d}-W{iso_week:02d}"
                    return None

                if debug_agg:
                    try:
                        if isinstance(rows, list) and rows and isinstance(rows[0], dict):
                            r0 = rows[0]
                            for dim in group_dims:
                                if dim not in ("month", "year", "quarter", "week"):
                                    continue
                                raw_date0 = None
                                for p in ("date", "actualDate", "occurDate", "planDate", "createdAt"):
                                    v0 = _safe_get_path(r0, p)
                                    if v0 is not None and str(v0).strip() != "":
                                        raw_date0 = v0
                                        break
                                norm0 = _normalize_date_value(raw_date0) if raw_date0 is not None else ""
                                err0 = None
                                try:
                                    _ = datetime.fromisoformat(norm0) if norm0 else None
                                except Exception as e:
                                    err0 = f"{e.__class__.__name__}: {e}"
                                sample_time_debug = {
                                    "dim": dim,
                                    "raw_date": raw_date0,
                                    "normalized": norm0,
                                    "derived": _derive_dim_from_date(dim, raw_date0),
                                    "parse_error": err0,
                                }
                                break
                    except Exception:
                        sample_time_debug = None

                measure = plan.get("measure") or {}
                if not isinstance(measure, dict):
                    measure = {}
                op = str(measure.get("op") or "sum").lower()
                field = measure.get("field")
                assume_one_if_missing = bool(measure.get("assume_one_if_missing") is True)

                def _extract_measure_value(row: dict) -> float | None:
                    """Extract numeric measure from a row using template-driven field(s)."""
                    if op == "count":
                        return 1.0

                    # If caller didn't provide a field for sum/avg/etc, treat each row as 1.
                    # This keeps computed KPIs usable even when the source API is a serial-level list.
                    if field is None:
                        return 1.0

                    # Support multiple candidate fields (first numeric wins)
                    if isinstance(field, (list, tuple)):
                        for f in field:
                            if f is None or (isinstance(f, str) and not f.strip()):
                                continue
                            v = _safe_get_path(row, str(f))
                            num = _safe_number(v)
                            if num is not None:
                                return float(num)
                        return 1.0 if assume_one_if_missing else None

                    v = _safe_get_path(row, str(field))
                    num = _safe_number(v)
                    if num is not None:
                        return float(num)
                    return 1.0 if assume_one_if_missing else None

                out: Dict[tuple, float] = {}
                for r in rows:
                    if not isinstance(r, dict):
                        continue

                    key_parts: list[str] = []
                    _sym_code = None
                    _sym_name = None
                    for dim in group_dims:
                        dim_val = None
                        
                        # Special handling for symptom: extract both code and name
                        if dim == "symptom":
                            code_val = None
                            name_val = None
                            candidates = _candidates_for_dim(dim)
                            
                            # Try to find code field (usually contains "code" in path)
                            for p in candidates:
                                if "code" in p.lower() or p.lower() in ("symptom", "defectcode", "defecttype"):
                                    v = _safe_get_path(r, p)
                                    if v is not None and str(v).strip() != "":
                                        code_val = str(v).strip()
                                        break
                            
                            # Try to find name field (usually contains "name" in path)
                            for p in candidates:
                                if "name" in p.lower() or p.lower() == "ngreason":
                                    v = _safe_get_path(r, p)
                                    if v is not None and str(v).strip() != "":
                                        name_val = str(v).strip()
                                        break
                            
                            # Combine code and name
                            if code_val and name_val:
                                dim_val = f"{code_val} - {name_val}"
                            elif name_val:
                                dim_val = name_val
                            elif code_val:
                                dim_val = code_val
                            _sym_code = code_val
                            _sym_name = name_val
                        else:
                            # Standard dimension extraction
                            for p in _candidates_for_dim(dim):
                                v = _safe_get_path(r, p)
                                if v is not None and str(v).strip() != "":
                                    # Special handling for dimensions that might be objects
                                    if isinstance(v, dict):
                                        # Extract meaningful fields from object based on dimension type
                                        if dim == "line":
                                            dim_val = v.get("code") or v.get("lineCode") or v.get("name") or v.get("lineName")
                                        elif dim == "model":
                                            dim_val = v.get("code") or v.get("modelCode") or v.get("name") or v.get("modelName")
                                        elif dim == "shift":
                                            dim_val = v.get("code") or v.get("shiftCode") or v.get("name") or v.get("shiftName")
                                        elif dim == "processType":
                                            dim_val = v.get("code") or v.get("name")
                                        else:
                                            # Generic: try code, name, or id
                                            dim_val = v.get("code") or v.get("name") or v.get("id")
                                        
                                        if dim_val:
                                            dim_val = str(dim_val)
                                            break
                                    else:
                                        dim_val = str(v)
                                        break

                        # Derive higher-level time dims from any available date field.
                        if (dim_val is None or str(dim_val).strip() == "") and dim in ("month", "year", "quarter", "week"):
                            raw_date = None
                            for p in _candidates_for_dim("date"):
                                v = _safe_get_path(r, p)
                                if v is not None and str(v).strip() != "":
                                    raw_date = v
                                    break
                            derived = _derive_dim_from_date(dim, raw_date)
                            if derived:
                                dim_val = derived
                                if debug_agg:
                                    derived_time_dim += 1

                        if dim_val is None:
                            default_val = dim_defaults.get(dim)
                            if default_val is not None and str(default_val).strip() != "":
                                dim_val = str(default_val)
                            else:
                                dim_val = ""
                        if dim == "date" and dim_val:
                            dim_val = _normalize_date_value(dim_val)
                        key_parts.append(dim_val)
                    # E138-C5B: a row whose line cannot be read is grouped
                    # under the unknown-line marker when another dimension
                    # still identifies it; a row no dimension identifies
                    # is still skipped below, never a null-line row.
                    if "line" in group_dims:
                        _li = group_dims.index("line")
                        if key_parts[_li] == "" and any(
                                str(x).strip() != "" for i, x in enumerate(key_parts) if i != _li):
                            key_parts[_li] = "__unknown__"
                    # skip rows that don't have group keys
                    if any(x == "" for x in key_parts):
                        if debug_agg:
                            skipped_missing_key += 1
                        continue

                    key = tuple(key_parts)
                    if "symptom" in group_dims and _sym_code is not None:
                        step_symptom_parts.setdefault(
                            key, {"defectCode": _sym_code, "defectName": _sym_name})

                    if op == "count":
                        out[key] = float(out.get(key, 0.0) + 1.0)
                        continue

                    num = _extract_measure_value(r)
                    if num is None:
                        continue
                    out[key] = float(out.get(key, 0.0) + num)

                if debug_agg:
                    try:
                        debug_steps_stats[str(step_alias)] = {
                            "group_dims": group_dims,
                            "rows_in": total_rows,
                            "groups_out": len(out),
                            "skipped_missing_key": skipped_missing_key,
                            "derived_time_dim": derived_time_dim,
                            "template_id": plan.get("template_id"),
                            "endpoint": plan.get("endpoint"),
                            "method": plan.get("method"),
                            "sample_time": sample_time_debug,
                        }
                    except Exception:
                        pass
                return out

            step_series: Dict[str, Dict[tuple, float]] = {}
            for alias, payload in (data or {}).items() if isinstance(data, dict) else []:
                if not isinstance(payload, dict):
                    continue
                step_series[str(alias)] = aggregate_step(str(alias), payload)

            if debug_info is not None and debug_steps_stats:
                debug_info["agg"] = debug_steps_stats

            # Union all group keys across step series
            all_keys = set()
            for series in step_series.values():
                all_keys.update(series.keys())

            def _metric_missing_as_zero(metric_id: str) -> bool:
                mdef = metrics_cfg.get(metric_id) if isinstance(metrics_cfg, dict) else None
                return bool(isinstance(mdef, dict) and mdef.get("missing_as_zero") is True)

            def _metric_precision(metric_id: str) -> int | None:
                mdef = metrics_cfg.get(metric_id) if isinstance(metrics_cfg, dict) else None
                if not isinstance(mdef, dict):
                    return None
                p = mdef.get("precision")
                try:
                    return int(p) if p is not None else None
                except Exception:
                    return None

            rows_out = []
            for key in sorted(all_keys):
                # key -> group fields
                row = {}
                if len(group_dims) == 1:
                    row[group_dims[0]] = key[0]
                else:
                    for idx, dim in enumerate(group_dims):
                        row[dim] = key[idx]
                # E138-C5B: separate defect-code / defect-name columns;
                # the symptom column keeps its combined "CODE - NAME" value.
                if "symptom" in group_dims:
                    _parts = step_symptom_parts.get(key) or {}
                    row["defectCode"] = _parts.get("defectCode")
                    row["defectName"] = _parts.get("defectName")

                # base variables from steps
                base_vars: Dict[str, Any] = {}
                for alias, series in step_series.items():
                    base_vars[alias] = series.get(key)

                # Evaluate each requested formula (support computed-on-computed dependencies)
                computed_values: Dict[str, Any] = {}
                for spec in formula_specs:
                    if not isinstance(spec, dict):
                        continue
                    metric_name = spec.get("metric")
                    if not metric_name or not isinstance(metric_name, str):
                        continue

                    metric_def = metrics_cfg.get(metric_name) if isinstance(metrics_cfg, dict) else None
                    formula = None
                    if isinstance(metric_def, dict):
                        formula = metric_def.get("formula")
                    if not formula:
                        formula = spec.get("formula")
                    if not isinstance(formula, str) or not formula.strip():
                        continue

                    # Variables mapping: prefer explicit template mapping; else infer from depends_on
                    var_map = spec.get("variables") if isinstance(spec.get("variables"), dict) else None
                    if not var_map and isinstance(metric_def, dict):
                        deps = metric_def.get("depends_on")
                        if isinstance(deps, list) and deps:
                            var_map = {str(d): str(d) for d in deps if str(d).strip()}

                    if not isinstance(var_map, dict) or not var_map:
                        continue

                    variables: Dict[str, Any] = {}
                    base_values: Dict[str, Any] = {}
                    missing_hard = False
                    for var_name, ref in var_map.items():
                        # Dynamic computed plans use step alias == base metric id.
                        # So the dependency variable (e.g. plan_qty) should read from base_vars["plan_qty"].
                        step_key = None
                        if isinstance(ref, str) and ref.strip():
                            step_key = ref.split(".", 1)[0].strip()
                        if not step_key:
                            step_key = str(var_name)

                        v = base_vars.get(step_key)
                        # Allow referencing a metric computed earlier in this row (e.g., good_qty)
                        if v is None:
                            if step_key in computed_values:
                                v = computed_values.get(step_key)
                            elif step_key in row:
                                v = row.get(step_key)
                        if v is None:
                            if _metric_missing_as_zero(str(var_name)):
                                v = 0.0
                            else:
                                missing_hard = True
                        variables[str(var_name)] = v
                        base_values[str(var_name)] = v

                    # Put base values into row (useful for debugging/trace)
                    row.update(base_values)

                    value = None if missing_hard else _safe_eval_formula(formula, variables)
                    prec = _metric_precision(metric_name)
                    if value is not None and prec is not None:
                        try:
                            value = round(float(value), prec)
                        except Exception:
                            pass
                    # UI-friendly display for undefined KPIs (e.g. division by zero)
                    if metric_name == "defect_ppm" and value is None:
                        row[metric_name] = "N/A"
                    else:
                        row[metric_name] = value

                    computed_values[metric_name] = row.get(metric_name)

                rows_out.append(row)

            # Apply optional order_by + limit for computed outputs (Top N / Pareto)
            # B09d2g (luat 5): chi cat khi da sap that; defect_ppm "N/A" / cot khong khop -> tra du dong.
            _du = rows_out
            rows_out = _sap_roi_cat(rows_out, order_by, limit)
            self._truoc_cat = (rows_out, _du)

            # E138-C5B: note the unknown-line group instead of dropping it
            # silently: its defect count is part of the table total.
            _unknown_rows = [r for r in rows_out
                             if isinstance(r, dict) and r.get("line") == "__unknown__"]
            if _unknown_rows:
                from app.adapters import data_notes as _dn_unknown
                _n = sum((_chi_so.so(r.get("defect_count")) or 0) for r in _unknown_rows)
                _dn_unknown.ghi_cau("loi_line_khong_ro",
                                    n=int(_n) if float(_n).is_integer() else _n)
            out = {"data": rows_out, "count": len(rows_out)}
            if debug_info is not None:
                out["_debug"] = debug_info
            return out
        # If caller requested grouping, perform simple aggregations here
        group_by = (execution_plan or {}).get("group_by") if execution_plan else None
        order_by = (execution_plan or {}).get("order_by") if execution_plan else None
        limit = (execution_plan or {}).get("limit") if execution_plan else None

        def _normalize_group_by(gb):
            if gb is None:
                return None
            # B09d2d: lenh SX: "Month", "MONTH", " month" + ZWSP/BOM/NBSP phai giong het "month" (truoc day ra dong
            # tho hoac chieu la). Endpoint khac giu nhu cu: /process-defect co nhanh rieng phan biet chuoi/list.
            if (execution_plan or {}).get("endpoint") == _PO_SEARCH:
                if isinstance(gb, str):
                    gb = gb.split(",")
                if isinstance(gb, list):
                    parts = [p for p in (_norm_dim(x) for x in gb) if p]
                    return parts or None
            if isinstance(gb, list):
                parts = [str(x).strip() for x in gb if str(x).strip()]
                return parts or None
            if isinstance(gb, str):
                s = gb.strip()
                if not s:
                    return None
                if "," in s:
                    parts = [p.strip() for p in s.split(",") if p.strip()]
                    return parts or None
                # B09d2c: template lenh SX ghi group_by mot chieu dang chuoi ("month", "date", "week"...); chuoi khac
                # "line" khong vao nhanh gop nao -> tra dong tho (API 77 dong lenh, kho 70 dong ngay x line x model).
                # Chi doi cho /productionOrder/search: nhanh list biet lay du 5 chieu cua no; /process-defect dua vao
                # nhanh list co the ra mot dong toan 0 (de B09d2b) nen giu chuoi nhu cu.
                if (execution_plan or {}).get("endpoint") == "/productionOrder/search":
                    return [s]
                return s
            return None

        group_by = _normalize_group_by(group_by)

        def _dw_po_count(row):
            """B09d2: so lenh cua dong gop tu kho (poCount); None = dong API (moi dong mot lenh, tinh nhu cu)."""
            v = row.get("poCount") if isinstance(row, dict) else None
            if v is None or isinstance(v, bool):
                return None
            try:
                n = float(v)
            except (TypeError, ValueError):
                return None
            if not math.isfinite(n):
                return None
            return int(n) if n.is_integer() else n

        def _tact_pos(v, allow_str):
            """So > 0 huu han hoac None. bool khong phai so (True thanh 1 giay); chuoi chi nhan o dong API (MES co the
            tra "30"), khong nhan o dong kho (adapter luon tra so -> chuoi la dong hong)."""
            if v is None or isinstance(v, bool) or (isinstance(v, (str, bytes)) and not allow_str):
                return None
            try:
                n = float(v)
            except (TypeError, ValueError):
                return None
            return n if math.isfinite(n) and n > 0 else None

        def _row_tact(row, po_count):
            """B09d4b: (tu, mau) cua avgTactTime cho mot dong. avgTactTime = tong tact / so lenh CO tact (> 0, huu han)
            cho CA API lan kho: lenh khong tact tinh 0 se keo trung binh xuong, khong phai so that (cung luat core_98).
            Dong kho (po_count khac None) mang san tactSum / tactCount; dong API la mot lenh, tactTime."""
            if po_count is None:
                t = _tact_pos(row.get("tactTime"), True)
                return (t, 1) if t is not None else (0.0, 0)
            s, c = _tact_pos(row.get("tactSum"), False), _tact_pos(row.get("tactCount"), False)
            # Thieu mot trong hai (hoac mau khong nguyen) -> khong dung duoc, khong doan
            if s is None or c is None or not c.is_integer():
                return (0.0, 0)
            return (s, int(c))

        def _cong_tong(item, truong, gia_tri):
            """MUSE-C34: mot cho cong duy nhat cho tong planner, theo luat "khong giau so" cua chu SP.
            Doc so bang chi_so.so: co so thi cong vao tong (tong khoi tao None, lan dau co so thi
            dat bang so do) va tang tong_dong; None (thieu hoac khong doc duoc) thi chi tang thieu,
            khong cong. Bo dem nam o item["__thieu"], se duoc pop truoc khi tra ve."""
            v = _chi_so.so(gia_tri)
            dem = item["__thieu"][truong]
            dem["tong_dong"] += 1
            if v is None:
                dem["thieu"] += 1
            elif item[truong] is None:
                item[truong] = v
            else:
                item[truong] += v

        # MUSE-51-G3-FIX N2: per-factory aggregation must accept every
        # source-field name of a metric, not one hard-coded column. The
        # total field of a metric is the source field starting with
        # "total" in its ontology source_fields (same source the total
        # block in app.py reads); the first field carrying a readable
        # number wins, so a row is never summed twice.
        _total_source_fields = {}
        try:
            for _spec in _load_ontology_metrics().values():
                _src = _spec.get("source_fields") if isinstance(_spec, dict) else None
                if not isinstance(_src, list):
                    continue
                _fields = [str(s) for s in _src if isinstance(s, str) and s]
                for _total_field in [f for f in _fields if f.startswith("total")]:
                    _total_source_fields[_total_field] = _fields
        except Exception:
            _total_source_fields = {}

        def _cong_tong_source(item, truong, row):
            _value = None
            for _field in _total_source_fields.get(truong, [truong]):
                if isinstance(row, dict) and _field in row and _chi_so.so(row.get(_field)) is not None:
                    _value = row.get(_field)
                    break
            _cong_tong(item, truong, _value)

        def _thieu_ket_qua(agg):
            """Gop bo dem __thieu cua moi nhom thanh khoa thieu_du_lieu cap ket qua; chi giu truong co N > 0."""
            out = {}
            for truong in ("totalPlanQty", "totalActualQty", "totalDefectQty"):
                thieu = sum(v["__thieu"][truong]["thieu"] for v in agg.values())
                tong = sum(v["__thieu"][truong]["tong_dong"] for v in agg.values())
                if thieu > 0:
                    out[truong] = {"thieu": thieu, "tong_dong": tong}
            return out

        # E138-C0: grouping by line follows the plan entity (production keeps the
        # aggregation below; defect counts defect records; an entity with no
        # aggregation of its own gets a clear error, never another entity's columns).
        if group_by == "line" or group_by == ["line"] or (isinstance(group_by, list) and "line" in group_by):
            from .entity_aggregation import group_by_entity

            _grouped = group_by_entity(data, execution_plan, group_by)
            if _grouped is not None:
                if isinstance(_grouped.get("data"), list) and _grouped["data"]:
                    _grouped["data"] = _sap_roi_cat(_grouped["data"], order_by, limit)
                    _grouped["count"] = len(_grouped["data"])
                # E138-C5B: note the unknown-line group instead of dropping
                # it silently: its defect count is part of the table total.
                _unknown_rows = [r for r in (_grouped.get("data") or [])
                                 if isinstance(r, dict) and r.get("lineCode") == "__unknown__"]
                if _unknown_rows:
                    from app.adapters import data_notes as _dn_unknown
                    _n = sum((_chi_so.so(r.get("defect_count")) or 0) for r in _unknown_rows)
                    _dn_unknown.ghi_cau("loi_line_khong_ro",
                                        n=int(_n) if float(_n).is_integer() else _n)
                return _grouped

        # Keep backwards-compatible line-only aggregation
        if group_by == "line" or group_by == ["line"]:
            # B09d2d: None/chuoi/so lan trong data (adapter loi, kho tra dong hong) lam .get vo ca bang
            data = [r for r in data if isinstance(r, dict)] if isinstance(data, list) else data
            # Aggregate numeric metrics by line id/name
            agg = {}

            def _extract_line_ident(row: dict):
                line_obj = row.get("line") or {}
                pk = line_obj.get("pk") or {}
                line_id = pk.get("id") or line_obj.get("id") or row.get("lineId") or row.get("line_pk")
                line_name = line_obj.get("name") or row.get("lineName") or row.get("line_name")
                parent = line_obj.get("parentCode") if isinstance(line_obj, dict) else None
                if isinstance(parent, dict):
                    line_code = parent.get("code") or parent.get("value")
                else:
                    line_code = None
                line_code = line_code or line_obj.get("code") or pk.get("code") or row.get("lineCode") or row.get("line_code")
                key = str(line_code) if line_code is not None else (str(line_id) if line_id is not None else "__unknown__")
                return key, line_id, line_code, line_name

            def _extract_order_key(row: dict):
                # common flat keys
                for k in [
                    "productionOrderId",
                    "orderId",
                    "poId",
                    "poNo",
                    "orderNo",
                    "orderCode",
                    "poCode",
                ]:
                    v = row.get(k)
                    if v is not None and not isinstance(v, (dict, list)):
                        return v

                # common nested pk shapes
                for nested in ["pk", "productionOrder", "order"]:
                    obj = row.get(nested)
                    if isinstance(obj, dict):
                        pk = obj.get("pk") if isinstance(obj.get("pk"), dict) else None
                        if pk:
                            v = pk.get("id") or pk.get("code")
                            if v is not None and not isinstance(v, (dict, list)):
                                return v
                        v = obj.get("id") or obj.get("code")
                        if v is not None and not isinstance(v, (dict, list)):
                            return v

                return None

            for row in data:
                # try to find line id and name in common shapes
                key, line_id, line_code, line_name = _extract_line_ident(row)

                if key not in agg:
                    agg[key] = {
                        "__lineId": line_id,
                        "__lineKey": key,
                        "lineCode": line_code,
                        "lineName": line_name,
                        "orderCount": 0,
                        "totalPlanQty": None,
                        "totalDefectQty": None,
                        "sumTactTime": 0.0,
                        # B09d4b: so lenh CO tact (> 0 huu han) — dong API +1 khi co tact, dong kho + tactCount
                        "__tactCount": 0,
                        "totalActualQty": None,
                        "__thieu": {f: {"thieu": 0, "tong_dong": 0} for f in
                                    ("totalPlanQty", "totalActualQty", "totalDefectQty")},
                        "prodStatusSet": set(),
                        "processTypeSet": set(),
                        "__seenOrders": set(),
                    }

                item = agg[key]

                order_key = _extract_order_key(row)
                po_count = _dw_po_count(row)
                if po_count is not None:
                    # B09d2: dong gop cua kho = nhieu lenh -> cong po_count. Khong co khoa lenh nen khong khu trung
                    # (moi dong la mot nhom ngay x line x model rieng). B09d4b: cong tu / mau tact cua kho.
                    item["orderCount"] += po_count
                    ts, tc = _row_tact(row, po_count)
                    item["sumTactTime"] += ts
                    item["__tactCount"] += tc
                    for fld in ("totalPlanQty", "totalDefectQty", "totalActualQty"):
                        _cong_tong_source(item, fld, row)
                elif order_key is not None:
                    if order_key not in item["__seenOrders"]:
                        item["__seenOrders"].add(order_key)
                        item["orderCount"] += 1
                        _cong_tong_source(item, "totalPlanQty", row)
                        _cong_tong_source(item, "totalDefectQty", row)
                        _cong_tong_source(item, "totalActualQty", row)
                        ts, tc = _row_tact(row, None)
                        item["sumTactTime"] += ts
                        item["__tactCount"] += tc
                else:
                    item["orderCount"] += 1
                    _cong_tong_source(item, "totalPlanQty", row)
                    _cong_tong_source(item, "totalDefectQty", row)
                    _cong_tong_source(item, "totalActualQty", row)
                    ts, tc = _row_tact(row, None)
                    item["sumTactTime"] += ts
                    item["__tactCount"] += tc
                # collect distinct production status codes
                try:
                    ps = row.get("prodStatus") or {}
                    ps_code = ps.get("code") if isinstance(ps, dict) else None
                    if ps_code:
                        item["prodStatusSet"].add(ps_code)
                except Exception:
                    pass
                # collect distinct process type codes
                try:
                    proc = row.get("process") or {}
                    proc_code = proc.get("code") if isinstance(proc, dict) else None
                    if proc_code:
                        item["processTypeSet"].add(proc_code)
                except Exception:
                    pass
                # tactTime summed above (prefer de-duplicated per-order when possible)

            # finalize aggregates (compute averages)
            result = []

            def extract_label(obj, code):
                if not isinstance(obj, dict):
                    return code

                # Most common explicit localized keys (prefer vi/en)
                preferred_keys = [
                    "label_vi",
                    "labelVi",
                    "vi",
                    "label_en",
                    "labelEn",
                    "en",
                    "label",
                    "name",
                    "displayName",
                    "description",
                ]
                for key in preferred_keys:
                    v = obj.get(key)
                    if isinstance(v, str) and v.strip():
                        return v.strip()

                # Some APIs nest labels under a sub-object
                nested = obj.get("labels") or obj.get("label")
                if isinstance(nested, dict):
                    for key in ["vi", "en", "label_vi", "label_en"]:
                        v = nested.get(key)
                        if isinstance(v, str) and v.strip():
                            return v.strip()
                    for k, v in nested.items():
                        if isinstance(v, str) and v.strip():
                            return v.strip()

                # Fallback: any field that looks like a label/name
                for k, v in obj.items():
                    if not isinstance(v, str) or not v.strip():
                        continue
                    lk = str(k).lower()
                    if "label" in lk or lk.endswith("name") or lk == "name":
                        return v.strip()

                return code

            for k, v in agg.items():
                # B09d4b: Sigma tact / Sigma so lenh co tact tai nhom cuoi (khong trung binh cua trung binh); khong
                # lenh nao co tact -> None ("khong co"), khong ra 0
                avg_tact = v["sumTactTime"] / v["__tactCount"] if v["__tactCount"] else None
                # Tong vuot float (tact ~1e308 x nhieu lenh) -> inf: khong phai so that, de trong
                if avg_tact is not None and not math.isfinite(avg_tact):
                    avg_tact = None
                # Lấy label cho productionStatusCodes từ từng row trong data
                prod_status_labels = []
                process_type_labels = []
                # Tìm các row thuộc line này
                target_key = v.get("__lineKey")
                line_rows = [row for row in data if _extract_line_ident(row)[0] == target_key]
                # Lấy label cho từng code
                for code in sorted(list(v.get("prodStatusSet") or [])):
                    label = code
                    for row in line_rows:
                        ps = row.get("prodStatus")
                        if isinstance(ps, dict) and (ps.get("code") == code):
                            label = extract_label(ps, code)
                            break
                    prod_status_labels.append(label)
                for code in sorted(list(v.get("processTypeSet") or [])):
                    label = code
                    for row in line_rows:
                        proc = row.get("process")
                        if isinstance(proc, dict) and (proc.get("code") == code):
                            label = extract_label(proc, code)
                            break
                    process_type_labels.append(label)

                result.append({
                    "lineCode": v.get("lineCode"),
                    "lineName": v.get("lineName"),
                    "orderCount": v["orderCount"],
                    "totalPlanQty": v["totalPlanQty"],
                    "totalDefectQty": v["totalDefectQty"],
                    "totalActualQty": v.get("totalActualQty", 0.0),
                    "avgTactTime": avg_tact,
                    "productionStatusCount": len(v.get("prodStatusSet") or []),
                    "productionStatusCodes": sorted(list(v.get("prodStatusSet") or [])),
                    "productionStatusLabels": prod_status_labels,
                    "processTypeCount": len(v.get("processTypeSet") or []),
                    "processTypes": sorted(list(v.get("processTypeSet") or [])),
                    "processTypeLabels": process_type_labels,
                })

            # B09d2g: enrich TRUOC khi sap: order_by theo plan_attainment_percent/defect_percent/yield_percent
            # truoc day sap tren cot chua co -> "line dat thap nhat" ra dong dau chua sap. enrich chi them khoa
            # dang thieu, khong ghi de -> doi thu tu an toan.
            try:
                from .metrics_insights import metrics_computer
                result = metrics_computer.enrich_rows(result)
            except Exception as e:
                logger.warning(f"Failed to enrich metrics: {e}")

            # Luat 5: chi cat limit khi da sap that, khong thi tra du dong (khong bia "top N").
            result = _sap_roi_cat(result, order_by, limit)

            # MUSE-C34: gop dem thieu tren toan bo nhom da gop (truoc cat), roi pop khoa tam khoi agg.
            thieu_du_lieu = _thieu_ket_qua(agg)
            for v in agg.values():
                v.pop("__thieu", None)
            out = {"data": result, "count": len(result)}
            if thieu_du_lieu:
                out["thieu_du_lieu"] = thieu_du_lieu
            return out

        # Generic multi-dimension aggregation (config-driven group_by list)
        if isinstance(group_by, list) and len(group_by) > 0:
            # B09d2d: chi gop phan tu dict; None/chuoi/so truoc day lam vo extract_* -> mat ca bang
            data = [r for r in data if isinstance(r, dict)] if isinstance(data, list) else data

            def primitive_key(value):
                """Return a hashable, stable key for grouping.

                MES payloads sometimes embed ids/pks as dicts; never allow dict/list as a key part.
                """
                if value is None:
                    return None
                if isinstance(value, (str, int, float, bool)):
                    return value
                if isinstance(value, dict):
                    # common id/code shapes
                    for k in ["code", "id", "value", "name"]:
                        v = value.get(k)
                        if v is not None and not isinstance(v, (dict, list)):
                            return v
                    pk = value.get("pk")
                    if isinstance(pk, dict):
                        return primitive_key(pk.get("id") or pk.get("code") or pk.get("value"))
                    # fallback to a stable string
                    try:
                        import json

                        return json.dumps(value, sort_keys=True, ensure_ascii=False)
                    except Exception:
                        return str(value)
                if isinstance(value, list):
                    return tuple(primitive_key(v) for v in value)
                return str(value)

            def extract_label(obj, code):
                if not isinstance(obj, dict):
                    return code

                preferred_keys = [
                    "label_vi",
                    "labelVi",
                    "vi",
                    "label_en",
                    "labelEn",
                    "en",
                    "label",
                    "name",
                    "displayName",
                    "description",
                ]
                for key in preferred_keys:
                    v = obj.get(key)
                    if isinstance(v, str) and v.strip():
                        return v.strip()

                nested = obj.get("labels") or obj.get("label")
                if isinstance(nested, dict):
                    for key in ["vi", "en", "label_vi", "label_en"]:
                        v = nested.get(key)
                        if isinstance(v, str) and v.strip():
                            return v.strip()
                    for _, v in nested.items():
                        if isinstance(v, str) and v.strip():
                            return v.strip()

                for k, v in obj.items():
                    if not isinstance(v, str) or not v.strip():
                        continue
                    lk = str(k).lower()
                    if "label" in lk or lk.endswith("name") or lk == "name":
                        return v.strip()
                return code

            def extract_line(row):
                line_obj = row.get("line") or {}
                pk = line_obj.get("pk") or {}
                line_id = pk.get("id") or line_obj.get("id") or row.get("lineId") or row.get("line_pk")
                line_name = line_obj.get("name") or row.get("lineName") or row.get("line_name")
                parent = line_obj.get("parentCode") if isinstance(line_obj, dict) else None
                if isinstance(parent, dict):
                    line_code = parent.get("code") or parent.get("value")
                else:
                    line_code = None
                line_code = line_code or line_obj.get("code") or pk.get("code") or row.get("lineCode") or row.get("line_code")
                # Prefer code for grouping; fallback to id
                return primitive_key(line_code) or primitive_key(line_id), line_name, line_code

            def extract_prod_status(row):
                ps = row.get("prodStatus")
                if isinstance(ps, dict):
                    code = ps.get("code")
                    if code:
                        return code, extract_label(ps, code)
                return None, None

            def extract_model(row):
                # MES payload commonly uses modelId as an object (not a scalar id)
                model_obj = row.get("modelId") or row.get("model")
                if isinstance(model_obj, dict):
                    # Prefer parentCode.code/name (real model code/name)
                    parent = model_obj.get("parentCode")
                    if isinstance(parent, dict):
                        code = parent.get("code")
                        name = parent.get("name") or parent.get("description")
                        if code or name:
                            return primitive_key(code), name if isinstance(name, str) and name.strip() else None

                    # fallback direct code/name
                    code = model_obj.get("code") or model_obj.get("modelCode")
                    name = (
                        model_obj.get("name")
                        or model_obj.get("modelName")
                        or model_obj.get("displayName")
                        or model_obj.get("description")
                    )
                    if code or name:
                        return primitive_key(code), name if isinstance(name, str) and name.strip() else None

                    # last-resort: try to stringify a stable id
                    return primitive_key(model_obj.get("pk") or model_obj.get("id") or model_obj), None

                # fallback flat keys
                code = primitive_key(row.get("modelCode") or row.get("modelPk") or row.get("model_id") or row.get("model"))
                name = row.get("modelName")
                return code, name if isinstance(name, str) and name.strip() else None

            def extract_process_type(row):
                proc = row.get("process")
                if isinstance(proc, dict):
                    code = proc.get("code")
                    label = proc.get("name") or proc.get("displayName") or proc.get("description")
                    if code:
                        return primitive_key(code), extract_label(proc, code)
                    if label and isinstance(label, str) and label.strip():
                        return primitive_key(label), label.strip()
                return None, None

            def extract_date(row):
                # Use the same candidates as month, but keep YYYY-MM-DD
                candidates = [
                    "planDate",
                    "plan_date",
                    "planStartDate",
                    "planStartTime",
                    "planStart",
                    "plannedDate",
                    "date",
                ]
                val = None
                for k in candidates:
                    if row.get(k):
                        val = row.get(k)
                        break
                if val is None and isinstance(row.get("plan"), dict):
                    for k in candidates:
                        if row["plan"].get(k):
                            val = row["plan"].get(k)
                            break
                if not val:
                    return None
                s = str(val)
                try:
                    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
                except Exception:
                    try:
                        dt = datetime.fromisoformat(s.split("T")[0])
                    except Exception:
                        # if already YYYY-MM-DD
                        if len(s) >= 10 and s[4] == "-" and s[7] == "-":
                            return s[:10]
                        return None
                return dt.date().isoformat()

            def extract_year(row):
                d = extract_date(row)
                if not d:
                    return None
                # d is YYYY-MM-DD
                try:
                    return int(str(d)[:4])
                except Exception:
                    return None

            def extract_quarter(row):
                d = extract_date(row)
                if not d:
                    return None
                try:
                    y = int(str(d)[:4])
                    m = int(str(d)[5:7])
                    q = (m - 1) // 3 + 1
                    return f"{y:04d}-Q{q}"
                except Exception:
                    return None

            def extract_week(row):
                # ISO week number: YYYY-Www
                d = extract_date(row)
                if not d:
                    return None
                try:
                    dt = datetime.fromisoformat(str(d))
                    iso_year, iso_week, _ = dt.isocalendar()
                    return f"{iso_year:04d}-W{iso_week:02d}"
                except Exception:
                    return None

            def extract_month(row):
                # Try common fields
                candidates = [
                    "planDate",
                    "plan_date",
                    "planStartDate",
                    "planStartTime",
                    "planStart",
                    "plannedDate",
                    "date",
                ]
                val = None
                for k in candidates:
                    if row.get(k):
                        val = row.get(k)
                        break
                if val is None and isinstance(row.get("plan"), dict):
                    for k in candidates:
                        if row["plan"].get(k):
                            val = row["plan"].get(k)
                            break
                if not val:
                    return None
                s = str(val)
                # Accept ISO date/time
                try:
                    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
                except Exception:
                    try:
                        dt = datetime.fromisoformat(s.split("T")[0])
                    except Exception:
                        return None
                return f"{dt.year:04d}-{dt.month:02d}"

            agg = {}
            for row in data:
                key_parts = []
                group_fields: Dict[str, Any] = {}

                for dim in group_by:
                    d = str(dim)
                    if d == "line":
                        line_key, line_name, line_code = extract_line(row)
                        key_parts.append(line_key)
                        group_fields["lineCode"] = line_code or line_key
                        group_fields["lineName"] = line_name
                    elif d == "month":
                        m = extract_month(row)
                        key_parts.append(m)
                        group_fields["month"] = m
                    elif d == "year":
                        y = extract_year(row)
                        key_parts.append(y)
                        group_fields["year"] = y
                    elif d == "quarter":
                        q = extract_quarter(row)
                        key_parts.append(q)
                        group_fields["quarter"] = q
                    elif d == "week":
                        w = extract_week(row)
                        key_parts.append(w)
                        group_fields["week"] = w
                    elif d == "date":
                        dval = extract_date(row)
                        key_parts.append(dval)
                        group_fields["date"] = dval
                    elif d == "prodStatus":
                        code, label = extract_prod_status(row)
                        key_parts.append(code)
                        group_fields["productionStatusCode"] = code
                        group_fields["productionStatusLabel"] = label
                    elif d == "model":
                        model_code, model_name = extract_model(row)
                        key_parts.append(model_code or model_name)
                        group_fields["modelCode"] = model_code
                        group_fields["modelName"] = model_name
                    elif d == "processType":
                        pcode, plabel = extract_process_type(row)
                        key_parts.append(pcode)
                        group_fields["processTypeCode"] = pcode
                        group_fields["processTypeLabel"] = plabel
                    else:
                        # Unknown dimension -> ignore to stay resilient
                        continue

                key = tuple(key_parts)
                if key not in agg:
                    agg[key] = {
                        **group_fields,
                        "__orderCount": 0,
                        "totalPlanQty": None,
                        "totalActualQty": None,
                        "totalDefectQty": None,
                        "sumTactTime": 0.0,
                        "__tactCount": 0,
                        "__thieu": {f: {"thieu": 0, "tong_dong": 0} for f in
                                    ("totalPlanQty", "totalActualQty", "totalDefectQty")}, 
                    }

                item = agg[key]
                po_count = _dw_po_count(row)
                # B09d2: dong gop cua kho -> cong po_count; B09d4b: tu / mau tact chi tu lenh co tact (kho lan API)
                item["__orderCount"] += po_count if po_count is not None else 1
                ts, tc = _row_tact(row, po_count)
                item["sumTactTime"] += ts
                item["__tactCount"] += tc
                _cong_tong_source(item, "totalPlanQty", row)
                _cong_tong_source(item, "totalActualQty", row)
                _cong_tong_source(item, "totalDefectQty", row)

            # MUSE-C34: gop dem thieu TRUOC khi pop khoa tam; dem tinh tren toan bo nhom da gop, khong phu
            # thuoc vao viec cat top N sau do.
            thieu_du_lieu = _thieu_ket_qua(agg)
            result = []
            for _, v in agg.items():
                # B09d4b: Sigma / Sigma tai nhom cuoi; khong lenh nao co tact -> None ("khong co"), khong ra 0
                cnt = v.get("__tactCount") or 0
                avg_tact = v["sumTactTime"] / cnt if cnt else None
                if avg_tact is not None and not math.isfinite(avg_tact):
                    avg_tact = None
                v.pop("sumTactTime", None)
                v.pop("__orderCount", None)
                v.pop("__tactCount", None)
                v.pop("__thieu", None)
                v["avgTactTime"] = avg_tact
                result.append(v)

            # B09d2g: enrich TRUOC khi sap: order_by theo plan_attainment_percent/defect_percent/yield_percent
            # truoc day sap tren cot chua co -> "line dat thap nhat" ra dong dau chua sap. enrich chi them khoa
            # dang thieu, khong ghi de -> doi thu tu an toan.
            try:
                from .metrics_insights import metrics_computer
                result = metrics_computer.enrich_rows(result)
            except Exception as e:
                logger.warning(f"Failed to enrich metrics: {e}")

            # Luat 5: chi cat limit khi da sap that, khong thi tra du dong (khong bia "top N").
            _du = result
            result = _sap_roi_cat(result, order_by, limit)
            self._truoc_cat = (result, _du)

            out = {"data": result, "count": len(result)}
            if thieu_du_lieu:
                out["thieu_du_lieu"] = thieu_du_lieu
            return out

        # default: return raw rows with computed metrics
        try:
            from .metrics_insights import metrics_computer
            # NOTE: `request` is not in scope here; locale rides on the execution plan when present.
            locale = (execution_plan or {}).get("locale") or "vi"
            data = metrics_computer.enrich_rows(data if isinstance(data, list) else [], locale=locale)
        except Exception as e:
            logger.warning(f"Failed to enrich metrics: {e}")
        
        return {"data": _sanitize_rows(data), "count": len(data)}
