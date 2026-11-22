import contextvars
import os, uuid, time
import json
import math
from typing import Any, Optional
import re
import logging
import httpx
import unicodedata
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException, Query, Request
from slowapi.middleware import SlowAPIMiddleware
from fastapi.responses import JSONResponse
from models.chat import ChatRequest, ChatResponse, Message, Choice
from app.settings import settings
from app.security import attach_cors, require_bearer
from app.middlewares import RequestIDMiddleware, limiter
from slowapi.errors import RateLimitExceeded
from app.adapters import errors
from app.adapters.errors import MesAuthError, MesChuaCoApi, ThieuNhaMay, la_loi_cau_hinh, la_loi_token
from app.adapters.hoi_sau_service import HoiSauTraLoi, HoiSauVeDuongCu
from app.adapters.tra_kho_service import TraKhoTraLoi, TraKhoVeDuongCu
from app.ai import kiem_so  # B65-2 tang 7: nguon so + kiem so (chi ghi log)
from app.ai import khung_tra_loi as ktl  # BAI 56: MOT noi dung cau cho nguoi dung (vi/en/ko)
from app.planner import planner
from app.planner import knowledge_gap
from app.planner.chi_so import so as _so_chung
from app.planner.chart_spec import _build_chart_spec  # noqa: E402
from app.planner import dau_hieu_ca  # B70a: cau neu ca ma chua loc duoc theo khung ca -> hoi lai, khong tra so
from app.planner.planner import Planner as PlannerClass
from app.planner import planner as _planner_mod  # B102: ke hoach da chot cua luot (luu ngu canh khi MES loi)
from app.planner.decision_engine import DecisionEngine
from app.planner.multi_metric import load_period_optional_entities, load_period_optional_metrics
from app.adapters.mes_api_adapter import ApiDataAdapter
from app.adapters import mes_gateway
from app.adapters import auth_plan as _auth_plan  # BAI 54 v5: LOI_KHAI_BAO + doc khai bao o cua vao
from app.planner.context_manager import context_manager
from app.planner.context_manager import bo_sung_nha_may_phien as _bo_sung_nha_may_phien  # KHOAN-LUAT-0811 B2
from app.dw import gio_vn  # B61: 'hom nay' la ngay VN, may 113 chay UTC
from app.planner.metrics_insights import insights_generator
# from data_engine.engine import DataEngine
# from decision.decision_schema import Decision
# chọn adapter
# Adapter

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
# B93d: httpx ghi moi request o muc INFO kem NGUYEN URL (base URL MES co the mang ?access_token=, query mang tham so)
# -> nam ngoai log_an_toan. Log MES da co dong rieng qua mes_gateway.log_an_toan; httpx chi con canh bao tro len.
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)


def _validate_frame_config() -> None:
    """Fail fast at startup when the tier-1 frame config is incomplete.

    kiem_khung silently drops every chua_hieu item when ontology.khung.chua_hieu_loai is missing, so a
    missing key must be a loud error code here instead of a silent behaviour change at request time.
    plan_metrics has the same hard requirement for khung.max_metrics_per_question, checked together.
    The value is checked with the shared reader's own rule (planner.multi_metric.frame_metric_limit_problem,
    used by frame_metric_limit), so this check and the planner can never disagree about the cap."""
    from app.planner.domain_registry import get_registry
    from app.planner.multi_metric import frame_metric_limit_problem

    doc = getattr(get_registry(), "_doc", None) or {}
    khung = doc.get("khung")
    # No spaces in these codes: a spaced code string would match the bai56
    # sentence scanner (rule D: >= 5 words with a space), while the rv test
    # only requires the FRAME_CONFIG_ prefix and the KEY= substring.
    if not isinstance(khung, dict):
        raise ValueError("FRAME_CONFIG_MISSING:KEY=khung")
    kinds = khung.get("chua_hieu_loai")
    if "chua_hieu_loai" not in khung:
        raise ValueError("FRAME_CONFIG_MISSING:KEY=khung.chua_hieu_loai")
    if not isinstance(kinds, list) or not kinds or any(not isinstance(k, str) or not k.strip() for k in kinds):
        raise ValueError("FRAME_CONFIG_INVALID:KEY=khung.chua_hieu_loai:VALUE=%r" % (kinds,))
    if "max_metrics_per_question" not in khung:
        raise ValueError("FRAME_CONFIG_MISSING:KEY=khung.max_metrics_per_question")
    if frame_metric_limit_problem(doc) is not None:
        raise ValueError("FRAME_CONFIG_INVALID:KEY=khung.max_metrics_per_question:VALUE=%r" % (khung.get("max_metrics_per_question"),))


# Lifespan context manager for startup/shutdown
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("Starting up Sun Gateway...")
    from app.yaml_chat import check_all
    check_all()  # BAI58: fail fast on broken or duplicate-key config YAML
    # BAI 54 v7: tien trinh phuc vu yeu cau khong bao gio chay bang quyen dich vu (auth_plan.dich_vu chi cho job / eval /
    # cong cu o tien trinh rieng) -> context rong + dich_vu() khong leo quyen duoc.
    _auth_plan.khoa_dich_vu()
    _validate_frame_config()

    # Initialize database
    try:
        from app.models.database import init_db
        await init_db()
    except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
        raise
    except Exception as e:
        logger.warning("Database initialization failed: %s", _err_kind(e))

    # Ghi log token (tinh phi) chay nen, khong chan luong tra loi.
    try:
        from app.usage import meter
        meter.start_background()
    except Exception as e:
        logger.warning("Usage meter khong khoi dong duoc: %s", _err_kind(e))

    # B52: kiem tunnel MES production (TCP connect) chay nen -> bang do /admin/usage; khong co URL prod thi khong bat
    try:
        from app import mes_tunnel
        mes_tunnel.start_background()
    except Exception as e:
        logger.warning("Kiem tunnel MES khong khoi dong duoc: %s", _err_kind(e))
    
    # Initialize cache
    try:
        from app.cache.redis_cache import init_cache
        await init_cache()
    except Exception as e:
        logger.warning("Cache initialization failed: %s", _err_kind(e))
    
    logger.info("Sun Gateway ready")
    
    yield
    
    # Shutdown
    logger.info("Shutting down Sun Gateway...")
    
    try:
        from app.cache.redis_cache import cleanup_cache
        await cleanup_cache()
    except Exception as e:
        logger.warning("Cache cleanup failed: %s", _err_kind(e))
    
    try:
        from app.usage import meter
        await meter.stop_background()  # xa not log con trong hang doi
    except Exception as e:
        logger.warning("Usage meter flush failed: %s", _err_kind(e))

    try:
        from app import mes_tunnel
        await mes_tunnel.stop_background()
    except Exception as e:
        logger.warning("Dung kiem tunnel MES loi: %s", _err_kind(e))

    try:
        from app.models.database import cleanup_db
        await cleanup_db()
    except Exception as e:
        logger.warning("Database cleanup failed: %s", _err_kind(e))
    
    logger.info("Sun Gateway stopped")


# Instantiate the runtime planner. E312: the regex resolver path is retired;
# the schema tool plan is the only semantic source, so the resolver slot is None
# (Planner only stores it; the schema branch never calls it).
planner = PlannerClass(None, DecisionEngine(), ApiDataAdapter())
app = FastAPI(title="Sun Gateway", version="0.1", lifespan=lifespan)
attach_cors(app)
app.add_middleware(RequestIDMiddleware)
app.state.limiter = limiter
app.add_middleware(SlowAPIMiddleware)

from app.admin_api import router as _admin_router  # noqa: E402
from app.history import router as _history_router  # noqa: E402
app.include_router(_admin_router)
app.include_router(_history_router)

@app.exception_handler(RateLimitExceeded)
def ratelimit_handler(request, exc):
    return JSONResponse(status_code=429, content={"error":"rate_limit_exceeded","detail": str(exc)})

@app.get("/healthz")
def healthz():
    return {"status":"ok","backend": settings.BACKEND, "ts": int(time.time())}

@app.get("/healthz/groq")
def healthz_groq():
    """Trang thai be key Groq: bao nhieu key, key nao dang bi phat va con bao lau.

    Chi tra ve key da che (gsk_xxxx...abcd) nen an toan de mo cho ops xem.
    """
    from app.ai import groq_keys
    return groq_keys.status()


@app.post("/v1/chat/completions")
@limiter.limit(f"{settings.RATE_LIMIT}/minute")
async def chat(request: Request, body: ChatRequest, authorization: str | None = Header(None)):
    api_key = require_bearer(authorization)

    from app.ai.llm_router import route_llm
    messages = [m.dict() for m in body.messages]
    try:
        result = route_llm(messages, body.temperature, body.max_tokens)
        # result là text, trả về theo OpenAI format
        return {"choices": [{"message": {"content": result}}]}
    except Exception as e:
        # Loi Groq/httpx mang khoa API, URL kem token va host noi bo 172.16.x -> client chi nhan cau chung
        # + request_id; chi tiet (da che) nam o log server, tra theo request_id.
        rid = getattr(request.state, "request_id", None)
        _log_scrubbed_exception("ERROR in /v1/chat/completions", e, request, authorization, None, request_id=rid)
        raise HTTPException(502, f"Hybrid LLM error (request_id={rid})")



# ----------------------------------------------------------------------
# Tra loi cau hoi VE BANG VUA XEM ma khong can LLM (khi Groq bi gioi han).
# Ho tro: "line nao te nhat / tot nhat / cao nhat / thap nhat", va tom tat.
# ----------------------------------------------------------------------
_LABEL_COLS = ("line", "lineCode", "lineName", "model", "equipment", "equipment_name",
               "symptom", "process", "partner", "shift", "month", "date", "prodOrderNo")
_RATE_HINTS = ("tỷ lệ đạt", "achievement", "oee_pct", "oee", "availability_pct", "oa_pct",
               "op_pct", "oq_pct", "pass_rate_pct", "fulfillment_pct", "done_rate_pct")


def _num(v):
    # B65-2: mot luat doc so voi moi duong (chi_so.so). Truoc day bo moi dau phay -> "95,5" thanh 955;
    # NaN / inf / bool cung lot vao xep hang. Khong chac la so nao -> None (dong do khong duoc xep).
    return _so_chung(v)


def _chart_num(v):
    # B65-2: kept name in app (the implementation lives in planner/chart_spec.py
    # since C2) — same one number law as _num (chi_so.so): "95,5" is 95.5.
    return _so_chung(v)


_COT_KHONG_DO = ("month", "factoryCode", "factory_code", "year")


# B65-2 vong sua: chi so "it la tot" (loi / dung may): 0 la so do THAT va la cau tra loi dung cua "thap nhat"
# -> khong bao gio coi dong 0 cua chi so nay la dong dien.
_CHI_SO_KHONG_LA_TOT = ("defect", "error", "fail", "reject", "scrap", "stop", "downtime",
                        "loi", "lỗi", "hỏng", "dừng", "dung_may", "dungmay")


def _chi_so_khong_la_tot(metric_col, question) -> bool:
    c = str(metric_col or "").lower()
    q = str(question or "").lower()
    # "ng" chi khop dau ten cot (ng / ng_qty / ngQty): chuoi con "ng_" / "ngqty" an nham "planning_qty", "longQty"
    return (c == "ng" or c.startswith(("ng_", "ngqty")) or any(h in c for h in _CHI_SO_KHONG_LA_TOT)
            or any(h in q for h in ("lỗi", "defect", "hỏng", "dừng", "downtime", "stop", "error", "reject")))


def _dong_dien_thang(r) -> bool:
    """Dong co dang dong planner._zero_month_row: co thang, moi o con lai la None hoac so 0 (it nhat mot so 0).
    Chuoi / bool / so khac 0 bat ky -> dong that.
    B65-2 vong sua: duong offline chi nhan rows (cache khong giu meta thang_khong_du_lieu cua planner) nen chi coi
    la dong dien khi CHAC: >= 2 cot so do cung 0/None. Bang thang + 1 cot so: thang 0 that khong phan biet duoc
    voi dong dien -> giu dong (khong chac thi khong bo)."""
    if not isinstance(r, dict) or not r.get("month"):
        return False
    co_khong = False
    so_cot = 0
    for k, v in r.items():
        if k in _COT_KHONG_DO:
            continue
        if k in _LABEL_COLS and v is None:
            # cot nhan (line/model...) bi planner dat None: khong phai cot so do, khong dem
            continue
        if v is None:
            so_cot += 1
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != 0:
            return False
        co_khong = True
        so_cot += 1
    return co_khong and so_cot >= 2


def _answer_from_rows_offline(question: str, rows: list, locale: str = "vi") -> str | None:
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        return None
    q = str(question or "").lower()

    worst = any(w in q for w in ("tệ nhất", "kém nhất", "thấp nhất", "xấu nhất", "worst", "lowest", "min"))
    best = any(w in q for w in ("tốt nhất", "cao nhất", "nhiều nhất", "best", "highest", "max", "top"))
    if not (worst or best):
        return None

    cols = list(rows[0].keys())
    label_col = next((c for c in _LABEL_COLS if c in cols), None)
    if not label_col:
        return None

    # Uu tien cot ty le/KPI, neu khong thi lay cot so dau tien co y nghia
    metric_col = next((c for c in cols if c.lower() in _RATE_HINTS or
                       any(h in c.lower() for h in ("tỷ lệ", "pct", "rate", "%"))), None)
    if not metric_col:
        metric_col = next((c for c in cols
                           if c not in _LABEL_COLS and c.lower() not in ("factorycode", "ordercount")
                           and any(_num(r.get(c)) is not None for r in rows if isinstance(r, dict))), None)
    if not metric_col:
        return None

    # Phan tu khong phai dict (cache hong) -> bo qua, khong de r.get lam vo cau tra loi
    scored = [(r, _num(r.get(metric_col))) for r in rows if isinstance(r, dict)]
    scored = [(r, v) for r, v in scored if v is not None]
    if not scored:
        return None
    # B65-2 (luat B65-1 "top-N khong chen dong 0"): dong planner dien cho thang trong (toan 0 / None) khong phai so
    # do -> khong duoc la "thap nhat". Bo khoi xep hang va neu ten thang. Moi dong deu dang do -> khong chac
    # dong nao la dong dien -> giu nguyen hanh vi cu.
    dien = [] if _chi_so_khong_la_tot(metric_col, question) else [r for r, _v in scored if _dong_dien_thang(r)]
    if dien and len(dien) < len(scored):
        scored = [(r, v) for r, v in scored if not _dong_dien_thang(r)]
    else:
        dien = []
    scored.sort(key=lambda x: x[1])
    pick = scored[0] if worst else scored[-1]
    others = (scored[1:4] if worst else list(reversed(scored[-4:-1])))

    label = str(pick[0].get(label_col))
    val = pick[1]
    head = ktl.cau("xep_hang_thap" if worst else "xep_hang_cao", locale, ten=label, chi_so=metric_col,
                   gt="{:,.2f}".format(val), n=len(scored))
    lines = [head, ""]
    if others:
        lines.append(ktl.cau("ke_tiep", locale))
        for r, v in others:
            lines.append(f"- {r.get(label_col)}: {v:,.2f}")
    if dien:
        ds = ", ".join(str(r.get("month"))[:7] for r in dien)
        _ghi_dien = ktl.cau("bo_dong_dien", locale, n=len(dien), ds=ds)
        kiem_so.ghi_nguon(van_ban=_ghi_dien)  # B65-2: so dong / thang do ma dem -> co nguon
        lines.append("")
        lines.append(_ghi_dien)
    lines.append("")
    lines.append(ktl.cau("tinh_tu_bang", locale))
    return "\n".join(lines)


def _first_factory_code(text: str) -> str | None:
    """Ma nha may dau tien (da cau hinh) xuat hien trong cau. B65-7: doc qua mot cua thuc_the (ten nha may tu
    registry / env, khong con luat lui regex coi "RA01" la nha may); van loc bang is_factory_code nhu cu."""
    from app.planner import thuc_the
    from app.planner.scope_filters import is_factory_code
    for cand in thuc_the.ten_nha_may_go(text):
        if is_factory_code(cand):
            return cand
    return None


def _resolve_turn_factory(plan_or_args, *fallbacks):
    """E138-R2 v3 + E138-R1 V3: thin wrapper over scope_filters.resolve_turn_factory."""
    from app.planner.scope_filters import is_factory_code, resolve_turn_factory
    def _code(value):
        code = value.strip().upper() if isinstance(value, str) else ""
        return code if code and is_factory_code(code) else None
    known = [code for code in map(_code, fallbacks) if code]
    code = _code((plan_or_args.get("args") if isinstance(plan_or_args, dict) and isinstance(plan_or_args.get("args"), dict) else plan_or_args).get("factory")) if isinstance(plan_or_args, dict) else _code(plan_or_args)
    span = plan_or_args.get("khung", {}).get("nha_may_nguyen_van") if isinstance(plan_or_args, dict) and isinstance(plan_or_args.get("khung"), dict) else None
    ok = isinstance(plan_or_args, str) or (span.strip() if isinstance(span, str) else any(isinstance(x, str) and x.strip() for x in span) if isinstance(span, (list, tuple)) else False)
    return resolve_turn_factory(code, ok, known)


# E904 (GS E906): turn-level cap, in seconds, on the one Factory
# Configuration read that anchors the turn's production-day start. The
# service's only built-in timeout is the MES gateway's 120 s per page
# inside OeeService._fetch_all, which does not bound a whole
# factory_start_hour call, so the wiring bounds it explicitly here:
# past the cap the turn keeps the default (6, 0) and still answers.
DAY_START_FETCH_TIMEOUT_SECONDS = 5.0

# E904: the wiring's per-turn memo, shared with the shift gate
# (resolve_shift_for_question_async) so one turn reads the Factory
# Configuration at most once through this path (guard test_e722 (i))
# and a failed service getter is not retried by the gate (test_e722
# (j)). {"pair": (hhmm, source) | None, "svc_failed": bool}; None
# outside a wired turn, where every reader keeps the old behaviour.
_TURN_DAY_START_MEMO: contextvars.ContextVar = contextvars.ContextVar(
    "turn_day_start_memo", default=None)


# E975: entities whose figures are by production day (ontology
# khung.thoi_gian_loai_so == "san_xuat"). Fallback when the ontology
# table cannot be read; the table is the source of truth.
_PRODUCTION_DAY_ENTITIES = frozenset((
    "production", "defect", "oee", "loss_time", "serial_count",
    "scan_count", "inspection", "inspection_report", "maintenance",
))


def _frame_needs_day_start(frame) -> bool:
    """True when a ticket frame is anchored at the production-day start:
    an intraday / shift frame, or a calendar-day frame for today or the prior day
    or the day before. A named day / month, a counted span, a multi-day
    range and a calendar-axis frame never anchor at the day start."""
    if not isinstance(frame, dict):
        return False
    kind = str(frame.get("kieu") or "").strip().lower()
    if kind in ("trong_ngay", "ca"):
        return True
    if kind == "ky_lich":
        return (str(frame.get("don_vi") or "").strip().lower() == "ngay"
                and str(frame.get("vi_tri") or "").strip().lower()
                in ("nay", "truoc", "truoc_nua"))
    if kind == "tu_moc_den_nay":
        return _frame_needs_day_start(frame.get("moc"))
    return False


def _plan_needs_day_start(plan) -> bool:
    """E975 (GS E976): the ONE decision for the turn wiring. Reads ONLY the
    chosen plan's fields (kind, tool/entity, frame, resolved args) -- never
    the raw question text (E312). True only when the turn will really call
    MES for figures whose period is by production day: a data plan whose
    entity is on the production axis (ontology khung.thoi_gian_loai_so)
    and whose frame is anchored at the day start, or whose resolved args
    name a single production day (today / the prior day) when the frame is
    bare. Chat, ask-back, about_result, catalogue, a calendar-axis figure
    (inventory / purchasing / plan / maintenance schedule), a closed named
    month, a no-API tool and a top-1 answer on the old table all return
    False here and pay no Factory Configuration read."""
    if not isinstance(plan, dict):
        return False
    if str(plan.get("kind") or "").strip().lower() != "data":
        return False
    entity = str(plan.get("entity") or "").strip().lower()
    if not entity:
        tool = plan.get("tool")
        if isinstance(tool, dict):
            entity = str(tool.get("entity") or "").strip().lower()
    axis = None
    try:
        from app.planner.domain_registry import get_registry as _gr_ds

        _bang_ds = (((_gr_ds()._doc or {}).get("khung") or {})
                     .get("thoi_gian_loai_so") or {})
        axis = _bang_ds.get(entity) if isinstance(_bang_ds, dict) else None
    except Exception:  # noqa: BLE001 - ontology unreadable: fall back below
        axis = None
    if axis is None:
        axis = "san_xuat" if entity in _PRODUCTION_DAY_ENTITIES else None
    if axis != "san_xuat":
        return False
    khung = plan.get("khung") if isinstance(plan.get("khung"), dict) else {}
    if _frame_needs_day_start(khung.get("thoi_gian")):
        return True
    for element in khung.get("hai_ky") or []:
        if _frame_needs_day_start(element):
            return True
    args = plan.get("args") if isinstance(plan.get("args"), dict) else {}
    frm = str(args.get("from") or "")[:10]
    to = str(args.get("to") or "")[:10]
    if frm and frm == to:
        from datetime import timedelta as _td_ds

        from app.dw import gio_vn as _gv_ds

        today = _gv_ds.hom_nay()
        if frm in (today.isoformat(),
                   (today - _td_ds(days=1)).isoformat()):
            return True
    return False


async def _wire_turn_day_start(request, plan, ctx, factory_code, token) -> None:
    """E904: set this turn's production-day start from Factory Configuration.

    Called lazily, at most once per turn, from the first point that is
    about to use MES data (the planner execution or the future-period
    hint) — never right after select(), so an ask-back, chat, or
    token-less turn reads no Factory Configuration. The turn's real
    factory is resolved the same way the data branches resolve it
    (_resolve_turn_factory, never the raw request factoryCode), with the
    declared asker token. E975: the gate at the top of this function is
    _plan_needs_day_start (the one decision, from the plan's fields only);
    every other turn returns before any call and before the memo is set,
    so its readers keep the old behaviour. The token is never branched on
    here (BAI 54 v5 R5): it is only handed to factory_day_start below,
    and a token-less data turn is stopped earlier by the MES login gate.
    E904-V3 (GS E913): a future-period data turn is wired too, because its
    fixed suggestion sentence closes at this factory's day start, so that
    sentence needs the real anchor.
    The reset token is kept on
    request.state; _analyze_chinh resets it in its finally, after
    lap_payload has consumed the anchor. A factory outside
    factory_registry, an undetermined factory or a missing service means
    no call and no set. A declaration error (LOI_KHAI_BAO) surfaces
    unchanged; any other failure (including the fetch cap above) keeps
    the default (6, 0) and logs only the exception type. A 'mac_dinh'
    source still sets its returned value explicitly, so every reader of
    the turn sees one anchor.
    """
    # E928: lazy grid — the wiring runs only when the turn is about to use
    # MES data, never right after select(). A turn already wired (pair set,
    # or the service failed once) returns at once: one read per turn.
    if _TURN_DAY_START_MEMO.get() is not None:
        return
    # E904-V2: only a data turn carrying the asker's token may read the
    # Factory Configuration. A chat turn (greeting, thanks, off-topic)
    # never reads MES data (guard test_bai59: a greeting turn makes no
    # MES call); the same holds for every non-data plan (about_result is
    # answered from the saved table, clarify asks back) and for a turn
    # without the asker's token (stopped by the MES login gate, reading
    # nothing). E904-V3 (GS E913): a period lying entirely in the future
    # is NOT excluded here: the fixed future-period sentence closes its
    # suggestion at this factory's day start (GS E889/E910), so a future
    # intraday turn needs the anchor wired before that sentence is built.
    # E975: one gate (see _plan_needs_day_start): only a turn that will
    # really call MES for production-day figures reads the configuration.
    if not _plan_needs_day_start(plan):
        return
    # E975 (c): the configuration's factory is the turn's resolved factory
    # -- the same source the data branch calls MES with. By call time the
    # plan's args.factory is already the resolved factory (profile-aligned
    # for "my factory"); the session/request fallbacks below only cover a
    # plan that names none. Preferring args.factory keeps the config read
    # on the factory the data itself goes to, never the session factory.
    from app.planner.scope_filters import is_factory_code as _is_fc_ds

    _args_ds = plan.get("args") if isinstance(plan, dict) and isinstance(plan.get("args"), dict) else {}
    _fac_ds = str(_args_ds.get("factory") or "").strip().upper()
    routing = (_fac_ds if _fac_ds and _is_fc_ds(_fac_ds)
               else _resolve_turn_factory(plan, (ctx or {}).get("factory_code") if isinstance(ctx, dict) else None,
                                          factory_code))
    if not routing:
        return
    from app.planner.factory_registry import api_code as _api_code_ds
    from app.planner.factory_registry import live_factories as _live_ds
    if _api_code_ds(routing) not in _live_ds():
        return
    _memo_ds: dict = {"pair": None, "svc_failed": False}
    _memo_tok_ds = _TURN_DAY_START_MEMO.set(_memo_ds)
    try:
        request.state.day_start_memo_token = _memo_tok_ds
    except Exception:  # noqa: BLE001
        pass
    try:
        from app.adapters.oee_service import get_oee_service as _get_svc_ds
        svc = _get_svc_ds()
    except Exception as _e_svc:  # noqa: BLE001 - no service: no call, no set
        _memo_ds["svc_failed"] = True
        logger.warning("[DayStart] service unavailable: %s", type(_e_svc).__name__)
        return
    if svc is None:
        _memo_ds["svc_failed"] = True
        return
    import asyncio as _aio_ds
    from app.adapters import dem_serial_service as _dss_ds
    try:
        hhmm, _src_ds = await _aio_ds.wait_for(
            _dss_ds.factory_day_start(svc, routing, token),
            timeout=DAY_START_FETCH_TIMEOUT_SECONDS)
    except _auth_plan.LOI_KHAI_BAO:  # declaration errors surface, never become the default hour
        # BAI 54 v5 R6: only re-raise here. The turn's exit save reads the
        # flying error itself (_luu_ngu_canh_luot notes it), so no note is
        # needed here (B102b-loi (a) keeps passing through that path).
        raise
    except Exception as _e_ds:  # noqa: BLE001 - unreadable/slow config: keep (6, 0), log the type only
        logger.warning("[DayStart] factory day start unreadable: %s", type(_e_ds).__name__)
        return
    _memo_ds["pair"] = (hhmm, _src_ds)
    from app.ai import day_start as _day_start_ds
    _ds_token = _day_start_ds.set_day_start(hhmm)
    try:
        request.state.day_start_token = _ds_token
    except Exception:  # noqa: BLE001 - a state-less request keeps the set for its own task only
        pass


def _reset_turn_day_start(request) -> None:
    """E904: restore the production-day start set for this turn, if any."""
    _memo_tok_rs = getattr(getattr(request, "state", None), "day_start_memo_token", None)
    if _memo_tok_rs is not None:
        try:
            request.state.day_start_memo_token = None
        except Exception:  # noqa: BLE001
            pass
        _TURN_DAY_START_MEMO.reset(_memo_tok_rs)
    token = getattr(getattr(request, "state", None), "day_start_token", None)
    if token is None:
        return
    try:
        request.state.day_start_token = None
    except Exception:  # noqa: BLE001
        pass
    from app.ai import day_start as _day_start_rs
    _day_start_rs.reset(token)


# E939: wh tool/entity -> (grid view, selector tool name). Mirrors
# tools.yaml (nhap_kho / xuat_kho and their entities goods_receipt /
# goods_issue) and templates.yaml wh.gr.default / wh.gi.default (the only
# templates for those entities); the scope TYPE lists themselves live only
# in wh_service, never here.
_WH_GRID_VIEWS = {"nhap_kho": ("gr", "nhap_kho"), "xuat_kho": ("gi", "xuat_kho"),
                   "goods_receipt": ("gr", "nhap_kho"), "goods_issue": ("gi", "xuat_kho")}


def _wh_gate_missing_type(tool_plan) -> bool:
    """E939: True when this turn will ask back for a missing wh scope type
    (thieu_loai_nhap / thieu_loai_doi_tac) before any MES fetch, so the
    lazy grid read must be skipped. The scope comes from
    tool_selector.frame_scope_params — the same function the planner uses
    to build params._scope from the frame — and the decision from
    wh_service.missing_scope_type, the service's own gate. The question
    text is never read, and any failure to decide wires as before.
    """
    if not isinstance(tool_plan, dict):
        return False
    _entry = _WH_GRID_VIEWS.get(str(tool_plan.get("tool") or "").strip()) \
        or _WH_GRID_VIEWS.get(str(tool_plan.get("entity") or "").strip())
    if not _entry:
        return False
    _view, _scope_tool = _entry
    try:
        from app.planner import tool_selector as _ts_wh
        from app.adapters import wh_service as _wh_svc
        _khung = tool_plan.get("khung") if isinstance(tool_plan.get("khung"), dict) else {}
        _scope = (_ts_wh.frame_scope_params(_khung, _scope_tool) or {}).get("_scope") or {}
        return _wh_svc.missing_scope_type({"fixed_params": {"view": _view},
                                           "params": {"_scope": _scope}}) is not None
    except Exception:  # noqa: BLE001 - gate unreadable: wire as before, never block data
        return False


def _keep_user_factory(original: str, rewritten: str) -> str:
    """Bao ve nha may nguoi dung viet ro khoi viec bi rewriter doi sang nha may khac."""
    orig_fc = _first_factory_code(original)
    if not orig_fc:
        return rewritten
    from app.planner.scope_filters import is_factory_code as _isfc

    # Xet MOI ma nha may, khong chi ma dau tien: rewriter tung viet
    # "theo may TMS, nha may DJVN" -> ma dau (TMS) khop nen loi lot qua.
    from app.planner import thuc_the as _tt_k
    rew_all = [c for c in _tt_k.ten_nha_may_go(rewritten) if _isfc(c)]
    fixed = str(rewritten)
    # Nha may khong phai may/line: "theo may TMS" la cum vo nghia rewriter bia ra.
    fixed = re.sub(rf"(?<!nh[\u00e0a]\s)(?<!nh[\u00e0a])(?:theo\s+)?(?:m[\u00e1a]y|line|d[\u00e2a]y\s*chuy[\u1ec1e]n)\s+{re.escape(orig_fc)}(?![-\w])\s*,?",
                   " ", fixed, flags=re.IGNORECASE)
    wrong = sorted({c for c in rew_all if c != orig_fc})
    for c in wrong:
        fixed = re.sub(rf"\b{re.escape(c)}\b", orig_fc, fixed, flags=re.IGNORECASE)
    fixed = re.sub(r"[ ]{2,}", " ", fixed)
    fixed = re.sub(r"\s+,", ",", fixed).strip(" ,")
    if wrong or fixed != str(rewritten).strip():
        if wrong:
            logger.warning("[Rewriter] doi nha may sai (%s -> %s), da khoi phuc theo cau goc", orig_fc, wrong)
        if _first_factory_code(fixed) != orig_fc:
            fixed = f"{fixed}, nh\u00e0 m\u00e1y {orig_fc}"
        return fixed
    rew_fc = _first_factory_code(rewritten)
    if rew_fc == orig_fc:
        return rewritten
    logger.info("[Rewriter] bo sot nha may '%s' cua cau goc, bo sung lai", orig_fc)
    return f"{rewritten}, nhà máy {orig_fc}"


# HAM-CHET V3A (GS E516): _CAPABILITY_RE removed, no production caller.


# HAM-CHET V3A (GS E516): _is_capability_question removed, no production caller.


# HAM-CHET V3A (GS E516): _capability_answer removed, no production caller.


from app.locale_detect import effective_locale as _effective_locale  # noqa: E402


# HAM-CHET V3A (GS E516): _OUT_OF_SCOPE_RULES removed, no production caller.


def _du_bao_ca_trong_pham_vi(text: str) -> bool:
    """B65-3e: "dự báo cuối ca hôm nay" la phep tinh B65-3 (TMS, ngay SX dang chay; H-437) — luat "forecast" chan
    truoc thi tang phep tinh khong bao gio chay. Du bao tuong lai / nhu cau van ngoai pham vi."""
    try:
        from app.ai.phep_tinh import la_du_bao_ca
        return la_du_bao_ca(text)
    except Exception:  # noqa: BLE001
        return False


# HAM-CHET V3A (GS E516): _out_of_scope removed, no production caller.


def _unknown_factory_in_text(text: str):
    """Ten nha may nguoi dung go nhung he thong khong biet -> hoi lai, khong lay
    nha may cua ngu canh roi tra so lieu cua nha may KHAC."""
    # B65-7: mot cua thuc_the. "nha may <ten>" ma ten khong co trong registry / env -> la (thuc_the da bo tu thuong
    # "cua / nao / khac" va ten go thieu kieu "FAC0" de resolver tu sua — hoi quy 18/09).
    from app.planner import thuc_the
    from app.planner.scope_filters import is_factory_code, known_factory_codes

    try:
        nm = thuc_the.nha_may_trong_cau(text)
    except Exception:  # noqa: BLE001 — khong chac thi khong chan cau
        return None
    if nm["la"]:
        return nm["la"][0]
    # Ten registry biet nhung env cua phien nay khong cau hinh (vd ten moi truong test tren prod): voi phien nay van
    # la nha may KHONG biet, nhu truoc khi gom — khong lang le roi ve nha may ngu canh.
    known = {str(k).upper() for k in (known_factory_codes() or [])}
    for cand in (nm["ten"] if known else []):
        if is_factory_code(cand):
            continue
        if len(cand) >= 3 and any(k.startswith(cand) or cand.startswith(k) for k in known):
            continue
        return cand
    return None


# Cau da DU Y (co loai du lieu + moc thoi gian ro rang) thi khong can bo viet
# lai cau: tiet kiem mot luot goi LLM moi cau hoi. Quan trong ca ve chi phi lan
# do tin cay — 18/09 ca 7 key Groq het luot giua buoi lam viec.
_FOLLOWUP_MARK = re.compile(
    r"(th[eế]\s*c[oò]n|c[oò]n\s.{0,25}(th[iì]\s*sao|th[eế]\s*n[aà]o)|how\s+about|what\s+about|"
    r"^(v[aậ]y|th[eế])\b|nh[eé]\s*$|^(theo|chia|g[oộ]p|b[oỏ]|th[eê]m)\b)", re.IGNORECASE)
# Loai du lieu khong gan voi mot ky nhat dinh -> khong hoi lai moc thoi gian.
# inventory (ton_kho) is a point-in-time snapshot (tools.yaml ton_kho contract:
# "stock on hand at a point in time, not receipts over a period"), so no period
# means the CURRENT stock; the handler defaults a missing period to the current
# month (supply_service.execute) instead of asking. Receipts/issues stay period-bound.
_PERIOD_OPTIONAL_ENTITIES = load_period_optional_entities()  # GS E439: one source, ontology entities.<name>.period_optional
# GS E784: one source, ontology metrics.<name>.period_optional — a status
# metric (unreceived_docs) needs no period even though its tool's entity
# (goods_receipt) still does for its other metrics.
_PERIOD_OPTIONAL_METRICS = load_period_optional_metrics()


def _has_period(text: str, strong: bool = False) -> bool:
    """Cau co moc thoi gian ma Sun HIEU DUOC (nguon duy nhat: time_expressions.yaml).

    strong=True: bo qua thi hien tai ("dang", "bay gio") — du de khong hoi lai,
    nhung KHONG du de coi la cau hoi moi doc lap ("dang fail KPI nhu vay thi...").
    """
    from app.planner import time_expressions

    p = time_expressions.find(text)
    return p is not None and not (strong and p.get("key") == "now")


def _co_hoi_lai_tg(*caus: str) -> bool:
    """Mot trong cac cau co cum thoi gian khong doc chac ("tuan 3", "truoc ngay 5/9")."""
    from app.planner import time_expressions

    return any(x.get("loai") == "hoi_lai"
               for c in caus if c for x in time_expressions.hieu_thoi_gian(str(c)))


def _chan_bang_cu_vi_tu_ky(tool_plan=None, text=None) -> bool:
    """B69 + E138-R5C D3: phieu co cum ky (khung.cum_ky_nguyen_van, du phong thoi_gian.nguyen_van) ma ky khong
    giai duoc -> bang cu la cua ky KHAC, khong tra loi tu no. Khung lay tu phieu, du phong khung_luot() cua bo
    chon (select chi tra kind cho about_result); time_result neu co, neu chua co thi xet thoi_gian co
    bat_dau/ket_thuc khong."""
    khung = tool_plan.get("khung") if isinstance(tool_plan, dict) and isinstance(tool_plan.get("khung"), dict) else {}
    if not khung:
        from app.planner.tool_selector import khung_luot as _khung_luot_d3
        khung = _khung_luot_d3() or {}
    tg = khung.get("thoi_gian") if isinstance(khung.get("thoi_gian"), dict) else {}
    cum = khung.get("cum_ky_nguyen_van") or tg.get("nguyen_van") or ""
    if not (isinstance(cum, str) and cum.strip()):
        return False
    tr = tool_plan.get("time_result") if isinstance(tool_plan, dict) and isinstance(tool_plan.get("time_result"), dict) else {}
    return not ((tr.get("from") and tr.get("to") and not tr.get("hoi_lai")) if tr else (tg.get("bat_dau") and tg.get("ket_thuc")))


def _co_khung_gio(text: str) -> bool:
    """Bo doc thoi gian tra moc CO GIO (from/to dai hon YYYY-MM-DD) -> nguoi dung da tu noi khung ca. Hien
    time_expressions chi tra ngay (B65-8 chua gop) nen luon False; de san cho luc co, khong phai sua cong."""
    try:
        p = _time_expressions_find(text)
    except Exception:  # noqa: BLE001 — doc hong = khong chac co khung gio -> van chan
        return False
    return isinstance(p, dict) and len(str(p.get("from") or "")) > 10 and len(str(p.get("to") or "")) > 10


def _them_khung_chua_toi(msg: str, text, locale) -> str:
    """B76: MOI nhanh tra cau co dinh cho cau co khung gio (cong B70a _tra_chan_ca, nhanh som chua_co_cong_cu) dat cau
    "Khung … chua toi" (dau_hieu_ca.cau_khung_chua_toi) o DAU khi bo doc chung danh dau khung chua toi / ngay chua toi.
    Khong co / doc hong -> giu nguyen cau. Khong bao gio them so."""
    try:
        ct = dau_hieu_ca.cau_khung_chua_toi(text, locale)
    except Exception:  # noqa: BLE001
        ct = None
    return (ct + "\n" + msg) if ct and msg and ct not in msg else msg


def _bo_doc_co_khung_gio(text) -> bool:
    """B66-noi-b v3: cong khung gio phai nhan MOI khung gio ma bo doc chung nhan ("giua 19h04 va 20h04", "between 7
    and 9"), khong giu mot regex rieng song song (regex rieng bo sot "giua X va Y" khi bo doc chung them dang moi).
    Doc hong -> False: giu hanh vi regex cu cua dau_hieu_ca."""
    try:
        from app.planner import time_expressions as _te

        return any(x.get("key") == "time_window" for x in _te.hieu_thoi_gian(str(text or "")[:_CHO_KY_LUU_TOI_DA]))
    except Exception:  # noqa: BLE001
        return False


# 3.2-R layer 4: tools whose answer is filtered by args.time_window (production_intraday). One place for the
# layer-4 branch and the B70a clock-window gate, so the gate never refuses a window the data path serves.
_WINDOW_TOOLS = ("san_luong",)


# KHOAN-NGUON-LECH (S2 14/11, SP owner rule E237 (B)): every production-number answer states its source
# in one short sentence from khung_tra_loi; the next production-number turn in the same factory + same
# production day + a DIFFERENT source adds one diff note. The source follows the turn's ACTUAL run path
# (intraday branch / productionOrder template), never the question wording, never the LLM. The previous
# turn's snapshot lives under the session's OWN cache key (never last_result: a serial-count turn in
# between overwrites last_result).
_SOURCE_FINAL_SCAN = "final_scan"
_SOURCE_PRODUCTION_ORDER = "production_order"
_SOURCE_NAME_KEY = {_SOURCE_FINAL_SCAN: "production_source_name_final_scan", _SOURCE_PRODUCTION_ORDER: "production_source_name_order"}
_SOURCE_SENTENCE_KEY = {_SOURCE_FINAL_SCAN: "production_source_final_scan", _SOURCE_PRODUCTION_ORDER: "production_source_order"}


def _as_number(value):
    """Numeric value or None (bool and unreadable values are skipped)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) else None
    if isinstance(value, str):
        try:
            parsed = float(value.strip())
        except ValueError:
            return None
        return parsed if math.isfinite(parsed) else None
    return None


def _format_number(value):
    """Plain digits, no thousands separator (the acceptance parser strips separators)."""
    num = _as_number(value)
    if num is None:
        return "0"
    return str(int(num)) if num.is_integer() else ("%g" % num)


def _lines_by_code(rows, value_keys=("totalActualQty", "actualQty", "qty")):
    """Per-line production numbers from result rows: {line_code: number}, summed when a line has several
    rows (e.g. line+model). Intraday rows carry a groups dict; productionOrder rows carry one line and one
    actual quantity per row. Rows without a readable line or number are skipped."""
    lines = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        groups = row.get("groups")
        if isinstance(groups, dict):
            for line, val in groups.items():
                num = _as_number(val)
                if isinstance(line, str) and line.strip() and num is not None:
                    lines[line.strip()] = lines.get(line.strip(), 0.0) + num
            continue
        line = row.get("lineCode") or row.get("line_code") or row.get("line")
        if isinstance(line, dict):
            line = line.get("code") or line.get("name")
        if not isinstance(line, str) or not line.strip():
            continue
        num = None
        for key in value_keys:
            num = _as_number(row.get(key))
            if num is not None:
                break
        if num is not None:
            lines[line.strip()] = lines.get(line.strip(), 0.0) + num
    return {k: (int(v) if float(v).is_integer() else v) for k, v in lines.items()}


async def _production_source_note(session_id, factory, day, source, lines, locale):
    """Source sentence + cross-source diff note for one production-number turn.

    Returns (source_sentence, diff_note_or_None). The diff note compares this turn's per-line numbers
    with the previous production-number turn's snapshot (same factory + same production day, different
    source, a line present in both with a different number); the numbers in the note are only the two
    turns' own numbers — nothing is recomputed and MES is not called again. The snapshot of this turn is
    then stored for the next turn. Cache disabled / cache error -> source sentence only, never an error.
    The factory is normalized through factory_registry.api_code() first (TMS and FAC01 are the same
    factory), so the two branches compare and store under one code."""
    from app.ai import khung_tra_loi as _ktl
    if source not in _SOURCE_SENTENCE_KEY:
        return None, None
    # Single place: both branches reach this helper with the factory in different
    # forms (intraday: routing key such as TMS; productionOrder: factoryCode such
    # as FAC01), so normalize here, before comparing with / storing the snapshot.
    from app.planner.factory_registry import api_code
    factory = api_code(factory)
    source_sentence = _ktl.cau(_SOURCE_SENTENCE_KEY[source], locale)
    diff_note = None
    if not session_id or not factory or not day or not lines:
        return source_sentence, None
    try:
        from app.cache.redis_cache import cache as _rc
        prev = await _rc.get_production_source(session_id)
        if isinstance(prev, dict) and prev.get("factory") == factory and prev.get("day") == day \
                and prev.get("source") in _SOURCE_SENTENCE_KEY and prev.get("source") != source:
            prev_lines = prev.get("lines") or {}
            changed = sorted({ln for ln in lines if ln in prev_lines
                              and _as_number(prev_lines.get(ln)) != _as_number(lines.get(ln))})
            if changed:
                diff_note = _ktl.cau("production_source_diff", locale,
                                        prev_source=_ktl.cau(_SOURCE_NAME_KEY[prev["source"]], locale),
                                        prev=", ".join("%s: %s" % (ln, _format_number(prev_lines[ln])) for ln in changed),
                                        this_source=_ktl.cau(_SOURCE_NAME_KEY[source], locale),
                                        this=", ".join("%s: %s" % (ln, _format_number(lines[ln])) for ln in changed))
        await _rc.set_production_source(session_id, {"factory": factory, "day": day, "source": source,
                                                       "lines": lines})
    except Exception as _exc:  # noqa: BLE001 — a cache failure must not break the answer: only the diff note is lost
        logger.warning("[ProductionSource] cache skipped: %s", type(_exc).__name__)
    return source_sentence, diff_note



def _plan_window_served(tool_plan) -> bool:
    """STT 9 gate F (replay 7545 / 7549): the final plan is a layer-4 tool carrying a complete clock window
    (start, end, day) built by the selector from the understanding frame -> the data path filters by that
    window, so the "no clock-window tool yet" refusal is wrong. "Sáng giờ" already passed (the old reader
    does not see it) while "từ sáng tới giờ" with the same window was refused: one window, two readers."""
    if not isinstance(tool_plan, dict) or tool_plan.get("kind", "data") != "data" or tool_plan.get("tool") not in _WINDOW_TOOLS:
        return False
    args = tool_plan.get("args") if isinstance(tool_plan.get("args"), dict) else {}
    win = args.get("time_window")
    return isinstance(win, dict) and all(str(win.get(k) or "").strip() for k in ("start", "end", "day"))


def _shift_window_pass(text, tool_plan):
    """3.2-R-c: one decision predicate for the B70a gate. True only when the
    time flag is on, the question is not overtime, and the final plan
    carries a complete shift window: a shift-start window, or a named-shift
    window. Any other window, a missing window, or flag off returns False,
    so every other caller keeps the old behaviour byte for byte."""
    try:
        from app.planner import tool_selector as _ts_ca

        if _ts_ca.che_do_thoi_gian() != "bat":
            return False
    except Exception:  # noqa: BLE001 - flag unreadable means old behaviour
        return False
    try:
        import re as _re_ca
        import unicodedata as _ud_ca

        _low_ca = "".join(c for c in _ud_ca.normalize("NFD", str(text or "")) if not _ud_ca.combining(c)).lower()
        if _re_ca.search(r"\btang ca\b|\bovertime\b", _low_ca) is not None:
            return False
    except Exception:  # noqa: BLE001 - unreadable text means no pass
        return False
    _args_ca = tool_plan.get("args") if isinstance(tool_plan, dict) else None
    _win_ca = _args_ca.get("time_window") if isinstance(_args_ca, dict) else None
    if not isinstance(_win_ca, dict) or not _win_ca.get("start") or not _win_ca.get("end") or not _win_ca.get("day"):
        return False
    return str(_win_ca.get("start")) in ("dau_ca", "current_shift") or str(_win_ca.get("detail")) == "ca"


def _chan_vi_ca(text, tool_plan, saved_ctx, tuyen=None, chi_kho=False):
    """B70a (luat H59): cau NEU CA ma Sun chua loc duoc theo khung ca -> "ca_chua_tach" (app tra cau hoi lai, khong
    goi cong cu); None = cho qua. Truoc day bo doc chi lay phan ngay -> tra SO CA NGAY cho cau hoi mot ca.

    Cho qua khi co duong tra dung so theo ca:
      - du bao cuoi ca (B65-3, lich_ca.py) va moi lan nhac ca deu la ca dang chay ("dự báo cuối ca hôm nay");
      - cau da co khung gio (bo doc tra moc co gio);
      - CHIA THEO CA ("theo ca", "by shift") ma ke hoach cuoi da co chieu shift (cong cu co chieu do trong tools.yaml,
        reconcile_with_text giu lai), tra_kho / chu de chi kho (truy van kho tu chia theo cot shift), hoac hoi ve
        bang vua xem da chia theo ca. Ca CU THE ("ca đêm") khong cong cu nao loc duoc -> luon chan.
    """
    loai = dau_hieu_ca.loai_ca(text)
    if not loai:
        return None
    if dau_hieu_ca.chi_ca_hien_tai(text) and _du_bao_ca_trong_pham_vi(text):
        try:
            from app.ai.phep_tinh import doan_loai as _dl_ca

            if _dl_ca(text) == "du_bao_cuoi_ca":
                return None
        except Exception:  # noqa: BLE001 — khong chac la du bao -> chan
            pass
    if _co_khung_gio(text):
        return None
    if _shift_window_pass(text, tool_plan):
        return None
    if loai == dau_hieu_ca.CHIA_THEO_CA:
        # B70a v3: "lô X chạy máy nào, ca nào?" = thuoc tinh truy vet, khong phai chia so theo ca -> de duong truy vet
        # / chua co du lieu tra loi (chan o day la tra cau "chua tach theo ca" sai chu de)
        if dau_hieu_ca.hoi_ca_truy_vet(text):
            return None
        tp = tool_plan if isinstance(tool_plan, dict) else {}
        gb = (tp.get("args") or {}).get("group_by") if isinstance(tp.get("args"), dict) else None
        gb = [gb] if isinstance(gb, str) else (gb if isinstance(gb, list) else [])
        if tp.get("kind") == "data" and "shift" in gb:
            return None
        if tp.get("tool") == "tra_kho" or chi_kho is True:
            return None
        # Bo chon tat / hong (tool_plan None): chu de chi kho ("lượt quét mỗi ca") van di khoi tra_kho phia sau
        # (B10s2b2g) — cung luat _needs_period_question: chi xet khi ontology khong co thuc the API cho cau.
        try:
            from app.planner.domain_registry import chu_de_chi_kho as _cdk_ca
            from app.planner.domain_registry import get_registry as _greg_ca

            if tp.get("kind") != "data" and _greg_ca().canonical_entity(text, fallback=None) is None \
                    and _cdk_ca(text) is True:
                return None
        except Exception:  # noqa: BLE001 — khong chac -> chan
            pass
        sgb = (saved_ctx or {}).get("last_group_by") or []
        sgb = [sgb] if isinstance(sgb, str) else (sgb if isinstance(sgb, list) else [])
        if tuyen == "about_result" and "shift" in sgb:
            return None
    return "ca_chua_tach"


def _ly_do_chan_ca(cau, tool_plan, saved_ctx, tuyen=None):
    """B70a v2: MOT luat cho moi cho truoc khi ra so (nguong gia dinh tren bang cu, bieu do bang cu, cong chinh truoc
    bang cu / planner / kho). `cau` = cau goc + cau da viet lai (rewriter ke thua "ca đêm" tu lich su: "còn line LB02
    thì sao" -> "sản lượng ca đêm line LB02"). Bat ky cau nao bi chan -> chan: bo sot cau viet lai la tra so ca ngay.
    -> "ca_chua_tach" | "chua_co_cong_cu:khung_gio" | None."""
    ds = [cau] if isinstance(cau, str) else [c for c in cau if isinstance(c, str)] if isinstance(cau, (list, tuple)) else []
    ds = [c for c in dict.fromkeys(ds) if c.strip()]
    for c in ds:
        if _chan_vi_ca(c, tool_plan, saved_ctx, tuyen):
            return "ca_chua_tach"
    # Khung gio ma bo doc chua doc ra moc co gio (vat ngay "22h hôm qua đến 6h sáng nay") -> tra so ca ngay. Cau trong
    # ngay da bi chua_co_cong_cu chan som; day bat phan con lot (vat ngay, cau co "theo ca" ma ontology loai tru).
    for c in ds:
        # 3.2-R-c: the same shift-window pass as _chan_vi_ca. A shift
        # question already resolved by the time tier must not be re-blocked
        # here just because the text reader also sees a clock-time item
        # (for example "night" in a night-shift question about the day before). Non-shift
        # questions keep the old block exactly.
        if dau_hieu_ca.loai_ca(c) and _shift_window_pass(c, tool_plan):
            continue
        if (dau_hieu_ca.co_khung_gio(c) or _bo_doc_co_khung_gio(c)) and not _co_khung_gio(c) \
                and not _plan_window_served(tool_plan):
            # RULEONLY-V2 (E320 (1)): exempt only when the TICKET says dem_serial serves it —
            # the dem_serial service reads the time window itself, never a whole-day number. Another
            # tool's ticket, or tool_plan=None (threshold/chart answered from the table on screen,
            # not through the service), is still blocked.
            if isinstance(tool_plan, dict) and tool_plan.get("tool") == "dem_serial":
                continue
            return "chua_co_cong_cu:khung_gio"
    return None


# 4.5 G3: wire a specific shift question to its calendar frame. English only.
# The frame itself comes from app.planner.shift_frame (G1); this gate only
# picks the selector, the workday, the factory and the line, loads calendar
# rows through a loader, and rewrites the query plan. It never invents hours.
import re as _re_shift
import unicodedata as _ud_shift


def _shift_keywords(key):
    """One shift keyword list from the shared vocabulary source (ontology
    khung.tu_khoa_ca, read through the domain registry). This gate is the
    only reader; planner/shift_frame stays pure and receives the markers
    as arguments. Missing or unreadable vocabulary -> empty tuple."""
    try:
        from app.planner.domain_registry import get_registry as _greg_shift_kw

        khung = (getattr(_greg_shift_kw(), "_doc", None) or {}).get("khung")
        table = khung.get("tu_khoa_ca") if isinstance(khung, dict) else None
        values = table.get(key) if isinstance(table, dict) else None
    except Exception:
        return ()
    return tuple(str(v) for v in values) if isinstance(values, list) else ()


def _shift_markers():
    """The full ontology khung.tu_khoa_ca mapping for the pure planner helpers."""
    try:
        from app.planner.domain_registry import get_registry as _greg_shift_mk

        khung = (getattr(_greg_shift_mk(), "_doc", None) or {}).get("khung")
        table = khung.get("tu_khoa_ca") if isinstance(khung, dict) else None
    except Exception:
        return {}
    return table if isinstance(table, dict) else {}


def shift_selector_for_question(text):
    """Selector for shift_frame.resolve_shift_frame, or None when the shift
    named in the question does not identify one frame."""
    if not isinstance(text, str) or not text.strip():
        return None
    raw = text.strip().lower()
    plain = "".join(c for c in _ud_shift.normalize("NFD", raw.replace("\u0111", "d")) if not _ud_shift.combining(c))
    m = _re_shift.search(r"(?:ca|shift)\s*([1-9])\b", plain)
    if m:
        return {"kind": "ordinal", "value": int(m.group(1))}
    m = _re_shift.search(r"([1-9])\s*\uC870", raw)
    if m:
        return {"kind": "ordinal", "value": int(m.group(1))}
    if any(m in plain for m in _shift_keywords("dem_plain")) or any(m in raw for m in _shift_keywords("dem_raw")):
        return {"kind": "night"}
    if any(m in plain for m in _shift_keywords("ngay_plain")) or any(m in raw for m in _shift_keywords("ngay_raw")):
        return {"kind": "day"}
    m = _re_shift.search(r"(?:ca|shift)\s*([a-z])\b", plain)
    if m:
        return {"kind": "code", "value": m.group(1).upper()}
    m = _re_shift.search(r"([a-z])\s*\uC870", raw)
    if m:
        return {"kind": "code", "value": m.group(1).upper()}
    return None


def _shift_work_date(text, selector):
    """Workday for one specific shift question, or None when the question
    has no single-day period. Rule H69: a night shift named in the morning
    belongs to the previous workday, because the workday runs 06:00->06:00
    and that night frame ends this morning."""
    try:
        period = _time_expressions_find(text)
    except Exception:
        return None
    if not isinstance(period, dict) or not period.get("from") or not period.get("to"):
        return None
    start = str(period["from"])[:10]
    end = str(period["to"])[:10]
    if start != end:
        return None
    try:
        from datetime import date as _date_shift
        from datetime import timedelta as _delta_shift

        day = _date_shift.fromisoformat(start)
    except (TypeError, ValueError):
        return None
    if isinstance(selector, dict) and selector.get("kind") == "night":
        plain = "".join(c for c in _ud_shift.normalize("NFD", str(text or "").lower().replace("\u0111", "d"))
                         if not _ud_shift.combining(c))
        from app.planner import shift_frame as _sf_wd_shift

        if _sf_wd_shift.night_named_in_morning(plain, str(text or ""), _shift_markers()):
            day = day - _delta_shift(days=1)
    return day.isoformat()


def _run_coro_sync(coro_factory):
    """Drive an async warehouse call from this synchronous gate.

    dw_reader opens one connection per call (no pool) and binds its
    semaphore to the running loop, so running the coroutine on a fresh
    loop is safe: directly when this thread has no loop, otherwise on a
    worker thread whose loop is its own. Raises on timeout or failure."""
    import asyncio as _asyncio_shift
    import threading as _threading_shift

    try:
        _asyncio_shift.get_running_loop()
    except RuntimeError:
        return _asyncio_shift.run(coro_factory())
    box = {}

    def _target():
        try:
            box["value"] = _asyncio_shift.run(coro_factory())
        except Exception as exc:  # noqa: BLE001 - re-raised to the caller below
            box["error"] = exc

    thread = _threading_shift.Thread(target=_target, daemon=True)
    thread.start()
    thread.join(40)
    if thread.is_alive():
        raise TimeoutError("shift_calendar_timeout")
    if "error" in box:
        raise box["error"]
    return box.get("value")


def _shift_line_id(factory_code, line_code):
    """Integer line_id for a question line key, or None when unmappable.

    A numeric key passes through. A line code (e.g. MO01) is mapped through
    the dim_org catalog owned by nhieu_line_noi (warm cache first, then its
    async loader). Zero or several matches -> None: never guess an id."""
    if isinstance(line_code, bool):
        return None
    if isinstance(line_code, int):
        return line_code
    text = str(line_code or "").strip()
    if not text:
        return None
    if text.lstrip("-").isdigit():
        return int(text)
    try:
        import time as _time_shift

        from app.planner import nhieu_line_noi as _nl_shift
    except Exception:
        return None
    rows = None
    try:
        hit = _nl_shift._PK_CACHE.get(factory_code)
        if hit and hit[0] > _time_shift.monotonic():
            rows = hit[1]
    except Exception:
        rows = None
    if rows is None:
        try:
            rows = _run_coro_sync(lambda: _nl_shift.nap_danh_muc_line_pk(factory_code))
        except _auth_plan.LOI_KHAI_BAO:  # R4 (BAI 54 v5): declaration errors surface, never swallowed
            raise
        except Exception:
            return None
    return _line_id_from_catalog_rows(rows, text)


def _line_id_from_catalog_rows(rows, text):
    """The single line_id whose line_code equals text, or None when the
    catalog gives zero or several ids: never guess an id."""
    ids = {r.get("line_id") for r in (rows or [])
           if isinstance(r, dict) and str(r.get("line_code") or "") == text
           and r.get("line_id") is not None}
    if len(ids) != 1:
        return None
    return ids.pop()


async def _shift_line_id_async(factory_code, line_code):
    """Async twin of _shift_line_id for the async request path: the catalog
    loader is awaited directly, so the event loop is never blocked waiting
    for a worker thread. Same mapping rule and same R4 behaviour."""
    if isinstance(line_code, bool):
        return None
    if isinstance(line_code, int):
        return line_code
    text = str(line_code or "").strip()
    if not text:
        return None
    if text.lstrip("-").isdigit():
        return int(text)
    try:
        import time as _time_shift

        from app.planner import nhieu_line_noi as _nl_shift
    except Exception:
        return None
    rows = None
    try:
        hit = _nl_shift._PK_CACHE.get(factory_code)
        if hit and hit[0] > _time_shift.monotonic():
            rows = hit[1]
    except Exception:
        rows = None
    if rows is None:
        try:
            rows = await _nl_shift.nap_danh_muc_line_pk(factory_code)
        except _auth_plan.LOI_KHAI_BAO:  # R4 (BAI 54 v5): declaration errors surface, never swallowed
            raise
        except Exception:
            return None
    return _line_id_from_catalog_rows(rows, text)


def load_shift_calendar_rows(factory_code, line_code, work_date):
    """Calendar rows for one (factory, line, workday) through dw_reader.
    Returns None when no calendar reader has landed yet (the gate then keeps
    the old B70a block verbatim). A synchronous reader named
    shift_calendar_rows(factory_code, line_code, work_date_iso) wins when
    present; otherwise the G2 reader shift_calendar(factory, line_id,
    work_date) is bridged: the ISO work date becomes a date, the line key
    becomes the integer line_id, and the coroutine is driven synchronously.
    Any bridge failure returns "__loader_failed__" (the gate then keeps the
    block and asks again) instead of guessing a frame."""
    try:
        from app.adapters import dw_reader as _dw_shift
    except Exception:
        return None
    sync_reader = getattr(_dw_shift, "shift_calendar_rows", None)
    if callable(sync_reader):
        try:
            return sync_reader(factory_code, line_code, work_date)
        except _auth_plan.LOI_KHAI_BAO:  # R4 (BAI 54 v5): declaration errors surface, never swallowed
            raise
        except Exception:
            return "__loader_failed__"
    async_reader = getattr(_dw_shift, "shift_calendar", None)
    if not callable(async_reader):
        return None
    try:
        from datetime import date as _date_shift

        day = _date_shift.fromisoformat(str(work_date)[:10])
    except (TypeError, ValueError):
        return "__loader_failed__"
    line_id = _shift_line_id(factory_code, line_code)
    if line_id is None:
        return "__loader_failed__"
    try:
        return _run_coro_sync(lambda: async_reader(factory_code, line_id, day))
    except _auth_plan.LOI_KHAI_BAO:  # R4 (BAI 54 v5): declaration errors surface, never swallowed
        raise
    except Exception:
        return "__loader_failed__"


async def load_shift_calendar_rows_async(factory_code, line_code, work_date):
    """Async twin of load_shift_calendar_rows for the async request path.
    The G2 warehouse reader and the dim_org catalog loader are awaited
    directly on the caller's loop; no worker thread and no sync-to-async
    bridge ever blocks the event loop. Same return contract: rows, None
    when no calendar reader has landed, or "__loader_failed__"."""
    try:
        from app.adapters import dw_reader as _dw_shift
    except Exception:
        return None
    sync_reader = getattr(_dw_shift, "shift_calendar_rows", None)
    if callable(sync_reader):
        try:
            return sync_reader(factory_code, line_code, work_date)
        except _auth_plan.LOI_KHAI_BAO:  # R4 (BAI 54 v5): declaration errors surface, never swallowed
            raise
        except Exception:
            return "__loader_failed__"
    async_reader = getattr(_dw_shift, "shift_calendar", None)
    if not callable(async_reader):
        return None
    try:
        from datetime import date as _date_shift

        day = _date_shift.fromisoformat(str(work_date)[:10])
    except (TypeError, ValueError):
        return "__loader_failed__"
    line_id = await _shift_line_id_async(factory_code, line_code)
    if line_id is None:
        return "__loader_failed__"
    try:
        return await async_reader(factory_code, line_id, day)
    except _auth_plan.LOI_KHAI_BAO:  # R4 (BAI 54 v5): declaration errors surface, never swallowed
        raise
    except Exception:
        return "__loader_failed__"


def _shift_question_setup(texts, tool_plan=None, saved_ctx=None, route=None, factory_code=None):
    """First half of the shift resolution, shared by the sync and async
    entry points: pick the specific-shift candidate, its selector, its
    workday, its line and its factory. Returns (final, ctx): final is a
    complete result dict when no calendar load may happen (ctx is None);
    otherwise ctx is (out, selector, work_date, line, factory) and the
    caller loads the calendar rows, sync or async as its path requires."""
    base = {"status": "not_applicable", "selector": None, "work_date": None,
            "line": None, "frame": None, "loader_used": False}
    candidates = [texts] if isinstance(texts, str) else [c for c in (texts or []) if isinstance(c, str)]
    question = None
    for candidate in candidates:
        if dau_hieu_ca.loai_ca(candidate) != dau_hieu_ca.CA_CU_THE:
            continue
        if _chan_vi_ca(candidate, tool_plan, saved_ctx or {}, route) is None:
            continue
        question = candidate
        break
    if question is None:
        return base, None
    selector = shift_selector_for_question(question)
    work_date = _shift_work_date(question, selector) if selector else None
    args = (tool_plan or {}).get("args") if isinstance(tool_plan, dict) else None
    line = args.get("line") if isinstance(args, dict) and args.get("line") else None
    if not line:
        match = _re_shift.search(r"\b[A-Z]{2,}[0-9]{2,}\b", str(question or "").upper())
        line = match.group(0) if match else None
    raw_factory = _resolve_turn_factory(tool_plan, (saved_ctx or {}).get("factory_code"), factory_code)
    try:
        from app.planner.factory_registry import api_code as _api_code_shift

        factory = _api_code_shift(raw_factory) if raw_factory else None
    except Exception:
        factory = str(raw_factory).strip().upper() if raw_factory else None
    out = dict(base, selector=selector, work_date=work_date, line=line)
    if selector is None or work_date is None or not line or not factory:
        out["status"] = "ambiguous"
        return out, None
    return None, (out, selector, work_date, line, factory)


def _shift_resolution_from_rows(out, selector, work_date, line, factory, rows,
                                prev_day_has_calendar=None, next_day_has_calendar=None,
                                day_start=None):
    """Second half of the shift resolution, shared by the sync and async
    entry points: turn already-loaded calendar rows into the gate result.
    Law C (GS E719): when the caller also read the Factory Configuration
    day start (`day_start`, the (hour, source) pair of
    dem_serial_service.factory_day_start) and the day after the work
    date has no calendar, the next day's K1 start is passed to the
    resolver so the last shift stops at its own end instead of counting
    over the K1 window. A caller that read no factory configuration
    passes nothing (the default) and the owner law of 31/10 is unchanged."""
    out["loader_used"] = True
    try:
        from app.planner import shift_frame as _sf_shift

        effective_line = line
        row_line_ids = {r.get("line_id") for r in (rows or [])
                        if isinstance(r, dict) and r.get("line_id") is not None}
        if line not in row_line_ids and len(row_line_ids) == 1:
            # The loader already scoped the rows to one line (the warehouse
            # reader filters by integer line_id while the question names the
            # line by code): use that single id for the resolver's second
            # pass instead of dropping every row on a code/id mismatch.
            effective_line = next(iter(row_line_ids))
        k1_next = _sf_shift.law_c_k1_start(day_start, rows or [], work_date,
                                           next_day_has_calendar=next_day_has_calendar,
                                           factory_code=factory, line_id=effective_line)
        resolved = _sf_shift.resolve_shift_frame(rows or [], work_date=work_date, selector=selector,
                                                 factory_code=factory, line_id=effective_line,
                                                 prev_day_has_calendar=prev_day_has_calendar,
                                                 next_day_has_calendar=next_day_has_calendar,
                                                 next_day_k1_start=k1_next)
    except Exception:
        out["status"] = "ambiguous"
        return out
    out["status"] = resolved.get("status") or "ambiguous"
    if out["status"] == "ok":
        out["frame"] = {"shift": resolved.get("shift"),
                        "start": resolved["start"].isoformat() if resolved.get("start") else None,
                        "end": resolved["end"].isoformat() if resolved.get("end") else None,
                        "work_date": work_date}
    return out


def _shift_neighbor_dates(work_date):
    """(previous, next) ISO dates around a work date, or (None, None)
    when the work date does not parse."""
    try:
        from datetime import date as _date_shift
        from datetime import timedelta as _delta_shift

        day = _date_shift.fromisoformat(str(work_date)[:10])
    except (TypeError, ValueError):
        return None, None
    return (day - _delta_shift(days=1)).isoformat(), (day + _delta_shift(days=1)).isoformat()


def _shift_rows_with_neighbors(rows, rows_prev, rows_next):
    """Combine one workday's calendar rows with its neighbours' rows.

    Returns (combined_rows, prev_day_has_calendar, next_day_has_calendar):
    a neighbour day that was loaded and returned rows has a calendar, a
    loaded day that returned none has none, and a neighbour that could
    not be loaded (None / "__loader_failed__") stays unknown (None) so
    the resolver invents no bound from it. Only the default loader path
    loads neighbours; a custom rows_loader keeps its one-call contract."""
    combined = list(rows or [])
    flags = []
    for extra in (rows_prev, rows_next):
        if isinstance(extra, list):
            combined.extend(extra)
            flags.append(bool(extra))
        else:
            flags.append(None)
    return combined, flags[0], flags[1]


def resolve_shift_for_question(texts, tool_plan=None, saved_ctx=None, route=None, factory_code=None, rows_loader=None):
    """Resolve the frame for a specific-shift question. texts may be one
    question or the gate list (original + rewritten). Status is "ok" |
    "no_calendar" | "ambiguous" | "not_applicable". "not_applicable"
    covers non-shift questions, split-by-shift questions and questions the
    existing gate already lets through. No loader call happens when the
    selector, workday, factory or line is missing. Synchronous entry
    point for synchronous callers; the async request path uses
    resolve_shift_for_question_async so it never blocks its loop."""
    final, ctx = _shift_question_setup(texts, tool_plan, saved_ctx, route, factory_code)
    if ctx is None:
        return final
    out, selector, work_date, line, factory = ctx
    loader = rows_loader if rows_loader is not None else load_shift_calendar_rows
    try:
        rows = loader(factory, line, work_date)
    except _auth_plan.LOI_KHAI_BAO:  # R4 (BAI 54 v5): declaration errors surface, never swallowed
        raise
    except Exception:
        out["status"] = "ambiguous"
        out["loader_used"] = True
        return out
    if rows is None and rows_loader is None:
        out["status"] = "ambiguous"
        return out
    if rows == "__loader_failed__":
        out["status"] = "ambiguous"
        out["loader_used"] = True
        return out
    if rows_loader is None:
        prev_iso, next_iso = _shift_neighbor_dates(work_date)
        try:
            rows_prev = loader(factory, line, prev_iso) if prev_iso else None
            rows_next = loader(factory, line, next_iso) if next_iso else None
        except _auth_plan.LOI_KHAI_BAO:  # R4 (BAI 54 v5): declaration errors surface, never swallowed
            raise
        except Exception:
            rows_prev, rows_next = None, None
        rows, prev_flag, next_flag = _shift_rows_with_neighbors(rows, rows_prev, rows_next)
        return _shift_resolution_from_rows(out, selector, work_date, line, factory, rows,
                                           prev_day_has_calendar=prev_flag,
                                           next_day_has_calendar=next_flag)
    return _shift_resolution_from_rows(out, selector, work_date, line, factory, rows)


async def resolve_shift_for_question_async(texts, tool_plan=None, saved_ctx=None, route=None, factory_code=None, rows_loader=None, day_start=None, svc=None, token=None):
    """Async twin of resolve_shift_for_question for the async request
    path: the default calendar load is awaited through
    load_shift_calendar_rows_async, and a custom rows_loader must be an
    async callable (it is awaited directly). The event loop is never blocked on a
    worker thread for a shift-calendar read.

    Law C wiring (GS E722): when the caller hands over the request's MES
    service (`svc`) and no day start was read yet, the Factory
    Configuration day start is read exactly once here, through
    dem_serial_service.factory_day_start, and passed on to
    _shift_resolution_from_rows. Any failure of that auxiliary read (or
    no service at all) leaves `day_start` as None, which is the old
    behaviour: no K1 bound is passed and the owner law of 31/10 stands.
    The synchronous twin never reads a service: its day start stays None."""
    final, ctx = _shift_question_setup(texts, tool_plan, saved_ctx, route, factory_code)
    if ctx is None:
        return final
    out, selector, work_date, line, factory = ctx
    if day_start is None and svc is not None:
        _memo_shift = _TURN_DAY_START_MEMO.get()
        if _memo_shift is not None and _memo_shift.get("pair") is not None:
            # E904: this turn's wiring already read the config once.
            day_start = _memo_shift["pair"]
        else:
            try:
                from app.adapters import dem_serial_service as _dss_shift

                day_start = await _dss_shift.factory_day_start(svc, factory, token)
            except _auth_plan.LOI_KHAI_BAO:  # R4/R6 (BAI 54 v5): declaration errors surface, only re-raised
                raise
            except Exception:  # noqa: BLE001 - auxiliary config read: failure keeps the old behaviour
                day_start = None
    try:
        if rows_loader is not None:
            rows = await rows_loader(factory, line, work_date)
        else:
            rows = await load_shift_calendar_rows_async(factory, line, work_date)
    except _auth_plan.LOI_KHAI_BAO:  # R4 (BAI 54 v5): declaration errors surface, never swallowed
        raise
    except Exception:
        out["status"] = "ambiguous"
        out["loader_used"] = True
        return out
    if rows is None and rows_loader is None:
        out["status"] = "ambiguous"
        return out
    if rows == "__loader_failed__":
        out["status"] = "ambiguous"
        out["loader_used"] = True
        return out
    if rows_loader is None:
        prev_iso, next_iso = _shift_neighbor_dates(work_date)
        try:
            rows_prev = await load_shift_calendar_rows_async(factory, line, prev_iso) if prev_iso else None
            rows_next = await load_shift_calendar_rows_async(factory, line, next_iso) if next_iso else None
        except _auth_plan.LOI_KHAI_BAO:  # R4 (BAI 54 v5): declaration errors surface, never swallowed
            raise
        except Exception:
            rows_prev, rows_next = None, None
        rows, prev_flag, next_flag = _shift_rows_with_neighbors(rows, rows_prev, rows_next)
        return _shift_resolution_from_rows(out, selector, work_date, line, factory, rows,
                                           prev_day_has_calendar=prev_flag,
                                           next_day_has_calendar=next_flag,
                                           day_start=day_start)
    return _shift_resolution_from_rows(out, selector, work_date, line, factory, rows,
                                       day_start=day_start)


def apply_shift_frame_to_tool_plan(tool_plan, resolution):
    """Replace the day period in a query plan with a resolved shift frame.
    The date range covers the frame dates (a night frame spans two calendar
    dates); the exact timestamps ride in "shift_frame" for the query layer,
    so a date-only plan can never silently widen to a whole day."""
    if not isinstance(tool_plan, dict) or not isinstance(resolution, dict):
        return False
    if resolution.get("status") != "ok" or not isinstance(resolution.get("frame"), dict):
        return False
    frame = dict(resolution["frame"])
    if not frame.get("start") or not frame.get("end"):
        return False
    args = tool_plan.get("args") if isinstance(tool_plan.get("args"), dict) else {}
    tool_plan["args"] = args
    args["from"] = str(frame["start"])[:10]
    args["to"] = str(frame["end"])[:10]
    args["shift_frame"] = frame
    tool_plan["shift_frame"] = frame
    return True


def shift_frame_note(resolution, locale):
    """User-facing note for a resolved frame, or for a failed resolution
    that consulted a calendar loader. Returns "" otherwise."""
    if not isinstance(resolution, dict):
        return ""
    from app.ai import khung_tra_loi as _ktl_shift

    if resolution.get("status") == "ok" and isinstance(resolution.get("frame"), dict):
        frame = resolution["frame"]
        def _fmt(v):
            return "%s %s/%s/%s" % (str(v)[11:16], str(v)[8:10], str(v)[5:7], str(v)[:4]) if v else ""
        work = resolution.get("work_date") or ""
        work_fmt = "%s/%s/%s" % (work[8:10], work[5:7], work[:4]) if len(work) == 10 else work
        return _ktl_shift.cau("shift_frame_note", locale, shift=frame.get("shift") or "",
                              start=_fmt(frame.get("start")), end=_fmt(frame.get("end")), work=work_fmt)
    if not resolution.get("loader_used"):
        return ""
    _work = resolution.get("work_date") or ""
    _work_fmt = "%s/%s/%s" % (_work[8:10], _work[5:7], _work[:4]) if len(_work) == 10 else _work
    if resolution.get("status") == "no_calendar":
        return _ktl_shift.cau("shift_no_calendar", locale, line=resolution.get("line") or "", work=_work_fmt)
    if resolution.get("status") == "ambiguous":
        return _ktl_shift.cau("shift_ambiguous", locale, line=resolution.get("line") or "", work=_work_fmt)
    return ""


def _needs_period_question(tool_plan, saved_ctx=None, time_result=None, text="", rewritten="") -> bool:
    """Cau hoi du lieu ma KHONG co moc thoi gian nao -> phai hoi lai. E138-R5C D2: chi doc phieu (time_result /
    args.from/to / khung.thoi_gian); phieu thieu truong -> hoi lai, khong doan, khong doc lai cau tho. args.from/to
    la moc code tinh tu khung (doi_moc / ke thua), khong phai ky LLM tu dien."""
    kind = str(tool_plan.get("kind") or "").strip().lower() if isinstance(tool_plan, dict) else ""
    tr = time_result if isinstance(time_result, dict) else (tool_plan.get("time_result") if isinstance(tool_plan, dict) and isinstance(tool_plan.get("time_result"), dict) else {})
    if tr.get("hoi_lai") and kind not in ("chat", "about_result"):
        return True
    if tr.get("from") and tr.get("to") and not tr.get("hoi_lai"):
        return False
    args = tool_plan.get("args") if isinstance(tool_plan, dict) and isinstance(tool_plan.get("args"), dict) else {}
    if args.get("from") and args.get("to"):
        return False
    if isinstance(args.get("time_window"), dict):
        return False                       # cua so bieu tuong dau_ca-het_ca: da co ky (32r)
    khung = tool_plan.get("khung") if isinstance(tool_plan, dict) and isinstance(tool_plan.get("khung"), dict) else {}
    tg = khung.get("thoi_gian") if isinstance(khung.get("thoi_gian"), dict) else None
    if isinstance(tg, dict) and tg.get("kieu") not in (None, "", "khong_co"):
        if tg.get("kieu") == "khong_ro" or tg.get("loi"):
            return True
        return False                       # khung cu the (ke ca cua so bieu tuong dau_ca-het_ca): da co ky
    # GS E784: a status metric (ontology metrics.<name>.period_optional)
    # needs no period: a ticket that explicitly states no period (kieu
    # khong_co) and asks only such metrics never asks the period. The
    # decision reads the ticket fields (khung.chi_so) only, never the
    # question wording. Other metrics of the same tool (e.g. plan_qty on
    # nhap_kho) still ask.
    if isinstance(tg, dict) and tg.get("kieu") == "khong_co":
        _asked = khung.get("chi_so") if isinstance(khung.get("chi_so"), list) else []
        if _asked and all(isinstance(_m, str) and _m.strip() in _PERIOD_OPTIONAL_METRICS for _m in _asked):
            return False
    if tool_plan is None:
        return True  # E158: no ticket -> no time anchor on record -> ask the period, never reach the data step
    sc = saved_ctx or {}
    if sc.get("last_time_from") and sc.get("last_time_to"):
        return False                       # cau tiep noi: ke thua ky dang xem
    ent = tool_plan.get("entity") if kind == "data" else None
    if not ent or ent in _PERIOD_OPTIONAL_ENTITIES:
        return False
    return True


# --- GS E940 C2 V2: two non-contiguous periods run as two single-period runs ---
# V1 (in the root) resolves the pair onto plan['hai_ky'] =
# [{'from', 'to'}, {'from', 'to'}] while thoi_gian still asks back. The
# helpers below are the run point of V2: they validate that pair, decide
# whether the plan's tool is a one-period figure tool at all, build the
# single-period plan of one element (same plan, only from/to changed),
# and join the two single-period answers. Nothing here reads the
# question text; every fact comes from the plan itself.

def hai_ky_ranges_of(tool_plan):
    """The plan's hai_ky pair as [{'from', 'to'}, {'from', 'to'}], or None
    when the pair is not exactly two well-formed ranges (each a dict with
    a real from/to date pair, from <= to). Any other shape keeps the base
    behaviour byte for byte (the period ask-back)."""
    if not isinstance(tool_plan, dict):
        return None
    hk = tool_plan.get("hai_ky")
    if not isinstance(hk, list) or len(hk) != 2:
        return None
    from datetime import date as _date
    out = []
    for el in hk:
        if not isinstance(el, dict):
            return None
        f, t = str(el.get("from") or "")[:10], str(el.get("to") or "")[:10]
        try:
            df, dt_ = _date.fromisoformat(f), _date.fromisoformat(t)
        except ValueError:
            return None
        if df > dt_:
            return None
        out.append({"from": f, "to": t})
    return out


def hai_ky_applies(tool_plan):
    """The validated hai_ky pair when this plan may run as two runs, else
    None. The tool must be a data tool that answers one period with
    figures: that is read from the places the code already uses to know a
    tool takes a period -- the tool registry entry of the plan's tool
    (tool_selector.tool_by_name: a figure tool declares its metrics) and
    the period-optional entity set behind _needs_period_question
    (ontology entities.<name>.period_optional). A tool with no period
    (catalogue, configuration) never applies, so its turns stay byte for
    byte as on the root. No tool name is written here."""
    ranges = hai_ky_ranges_of(tool_plan)
    if ranges is None:
        return None
    if not isinstance(tool_plan, dict) or tool_plan.get("kind") != "data":
        return None
    try:
        from app.planner import tool_selector as _ts_hk
        tool = _ts_hk.tool_by_name(str(tool_plan.get("tool") or ""))
    except Exception:  # noqa: BLE001 - no registry readable -> keep the ask-back
        return None
    if not isinstance(tool, dict):
        return None
    entity = str(tool_plan.get("entity") or tool.get("entity") or "")
    if not entity or entity in _PERIOD_OPTIONAL_ENTITIES:
        return None
    khung = tool_plan.get("khung") if isinstance(tool_plan.get("khung"), dict) else {}
    asked = khung.get("chi_so") if isinstance(khung.get("chi_so"), list) else []
    if not tool.get("metrics") and not asked:
        return None
    return ranges


def _hai_ky_period_unit(period_range):
    """The time dimension a hai_ky element's own period already carries:
    'year' for Jan 1..Dec 31 of one year, 'quarter' for an aligned
    quarter, 'month' for the 1st..last day of one month, else None. The
    dimension is read from the range itself, never from the question."""
    import calendar as _cal_hk
    from datetime import date as _date_hk
    try:
        f = _date_hk.fromisoformat(str(period_range.get("from") or "")[:10])
        t = _date_hk.fromisoformat(str(period_range.get("to") or "")[:10])
    except (ValueError, AttributeError):
        return None
    if f == _date_hk(f.year, 1, 1) and t == _date_hk(f.year, 12, 31):
        return "year"
    if f.year == t.year and f.month == t.month and f.day == 1 and t.day == _cal_hk.monthrange(t.year, t.month)[1]:
        return "month"
    if f.month in (1, 4, 7, 10) and f.day == 1 and t.year == f.year and t.month == f.month + 2 and t.day == _cal_hk.monthrange(t.year, t.month)[1]:
        return "quarter"
    return None


def hai_ky_single_plan(tool_plan, period_range):
    """The single-period plan of one hai_ky element: a deep copy of the
    plan with only the period changed (args from/to and time_result carry
    the element's range; the frame's thoi_gian becomes the ky_lich frame
    of that range, the same shape an inherited single period takes in
    multi_metric_prior_frame). The hai_ky pair itself is dropped, so the
    run can never recurse into two runs again. The dimension that
    duplicates the element's own period unit (month for a one-month
    element, quarter, year) is dropped from the run's group_by and from
    the frame's chieu: one period is one value of that dimension, so
    grouping by it would split one run into one row per period again.
    Every other dimension (line, ...) stays."""
    import copy as _copy_hk
    plan = _copy_hk.deepcopy(tool_plan)
    plan.pop("hai_ky", None)
    args = plan.get("args") if isinstance(plan.get("args"), dict) else {}
    args = dict(args)
    args["from"], args["to"] = period_range["from"], period_range["to"]
    args.pop("time_window", None)
    plan["args"] = args
    plan["time_result"] = {"from": period_range["from"], "to": period_range["to"]}
    khung = plan.get("khung") if isinstance(plan.get("khung"), dict) else {}
    khung = dict(khung)
    khung.pop("hai_ky", None)
    khung["thoi_gian"] = {"kieu": "ky_lich", "from": period_range["from"], "to": period_range["to"]}
    plan["khung"] = khung
    _unit_hk = _hai_ky_period_unit(period_range)
    if _unit_hk is not None:
        _gb_hk = args.get("group_by")
        if isinstance(_gb_hk, list):
            args["group_by"] = [g for g in _gb_hk if str(g) != _unit_hk]
        elif isinstance(_gb_hk, str) and _gb_hk == _unit_hk:
            args["group_by"] = []
        _ch_hk = khung.get("chieu")
        if isinstance(_ch_hk, list):
            khung["chieu"] = [c for c in _ch_hk if str(c) != _unit_hk]
        elif isinstance(_ch_hk, str) and _ch_hk == _unit_hk:
            khung["chieu"] = []
    return plan


def hai_ky_join_answers(texts):
    """The V2 answer: the two single-period answers in period order,
    separated by one blank line. No new sentence key, no difference
    figure (that is V3)."""
    return "\n\n".join(str(t) for t in texts)


async def hai_ky_run_two_outcomes(tool_plan, run_one):
    """The ONE place a hai_ky plan runs as two single-period runs (V2).

    run_one(single_plan) is the existing single-period run path (the same
    callable a one-period question uses). Returns None when the plan does
    not apply (no valid pair / no-period tool): the caller then keeps the
    base ask-back byte for byte and run_one is never called. Otherwise a
    list of (single_plan, result, error) in period order, exactly one of
    result / error set per run: the two runs are symmetric, a run that
    raises (MES error, transport error, no data, any other failure) keeps
    its own error and the other run still runs. A declaration error
    (LOI_KHAI_BAO) is never captured: it surfaces as on the root."""
    ranges = hai_ky_applies(tool_plan)
    if ranges is None:
        return None
    outcomes = []
    for period_range in ranges:
        single = hai_ky_single_plan(tool_plan, period_range)
        try:
            outcomes.append((single, await run_one(single), None))
        except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): declaration errors surface, never swallowed
            raise
        except Exception as exc:  # noqa: BLE001 - one failed run keeps its own error, the other still answers
            outcomes.append((single, None, exc))
    return outcomes


async def hai_ky_run_two(tool_plan, run_one, error_text):
    """Run a hai_ky plan as exactly two single-period runs and join the
    two answer texts. Delegates the runs to hai_ky_run_two_outcomes (the
    single two-run path, also used by the real execution site); a failed
    run's text is error_text(exc, single_plan), the sentence that same
    failure produces when the period is asked alone."""
    outcomes = await hai_ky_run_two_outcomes(tool_plan, run_one)
    if outcomes is None:
        return None
    texts = [error_text(exc, single) if exc is not None else result
             for single, result, exc in outcomes]
    return hai_ky_join_answers(texts)


def hai_ky_context_updates(tool_plan, ranges):
    """Session-context updates of a two-run turn (GS E958 (i)): the turn
    record keeps BOTH period pairs, so a follow-up that names its own
    period ('and July?') inherits this turn's tool and filters from the
    same plan the runs used. last_frame carries the frame with its
    hai_ky pair, the channel multi-metric already uses for its frame;
    last_hai_ky carries the resolved ranges themselves."""
    khung = tool_plan.get("khung") if isinstance(tool_plan, dict) and isinstance(tool_plan.get("khung"), dict) else {}
    frame = dict(khung)
    frame["hai_ky"] = [dict(r) for r in ranges]
    return {"last_hai_ky": [dict(r) for r in ranges], "last_frame": frame}


def hai_ky_failed_run_text(exc, tool, locale, factory, user_token):
    """Text of one failed hai_ky run in a fast branch, as when its period is asked alone.

    A clarify exception (ScanClarify / HoiLai / KhongThay) carries its own
    fixed sentence; a transport failure is the MES-unreachable sentence;
    anything else is the generic two-run error sentence (the same
    classification the generic execution site uses for a failed run).
    """
    _text = getattr(exc, "text", None)
    if callable(_text):
        return _text(locale)
    if isinstance(exc, httpx.TransportError):
        return ktl.cau_loi_mes_unreachable(locale, factory)
    try:
        _sent, _kind = ktl.run_error_sentence(exc, tool, locale, bool(user_token), "", factory)
        return _sent
    except Exception:  # noqa: BLE001 - fall back to the plain error kind sentence
        return ktl.cau("multi_run_error", locale, ten=str(tool or ""), loi=ktl.cau("multi_run_error_detail", locale))


class _HaiKyFutureRun(Exception):
    """One hai_ky run whose period is entirely in the future: its part is
    the fixed future sentence (the same sentence that period gets when
    asked alone), never a MES call. The sentence itself is the message."""



def multi_metric_prior_frame(saved_ctx):
    """The prior frame the multi-metric path inherits its period from (1B-G6b-v3:
    extracted unchanged from the multi-metric block so it can be unit-tested).
    The saved last_frame (the multi-metric path's own full frame) wins whenever
    it is a dict; only when there is none does the saved last_time_from/to pair
    become a ky_lich period frame. last_scope_frame (the slim scope/display
    inheritance of ordinary data turns) is never read here: it has no thoi_gian."""
    saved = saved_ctx if isinstance(saved_ctx, dict) else {}
    if isinstance(saved.get("last_frame"), dict):
        return saved["last_frame"]
    if saved.get("last_time_from") and saved.get("last_time_to"):
        return {"thoi_gian": {"kieu": "ky_lich", "from": str(saved["last_time_from"]), "to": str(saved["last_time_to"])}}
    return None


# B53b1 (H13.2): "san luong theo line" -> Sun hoi ky -> nguoi dung chi tra "thang 8/2026". Truoc day luot sau
# B53b1 (H13.2): "san luong theo line" -> Sun hoi ky -> nguoi dung chi tra "thang 8/2026". Truoc day luot sau
# thanh cau moi khong chu de (raw_query nhom month). Luu cau cho trong Redis de luot chi-co-ky ghep lai.
CHO_KY_PREFIX = "cho_ky:"
# Cau tra loi "chi co ky" luon ngan; cau dai hon chac chan co noi dung khac (va khoi do regex tren chuoi dai)
_CHO_KY_LUU_TOI_DA = 2000


def _cho_ky_key(session_id, user_id=None) -> str | None:
    s = str(session_id or "")
    # session_id do client gui: chuoi la (Cc, xuong dong, qua dai) thi khong dung lam khoa Redis
    if not s or len(s) > 200 or not s.isprintable():
        return None
    # B53b2: session_id do client tu dat -> hai nguoi dung trung session_id se ghep nham cau cho cua nhau.
    # Co user_id thi gan vao khoa; thieu (hoac la) thi giu khoa cu de khong vo luong dang chay.
    # Ma hoa ca hai phan (':' -> %3A): khong thi user "a" + session "b:c" trung khoa voi user "a:b" + "c",
    # va khoa khong user "a:b" trung khoa user "a" + session "b".
    from urllib.parse import quote as _q
    u = str(user_id or "").strip()
    if u and len(u) <= 200 and u.isprintable():
        return CHO_KY_PREFIX + _q(u, safe="") + ":" + _q(s, safe="")
    return CHO_KY_PREFIX + _q(s, safe="")


def _cho_ky_ttl() -> int:
    from app.planner.context_manager import CONTEXT_STALE_HOURS

    try:
        h = float(CONTEXT_STALE_HOURS)
    except (TypeError, ValueError):
        h = 0.0
    # CONTEXT_STALE_HOURS <= 0 = ngu canh khong bao gio cu, nhung khoa Redis van phai het han -> mac dinh 8 gio
    if not (h > 0) or h > 24 * 30:
        h = 8.0
    return max(60, int(h * 3600))


# 1B.5: the regex readers that merged "hom qua" / "TMS" into the pending question (_chi_co_moc_thoi_gian,
# _chi_co_nha_may, _O_CHO_LAM_RO) are removed; the selector answers the ask_back turn from its HISTORY window.
# 1B.5 part 3: the writes of the pending question (_cho_lam_ro_luu / _cho_ky_luu) are removed too; only the key
# helpers stay, shared with the conversation-context key below.


# B53e234: ngu canh hoi thoai giua cac luot, MOT khoa Redis moi phien (+ user, cung cach ma hoa voi cho_ky):
#   locale — ngon ngu luot truoc: "why?" giua chuoi tieng Anh khong bi ha ve vi (H08.4);
#   top    — doi tuong Sun vua chi ra bang tra loi tat dinh: "may do" luot sau = may nay (H10.3/H10.4).
# Redis tat / loi / gia tri la -> {} va moi thu chay nhu cu.
NGU_CANH_PREFIX = "ngu_canh:"
# HAM-CHET V3A (GS E516): _THAM_CHIEU_* removed with _thay_tham_chieu, no production caller.


def _ngu_canh_key(session_id, user_id=None) -> str | None:
    k = _cho_ky_key(session_id, user_id)
    return NGU_CANH_PREFIX + k[len(CHO_KY_PREFIX):] if k else None


async def _ngu_canh_doc(key, cache) -> dict:
    if not key or cache is None:
        return {}
    try:
        v = await cache.get(key)
    except Exception:
        return {}
    return dict(v) if isinstance(v, dict) else {}


async def _ngu_canh_ghi(key, cache, nc) -> None:
    if not key or cache is None or not isinstance(nc, dict):
        return
    try:
        await cache.set(key, nc, ttl=_cho_ky_ttl())
    except Exception as e:
        logger.warning("[NguCanh] khong luu duoc: %s", _safe_err(e))


# B88 (chu SP H6): chat LLM nhan lich su hoi thoai — toi da 6 luot (12 tin), moi tin cat 600 ky tu.
CHAT_LICH_SU_LUOT = 6
CHAT_LICH_SU_KY_TU = 600


def _chat_lich_su(rows, cau_hien_tai=()) -> list:
    """Tin cu cua phien -> messages cho LLM (cu -> moi). Chi role user/assistant, noi dung chuoi khong rong, cat dai.
    Tin cuoi la cau nguoi dung TRUNG cau hien tai (luot nay da luu truoc khi goi chat) -> bo, khong gui hai lan.
    Dau vao hong (None / khong phai list / dong la) -> bo qua dong do, khong loi.
    E321-P1: an assistant message marked number_checked=False never went through the number gate, so its
    numbers are unverified — drop it instead of sending it to the LLM. A row without the mark (older callers
    and plain test rows) is kept; only recent_messages sets the mark. User messages are always kept."""
    out = []
    for m in rows if isinstance(rows, (list, tuple)) else []:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
            continue
        if m.get("role") == "assistant" and m.get("number_checked") is False:
            continue
        c = m.get("content")
        if not isinstance(c, str) or not c.strip():
            continue
        out.append((m["role"], c.strip()))
    hien_tai = {c.strip() for c in cau_hien_tai if isinstance(c, str)}
    if out and out[-1][0] == "user" and out[-1][1] in hien_tai:
        out.pop()
    return [{"role": r, "content": c if len(c) <= CHAT_LICH_SU_KY_TU else c[:CHAT_LICH_SU_KY_TU] + "…"}
            for r, c in out[-2 * CHAT_LICH_SU_LUOT:]]


def _top_hop_le(top) -> dict | None:
    """Top doc tu Redis la du lieu ngoai: chi nhan dung dang {loai, ma[, line, nha_may]} voi ma dang ma MES."""
    from app.ai.chi_ra_top import ma_doi_tuong_hop_le

    if not isinstance(top, dict) or top.get("loai") not in ("equipment", "line"):
        return None
    if not ma_doi_tuong_hop_le(top.get("ma")):
        return None
    out = {"loai": top["loai"], "ma": top["ma"]}
    for k in ("line", "nha_may"):
        if ma_doi_tuong_hop_le(top.get(k)):
            out[k] = top[k]
    return out


# HAM-CHET V3A (GS E516): _thay_tham_chieu removed, no production caller.


def _top_sau_luot_du_lieu(top_cu, top_moi, filters) -> dict | None:
    """Top sau mot luot CHAY DU LIEU: top moi (tra loi tat dinh) thang; khong co thi top cu chi con khi luot nay
    loc dung ma do (H10.3 'may TMS-022-0001 dung bao nhieu lan'). Doi chu de / nha may -> xoa, khong de 'may do' cua
    cau sau tro nham may cu (H09)."""
    if top_moi:
        return _top_hop_le(top_moi)
    top_cu = _top_hop_le(top_cu)
    if not top_cu or not isinstance(filters, dict):
        return None
    fac = str(filters.get("factoryCode") or "").strip().upper()
    if top_cu.get("nha_may") and fac and fac != top_cu["nha_may"].upper():
        return None
    ma = top_cu["ma"].upper()
    if top_cu["loai"] == "equipment":
        return top_cu if str(filters.get("equipmentCode") or "").strip().upper() == ma else None
    lc = filters.get("lineCodes") or ([filters["lineCode"]] if filters.get("lineCode") else [])
    lc = lc if isinstance(lc, list) else [lc]
    return top_cu if [str(x).strip().upper() for x in lc] == [ma] else None


async def _ngu_canh_luu_top(key, cache, nc, top, nha_may=None) -> None:
    """Ghi top (None = xoa) khi khac gia tri dang luu. nha_may cua ke hoach da chay bu khi bang khong co cot do."""
    if not isinstance(nc, dict):
        return
    top = _top_hop_le(top)
    if top and not top.get("nha_may") and nha_may:
        top = _top_hop_le(dict(top, nha_may=str(nha_may).strip().upper())) or top
    if (nc.get("top") or None) == top:
        return
    if top:
        nc["top"] = top
    else:
        nc.pop("top", None)
    await _ngu_canh_ghi(key, cache, nc)


def _time_expressions_find(text) -> dict | None:
    try:
        from app.planner import time_expressions as _te

        return _te.find(str(text or "")[:_CHO_KY_LUU_TOI_DA])
    except Exception:
        return None


def _bo_loc_quyet_dinh(factory, d_from, d_to) -> dict:
    """decision.filters cho cau tra loi khong chay planner (hoi lai, hoi ve bang cu): CHI gia tri da co, khong bia.
    Thieu -> bo khoa (eval / FE doc None), khong dien nha may mac dinh."""
    from datetime import date as _date

    from app.planner.scope_filters import is_factory_code

    out = {}
    fc = str(factory or "").strip().upper()
    if fc and is_factory_code(fc):
        out["factoryCode"] = fc
    try:
        a, b = _date.fromisoformat(str(d_from)[:10]), _date.fromisoformat(str(d_to)[:10])
        if a <= b:
            out["from"], out["to"] = a.isoformat(), b.isoformat()
    except (TypeError, ValueError):
        pass
    return out


# E201-5: the ask-back slot a clarify reply actually asks for, keyed by its source
# (or the profile field it asks for), in the turn_record / ask_back_reply slot
# vocabulary. The reply carries it as "missing" so the turn record names that slot
# instead of the ['period'] fallback. An unlisted key: no missing, old fallback.
_CLARIFY_MISSING = {
    "truy_vet_ma": "ma", "ten_goi": "ma", "ten_nhieu_loai": "ma", "model": "ma",
    "ma_go_mo_ho": "ma", "ma_go_khong_danh_muc": "ma", "ma_go_khong_kiem_duoc": "ma", "ma_go_nha_may_khac": "ma",
    "may_mo_ho": "may", "may_khong_thay": "may", "may": "may", "nhieu_line_hoi_lai": "line", "hoi_sau_line": "line", "line": "line",
    "period": "period", "period_future": "period", "factory": "factory", "missing_period": "period", "missing_factory": "factory", "khung_gio": "khung_gio"}


def _clarify_missing(source=None, field=None):
    slot = _CLARIFY_MISSING.get(str(field or source or "").strip().lower())
    return [slot] if slot else None


def _restore_pending_serial_objects(record, tool_plan, frame):
    """E622 (GS E608): restore the asked turn's objects into this frame.

    The dem_serial branch of _analyze_chinh calls this with the previous
    turn's record, this turn's plan and this turn's frame (which carries
    no doi_tuong of its own; the caller checks that). The decision is
    the adapters.serial_pending_objects.pending_objects contract: the
    previous turn asked back for a slot, this turn answers one of those
    slots (may, khung_gio via the frame thoi_gian, or factory via the
    frame nha_may_nguyen_van), same tool. Returns True when the frame
    received the objects. Only the record and the frame are read; the
    question text is never read.
    """
    from app.adapters.serial_pending_objects import pending_objects

    objs = pending_objects(record, tool_plan.get("tool") if isinstance(tool_plan, dict) else None, frame)
    if isinstance(objs, list) and objs:
        frame["doi_tuong"] = objs
        return True
    return False


async def _nha_may_co_quyen(fac_api: str, tool_plan) -> list:
    """Ma API cac nha may KHAC fac_api ma token nguoi hoi co quyen — mot cho duy nhat: thuc_the.nha_may_co_quyen
    (ca_nhan dung chung). Giu ten nay de test thay duoc o tang app. BAI 54 v5: nguoi hoi = khai bao, khong tham so."""
    from app.planner import thuc_the as tt

    args = (tool_plan.get("args") or {}) if isinstance(tool_plan, dict) else {}
    return await tt.nha_may_co_quyen(fac_api, args if isinstance(args, dict) else {})


def _tgm_rg(dong, locale):
    """B65-7c P3 (d): cat danh sach hoi lai dai (import muon: ten_goi_map nap yaml)."""
    from app.planner.ten_goi_map import rut_gon_dong
    return rut_gon_dong(dong, locale)



def _dat_nhieu_line_chung(out: dict, tool_plan, nlr) -> bool:
    """Shared multi-item setter, extracted from _kiem_ma_go without copying.

    Sets out["nhieu_line"] and rewrites the tool dimensions (dimension
    first, at most two dimensions), noting any dropped dimension the
    same way the old nested helper did. Returns True when the caller
    must return out immediately (ask-again).
    """
    if nlr.get("hoi"):
        out["hoi"] = ("nhieu_line_hoi_lai", nlr["hoi"], None)
        return True
    if nlr.get("lines"):
        out["nhieu_line"] = {"lines": nlr["lines"], "pk": nlr.get("pk") or {}, "danh_muc": nlr.get("danh_muc") or []}
        _a = tool_plan.get("args") if isinstance(tool_plan, dict) and isinstance(tool_plan.get("args"), dict) else None
        if _a is not None:
            _gb = [g for g in (_a.get("group_by") or []) if g != "line"] if isinstance(_a.get("group_by"), list) else []
            _moi = (["line"] + _gb)[:2]
            _rot = [g for g in _gb if g not in _moi]
            if _rot:
                from app.adapters import data_notes as _dn_gb

                _giu = ", ".join(str(g) for g in _moi if g != "line")
                _mat = ", ".join(str(g) for g in _rot)
                _dn_gb.ghi_cau("nlc_gom_line", giu=_giu, mat=_mat)
            _a["group_by"] = _moi
    return False


def _xu_ly_may_chung(may, tool_plan, locale, nm, ma_go, out) -> bool:
    """Shared machine handling, extracted from _kiem_ma_go without copying.

    The caller owns ``may`` ([{"ma", "ten"}]) and ``ma_go``; this helper
    only applies the old block: a tool that cannot filter by machine
    answers with the unsupported-machine question (True), a single
    machine becomes the machine filter, and several machines are removed
    from ``ma_go`` (False). Labels for other tools come from the tool
    registry, not from a hard-coded list.
    """
    if not may:
        return False
    from app.planner import thuc_the as _tt_may

    tool = None
    if isinstance(tool_plan, dict) and tool_plan.get("kind") == "data" and tool_plan.get("tool"):
        from app.planner.tool_selector import tool_by_name

        tool = tool_by_name(str(tool_plan["tool"])) or None
    if tool is not None and "equipment" not in [str(x) for x in (tool.get("group_by") or [])]:
        from app.planner.tool_selector import tools as _tools_m

        ten_m = ", ".join("**%s**%s" % (x["ma"], (" (%s)" % x["ten"]) if x["ten"] else "") for x in may)
        duoc = []
        for t in _tools_m():
            if "equipment" in [str(g) for g in (t.get("group_by") or [])]:
                entity = str(t.get("entity"))
                lp = _EVENT_ENTITY_LABELS.get(entity) or _DATA_ENTITY_LABELS.get(entity)
                if lp:
                    name = _label_for_locale("metric", entity, lp[0], lp[1], locale)
                    if name not in duoc:
                        duoc.append(name)
        cau = ktl.cau("may_chua_ho_tro", locale, ten=ten_m)
        if duoc:
            cau += ktl.cau("may_duoc_theo_may", locale, ds=", ".join(duoc))
        out["hoi"] = ("may_chua_ho_tro", cau, None)
        return True
    if len(may) == 1:
        ma_go[may[0]["ma"]] = _tt_may.KHOA_MAY
        if tool is not None and isinstance(tool_plan.get("args"), dict):
            tool_plan["args"]["equipment"] = may[0]["ma"]
    else:
        for x in may:
            ma_go.pop(x["ma"], None)
    return False


def _f51_level_of(node_type, b):
    """Map a node type spelling to a B level: KG spelling first, else itself."""
    if not isinstance(node_type, str):
        return None
    mapping = ((b or {}).get("kg") or {}).get("ten_loai_kg") or {}
    reverse = {v: k for k, v in mapping.items() if isinstance(k, str) and isinstance(v, str)}
    return reverse.get(node_type, node_type)


def _f51_parent_name(indexes, node_type, node_id, lowest_level, b):
    """Name of the nearest containment ancestor of a node at lowest_level.

    The walk uses only the containment edges of the KG indexes supplied
    (shape of dw_reader.kg_index), so the name comes from the KG, never
    from a hard-coded table. Empty when the index holds no such ancestor.
    """
    if not isinstance(indexes, dict):
        return ""
    nodes = {}
    parents = {}
    for index in indexes.values():
        if not isinstance(index, dict):
            continue
        for raw in index.get("nodes") or []:
            if isinstance(raw, dict) and raw.get("node_type") is not None and raw.get("node_id") is not None:
                nodes[(str(raw["node_type"]), str(raw["node_id"]))] = raw
        for edge in index.get("edges") or []:
            if not isinstance(edge, dict) or edge.get("rel") != "chua":
                continue
            parents[(str(edge.get("dst_type")), str(edge.get("dst_id")))] = (str(edge.get("src_type")), str(edge.get("src_id")))
    current = (str(node_type), str(node_id))
    seen = set()
    while current not in seen:
        seen.add(current)
        parent_key = parents.get(current)
        if parent_key is None:
            return ""
        parent = nodes.get(parent_key)
        if parent is None:
            return ""
        if _f51_level_of(parent.get("node_type"), b) == lowest_level:
            return str(parent.get("name") or parent.get("code") or "")
        current = parent_key
    return ""


def _f51_blocked_text(blocked, locale):
    """One blocked line per (metric, node), from the shared templates."""
    lines = []
    for entry in blocked or []:
        if not isinstance(entry, dict):
            continue
        lines.append(ktl.cau("frame_51_blocked", locale, metric=str(entry.get("metric") or ""),
                              level=str(entry.get("level") or ""),
                              parent=str(entry.get("parent_name") or entry.get("level") or "")))
    return "\n".join(lines)


async def _frame_51_plan(frame, resolved, indexes, b, loc, sentence_factory, tool_plan):
    """MUSE-51-G3 frame plan (design 5.1 section 3.5), computed lazily.

    frame_scope is imported here, never at module level, so the flag-off
    path never loads it. The caller owns the mode: bat answers from this
    plan, bong only logs it. None when the frame has no metrics. The
    counters live on the frame_scope module itself (frame_scope.py is not
    edited here, so they are created on first import when absent).
    """
    import fnmatch

    from app.planner import frame_scope as _fs51

    metrics = []
    for metric in (frame.get("chi_so") or []) if isinstance(frame, dict) else []:
        if isinstance(metric, str) and metric and metric not in metrics:
            metrics.append(metric)
    if not metrics:
        return None
    counters = getattr(_fs51, "COUNTERS", None)
    if not isinstance(counters, dict):
        counters = {"runs": 0, "blocked": 0, "unknown": 0, "factories": 0}
        _fs51.COUNTERS = counters
    nodes = []
    for entry in resolved or []:
        if isinstance(entry, dict) and entry.get("node_type") is not None:
            nodes.append({"node_type": entry.get("node_type"), "node_id": entry.get("node_id"), "ancestors": entry.get("ancestors")})
    scope = _fs51.check(metrics, nodes, b, loc)
    blocked = []
    for entry in scope.get("blocked") or []:
        if not isinstance(entry, dict):
            continue
        lowest = [x for x in (entry.get("lowest") or []) if isinstance(x, str)]
        level, parent_name = (lowest[0] if lowest else ""), ""
        orig_type = entry.get("level")
        for node in nodes:
            if str(node.get("node_id")) == str(entry.get("node_id")):
                orig_type = node.get("node_type")
                break
        for candidate in lowest:
            found = _f51_parent_name(indexes, orig_type, entry.get("node_id"), candidate, b)
            if found:
                level, parent_name = candidate, found
                break
        blocked.append({"metric": entry.get("metric"), "node_id": entry.get("node_id"), "level": level, "parent_name": parent_name, "reason": entry.get("reason")})
    codes = [c for c in ((frame.get("nha_may") or []) if isinstance(frame, dict) else []) if isinstance(c, str) and c]
    hq = b.get("hq") if isinstance(b, dict) else None
    hq_code = hq.get("ma") if isinstance(hq, dict) else None
    patterns = [p for p in (hq.get("bo_ma_nha_may") or []) if isinstance(p, str)] if isinstance(hq, dict) else []
    factories, denied = [], []
    if hq_code and hq_code in codes:
        permitted = await _nha_may_co_quyen(sentence_factory, tool_plan) if sentence_factory else []
        candidates = ([sentence_factory] if sentence_factory else []) + [c for c in (permitted or []) if isinstance(c, str)]
        for candidate in candidates:
            if candidate and candidate not in factories and not any(fnmatch.fnmatchcase(candidate, pattern) for pattern in patterns):
                factories.append(candidate)
        # MUSE-51-G3-FIX N1: like the multi-code branch below, the HQ branch
        # must state the factories it drops. Denied = every live factory
        # from factory_registry, except pattern-excluded codes, that the
        # requester does not reach (factories above, compared by API code,
        # since candidates may carry routing keys such as TMS).
        try:
            from app.planner.factory_registry import api_code as _api_code_f51
            from app.planner.factory_registry import live_factories as _live_f51

            _have_f51 = {_api_code_f51(f) for f in factories if isinstance(f, str) and f}
            for _live_f51 in _live_f51():
                _code_f51 = _api_code_f51(_live_f51)
                if _code_f51 and not any(fnmatch.fnmatchcase(_code_f51, pattern) for pattern in patterns) and _code_f51 not in _have_f51 and _code_f51 not in denied:
                    denied.append(_code_f51)
        except Exception as _e_f51:
            logger.warning("[F51] live factories unavailable for denied list: %s", type(_e_f51).__name__)
    elif len(codes) > 1:
        permitted = await _nha_may_co_quyen(sentence_factory, tool_plan) if sentence_factory else []
        permitted = [c for c in (permitted or []) if isinstance(c, str)]
        for code in codes:
            if code == sentence_factory or code in permitted:
                if code not in factories:
                    factories.append(code)
            elif code not in denied:
                denied.append(code)
    elif codes:
        factories = list(codes)
    elif sentence_factory:
        factories = [sentence_factory]
    counters["runs"] = counters.get("runs", 0) + len(scope.get("runs") or [])
    counters["blocked"] = counters.get("blocked", 0) + len(blocked)
    counters["unknown"] = counters.get("unknown", 0) + len(scope.get("unknown") or [])
    counters["factories"] = counters.get("factories", 0) + len(factories)
    return {"runs": scope.get("runs") or [], "blocked": blocked, "unknown": scope.get("unknown") or [], "factories": factories, "denied": denied, "metrics": metrics}


def _filter_value_candidates(value) -> list:
    """Text candidates of one response cell for a filter-value check.

    A cell may be a plain code, an object carrying its own code / name, or
    a list of those; anything else yields no candidate.
    """
    if isinstance(value, dict):
        out = []
        for field in ("code", "name"):
            inner = value.get(field)
            if isinstance(inner, (str, int)) and str(inner).strip():
                out.append(str(inner))
        return out
    if isinstance(value, (list, tuple)):
        out = []
        for item in value:
            out.extend(_filter_value_candidates(item))
        return out
    if isinstance(value, (str, int)) and str(value).strip():
        return [str(value)]
    return []


def _unchecked_filter_status(rows, code, columns) -> str:
    """GS E249 (3): verify one unchecked filter against the turn's own rows.

    Returns "no_column" when a row carries none of the configured columns
    (or a column without a readable value), "mismatch" when a checked row
    value differs from the typed code, and "matched" when every row
    matches. A row is read through the first configured column that
    carries a value. Comparison uses the code normalisation the catalogue
    code already applies elsewhere: strip, then upper-case.
    """
    wanted = str(code or "").strip().upper()
    for row in rows:
        if not isinstance(row, dict):
            return "no_column"
        candidates = []
        for column in columns:
            if column in row:
                candidates = _filter_value_candidates(row.get(column))
                if candidates:
                    break
        if not candidates:
            return "no_column"
        if not any(candidate.strip().upper() == wanted for candidate in candidates):
            return "mismatch"
    return "matched"


async def _kiem_ma_go(user_input: str, factory: str | None, tool_plan, chon, locale) -> dict:
    """B65-7 luot 2 (hoi thoai 1860 / 1861; luat chu SP 16/10 "Ma nguoi dung go va cau tra loi rong").

    Ma / ten may nguoi dung go -> KIEM trong danh muc kho tung loai (line, model / vat tu, may, cong doan) cua nha
    may cau / ngu canh roi moi chon bo loc; khong doan loai theo hinh dang ma. Tra dict:
      "ma_go": {ma: khoa bo loc} cho planner._ap_ma_go; "kq": ket qua phan_loai_ma_go (cau rong dung "khong_thay");
      "hoi": (nguon, cau, name_options | None) khi phai hoi lai / noi chua ho tro (noi goi tra luon, 0 planner).
    Kho loi / danh muc rong / nha may chua ro -> {} (giu hanh vi cu). Khong chac -> khong hanh dong.
    """
    from app.planner import thuc_the as tt
    from app.planner import nhieu_line_noi as nl_noi

    from app.adapters import dw_reader

    out: dict = {}
    fc = str(factory or "").strip()
    # G3 runs before the warehouse-enabled gate below: the new path reads
    # its index through kg_index itself (which raises DwUnavailable when
    # the warehouse cannot be read), so a patched index in tests still
    # answers in bat mode; the old path keeps its enabled gate below.
    if not fc:
        return out
    nm = tt.ten_hien_thi(tt.api_code(fc))
    fac_api = tt.api_code(fc)
    _quyen: list = []

    async def co_quyen() -> list:
        # Kiem quyen nha may khac chi khi THAT can (ma / may khong co o nha may nay), mot lan moi cau hoi; nha may
        # khong quyen thi khong nap danh muc cua no (luat chu SP 16/10).
        if not _quyen:
            _quyen.append(await _nha_may_co_quyen(fac_api, tool_plan))
        return _quyen[0]

    # MUSE-43-G3: new path after the frame flag (design 4.3 section 8).
    # tat: nothing below runs before the old path, so its payload and MES
    # calls stay byte-identical to the base commit (no index, no resolve).
    # bong: the new path is computed for the comparison log only, then the
    # old path answers. bat: the new path answers when it can, else the
    # old path runs (counters in node_filters.DEM_G3, no user text logged).
    _g3_ket_qua = None
    _g3_ban_do: dict = {}
    _g3_items: list = []
    _g3_filter_keys: dict = {}
    _g3_b: dict = {}
    _g3_r: dict = {}
    _g3_chi_so: dict = {}
    _f51_plan = None
    _g3_fc_api = tt.api_code(fc)
    try:
        from app.planner import node_filters as _nf_g3
        from app.planner.tool_selector import che_do_khung as _che_do_khung_g3
        from app.planner.tool_selector import khung_luot as _khung_luot_g3

        _g3_che_do = _che_do_khung_g3()
    except Exception:
        _g3_che_do = "tat"
    if _g3_che_do in ("bong", "bat"):
        try:
            _g3_khung = _khung_luot_g3()
            _g3_tho = _g3_khung.get("doi_tuong") if isinstance(_g3_khung, dict) else None
            _g3_ban_do = _nf_g3.load_frame_mapping()
            _g3_items = [it for it in (_g3_tho or []) if isinstance(it, dict) and _g3_ban_do.get(it.get("loai")) is not None]
        except Exception:
            _g3_items = []
        if not _g3_items:
            _nf_g3.DEM_G3["khong_khung"] += 1
        else:
            try:
                _g3_b = _nf_g3.load_b()
                _g3_filter_keys = _nf_g3.load_filter_keys()
                _g3_chi_so = await _nf_g3.load_indexes(_g3_fc_api)
                from app.planner import node_resolver as _nr_g3

                _g3_r = _nr_g3.resolve(_g3_items, _g3_chi_so, _g3_fc_api, _g3_b)
                _g3_nf = _g3_r.get("not_found") if isinstance(_g3_r, dict) else []
                if _g3_che_do == "bat" and any(isinstance(e, dict) and not e.get("other_factory") for e in (_g3_nf or [])):
                    _g3_khac = await co_quyen()
                    if _g3_khac:
                        _g3_chi_so.update(await _nf_g3.load_indexes(_g3_fc_api, _g3_khac))
                        _g3_r = _nr_g3.resolve(_g3_items, _g3_chi_so, _g3_fc_api, _g3_b)
                _g3_cong_cu = None
                if isinstance(tool_plan, dict) and tool_plan.get("kind") == "data" and tool_plan.get("tool"):
                    from app.planner.tool_selector import tool_by_name as _tbn_g3

                    _g3_cong_cu = _tbn_g3(str(tool_plan["tool"])) or None
                _g3_cfg = {"filter_keys": _g3_filter_keys, "b": _g3_b, "doi_tuong_loai": _g3_ban_do,
                           "locale": locale, "factory_name": nm,
                           "group_by": (_g3_cong_cu.get("group_by") if isinstance(_g3_cong_cu, dict) else []),
                           "multi_line_filter_key": (_g3_filter_keys.get("line") if isinstance(_g3_filter_keys, dict) else None) or "lineCode"}
                _g3_ket_qua = _nf_g3.to_filters(_g3_r, _g3_cfg)
                if _g3_che_do == "bong":
                    import hashlib as _hl_g3

                    _g3_ma = _g3_ket_qua.get("ma_go") if isinstance(_g3_ket_qua, dict) else None
                    _g3_bam = _hl_g3.sha256(",".join(sorted(_g3_ma or {})).encode("utf-8")).hexdigest()[:12] if _g3_ma else "-"
                    _g3_hoi = (_g3_ket_qua.get("hoi") or (None,))[0] if isinstance(_g3_ket_qua, dict) else None
                    logger.propagate = True
                    logger.info("[G3] bong filters=%d hash=%s hoi=%s not_found=%d", len(_g3_ma or {}), _g3_bam, _g3_hoi,
                                len(_g3_ket_qua.get("not_found") or []) if isinstance(_g3_ket_qua, dict) else 0)
                    _nf_g3.DEM_G3["bong"] += 1
                    _g3_ket_qua = None
                elif isinstance(_g3_ket_qua, dict) and _g3_ket_qua.get("hoi"):
                    _nf_g3.DEM_G3["duong_moi"] += 1
                    return _g3_ket_qua
                elif isinstance(_g3_ket_qua, dict) and _g3_ket_qua.get("fallback"):
                    _nf_g3.DEM_G3["chua_loc"] += 1
                    _nf_g3.DEM_G3["duong_cu"] += 1
                    _g3_ket_qua = None
            except Exception as _e_g3:
                from app.adapters import auth_plan as _ap_g3

                if isinstance(_e_g3, _ap_g3.LOI_KHAI_BAO):
                    raise
                logger.warning("[G3] new path failed, old path answers: %s", type(_e_g3).__name__)
                _nf_g3.DEM_G3["duong_cu"] += 1
                _g3_ket_qua = None
    if _g3_che_do == "bat" and isinstance(_g3_ket_qua, dict) and _g3_ket_qua:
        # Catalogue step for items the warehouse index did not hold, then
        # the multi-item step. Any branch that cannot produce a filter
        # asks again or says so clearly; it never falls through to a
        # silent factory-wide answer, and a null filter key sends the
        # whole sentence back to the old path.
        _g3_ve_cu = False
        _g3_khong = _g3_ket_qua.get("not_found") or []
        if _g3_khong:
            from app.adapters import dw_reader as _dw_g3
            from app.adapters import mes_catalog as _mc_g3

            _g3_theo_van = {}
            for _it_g3 in _g3_items:
                _g3_theo_van.setdefault(str(_it_g3.get("nguyen_van") or ""), _it_g3.get("loai"))
            _g3_ten_kg = ((_g3_b.get("kg") or {}).get("ten_loai_kg") or {}) if isinstance(_g3_b, dict) else {}
            _g3_nguon: dict = {}
            for _nf_e in _g3_khong:
                if not isinstance(_nf_e, dict):
                    continue
                _g3_van = str(_nf_e.get("nguyen_van") or "")
                _g3_typed = ktl._sach_ten(_g3_van)
                _g3_loai = _g3_theo_van.get(_g3_van)
                _g3_cap = _g3_ban_do.get(_g3_loai) if _g3_loai is not None else None
                _g3_khoa = _g3_filter_keys.get(_g3_cap) if _g3_cap else None
                if _g3_khoa is None and _g3_cap:
                    _g3_khoa = _g3_filter_keys.get(_g3_ten_kg.get(_g3_cap, _g3_cap))
                if _g3_khoa is None:
                    _nf_g3.DEM_G3["chua_loc"] += 1
                    _nf_g3.DEM_G3["duong_cu"] += 1
                    _g3_ve_cu = True
                    break
                if not _mc_g3.has_endpoint(_g3_cap):
                    # GS E249 (3): a filter key with no catalogue endpoint no longer
                    # stops the turn; the typed value runs as an unchecked filter
                    # and the answer phase verifies it against the turn's rows.
                    _g3_ket_qua.setdefault("ma_go", {})[_g3_van] = _g3_khoa
                    _g3_nguon[_g3_van] = "unchecked"
                    continue
                _g3_cat = await _dw_g3.lookup_catalog_element(_g3_fc_api, _g3_van, adapter=_mc_g3.adapter_for(_g3_cap))
                if _g3_cat.get("available") and _g3_cat.get("found"):
                    _g3_ket_qua.setdefault("ma_go", {})[str(_g3_cat.get("code") or _g3_van)] = _g3_khoa
                    _g3_nguon[str(_g3_cat.get("code") or _g3_van)] = "mes_api"
                elif _g3_cat.get("available"):
                    _g3_ket_qua = {"hoi": ("ma_go_khong_danh_muc", ktl.cau("kg_catalog_not_found", locale, typed=_g3_typed), None)}
                    break
                else:
                    _g3_ket_qua = {"hoi": ("ma_go_khong_kiem_duoc", ktl.cau_loi_mes_unreachable(locale), None)}
                    break
            else:
                _g3_ket_qua.pop("not_found", None)
                if _g3_nguon:
                    _g3_ket_qua["ma_go_nguon"] = _g3_nguon
            if _g3_ve_cu:
                _g3_ket_qua = None
            elif _g3_ket_qua.get("hoi"):
                _nf_g3.DEM_G3["duong_moi"] += 1
                return _g3_ket_qua
        # C2: several codes under one non-line key never go straight to
        # the planner (it applies only one code per key). Machine codes go
        # through the shared machine block above; if it answers, that
        # answer wins, otherwise the original codes stay so the planner
        # marks the multi-code note instead of a silent factory figure.
        # Any other key asks the user to pick one, with the existing
        # ambiguous-code question, rather than answering factory-wide.
        if isinstance(_g3_ket_qua, dict) and isinstance(_g3_ket_qua.get("ma_go"), dict):
            _g3_theo_khoa: dict = {}
            for _mc_g3, _mk_g3 in _g3_ket_qua["ma_go"].items():
                _g3_theo_khoa.setdefault(_mk_g3, []).append(_mc_g3)
            _g3_khoa_line = (_g3_cfg.get("multi_line_filter_key") if isinstance(_g3_cfg, dict) else None) or "lineCode"
            for _mk_g3, _codes_g3 in _g3_theo_khoa.items():
                if len(_codes_g3) < 2 or _mk_g3 == _g3_khoa_line:
                    continue
                if _mk_g3 == tt.KHOA_MAY and _g3_cong_cu is not None:
                    _g3_ten_theo_ma: dict = {}
                    for _chi_so_g3 in (_g3_chi_so or {}).values():
                        for _nut_g3 in (isinstance(_chi_so_g3, dict) and _chi_so_g3.get("nodes")) or []:
                            if isinstance(_nut_g3, dict) and _nut_g3.get("code"):
                                _g3_ten_theo_ma.setdefault(str(_nut_g3["code"]), str(_nut_g3.get("name") or ""))
                    _g3_may = [{"ma": c, "ten": _g3_ten_theo_ma.get(c, "")} for c in _codes_g3]
                    _g3_out_may: dict = {}
                    _g3_ma_go_may = dict(_g3_ket_qua["ma_go"])
                    if _xu_ly_may_chung(_g3_may, tool_plan, locale, nm, _g3_ma_go_may, _g3_out_may):
                        _nf_g3.DEM_G3["duong_moi"] += 1
                        return _g3_out_may
                elif _g3_cong_cu is not None:
                    from app.planner.ten_goi_map import rut_gon_dong as _rg_g3

                    _g3_choices = [{"value": ("%s=%s" % (_mk_g3, c)), "label": "%s (%s)" % (c, _mk_g3), "group": _mk_g3} for c in _codes_g3]
                    _g3_cau = ktl.cau("ma_nhieu_danh_muc", locale, ma=", ".join(_codes_g3), nm=nm, ds=_mk_g3)
                    _g3_cau += "\n" + _rg_g3(["\u2022 **%s**" % c for c in _codes_g3], locale)
                    _nf_g3.DEM_G3["duong_moi"] += 1
                    return {"hoi": ("ma_go_mo_ho", _g3_cau, _g3_choices)}
                break
        if isinstance(_g3_ket_qua, dict) and _g3_ket_qua.get("nhieu_line"):
            _g3_nl = _g3_ket_qua["nhieu_line"]
            _g3_gb = _g3_cfg.get("group_by") if isinstance(_g3_cfg, dict) else []
            _g3_ma_go_day = _g3_ket_qua.get("ma_go") if isinstance(_g3_ket_qua.get("ma_go"), dict) else {}
            _g3_lines_day = _g3_nl.get("lines") if isinstance(_g3_nl, dict) else []
            _g3_khoa_line_day = (_g3_filter_keys.get("line") if isinstance(_g3_filter_keys, dict) else None) or "lineCode"
            if _g3_cong_cu is not None and "line" not in [str(g) for g in (_g3_gb or [])]:
                _g3_ket_qua.pop("nhieu_line", None)
            elif len(_g3_lines_day) < 2 or any(_g3_ma_go_day.get(m) != _g3_khoa_line_day for m in _g3_lines_day):
                _g3_ket_qua.pop("nhieu_line", None)
            else:
                _g3_nl_day = await _nf_g3.fill_multi_line(_g3_nl, _g3_fc_api)
                _g3_vitri = {}
                for _i_g3, _ma_g3 in enumerate(_g3_nl_day.get("lines") or []):
                    _g3_pos = user_input.lower().find(str(_ma_g3).lower()) if isinstance(user_input, str) else -1
                    _g3_vitri[_ma_g3] = (_g3_pos if _g3_pos >= 0 else 10 ** 9, _i_g3)
                if all(v[0] < 10 ** 9 for v in _g3_vitri.values()):
                    _g3_nl_day["lines"] = sorted(_g3_nl_day["lines"], key=lambda m: _g3_vitri[m])
                _g3_out = {}
                if _dat_nhieu_line_chung(_g3_out, tool_plan, _g3_nl_day):
                    _nf_g3.DEM_G3["duong_moi"] += 1
                    return _g3_out
                _g3_ket_qua["nhieu_line"] = _g3_out["nhieu_line"]
        if isinstance(_g3_ket_qua, dict) and _g3_ket_qua.get("ma_go"):
            _nf_g3.DEM_G3["duong_moi"] += 1
        else:
            _nf_g3.DEM_G3["duong_cu"] += 1
            _g3_ket_qua = None
    # MUSE-51-G3 wiring (design 5.1 section 3.5), one place right after the
    # G3 4.3 wiring above. tat: this block is skipped, so frame_scope is
    # never imported and the old path answers untouched. bong: the plan is
    # computed for the counts log only. bat: a fully blocked plan answers
    # here with no MES run; otherwise the plan rides on the result for the
    # N-run execution block. A plan failure never breaks the turn: the
    # old path (or the G3 result) answers instead.
    if _g3_che_do in ("bat", "bong"):
        try:
            from app.planner import node_filters as _nf_f51
            from app.planner.tool_selector import khung_luot as _khung_luot_f51

            _f51_frame = _khung_luot_f51()
            _f51_b = _g3_b if _g3_b else _nf_f51.load_b()
            _f51_resolved = _g3_r.get("resolved") if isinstance(_g3_r, dict) else []
            _f51_indexes = _g3_chi_so if _g3_chi_so else {}
            if isinstance(_f51_frame, dict) and _f51_frame.get("chi_so"):
                _f51_plan = await _frame_51_plan(_f51_frame, _f51_resolved, _f51_indexes, _f51_b, _g3_filter_keys, _g3_fc_api, tool_plan)
        except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): declaration errors propagate, never swallowed
            raise
        except Exception as _e_f51:
            logger.warning("[F51] plan failed, old path answers: %s", type(_e_f51).__name__)
            _f51_plan = None
        if _f51_plan is not None:
            if _g3_che_do == "bong":
                logger.info("[F51] runs=%d blocked=%d unknown=%d factories=%d", len(_f51_plan.get("runs") or []), len(_f51_plan.get("blocked") or []), len(_f51_plan.get("unknown") or []), len(_f51_plan.get("factories") or []))
            elif _f51_plan.get("blocked") and not _f51_plan.get("runs"):
                return {"hoi": ("khung_51_blocked", _f51_blocked_text(_f51_plan.get("blocked"), locale), None), "khung_51": _f51_plan}
            if isinstance(_g3_ket_qua, dict):
                _g3_ket_qua["khung_51"] = _f51_plan
            else:
                out["khung_51"] = _f51_plan
    if isinstance(_g3_ket_qua, dict) and _g3_ket_qua.get("ma_go"):
        return _g3_ket_qua
    # Old path keeps its warehouse-enabled gate (original behaviour when
    # reading from the warehouse is switched off): nothing below reads it.
    if not dw_reader.enabled():
        return out
    ma_go: dict = {}
    may: list = []           # [{"ma", "ten"}] may cau nhac, da chot
    _da_nhieu_line = False

    def _dat_nhieu_line(nlr):
        # NEN-N3v2: delegate to the shared setter (same behaviour, one copy).
        return _dat_nhieu_line_chung(out, tool_plan, nlr)
    # 1) ma go thang
    if tt.ma_go_trong_cau(user_input):
        cm = await tt.nap_danh_muc_ma(fc)
        if cm.get("theo_khoa"):
            khac: dict = {}
            kq = tt.phan_loai_ma_go(user_input, fc, cm, chon=chon)
            if kq["khong_thay"]:
                # ma khong co o nha may nay: tim o nha may khac NGUOI HOI CO QUYEN de GOI Y (khong tu doi nha
                # may). Khong quyen -> giu khong_thay: chi noi "khong thay o nha may dang dung", khong neu nha may khac.
                khac = {}
                for f in await co_quyen():
                    cm_f = await tt.nap_danh_muc_ma(f)
                    if cm_f.get("theo_khoa"):
                        khac[f] = cm_f
                if khac:
                    kq = tt.phan_loai_ma_go(user_input, fc, cm, khac, chon=chon)
            out["kq"] = kq
            if kq["mo_ho"]:
                mh = kq["mo_ho"][0]
                _lg_mh = str(locale or "vi")
                ten_l = ", ".join(tt.ten_loai(u["loai"], _lg_mh) for u in mh["lua_chon"])
                cau = ktl.cau("ma_nhieu_danh_muc", locale, ma=mh["ma_go"], nm=nm, ds=ten_l)
                cau += "\n" + _tgm_rg(["• **%s** (%s)" % (u["ma"], tt.ten_loai(u["loai"], _lg_mh)) for u in mh["lua_chon"]], _lg_mh)
                opts = [{"value": "%s=%s" % (u["khoa"], u["ma"]), "label": "%s (%s)" % (u["ma"], tt.ten_loai(u["loai"], _lg_mh)),
                         "group": tt.ten_loai(u["loai"], True)} for u in mh["lua_chon"]]
                out["hoi"] = ("ma_go_mo_ho", cau, opts)
                return out
            if kq["nha_may_khac"]:
                out["hoi"] = ("ma_go_nha_may_khac", tt.cau_ma_nha_may_khac(kq, locale), None)
                return out
            # B65-7b (P1) / NEN-N3v2: cau neu >= 2 line o cong cu co chieu line trong group_by
            # (tools.yaml la nguon su that duy nhat, khong con allowlist tay) -> tung line mot.
            # Hoi lai thi tra truoc planner (khong goi MES); cong cu khac giu ghi chu (a) cu.
            _tn = tool_plan.get("tool") if isinstance(tool_plan, dict) and tool_plan.get("kind") == "data" else None
            if _tn:
                from app.planner.tool_selector import tool_by_name
                _t = tool_by_name(str(_tn)) or {}
                if "line" in [str(x) for x in (_t.get("group_by") or [])]:
                    _da_nhieu_line = True
                    if _dat_nhieu_line(await nl_noi.chuan_bi_gop(user_input, fc, cm, khac, chon, locale)):
                        return out
            for c in kq["chon"]:
                ma_go[c["ma"]] = c["khoa"]
                if c["khoa"] == tt.KHOA_MAY:
                    may.append({"ma": c["ma"], "ten": ""})
    # NEN-N3v2: cau chi co TEN line (khong ma go thang) -> muc 1 bo qua; lay cac line tu ten goi
    # (gop ca ma neu co, nhung muc 1 da chay thi khong chay lai).
    if "nhieu_line" not in out and not _da_nhieu_line:
        _tn_t = tool_plan.get("tool") if isinstance(tool_plan, dict) and tool_plan.get("kind") == "data" else None
        if _tn_t:
            from app.planner.tool_selector import tool_by_name as _tbn_t
            _t_t = _tbn_t(str(_tn_t)) or {}
            if "line" in [str(x) for x in (_t_t.get("group_by") or [])]:
                if _dat_nhieu_line(await nl_noi.chuan_bi_gop(user_input, fc, {}, None, chon, locale)):
                    return out
    # 2) ten may viet bang chu ("may airleak test 1") — danh muc may sinh tu kho
    dm = await tt.nap_danh_muc_may(fc)
    if dm:
        r = tt.tim_may(user_input, fc, dm, chon)
        if not (r["chon"] or r["mo_ho"] or r["nhieu"] or r["khong_thay"]) and tt.co_tu_loai_may(user_input):
            # cau co "may <ten>" ma nha may nay khong co: xem nha may khac nguoi hoi CO QUYEN de GOI Y (tim_may
            # khong tu doi nha may). Khong quyen -> khong nap danh muc nha may do, giu hanh vi cu.
            dm_all = list(dm)
            duoc = await co_quyen()
            for f in duoc:
                dm_all.extend(await tt.nap_danh_muc_may(f))
            if len(dm_all) > len(dm):
                r = tt.tim_may(user_input, fc, dm_all, chon, duoc)
        if r["mo_ho"]:
            cau = ktl.cau("may_mo_ho", locale, n=len(r["mo_ho"]), nm=nm)
            cau += "\n" + _tgm_rg(["• **%s** — %s" % (o["ma"], o["ten"]) for o in r["mo_ho"]], locale)
            opts = [{"value": o["ma"], "label": "%s — %s" % (o["ma"], o["ten"]), "group": "máy"} for o in r["mo_ho"]]
            out["hoi"] = ("may_mo_ho", cau, opts)
            return out
        if r["khong_thay"]:
            goi_y = r.get("goi_y_nha_may") or []
            cau = ktl.cau("may_khong_thay", locale, nm=nm)
            cau += (ktl.cau("may_khong_thay_goi_y", locale, ds=", ".join(goi_y)) if goi_y
                    else ktl.cau("may_khong_thay_hoi", locale))
            out["hoi"] = ("may_khong_thay", cau, None)
            return out
        for o in ([r["chon"]] if r["chon"] else []) + list(r["nhieu"] or []):
            if all(o["ma"] != x["ma"] for x in may):
                may.append({"ma": o["ma"], "ten": o["ten"]})
            else:
                for x in may:
                    if x["ma"] == o["ma"] and not x["ten"]:
                        x["ten"] = o["ten"]
        # B65-7 luot 4: ten goi khop tran trung dau ten may ("fusing" DJVN1) -> hoi; da chon / da nhac may -> bo ten goi
        _ds_chon = [chon] if isinstance(chon, str) else list(chon) if isinstance(chon, (list, tuple)) else []
        tr = tt.ten_tran_trung_may(user_input, fc, dm, _ds_chon + [x["ma"] for x in may])
        if tr.get("bo_ten_goi"):
            out["bo_ten_goi"] = dict(tr["bo_ten_goi"])
            may.extend({"ma": o["ma"], "ten": o["ten"]} for o in tr.get("may") or [] if all(o["ma"] != x["ma"] for x in may))
        elif tr.get("hoi") and not may:
            from app.planner.ten_goi_map import _TEN_KHOA
            o0 = tr["hoi"][0]
            pair = _TEN_KHOA.get(o0["khoa"], (o0["loai"],) * 2)[:2]
            l0 = _label_for_locale("kind", o0["khoa"], pair[0], pair[1], locale)
            cau = ktl.cau("ten_nhieu_loai", locale, ten=o0["ten_goi"], loai=l0, nm=nm)
            cau += "\n" + _tgm_rg(["• **%s** — %s" % (o["ma"], o["ten"]) for o in tr["hoi"]], locale)
            out["hoi"] = ("ten_nhieu_loai", cau, [{"value": o["ma"], "label": "%s — %s" % (o["ma"], o["ten"]), "group": o["loai"]} for o in tr["hoi"]])
            return out
    # Shared machine block (same behaviour as before, one copy): a tool
    # that cannot filter by machine answers unsupported instead of
    # returning whole-factory figures for one machine (1860).
    if _xu_ly_may_chung(may, tool_plan, locale, nm, ma_go, out):
        return out
    if ma_go:
        out["ma_go"] = ma_go
    if _f51_plan is not None:
        out["khung_51"] = _f51_plan
    return out


def _self_contained_question(text: str) -> bool:
    t = str(text or "").strip()
    if len(t) < 12 or _FOLLOWUP_MARK.search(t):
        return False
    if not _has_period(t, strong=True):
        return False
    try:
        from app.planner.domain_registry import get_registry as _greg

        reg = _greg()
        return bool(reg.canonical_entity(t, fallback=None) or reg.parse_metrics(t))
    except Exception:
        return False


def _followup_without_llm(text: str) -> bool:
    """Nhan dien follow-up du lieu KHONG can LLM (khi Groq het quota).

    Khong dung danh sach cau xa giao. Chi dua vao 3 tin hieu cau truc:
      1) cau co tu vung ontology (thuc the / chieu / chi so)  -> "theo model di"
      2) cau co dau hieu follow-up ro rang                     -> "the con ...", "how about ..."
      3) cau CHI la mot cum thoi gian (bo cac tu dem)          -> "tuan nay nhe"
    Cau cam on dai co chua "hom nay" khong khop tin hieu nao.
    """
    t = str(text or "").strip().lower()
    if not t:
        return False
    # Nguoi dung thuong go thieu dau ("thế con", "the con"): so khop them ban
    # da bo dau de khong truot dau hieu hoi tiep.
    try:
        _nfd = unicodedata.normalize("NFD", t)
        t_ascii = "".join(ch for ch in _nfd if unicodedata.category(ch) != "Mn")
    except Exception:
        t_ascii = t
    try:
        from app.planner.domain_registry import get_registry
        reg = get_registry()
        if reg.canonical_entity(t, fallback=None) or reg.parse_group_by(t) or reg.parse_metrics(t):
            return True
    except Exception:
        pass
    _marker = (r"(the\s*con|con\s+.{0,20}\s*thi\s*sao|con\s+.{0,25}\s*the\s*nao|"
               r"how\s+about|what\s+about|con\s+[a-z0-9_]{2,16}\s*\?)")
    if re.search(_marker, t) or re.search(_marker, t_ascii):
        return True
    # Cau chi la cum thoi gian: span cua bo doc trung tam (B65-4b, thay regex rieng). Bo MOI cum, khong chi
    # cum dau: "thang 9 va thang 10 thi sao" van la cau cut.
    cum = _cum_thoi_gian(t)
    if cum:
        parts, i = [], 0
        for x in cum:
            a, b = x["span"]
            parts.append(t[i:a])
            i = max(i, b)
        parts.append(t[i:])
        rest = re.sub(r"[^\w\s]", " ", " ".join(parts))
        # bo cac tu dem vo nghia o cau cut ("nhe", "di", "thi sao", "cho minh")
        rest_tokens = [w for w in rest.split() if w not in
                       ("nhé", "nhe", "đi", "di", "thì", "thi", "sao", "vậy", "vay", "à", "a",
                        "cho", "mình", "minh", "xem", "với", "voi", "ạ", "the", "thế")]
        if len(rest_tokens) <= 2:
            return True
    return False


# GS E525/E312: the raw-text fallback (_dinh_tuyen_du_phong, _tro_bang_cu and
# _TRO_BANG_CU_RE) was removed; no live branch remained once the branches that
# read the raw question were dropped. No ticket -> the 1B.6 branch answers
# llm_busy / llm_unclear from select_failure before routing; a ticket ->
# dinh_tuyen follows the ticket kind; no fallback -> tuyen None -> the default
# planner path. _followup_without_llm stays: its only remaining product caller
# is the rewriter allow_local decision below.


def _label_for_locale(group, key, vi, en, locale):
    """Label in the request locale from the shared ontology labels.

    Korean comes from ontology.yaml ``labels.<group>.<key>.ko`` through the
    shared ``unsupported_reason.label`` reader; Vietnamese and English come
    from the caller's pair, unchanged. A missing Korean label falls back to
    the old two-language choice; the test pins every key used at the six
    call sites, so the fallback never triggers for a covered key.
    """
    if ktl.ngon_ngu(locale) != 2:
        return ktl.chon_cap(vi, en, locale)
    from app.planner import unsupported_reason as _reason
    text = _reason.label(group, key, 2)
    return text if text else ktl.chon_cap(vi, en, locale)


# Doi tuong dang SU KIEN: khong co ban ghi nghia la "khong xay ra" — day la cau
# tra loi that, thuong con la tin tot. Khac han "chua co du lieu".
_EVENT_ENTITY_LABELS = {
    "loss_time": ("loss time (thời gian dừng máy)", "downtime (loss time)"),
    "defect": ("lỗi", "defects"),
    "maintenance": ("lượt bảo trì", "maintenance records"),
    "inspection": ("phiếu kiểm tra chất lượng", "inspection records"),
    "goods_receipt": ("phiếu nhập kho", "goods receipts"),
    "goods_issue": ("phiếu xuất kho", "goods issues"),
}
_DATA_ENTITY_LABELS = {
    "production": ("dữ liệu sản lượng", "production data"),
    "oee": ("dữ liệu OEE", "OEE data"),
}


def _period_phrase(d_from: str, d_to: str, locale) -> str:
    """Doc khoang thoi gian theo cach nguoi dung noi, khong doc ISO. Cau cua tung ngon ngu nam o khung_tra_loi
    (ky_*); `locale` nhan ca co is_vi cu (True = vi, False = en)."""
    from datetime import date as _date
    import calendar as _cal
    try:
        f = _date.fromisoformat(str(d_from)[:10])
        t = _date.fromisoformat(str(d_to)[:10])
    except (TypeError, ValueError):
        return ""
    if f == t:
        return ktl.cau("ky_ngay", locale, d=f.strftime('%d/%m/%Y'))
    whole_months = f.day == 1 and t.day == _cal.monthrange(t.year, t.month)[1]
    if whole_months and (f.year, f.month) == (t.year, t.month):
        return ktl.cau("ky_thang", locale, m=f.month, y=f.year, m02=f.strftime('%m'))
    if whole_months and f.year == t.year and f.month == 1 and t.month == 12:
        return ktl.cau("ky_nam", locale, y=f.year)
    if whole_months:
        # "tu thang 1/2026 den thang 3/2026" — dung cach nguoi dung hoi, thay vi
        # doc lai thanh "01/01/2026 den 31/03/2026".
        return ktl.cau("ky_tu_thang", locale, m1=f.month, y1=f.year, m2=t.month, y2=t.year,
                       m1_02=f.strftime('%m'), m2_02=t.strftime('%m'))
    return ktl.cau("ky_tu_ngay", locale, d1=f.strftime('%d/%m/%Y'), d2=t.strftime('%d/%m/%Y'))


_ENDPOINT_LABELS = {
    "/productionOrder/search": ("sản lượng / lệnh sản xuất", "production orders"),
    "/production-result/details/search": ("kết quả sản xuất", "production results"),
    "/process-defect/search-v2": ("lỗi chất lượng", "quality defects"),
    "/production/search-v2": ("thời gian dừng theo line", "line downtime"),
    "/loss-time/machine/search-v2": ("thời gian dừng theo máy", "machine downtime"),
    "/work-calendar/search": ("lịch làm việc", "work calendar"),
    "/equipment-id/search-v2": ("danh mục thiết bị", "equipment master"),
    "/gr/purchase/search": ("nhập kho mua hàng", "purchase goods receipt"),
    "/gr/production/search": ("nhập kho sản xuất", "production goods receipt"),
    "/gi/shipping/search": ("xuất kho", "goods issue"),
    "/inspection/search": ("kiểm tra chất lượng", "inspection"),
    "/pm-result/search": ("bảo trì", "maintenance"),
    "/stock-closing-report/search": ("tồn kho", "warehouse stock"),
    "/line-stock-report/search": ("tồn trên line", "line stock"),
    "/supplier-stock-report/search": ("tồn ở nhà cung cấp", "supplier stock"),
    "/stock-movement/search-adjustment": ("chi tiết tồn kho", "stock detail"),
    "/demand/detail/search-v2": ("nhu cầu dự báo", "demand forecast"),
    "/shipping/search-v2": ("kế hoạch giao hàng", "shipping plan"),
    "/bom/flatting-bom/search": ("định mức BOM", "BOM"),
    "/inbound-delivery/search": ("hàng đang về", "inbound delivery"),
}

# Endpoint path -> ontology labels.endpoint key (English keys only).
_ENDPOINT_LABEL_KEYS = {
    "/productionOrder/search": "production_order_search",
    "/production-result/details/search": "production_result_search",
    "/process-defect/search-v2": "process_defect_search",
    "/production/search-v2": "production_line_downtime_search",
    "/loss-time/machine/search-v2": "machine_downtime_search",
    "/work-calendar/search": "work_calendar_search",
    "/equipment-id/search-v2": "equipment_search",
    "/gr/purchase/search": "purchase_goods_receipt_search",
    "/gr/production/search": "production_goods_receipt_search",
    "/gi/shipping/search": "goods_issue_search",
    "/inspection/search": "inspection_search",
    "/pm-result/search": "maintenance_search",
    "/stock-closing-report/search": "warehouse_stock_search",
    "/line-stock-report/search": "line_stock_search",
    "/supplier-stock-report/search": "supplier_stock_search",
    "/stock-movement/search-adjustment": "stock_detail_search",
    "/demand/detail/search-v2": "demand_forecast_search",
    "/shipping/search-v2": "shipping_plan_search",
    "/bom/flatting-bom/search": "bom_search",
    "/inbound-delivery/search": "inbound_delivery_search",
}


def _hoi_nha_may(locale: str) -> str:
    """Cau hoi lai nha may — dung chung cho Factory guard va ThieuNhaMay tu dich vu (B10g), cung mot cau chu.
    vi / ko / en theo locale. Cau hoi va ma nha may lay tu MOT nguon o response_blocks (cau_hoi_mac_dinh,
    NHA_MAY_LUA_CHON — cung nguon voi nut clarify); o day chi co tu noi + mo ta nhom theo ngon ngu."""
    from app.response_blocks import cau_hoi_mac_dinh, nhom_nha_may

    ngon = ("vi", "en", "ko")[ktl.ngon_ngu(locale)]
    hoac = ktl.cau("hoac", locale)
    mo_ta = {"production": ktl.cau("nhom_production", locale), "test": ktl.cau("nhom_test", locale)}
    dong = [cau_hoi_mac_dinh("factoryCode", ngon, menu=True)]
    for nhom, ds in nhom_nha_may():
        dong.append("• %s — %s" % ((" %s " % hoac).join("**%s**" % m for m in ds), mo_ta[nhom]))
    return "\n".join(dong)


# 3.2-R v2: tier-2 HoiLai reason -> khung_tra_loi template key, declared in
# ontology.yaml khung.thoi_gian_hoi_lai (one table, no name if-chain here).
# Cache is keyed by the ontology file stamp, like planner/kieu_thoi_gian.
_THOI_GIAN_HOI_LAI_CACHE = {"stamp": None, "bang": {}}


def _bang_hoi_lai_thoi_gian() -> dict:
    try:
        path = os.path.join(os.path.dirname(__file__), "config", "ontology.yaml")
        st = os.stat(path)
        stamp = (st.st_mtime, st.st_size)
    except OSError:
        return {}
    if _THOI_GIAN_HOI_LAI_CACHE.get("stamp") == stamp:
        return _THOI_GIAN_HOI_LAI_CACHE.get("bang") or {}
    bang = {}
    try:
        from app.yaml_chat import nap_chat

        with open(path, "r", encoding="utf-8") as f:
            doc = nap_chat(f) or {}
        khung = doc.get("khung") if isinstance(doc, dict) else None
        raw = khung.get("thoi_gian_hoi_lai") if isinstance(khung, dict) else None
        if isinstance(raw, dict):
            bang = {str(k): str(v) for k, v in raw.items() if str(k) and str(v)}
    except _auth_plan.LOI_KHAI_BAO:
        raise
    except Exception:
        bang = {}
    _THOI_GIAN_HOI_LAI_CACHE["stamp"] = stamp
    _THOI_GIAN_HOI_LAI_CACHE["bang"] = bang
    return bang


def _hoi_ky(locale: str, time_result=None) -> str:
    """Cau hoi lai ky (nhanh _needs_period_question). vi / ko / en theo locale. Cau hoi va 5 nhan ky lay tu MOT nguon
    o response_blocks (cau_hoi_mac_dinh, nhan_ky — cung nhan tren nut clarify period); o day chi co goi y ghi ro ky
    (vi du doc duoc boi time_expressions). 3.2-R v2: every tier-2 HoiLai reason maps through the ontology
    table to its khung_tra_loi question; an unmapped reason falls back to hoi_ky_khong_ro with the
    user's phrase. The generic period menu below is only for kieu=khong_co (old path, rule 6)."""
    if isinstance(time_result, dict) and time_result.get("hoi_lai"):
        ly_do = str(time_result["hoi_lai"])
        phrase = time_result.get("phrase") or time_result.get("nguyen_van") or ""
        ma = _bang_hoi_lai_thoi_gian().get(ly_do) or "hoi_ky_khong_ro"
        try:
            return ktl.cau(ma, locale, phrase=phrase) if ma in ("hoi_ky_khong_ro", "hoi_ky_hai_ky_trung") else ktl.cau(ma, locale)
        except Exception:
            pass
        try:
            return ktl.cau("hoi_ky_khong_ro", locale, phrase=phrase)
        except Exception:
            pass
    from app.response_blocks import cau_hoi_mac_dinh, nhan_ky

    ngon = ("vi", "en", "ko")[ktl.ngon_ngu(locale)]
    goi_y = ktl.cau("goi_y_ky", locale)
    n = ["**%s**" % x for x in nhan_ky(ngon)]
    return "%s\n• %s\n• %s · %s" % (cau_hoi_mac_dinh("period", ngon, menu=True), " · ".join(n[:3]), " · ".join(n[3:]), goi_y)


def _endpoint_label(endpoint: str, locale: str) -> str:
    """Business name of an endpoint: the user never needs the API path. Korean comes from ontology labels.endpoint."""
    path = str(endpoint or "").strip()
    pair = _ENDPOINT_LABELS.get(path)
    if not pair:
        return str(endpoint or "")
    return _label_for_locale("endpoint", _ENDPOINT_LABEL_KEYS.get(path), pair[0], pair[1], locale)


def _gio_hien_tai():
    """Gio hien tai co mui gio (test thay ham nay de dung moc ca)."""
    return gio_vn.bay_gio()


async def _phep_tinh_cho_bang(plan: Any, cau: Any, rows: Any, src: Any, locale: Any, bang_cat: bool,
                              chi_du_bao: bool = False) -> Optional[dict]:
    """B65-3 (tang 5b): ket qua phep_tinh.tinh cho phep nguoi dung xin tren `rows`, hoac None (khong xin phep nao).

    Spec lay tu bo chon (plan["phep_tinh"]); cot khong co trong bang / spec hong -> bo spec (khong doi kind) roi
    du phong tu khoa (phep_tinh.yaml). `chi_du_bao`: duong data chi tinh du bao cuoi ca (ke hoach B65-3) va thay
    doi giua cac ky (B65-3e: "giảm bao nhiêu?" truy van lai ra bang theo ky).
    Du bao: lich ca chi doc khi du ca ba dieu kien (TMS, ky = ngay SX dang chay, nguoi dung hoi) — 1 luot MES.
    So deu do ma tinh va ghi nguon (tang 7). Loi -> None, khong lam hong cau tra loi."""
    try:
        from app.ai import lich_ca as _lc, phep_tinh as _pt

        if not isinstance(rows, list) or not rows:
            return None
        spec = plan.get("phep_tinh") if isinstance(plan, dict) else None
        if isinstance(spec, dict) and spec.get("loai") != "khac":
            cot_co = {k for r in rows[:500] if isinstance(r, dict) for k in r}
            spec, _ly = _pt.kiem_spec(spec, cot_co)
            if spec is None:
                logger.info("[PhepTinh] bo spec cua bo chon: %s", _ly)
        elif not isinstance(spec, dict):
            spec = None
        if spec is not None and _pt.bi_phu_dinh(cau, spec.get("loai")):
            # "đừng dự báo, chỉ cho sản lượng": bo chon van co the tra spec -> nguoi dung da tu choi (H-437)
            logger.info("[PhepTinh] bo spec %s: nguoi dung phu dinh", spec.get("loai"))
            return None
        tu_khoa = False
        # B65-3e (H03.2): "giảm bao nhiêu?" sau bang theo ky = ky sau − ky truoc. Chi khi bang co >= 2 ky va cau
        # khong so voi ke hoach ("giảm bao nhiêu so với kế hoạch" giu phep cu).
        _bang_ky = _pt.la_bang_ky(rows)
        _so_kh = _pt.so_voi_ke_hoach(cau)
        _bo = () if (_bang_ky and not _so_kh) else ("chenh_ky",)
        if isinstance(spec, dict) and spec.get("loai") == "khac" and _pt.doan_loai(cau, bo_loai=_bo) == "chenh_ky":
            spec = {"loai": "chenh_ky"}  # bo chon chua biet loai moi -> tu khoa ro rang thang
        if spec is None:
            _loai = _pt.doan_loai(cau, bo_loai=_bo)
            if _loai is None and not _bo:
                # Cung lop cau voi bo dinh tuyen B65-4e ("hơn bao nhiêu", "how much lower") -> mot dinh nghia
                from app.planner.tool_selector import hoi_muc_doi as _hmd
                if _hmd(cau) and not _pt.co_phu_dinh(cau):
                    _loai = "chenh_ky"
            spec = {"loai": _loai} if _loai else None
            tu_khoa = True
        if spec is not None and spec.get("loai") in ("chenh_lech", "chenh_ky"):
            if not _bang_ky or _so_kh:
                if spec.get("loai") == "chenh_ky":
                    _loai = _pt.doan_loai(cau, bo_loai=("chenh_ky",))
                    spec = {"loai": _loai} if _loai else None
            elif not spec.get("dong") or _pt.la_ten_ky(rows, spec.get("dong")):
                # Hieu hai dong cua bang theo ky = hieu hai ky: dung thu tu ky (khong theo thu tu dong) + % thay doi
                spec = dict(spec, loai="chenh_ky")
                if not spec.get("cot"):
                    _c = _pt.cot_theo_cau(cau, rows)
                    if _c:
                        spec["cot"] = _c
        if spec is None or (chi_du_bao and spec.get("loai") not in ("du_bao_cuoi_ca", "chenh_ky")):
            return None
        s = src if isinstance(src, dict) else {}
        now = _gio_hien_tai()
        ngay_sx = _lc.ngay_sx_cua(now)
        k_tu, k_den = str(s.get("from") or "")[:10], str(s.get("to") or "")[:10]
        ky_dang_chay = bool(ngay_sx) and k_tu == k_den == ngay_sx.isoformat()
        # Ky mo theo NGAY SX (00-06 VN van thuoc ngay SX hom truoc), so chuoi ISO
        ky_mo = bool(ngay_sx) and bool(k_den) and k_den >= ngay_sx.isoformat()
        if tu_khoa and spec.get("loai") == "du_bao_cuoi_ca" and not ky_mo:
            # Chi doan bang tu khoa ("cuoi ca hom qua") tren ky DA DONG = hoi so that cua ca da qua, khong phai xin
            # du bao -> khong chen khoi "chua tinh duoc" nguoi dung khong hoi (H-437: 0 du bao khi khong hoi)
            return None
        fac =str(s.get("factory") or "").strip()
        try:
            from app.planner.factory_registry import api_code
            nha_may = api_code(fac) if fac else ""
        except Exception:  # noqa: BLE001
            nha_may = fac
        lang = ktl.MA_NGON_NGU[ktl.ngon_ngu(locale)]  # phep_tinh co du vi/en/ko (pt_*)
        lich = None
        ghi_them = []
        if (spec.get("loai") == "du_bao_cuoi_ca" and ky_dang_chay
                and str(nha_may).upper() in _pt.NHA_MAY_DU_BAO):
            _dl = _LICH_LUOT.get()
            if isinstance(_dl, dict) and _dl.get("khoa") == (fac, ngay_sx.isoformat()):
                doan = _dl["doan"]  # da lay o _nhip_cho_bang trong luot nay
            else:
                from app.adapters.oee_service import get_oee_service
                doan = await get_oee_service().lich_hom_nay(fac, ngay_sx)  # BAI 54 v5: nguoi hoi = khai bao
            if isinstance(doan, dict) and doan.get("doan"):
                lich = _lc.phut_lam(doan, now)
            elif isinstance(doan, dict):
                # Co goi duoc MES nhung khong co doan nao -> ly do cu the thay cho "thieu quyen"
                ghi_them.extend(g for g in (doan.get("ghi_chu") or []) if isinstance(g, str))
        so_ngay = None
        if spec.get("loai") == "can_moi_ngay" and ky_mo and k_den:
            try:
                from datetime import date as _date
                so_ngay = (_date.fromisoformat(k_den) - ngay_sx).days + 1
            except ValueError:
                so_ngay = None
        kq = _pt.tinh(spec, rows, bang_cat=bool(bang_cat), ky_mo=ky_mo, lang=lang, nha_may=nha_may,
                      ky_dang_chay=ky_dang_chay, lich=lich, so_ngay_con_lai=so_ngay)
        kq["ghi_chu"].extend(ghi_them)
        if so_ngay is not None and not kq.get("khong_tinh_duoc"):
            # Chua co lich lam viec cac ngay toi (B65-3c) -> noi ro la ngay lich, khong tu tru ngay nghi
            kq["ghi_chu"].append(ktl.cau("ngay_lich", locale))
        kiem_so.ghi_nguon(nhan_dinh=kq, van_ban=_pt.khoi_van_ban(kq, lang))
        logger.info("[PhepTinh] %s -> %s", kq.get("loai"), "khong tinh" if kq.get("khong_tinh_duoc") else "co so")
        return kq
    except _auth_plan.LOI_KHAI_BAO:
        raise  # BAI 54 v5: chua khai / tron / token hong khong phai "phep tinh loi" -> noi len
    except Exception as e:  # noqa: BLE001 — phep tinh la phan them, loi thi tra loi nhu cu
        logger.warning("[PhepTinh] loi, bo qua: %s", type(e).__name__)
        return None


# Lich ca da lay trong luot nay (khoa = (nha may, ngay SX)): _nhip_cho_bang lay, _phep_tinh_cho_bang dung lai de
# mot cau hoi chi ton MOT luot lich_hom_nay (khong phu thuoc cache _fetch_all)
_LICH_LUOT: "contextvars.ContextVar[Optional[dict]]" = contextvars.ContextVar("sun_lich_luot", default=None)


async def _nhip_cho_bang(rows: Any, nguon: Any) -> Any:
    """B65-3c L2: lich_ca.nhip_ngay cho mốc nhịp của bảng, hoặc None (khong goi lich).

    Chi goi lich khi du bon dieu kien: ky mo (cung dieu kien nhan_dinh dung cho nd["ky_mo"]), TMS (DJVN chua co lich
    sach), from == to == ngay SX dang chay (ky nhieu ngay: phuong an a, bo nhip), bang co dong. Ky dong -> khong goi.
    Lich qua lich_hom_nay (cache _fetch_all, dung chung _phep_tinh_cho_bang -> khong them luot MES). Loi / thieu
    quyen -> None; moc_noi_tai.nhip tu ghi chu "khong co lich ca" / "DJVN chua co lich ca sach" / "ky nhieu ngay"."""
    try:
        from app.ai import lich_ca as _lc, phep_tinh as _pt

        if not isinstance(rows, list) or not rows:
            return None
        s = nguon if isinstance(nguon, dict) else {}
        k_tu, k_den = str(s.get("from") or "")[:10], str(s.get("to") or "")[:10]
        now = _gio_hien_tai()
        if not (k_den and _lc.ky_con_chay_sx(k_den, now)):
            return None
        ngay_sx = _lc.ngay_sx_cua(now)
        if not ngay_sx or not (k_tu == k_den == ngay_sx.isoformat()):
            return None
        fac = str(s.get("factory") or "").strip()
        if not fac:
            return None
        try:
            from app.planner.factory_registry import api_code
            nha_may = api_code(fac)
        except Exception:  # noqa: BLE001
            nha_may = fac
        if str(nha_may).upper() not in _pt.NHA_MAY_DU_BAO:
            return None
        from app.adapters.oee_service import get_oee_service
        doan = await get_oee_service().lich_hom_nay(fac, ngay_sx, bao_loi=True)  # BAI 54 v5: nguoi hoi = khai bao
        if isinstance(doan, dict) and doan.get("_loi"):
            # B75: dau hieu loi chi di tiep vao nhip; du bao cuoi ca coi nhu KHONG co lich (None), khong de dict _loi lot vao
            _LICH_LUOT.set({"khoa": (fac, ngay_sx.isoformat()), "doan": None})
            return {"_loi": doan.get("_loi") if doan.get("_loi") in ("quyen", "token") else "mes"}  # B77: + token
        _LICH_LUOT.set({"khoa": (fac, ngay_sx.isoformat()), "doan": doan})  # ke ca None: MES loi khong goi lai
        if isinstance(doan, dict) and doan.get("doan"):
            return _lc.nhip_ngay(doan, now) or None
        return None
    except _auth_plan.LOI_KHAI_BAO:
        raise  # BAI 54 v5: loi khai bao khong phai "bo nhip" -> noi len
    except Exception as e:  # noqa: BLE001 — moc nhip la phan them, loi thi bo nhip, bang van tra loi
        logger.warning("[Moc] nhip bo qua: %s", type(e).__name__)
        return None


# DENY-BY-DEFAULT (chu SP, vong 4): chi nhung khoa TRUNG LAP duoc biet moi khong tinh la loc. Moi khoa khac co gia tri
# (ke ca khoa la: line_code, model_code, work_shift, symptom, poType, customer...) = bang da loc -> kho ca nha may
# khong cung pham vi -> bo lich su. Danh sach trang cu bo sot khoa la => so sai pham vi im lang.
_KHOA_TRUNG_LAP = frozenset(k.lower() for k in (
    # nha may / khoang thoi gian (da nam trong nguon, kho doc theo nguon)
    "factoryCode", "factory", "factoryPks", "factoryCodes", "from", "to", "time_range", "timeRange",
    "fromDate", "toDate", "startDate", "endDate", "month", "week", "date",
    # phan trang / sap xep / hien thi
    # (B80) page/pageNumber/offset/size/pageSize/limit KHONG o day: xet rieng bang _phan_trang_hep. state/order cung bo:
    # state co ~1625 luot gia tri ma (danh muc B67), order co dang so chung tu -> co the la loc that.
    "sort", "orderBy", "sortBy", "sortOrder",
    "view", "displayType", "searchType", "searchBy", "locale", "lang",
    # gom nhom (featureCode KHONG o day: tester S3 coi featureCode la la -> khong chac thi khong so)
    "group_by", "groupBy",
))
# finalYn / reflect: tuong duong kho CHI khi == "Y" (kho loc final_yn='Y' + i_reflect='Y' nhu API); "N"/khac = thu hep khac kho.
_KHOA_YN = frozenset(k.lower() for k in ("finalYn", "reflect", "iReflect"))
# B80: phan trang chi trung lap khi la TRANG DAU va trang du. Nguong "trang du" = 1000 = pageSize/size nho nhat ma
# templates.yaml tu gui (1000 / 5000, adapter tu keo het cac trang). Nho hon 1000 / khong phai so / <=0 = bang mot phan.
_KHOA_PAGE = frozenset(("page", "pagenumber"))
_KHOA_OFFSET = frozenset(("offset",))
_KHOA_CO = frozenset(("size", "pagesize", "limit"))
_TRANG_DU = 1000


def _phan_trang_hep(kl: str, v: Any) -> bool:
    """True neu khoa phan trang (da bo gia tri rong) lam bang chi la MOT PHAN so voi kho."""
    try:
        n = int(str(v).strip())
    except (TypeError, ValueError):
        return True  # khong doc ra so -> khong chac -> coi la thu hep
    if isinstance(v, bool):
        return True
    if kl in _KHOA_PAGE:
        return n not in (0, 1)
    if kl in _KHOA_OFFSET:
        return n != 0
    return n < _TRANG_DU


_CHI_SO_LICH_SU = ("oee", "plan_attainment", "defect")  # thu tu thu; chi so dau gop duoc tren bang hien thang


def _khoa_loc_hep(loc: Any) -> list:
    """Ten cac khoa loc lam hep pham vi bang so voi kho (deny-by-default): khoa ngoai _KHOA_TRUNG_LAP co gia tri that;
    finalYn / reflect khac "Y". Rong / None / [] / {} = khong loc. Loc khong phai dict -> [] (khong co gi de so)."""
    if not isinstance(loc, dict):
        return []
    hep = []
    for k, v in loc.items():
        if v is None or (isinstance(v, (str, list, tuple, dict, set)) and len(v) == 0):
            continue
        if isinstance(v, str) and not v.strip():
            continue
        kl = str(k).lower()
        if kl in _KHOA_YN:
            if str(v).strip().upper() != "Y":
                hep.append(str(k))
        elif kl in _KHOA_PAGE or kl in _KHOA_OFFSET or kl in _KHOA_CO:
            if _phan_trang_hep(kl, v):
                hep.append(str(k))
        elif kl not in _KHOA_TRUNG_LAP:
            hep.append(str(k))
    return sorted(hep)


# B80/b2 + B81 (vong 2): "sep bao target OEE 90%" la ke lai loi nguoi khac, khong phai lenh cua CHINH nguoi hoi -> khong
# luu nguong. DAO LOGIC so voi vong 1 (neo dau cau + danh sach chu the co dinh -> lot vo han: "CEO said", "anh Nam noi",
# "...라고 사장님이 했어", "target 90% theo sep"): cau co cum nguong chi duoc LUU khi khong co dau hieu ke lai / trich /
# nghe noi o BAT KY dau trong cau, tru khi co dau hieu LENH gui toi Sun (dong tu dat / set / luu / 설정하라고 ... sau dong
# tu ke; "anh/em/giup/cho toi + dat" sau "theo X"). Khong chac -> khong luu (nguoi dung nhac lai "dat ngưỡng ..." la xong).
# Chuoi da qua _chuan (thuong, bo dau vi, giu Hangul).
_LENH_RE = re.compile(r"\b(?:dat|set|luu|chon|doi thanh|cap nhat|ap dung|hay|giup|cho toi|em oi)\b")
# "X bao / noi / keu / muon ..." voi X la BAT KY tu (ten rieng, chuc danh, dai tu); tru ngoi thu nhat ("toi muon dat ...").
# Loai cac tu ghep khong phai dong tu ke: bao cao, bao dong, noi dung, noi bo ...
_KE_LAI_VI_RE = re.compile(r"(?:\b(?P<truoc>[a-z0-9]+)\s+)?\b(?P<chu>[a-z0-9]+)\s+(?:bao la|noi la|bao|noi|keu|yeu cau|muon|cho biet|dan|nhac|de nghi|"
                           r"tuyen bo|cho rang)\b(?!\s+(?:cao|dong|nhieu|gio|lau|ve|thuc|tri|hanh|hiem|dam|nhau|bo|dung|"
                           r"nay|do|tai|chung|that|chuyen|kia|ay|nao|xa|gan|mien|vu|thanh|hien))")
_NGOI_THU_NHAT = frozenset(("toi", "em", "anh", "minh", "tui", "ban", "chi", "i", "we", "you", "please", "who", "as",
                            "that", "what"))
_TRUOC_CHU_THAT = frozenset(("", "va", "hay", "nho", "giup", "cho", "ho", "thi", "neu", "la", "rang", "vi", "nhung", "khi", "de",
                             "oi", "nay", "nhe", "da", "cung", "van", "luon", "dang", "se", "chi"))
_VAI_VI = (r"(?:sep|giam doc|quan ly|truong \w+|ban giam doc|khach(?: hang)?|ben \w+|cap tren|ong chu|ba chu|"
           r"anh ay|chi ay|ong ay|ba ay|co ay|nguoi ta|ceo|boss)")
# "theo X thi ..." / "theo sep ..." (dau cau) = trich quan diem. "theo toi / theo nguong OEE 90% thi line nao dat" thi khong.
_KE_LAI_THEO_RE = re.compile(r"^\s*theo\s+(?:" + _VAI_VI + r"\b|(?!toi\b|minh\b|tui\b|em\b|nguong\b|target\b|muc\b|kpi\b|"
                             r"ke hoach\b|bao cao\b|so lieu\b|du lieu\b)\w+(?:\s+\w+){0,2}?\s+thi\b)")
_CMD_VI_RE = re.compile(r"\b(?:(?:anh|em)\s+(?:oi\s+)?(?:hay\s+)?|(?:giup|ho|cho)\s+(?:toi|minh|em|anh)?\s*(?:hay\s+)?|"
                        r"(?:hay|nho)\s+)(?:dat|set|luu|chon|doi thanh|cap nhat|ap dung)\b")
# trich dan CUOI cau: "target OEE 90% theo sep", "..., according to my boss"
_KE_LAI_CUOI_RE = re.compile(r"\btheo\s+(?:" + _VAI_VI + r"|(?:anh|chi|ong|ba|co)\s+\w+)\s*[.!?]*\s*$")
_KE_LAI_NGHE_RE = re.compile(r"\b(?:nghe noi|nghe don|nghe bao|nghe ke|nghe dau|hinh nhu|i heard|heard that|apparently|"
                             r"supposedly|allegedly|reportedly|rumou?rs?|i was told|they say|people say|word is)\b"
                             r"|다던데|라던데|다더라|것\s*같|들었|소문|듣기로")
_CHU_EN_NGOAI = r"(?:boss|manager|director|supervisor|superior|customer|client|management|ceo|him|her|them|he|she|they)"
_KE_LAI_ACC_RE = re.compile(r"\baccording to\s+(?:(?:my|our|the|his|her|their)\s+)?" + _CHU_EN_NGOAI + r"\b")
_CMD_EN_RE = re.compile(r"\bplease\b|\b(?:for|to) (?:me|us)\b|\b(?:me|us) (?:to )?(?:set|apply|save|change|update)\b")
_KE_LAI_EN_RE = re.compile(r"\b(?P<chu>[a-z0-9']+)\s+(?:said|says|told|tells|wants?|wanted|asked|asks|requested|requires?|"
                           r"mentioned|insists?|claims?)\b")
_LENH_EN_RE = re.compile(r"(?<!\bis )(?<!\bwas )(?<!\bbe )(?<!\bare )\b(?:set|apply|save|change|update|configure|"
                         r"please|store)\b")
_KO_CHU = r"(?:사장|부장|팀장|과장|이사|대표|고객|매니저|상사|감독|그분|그 사람|그가|그녀|그들|저분|거래처)"
# ko, BAT KY vi tri: "...라고 (chu the) 했어", 래요 / 대요 / 하더라 / 라던데 ..., hoac chu the + dong tu nguyen vong / chi thi
_KE_LAI_KO_RE = re.compile(r"라고\s*(?:\S{0,12}\s*){0,3}(?:했|하더라|하던데|하셨|말했|말씀|그랬)|래요|대요|이래(?![가-힣])|하더라|하던데|"
                           r"라는데|라네|랍니다|" + _KO_CHU + r"[^,.;:!?]{0,40}?(?:말씀|말로는|말에 따르면|원하|원해|요구|지시|얘기|이야기|"
                           r"했어|했다|했습니다|했대|하셨)")
_LENH_KO_RE = re.compile(r"(?:설정|저장|적용|변경|지정|입력|바꿔|등록)\s*(?:하라고|해\s*줘|해\s*주세요|하세요|해라|하라)")
# B83: cau MO DAU bang dong tu lenh gui Sun ("đặt / hãy đặt / set ... theo yeu cau cua sep / vi sep bao / boss said so")
# = lenh cua chinh nguoi hoi, duoi trich dan chi la ly do -> luu. vi xet tren chuoi CON DAU: sau _chuan "đặt" (lenh) va
# "đạt" (dat duoc) cung la "dat"; khong dau ("dat target ... theo sep") khong phan biet duoc -> giu chan (huong an toan).
_LENH_DAU_VI_RE = re.compile(r"^[\s*_~.,!•-]*(?:(?:sun|em|anh|chị|bạn)\s+ơi\s*[,!:.]?\s*)?"
                             r"(?:(?:hãy|nhớ|làm ơn|vui lòng|xin)\s+)?(?:(?:giúp|hộ|cho)\s+(?:tôi|mình|em|anh|tui)\s+)?"
                             r"(?:hãy\s+)?(?:đặt|lưu|chọn|đổi|cập nhật|áp dụng|set)(?![^\W\d_])(?!\s*[:\-–—])")
_LENH_DAU_EN_RE = re.compile(r"^[\s*_~.,!•-]*(?:(?:hey|hi)\s+)?(?:sun\s*[,!:]?\s*)?(?:(?:please|pls|kindly)\s+)?"
                             r"(?:set|apply|save|change|update|configure|store)\b(?!\s*[:\-–—])")
# kenh ke lai bo sung (B83): "per / as per the boss", "đồn là / tin đồn", "sếp chốt / quyết / chỉ thị", ko 그러더라 / "...90%래"
_KE_LAI_PER_RE = re.compile(r"(?:^|[\s,;(])(?:as\s+)?per\s+(?:(?:my|our|the|his|her|their)\s+)?" + _CHU_EN_NGOAI + r"\b")
_KE_LAI_DON_RE = re.compile(r"\b(?:don (?:la|rang)|tin don|loi don|(?:nguoi ta|ho|thien ha) don)\b")
# vai cu the (sep / giam doc / anh Nam ...) + "(da) chot / quyet / chi thi / ra lenh / dat (ra)" = nguoi khac dat, nguoi hoi ke lai.
# Chi vai + ten co danh xung (khong BAT KY tu): "Ok chốt target 90%", "target đặt 90%" la loi cua chinh nguoi hoi.
_KE_LAI_VI2_RE = re.compile(r"\b(?:" + _VAI_VI + r"|(?:anh|chi|ong|ba|co)\s+(?!(?:oi|hay|giup|nho|cu|lam|se|da|vui|muon|can|phai|thu|co|duoc|nen|tu|cung|van|dang|"
                            r"vua|moi|xin|lai|cho|ho|di|toi|minh|em|chi|dinh|tinh|gio|nay|ay|kia|thi|va|voi|de|ma|la|"
                            r"luon|chac|hoi|nhe|nha|cu|that|qua|bao|noi|keu|yeu|dan|nhac|bieu|nghi|thay|tinh|ra|bat|kiem)\b)[a-z]+)\s+(?:(?:da|vua|moi)\s+)?(?:chot|quyet|quyet dinh|chi thi|ra lenh|an dinh|dat)\b")
# en: "the boss / my manager / he set (the) OEE target ..." (qua khu, chu the ngoai)
_KE_LAI_EN2_RE = re.compile(r"\b" + _CHU_EN_NGOAI + r"\s+(?:(?:has|had|already|just)\s+)*(?:set|decided|fixed|chose|picked)\b")
# 래 (rut gon 라고 해) dung ngay sau danh tu / so: "목표 90%래", "90이래"; loai tu thuong ket thuc bang 래
# (미래 tuong lai, 원래, 그래, 저래, 요래, 노래, 아래 duoi, 오래, 거래 giao dich, 내래).
_KE_LAI_KO2_RE = re.compile(r"그러(?:더라|던데|시더라|셨|더군)|그랬(?:어|대|다|습니다)|(?<![미원그저요노아오거내])래(?![가-힣])")


def _lenh_dau_cau(cau: Any, c: str) -> bool:
    raw = "".join(ch for ch in unicodedata.normalize("NFKC", str(cau or "")[:400]).lower()
                  if unicodedata.category(ch) != "Cf")
    return bool(_LENH_DAU_VI_RE.match(raw) or _LENH_DAU_EN_RE.match(c))


# B84 s2: "anh Bảo chốt target 90%" — "Bảo" VIET HOA sau danh xung = TEN rieng (khong phai dong tu "bao"), nhung _chuan bo dau +
# chu hoa nen "Bảo" == "bảo" va VI2 phai loai "bao" khoi ten. Nhan ten tren chuoi GOC theo LOP (danh xung + tu ke viet hoa dang
# "Xxx", khong gom "BẢO" ca hoa), roi coi nhu nguoi thu ba: "(da) chot / quyet / ra lenh / dat" ngay sau ten = nguoi khac dat.
# Ten + dong tu ke + lenh ("anh Bảo bảo đặt ...") cung hinh thu voi "anh Nam nói đặt ..." (B81: LUU) nen KHONG xu o day.
_TEN_DONG_TU_RE = re.compile(r"(?<![^\W\d_])(?:[Aa]nh|[Cc]hị|[Ee]m|[Ôô]ng|[Bb]à|[Cc]ô|[Bb]ạn)\s+(?:Bảo|Nói|Kêu|Dặn|Nhắc)(?![^\W\d_])")
_SAU_TEN_RE = re.compile(r"\s*(?:(?:da|vua|moi)\s+)?(?:chot|quyet dinh|quyet|chi thi|ra lenh|an dinh|dat)\b")


def _ten_rieng_ke_lai(cau: Any, chuan: Any) -> bool:
    raw = unicodedata.normalize("NFKC", str(cau or "")[:400])
    m = _TEN_DONG_TU_RE.search(raw)
    if not m:
        return False
    sau = chuan(raw[m.end():])
    m2 = _SAU_TEN_RE.match(sau)
    return bool(m2) and _LENH_RE.search(sau[m2.end():]) is None


def _la_loi_ke_lai(cau: Any, chuan: Any) -> bool:
    try:
        c = chuan(str(cau or "")[:400])
        if _lenh_dau_cau(cau, c):
            return False
        if _ten_rieng_ke_lai(cau, chuan):
            return True
        if _KE_LAI_KO2_RE.search(c):
            return _LENH_KO_RE.search(c) is None
        if _KE_LAI_PER_RE.search(c):
            return _CMD_EN_RE.search(c) is None
        if _KE_LAI_DON_RE.search(c):
            return True
        m = _KE_LAI_VI2_RE.search(c)
        if m:
            return _LENH_RE.search(c[m.end():]) is None
        m = _KE_LAI_EN2_RE.search(c)
        if m:
            return _LENH_EN_RE.search(c[m.end():]) is None
        if _KE_LAI_KO_RE.search(c):
            return _LENH_KO_RE.search(c) is None
        if _KE_LAI_NGHE_RE.search(c):
            return True
        if _KE_LAI_CUOI_RE.search(c):
            return True
        m = _KE_LAI_THEO_RE.match(c)
        if m:
            return _CMD_VI_RE.search(c[m.end():]) is None
        if _KE_LAI_ACC_RE.search(c):
            return _CMD_EN_RE.search(c) is None
        for m in _KE_LAI_VI_RE.finditer(c):
            # "sep toi noi" / "sep cua anh bao": dai tu ngoi 1 sau mot danh tu = sep CUA toi -> van la ke lai
            if m.group("chu") not in _NGOI_THU_NHAT or (m.group("truoc") or "") not in _TRUOC_CHU_THAT:
                return _LENH_RE.search(c[m.end():]) is None
        for m in _KE_LAI_EN_RE.finditer(c):
            if m.group("chu") not in _NGOI_THU_NHAT:
                return _LENH_EN_RE.search(c[m.end():]) is None
        return False
    except Exception:  # noqa: BLE001
        return False


async def _lich_su_cho_bang(rows: Any, nguon: Any, loc: Any = None) -> Any:
    """B65-3d L3: lich su ky dong (ky truoc cung do dai + 3 thang lich truoc) cho nd["moc"]["lich_su"], hoac None.

    CHI doc kho sun_dw (ban sao), CHI khi ky DONG: ky mo -> None, 0 luot kho (ky mo so voi ky dong la khap khieng,
    MES live giu nguyen). Nha may cua cau hoi duy nhat (FAC01 / DJVN1 khong lan). Moi phia phai qua
    calendar_range_closed (thang da dong + ban sao phu du); thieu / DwUnavailable / loi -> phia do None -> lich_su ghi
    chu "kho chua co du lieu ky dong", KHONG goi API thay (khong ghep kho + API). Bang da loc (line / model / ...):
    kho do ca nha may nen so voi bang loc la lech pham vi -> bo + ghi chu. Khong nem loi."""
    try:
        from app.ai import moc_noi_tai as _mn
        from app.ai import lich_ca as _lc
        from app.adapters import dw_reader as _dw
        from app.planner import chi_so as _cs

        if not isinstance(rows, list) or not rows:
            return None
        s = nguon if isinstance(nguon, dict) else {}
        k_tu, k_den = str(s.get("from") or "")[:10], str(s.get("to") or "")[:10]
        a, b = _mn._ngay(k_tu), _mn._ngay(k_den)
        # Ky mo theo NGAY SX (06:00): 00:00-05:59 ky hom qua van mo (cung luat nhan_dinh). calendar_range_closed ben duoi
        # giu nghia lich (kho chot theo thang lich) - dung nghia cua kho.
        if a is None or b is None or b < a or _lc.ky_con_chay_sx(k_den):
            return None
        t = next((x for x in _CHI_SO_LICH_SU if _cs.gop(rows, x).get("gop")), None)
        if t is None:
            return None
        hep = _khoa_loc_hep(loc)
        if hep:
            return [{"co": False, "so": [], "line": [], "bo": [{"phia": None, "ly_do": "loc", "nhan": None}],
                     "ghi_chu": ["bảng đã lọc theo %s, kho tính cả nhà máy — chưa so lịch sử" % ", ".join(k[:30] for k in hep)[:80]]}]
        fac = str(s.get("factory") or "").strip()
        if not fac:
            return None
        try:
            from app.planner.factory_registry import api_code
            code = str(api_code(fac))
        except Exception:  # noqa: BLE001
            code = fac
        if not _dw.enabled():
            return [_mn.lich_su(rows, None, None, t)]

        async def doc(ky: Any) -> Any:
            if ky is None:
                return None
            try:
                if not await _dw.calendar_range_closed(code, ky[0], ky[1]):
                    return None
                if t == "oee":
                    got = await _dw.oee_range(code, ky[0], ky[1])
                    return _mn.dong_oee_kho(got.get("rows") or [])
                got = await _dw.po_range(code, ky[0], ky[1])
                return list(got.get("rows") or [])
            except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
                raise
            except Exception as e:  # noqa: BLE001 — DwUnavailable hay loi khac: bo phia nay, khong ve API
                logger.info("[Moc] lich su kho bo qua (%s)", type(e).__name__)
                return None

        kt, bt = _mn.ky_truoc(a, b), _mn.ba_thang_truoc(a)
        return [_mn.lich_su(rows, await doc(kt), await doc(bt), t, nhan_ky_truoc=_mn.nhan_ky(kt),
                            nhan_3thang=_mn.nhan_ky(bt))]
    except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
        raise
    except Exception as e:  # noqa: BLE001 — lich su la phan them
        logger.warning("[Moc] lich su bo qua: %s", type(e).__name__)
        return None


def _empty_result_message(execution_plan: dict, locale: str) -> str:
    """Cau bang rong DAY DU (cau chinh + dong "Bo loc da dung") — giu cho ben goi / test cu. /analyze dung
    _empty_result_core: dong bo loc do khung_tra_loi.lap dat o CUOI cho moi nhanh (B101)."""
    plan = execution_plan if isinstance(execution_plan, dict) else {}
    return _empty_result_core(plan, locale) + _dong_bo_loc(plan, locale)


def _empty_result_core(execution_plan: dict, locale: str) -> str:
    plan = execution_plan if isinstance(execution_plan, dict) else {}
    # Adapter biet ro VI SAO rong (vd: ban nhu cau thang nay chua duyet) thi
    # noi dung ly do do, dung cau chung chung "chua co du lieu".
    _note = plan.get("_empty_note")
    if isinstance(_note, dict) and _note.get("ma"):
        # BAI 56 v5: adapter tra ma + tham so tho (supply), cau theo ngon ngu o khung_tra_loi
        _note = ktl.cau(str(_note["ma"]), locale, **{k: v for k, v in _note.items() if k != "ma"})
    if isinstance(_note, str) and _note.strip():
        # B65-7 (chu SP 16/10, hoi thoai 1861): moi cau rong neu bo loc da dung, ke ca khi adapter biet ly do
        return _note.strip()
    fs = plan.get("filters") if isinstance(plan.get("filters"), dict) else {}
    entity = str(plan.get("entity") or "")
    d_from, d_to = str(fs.get("from") or ""), str(fs.get("to") or "")
    period = _period_phrase(d_from, d_to, locale)

    factory = ""
    if fs.get("factoryCode"):
        try:
            from app.planner.factory_registry import display_name
            factory = display_name(str(fs["factoryCode"]))
        except Exception:
            factory = str(fs["factoryCode"])

    label_pair = _EVENT_ENTITY_LABELS.get(entity)
    is_event = label_pair is not None
    if not label_pair:
        label_pair = _DATA_ENTITY_LABELS.get(entity)
    label = _label_for_locale("metric", entity, label_pair[0], label_pair[1], locale) if label_pair else ktl.cau("rong_nhan_mac_dinh", locale)

    where = ktl.cau("rong_noi", locale, ten=factory) if factory else ""
    when = ktl.cau("rong_luc", locale, ky=period) if period else ""

    from datetime import date as _date
    try:
        t = _date.fromisoformat(d_to[:10]) if d_to else None
        f = _date.fromisoformat(d_from[:10]) if d_from else None
    except (TypeError, ValueError):
        t = f = None
    today = gio_vn.hom_nay()
    in_future = bool(f and f > today)
    from app.ai import lich_ca as _lc_so  # ngay SX 06:00: 00:00-05:59 ky hom qua van mo
    still_open = bool(t and not in_future and _lc_so.ky_con_chay_sx(t))

    tail = ""
    if in_future:
        # Noi "khong co loi nao duoc ghi nhan" cho mot ky CHUA DEN la ket luan
        # sai ve thuc te — chi la ky do chua xay ra.
        head = ktl.cau("rong_chua_den", locale, ky=period, nhan=label, noi=where)
    elif is_event:
        head = ktl.cau("rong_su_kien", locale, nhan=label, noi=where, luc=when)
        if still_open:
            tail = ktl.cau("ky_mo_rong", locale)
    else:
        head = ktl.cau("rong_du_lieu", locale, nhan=label, noi=where, luc=when)
        if still_open:
            tail = ktl.cau("ky_mo_rong", locale)

    # Chi goi y noi dieu kien khi that su co dieu kien de noi.
    narrowing = [k for k in ("lineCode", "equipmentCode", "processCode", "modelId") if fs.get(k)]
    if narrowing and is_event:
        tail += ktl.cau("rong_loc_theo", locale, ds=", ".join(narrowing))
    return head + tail


# Khoa bo loc -> ma ten (khung_tra_loi.ten_loc_*), thu tu hien thi
_BO_LOC_TEN = (
    ("lineCode", "ten_loc_line"), ("lineCodes", "ten_loc_lines"), ("lineName", "ten_loc_line_name"),
    ("modelCode", "ten_loc_model"), ("modelCodes", "ten_loc_models"), ("equipmentCode", "ten_loc_may"),
    ("processCode", "ten_loc_cong_doan"), ("materialCode", "ten_loc_vat_tu"),
    ("partnerCode", "ten_loc_ncc"),
)


def _dong_bo_loc(plan: dict, locale) -> str:
    """Dong "Bo loc da dung: nha may · ky · line/model/may · chi so" — doc tu ke hoach DA CHAY, khong tu cau hoi."""
    plan = plan if isinstance(plan, dict) else {}
    fs = plan.get("filters") if isinstance(plan.get("filters"), dict) else {}
    phan = []
    if fs.get("factoryCode"):
        try:
            from app.planner.factory_registry import display_name
            nm = display_name(str(fs["factoryCode"]))
        except Exception:  # noqa: BLE001
            nm = str(fs["factoryCode"])
        phan.append(ktl.cau("loc_nha_may", locale, v=nm))
    ky = _period_phrase(str(fs.get("from") or ""), str(fs.get("to") or ""), locale)
    if ky:
        phan.append(ktl.cau("loc_ky", locale, v=ky))
    for k, ma_ten in _BO_LOC_TEN:
        v = fs.get(k)
        if isinstance(v, (list, tuple)):
            v = ", ".join(str(x) for x in v if x not in (None, ""))
        if v not in (None, "") and str(v).strip():
            phan.append("%s %s" % (ktl.cau(ma_ten, locale), str(v).strip()))
    entity = str(plan.get("entity") or "")
    lp = _EVENT_ENTITY_LABELS.get(entity) or _DATA_ENTITY_LABELS.get(entity)
    if lp:
        phan.append(ktl.cau("loc_chi_so", locale, v=_label_for_locale("metric", entity, lp[0], lp[1], locale)))
    if not phan:
        return ""
    return ktl.cau("loc_dong", locale, ds=" · ".join(phan))


def _khung_tu_ke_hoach(plan: dict, locale: str) -> str | None:
    """B98+B101: dong KHUNG (chi so · nha may · ky) tu ke hoach / decision DA CHAY — entity + filters factoryCode /
    from / to, khong tu cau hoi, khong LLM. Moi duong co du lieu dung chung ham nay; ngay / gio trong khung ghi vao
    nguon kiem_so. Loi -> None (giu cau tra loi, khong vo)."""
    from app.ai import khung_tra_loi as _ktl
    try:
        plan = plan if isinstance(plan, dict) else {}
        fs = plan.get("filters") if isinstance(plan.get("filters"), dict) else {}
        ent = str(plan.get("entity") or "")
        cs = _ktl.frame_label(ent, locale)
        nm = None
        if fs.get("factoryCode"):
            try:
                from app.planner.factory_registry import display_name as _dn
                nm = _dn(str(fs["factoryCode"]))
            except Exception:  # noqa: BLE001
                nm = str(fs["factoryCode"])
        k = _ktl.dong_khung(cs, nm, fs.get("from"), fs.get("to"), locale)
        # GS E889 item 3: a het_ca answer must state the actual window it
        # ran on (the frame line names only the days). The hours ride on
        # the plan's time_result / filters when the deciding path put them
        # there; without them the frame line stays as before.
        _tr = plan.get("time_result") if isinstance(plan.get("time_result"), dict) else {}
        _detail = str(_tr.get("do_chi_tiet") or "")
        _kh = plan.get("khung") if isinstance(plan.get("khung"), dict) else {}
        _tgk = _kh.get("thoi_gian") if isinstance(_kh.get("thoi_gian"), dict) else {}
        _gt = _tr.get("gio_tu") or fs.get("gio_tu")
        _gd = _tr.get("gio_den") or fs.get("gio_den")
        # GS E900 (plan A of E899): the tier-4 adapters resolve a het_ca
        # end to real hours + the real end date, and _ke_pi / _ke_ds copy
        # gio_tu / gio_den / ngay_den into filters when the plan window
        # ends at het_ca. A full trio is the gate: the end date comes
        # from the adapter (ngay_den), never from fs["to"] (the run day)
        # and never computed here. A plan whose adapter returned no
        # hours keeps the day-only frame line, as before.
        _end_date = _tr.get("ngay_den") or fs.get("ngay_den")
        _span = ""
        if _gt and _gd and _end_date:
            _span = _ktl.dong_khoang_het_ca(fs.get("from"), _gt, _end_date, _gd, locale)
        elif _gt and _gd and ("het_ca" in _detail or "het-ca" in _detail or str(_tgk.get("ket_thuc") or "") == "het_ca"):
            # E889 fallback, kept for plans that carry the hours on
            # time_result with from/to already naming both days.
            _span = _ktl.dong_khoang_het_ca(fs.get("from"), _gt, fs.get("to"), _gd, locale)
        if _span:
            k = "%s\n%s" % (k, _span)
        kiem_so.ghi_nguon(van_ban=k)  # B65-2: dong khung do ma gan -> ngay / gio co nguon
        return k
    except Exception as e:  # noqa: BLE001
        logger.warning("[KhungTraLoi] khong dung duoc dong khung: %s", type(e).__name__)
        return None



# Cum chi thoi gian trong cau (dung chung cho viec kiem tra cau goc va cau viet lai): doc span cua
# time_expressions.hieu_thoi_gian, khong con regex rieng (B65-4b).
def _cum_thoi_gian(text: str, today=None) -> list:
    """B65-4b: cac cum moc / hoi_lai bo doc trung tam thay trong cau, BO cum "now" ("dang", "hien tai"):
    "PO dang chay", "hang dang ve" la trang thai, khong phai nguoi dung noi ky. Thay regex thoi gian rieng cu
    (moi lop mot danh sach rieng, lech voi time_expressions.yaml). Loi doc -> [] (nhu cau khong co ky)."""
    try:
        from app.planner import time_expressions as _te

        raw = str(text or "")
        out = []
        for x in _te.hieu_thoi_gian(raw, today):
            if x.get("loai") not in ("moc", "hoi_lai"):
                continue
            truoc = raw[:x["span"][0]].split()
            sau_noi = bool(truoc) and truoc[-1].lower() in _NOI_SAU
            if x.get("key") == "now" and not sau_noi:
                # "now" chi tinh khi la DAU CUOI cua khoang ("tu 01/01 den hien tai", "until now"): regex cu
                # bat "den hien tai" nen cau do co ky; "dang chay" dung rieng thi khong.
                continue
            if x.get("key") == "today" and x.get("text", "").strip().lower() == "nay" and not sau_noi and not "".join(truoc).strip("​‌‍⁠﻿­"):
                # "nay ban the nao" DAU cau: loi chao, regex cu khong bat. B65-8 L2: "nay" giua cau co dau ("san
                # luong TMS nay the nao") la hom nay that -> giu.
                continue
            out.append(x)
        return out
    except Exception as e:  # noqa: BLE001 — bo gac khong duoc lam hong cau tra loi
        logger.warning("[ThoiGian] _cum_thoi_gian loi (bo qua): %s", type(e).__name__)
        return []


def _has_time_phrase(text: str, today=None) -> bool:
    return bool(_cum_thoi_gian(text, today))


# B65-8 L2: cau hoi HUONG TUONG LAI hop le cho ky chua toi (ke hoach, du bao, muc tieu, don hang/lich giao — MES
# co truoc) -> van di tiep binh thuong. Vong sua 2: mot BANG danh tu (vi/en/ko), them tu moi o day.
_DANH_TU_TUONG_LAI = (
    # vi (co dau / khong dau)
    r"k[eế]\s*ho[aạ]ch", r"d[uự]\s*ki[eế]n", r"d[uự]\s*b[aá]o", r"d[uự]\s*t[ií]nh", r"m[uụ]c\s*ti[eê]u",
    r"ch[iỉ]\s*ti[eê]u", r"[dđ][oơ]n\s*h[aà]ng", r"giao\s*h[aà]ng", r"l[iị]ch\s*giao", r"h[aạ]n\s*giao",
    r"l[iị]ch\s*s[aả]n\s*xu[aấ]t", r"\bpo\b",
    # en
    r"\bplan(?:s|ned|ning)?\b", r"\bforecast(?:s|ed|ing)?\b", r"\bproject(?:ed|ion|ions)\b", r"\btargets?\b",
    r"\bgoals?\b", r"\borders?\b", r"\bdue\b", r"\bschedul(?:e|es|ed|ing)\b", r"\bdeliver(?:y|ies|ed)?\b",
    r"\beta\b", r"\bbudget(?:s|ed)?\b",
    # ko (수주 = "\uc218\uc8fc" viet escape: chu 주 trong 수주 khong phai "tuan", tranh dem nham la regex thoi gian)
    r"계획", r"예측", r"목표", r"납기", r"일정", r"\uc218\uc8fc", r"예정",
)
_HOI_KE_HOACH = re.compile("|".join(_DANH_TU_TUONG_LAI), re.I)


def _nhan_ky(a: str, b: str, ngon_ngu: str) -> str:
    """Nhan ky theo ngon ngu tra loi tu from/to (khong lay chu nguoi dung go: cau en/ko khong duoc giu chu vi)."""
    import calendar as _cal
    import datetime as _dtm

    d0, d1 = _dtm.date.fromisoformat(a), _dtm.date.fromisoformat(b)
    cuoi_thang = d1.day == _cal.monthrange(d1.year, d1.month)[1]
    if d0 == d1:
        return {"ko": "%d년 %d월 %d일" % (d0.year, d0.month, d0.day)}.get(ngon_ngu, d0.strftime("%d/%m/%Y"))
    if d0.year == d1.year and (d0.month, d0.day) == (1, 1) and (d1.month, d1.day) == (12, 31):
        return {"ko": "%d년" % d0.year, "vi": "năm %d" % d0.year}.get(ngon_ngu, "%d" % d0.year)
    if d0.day == 1 and cuoi_thang and d0.year == d1.year:
        if d0.month == d1.month:
            return {"ko": "%d년 %d월" % (d0.year, d0.month), "vi": "tháng %d/%d" % (d0.month, d0.year)}.get(
                ngon_ngu, "%s %d" % (_cal.month_name[d0.month], d0.year))
        if d0.month % 3 == 1 and d1.month == d0.month + 2:
            q = (d0.month - 1) // 3 + 1
            return {"ko": "%d년 %d분기" % (d0.year, q), "vi": "quý %d/%d" % (q, d0.year)}.get(
                ngon_ngu, "Q%d %d" % (q, d0.year))
    return ""


def _cau_ky_tuong_lai(locale=None, today=None, tool_plan=None, text=None) -> str | None:
    """B65-8 L2 + E138-R5C D1: ky HOAN TOAN o tuong lai theo phieu (args.from/to + time_result) -> cau tra loi co
    dinh "chua toi" (khong qua LLM, khong goi MES). Cong cu ke hoach (lich_san_xuat / hang_dang_ve) va cau kiem
    tra ke hoach (khung.y_dinh=kiem_tra_ke_hoach) co so tuong lai hop le -> None. Loi doc -> None (khong chan cau hoi)."""
    try:
        if not isinstance(tool_plan, dict):
            return None  # E158: no ticket -> no future-period verdict from the raw question
        if str(tool_plan.get("kind") or "").strip().lower() in ("chat", "about_result"):
            return None
        khung = tool_plan.get("khung") if isinstance(tool_plan.get("khung"), dict) else {}
        if str(tool_plan.get("tool") or "") in ("lich_san_xuat", "hang_dang_ve") or khung.get("y_dinh") == "kiem_tra_ke_hoach":
            return None
        args = tool_plan.get("args") if isinstance(tool_plan.get("args"), dict) else {}
        tr = tool_plan.get("time_result") if isinstance(tool_plan.get("time_result"), dict) else {}
        frm = str(args.get("from") or tr.get("from") or "")[:10]
        to = str(args.get("to") or tr.get("to") or "")[:10]
        _sau_nay = bool(frm and to and frm > str(today or gio_vn.hom_nay())[:10])
        if tr.get("hoi_lai") != "tuong_lai" and not _sau_nay:
            return None
        tg = khung.get("thoi_gian") if isinstance(khung.get("thoi_gian"), dict) else {}
        phrase = tr.get("phrase") or tr.get("nguyen_van") or tg.get("nguyen_van") or ""
        khoang = ""
        if frm and to:
            tu = "/".join(reversed(frm.split("-")))
            den = "/".join(reversed(to.split("-")))
            khoang = tu if tu == den else "%s–%s" % (tu, den)
        k_ng = 2 if re.search(r"[\uac00-\ud7a3]", str(phrase)) else ktl.ngon_ngu(locale)
        ma_ng = ktl.MA_NGON_NGU[k_ng]
        # vi giu cum ky cua phieu (vd "năm sau"); en/ko dung nhan dich tu from/to
        nhan = (str(phrase).strip() if k_ng == 0 else "") or (_nhan_ky(frm, to, ma_ng) if frm and to else "")
        ky = ("%s(%s)" if k_ng == 2 else "%s (%s)") % (nhan, khoang) if nhan and khoang and nhan != khoang else (nhan or khoang)
        from app.planner.future_period import future_start
        st = future_start(tool_plan, str(today or gio_vn.hom_nay())[:10])
        if st:
            hour, day_iso = st
            if day_iso == str(today or gio_vn.hom_nay())[:10]:
                # GS E889 item 2 + E910: the hint is closed at the
                # working-day start (day_end): from the hour on the
                # previous day to day_end this morning is one working
                # day (H59) and can be retyped as one frame. day_end is
                # this turn's production-day start, set from the Factory
                # Configuration by the E904 turn wiring and read here at
                # call time through day_start.current_day_start(); it is
                # the default 06:00 while unset. An hour before the day
                # start keeps the old open hint. The comparison uses
                # (hour, minute) int pairs, never the 'HH:MM' strings.
                from app.ai.day_start import current_day_start as _turn_day_start
                _end_pair = _turn_day_start()
                _day_end = "%02d:%02d" % _end_pair
                _hh, _mm = hour.split(":")
                if (int(_hh), int(_mm)) >= _end_pair:
                    return ktl.cau("ky_tuong_lai_hour_khep", ma_ng, hour=hour, day_end=_day_end)
                return ktl.cau("ky_tuong_lai_hour", ma_ng, hour=hour)
            day = "/".join(reversed(day_iso.split("-")))[:5]
            return ktl.cau("ky_tuong_lai_day", ma_ng, hour=hour, day=day)
        return ktl.cau("ky_tuong_lai", ma_ng, ky=ky) if ky else None
    except Exception as e:  # noqa: BLE001 — bo gac khong duoc lam hong cau tra loi
        logger.warning("[ThoiGian] _cau_ky_tuong_lai loi (bo qua): %s", type(e).__name__)
        return None


# Dau hieu HOI TIEP trong hoi thoai (khong phai thoi gian): "the con", "con ... thi sao", "how about".
_HOI_TIEP_RE = re.compile(r"(thế\s*còn|the\s*con|còn\s.*\s*thì\s*sao|con\s.*\s*thi\s*sao|còn\s.*\s*thế\s*nào|"
                          r"con\s.*\s*the\s*nao|how\s+about|what\s+about)")


def _dau_hieu_hoi_tiep(t: str, today=None) -> bool:
    """Tin hieu YEU cua _data_request_strength: dau hieu hoi tiep, hoac cau co cum thoi gian (span bo doc
    trung tam — truoc B65-4b la mot regex thoi gian rieng, lech voi time_expressions.yaml)."""
    t = str(t or "")
    try:
        t_ascii = "".join(ch for ch in unicodedata.normalize("NFD", t) if unicodedata.category(ch) != "Mn")
    except Exception:
        t_ascii = t
    if _HOI_TIEP_RE.search(t) or _HOI_TIEP_RE.search(t_ascii):
        return True
    return bool(_cum_thoi_gian(t, today))


def _don_noi_le(cleaned: str) -> str:
    """Sau khi cat cum: gop khoang trang, bo dau phay lac (so sanh chuoi, khong regex thoi gian)."""
    s = " ".join(str(cleaned or "").split())
    return s.replace(" ,", ",").strip(" ,")


def _keep_user_time(original: str, rewritten: str, today=None) -> str:
    """Cau goc khong neu thoi gian thi cau viet lai cung khong duoc neu.

    Rewriter tung bien "hom nay" thanh "thang 8/2026" khi nguoi dung chi doi nha
    may -> tra ve so lieu CA THANG duoi danh nghia mot ngay. Bo cum thoi gian bia
    them de resolver ke thua dung khoang cu tu ngu canh.
    """
    if _has_time_phrase(original, today):
        return rewritten
    if not _has_time_phrase(rewritten, today):
        return rewritten
    cleaned = _don_noi_le(_bo_cum_va_noi(str(rewritten), today, bo_now=False))
    if len(cleaned.split()) < 2:
        return rewritten
    logger.info("[Rewriter] bo cum thoi gian tu bia: '%s' -> '%s'", rewritten, cleaned)
    return cleaned


# Moc NGAY tuyet doi nguoi dung go ("tu 01/07 den 30/07/2026", "ngay 15/09", "15/09/2026"): doc theo KHOA
# cua time_expressions.yaml (B65-4b). "sau ngay 5/9" (after_day) khong o day: giu rieng "ngay 5/9" la doi
# khoang thanh mot ngay \u2014 bo gac trung tam lo cau do.
_KY_NGAY = frozenset(("date_range", "day_month", "day_full", "day_text"))


def _keep_user_dates(original: str, rewritten: str, today=None) -> str:
    """Giu nguyen moc NGAY nguoi dung go; rewriter khong duoc quy ve ca thang."""
    cum = next((x for x in _cum_thoi_gian(original, today)
                if x["loai"] == "moc" and x.get("key") in _KY_NGAY), None)
    if cum is None:
        return rewritten
    # LLM giu dung ngay (viet kieu khac cung duoc, "15/9" -> "15/09/2026"): ngay dau va cuoi cua cum goc
    # deu la dau moc cua mot cum trong cau viet lai.
    dau_moc = set()
    for x in _cum_thoi_gian(rewritten, today):
        if x["loai"] == "moc":
            dau_moc.update((x["from"], x["to"]))
    if {cum["from"], cum["to"]} <= dau_moc:
        return rewritten
    phrase = cum["text"]
    cleaned = _don_noi_le(_bo_cum_va_noi(str(rewritten or ""), today, bo_now=False))
    if len(cleaned.split()) < 2:
        return rewritten
    # Chen truoc ", nha may X" neu co, de cau van tu nhien (so sanh chuoi nhu bo gac trung tam).
    vi_tri = -1
    low = cleaned.lower()
    if len(low) == len(cleaned):
        vi_tri = max(low.rfind(d) for d in _DAU_NHA_MAY)
    fixed = (cleaned[:vi_tri] + " " + phrase + cleaned[vi_tri:]) if vi_tri > 0 else f"{cleaned} {phrase}"
    logger.info("[Rewriter] giu moc ngay cua nguoi dung: '%s' -> '%s'", rewritten, fixed)
    return fixed


# Ky TUONG DOI nguoi dung noi ro — phai giu nguyen van, khong cho LLM quy doi. Theo KHOA cua
# time_expressions.yaml (B65-4b): moi cach viet cua cung mot ky ("tuan truoc", "tuan roi", "last week") deu
# duoc giu, khong phai chi cac cach regex rieng cu liet ke. "thu 7 tuan truoc" (khoa weekday_*) khong o day:
# giu rieng "tuan truoc" la doi ngay thanh ca tuan — bo gac trung tam (_keep_user_central_time) lo cau do.
def _la_ky_tuong_doi(key) -> bool:
    """Khoa rule 'fixed' cua YAML (hom nay, hom qua, tuan/thang/quy/nam nay & truoc) tru 'now' (trang thai,
    khong phai ky) va 'hom kia' (bo gac a2bc113 khong giu -> giu nguyen hanh vi). Loi doc YAML -> False."""
    k = str(key or "")
    if not k or k == "now" or k.startswith("day_before"):
        return False
    try:
        from app.planner import time_expressions as _te

        return any(e["key"] == k and e["rule"] == "fixed" for e in _te._load()["entries"])
    except Exception:  # noqa: BLE001
        return False


def _keep_user_period(original: str, rewritten: str, today=None) -> str:
    """Giu nguyen cum ky tuong doi cua nguoi dung trong cau viet lai."""
    cum = next((x for x in _cum_thoi_gian(original, today)
                if x["loai"] == "moc" and _la_ky_tuong_doi(x.get("key"))), None)
    if cum is None:
        return rewritten
    phrase = cum["text"]
    if phrase.lower() in str(rewritten or "").lower():
        return rewritten
    # Rewriter da quy doi ky thanh moc khac -> go moc do ra, tra lai nguyen van.
    cleaned = _don_noi_le(_bo_cum_va_noi(str(rewritten or ""), today, bo_now=False))
    if len(cleaned.split()) < 2:
        return rewritten
    fixed = f"{cleaned} {phrase}"
    logger.warning("[Rewriter] doi ky '%s' thanh moc khac, da khoi phuc: '%s' -> '%s'",
                   phrase, rewritten, fixed)
    return fixed


# Cho chen lai cum thoi gian: truoc nha may o cuoi cau (rewriter viet ", nha may FAC01").
_DAU_NHA_MAY = (", nhà máy ", ", nha may ", ", factory ", ", 공장 ")
# Tu noi dinh vao cum thoi gian: bo_cum_thoi_gian chi cat dung cum nen de lai "tu den nay",
# "from to", "까지" -> cau sua doc nhu rac. Cat kem cac tu nay khi chung sat cum (so sanh chuoi).
_NOI_TRUOC = frozenset(("từ", "tu", "trong", "vào", "vao", "của", "cua", "from", "since", "in", "during", "of", "for"))
_NOI_SAU = frozenset(("đến", "den", "tới", "toi", "to", "until", "till", "through", "-", "~", "->", "–", "—"))
_BAY_GIO = frozenset(("nay", "giờ", "gio", "now", "present"))
_HAU_TO_KO = ("부터", "까지", "동안")
_DAU_CAU = ",.;:?!"


def _bo_cum_va_noi(raw: str, today, bo_now: bool = True) -> str:
    """Nhu time_expressions.bo_cum_thoi_gian nhung cat kem tu noi / "nay" sat cum (khong regex).
    bo_now=False (bo gac _keep_user_*): giu "dang"/"hien tai" — cat di thi "PO dang chay" thanh "PO chay"."""
    from app.planner import time_expressions as _te

    cuts = []
    for x in _te.hieu_thoi_gian(raw, today):
        if x["loai"] not in ("moc", "hoi_lai"):
            continue
        if not bo_now and x.get("key") == "now":
            continue
        a, b = x["span"]
        while True:                           # tu noi dung truoc cum ("tu", "from", "trong")
            j = a
            while j > 0 and raw[j - 1].isspace():
                j -= 1
            k = j
            while k > 0 and not raw[k - 1].isspace():
                k -= 1
            if k < j and raw[k:j].lower() in _NOI_TRUOC:
                a = k
                continue
            break
        for suf in _HAU_TO_KO:                # tieng Han: tro tu dinh lien sau cum
            if raw.startswith(suf, b):
                b += len(suf)
                break
        sau_noi = False
        while True:                           # "den", "to", roi "nay"/"now" sau cum
            i = b
            while i < len(raw) and raw[i].isspace():
                i += 1
            e = i
            while e < len(raw) and not raw[e].isspace() and raw[e] not in _DAU_CAU:
                e += 1
            w = raw[i:e].lower()
            if e > i and (w in _NOI_SAU or (sau_noi and w in _BAY_GIO)):
                b, sau_noi = e, w in _NOI_SAU
                continue
            break
        cuts.append((a, b))
    parts, i = [], 0
    for a, b in sorted(cuts):
        if a > i:
            parts.append(raw[i:a])
        i = max(i, b)
    parts.append(raw[i:])
    return " ".join(" ".join(parts).split()).replace(" ,", ",").strip(" ,")


def _khop_ky(cau: str, ky: dict, today) -> bool:
    """Cau doc ra DUNG ky `ky`: find() trung from/to, khong cum hoi lai, moi moc khac hoac trung ky
    hoac la chinh ngay cuoi ky ("tu dau nam den hom nay"). Moc khac nua ("... thang 8/2026") la LLM
    da chen ky khac -> khong khop, du find() lay uu tien ra dung ky."""
    from app.planner import time_expressions as _te

    f = _te.find(cau, today)
    if not f or (f["from"], f["to"]) != (ky["from"], ky["to"]):
        return False
    cum = _te.hieu_thoi_gian(cau, today)
    # B65-4b: "dang" (key now) la dong tu chi trang thai ("PO dang chay hom qua"), khong phai ky thu hai
    # khi cau da co moc khac -> bo qua. Cau chi co "now" thi van xet nhu cu.
    co_moc_khac = any(x.get("loai") == "moc" and x.get("key") != "now" for x in cum)
    for x in cum:
        if x["loai"] == "hoi_lai":
            return False
        if co_moc_khac and x.get("key") == "now":
            continue
        if x["loai"] == "moc" and (x["from"], x["to"]) not in ((ky["from"], ky["to"]), (ky["to"], ky["to"])):
            return False
    return True


def _keep_user_central_time(original: str, rewritten: str, today=None) -> str:
    """B64-4: ky nguoi dung noi theo HOM NAY ("tu dau nam", "8 thang gan nhat", "year to date")
    phai doc ra dung ky nhu cau goc. LLM tung quy doi ra "tu thang 1 den thang 10/2026" -> lo toi
    het thang (18 ngay so le). Doc bang bo doc trung tam (time_expressions), khong regex rieng.

    Khong chac thi khong sua: cau goc khong doc ra ky / ky khong theo hom nay / cau goc co nhieu
    ky -> giu cau LLM; sua roi ma van lech -> tra cau goc (mat ke thua con hon sai so).
    """
    try:
        from app.planner import time_expressions as _te

        org, rw = str(original or ""), str(rewritten or "")
        o = _te.find(org, today)
        if not o or not _te.ky_theo_hom_nay(o.get("key")):
            return rewritten
        if not _khop_ky(org, o, today):
            return rewritten                  # cau goc tu no da co ky thu hai: khong biet giu cum nao
        if _khop_ky(rw, o, today):
            return rewritten                  # LLM chep dung hoac doi dang nhung cung ky
        base = _bo_cum_va_noi(rw, today)
        cum = o["text"]
        low = base.lower()
        vi_tri = -1
        if len(low) == len(base):             # lower() doi do dai (vai ky tu hiem) thi vi tri sai -> noi cuoi
            vi_tri = max(low.rfind(d) for d in _DAU_NHA_MAY)
        if vi_tri > 0:
            fixed = base[:vi_tri] + " " + cum + base[vi_tri:]
        else:
            fixed = (base + " " + cum).strip()
        if not _khop_ky(fixed, o, today):
            logger.warning("[Rewriter] ky theo hom nay '%s' bi doi, sua khong duoc -> dung cau goc: '%s'",
                           cum, rewritten)
            return original
        logger.warning("[Rewriter] ky theo hom nay '%s' bi doi, da tra nguyen van: '%s' -> '%s'",
                       cum, rewritten, fixed)
        return fixed
    except Exception as e:  # bo gac khong duoc lam hong ca buoc viet lai
        # chi ten loai loi: chuoi loi tho co the mang host/token (luat B54s)
        logger.warning("[Rewriter] _keep_user_central_time loi (bo qua): %s", type(e).__name__)
        return rewritten


def _sua_surrogate(s: str) -> str:
    """B10s2b1x: surrogate le (Cs, vd "\\ud800" tu JSON) lam JSONResponse / Postgres / Redis vo -> /analyze 500.
    Lam sach MOT lan o cua vao /analyze: cap surrogate hop le (emoji go thanh hai nua) ghep lai thanh mot ky tu, nua
    le thay bang "?" (cung cach app.py lam voi cau hoi lai line). Chuoi khong co surrogate giu nguyen."""
    if not isinstance(s, str) or not any(0xD800 <= ord(c) <= 0xDFFF for c in s):
        return s
    out = []
    i, n = 0, len(s)
    while i < n:
        o = ord(s[i])
        if 0xD800 <= o <= 0xDBFF and i + 1 < n and 0xDC00 <= ord(s[i + 1]) <= 0xDFFF:
            out.append(chr(0x10000 + ((o - 0xD800) << 10) + (ord(s[i + 1]) - 0xDC00)))
            i += 2
            continue
        out.append("?" if 0xD800 <= o <= 0xDFFF else s[i])
        i += 1
    return "".join(out)


def _cau_token_tich_hop(e, locale):
    """Cau "token tich hop (dich vu) bi tu choi" - MOT cho cho _tra_loi_mes_auth va _tra_loi_loi_khai_bao."""
    return ktl.cau_loi_quyen("token", locale, endpoint=e.endpoint, chi_tiet=e.detail)  # BAI 56: cau o khung_tra_loi


async def _tra_loi_loi_khai_bao(e, *, request, auth_api, context, request_id, locale, session_id, user_id,
                                factory_code, cau, _da_luu_cau):
    """BAI 54 v5b: MOT cho quyet "loi khai bao nguoi hoi -> phan hoi /analyze" (ratchet R6 test_bai54_v5).

    - TokenHong khi nguoi hoi CO gui token (khai hong / lop duoi van bao hong): loi cua NGUOI DUNG -> 200
      no_permission, cau co dinh vi/en/ko, error_ly_do token_hong (meter), luu cap hoi/dap. B62 (H72=b): khong lui ve
      token dich vu.
    - TokenHong o che do dich vu (khong ai gui token): token tich hop -> mes_unauthorized (cau cua _tra_loi_mes_auth).
    - ChuaKhaiNguoiHoi / TronNguoiHoi: loi cua MA (cua vao thieu / tron khai bao) -> 500 internal_error co dinh, log
      da che; khong lo ten lop / token.
    Moi cho khac chi re-raise; handler ngoai cung cua _analyze_impl la noi goi duy nhat."""
    from app.adapters import mes_token as _mt
    _auth_plan.da_tra_loi_khai_bao()  # v7: loi khai bao cua luot da thanh cau tra loi (cua ra khong tra lan hai)
    if isinstance(e, _auth_plan.CanDangNhapMes):
        # B111 (luat B1): luot khong token MES -> 0 luot MES, cau "can dang nhap MES" vi/en/ko (ma mes_login_required).
        logger.info("[MES] luot hoi khong token MES -> can dang nhap, khong goi MES")
        msg = ktl.cau_theo_ma(errors.MES_CAN_DANG_NHAP, locale)
        if session_id:
            try:
                await context_manager.get_or_create_conversation(
                    session_id=session_id, user_id=user_id, factory_code=factory_code, locale=locale)
                if not _da_luu_cau.get("v") and cau:
                    await context_manager.save_message(session_id=session_id, role="user", content=cau)
                    _da_luu_cau["v"] = True
                await context_manager.save_message(session_id=session_id, role="assistant", content=msg)
            except _auth_plan.LOI_KHAI_BAO:  # R4
                raise
            except Exception as e2:
                logger.warning("Persist luot can dang nhap MES that bai: %s", _err_kind(e2))
        return {"session_id": session_id, "chat_text": msg, "planner_result": {"data": [], "count": 0},
                "error": errors.MES_CAN_DANG_NHAP, "rewritten_input": None}
    if isinstance(e, _mt.TokenHong) and not _auth_plan.nguoi_hoi_gui_token():
        # che do dich vu (khong ai gui token): khong noi "token gui kem hong" - cung cau token tich hop voi
        # _tra_loi_mes_auth (B62d: dich vu -> mes_unauthorized, khong nhan, khong 500)
        msg = _cau_token_tich_hop(e, locale)
        if session_id:
            try:
                await context_manager.save_message(session_id=session_id, role="assistant", content=msg)
            except _auth_plan.LOI_KHAI_BAO:  # R4
                raise
            except Exception as e2:
                logger.warning("Persist luot token tich hop hong that bai: %s", _err_kind(e2))
        return {"session_id": session_id, "chat_text": msg, "planner_result": {"data": [], "count": 0},
                "error": errors.MES_UNAUTHORIZED, "rewritten_input": None}
    if not isinstance(e, _mt.TokenHong):
        _log_scrubbed_exception("ERROR in /analyze (loi khai bao)", e, request, auth_api, context,
                                request_id=request_id)
        return JSONResponse(status_code=500, content={"error": "internal_error",
                                                      "detail": _PUBLIC_ERROR_DETAIL["internal_error"],
                                                      "request_id": request_id})
    logger.info("[MES] token nguoi dung hong -> no_permission, khong goi MES")
    msg = ktl.cau("token_hong", locale)  # BAI 56: cau co dinh vi/en/ko o khung_tra_loi
    # B62b: luot bi tu choi van luu cap hoi/dap (cau goc), neu khong cuoc tro chuyen mat dau vet. B65-4d: co chung
    # _da_luu_cau - cau nguoi dung da luu o giua luot thi khong luu lai. Loi luu khong lam hong cau tra loi.
    if session_id:
        try:
            await context_manager.get_or_create_conversation(
                session_id=session_id, user_id=user_id, factory_code=factory_code, locale=locale)
            if not _da_luu_cau.get("v") and cau:
                await context_manager.save_message(session_id=session_id, role="user", content=cau)
                _da_luu_cau["v"] = True
            await context_manager.save_message(session_id=session_id, role="assistant", content=msg)
        except _auth_plan.LOI_KHAI_BAO:  # R4: dang tra loi chinh loi khai bao, loi khai bao moi thi noi len
            raise
        except Exception as e2:
            logger.warning("Persist luot token hong that bai: %s", _err_kind(e2))
    # error_ly_do: khoa noi bo, chi de meter ghi error_code "no_permission:token_hong"; bi pop truoc khi tra body
    return {"session_id": session_id, "chat_text": msg, "planner_result": {"data": [], "count": 0},
            "error": errors.NO_PERMISSION, "error_ly_do": "token_hong", "rewritten_input": None}


def _rejected_token_answer(raw, locale):
    """HF-B1: MES rejected the asker's token somewhere in this turn (mes_gateway marked it). The turn's own answer is
    kept only when it already is that rejection (no_permission:token_het_han); anything else - numbers fetched from an
    endpoint that does not validate the token, a partial table, another error - is replaced by the fixed
    "sign in to MES again" answer with no data."""
    if isinstance(raw, dict) and raw.get("error") == errors.NO_PERMISSION and raw.get("error_ly_do") == "token_het_han":
        return raw
    logger.info("[MES] token rejected earlier in the turn -> answer replaced by sign-in answer, no data")
    sid = raw.get("session_id") if isinstance(raw, dict) else None
    return {"session_id": sid, "chat_text": ktl.cau("token_het_han", locale), "planner_result": {"data": [], "count": 0},
            "error": errors.NO_PERMISSION, "error_ly_do": "token_het_han", "rewritten_input": None}


async def _analyze_impl(request: Request, authorization: str | None = Header(None)):
    """
    Endpoint nhận input từ User/UI (chat text, query, action request),
    phân tích intent (rule-based + optional LLM),
    lập kế hoạch (Planner/orchestrator),
    gọi proxy API nếu cần, trả kết quả.
    """
    api_key = require_bearer(authorization)
    
    try:
        body = await request.json()
        user_input = body.get("input")
        context = body.get("context") or {}
        if not isinstance(context, dict):
            context = {}
        if not user_input:
            return JSONResponse(status_code=400, content={"error": "input is required"})
        # B09c2b3: go tu Mac/iOS hay dan tu Word co the ra NFD ("a" + dau rieng) -> regex va tu dong nghia viet
        # bang chu dung san (nhap xuat ton, ton kho...) truot het. Chuan hoa MOT lan o cua vao nay, moi lop sau
        # (raw_query, original_input) deu nhan ban NFC; hinh chu nguoi dung thay khong doi.
        if isinstance(user_input, str):
            user_input = unicodedata.normalize("NFC", user_input)
            # B10s2b1x: surrogate le -> "?" / cap hop le ghep lai; chi khi co doi moi chuan hoa lai (ky tu ghep moi)
            _sach = _sua_surrogate(user_input)
            if _sach is not user_input:
                user_input = unicodedata.normalize("NFC", _sach)

        def _parse_ui_command(text: str) -> dict | None:
            """Parse simple UI-only commands so we don't call LLM/MES.

            Frontend can interpret these commands to mutate table rendering.
            """
            t = (text or "").strip()
            if not t:
                return None

            # Hide/remove a column: "Bỏ cột Mã công đoạn đi", "ẩn column process"
            m = re.search(
                r"\b(bỏ|ẩn|xoá|xóa|remove|hide)\s+(cột|column)\s+(?P<col>.+?)\s*(đi|nhé|please|pls)?\s*$",
                t,
                flags=re.IGNORECASE,
            )
            if m:
                col = (m.group("col") or "").strip().strip(".!")
                if col:
                    return {"type": "hide_column", "column": col}

            # Show a column
            m = re.search(
                r"\b(hiện|show|thêm|them|add)\s+(cột|column)\s+(?P<col>.+?)\s*(lên|đi|nhé|please|pls)?\s*$",
                t,
                flags=re.IGNORECASE,
            )
            if m:
                col = (m.group("col") or "").strip().strip(".!")
                if col:
                    return {"type": "show_column", "column": col}

            return None

        def _data_request_strength(text: str) -> str:
            """"strong" = co tu khoa du lieu ro rang; "followup" = dau hieu yeu
            (moc thoi gian / cau cut). Tin hieu yeu PHAI duoc rewriter xac nhan
            truoc khi goi planner, neu khong mot cau cam on co chu "hom nay"
            cung bien thanh truy van du lieu."""
            t = (text or "").strip().lower()
            if not t:
                return ""

            def _strip_accents(s: str) -> str:
                try:
                    nfkd = unicodedata.normalize("NFD", s)
                    return "".join(ch for ch in nfkd if unicodedata.category(ch) != "Mn")
                except Exception:
                    return s

            t_ascii = _strip_accents(t)
            # If user is clearly requesting a render-only command, DO NOT treat as data request.
            if re.search(r"\b(chart|graph|plot|vẽ\s*chart|vẽ\s*đồ\s*thị|hiện\s*bảng|show\s*table)\b", t):
                # Render commands are handled in frontend.
                return ""
            # UI table commands: hide/remove/show columns, sorting, etc.
            if _parse_ui_command(text) is not None:
                return ""
            
            # Dau hieu hoi tiep ("the con", "con ... thi sao") hoac cau co cum thoi gian (span bo doc trung
            # tam, B65-4b — khong con regex thoi gian rieng o day)
            followup_hit = _dau_hieu_hoi_tiep(t)
            
            # Data-ish keywords (vi/en)
            patt = r"(kế\s*hoạch|ke\s*hoach|plan|schedule|lịch\s*sản\s*xuất|lich\s*san\s*xuat|nhập\s*kho|nhap\s*kho|xuất\s*kho|xuat\s*kho|bảo\s*trì|bao\s*tri|loss\s*time|downtime|oee|iqc|pqc|oqc|thống\s*kê|báo\s*cáo|report|statistic|statistics|stats|analytics|query|truy\s*vấn|sản\s*lượng|năng\s*suất|productivity|production|output|defect|lỗi|yield|tact|line|by\s+line|per\s+line|dây\s*chuyền|model|by\s+model|per\s+model|factory|from\s+\d{4}|\d+\s*(tháng|month|năm|year)|(?:tháng|thang)\s*\d{1,2}\s*/\s*\d{4}|tỷ\s*lệ|ti\s*lệ|ty\s*le|đạt\s*kế\s*hoạch|dat\s*ke\s*hoach|defect\s*rate|pareto|top\s*\d+|bottom\s*\d+|worst\s*\d+|\bppm\b|통계|생산|생산량|불량|라인|개월)"
            patt_ascii = r"(thong\s*ke|bao\s*cao|truy\s*van|san\s*luong|nang\s*suat|day\s*chuyen|loi|nha\s*may|xuong|report|statistic|statistics|stats|analytics|query|production|output|defect|yield|tact|line|model|factory|from\s+\d{4}|\d+\s*(thang|month|nam|year)|thang\s*\d{1,2}\s*/\s*\d{4}|ti\s*le|ty\s*le|dat\s*ke\s*hoach|defect\s*rate|pareto|top\s*\d+|bottom\s*\d+|worst\s*\d+|\bppm\b)"
            if re.search(patt, t) or re.search(patt_ascii, t_ascii):
                return "strong"
            # Cum tu UU TIEN cua ontology ("hàng đang về", "tồn kho", "lịch bảo trì"...)
            # la loai du lieu ro rang, du cau khong co moc thoi gian.
            try:
                from app.planner.domain_registry import get_registry as _greg
                if _greg().priority_entity(t):
                    return "strong"
            except Exception:
                pass
            return "followup" if followup_hit else ""

        async def _chat_via_llm(text: str) -> str:
            from app.ai.llm_router import route_llm

            # Prompt viet toan tieng Anh ma khong noi gi ve ngon ngu -> model
            # chao lai nguoi dung Viet bang tieng Anh, den muc ho phai nhac
            # "ban phai dung tieng viet chu?". Ngon ngu phai duoc noi ro.
            _vi = ktl.ngon_ngu(locale) == 0
            lang_rule = (
                "ALWAYS answer in Vietnamese, even when the user writes in English "
                "or types only a greeting."
                if _vi else
                "Answer in the same language the user wrote in."
            )
            # B65-4d (tang 6, H1859): "thế còn TMS ?" -> LLM giai nghia TMS = Transportation Management System. Ten
            # nha may song lay tu LIVE_MAP qua factory_registry.user_facing_factories(live_factories()), khong viet cung.
            try:
                from app.ai.synthesis import _LUAT_TANG_6_EN
                from app.planner.factory_registry import live_factories as _nm_song
                from app.planner.factory_registry import user_facing_factories as _ten_nm

                _ds_nm = sorted(_ten_nm(_nm_song()))
                tang_6 = _LUAT_TANG_6_EN + (
                    ("- Valid factory names of this company: %s. When the user names one of them, it is that "
                     "factory — never an acronym of something else.\n" % ", ".join(_ds_nm)) if _ds_nm else "")
            except Exception:  # noqa: BLE001 — thieu cau hinh thi bo dong nay, khong lam hong tro chuyen
                tang_6 = ""
            # 1B.5: capability / out-of-scope answers come from the LLM, grounded on the tool catalogue (tools.yaml)
            try:
                from app.planner import tool_selector as _ts_cat

                _cat = "\n".join("- %s: %s" % (t.get("name"), str(t.get("desc") or "").strip().split("\n")[0][:140])
                                 for t in _ts_cat.tools() if isinstance(t, dict) and t.get("name"))
                tang_6 += ("Data Sun can look up from the MES (nothing else; for anything outside this list say "
                           "honestly that Sun has no data for it yet and suggest 2-3 of these instead):\n"
                           + _cat + "\n") if _cat else ""
            except Exception:  # noqa: BLE001 — no catalogue -> chat without it
                pass
            system_prompt = (
                "You are **Sun**, the AI assistant of the Sun MES Copilot product. "
                "Never introduce yourself as ChatGPT/GPT/Claude/Gemini or name the model vendor; "
                "if asked who you are, say you are Sun, an assistant for the MES system. "
                "You are a helpful AI assistant for a Manufacturing Execution System (MES). "
                "Answer naturally and concisely. You may explain general manufacturing concepts (what OEE, "
                "a defect rate or a production plan means) in general terms only. "
                "If the user asks general questions (e.g., 'who are you?'), answer normally.\n"
                # B86 (chu SP H3b): Sun khong co danh muc man hinh MES -> moi mo ta man hinh / menu / nut / buoc thao tac
                # deu la bia. Tu choi bang cau co dinh, dung ngon ngu nguoi dung.
                "Never describe MES screens, menus, buttons, fields or step-by-step operating instructions "
                "(how to open, click, enter, register or approve something in the MES) — you have no catalogue "
                "of MES screens, so any such description would be invented. For such a request reply only: "
                "Vietnamese: \"Sun không hướng dẫn thao tác màn hình MES; vui lòng xem tài liệu hướng dẫn hoặc "
                "hỏi quản trị MES.\" / English: \"Sun does not give instructions for MES screens; please see the "
                "user guide or ask your MES administrator.\" / Korean: \"Sun은 MES 화면 조작 방법을 안내하지 "
                "않습니다. 사용 설명서를 참고하거나 MES 관리자에게 문의해 주세요.\"\n"
                # B58: so chi tu du lieu (luat 5) — LLM tung tu noi "du lieu cap nhat den thang 6/2024".
                "Never state dates, data coverage/freshness or any numbers; for figures or data freshness, "
                "ask the user to ask a data question (factory TMS/DJVN and period).\n"
                + tang_6
                + lang_rule + "\n"
                # Cau tra loi bi cat cut giua chung trong rat kho chiu va mat tin cay.
                "ALWAYS finish your final sentence — "
                "prefer fewer points fully written out over many points cut short."
            )
            # B88 (chu SP H6): kem lich su gan nhat cua phien. So trong lich su khong thanh so moi: guard_chat_reply
            # ben duoi van thay moi cau tra loi co so / ngay. Loi doc lich su -> chat nhu cu (khong ngu canh).
            try:
                from app.usage import meter as _meter_ls
                _rid_ls = (_meter_ls.current_request() or {}).get("request_id")
                _rows_ls = await context_manager.recent_messages(
                    session_id, user_id, limit=2 * CHAT_LICH_SU_LUOT + 1, exclude_request_id=_rid_ls)
                lich_su = _chat_lich_su(_rows_ls, (text, _cau_goc_luot))
            except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
                raise
            except Exception as e:  # noqa: BLE001
                logger.info("[B88] khong doc duoc lich su chat: %s", type(e).__name__)
                lich_su = []
            messages = [{"role": "system", "content": system_prompt}] + lich_su + [{"role": "user", "content": text}]
            # Khi Groq het quota, route_llm roi ve model local chay CPU: mot cau
            # chao hoi tung mat gan 100 giay. Cat ngan va tra loi mac dinh.
            import asyncio as _aio
            # Giu 25s: cau tro chuyen von ngan, Groq tra ve trong ~1s. Noi len 60s
            # chi keo dai thoi gian ngoi cho model local chay CPU khi Groq hong,
            # va cac request don lai thanh dong (do thay tay case treo 28 phut).
            timeout_s = float(os.getenv("CHAT_LLM_TIMEOUT", "25"))
            try:
                # gpt-oss dot token cho suy luan noi bo truoc khi viet -> 1024 van
                # bi cat giua chung. 2048 la du cho cau tro chuyen; phan phan tich
                # du lieu dung ngan sach rieng, lon hon (SYNTHESIS_MAX_TOKENS).
                _max_tok = int(os.getenv("CHAT_LLM_MAX_TOKENS", "2048"))
                from app.usage import meter as _meter
                # Dat nhan TRUOC to_thread: context duoc sao chep luc goi.
                with _meter.purpose("chat"):
                    _raw = await _aio.wait_for(
                        _aio.to_thread(route_llm, messages, 0.7, _max_tok), timeout=timeout_s
                    )
                # B58 luat 5: loc NGAY TAI DAY chu khong o tung noi goi — moi nhanh chat (xa giao, gate,
                # rewriter, hoi-dap khong bang, nhanh moi sau nay) deu nhan cau da loc truoc save_message.
                from app.services import data_freshness as _fresh_g
                return _fresh_g.guard_chat_reply(_raw, locale, text)
            except Exception as e:
                logger.warning("Chat LLM khong phan hoi (%s): tra loi mac dinh", type(e).__name__)
                return ktl.cau("chat_ban", context.get("locale", "vi"))

        # Session identity must exist before ANY early return: chit-chat replies
        # used to skip persistence entirely, so they vanished from history and
        # the follow-up context (and the client got no session_id back).
        session_id = context.get("session_id") or context.get("sessionId") or str(uuid.uuid4())
        # MES truyen userId = EMAIL nguoi dung, userName = ten hien thi.
        user_id = _ctx_user_id(context)
        _user_name = context.get("user_name") or context.get("userName")
        # B68: session_id do client gui -> chi dung tiep khi nguoi hoi la chu phien; khong thi cap phien moi
        # (khong doc ngu canh / nguong gia dinh / last_result, khong ghi vao cuoc cua nguoi khac). Kiem MOT lan o
        # day vi moi nhanh phia sau deu dung bien session_id. Log khong ghi sid / user cu.
        from app.history import phien_hop_le as _phien_hop_le
        if not await _phien_hop_le(session_id, user_id):
            logger.info("[Phien] session_id khong thuoc nguoi hoi -> cap phien moi")
            session_id = str(uuid.uuid4())
            context = {k: v for k, v in context.items() if k not in ("session_id", "sessionId")}
            context["session_id"] = session_id
        try:
            from app.usage import meter as _meter
            _meter.update_request(session_id=session_id, user_id=user_id, user_name=_user_name,
                                  factory_code=context.get("factoryCode"), question=user_input)
        except Exception:
            pass
        factory_code = context.get("factoryCode")
        from app.planner.scope_filters import is_factory_code as _is_fc
        if factory_code and not _is_fc(factory_code):
            logger.info(f"[Context] ignoring non-factory code from client: {factory_code}")
            factory_code = None
            context = {k: v for k, v in context.items() if k != "factoryCode"}
        try:
            from app.cache.redis_cache import cache as _rc_ck
        except Exception:
            _rc_ck = None
        # B53e234: ngu canh giua cac luot (ngon ngu luot truoc + doi tuong vua chi ra). Redis tat / loi -> {} = nhu cu
        _nc_key = _ngu_canh_key(session_id, user_id)
        _nc = await _ngu_canh_doc(_nc_key, _rc_ck)
        # B112-FIX (B68): one locale per turn, decided HERE, after the
        # session ownership check above and after reading this session's own
        # context. The dedup wrapper no longer decides it, so this code must
        # not trust any locale the wrapper may have set. The decided locale
        # is then recorded on request state so _analyze_chinh reuses exactly
        # this decision instead of detecting a second time without a previous
        # locale. The value is saved into _nc as before.
        locale = _effective_locale(user_input, context.get("locale", "vi"), _nc.get("locale"))
        try:
            request.state.locale_luot = locale
        except Exception:
            pass
        if str(locale) in ktl.MA_NGON_NGU and _nc.get("locale") != locale:
            _nc["locale"] = locale
            await _ngu_canh_ghi(_nc_key, _rc_ck, _nc)
        # MES co the truyen token RIENG cua tung user; khi do moi truy van MES
        # chay duoi quyen cua chinh nguoi do (xem semantic_resolver -> auth).
        # B10f: cung ham chon token voi planner / resolver -> ghi chu "chay bang quyen cua ban" khop token that dung
        # B65-4d: cau nguoi dung luu MOT lan moi luot. Truoc day buoc 1 (save_message user) chay roi nhanh hoi ky /
        # ten goi mo ho goi _persist_exchange luu lan nua -> 2 dong messages cung request_id (tin 7376/7377).
        # Khai bao truoc nhanh TokenHong de nhanh tra som cung dung chung co nay.
        _da_luu_cau = {"v": False}
        from app.adapters import mes_token as _mt_scrub
        # BAI 54 v5: token nguoi hoi = KHAI BAO cua cua vao (_analyze_chinh khai nguoi_hoi(context) cua chinh yeu cau
        # nay), khong tu chon lai tu context: hai duong chon token cho mot luot la hai su that.
        # BAI 54 v5b (LOI-1): cong vao KHONG tu dung cau tra loi cho token hong nua. Truoc day cong (no_permission +
        # cau "token gui kem khong hop le"), duong planner (_tra_loi_mes_auth: "khong co quyen") va handler ngoai cung
        # (500) moi cho mot kieu -> cung mot TokenHong ra ba ket qua. Nay token hong / chua khai / tron noi len o day
        # nhu moi cho khac va chi handler ngoai cung goi _tra_loi_loi_khai_bao (MOT chu anh xa). B62 (H72=b) giu
        # nguyen: noi len TRUOC moi luot MES -> 0 luot.
        # B111: khai "khong token" -> None o day (cau chao / tro chuyen van tra loi); quyen MES quyet o auth_plan khi co
        # buoc MES / doc du lieu MES (CanDangNhapMes -> cua ra tra cau "can dang nhap MES").
        _mes_user_token = _auth_plan.token_neu_co()
        # BAI 54 v4: the screen header is built here, once per turn, from
        # the same declared asker as _mes_user_token above. The man_hinh
        # branch below runs only for screen questions, so a header built
        # there is never read on a shared /analyze turn and would stay
        # outside the dynamic sweep (test_bai54_quet_dong item (1));
        # built here it is read on every turn, like every other
        # declaration read. The service token is None because the screen
        # path is per-user: the role lookup is by the asking user's
        # email/token, and a service token would defeat the per-user
        # role gate. With no user token the header stays None and the
        # screen path fails closed at the gateway declaration check
        # (CanDangNhapMes), as a header built in the branch would.
        _mh_headers = None
        if _mes_user_token:
            _mh_headers = {"Authorization": _auth_plan.authorization(None)}
        if isinstance(context, dict):
            context["locale"] = locale

        # B53b1 (H13.2): luot truoc Sun hoi ky va luot nay CHI tra loi ky -> ghep thanh cau day du TRUOC moi bo
        # dinh tuyen ("August 2026" mot minh bi xep la tro chuyen). Lich su luu cau nguoi dung go that
        # (_cau_goc_luot); Redis tat -> cache.get tra None -> chay nhu cu.
        _cau_goc_luot = user_input
        # MUSE-B108: rerun note / question of this turn (None = ordinary turn).
        _rerun_note = None
        _rerun_question = None
        _pending_for_rerun = None
        # MHM P5-CHO (B100) (1) start of turn: read the waiting ask-back item.
        # The selector below sees the verbatim reply (E138-R1); the merge /
        # new-question decision is made AFTER it, from its ticket. A waiting
        # item is ALWAYS cleared on the next turn (set null), merged or not —
        # a new question wins, it is never merged again on a later turn.
        _muc_cho_bs = None
        try:
            _ctx_cho = await context_manager.get_context(session_id) or {}
            _muc_cho = _ctx_cho.get("cho_bo_sung") if isinstance(_ctx_cho, dict) else None
            if isinstance(_muc_cho, dict):
                # MUSE-B108: keep the pending question for a retry/correction turn:
                # the block below clears the key before the retry logic runs.
                _pending_for_rerun = _muc_cho
                _muc_cho_bs = _muc_cho
                try:
                    _xoa_cho = await context_manager.update_context(session_id, {"cho_bo_sung": None})
                    if _xoa_cho is False:
                        logger.warning("[ChoBoSung] xoa khoa khong commit (DB tat / khong phien)")
                except _auth_plan.LOI_KHAI_BAO:
                    raise
                except Exception as _e_cho:
                    logger.warning("[ChoBoSung] xoa khoa loi: %s", type(_e_cho).__name__)
        except _auth_plan.LOI_KHAI_BAO:
            raise
        except Exception as _e_cho:
            logger.warning("[ChoBoSung] waiting item read failed: %s", type(_e_cho).__name__)
        # MUSE-B108 / E138-R1: no rewrite before routing any more — the
        # selector sees the verbatim sentence. The rerun note is decided
        # after the selector (below, after _selector_turn()).
        # 1B.5: the regex merge of a pending question with this answer (_cho_ky_ghep) is removed: the selector reads
        # the ask_back turn in its HISTORY window and answers it (tool_selector._ONE_BRAIN_RULES)
        # B53e2 (H10.3/H10.4): "may do" / "line nay" / "that machine" -> ma doi tuong Sun vua chi ra (cung loai). Lich su
        # van luu cau go that (_cau_goc_luot). Khong co top / khac loai -> cau giu nguyen.
        # 1B.5: the question text is no longer rewritten ("that machine" -> code); the selector gets the top object
        # in its context (doi_tuong_top) and resolves the reference itself
        _top_nc = _top_hop_le(_nc.get("top"))

        async def _persist_exchange(assistant_text: str):
            """Luu ca cau hoi va cau tra loi (ke ca smalltalk) vao lich su."""
            try:
                await context_manager.get_or_create_conversation(
                    session_id=session_id, user_id=user_id,
                    factory_code=factory_code, locale=locale,
                )
                if not _da_luu_cau["v"]:
                    await context_manager.save_message(session_id=session_id, role="user", content=_cau_goc_luot)
                    _da_luu_cau["v"] = True
                if assistant_text:
                    await context_manager.save_message(session_id=session_id, role="assistant", content=assistant_text)
            except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
                raise
            except Exception as e:
                logger.warning("Persist chat exchange failed: %s", _err_kind(e))

        async def _tra_chan_ca(ly_do, dau=""):
            """B70a: tra loi khi _ly_do_chan_ca chan — cau co dinh (khong LLM), KHONG so, cung mot dang o moi cho goi.
            `dau`: cau xac nhan dat truoc (nguong gia dinh da luu)."""
            _khung = ly_do != "ca_chua_tach"
            _msg_c = dau_hieu_ca.cau_khung_gio(locale) if _khung else dau_hieu_ca.cau_huong_dan(locale)
            if _khung:
                _msg_c = _them_khung_chua_toi(_msg_c, user_input, locale)  # B76: khung chua toi -> noi ro, van khong so
            if dau:
                _msg_c = dau + "\n\n" + _msg_c
            logger.info("[HoiLai] %s: %s", ly_do, str(user_input)[:160])
            kiem_so.ghi_nguon(van_ban=_msg_c)
            await _persist_exchange(_msg_c)
            return JSONResponse(content={
                "user_input": user_input,
                "intent": {"intent": "chat" if _khung else "clarify",
                           "source": "chua_co_cong_cu" if _khung else ly_do},
                "decision": {"mode": "abstain", "viz": None, "target": None},
                "planner_result": {"data": [], "count": 0},
                "abstain": {"reason": ly_do},
                "chat_text": _msg_c,
                "session_id": session_id,
            })

        # B55a: "chuyen cua toi la line rotor a" / "quen chuyen cua toi" / "chuyen cua toi la gi" -> luu / doc ho so,
        # tra loi CO DINH (khong LLM, khong MES). Chi khop CA cau khai bao; cau hoi so lieu co cum ca nhan di tiep.
        from app import ca_nhan as _cn
        _kb = _cn.tach_khai_bao(user_input)
        if _kb:
            _fc_kb = factory_code
            if not _fc_kb:
                try:
                    _fc_kb = ((await context_manager.get_context(session_id)) or {}).get("factory_code")
                except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
                    raise
                except Exception:
                    _fc_kb = None
            _kq = await _cn.xu_ly_khai_bao(_kb, user_id, _fc_kb, locale)
            logger.info("[CaNhan] %s %s", _kb.get("hanh_dong"), _kb.get("loai"))
            kiem_so.ghi_nguon(van_ban=_kq.get("text"))  # B65-2: cau co dinh, ma / so doc tu ho so
            await _persist_exchange(_kq["text"])
            return JSONResponse(content={
                "user_input": user_input,
                "intent": {"intent": "clarify" if _kq.get("clarify") else "profile", "source": "ca_nhan"},
                "decision": {"mode": "clarify" if _kq.get("clarify") else "chat", "viz": None, "target": None},
                "planner_result": {"data": [], "count": 0},
                "missing": _clarify_missing(field=_kb.get("loai")) if _kq.get("clarify") else None,
                "chat_text": _kq["text"],
                "session_id": session_id,
            })

        # 1B.5: the one understanding call of this turn, made at most once (threshold commands need its verdict
        # before the main selector step below).
        _sel_once: dict = {"done": False, "created": False, "ctx": None, "plan": None}

        async def _selector_turn():
            if _sel_once["done"]:
                return _sel_once["ctx"], _sel_once["plan"]
            from app.planner import tool_selector as _ts_once
            _sel_once["done"] = True
            # Tao cuoc tro chuyen TRUOC khi doc ngu canh: phien moi thi ngu canh co nha may (nhu 12273de, khi
            # bo chon chay sau buoc nay) -> khoa cache / prompt cua bo chon khong doi
            await context_manager.get_or_create_conversation(
                session_id=session_id, user_id=user_id, factory_code=factory_code, locale=locale)
            _sel_once["created"] = True
            _sel_once["ctx"] = await context_manager.get_context(session_id)
            # KHOAN-LUAT-0811 B2 (Q5 02/11): after the day drop the first
            # question of a new day has no factory in context; the session's
            # own factory fills it (never overwrites, never fills when the
            # session has none — A1 ask-back cases).
            _sel_once["ctx"] = _bo_sung_nha_may_phien(_sel_once["ctx"], factory_code)
            # B53e4: hoi sau "tai sao may <ma top>" can line cua may top -> ban sao ngu canh (khong dua vao rewriter)
            _ctx_ts = dict(_sel_once["ctx"] or {})
            if _top_nc:
                _ctx_ts["doi_tuong_top"] = _top_nc
            # E51 #7 (B102): one evidence of prior data for a chart request is the
            # session's stored table itself, read here once from its single source
            # (get_last_result) and passed to the selector as a plain fact. The
            # selector adds the second evidence itself (a table on screen in the
            # history window); context markers are never evidence.
            # session_id here is the id already validated for this user above, so
            # another user's table is never read.
            # E51 #7 (B102): prior-table evidence for the selector as a plain
            # fact, read by turn_record.has_prior_table (single source; the
            # declaration-error re-raise lives there, R4 BAI 54 v5).
            # _mes_user_token comes from token_neu_co() above, which answers
            # None for a no-token turn without recording anything.
            from app.planner import turn_record as _tr_prior
            _ctx_ts["has_last_result_table"] = await _tr_prior.has_prior_table(session_id, _mes_user_token)
            if _ts_once.context_turns():
                # 1B.3: window of the last N turns (question + one-line description, no numbers). The window only
                # enriches the one call: unreadable history -> the selector runs without it, never a busy reply.
                from app.usage import meter as _meter_win
                try:
                    _ctx_ts["history"] = await context_manager.recent_turns(
                        session_id, user_id, limit=_ts_once.context_turns(),
                        exclude_request_id=(_meter_win.current_request() or {}).get("request_id"))
                except _auth_plan.LOI_KHAI_BAO:
                    raise
                except Exception as _e_win:  # noqa: BLE001
                    logger.warning("[Schema] history window unreadable: %s -> no window", type(_e_win).__name__)
            _sel_once["plan"] = await _ts_once.select(user_input, _ctx_ts, locale)
            # E928: no configuration read here. The turn's production-day
            # start is wired lazily, only when the turn is about to run its
            # first MES data tool (the planner execution below, or the
            # future-period hint), so an ask-back, chat, or token-less turn
            # reads no Factory Configuration at all.
            # 1B.4: noted right after the one call, so a reply made before the main step (threshold command) still
            # records what this turn decided
            from app.planner import turn_record as _tr_once
            _tr_once.note_session(session_id, user_id)
            _tr_once.note_plan(_sel_once["plan"])
            return _sel_once["ctx"], _sel_once["plan"]

        # B65-3b luot 2 (H53, chu SP 16-17/10): NGUONG GIA DINH theo hoi thoai. Doc nguong da luu MOT lan, dat cho ca
        # luot (moi nhan_dinh phia sau cham cung nguong). Lenh "dat target OEE 95%" / "neu target ... thi" / "bo nguong"
        # do MA tach (khong LLM) va tra loi tren bang vua xem do MA dem — ca 7384: LLM tu dem tren bang DJVN cu.
        _lenh_ng = None
        _xn_ng = ""
        _ctx_ng: dict = {}
        try:
            from app.ai import nguong_gia_dinh as _ngd
            from app.ai import nhan_dinh as _nd_ng
            _ctx_ng = (await context_manager.get_context(session_id)) or {}
            _gd_cu = _ngd.chuan_luu(_ctx_ng.get("nguong_gia_dinh"))
            _nd_ng.dat_nguong_luot(_gd_cu)
            _lenh_ng = _ngd.phan_tich(user_input)
            if _lenh_ng and _lenh_ng.get("loai") == "dat":
                from app.planner import tool_selector as _ts_ng
                if _ts_ng.ENABLED:
                    # 1B.5: recount ("sep bao target OEE 90%") vs command is the LLM's verdict (khung.lenh_nguong.che_do),
                    # not the _la_loi_ke_lai regex. Not a clear command (recount / other kind / busy) -> not stored.
                    await _selector_turn()
                    if ((_ts_ng.khung_luot() or {}).get("lenh_nguong") or {}).get("che_do") != "ra_lenh":
                        _lenh_ng = None
                elif _la_loi_ke_lai(user_input, _ngd._chuan):
                    _lenh_ng = None  # B80/b2: legacy path (selector off) keeps the regex
        except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
            raise
        except Exception as _e:  # noqa: BLE001 — nguong la phan them, hong thi luot di nhu cu
            logger.warning("[NguongGiaDinh] doc / tach lenh loi: %s", type(_e).__name__)
            _lenh_ng = None
        if _lenh_ng:
            try:
                _vi_ng = locale  # cac ham _ngd.* nhan locale (hoac co is_vi cu); cau theo ngon ngu o khung_tra_loi
                _loai_ng = _lenh_ng.get("loai")
                _tra_ng = None
                _nguon_kiem_ng: dict = {}
                if _loai_ng in ("hoi_lai", "khong_cham"):
                    _tra_ng = _ngd.cau_hoi_lai(_lenh_ng, _vi_ng)  # khong ro -> hoi, KHONG luu gi
                elif _loai_ng == "xem":
                    _tra_ng = _ngd.xem(_gd_cu, _vi_ng)
                else:
                    _gd_moi = _ngd.ap_dung(_gd_cu, _lenh_ng)
                    _luu_ng = False
                    try:
                        await context_manager.get_or_create_conversation(
                            session_id=session_id, user_id=user_id, factory_code=factory_code, locale=locale)
                        # H53: chi noi "da luu" khi DB that su commit (DB tat / khong phien / loi -> False)
                        _luu_ng = (await context_manager.update_context(
                            session_id, {"nguong_gia_dinh": _gd_moi})) is True
                    except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
                        raise
                    except Exception as _e:  # noqa: BLE001
                        logger.warning("[NguongGiaDinh] luu loi: %s", type(_e).__name__)
                    _nd_ng.dat_nguong_luot(_gd_moi)
                    _xn_ng = _ngd.xac_nhan(_lenh_ng, _gd_cu, _gd_moi, _vi_ng, da_luu=_luu_ng)
                    logger.info("[NguongGiaDinh] %s -> %s (luu=%s)", _loai_ng, sorted(_gd_moi), _luu_ng)
                    if _loai_ng == "bo":
                        _tra_ng = _xn_ng
                    elif not _lenh_ng.get("du_lieu") and _ly_do_chan_ca(user_input, None, _ctx_ng, "about_result"):
                        # B70a: "target OEE 95% thì ca đêm line nào đạt" -> bang vua xem la so CA KY, dem tren do la
                        # tra so ca ngay thay ca. Nguong van luu (lenh hop le); noi xac nhan + cau hoi lai.
                        return await _tra_chan_ca(_ly_do_chan_ca(user_input, None, _ctx_ng, "about_result"), _xn_ng)
                    elif not _lenh_ng.get("du_lieu"):
                        # Khong neu ky / nha may moi -> cau hoi tren BANG VUA XEM (khong truy van lai, khong lap bang)
                        _cs_ng = [x["chi_so"] for x in _lenh_ng.get("muc") or []]
                        _rows_ng, _cat_ng = None, True
                        try:
                            from app.cache.redis_cache import cache as _rc_ng
                            _rows_ng = await _rc_ng.get_last_result(session_id)
                            if _rows_ng:
                                # Thieu co (cache cu / loi doc) = khong chac -> coi nhu bang bi cat (nhu _tra_loi_bang_cu)
                                _cat_ng = (await _rc_ng.get(f"session:{session_id}:last_result_cat")) is not False
                        except _auth_plan.LOI_KHAI_BAO:  # B111 (R4): doc bang vua xem (du lieu MES) khi khong token -> CanDangNhapMes noi len, khong nuot
                            raise
                        except Exception:  # noqa: BLE001
                            _rows_ng = None
                        _txt_ng = ""
                        if isinstance(_rows_ng, list) and _ngd.co_chi_so(_rows_ng, _cs_ng):
                            _src_ng = {"factory": _ctx_ng.get("factory_code"), "from": _ctx_ng.get("last_time_from"),
                                       "to": _ctx_ng.get("last_time_to"), "entity": _ctx_ng.get("last_entity")}
                            _nd_b = _nd_ng.nhan_dinh(_rows_ng, _src_ng.get("entity") or "production",
                                                     ky=(_src_ng["from"], _src_ng["to"]), nguon=_src_ng)
                            _txt_ng = _ngd.tra_loi_bang(_rows_ng, _nd_b, _cs_ng, _vi_ng, _cat_ng)
                            _nguon_kiem_ng = {"rows": _rows_ng, "nhan_dinh": _nd_b}
                        _tra_ng = (_xn_ng + "\n\n" + _txt_ng) if _txt_ng else (
                            _xn_ng + " " + _ngd.goi_y_hoi_so(_cs_ng, _vi_ng, bool(_rows_ng)))
                    # du_lieu (cau co ky / nha may): planner truy van, cuoi luot noi xac nhan + phan dem do ma tinh
                if _tra_ng is not None:
                    # So trong cau: nguong (tu cau nguoi dung), dem / khoang cach (nhan dinh cua bang) — loi do ma dung
                    kiem_so.ghi_nguon(rows=_nguon_kiem_ng.get("rows"), nhan_dinh=_nguon_kiem_ng.get("nhan_dinh"),
                                      van_ban=_tra_ng)
                    await _persist_exchange(_tra_ng)
                    _dec_ng = {"mode": "clarify" if _loai_ng in ("hoi_lai", "khong_cham") else "chat",
                               "viz": None, "target": None,
                               "filters": _bo_loc_quyet_dinh(_ctx_ng.get("factory_code"),
                                                             _ctx_ng.get("last_time_from"),
                                                             _ctx_ng.get("last_time_to"))}
                    # B98+B101: dem tren BANG VUA XEM co ky -> khung (chi so + ky cua bang), lap o lap_payload
                    _ent_ng = _ctx_ng.get("last_entity") if isinstance(_ctx_ng.get("last_entity"), str) else None
                    _phan_ng = ({"_phan_tl": {"khung": _khung_tu_ke_hoach(dict(_dec_ng, entity=_ent_ng), locale)}}
                                if _nguon_kiem_ng.get("rows") and _ctx_ng.get("last_time_from")
                                and _ctx_ng.get("last_time_to") else {})
                    return JSONResponse(content={
                        "user_input": user_input,
                        "intent": {"intent": "clarify" if _loai_ng in ("hoi_lai", "khong_cham") else "chat",
                                   "source": "nguong_gia_dinh"},
                        "decision": _dec_ng,
                        "planner_result": {"data": [], "count": 0},
                        "chat_text": _tra_ng,
                        "session_id": session_id,
                        **_phan_ng,
                    })
            except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
                raise
            except Exception as _e:  # noqa: BLE001
                logger.warning("[NguongGiaDinh] xu ly lenh loi, di tiep nhu cu: %s", type(_e).__name__)
                _lenh_ng = None

        # ------------------------------------------------------
        # Chat-only path: do NOT call MES / planner for smalltalk
        # ------------------------------------------------------
        # 1B.5: chart requests are no longer routed by regex here; the selector's khung.hien_thi.bieu_do decides
        # (block after the selector, "chart on the table on screen").

        ui_cmd = _parse_ui_command(user_input)
        if ui_cmd is not None:
            return JSONResponse(
                content={
                    "user_input": user_input,
                    "intent": {"intent": "ui", "source": "router"},
                    "decision": {"mode": "ui", "viz": "table", "target": None, "ui_command": ui_cmd},
                    "planner_result": {"data": [], "count": 0},
                    "chat_text": "",
                    "session_id": session_id,
                }
            )

        # B58: "so lieu den ngay nao / cap nhat khi nao" tung roi vao chat va LLM bia "den thang 6/2024".
        # Tra loi tu kho + build_core, khong goi LLM, khong goi MES (thang mo chi noi gio VN luc hoi).
        from app.services import data_freshness as _fresh
        if _fresh.is_freshness_question(user_input):
            _facs, _unk = _fresh.factories_in(user_input)
            _msg = await _fresh.answer(_facs, locale, gio_vn.bay_gio(), unknown=_unk)
            await _persist_exchange(_msg)
            return JSONResponse(content={
                "user_input": user_input,
                "intent": {"intent": "data_freshness", "source": "data"},
                "decision": {"mode": "chat", "viz": None, "target": None},
                "planner_result": {"data": [], "count": 0},
                "chat_text": _msg,
                "session_id": session_id,
            })

        # 1B.5: out-of-scope / no-tool / capability gates removed (fixed texts decided by regex before the LLM). The
        # selector sees the tool catalogue and answers chat; _chat_via_llm gets the same catalogue. Kept: a factory
        # name the registry does not know is never answered with another factory's numbers (number lock).
        _unknown_fac = _unknown_factory_in_text(user_input)
        if _unknown_fac:
            _code = "unknown_factory"
            _msg = ktl.cau("nha_may_la", locale, ten=_unknown_fac)
            logger.info("[NgoaiPhamVi] %s | %s", _code, str(user_input)[:200])
            await _persist_exchange(_msg)
            return JSONResponse(content={
                "user_input": user_input,
                "intent": {"intent": "chat", "source": "abstain"},
                "decision": {"mode": "abstain", "viz": None, "target": None},
                "planner_result": {"data": [], "count": 0},
                "abstain": {"reason": _code},
                "chat_text": _msg,
                "session_id": session_id,
            })

        # -----------------------
        # 0.9 B65-4 luot 2: bo chon cong cu chay TRUOC cong tu khoa _data_request_strength
        # -----------------------
        # Truoc day cong tu khoa chan moi cau khong co tu khoa du lieu o phien moi (T15 "Tra trong kho dữ liệu:
        # từ 5/9 đến 20/9/2026 mỗi ca quét" -> tra loi xa giao, bo chon khong bao gio thay cau). Bo chon da quyet
        # thi cong tu khoa khong chay; cong chi con la DU PHONG khi bo chon tra None (Groq ban / JSON hong / kind
        # la). Doi lai: cau xa giao o phien moi ton them 1 luot tool_select (co cache cau + ngu canh + ngay).
        # Cac luat tra cau co dinh o tren (ca nhan, bieu do, UI, do moi, ngoai pham vi, nang luc) van chay truoc.
        from app.planner import tool_selector
        from app.planner.dinh_tuyen import TUYEN as _TUYEN

        start_time = time.time()
        tool_plan = None
        saved_ctx = None
        _da_tao_hoi_thoai = False
        _bang_cu_khong_du = False
        _e5_demoted = False
        if tool_selector.ENABLED:
            try:
                # Tao cuoc tro chuyen TRUOC khi doc ngu canh: phien moi thi ngu canh co nha may (nhu 12273de, khi
                # bo chon chay sau buoc nay) -> khoa cache / prompt cua bo chon khong doi
                # 1B.5: the selector's verdict stands; no regex re-classifies it afterwards (E1/E4/E5 removed).
                # A threshold command above may already have asked it (one call per turn either way).
                saved_ctx, tool_plan = await _selector_turn()
                _da_tao_hoi_thoai = _sel_once["created"]
                # MHM P5-CHO (B100) one-brain: the merge / new-question decision
                # is made here, right after the selector returns the ticket, from
                # the ticket's structured fields (cho_bo_sung.apply_ticket). No
                # pre-selector rewrite, no raw-text regex, no extra LLM call.
                # A merge keeps the waiting question's object; a new question
                # runs the ticket as-is. The waiting key is already deleted.
                try:
                    from app.planner import cho_bo_sung as _cho_bs_tk
                    _cho_doi_tuong = None
                    _cho_prev_q = (saved_ctx or {}).get("previous_question") if isinstance(saved_ctx, dict) else None
                    _cho_prev_params = _cho_prev_q.get("params") if isinstance(_cho_prev_q, dict) else None
                    if isinstance(_cho_prev_params, dict):
                        _cho_doi_tuong = _cho_prev_params.get("frame/doi_tuong")
                    _cho_hop = _cho_bs_tk.apply_ticket(
                        _muc_cho_bs, tool_plan, nha_may=factory_code,
                        nha_may_goc=((saved_ctx or {}).get("factory_code") or factory_code),
                        doi_tuong_cho=_cho_doi_tuong)
                    if _cho_hop is not None:
                        tool_plan = _cho_hop
                except _auth_plan.LOI_KHAI_BAO:
                    raise
                except Exception as _e_hop:
                    logger.warning("[ChoBoSung] apply_ticket failed: %s -> ticket unchanged", type(_e_hop).__name__)
                # E4 (GS E509/E510): the ONE place the ticket is routed
                # against the prior table. The new function reads ticket
                # fields only, never the question text; it returns a plan
                # (never None), so a demotion can never fall through to
                # llm_busy. A demotion sets _bang_cu_khong_du so the
                # rewriter guard below keeps the data route.
                try:
                    _has_table_e4 = bool(isinstance(saved_ctx, dict) and (saved_ctx.get("last_entity")
                         or saved_ctx.get("last_time_from") or saved_ctx.get("last_group_by")))
                    _kind_e4 = str(tool_plan.get("kind") or "").strip().lower() if isinstance(tool_plan, dict) else ""
                    if _has_table_e4 and _kind_e4 in ("data", "about_result"):
                        from app.cache.redis_cache import cache as _rc_e4
                        _rows_e4 = None
                        _age_e4 = None
                        try:
                            _rows_e4 = await _rc_e4.get_last_result(session_id)
                        except _auth_plan.LOI_KHAI_BAO:
                            raise
                        except Exception:  # noqa: BLE001 - unreadable table -> no E4 decision
                            _rows_e4 = None
                        try:
                            _age_e4 = await _rc_e4.get_last_result_age(session_id)
                        except Exception:  # noqa: BLE001 - no age marker -> open periods do not flip
                            _age_e4 = None
                        _cols_e4 = list(_rows_e4[0].keys()) if isinstance(_rows_e4, list) and _rows_e4 \
                            and isinstance(_rows_e4[0], dict) else None
                        from app.planner.time_expressions import today_vn as _today_vn_e4
                        _plan_e4, _ly_do_e4 = tool_selector.route_plan_by_prior_table(
                            tool_plan, saved_ctx, _cols_e4, rows=_rows_e4,
                            table_age_seconds=_age_e4, today=_today_vn_e4().isoformat())
                        if isinstance(_plan_e4, dict) and str(_plan_e4.get("kind") or "").strip().lower() != _kind_e4:
                            if _kind_e4 == "about_result":
                                _bang_cu_khong_du = True
                            tool_plan = _plan_e4
                            logger.info("[E4] route %s -> %s (%s)", _kind_e4, _plan_e4.get("kind"), _ly_do_e4)
                except _auth_plan.LOI_KHAI_BAO:
                    raise
                except Exception as _e_e4:  # noqa: BLE001 - E4 never breaks the turn; the ticket stands
                    logger.warning("[E4] skipped: %s", type(_e_e4).__name__)
                # E5 (GS E509/E510): a chat ticket that names a factory /
                # period / metric / dimension the prior table does not
                # hold must not be answered as chat: route it to the
                # planner backup. Only ticket fields are read, never the
                # question. tool_plan stays a chat plan here: setting it
                # to None would fall through to the 1B.6 busy reply.
                # _e5_demoted makes the dinh_tuyen call below pass
                # chon=None so the keyword backup runs instead.
                try:
                    _has_table_e5 = bool(isinstance(saved_ctx, dict) and (saved_ctx.get("last_entity")
                         or saved_ctx.get("last_time_from") or saved_ctx.get("last_group_by")))
                    _kind_e5 = str(tool_plan.get("kind") or "").strip().lower() if isinstance(tool_plan, dict) else ""
                    if _has_table_e5 and _kind_e5 == "chat":
                        _e5_demoted, _e5_reason = tool_selector.route_chat_by_ticket(
                            tool_plan, saved_ctx,
                            frame=tool_selector.khung_luot())
                        if _e5_demoted:
                            logger.info("[E5] chat ticket differs from prior table (%s) -> backup", _e5_reason)
                except _auth_plan.LOI_KHAI_BAO:
                    raise
                except Exception as _e_e5:  # noqa: BLE001 - E5 never breaks the turn; the ticket stands
                    logger.warning("[E5] skipped: %s", type(_e_e5).__name__)
                    _e5_demoted = False
                # MUSE-B108 / E138-R1: note decided HERE, after the selector. It fires
                # when the ticket refers to the previous question (khung.tham_chieu_cau_truoc)
                # or, as a fallback until proven equivalent (CAN-S2), when the turn is a retry
                # phrase. Only the NOTE is written; the sentence never changes. No target -> no note.
                try:
                    from app.planner import rerun as _rerun_note_mod
                    _ticket_khung = tool_plan.get("khung") if isinstance(tool_plan, dict) else None
                    if not isinstance(_ticket_khung, dict):
                        _ticket_khung = tool_selector.khung_luot() or {}
                    _ticket_refers = _ticket_khung.get("tham_chieu_cau_truoc") is True
                    _rerun_target = _rerun_note_mod.target_question(saved_ctx or {}, _pending_for_rerun)
                    if _rerun_target and _rerun_note_mod.plan_same_tool(tool_plan, saved_ctx or {}, _pending_for_rerun) and ((_ticket_refers and not _rerun_note_mod.plan_changes_parameter(tool_plan, saved_ctx or {})) or _rerun_note_mod.is_rerun(user_input)):
                        _rerun_question = _rerun_target
                        _rerun_note = ktl.cau("rerun_previous", locale, cau=_rerun_question)
                        logger.info("[Rerun] rerunning: %s", _rerun_question[:160])
                        # MUSE-B108 v2: record the note on request state only; the single attachment point applies it.
                        try:
                            request.state.rerun_note = _rerun_note
                            request.state.rerun_question = _rerun_question
                        except Exception:
                            pass
                except _auth_plan.LOI_KHAI_BAO:
                    raise
                except Exception as _rerun_error:
                    logger.warning("[Rerun] skipped: %s", type(_rerun_error).__name__)
                    _rerun_question = None
                    _rerun_note = None
                    try:
                        request.state.rerun_note = None
                        request.state.rerun_question = None
                    except Exception:
                        pass

                # MUSE-B108: only store a DATA question as the previous
                # question (kind=data). Chat / about_result / thanks never
                # reach here with kind=data, so they cannot overwrite it;
                # a declaration error raised before tool selection is not stored.
                # Store before calling MES: an MES-error turn still has a
                # question to retry afterwards.
                # E138-R1: a rerun turn stores the question it reruns
                # (_rerun_question), never the retry phrase itself.
                if isinstance(tool_plan, dict) and str(tool_plan.get("kind") or "").strip().lower() == "data":
                    try:
                        from app.planner import rerun as _rerun_save
                        await context_manager.update_context(
                            session_id, {"previous_question": _rerun_save.record(_rerun_question or user_input, tool=tool_plan.get("tool"), params=_rerun_save.plan_parameters(tool_plan))})
                    except _auth_plan.LOI_KHAI_BAO:
                        raise
                    except Exception as _rerun_save_error:
                        logger.warning("[Rerun] saving previous question failed: %s", type(_rerun_save_error).__name__)
            except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
                raise
            except Exception as _e:  # noqa: BLE001 — bo chon hong thi du phong nhu khi Groq ban, khong 500
                logger.warning("[Schema] bo chon loi truoc dinh tuyen: %s -> busy reply (1B.6)", type(_e).__name__)
                tool_plan = None
        # 1B.4: what this turn decided, for the single save at the exit (_analyze_chinh)
        from app.planner import turn_record as _tr_sel
        _tr_sel.note_session(session_id, user_id)
        _tr_sel.note_plan(tool_plan)
        if isinstance(tool_plan, dict) and tool_plan.get("kind") == "about_result":
            # A display turn writes no planner plan: record its mode into the stored
            # scope frame now, while the session id is at hand (the exit save and the
            # data-turn context writer both miss it otherwise).
            await _tr_sel.record_display_mode(session_id, tool_plan.get("khung") if isinstance(tool_plan.get("khung"), dict) else tool_selector.khung_luot())
        _kind_chon = str(tool_plan.get("kind") or "").strip().lower() if isinstance(tool_plan, dict) else ""
        _bo_chon_quyet = _kind_chon in _TUYEN
        # 1B.5: E3 (warehouse-only topic re-routes a chat verdict) removed; the selector has tra_kho
        if tool_selector.ENABLED and _kind_chon == "clarify":
            # 1B-G1: a clarify plan is a decision, not a selector failure.
            # Checked straight from the plan kind: the failure default
            # (loi_goi) belongs to BUSY_CODES, so inferring from the
            # failure code would misread clarify as busy.
            from app.planner import ask_back_reply as _abr_cl
            _hist_cl: list = []
            try:
                _hist_cl = await context_manager.recent_turns(
                    session_id, user_id, limit=tool_selector.context_turns())
            except _auth_plan.LOI_KHAI_BAO:
                raise
            except Exception:  # noqa: BLE001 - history unreadable: ask back without it
                _hist_cl = []
            _txt_cl = _abr_cl.compose(locale, tool_selector.khung_luot() if tool_selector.ENABLED else None, _hist_cl,
                                      candidates=tool_plan.get("candidates") if isinstance(tool_plan, dict) else None,
                                      phrase=tool_plan.get("phrase") if isinstance(tool_plan, dict) else None)
            await _persist_exchange(_txt_cl)
            return JSONResponse(content={
                "user_input": user_input,
                "intent": {"intent": "clarify", "source": "ask_back"},
                "decision": {"mode": "clarify", "viz": None, "target": None},
                "planner_result": {"data": [], "count": 0},
                "chat_text": _txt_cl,
                "session_id": session_id,
                "needs_clarification": True,
                "missing": list(tool_plan.get("missing") or []) if isinstance(tool_plan, dict) else [],
            })

        if tool_selector.ENABLED and not _bo_chon_quyet:
            # 1B.6: the only understanding call failed. Busy (Groq limit / network) -> "overloaded, resend in N s",
            # question kept for a resend; unusable plan -> ask the user to restate. Never a period menu, never a
            # regex route (the keyword gates below ran here before 1B.5).
            _fail = tool_selector.select_failure() or {"code": "loi_goi", "retry_in": 5}
            _busy = _fail.get("code") in tool_selector.BUSY_CODES
            logger.info("[OneBrain] selector failed: %s -> %s", _fail.get("code"), "busy" if _busy else "ask back")
            if _busy:
                try:
                    from app.planner import rerun as _rerun_busy
                    await context_manager.update_context(
                        session_id, {"previous_question": _rerun_busy.record(user_input)})
                except _auth_plan.LOI_KHAI_BAO:
                    raise
                except Exception as _busy_save_error:  # noqa: BLE001 - the reply still goes out
                    logger.warning("[Rerun] saving busy question failed: %s", type(_busy_save_error).__name__)
                _txt_fail = ktl.cau("llm_busy", locale, n=int(_fail.get("retry_in") or 5))
            else:
                _txt_fail = ktl.cau("llm_unclear", locale)
            await _persist_exchange(_txt_fail)
            _resp_fail = {
                "user_input": user_input,
                "intent": {"intent": "chat", "source": "llm_busy" if _busy else "llm_unclear"},
                "decision": {"mode": "chat", "viz": None, "target": None},
                "planner_result": {"data": [], "count": 0},
                "chat_text": _txt_fail,
                "session_id": session_id,
            }
            if _busy:
                _resp_fail["retry_in"] = int(_fail.get("retry_in") or 5)
            else:
                _resp_fail["needs_clarification"] = True
            return JSONResponse(content=_resp_fail)

        # 1B.5: "draw a bar chart" / "ve bieu do duoc khong?" -> the LLM says about_result / chat with
        # khung.hien_thi.bieu_do; the chart is built from the table on screen (no MES call, no LLM-written steps).
        # B70a kept: a shift chart over a whole-day table is not drawn (number lock, _ly_do_chan_ca).
        _kh_bd = tool_selector.khung_luot() if tool_selector.ENABLED else None
        _bd = ((_kh_bd.get("hien_thi") or {}).get("bieu_do")) if isinstance(_kh_bd, dict) else None
        if _bd and _kind_chon in ("about_result", "chat") \
                and _ly_do_chan_ca(user_input, None, _ctx_ng, "about_result") is None:
            _rows = None
            try:
                from app.cache.redis_cache import cache as _rc

                _rows = await _rc.get_last_result(session_id)
            except _auth_plan.LOI_KHAI_BAO:  # B111 (R4): doc bang vua xem (du lieu MES) khi khong token -> CanDangNhapMes noi len, khong nuot
                raise
            except Exception as _e:
                logger.warning("Khong doc duoc bang gan nhat de ve bieu do: %s", type(_e).__name__)
            _spec = _build_chart_spec(_rows or [], user_input, ctype=_bd)
            if _spec:
                _msg = ktl.cau("ve_bieu_do", locale, loai=ktl.ten_loai_bieu_do(_spec["type"], locale),
                               x=_spec["x"], y=", ".join(_spec["y"]))
            else:
                _msg = ktl.cau("ve_bieu_do_chua_co_bang", locale)
            await _persist_exchange(_msg)
            return JSONResponse(content={
                "user_input": user_input,
                "intent": {"intent": "render", "source": "chart"},
                "decision": {"mode": "render", "viz": "chart" if _spec else None,
                             "target": None, "chart_spec": _spec,
                             "ui_command": {"type": "render_chart", "spec": _spec} if _spec else None},
                "planner_result": {"data": _rows or [], "count": len(_rows or [])},
                "chat_text": _msg,
                "session_id": session_id,
            })

        _strength = None
        _needs_rewriter_ok = False
        if not tool_selector.ENABLED and not _bo_chon_quyet:
            # Selector switched off (TOOL_SCHEMA_ENABLED=false, tests / local only): legacy keyword gates
            # DU PHONG (bo chon None): cong tu khoa cu, y nguyen 12273de.
            # Follow-up ("tuần này nhé", "chia nhỏ theo công đoạn giúp mình") không mang từ
            # khóa dữ liệu nên rơi vào nhánh chit-chat và mất hẳn ngữ cảnh. Không đoán bằng
            # độ dài câu hay danh sách từ xã giao: khi phiên ĐANG có ngữ cảnh dữ liệu thì mọi
            # câu đều để query rewriter phân loại (kind=other -> vẫn trả lời hội thoại).
            # Đánh đổi: thêm một lượt gọi rewriter cho mỗi câu trong phiên có ngữ cảnh.
            _strength = _data_request_strength(user_input)
            # A known factory name in the text means a data question (E138-R2: selector-off fallback path, unchanged).
            if _strength != "strong":
                if _first_factory_code(user_input):
                    _strength = "strong"
            # RULEONLY-V2: dead block removed — its condition never held because ENABLED is
            # False in this branch (E320c: selector-off is not a product path); a serial-count
            # question is recognised by the LLM tool ticket (C5), not by a sentence rule here.
            _is_data_req = bool(_strength)
            if not _is_data_req:
                try:
                    _saved_ctx_probe = await context_manager.get_context(session_id)
                except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
                    raise
                except Exception:
                    _saved_ctx_probe = None
                if (_saved_ctx_probe or {}).get("last_entity"):
                    _is_data_req = True
                    _strength = "followup"
            # Tin hieu yeu chi duoc chay planner khi rewriter xac nhan la cau hoi du lieu.
            _needs_rewriter_ok = _strength != "strong"

            if not _is_data_req and not _bo_chon_quyet:
                # B58 luat 5: _chat_via_llm da loc ngay / nam / con so LLM tu neu (thay cau co dinh).
                # A selector chat verdict does not reach here (_bo_chon_quyet); routing is decided at 1.3 in dinh_tuyen.
                assistant_text = await _chat_via_llm(user_input)
                await _persist_exchange(assistant_text)
                return JSONResponse(
                    content={
                        "user_input": user_input,
                        "intent": {"intent": "chat", "source": "router", "tuyen": "chat"},
                        "decision": {"mode": "chat", "viz": None, "target": None},
                        "planner_result": {"data": [], "count": 0},
                        "chat_text": assistant_text,
                        "session_id": session_id,
                    }
                )

        # -----------------------
        # 1️⃣ Context Management (Session & Factory persistence)
        # Runs before intent parsing so the query rewriter can use saved context.
        # -----------------------
# (session identity da duoc xac dinh o tren, truoc cac early-return)

        # Get or create conversation (da tao o buoc bo chon thi khong goi lai)
        if not _da_tao_hoi_thoai:
            await context_manager.get_or_create_conversation(
                session_id=session_id,
                user_id=user_id,
                factory_code=factory_code,
                locale=locale
            )

        # Save user message (always the original text, not the rewrite)
        if not _da_luu_cau["v"]:
            await context_manager.save_message(
                session_id=session_id,
                role="user",
                content=_cau_goc_luot
            )
            _da_luu_cau["v"] = True

        # -----------------------
        # 1.2️⃣ LLM Query Rewriter — turn follow-ups into self-contained queries
        # ("thống kê theo line đi" -> "thống kê sản lượng tháng 8/2026 theo line, FAC01")
        # -----------------------
        effective_input = user_input
        rewrite_meta = None
        try:
            saved_ctx = await context_manager.get_context(session_id)
            # G2: lop chon cong cu bang schema da chay o buoc 0.9 (B65-4: truoc cong tu khoa). Ket qua thay
            # luon bo viet lai cau (bot mot luot goi LLM). None thi moi thu chay y nhu cu.
            if isinstance(tool_plan, dict):
                if tool_plan and tool_plan.get("kind") == "data":
                    rewrite_meta = {"rewritten": user_input, "is_followup": False, "kind": "data_query"}
                elif tool_plan and tool_plan.get("kind") == "about_result":
                    rewrite_meta = {"rewritten": user_input, "is_followup": False,
                                    "kind": "question_about_result"}
                elif tool_plan and tool_plan.get("kind") == "chat":
                    rewrite_meta = {"rewritten": user_input, "is_followup": False, "kind": "other"}
            if tool_plan:
                # Lop schema da phan loai va chon cong cu -> khong can bo viet lai
                # cau nua. Chay ca hai la ton gap doi luot goi LLM va nhanh het quota.
                logger.info("[Rewriter] bo qua: lop schema da xu ly (%s)", tool_plan.get("kind"))
            elif saved_ctx and _self_contained_question(user_input):
                logger.info("[Rewriter] bo qua: cau da du loai du lieu + moc thoi gian "
                            "(tiet kiem mot luot goi LLM)")
            elif tool_selector.one_brain():
                # 1B.3: the rewriter is not on the data path; selector failures go to 1B.6, never to a rewrite
                logger.info("[Rewriter] off: one brain")
            elif saved_ctx:
                from app.ai.query_rewriter import rewrite_query
                # Cau tiep noi ma luong xac dinh tu xu ly duoc thi KHONG can
                # cho model local 60s khi Groq ban — resolver ke thua ngu canh roi.
                rewrite_meta = await rewrite_query(
                    user_input, saved_ctx, locale,
                    allow_local=not _followup_without_llm(user_input),
                )
                logger.info(f"[Rewriter] meta={rewrite_meta} saved_ctx_keys={[k for k, v in saved_ctx.items() if v]}")
                # Only adopt the rewrite for actual follow-ups; a self-contained
                # question keeps its original wording (rewrites can shift template matching).
                if (
                    rewrite_meta
                    and rewrite_meta.get("is_followup")
                    and rewrite_meta.get("rewritten")
                    and rewrite_meta["rewritten"] != user_input
                ):
                    effective_input = rewrite_meta["rewritten"]
                    # Nha may nguoi dung NEU RO trong cau goc phai thang tuyet doi.
                    # Rewriter tung ke thua nha may cu va thay TMS bang DJVN ->
                    # nguoi dung hoi TMS nhung nhan so lieu DJVN, khong he duoc bao.
                    effective_input = _keep_user_factory(user_input, effective_input)
                    effective_input = _keep_user_time(user_input, effective_input)
                    effective_input = _keep_user_period(user_input, effective_input)
                    effective_input = _keep_user_dates(user_input, effective_input)
                    effective_input = _keep_user_central_time(user_input, effective_input)
                    logger.info(f"[Rewriter] '{user_input}' -> '{effective_input}'")
        except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
            raise
        except Exception as e:
            logger.warning(f"Query rewrite failed: {_safe_err(e, request, authorization, context)}")

        # -----------------------
        # 1.3️⃣ Dinh tuyen (B65-4): data / about_result / chat — MOT cho quyet dinh
        # -----------------------
        # Bo chon da quyet thi khong regex nao duoc de (loi 13/10: chon chat / about_result nhung cong
        # _followup_without_llm thay "sản xuất" -> truy van MES lai). Ngoai le: BANG_UU_TIEN (R0, E2, E4, E5,
        # run inside / right after select). GS E525: a None selection no longer has a raw-text fallback —
        # the 1B.6 branch above already answered llm_busy / llm_unclear before reaching here.
        from app.planner.dinh_tuyen import dinh_tuyen as _dinh_tuyen

        # _strength / _needs_rewriter_ok chi co nghia o nhanh du phong
        # chieu_cau (B65-4d): cau neu mot chieu ontology = hoi thong tin, khong gan nhan gop_y (dinh_tuyen thuan)
        try:
            from app.planner.domain_registry import get_registry as _greg_dt
            _chieu_cau = _greg_dt().parse_group_by(user_input)
        except Exception:  # noqa: BLE001 — chi la nhan log
            _chieu_cau = None
        # 1B-G2: the frame's question type is the single gop_y source.
        # The cleaned frame stores it under "kind"; a raw frame under
        # "loai_cau". A missing frame labels nothing, never errors.
        _khung_dt = tool_selector.khung_luot() if tool_selector.ENABLED else None
        _loai_cau_dt = (_khung_dt.get("loai_cau") or _khung_dt.get("kind")) if isinstance(_khung_dt, dict) else None
        # E5: a demoted chat ticket reaches dinh_tuyen as chon=None. GS E525:
        # there is no keyword backup any more — no fallback is passed, so the
        # route is tuyen None, the default planner path. tool_plan is only
        # lent as None for this one call and is restored right after: the
        # rest of the turn still reads the original chat ticket. (The E7
        # guard pins the exact call text, so this block must not repeat it.)
        _tool_plan_goc_e5 = tool_plan
        if _e5_demoted:
            tool_plan = None
        try:
            _dt = _dinh_tuyen(user_input, tool_plan,
                              {"rewrite_meta": rewrite_meta, "needs_rewriter_ok": _needs_rewriter_ok,
                               "strength": _strength,
                               "bang_cu_khong_du": _bang_cu_khong_du, "chieu_cau": _chieu_cau,
                               "loai_cau": _loai_cau_dt})
        finally:
            tool_plan = _tool_plan_goc_e5
        _tuyen = _dt.get("tuyen")
        logger.info("[DinhTuyen] %s (%s)", _tuyen, _dt.get("ly_do"))
        if _dt.get("gop_y"):
            # H44=b (chu SP 14/10): log + request_log.answer_kind "gop_y" (qua intent.gop_y); KHONG ghi
            # message_feedback (vote bat buoc up/down, de ghi oan)
            logger.info("[GopY] %s", str(user_input)[:200])

        if _loai_cau_dt == "do_moi_du_lieu":
            # E681 (GS E682(3)): the ticket, not the raw text, says the turn asks how
            # up-to-date the data is. Answer from the warehouse via data_freshness,
            # with the factories the ticket names, never via LLM chat.
            from app.services import data_freshness as _fresh_e681
            _facs_e681 = [c for c in ((_khung_dt or {}).get("nha_may") or []) if isinstance(c, str)]
            _msg_e681 = await _fresh_e681.answer(_facs_e681, locale, gio_vn.bay_gio())
            await _persist_exchange(_msg_e681)
            return JSONResponse(content={
                "user_input": user_input,
                "intent": {"intent": "data_freshness", "source": "data"},
                "decision": {"mode": "chat", "viz": None, "target": None},
                "planner_result": {"data": [], "count": 0},
                "chat_text": _msg_e681,
                "session_id": session_id,
            })

        if _tuyen == "chat":
            # KHOAN-410A: how-to turn with no knowledge source -> fixed sentence, no LLM chat call
            gap_body = knowledge_gap.gap_response(tool_plan, _khung_dt, locale, user_input, session_id)
            if gap_body is not None:
                await context_manager.save_message(session_id=session_id, role="assistant", content=gap_body["chat_text"])
                return JSONResponse(content=gap_body)
            # Bo chon tra chat: nguon giu nhu cu de cham diem / giao dien khong doi ("gate" khi tin hieu yeu)
            _nguon_chat = _dt.get("nguon") or ("gate" if _needs_rewriter_ok else "rewriter")
            if _nguon_chat == "gate" and not rewrite_meta:
                logger.info("[Gate] weak data signal + rewriter unavailable -> conversational answer")
            chat_answer = await _chat_via_llm(user_input)
            if chat_answer:
                await context_manager.save_message(
                    session_id=session_id, role="assistant", content=chat_answer[:4000]
                )
            return JSONResponse(content={
                "user_input": user_input,
                "intent": dict({"intent": "chat", "source": _nguon_chat, "tuyen": _tuyen},
                               **({"gop_y": True} if _dt.get("gop_y") else {})),
                "decision": {"mode": "chat", "viz": None, "target": None},
                "planner_result": {"data": [], "count": 0},
                "chat_text": chat_answer or "",
                "session_id": session_id,
            })

        # B70a (H59): cau neu CA ma chua loc duoc theo khung ca -> hoi lai co huong dan, KHONG goi cong cu nao (moi
        # duong tra so phia sau: bang cu, truy vet, planner, kho). Dat sau tuyen chat: cau khong lay so ("ca dem lam
        # may gio") van tra loi binh thuong. Truoc cong hoi ky: hoi ky truoc roi moi noi chua tach ca la hai luot thua.
        # v2: xet ca cau da viet lai (moi duong phia sau dung effective_input). Duong ra so TRUOC day (nguong gia dinh,
        # bieu do bang cu) goi cung _ly_do_chan_ca tren cau goc — chua co cau viet lai o do.
        _ly_do_ca = _ly_do_chan_ca(
            [user_input, effective_input, (rewrite_meta or {}).get("rewritten") if isinstance(rewrite_meta, dict) else None],
            tool_plan, saved_ctx or {}, _tuyen)
        # 4.5 G3: a specific shift that resolves to a calendar frame passes
        # the gate with its query plan rewritten; an unresolved shift keeps
        # the block, with a specific note only when a loader was consulted
        # (no loader -> the B70a message stays byte-identical).
        _shift_note = ""
        if _ly_do_ca == "ca_chua_tach":
            # E722: hand the request's MES service and the asker's token to
            # the gate so it can read the Factory Configuration day start
            # once (law C); no service -> day_start stays None (old law).
            _memo_gate = _TURN_DAY_START_MEMO.get()
            if _memo_gate is not None and _memo_gate.get("svc_failed"):
                # E904: the turn's wiring already tried the getter once.
                _svc_gate = None
            else:
                try:
                    from app.adapters.oee_service import get_oee_service as _get_svc_gate

                    _svc_gate = _get_svc_gate()
                except Exception:  # noqa: BLE001 - no service available: the gate keeps the old behaviour
                    _svc_gate = None
                    # E928: the getter was tried once here; record it in the
                    # turn memo so the lazy wiring later in the turn does
                    # not try the getter a second time (E722 (j) pins one
                    # try). Only when the turn was not wired yet, so an
                    # already-set pair is never clobbered.
                    if _TURN_DAY_START_MEMO.get() is None:
                        _TURN_DAY_START_MEMO.set({"pair": None, "svc_failed": True})
            _shift_res = await resolve_shift_for_question_async(
                [user_input, effective_input, (rewrite_meta or {}).get("rewritten") if isinstance(rewrite_meta, dict) else None],
                tool_plan=tool_plan, saved_ctx=saved_ctx or {}, route=_tuyen, factory_code=factory_code,
                svc=_svc_gate, token=_mes_user_token)
            if _shift_res.get("status") == "ok":
                apply_shift_frame_to_tool_plan(tool_plan, _shift_res)
                _ly_do_ca = None
                if isinstance(tool_plan, dict):
                    tool_plan["shift_frame_note"] = shift_frame_note(_shift_res, locale)
            elif _shift_res.get("loader_used"):
                _shift_note = shift_frame_note(_shift_res, locale)
        if _ly_do_ca:
            _dau_chan = (_xn_ng + "\n\n" + _shift_note) if (_xn_ng and _shift_note) else (_shift_note or _xn_ng)
            return await _tra_chan_ca(_ly_do_ca, _dau_chan)

        if _tuyen == "about_result":
            # Duong hoi ve bang cu ben duoi (_tra_loi_bang_cu) doc rewrite_meta.kind
            rewrite_meta = dict(rewrite_meta or {})
            rewrite_meta["kind"] = "question_about_result"
            rewrite_meta.setdefault("rewritten", user_input)
            rewrite_meta.setdefault("is_followup", True)

        def _kiem_quyen_mes():
            """B111 (luat B1): tuyen du lieu sap goi MES -> luot phai co token MES cua nguoi hoi. Quyet o auth_plan
            (token_nguoi_hoi): khai "khong token" -> CanDangNhapMes noi len cua ra (_tra_loi_loi_khai_bao: cau "can dang
            nhap MES", 0 luot MES). Truoc B111 ham nay (_thieu_token) chi chan khi CA env lan request deu thieu token,
            con lai cho chay bang token dich vu. Khong boc try: loi khai bao khong duoc nuot."""
            _auth_plan.token_nguoi_hoi()

        if _tuyen != "about_result":
            if _bang_cu_khong_du and (rewrite_meta or {}).get("kind") == "question_about_result":
                # B65-4c: cho hoi bang cu phia sau doc rewrite_meta.kind -> tuyen data phai la truy van moi
                rewrite_meta = dict(rewrite_meta, kind="data_query")
            # ------------------------------------------------------
            # Data path requires the asker's MES token (B111: khong con token dich vu trong luot hoi)
            # B65-4: chuyen xuong sau dinh tuyen — chat / about_result (tra loi tu bang cu) khong can MES.
            # Tuyen None (du phong khong quyet) = duong planner mac dinh -> van kiem nhu 12273de.
            # ------------------------------------------------------
            _kiem_quyen_mes()

        async def _tra_loi_mes_auth(e):
            """B62d: MesAuthError tu moi cho (planner / truy_vet / dem_serial) di cung mot duong, cung nhan."""
            # Hai tinh huong KHAC HAN nhau, khong duoc gop lam mot:
            #  - Dung token RIENG cua user (MES truyen sang): MES tu choi = nguoi
            #    dung khong duoc cap quyen xem phan nay. Loi cua quyen, khong phai
            #    cua he thong -> dung bao ho di "cap lai token".
            #  - Dung token dich vu: day moi la su co tich hop cua ben minh.
            _user_token = bool(_mes_user_token)
            # B10f vong 3: 601 unauthorized_missing_feature_code = FeatureCode Sun gui sai -> loi CAU HINH cua Sun,
            # khong phai quyen nguoi dung, cung khong phai token hong. Bat ke co token nguoi hoi hay khong.
            _cfg_err = la_loi_cau_hinh(e)
            # B62c: dau vet van hanh - token nguoi dung bi MES tu choi 401/601 = het han (khac 403 = thieu quyen that).
            # Chi danh nhan cho meter (error_code), khong doi thong diep / body.
            # BAI 54 v5b: TokenHong KHONG toi day (moi `except MesAuthError` co `except LOI_KHAI_BAO: raise` dung truoc,
            # ratchet R4) -> chi con loi MES that 401/403/601; token hong do _tra_loi_loi_khai_bao tra loi.
            _ly = None
            if _user_token and not _cfg_err and la_loi_token(e):
                _ly = "token_het_han"
            if _cfg_err:
                msg = ktl.cau_loi_quyen("cau_hinh", locale, nhan=_endpoint_label(e.endpoint, locale))
                logger.error("MES 601 thieu/sai FeatureCode tai %s: %s (loi cau hinh Sun)", _scrub_log_text(str(e.endpoint), request, authorization, context), _scrub_log_text(str(e.detail), request, authorization, context))
            elif _ly == "token_het_han":
                # HF-B1: the asker's token was rejected (expired / invalid) -> sign in again, not "ask for access"
                msg = ktl.cau("token_het_han", locale)
                logger.info("MES tu choi token cua user tai %s: %s", _scrub_log_text(str(e.endpoint), request, authorization, context), _scrub_log_text(str(e.detail), request, authorization, context))
            elif _user_token:
                msg = ktl.cau_loi_quyen("user", locale, nhan=_endpoint_label(e.endpoint, locale))
                logger.info("MES tu choi quyen cua user tai %s: %s", _scrub_log_text(str(e.endpoint), request, authorization, context), _scrub_log_text(str(e.detail), request, authorization, context))
            else:
                msg = _cau_token_tich_hop(e, locale)
            await context_manager.save_message(session_id=session_id, role="assistant", content=msg)
            return {"session_id": session_id, "chat_text": msg, "planner_result": {"data": [], "count": 0},
                    "rewritten_input": effective_input if effective_input != user_input else None,
                    # no_permission = QUYEN cua user; mes_unauthorized = token tich hop hong.
                    "error": errors.MES_UNAUTHORIZED if _cfg_err else (
                        errors.NO_PERMISSION if _mes_user_token else errors.MES_UNAUTHORIZED),
                    **({"error_ly_do": _ly} if _ly else {})}

        async def _tra_loi_mes_http(e):
            """B93: MES tra ma HTTP khong phai quyen (404/5xx/599...) -> resp.raise_for_status() nem HTTPStatusError
            (401/403/601 da thanh MesAuthError o adapter). Cau co dinh, ma HTTP lay tu response (khong co thi bo, khong
            doan); log chi ghi path + ma, da che. Tra HTTP 200 + luu tin assistant nhu _tra_loi_mes_auth."""
            _resp = getattr(e, "response", None)
            _ma = getattr(_resp, "status_code", None)
            _ma = _ma if isinstance(_ma, int) else None
            try:
                _path = str(e.request.url.path or "")
            except RuntimeError:  # HTTPStatusError khong gan request (gia lap cu) -> httpx nem RuntimeError
                _path = ""
            _ep = next((k for k in _ENDPOINT_LABELS if _path.endswith(k)), "")
            _nhan = _endpoint_label(_ep, locale) if _ep else ""
            # B93c: MES tra 200 nhung than khong doc duoc -> cau rieng (khong "loi 200", khong "chua co du lieu")
            _hong = isinstance(e, mes_gateway.MesKhongDocDuoc)
            if _hong:
                _ma = None
            msg = ktl.cau_loi_mes(errors.MES_DU_LIEU_HONG if _hong else errors.MES_HTTP_ERROR, locale, nhan=_nhan, ma_http=_ma)
            logger.warning("MES tra loi HTTP %s tai %s", "du lieu khong doc duoc" if _hong else (_ma if _ma else "?"),
                           _scrub_log_text(_ep or _path or "?", request, authorization, context))
            await context_manager.save_message(session_id=session_id, role="assistant", content=msg)
            return {"session_id": session_id, "chat_text": msg, "planner_result": {"data": [], "count": 0},
                    "rewritten_input": effective_input if effective_input != user_input else None,
                    "error": errors.MES_DU_LIEU_HONG if _hong else errors.MES_HTTP_ERROR, **({"mes_status": _ma} if _ma else {})}

        async def _tra_loi_bang_cu(ghi_chu=None, nguon="hoi_sau_ve_duong_cu"):
            """Tra loi cau hoi ve bang vua xem (about_result). None = khong tra loi duoc -> di tiep planner.
            B11b2: hoi sau khong doc duoc kho cung ve day, `ghi_chu` (mot cau) dat dau cau tra loi va luon co cau
            tra loi (it nhat la chinh ghi chu) — khong quay lai planner lan hai."""
            try:
                from app.cache.redis_cache import cache as redis_cache
                last_rows = await redis_cache.get_last_result(session_id)
            except _auth_plan.LOI_KHAI_BAO:  # B111 (R4): doc bang vua xem (du lieu MES) khi khong token -> CanDangNhapMes noi len, khong nuot
                raise
            except Exception:
                last_rows = None
            # B65-2: cau tra loi o day dua tren BANG CU (khong co trong planner_result) + ghi chu -> nguon so
            kiem_so.ghi_nguon(rows=last_rows if isinstance(last_rows, list) else None, van_ban=ghi_chu)
            qa_answer = None
            # Bang gom theo line KHONG co cot factoryCode -> khong noi ro thi
            # LLM bia ma nha may theo chu trong cau hoi cua nguoi dung.
            # B53b1 (H03.2): doc ca khi khong co bang — decision.filters can ky / nha may dang xem.
            _src = None
            try:
                _sc = await context_manager.get_context(session_id) or {}
                _src = {"factory": _sc.get("factory_code"),
                        "from": _sc.get("last_time_from"),
                        "to": _sc.get("last_time_to"),
                        "entity": _sc.get("last_entity")}
            except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
                raise
            except Exception as _e:
                logger.warning("Khong doc duoc ngu canh cho hoi-dap: %s", _e)
            # B53b2: "line nao ... nhat?" hoi tren bang vua xem (H05.4/H06.3 co the di nhanh nay) -> tra loi
            # tat dinh tu chinh bang do, khong qua LLM; tinh khong duoc thi giu duong LLM nhu cu.
            # Bang vua xem bi cat (top N / thieu trang / cache cat) -> top-1 tren phan con lai sai: de LLM kem
            # ghi chu nhu duong synthesis. Thieu co (cache cu, loi doc) = khong chac -> coi nhu bi cat.
            _bang_cat = True
            if last_rows:
                try:
                    _bang_cat = (await redis_cache.get(f"session:{session_id}:last_result_cat")) is not False
                except Exception:
                    _bang_cat = True
            _top_spec = None
            # B53b2rv(2): ngu canh mat entity (None) -> chi coi la bang san luong khi bang co cot san luong;
            # truoc day bang loi / dung may mat entity cung di nhanh top san luong.
            _ent_bc = (_src or {}).get("entity")
            _la_bang_sl = _ent_bc == "production"
            if _ent_bc is None and isinstance(last_rows, list):
                try:
                    from app.planner import chi_so as _cs_bc
                    _la_bang_sl = any(isinstance(r, dict) and any(c in r for c in _cs_bc._SL) for r in last_rows[:50])
                except Exception:  # noqa: BLE001
                    _la_bang_sl = False
            if last_rows and not _bang_cat and _la_bang_sl:
                try:
                    from app.ai import chi_ra_top as _crt
                    _top_spec = _crt.nhan_dien_tu_phieu(tool_plan)
                    if _top_spec:
                        qa_answer = _crt.tra_loi(_top_spec, last_rows, locale,
                                                 ky=((_src or {}).get("from"), (_src or {}).get("to")))
                except Exception as _e:
                    logger.warning("[ChiRaTop] bang cu loi, roi ve LLM: %s", _e)
                    qa_answer = None
            elif last_rows and not _bang_cat:
                # B53e1: bang cu la dung may / loi / OEE -> chi so suy tu entity cua bang do (nhan_dien_tu_phieu)
                try:
                    from app.ai import chi_ra_top as _crt
                    _top_spec = _crt.nhan_dien_tu_phieu(tool_plan, (_src or {}).get("entity"))
                    if _top_spec:
                        qa_answer = _crt.tra_loi_chi_so(_top_spec, last_rows, locale)
                except Exception as _e:
                    logger.warning("[ChiRaTop] bang cu loi, roi ve LLM: %s", _e)
                    qa_answer = None
            if qa_answer and _top_spec:
                # B53e2: vua chi ra mot doi tuong bang tra loi tat dinh -> nho cho "may do" luot sau (hoa -> xoa)
                try:
                    await _ngu_canh_luu_top(_nc_key, _rc_ck, _nc, _crt.doi_tuong_top(
                        _top_spec, last_rows, ky=((_src or {}).get("from"), (_src or {}).get("to"))),
                        (_src or {}).get("factory"))
                except Exception as _e:
                    logger.warning("[NguCanh] khong nho duoc top: %s", type(_e).__name__)
            # B65-3 (tang 5b): phep tinh nguoi dung xin tren bang cu -> MA tinh truoc, LLM chi chep. Chi khi day la
            # cau hoi ve bang (khong co ghi_chu): duong du phong cua truy vet / tra kho tra loi cau KHAC bang cu.
            _kq_pt = None
            if last_rows and not qa_answer and not ghi_chu:
                _kq_pt = await _phep_tinh_cho_bang(tool_plan, user_input, last_rows, _src, locale, _bang_cat)
            if last_rows and not qa_answer:
                from app.ai.synthesis import answer_about_result
                # Chi truyen phep_tinh khi co: giu chu ky cu cho moi ben goi / ban thay the khac
                qa_answer = await answer_about_result(user_input, last_rows, locale=locale, source=_src,
                                                      **({"phep_tinh": _kq_pt} if _kq_pt else {}))
            if not qa_answer and last_rows:
                _cols_avail = ", ".join(list(last_rows[0].keys())[:8]) if isinstance(last_rows[0], dict) else ""
                # LLM ban (Groq 429) nhung BANG VAN CON: tra loi bang cong thuc.
                # Truoc day roi ve hoi LLM chay -> no bao "khong thay bang nao".
                qa_answer = _answer_from_rows_offline(user_input, last_rows, locale)
                if _kq_pt:
                    # LLM ban: so cua phep tinh van do ma tinh -> dua thang khoi ket qua (khong de mat)
                    from app.ai.synthesis import khoi_phep_tinh
                    _pt_txt = khoi_phep_tinh(_kq_pt, locale)
                    if _pt_txt:
                        qa_answer = _pt_txt + ("\n\n" + qa_answer if qa_answer else "")

            if not qa_answer:
                # No cached rows (or QA failed): answer conversationally rather than
                # dumping a planner result the user did not ask for.
                try:
                    qa_answer = await _chat_via_llm(user_input)
                except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
                    raise
                except Exception as e:
                    logger.warning(f"QA chat fallback failed: {_safe_err(e, request, authorization, context)}")
            if not qa_answer and last_rows:
                # Lop cuoi: LLM khong tra loi duoc (429/timeout) nhung BANG VAN CON.
                # Noi dung su that thay vi de trong hoac bao "khong thay bang nao".
                qa_answer = ktl.cau("bang_gan_nhat_ai_ban", locale, n=len(last_rows), cot=_cols_avail)
                # B65-4b: van con bang -> noi them cac dong nhan dinh do MA tinh (ty le toan bang, dat / khong dat,
                # xep hang), khong qua LLM. BAI 49 SUA: dong do MOT bo dung (khung_tra_loi.dong_nhan_dinh — cung bo
                # voi cau_du_phong / chan_so); nhan_dinh.van_ban la loi dan cho LLM, khong in ra nguoi dung.
                # Bang khong co chi so nao -> [] -> giu nguyen cau tren.
                try:
                    from app.ai import nhan_dinh as _nd_mod
                    from app.ai.khung_tra_loi import dong_nhan_dinh
                    _s_nd = _src or {}
                    _ent_nd = _s_nd.get("entity") if isinstance(_s_nd.get("entity"), str) and _s_nd.get("entity") else "production"
                    _vb_nd = "\n".join(dong_nhan_dinh(
                        _nd_mod.nhan_dinh(last_rows, _ent_nd, ky=(_s_nd.get("from"), _s_nd.get("to")), nguon=_src),
                        locale))
                    if _vb_nd:
                        qa_answer = qa_answer + "\n\n" + _vb_nd
                except Exception as _e:
                    logger.warning("[NhanDinh] du phong bang cu loi (bo qua): %s", type(_e).__name__)
            # B98+B101 (S1 22/10): tra loi tren BANG VUA XEM co ky -> cung khung / trinh tu voi duong du lieu (lap_payload):
            # khung (ky cua bang) -> ghi chu duong du phong (doi nghia: tra tu bang cu) -> cau chinh. Khong bang / khong
            # ky (tro chuyen) -> giu nhu cu, khong khung.
            _qa_chinh = qa_answer
            if ghi_chu:
                qa_answer = (ghi_chu + ("\n\n" + qa_answer if qa_answer else "")).strip()

            if qa_answer:
                await context_manager.save_message(
                    session_id=session_id, role="assistant", content=qa_answer[:4000]
                )
                _s = _src or {}
                _dec_qa = {"mode": "chat", "viz": None, "target": None,
                           "filters": _bo_loc_quyet_dinh(_s.get("factory"), _s.get("from"), _s.get("to"))}
                if isinstance(_s.get("entity"), str) and _s["entity"].strip():
                    _dec_qa["entity"] = _s["entity"].strip()
                _phan_qa = {}
                if last_rows and _s.get("from") and _s.get("to"):
                    _phan_qa = {"_phan_tl": {"khung": _khung_tu_ke_hoach(_dec_qa, locale),
                                             "truoc_chinh": [ghi_chu] if ghi_chu else []}}
                return JSONResponse(
                    content={
                        "user_input": user_input,
                        "intent": dict({"intent": "chat", "source": nguon if ghi_chu else "rewriter", "tuyen": _tuyen},
                                       # H44=b: response_blocks.answer_kind ghi "gop_y" vao request_log ->
                                       # ra_soat nhom gop_y (khong bang / cot moi, khong ghi phieu)
                                       **({"gop_y": True} if _dt.get("gop_y") and not ghi_chu else {})),
                        "decision": _dec_qa,
                        "planner_result": {"data": [], "count": 0},
                        "chat_text": (_qa_chinh or "") if _phan_qa else qa_answer,
                        "session_id": session_id,
                        **_phan_qa,
                    }
                )
            return None

        # B10b-2c: truy vet nhan / lo — cau tra loi dung bang ma tu kho, 0 LLM (ca chon cong cu lan tra loi): dat
        # TRUOC intent parser / planner / synthesis. Thieu ma / ma hong / thieu nha may -> hoi lai; khong doc duoc kho
        # -> duong cu (nhu hoi_sau) + ghi chu.
        if isinstance(tool_plan, dict) and tool_plan.get("tool") == "truy_vet":
            from app.adapters import truy_vet_service as _tvs

            _tv_args = tool_plan.get("args") if isinstance(tool_plan.get("args"), dict) else {}
            # E138-R5B (C5): the code comes from the ticket's args.ma only;
            # no code on the ticket -> ask back below, the raw question is
            # never re-read for a code.
            if not _tv_args.get("ma"):
                _loi_tv = tool_plan.get("ma_loi")
                if _loi_tv == "nhieu_ma":
                    ask_tv = ktl.cau("truy_vet_nhieu_ma", locale)
                    ask_tv += "\n• " + "\n• ".join("**%s**" % x for x in (tool_plan.get("ma_options") or []))
                elif _loi_tv:
                    ask_tv = ktl.cau("truy_vet_ma_loi", locale)
                else:
                    ask_tv = ktl.cau("truy_vet_thieu_ma", locale)
                logger.info("[HoiLai] truy vet thieu ma (%s)", _loi_tv or "khong_ma")
                await context_manager.save_message(session_id=session_id, role="assistant", content=ask_tv)
                return JSONResponse(content={
                    "user_input": str(user_input).encode("utf-8", "replace").decode("utf-8"),
                    "intent": {"intent": "clarify", "source": "truy_vet_ma"},
                    "decision": {"mode": "clarify", "viz": None, "target": None},
                    "planner_result": {"data": [], "count": 0},
                    "missing": _clarify_missing("truy_vet_ma"),
                    "chat_text": ask_tv,
                    "session_id": session_id,
                })
            # Factory (E138-R2 v3): args.factory (trusted) > session > UI. None -> ask back (hard rule 6), never guess.
            # KHOAN-412-DOC-V1 (b): for a serial trace (chain / same lot) the session
            # factory is NOT an explicit factory, and neither is the request
            # factoryCode: the frontend resends every factory named earlier in the
            # session (App.jsx factoryCodes). Only the ticket span of THIS turn
            # counts. Without it, the service searches BOTH production factories
            # instead of asking back. Label / lot traces keep the old rule
            # (session counts, else ask back).
            if _tv_args.get("ten") == "serial_no":
                _fc_tv = _resolve_turn_factory(tool_plan)
            else:
                _fc_tv = _resolve_turn_factory(tool_plan, (saved_ctx or {}).get("factory_code"), factory_code)
            if (not _fc_tv or not _is_fc(_fc_tv)) and _tv_args.get("ten") != "serial_no":
                ask = _hoi_nha_may(locale)
                await context_manager.save_message(session_id=session_id, role="assistant", content=ask)
                return {"session_id": session_id, "chat_text": ask, "planner_result": {"data": [], "count": 0},
                        "needs_factory": True}
            # BAI 54 v4: khong chep token vao plan; truy_vet lay token nguoi hoi tu khai bao (_analyze_chinh)
            _plan_tv = {"filters": ({"factoryCode": _fc_tv} if _fc_tv else {}), "args": dict(_tv_args), "locale": locale}
            try:
                _kq_tv = await _tvs.chay(_plan_tv)
            except _tvs.TruyVetVeDuongCu as e:
                logger.info("[TruyVet] ve duong cu: %s", e.ly_do)
                if e.ly_do in _tvs.LY_DO_KHO_HONG:
                    # B10b-2d: cong kho hong -> cau co dinh, 0 LLM (khong co bang cu nao dung duoc cho truy vet)
                    msg = _tvs.ghi_chu_kho_hong(locale)
                    kiem_so.ghi_nguon(van_ban=msg)
                    await context_manager.save_message(session_id=session_id, role="assistant", content=msg)
                    return JSONResponse(content={
                        "user_input": str(user_input).encode("utf-8", "replace").decode("utf-8"),
                        "intent": {"intent": "chat", "source": "truy_vet_ve_duong_cu"},
                        "decision": {"mode": "chat", "viz": None, "target": None},
                        "planner_result": {"data": [], "count": 0},
                        "chat_text": msg,
                        "session_id": session_id,
                    })
                return await _tra_loi_bang_cu(e.cau(locale), nguon="truy_vet_ve_duong_cu")
            except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
                raise
            except MesAuthError as e:
                # B62d: truy vet chay NGOAI try cua planner.execute -> khong bat o day thi MesAuthError thanh 500
                return await _tra_loi_mes_auth(e)
            except _tvs.TruyVetTraLoi as e:
                logger.info("[TruyVet] tra loi co dinh: %s", e.ly_do)
                msg = e.cau(locale)
                await context_manager.save_message(session_id=session_id, role="assistant", content=msg)
                return JSONResponse(content={
                    "user_input": str(user_input).encode("utf-8", "replace").decode("utf-8"),
                    "intent": {"intent": "chat", "source": "truy_vet"},
                    "decision": {"mode": "chat", "viz": None, "target": None},
                    "planner_result": {"data": [], "count": 0},
                    "chat_text": msg,
                    "session_id": session_id,
                })
            await context_manager.save_message(session_id=session_id, role="assistant",
                                               content=_kq_tv["chat_text"][:4000])
            _dec_tv = {"mode": "table", "viz": "table", "target": None, "entity": "trace",
                       "filters": {"factoryCode": _fc_tv}}
            return JSONResponse(content={
                "user_input": str(user_input).encode("utf-8", "replace").decode("utf-8"),
                "intent": {"intent": "query", "source": "truy_vet"},
                "decision": _dec_tv,
                "planner_result": {"data": _kq_tv["rows"], "count": len(_kq_tv["rows"])},
                "chat_text": _kq_tv["chat_text"],
                "session_id": session_id,
                # B98+B101: co bang -> khung (truy vet theo ma, khong ky -> "hiện tại lúc HH:MM ngày dd/mm") lap o lap_payload
                **({"_phan_tl": {"khung": _khung_tu_ke_hoach(_dec_tv, locale)}} if _kq_tv["rows"] else {}),
            })

        # KHOAN-DANH-MUC: catalogue question (KG membership/listing, no figure, no period)
        # -> danh_muc service, 0 LLM. Unknown or ambiguous node -> the service raises
        # DmClarify and the user is asked again; facts come only from the KG index.
        if isinstance(tool_plan, dict) and tool_plan.get("tool") == "danh_muc":
            from app.adapters import danh_muc_service as _dms

            _fc_dm = _resolve_turn_factory(tool_plan, (saved_ctx or {}).get("factory_code"), factory_code)
            if not _fc_dm or not _is_fc(_fc_dm):
                ask = _hoi_nha_may(locale)
                await context_manager.save_message(session_id=session_id, role="assistant", content=ask)
                return {"session_id": session_id, "chat_text": ask, "planner_result": {"data": [], "count": 0},
                        "needs_factory": True}
            try:
                _kq_dm = await _dms.chay({"filters": {"factoryCode": _fc_dm}, "args": tool_plan.get("args") or {},
                                          "text": user_input, "locale": locale,
                                          **({"khung": tool_plan["khung"]} if isinstance(tool_plan.get("khung"), dict) else {})})
                _dm_txt, _dm_rows, _dm_int, _dm_missing = _kq_dm["chat_text"], _kq_dm["rows"], "query", None
            except _dms.DmClarify as e:
                _dm_txt, _dm_rows, _dm_int, _dm_missing = e.text(locale), [], "clarify", _clarify_missing(e.reason)
            await context_manager.save_message(session_id=session_id, role="assistant", content=_dm_txt[:4000])
            # KHOAN-CT1511-DJVN-V2: a factory the user named explicitly in a
            # catalogue turn is the session factory for the rest of the VN day
            # (Q5). A catalogue turn otherwise writes no context at all (GS
            # E117: it must not touch the data topic), so a follow-up naming
            # no factory fell back to the session factory. Only the factory
            # is written here, never topic / scope / last_entity. The value
            # saved is _fc_dm, the turn factory already validated above
            # (a configured routing key, never a raw MES API code: an
            # unmapped API code must not become session context). A failed
            # save never breaks the answer (context is additive).
            try:
                from app.planner.context_manager import frame_names_factory as _frame_names_factory
                if _frame_names_factory(tool_plan.get("khung") if isinstance(tool_plan, dict) else None):
                    await context_manager.update_context(session_id, {"factory_code": _fc_dm})
            except _auth_plan.LOI_KHAI_BAO:  # R4 (BAI 54 v5): declaration errors surface, never swallowed
                raise
            except Exception as _catalogue_context_error:  # noqa: BLE001 - saving context is additive only
                logger.warning("[Catalogue] failed to save explicit factory to context: %s", type(_catalogue_context_error).__name__)
            _dec_dm = {"mode": "table" if _dm_rows else _dm_int, "viz": "table" if _dm_rows else None,
                       "target": None, "entity": "catalogue", "filters": {"factoryCode": _fc_dm}}
            return JSONResponse(content={
                "user_input": str(user_input).encode("utf-8", "replace").decode("utf-8"),
                "intent": {"intent": _dm_int, "source": "danh_muc"},
                "decision": _dec_dm,
                "planner_result": {"data": _dm_rows, "count": len(_dm_rows)},
                "missing": _dm_missing,
                "chat_text": _dm_txt,
                "session_id": session_id,
            })

        # 4.4 round 2 (G3): scan-count question at a node -> two-source scan_count service, 0 LLM.
        # Missing period / unknown or ambiguous node -> the service raises ScanClarify and the
        # user is asked again; numbers come only from the service (warehouse readers + compare).
        if isinstance(tool_plan, dict) and tool_plan.get("tool") == "scan_count":
            from app.adapters import scan_count_service as _scs

            _fc_sc = _resolve_turn_factory(tool_plan, (saved_ctx or {}).get("factory_code"), factory_code)
            if not _fc_sc or not _is_fc(_fc_sc):
                ask = _hoi_nha_may(locale)
                await context_manager.save_message(session_id=session_id, role="assistant", content=ask)
                return {"session_id": session_id, "chat_text": ask, "planner_result": {"data": [], "count": 0},
                        "needs_factory": True}
            # GS E967 (1): a hai_ky scan_count question runs BOTH periods
            # through the same service call a one-period question uses,
            # once per element (hai_ky_run_two_outcomes, the single
            # two-run path -- no second two-run loop is written here). A
            # failed run keeps its own text, the sentence that same
            # failure produces when the period is asked alone, and the
            # other run still answers. Both runs failing answers exactly
            # as the first period asked alone.
            _hk_sc = hai_ky_applies(tool_plan)
            _sc_two = False
            if _hk_sc is not None:
                async def _run_one_sc(_single_sc):
                    return await _scs.chay({"filters": {"factoryCode": _fc_sc}, "args": _single_sc.get("args") or {},
                                            "text": user_input, "locale": locale,
                                            **({"khung": _single_sc["khung"]} if isinstance(_single_sc.get("khung"), dict) else {})})

                _out_sc = await hai_ky_run_two_outcomes(tool_plan, _run_one_sc)
                _parts_sc = []
                for _single_sc, _kq_sc2, _exc_sc in (_out_sc or []):
                    if _exc_sc is None:
                        _parts_sc.append({"ok": True, "text": _kq_sc2["chat_text"], "rows": _kq_sc2["rows"],
                                          "intent": "query", "missing": None})
                    elif isinstance(_exc_sc, _scs.ScanClarify):
                        _parts_sc.append({"ok": False, "text": hai_ky_failed_run_text(_exc_sc, "scan_count", locale, _fc_sc, _mes_user_token),
                                          "rows": [], "intent": "clarify", "missing": _clarify_missing(_exc_sc.reason)})
                    else:
                        _parts_sc.append({"ok": False, "text": hai_ky_failed_run_text(_exc_sc, "scan_count", locale, _fc_sc, _mes_user_token),
                                          "rows": [], "intent": "query", "missing": None})
                if _parts_sc and not any(_p["ok"] for _p in _parts_sc):
                    _sc_txt, _sc_rows, _sc_int, _sc_missing = _parts_sc[0]["text"], [], _parts_sc[0]["intent"], _parts_sc[0]["missing"]
                else:
                    _sc_txt = hai_ky_join_answers([_p["text"] for _p in _parts_sc])
                    _sc_rows = [_r for _p in _parts_sc for _r in _p["rows"]]
                    _sc_int = "query"
                    _sc_missing = next((_p["missing"] for _p in _parts_sc if _p["missing"]), None)
                    try:
                        from app.planner import turn_record as _tr_sc
                        _tr_sc.note_context_updates(hai_ky_context_updates(tool_plan, _hk_sc))
                    except _auth_plan.LOI_KHAI_BAO:
                        raise
                    except Exception as _e_sc_store:  # noqa: BLE001 - recording the pair never breaks the answer
                        logger.warning("[HaiKy] context update failed: %s", type(_e_sc_store).__name__)
                _sc_two = True
            try:
                if _sc_two:
                    pass
                else:
                    _kq_sc = await _scs.chay({"filters": {"factoryCode": _fc_sc}, "args": tool_plan.get("args") or {},
                                              "text": user_input, "locale": locale,
                                              **({"khung": tool_plan["khung"]} if isinstance(tool_plan.get("khung"), dict) else {})})
                    _sc_txt, _sc_rows, _sc_int, _sc_missing = _kq_sc["chat_text"], _kq_sc["rows"], "query", None
            except _scs.ScanClarify as e:
                _sc_txt, _sc_rows, _sc_int, _sc_missing = e.text(locale), [], "clarify", _clarify_missing(e.reason)
            await context_manager.save_message(session_id=session_id, role="assistant", content=_sc_txt[:4000])
            _dec_sc = {"mode": "table" if _sc_rows else _sc_int, "viz": "table" if _sc_rows else None,
                       "target": None, "entity": "scan_count", "filters": {"factoryCode": _fc_sc}}
            return JSONResponse(content={
                "user_input": str(user_input).encode("utf-8", "replace").decode("utf-8"),
                "intent": {"intent": _sc_int, "source": "scan_count"},
                "decision": _dec_sc,
                "planner_result": {"data": [], "count": 0},
                "missing": _sc_missing,
                "chat_text": _sc_txt,
                "session_id": session_id,
            })

        # 3.2-R layer 4: intraday production output, ONLY when args.time_window is present.
        # Without time_window this branch never runs and the old path is byte-identical.
        if (isinstance(tool_plan, dict) and tool_plan.get("tool") in _WINDOW_TOOLS
                and isinstance(tool_plan.get("args"), dict) and tool_plan["args"].get("time_window")):
            from app.adapters import dem_serial_service as _pi_dss
            from app.adapters import production_intraday as _pi

            _fc_pi = _resolve_turn_factory(tool_plan, (saved_ctx or {}).get("factory_code"), factory_code)
            if not _fc_pi or not _is_fc(_fc_pi):
                ask = _hoi_nha_may(locale)
                await context_manager.save_message(session_id=session_id, role="assistant", content=ask)
                return {"session_id": session_id, "chat_text": ask, "planner_result": {"data": [], "count": 0},
                        "needs_factory": True}
            _args_pi = dict(tool_plan.get("args") or {})
            if tool_plan.get("group_by") and not _args_pi.get("group_by"):
                _args_pi["group_by"] = tool_plan.get("group_by")
            try:
                _kq_pi = await _pi.run({"filters": {"factoryCode": _fc_pi}, "args": _args_pi,
                                        "group_by": tool_plan.get("group_by"),
                                        "text": user_input, "locale": locale})
                _pi_txt, _pi_rows, _pi_int, _pi_missing = _kq_pi["chat_text"], _kq_pi["rows"], "query", None
            except _auth_plan.LOI_KHAI_BAO:
                raise
            except MesAuthError as e:
                return await _tra_loi_mes_auth(e)
            except (_pi_dss.HoiLai, _pi_dss.KhongThay) as e:
                _pi_txt, _pi_rows = e.text(locale), []
                _pi_int = "clarify" if isinstance(e, _pi_dss.HoiLai) else "chat"
                _pi_missing = _clarify_missing(getattr(e, "missing", None)) if isinstance(e, _pi_dss.HoiLai) else None
            await context_manager.save_message(session_id=session_id, role="assistant", content=_pi_txt[:4000])
            _dec_pi = {"mode": "table" if _pi_rows else _pi_int, "viz": "table" if _pi_rows else None,
                       "target": None, "entity": "production", "filters": {"factoryCode": _fc_pi}}
            _day_pi = str((_pi_rows[0] if _pi_rows and isinstance(_pi_rows[0], dict) else {}).get("day") or "")[:10]
            # E900 step 2: a het_ca window whose adapter row carries the
            # resolved hours + end date copies them into filters, so the
            # frame line can state the real window (see _khung_tu_ke_hoach).
            _row_pi = _pi_rows[0] if _pi_rows and isinstance(_pi_rows[0], dict) else {}
            _tw_pi = _args_pi.get("time_window") if isinstance(_args_pi.get("time_window"), dict) else {}
            _shift_end_pi = {}
            if str(_tw_pi.get("end") or "").strip().lower() == "het_ca":
                _start_pi, _end_pi, _end_date_pi = (_row_pi.get("gio_tu") or _row_pi.get("start"),
                                          _row_pi.get("gio_den") or _row_pi.get("end"), _row_pi.get("ngay_den"))
                if _start_pi and _end_pi and _end_date_pi:
                    _shift_end_pi = {"gio_tu": str(_start_pi)[:5], "gio_den": str(_end_pi)[:5], "ngay_den": str(_end_date_pi)[:10]}
            _ke_pi = dict(_dec_pi, filters=dict(_dec_pi["filters"], **({"from": _day_pi, "to": _day_pi}
                                                                         if _day_pi else {}), **_shift_end_pi))
            # KHOAN-NGUON-LECH (A)+(B): the actual run path is intraday -> source "final-scan counting";
            # per-line numbers go into the session's own cache key, so a later turn from another source
            # adds a diff note.
            _source_pi, _diff_pi = None, None
            if _pi_rows:
                _source_pi, _diff_pi = await _production_source_note(
                    session_id, _fc_pi, _day_pi, _SOURCE_FINAL_SCAN, _lines_by_code(_pi_rows), locale)
            _section_pi = {"khung": _khung_tu_ke_hoach(_ke_pi, locale)}
            if _source_pi:
                _section_pi["truoc_chinh"] = [_source_pi]
            if _diff_pi:
                _section_pi["ghi_chu"] = [_diff_pi]
            return JSONResponse(content={
                "user_input": str(user_input).encode("utf-8", "replace").decode("utf-8"),
                "intent": {"intent": _pi_int, "source": "san_luong"},
                # 1B-E32: the decision carries the period the service used (log, replay, next-turn context)
                "decision": _ke_pi,
                "planner_result": {"data": _pi_rows, "count": len(_pi_rows)},
                "missing": _pi_missing,
                "chat_text": _pi_txt,
                "session_id": session_id,
                **({"_phan_tl": _section_pi} if _pi_rows else {}),
            })

        # KHOAN-411C (7.3): MES screen read (slice C). The selector's
        # man_hinh plan runs here, next to the other tool branches:
        # answer_screen_question (role -> plan -> one MES read) and the
        # answer is built from fixed khung_tra_loi sentences only.
        # The branch runs only when the HOI_MAN_HINH flag is on AND the
        # asking user is identified by an email (MES sends userId =
        # email); without an email no role can be checked, so the turn
        # falls through to the pre-411C unsupported path (test_411a E).
        if isinstance(tool_plan, dict) and tool_plan.get("tool") == "man_hinh":
            from app.mes_screens import read_client as _mh_rc
            from app.mes_screens import screen_service as _mh_ss
            _mh_args = tool_plan.get("args") if isinstance(tool_plan.get("args"), dict) else {}
            _mh_span = str(_mh_args.get("screen") or "").strip()
            _mh_email = str(user_id or "").strip()
            if _mh_rc.hoi_man_hinh_enabled() and "@" in _mh_email and _mh_span:
                _fc_mh = _resolve_turn_factory(tool_plan, (saved_ctx or {}).get("factory_code"), factory_code)
                if not _fc_mh or not _is_fc(_fc_mh):
                    ask = _hoi_nha_may(locale)
                    await context_manager.save_message(session_id=session_id, role="assistant", content=ask)
                    return {"session_id": session_id, "chat_text": ask, "planner_result": {"data": [], "count": 0},
                            "needs_factory": True}
                # Only values the validated plan resolved are passed on:
                # the period (from/to/month, reconciled from the question)
                # and object filters (line/model/equipment/process).
                _mh_provided = {k: _mh_args[k] for k in ("from", "to", "month", "line", "model", "equipment", "process")
                                 if _mh_args.get(k) not in (None, "")}
                # The service layer works in MES codes (the catalog is
                # keyed FAC01/DJVN1); the turn factory is a routing key
                # (TMS/DJVN), so it is converted here. api_code is
                # idempotent, so a MES code passes through unchanged.
                from app.planner.factory_registry import api_code as _mh_api_code
                _mh_factory = _mh_api_code(_fc_mh)
                try:
                    # _mh_headers was built once per turn in the
                    # _analyze_impl preamble, from the same declared
                    # asker: no second declaration read here.
                    _mh_kq = await _mh_ss.answer_screen_question(
                        _mh_span, _mh_factory, _mh_email, _mh_provided, _mh_headers)
                except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): declaration errors surface, never swallowed
                    raise
                except MesAuthError as e:
                    return await _tra_loi_mes_auth(e)
                _mh_name = _mh_ss.screen_display_name(None, _mh_factory, _mh_kq.get("screen")) or _mh_span
                _mh_code = str(_mh_kq.get("screen") or _mh_span)
                if _mh_kq.get("kind") == "ready":
                    _mh_rows = [r for r in (_mh_kq.get("rows") or []) if isinstance(r, dict)]
                    _mh_params = _mh_kq.get("params_used") or {}
                    _mh_fields = [str(f) for f in (_mh_kq.get("fields") or [])]
                    _mh_api = str(_mh_kq.get("api") or "")
                    _mh_params_txt = ", ".join("%s=%s" % (k, v) for k, v in _mh_params.items())
                    # VN period for the source note, from the parameters
                    # actually sent (dates as DD/MM/YYYY, month as MM/YYYY).
                    def _mh_dmy(_iso):
                        _p = str(_iso)[:10].split("-")
                        return "%s/%s/%s" % (_p[2], _p[1], _p[0]) if len(_p) == 3 else str(_iso)
                    if _mh_params.get("from") and _mh_params.get("to"):
                        _mh_period = "%s-%s" % (_mh_dmy(_mh_params["from"]), _mh_dmy(_mh_params["to"]))
                    elif _mh_params.get("month"):
                        _mp = str(_mh_params["month"])[:7].split("-")
                        _mh_period = "%s/%s" % (_mp[1], _mp[0]) if len(_mp) == 2 else str(_mh_params["month"])
                    else:
                        _mh_period = ""
                    _mh_txt = ktl.dong_bang_man_hinh(_mh_rows, locale)
                    _mh_cuoi = [ktl.khoi_nguon_man_hinh(_mh_name, _mh_code, _mh_api, _mh_params_txt, _mh_period, locale)]
                    if _mh_fields:
                        _mh_cuoi.append(ktl.cau_man_hinh_ly_do(", ".join(_mh_fields), _mh_name, _mh_params_txt, locale))
                    kiem_so.ghi_nguon(rows=_mh_rows, van_ban=_mh_txt)
                    await context_manager.save_message(session_id=session_id, role="assistant", content=_mh_txt[:4000])
                    _mh_filters = {"factoryCode": _fc_mh}
                    if _mh_params.get("from") and _mh_params.get("to"):
                        _mh_filters.update({"from": str(_mh_params["from"])[:10], "to": str(_mh_params["to"])[:10]})
                    elif _mh_params.get("month"):
                        from datetime import date as _d_mh, timedelta as _td_mh
                        _my, _mm = int(str(_mh_params["month"])[:4]), int(str(_mh_params["month"])[5:7])
                        _first_mh = _d_mh(_my, _mm, 1)
                        _next_mh = _d_mh(_my + 1, 1, 1) if _mm == 12 else _d_mh(_my, _mm + 1, 1)
                        _mh_filters.update({"from": _first_mh.isoformat(), "to": (_next_mh - _td_mh(days=1)).isoformat()})
                    _mh_dec = {"mode": "table" if _mh_rows else "query", "viz": "table" if _mh_rows else None,
                               "target": None, "entity": "mes_screen", "filters": _mh_filters}
                    _mh_khung = _khung_tu_ke_hoach(_mh_dec, locale)
                    return JSONResponse(content={
                        "user_input": str(user_input).encode("utf-8", "replace").decode("utf-8"),
                        "intent": {"intent": "query", "source": "man_hinh"},
                        "decision": _mh_dec,
                        "planner_result": {"data": _mh_rows, "count": len(_mh_rows)},
                        "data_source": {"origins": ["mes_api"], "oldest_fetch": time.time()},
                        "chat_text": _mh_txt,
                        "session_id": session_id,
                        **({"_phan_tl": {"khung": _mh_khung, "cuoi": _mh_cuoi}} if _mh_khung else {"_phan_tl": {"cuoi": _mh_cuoi}}),
                    })
                if _mh_kq.get("kind") == "ask":
                    _mh_reason = str(_mh_kq.get("reason") or "")
                    _mh_missing = [str(m) for m in (_mh_kq.get("missing_names") or [])]
                    _mh_cands = []
                    for _c in list(_mh_kq.get("candidates") or [])[:3]:
                        _c_code = str(_c).split("/")[-1].strip()
                        _c_name = _mh_ss.screen_display_name(None, _mh_factory, _c_code)
                        _mh_cands.append("%s (%s)" % (_c_name, _c_code) if _c_name else _c_code)
                    if _mh_reason == "missing_params":
                        # Suggested value from the clock (never data):
                        # the last 7 days for a period, this month for a month.
                        from app.planner.time_expressions import today_vn as _today_vn_mh
                        from datetime import timedelta as _td_vd
                        _hn_mh = _today_vn_mh()
                        if _mh_missing == ["month"]:
                            _mh_vd = _hn_mh.strftime("%m/%Y")
                        else:
                            _mh_vd = "%s - %s" % ((_hn_mh - _td_vd(days=6)).strftime("%d/%m/%Y"), _hn_mh.strftime("%d/%m/%Y"))
                        _mh_ask = ktl.cau_man_hinh_hoi(_mh_reason, _mh_name, locale, example=_mh_vd, missing=_mh_missing)
                    else:
                        _mh_ask = ktl.cau_man_hinh_hoi(_mh_reason, _mh_name, locale, candidates=_mh_cands, missing=_mh_missing)
                    kiem_so.ghi_nguon(van_ban=_mh_ask)
                    await context_manager.save_message(session_id=session_id, role="assistant", content=_mh_ask)
                    return JSONResponse(content={
                        "user_input": str(user_input).encode("utf-8", "replace").decode("utf-8"),
                        "intent": {"intent": "clarify", "source": "man_hinh"},
                        "decision": {"mode": "clarify", "viz": None, "target": None},
                        "planner_result": {"data": [], "count": 0},
                        "chat_text": _mh_ask,
                        "session_id": session_id,
                        "needs_clarification": True,
                        "missing": _mh_missing or (["screen"] if _mh_reason in ("unknown_screen", "ambiguous_screen") else []),
                    })
                # blocked (no_permission / role_unknown / masked / period /
                # filter / mes_error / ...): one fixed sentence, no numbers.
                _mh_reason = str(_mh_kq.get("reason") or "")
                _mh_detail = ", ".join(str(u) for u in (_mh_kq.get("unapplied") or [])) or str(_mh_kq.get("detail") or "")
                _mh_txt = ktl.cau_man_hinh_chan(_mh_reason, _mh_name, locale, detail=_mh_detail)
                kiem_so.ghi_nguon(van_ban=_mh_txt)
                await context_manager.save_message(session_id=session_id, role="assistant", content=_mh_txt)
                return JSONResponse(content={
                    "user_input": str(user_input).encode("utf-8", "replace").decode("utf-8"),
                    "intent": {"intent": "chat", "source": "man_hinh"},
                    "decision": {"mode": "chat", "viz": None, "target": None, "entity": "mes_screen", "filters": {"factoryCode": _fc_mh}},
                    "planner_result": {"data": [], "count": 0},
                    "chat_text": _mh_txt,
                    "session_id": session_id,
                })

        # KHOAN-MAN-HINH-DUOC-XEM-SUA-V1: list the MES screens the asking user
        # may view. The same branch answers one-screen permission when the
        # ticket names a screen. The role fetch uses the asking user's own
        # token (never a service token); no MES data API is read. Flag off
        # -> fall through to the pre-411C unsupported path, like man_hinh;
        # no email -> the fixed "list could not be retrieved" sentence
        # (rule 2), with no service call at all.
        if isinstance(tool_plan, dict) and tool_plan.get("tool") == "danh_sach_man_hinh":
            from app.mes_screens import read_client as _ds_rc
            from app.mes_screens import screen_service as _ds_ss
            _ds_args = tool_plan.get("args") if isinstance(tool_plan.get("args"), dict) else {}
            _ds_email = str(user_id or "").strip()
            if _ds_rc.hoi_man_hinh_enabled() and "@" not in _ds_email:
                _ds_txt = ktl.cau_man_hinh_duoc_xem_chan("no_user_email", locale)
                kiem_so.ghi_nguon(van_ban=_ds_txt)
                await context_manager.save_message(session_id=session_id, role="assistant", content=_ds_txt)
                return JSONResponse(content={
                    "user_input": str(user_input).encode("utf-8", "replace").decode("utf-8"),
                    "intent": {"intent": "chat", "source": "danh_sach_man_hinh"},
                    "decision": {"mode": "chat", "viz": None, "target": None, "entity": "mes_screen", "filters": {}},
                    "planner_result": {"data": [], "count": 0},
                    "chat_text": _ds_txt,
                    "session_id": session_id,
                })
            if _ds_rc.hoi_man_hinh_enabled() and "@" in _ds_email:
                _fc_ds = _resolve_turn_factory(tool_plan, (saved_ctx or {}).get("factory_code"), factory_code)
                if not _fc_ds or not _is_fc(_fc_ds):
                    ask = _hoi_nha_may(locale)
                    await context_manager.save_message(session_id=session_id, role="assistant", content=ask)
                    return {"session_id": session_id, "chat_text": ask, "planner_result": {"data": [], "count": 0},
                            "needs_factory": True}
                from app.planner.factory_registry import api_code as _ds_api_code
                _ds_factory = _ds_api_code(_fc_ds)
                try:
                    # _mh_headers was built once per turn in the
                    # _analyze_impl preamble, from the same declared
                    # asker: BAI 54 v4 (auth_plan.authorization is the
                    # single builder of an Authorization value; the
                    # service token is None because this path is
                    # per-user). No second declaration read here, so
                    # the turn's only read stays in the preamble, like
                    # the man_hinh branch above.
                    _ds_span = str(_ds_args.get("screen") or "").strip()
                    if _ds_span:
                        _ds_kq = await _ds_ss.check_one_screen(
                            _ds_span, _ds_factory, _ds_email, _mh_headers)
                    else:
                        _ds_kq = await _ds_ss.list_viewable_screens(
                            _ds_factory, _ds_email, _mh_headers)
                except _auth_plan.LOI_KHAI_BAO:
                    raise
                except MesAuthError as e:
                    return await _tra_loi_mes_auth(e)
                if _ds_kq.get("kind") == "ready" and "screens" in _ds_kq:
                    # List answer: grouped Name (CODE) lines from layer C.
                    _ds_rows = [r for r in (_ds_kq.get("screens") or []) if isinstance(r, dict)]
                    _ds_txt = ktl.dong_bang_man_hinh_duoc_xem(_ds_rows, locale)
                    kiem_so.ghi_nguon(van_ban=_ds_txt)
                    await context_manager.save_message(session_id=session_id, role="assistant", content=_ds_txt[:4000])
                    _ds_dec = {"mode": "table", "viz": "table", "target": None, "entity": "mes_screen",
                               "filters": {"factoryCode": _fc_ds}}
                    return JSONResponse(content={
                        "user_input": str(user_input).encode("utf-8", "replace").decode("utf-8"),
                        "intent": {"intent": "query", "source": "danh_sach_man_hinh"},
                        "decision": _ds_dec,
                        "planner_result": {"data": _ds_rows, "count": len(_ds_rows)},
                        "chat_text": _ds_txt,
                        "session_id": session_id,
                    })
                if _ds_kq.get("kind") == "ready":
                    # One-screen answer: yes/no from layer C.
                    _ds_entry = _ds_kq.get("entry") or {}
                    _ds_name = str(_ds_entry.get("name") or "").strip()
                    _ds_code = str(_ds_kq.get("screen") or "").strip()
                    _ds_show = "%s (%s)" % (_ds_name, _ds_code) if _ds_name else _ds_code
                    _ds_txt = ktl.cau_man_hinh_duoc_xem_quyen(_ds_show, bool(_ds_kq.get("allowed")), locale)
                    kiem_so.ghi_nguon(van_ban=_ds_txt)
                    await context_manager.save_message(session_id=session_id, role="assistant", content=_ds_txt)
                    return JSONResponse(content={
                        "user_input": str(user_input).encode("utf-8", "replace").decode("utf-8"),
                        "intent": {"intent": "chat", "source": "danh_sach_man_hinh"},
                        "decision": {"mode": "chat", "viz": None, "target": None, "entity": "mes_screen", "filters": {"factoryCode": _fc_ds}},
                        "planner_result": {"data": [], "count": 0},
                        "chat_text": _ds_txt,
                        "session_id": session_id,
                    })
                if _ds_kq.get("kind") == "empty":
                    _ds_txt = ktl.cau_man_hinh_duoc_xem_rong(locale)
                    kiem_so.ghi_nguon(van_ban=_ds_txt)
                    await context_manager.save_message(session_id=session_id, role="assistant", content=_ds_txt)
                    return JSONResponse(content={
                        "user_input": str(user_input).encode("utf-8", "replace").decode("utf-8"),
                        "intent": {"intent": "chat", "source": "danh_sach_man_hinh"},
                        "decision": {"mode": "chat", "viz": None, "target": None, "entity": "mes_screen", "filters": {"factoryCode": _fc_ds}},
                        "planner_result": {"data": [], "count": 0},
                        "chat_text": _ds_txt,
                        "session_id": session_id,
                    })
                if _ds_kq.get("kind") == "ask":
                    _ds_txt = ktl.cau_man_hinh_duoc_xem_khong_ro(str(_ds_kq.get("screen") or _ds_span or ""), locale)
                    kiem_so.ghi_nguon(van_ban=_ds_txt)
                    await context_manager.save_message(session_id=session_id, role="assistant", content=_ds_txt)
                    return JSONResponse(content={
                        "user_input": str(user_input).encode("utf-8", "replace").decode("utf-8"),
                        "intent": {"intent": "chat", "source": "danh_sach_man_hinh"},
                        "decision": {"mode": "chat", "viz": None, "target": None, "entity": "mes_screen", "filters": {"factoryCode": _fc_ds}},
                        "planner_result": {"data": [], "count": 0},
                        "chat_text": _ds_txt,
                        "session_id": session_id,
                    })
                # blocked (role_unknown / role_error / ...): one fixed sentence, no numbers.
                _ds_txt = ktl.cau_man_hinh_duoc_xem_chan(str(_ds_kq.get("reason") or ""), locale)
                kiem_so.ghi_nguon(van_ban=_ds_txt)
                await context_manager.save_message(session_id=session_id, role="assistant", content=_ds_txt)
                return JSONResponse(content={
                    "user_input": str(user_input).encode("utf-8", "replace").decode("utf-8"),
                    "intent": {"intent": "chat", "source": "danh_sach_man_hinh"},
                    "decision": {"mode": "chat", "viz": None, "target": None, "entity": "mes_screen", "filters": {"factoryCode": _fc_ds}},
                    "planner_result": {"data": [], "count": 0},
                    "chat_text": _ds_txt,
                    "session_id": session_id,
                })

        # B66 (chu SP H73 = c): dem so serial cua mot may trong khung gio, theo ket qua san xuat, 0 LLM. Thieu khung
        # gio / may mo ho / thieu nha may -> hoi lai; so chi do dem_serial_service.dem tinh.
        if isinstance(tool_plan, dict) and tool_plan.get("tool") == "dem_serial":
            from app.adapters import dem_serial_service as _dss

            _fc_ds = _resolve_turn_factory(tool_plan, (saved_ctx or {}).get("factory_code"), factory_code)
            if not _fc_ds or not _is_fc(_fc_ds):
                ask = _hoi_nha_may(locale)
                await context_manager.save_message(session_id=session_id, role="assistant", content=ask)
                return {"session_id": session_id, "chat_text": ask, "planner_result": {"data": [], "count": 0},
                        "needs_factory": True}
            _ds_missing = None
            # E201-1: a follow-up that only supplies a new period for a
            # pending machine ask-back (the previous turn asked 'may' for
            # this same tool) carries no object phrase of its own, so the
            # asked question's phrase is restored from that turn's record
            # into the plan frame (in place: the turn record of THIS turn
            # is built from the same frame). The service then raises its
            # own HoiLai for this turn (nhieu_may: the machine list and
            # missing 'may'), instead of the generic hoi_may raised when
            # the follow-up text alone names no machine.
            # E622 / GS E608: the same restore now covers every asked
            # slot, decided by serial_pending_objects below.
            _kh_ds0 = tool_plan.get("khung") if isinstance(tool_plan.get("khung"), dict) else None
            if isinstance(_kh_ds0, dict) and not (_kh_ds0.get("doi_tuong") or []):
                try:
                    _hist_ds = await context_manager.recent_turns(
                        session_id, user_id, limit=tool_selector.context_turns())
                except _auth_plan.LOI_KHAI_BAO:
                    raise
                except Exception:  # noqa: BLE001 - history unreadable: run the plan as-is
                    _hist_ds = []
                if _hist_ds:
                    from app.planner import turn_record as _tr_ds
                    _rec_ds = _tr_ds.record_of(_hist_ds[-1])
                    # E622 (GS E608): the restore decision is the
                    # serial_pending_objects contract (any asked slot
                    # answered: may, khung_gio or factory), replacing
                    # the hand-written 'may'-only condition here.
                    _restore_pending_serial_objects(_rec_ds, tool_plan, _kh_ds0)
            # E928: grid — this branch runs the dem_serial data tool
            # directly (outside planner.execute), so wire the turn anchor
            # here, after the missing-factory ask-back above and right
            # before the first chay. But not when the turn is about to ask
            # the period back: _needs_period_question (the same gate the
            # main pipeline applies at 6108) decides from the ticket alone,
            # so a missing-period turn pays no configuration read and chay
            # raises its own HoiLai without a fetch. Idempotent per turn.
            # E948: gated on the machine here too (F1b/E939 follow-up): chay
            # asks back hoi_may before any MES fetch when the ticket names
            # no machine cluster, so a missing-machine turn pays no
            # configuration read. needs_machine_question is the service's
            # own gate (dem_serial_service), reading the same ticket frame
            # (khung.doi_tuong) giai_may raises on — one source, no copy
            # of the condition here. The remaining hoi_may raises need the
            # KG / catalogue to decide, so they stay after the grid read.
            # test_e928's DJVN ticket now carries a machine cluster, so its
            # TMS+DJVN case still proves 2 config reads for 2 factories.
            if not _needs_period_question(tool_plan, saved_ctx or {}, text=user_input,
                                          rewritten=effective_input) and not _dss.needs_machine_question(tool_plan):
                await _wire_turn_day_start(request, tool_plan, saved_ctx, factory_code, _mes_user_token)
            # GS E967 (2) / E977B: a hai_ky dem_serial question runs BOTH
            # periods when every element is readable from its own ticket
            # frame. A multi-day element is readable when
            # dem_serial_service.khung_tu_phieu reads it as the one
            # multi-day window of E977 (d1, d2, day start, day start)
            # matching the element's range; an element with an hour in a
            # multi-day period raises HoiLai there and keeps the base
            # ask-back below. A one-day element is readable when doi_moc
            # resolves it to that day, as before: today and future days
            # are served by chay itself (day-so-far / future), not by
            # khung_tu_phieu. An element with no readable frame keeps the
            # base ask-back below, byte as on the root. Each run is the
            # same _dss.chay call a one-period question uses
            # (hai_ky_run_two_outcomes, the single two-run path -- no
            # second two-run loop is written here). A failed run keeps its
            # own text, the sentence that same failure produces when the
            # period is asked alone, and the other run still answers.
            # Both runs failing answers exactly as the first period asked
            # alone. The tail below mirrors the single-run tail.
            _hk_ds = hai_ky_applies(tool_plan)
            _hk_ds_ok = False
            if _hk_ds is not None:
                _els_ds = (tool_plan.get("khung") or {}).get("hai_ky") or []
                _hk_ds_ok = True
                for _r_ds in _hk_ds:
                    _found_ds = False
                    for _el_ds in _els_ds:
                        if not isinstance(_el_ds, dict):
                            continue
                        if _r_ds["from"] != _r_ds["to"]:
                            try:
                                _w_ds = _dss.khung_tu_phieu({"thoi_gian": _el_ds})
                            except Exception:
                                continue
                            if (isinstance(_w_ds, tuple) and len(_w_ds) == 4
                                    and str(_w_ds[0]) == _r_ds["from"]
                                    and str(_w_ds[1]) == _r_ds["to"]):
                                _found_ds = True
                                break
                        else:
                            try:
                                from app.dw import gio_vn as _gv_ds2
                                from app.planner import kieu_thoi_gian as _kt_ds2
                                _m_ds2 = _kt_ds2.doi_moc(_el_ds, _gv_ds2.hom_nay(), _gv_ds2.bay_gio(), "san_xuat")
                            except Exception:
                                continue
                            if isinstance(_m_ds2, dict):
                                _f_ds2 = str(_m_ds2.get("from") or "")[:10]
                                _t_ds2 = str(_m_ds2.get("to") or "")[:10]
                            else:
                                _ts_ds2 = getattr(_m_ds2, "tham_so", {}) or {}
                                _f_ds2 = str(_ts_ds2.get("from") or "")[:10]
                                _t_ds2 = str(_ts_ds2.get("to") or "")[:10]
                            if _f_ds2 == _r_ds["from"] and _t_ds2 == _r_ds["to"]:
                                _found_ds = True
                                break
                    if not _found_ds:
                        _hk_ds_ok = False
                        break
            if _hk_ds is not None and _hk_ds_ok:
                await _wire_turn_day_start(request, hai_ky_single_plan(tool_plan, _hk_ds[0]), saved_ctx, factory_code, _mes_user_token)

                async def _run_one_ds(_single_ds):
                    # The generic single plan carries the period only as a
                    # bare ky_lich {from, to} frame, which _dss.khung_tu_phieu
                    # cannot read (doi_moc answers ky_lich_la for a frame
                    # with no named day/month, so the run would ask the
                    # window back). Give the run the ticket's own element
                    # frame for this period instead -- the ngay_ten frame the
                    # question names the period with, exactly what the run
                    # carries when the period is asked alone. The element is
                    # found by the range its frame resolves to, never by
                    # position, so element order does not matter. Without
                    # a matching element frame the generic plan is used.
                    import copy as _copy_ds
                    _one_ds = _copy_ds.deepcopy(_single_ds)
                    _a_ds = _one_ds.get("args") or {}
                    _from_ds = str(_a_ds.get("from") or "")[:10]
                    _to_ds = str(_a_ds.get("to") or "")[:10]
                    for _el_ds in (tool_plan.get("khung") or {}).get("hai_ky") or []:
                        if not isinstance(_el_ds, dict):
                            continue
                        try:
                            from app.dw import gio_vn as _gv_ds
                            from app.planner import kieu_thoi_gian as _kt_ds
                            _moc_ds = _kt_ds.doi_moc(_el_ds, _gv_ds.hom_nay(), _gv_ds.bay_gio(), "san_xuat")
                        except Exception:
                            continue
                        if isinstance(_moc_ds, dict):
                            _from_el_ds = str(_moc_ds.get("from") or "")[:10]
                            _to_el_ds = str(_moc_ds.get("to") or "")[:10]
                        else:
                            _ts_ds = getattr(_moc_ds, "tham_so", {}) or {}
                            _from_el_ds = str(_ts_ds.get("from") or "")[:10]
                            _to_el_ds = str(_ts_ds.get("to") or "")[:10]
                        if _from_el_ds and _from_el_ds == _from_ds and _to_el_ds == _to_ds:
                            _kh_ds = _one_ds.get("khung")
                            if isinstance(_kh_ds, dict):
                                _kh_ds["thoi_gian"] = _copy_ds.deepcopy(_el_ds)
                            break
                    return await _dss.chay({"filters": {"factoryCode": _fc_ds}, "args": _one_ds.get("args") or {},
                                            "text": user_input, "locale": locale,
                                            **({"khung": _one_ds["khung"]} if isinstance(_one_ds.get("khung"), dict) else {})})

                _out_ds = await hai_ky_run_two_outcomes(tool_plan, _run_one_ds)
                _parts_ds = []
                for _single_ds, _kq_ds2, _exc_ds in (_out_ds or []):
                    if _exc_ds is None:
                        _parts_ds.append({"ok": True, "text": _kq_ds2["chat_text"], "rows": _kq_ds2["rows"],
                                          "intent": "query", "missing": None, "kq": _kq_ds2})
                    elif isinstance(_exc_ds, _dss.HoiLai):
                        _parts_ds.append({"ok": False, "text": hai_ky_failed_run_text(_exc_ds, "dem_serial", locale, _fc_ds, _mes_user_token),
                                          "rows": [], "intent": "clarify", "missing": [_exc_ds.missing] if getattr(_exc_ds, "missing", None) else None, "kq": {}})
                    elif isinstance(_exc_ds, _dss.KhongThay):
                        _parts_ds.append({"ok": False, "text": hai_ky_failed_run_text(_exc_ds, "dem_serial", locale, _fc_ds, _mes_user_token),
                                          "rows": [], "intent": "chat", "missing": None, "kq": {}})
                    elif isinstance(_exc_ds, MesAuthError):
                        # Same sentence as _tra_loi_mes_auth for this run,
                        # without its save (the joined text is saved below).
                        if la_loi_cau_hinh(_exc_ds):
                            _txt_auth = ktl.cau_loi_quyen("cau_hinh", locale, nhan=_endpoint_label(_exc_ds.endpoint, locale))
                        elif bool(_mes_user_token) and la_loi_token(_exc_ds):
                            _txt_auth = ktl.cau("token_het_han", locale)
                        elif bool(_mes_user_token):
                            _txt_auth = ktl.cau_loi_quyen("user", locale, nhan=_endpoint_label(_exc_ds.endpoint, locale))
                        else:
                            _txt_auth = _cau_token_tich_hop(_exc_ds, locale)
                        _parts_ds.append({"ok": False, "text": _txt_auth, "rows": [], "intent": "query", "missing": None, "kq": {}})
                    else:
                        _parts_ds.append({"ok": False, "text": hai_ky_failed_run_text(_exc_ds, "dem_serial", locale, _fc_ds, _mes_user_token),
                                          "rows": [], "intent": "query", "missing": None, "kq": {}})
                    if isinstance(_exc_ds, _dss.HoiLai):
                        if getattr(_exc_ds, "ly_do", None) == "nhieu_may":
                            _cands_ds2 = getattr(_exc_ds, "candidates", None)
                            if _cands_ds2:
                                from app.planner import turn_record as _tr_cands2
                                _tr_cands2.note_candidates(_cands_ds2)
                        if getattr(_exc_ds, "ly_do", None) in ("thieu_khung", "khung_hong", "khung_dao", "khung_nhieu_ngay",
                                                                "khung_qua_nua_dem", "khung_tuong_lai", "hoi_ngay"):
                            try:
                                from app.planner import cho_bo_sung as _cho_bs_ds2
                                await context_manager.update_context(session_id, {"cho_bo_sung": _cho_bs_ds2.ghi(
                                    str(tool_plan.get("tool") or "dem_serial"), user_input, "khung_gio")})
                            except _auth_plan.LOI_KHAI_BAO:
                                raise
                            except Exception as _e_cho2:
                                logger.warning("[ChoBoSung] ghi muc cho loi: %s", type(_e_cho2).__name__)
                if _parts_ds and not any(_p["ok"] for _p in _parts_ds):
                    _ds_txt, _ds_rows, _ds_int, _ds_missing = _parts_ds[0]["text"], [], _parts_ds[0]["intent"], _parts_ds[0]["missing"]
                    _kq_ds = {}
                else:
                    _ds_txt = hai_ky_join_answers([_p["text"] for _p in _parts_ds])
                    _ds_rows = [_r for _p in _parts_ds for _r in _p["rows"]]
                    _ds_int = "query"
                    _ds_missing = next((_p["missing"] for _p in _parts_ds if _p["missing"]), None)
                    _kq_ds = next((_p["kq"] for _p in _parts_ds if _p["ok"]), {})
                    try:
                        from app.planner import turn_record as _tr_ds2
                        _tr_ds2.note_context_updates(hai_ky_context_updates(tool_plan, _hk_ds))
                    except _auth_plan.LOI_KHAI_BAO:
                        raise
                    except Exception as _e_ds_store:  # noqa: BLE001 - recording the pair never breaks the answer
                        logger.warning("[HaiKy] context update failed: %s", type(_e_ds_store).__name__)
                await context_manager.save_message(session_id=session_id, role="assistant", content=_ds_txt[:4000])
                _dec_ds = {"mode": "table" if _ds_rows else _ds_int, "viz": "table" if _ds_rows else None,
                           "target": None, "entity": "serial_count", "filters": {"factoryCode": _fc_ds}}
                _day_ds = str(((_kq_ds or {}).get("ngay") or (_ds_rows[0] if _ds_rows and isinstance(_ds_rows[0], dict) else {}).get("ngay") or ""))[:10]
                _ke_ds = dict(_dec_ds, filters=dict(_dec_ds["filters"], **({"from": _day_ds, "to": _day_ds} if _day_ds else {})))
                return JSONResponse(content={
                    "user_input": str(user_input).encode("utf-8", "replace").decode("utf-8"),
                    "intent": {"intent": _ds_int, "source": "dem_serial"},
                    "decision": _dec_ds,
                    "planner_result": {"data": _ds_rows, "count": len(_ds_rows), **({"truncated_detail": True} if (_kq_ds or {}).get("bi_cat_chi_tiet") else {})},
                    "chat_text": _ds_txt,
                    "session_id": session_id,
                    **({"missing": _ds_missing} if _ds_missing else {}),
                    **({"_phan_tl": {"khung": _khung_tu_ke_hoach(_ke_ds, locale)}} if _ds_rows else {}),
                })
            _kq_ds: dict = {}
            try:
                _kq_ds = await _dss.chay({"filters": {"factoryCode": _fc_ds}, "args": tool_plan.get("args") or {},
                                          "text": user_input, "locale": locale,
                                          **({"khung": tool_plan["khung"]} if isinstance(tool_plan.get("khung"), dict) else {})})  # BAI 54 v4: token = khai bao
                _ds_txt, _ds_rows, _ds_int = _kq_ds["chat_text"], _kq_ds["rows"], "query"
            except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
                raise
            except MesAuthError as e:
                # B62d: dem_serial cung chay ngoai try cua planner.execute (xem truy_vet o tren)
                return await _tra_loi_mes_auth(e)
            except (_dss.HoiLai, _dss.KhongThay) as e:
                _ds_txt, _ds_rows = e.text(locale), []
                _ds_int = "clarify" if isinstance(e, _dss.HoiLai) else "chat"
                # 1B-G1 (B3): the turn record must ask for what was
                # actually asked (time window / machine / factory), not
                # the plan default. HoiLai carries that as .missing; it
                # travels in the response, which _analyze_chinh saves as
                # the turn payload (a second note_plan here would break
                # the single-note scan of test_1b4 S3).
                _ds_missing = [e.missing] if isinstance(e, _dss.HoiLai) and getattr(e, "missing", None) else None
                # KHOAN-CHON-MAY-V1 (A): a nhieu_may ask-back notes its structured candidates
                # into this turn's record, so the next turn's selector window lists them. The
                # note is read by turn_record.build at the single exit save; other HoiLai
                # reasons carry no candidates and note nothing.
                if isinstance(e, _dss.HoiLai) and getattr(e, "ly_do", None) == "nhieu_may":
                    _cands_ds = getattr(e, "candidates", None)
                    if _cands_ds:
                        from app.planner import turn_record as _tr_cands

                        _tr_cands.note_candidates(_cands_ds)
                # MHM P5-CHO (B100) (2) cho tra cau hoi lai dem_serial: ghi muc cho
                # vao ngu canh phien, khoa tool lay tu ke hoach (khong nhanh cung).
                # Chi cac ly do khung gio khong dung duoc (thieu / hong / dao /
                # nhieu ngay / chua toi / tuong lai / hoi ngay); may mo ho va
                # thieu nha may khong phai khung_gio nen khong ghi muc nay.
                if isinstance(e, _dss.HoiLai) and getattr(e, "ly_do", None) in (
                        "thieu_khung", "khung_hong", "khung_dao", "khung_nhieu_ngay",
                        "khung_qua_nua_dem", "khung_tuong_lai", "hoi_ngay"):
                    try:
                        from app.planner import cho_bo_sung as _cho_bs_ds

                        await context_manager.update_context(
                            session_id, {"cho_bo_sung": _cho_bs_ds.ghi(
                                str(tool_plan.get("tool") or "dem_serial"), user_input, "khung_gio")})
                    except _auth_plan.LOI_KHAI_BAO:
                        raise
                    except Exception as _e_cho:
                        logger.warning("[ChoBoSung] ghi muc cho loi: %s", type(_e_cho).__name__)
            await context_manager.save_message(session_id=session_id, role="assistant", content=_ds_txt[:4000])
            _dec_ds = {"mode": "table" if _ds_rows else _ds_int, "viz": "table" if _ds_rows else None,
                       "target": None, "entity": "serial_count", "filters": {"factoryCode": _fc_ds}}
            # B98+B101: ngay da dem (dong ket qua) = ky cua cau tra loi -> khung (lap o lap_payload); decision giu nguyen
            _day_ds = str(((_kq_ds or {}).get("ngay") or (_ds_rows[0] if _ds_rows and isinstance(_ds_rows[0], dict) else {}).get("ngay") or ""))[:10]
            # E900 step 2: same copy as _ke_pi, from the dem_serial row
            # (window end het_ca via time_window or the tier-1 ket_thuc).
            _row_ds = _ds_rows[0] if _ds_rows and isinstance(_ds_rows[0], dict) else {}
            _args_ds = tool_plan.get("args") if isinstance(tool_plan.get("args"), dict) else {}
            _tw_ds = _args_ds.get("time_window") if isinstance(_args_ds.get("time_window"), dict) else {}
            _shift_end_ds = {}
            if str(_tw_ds.get("end") or _args_ds.get("ket_thuc") or "").strip().lower() == "het_ca":
                _start_ds, _end_ds = _row_ds.get("gio_tu"), _row_ds.get("gio_den")
                _end_date_ds = _row_ds.get("ngay_den") or (_kq_ds or {}).get("ngay_den")
                if _start_ds and _end_ds and _end_date_ds:
                    _shift_end_ds = {"gio_tu": str(_start_ds)[:5], "gio_den": str(_end_ds)[:5], "ngay_den": str(_end_date_ds)[:10]}
            _ke_ds = dict(_dec_ds, filters=dict(_dec_ds["filters"], **({"from": _day_ds, "to": _day_ds}
                                                                         if _day_ds else {}), **_shift_end_ds))
            return JSONResponse(content={
                "user_input": str(user_input).encode("utf-8", "replace").decode("utf-8"),
                "intent": {"intent": _ds_int, "source": "dem_serial"},
                "decision": _dec_ds,
                "planner_result": {"data": _ds_rows, "count": len(_ds_rows), **({"truncated_detail": True} if (_kq_ds or {}).get("bi_cat_chi_tiet") else {})}, 
                "chat_text": _ds_txt,
                "session_id": session_id,
                **({"missing": _ds_missing} if _ds_missing else {}),
                **({"_phan_tl": {"khung": _khung_tu_ke_hoach(_ke_ds, locale)}} if _ds_rows else {}),
            })

        if rewrite_meta and rewrite_meta.get("kind") == "question_about_result":
            if _chan_bang_cu_vi_tu_ky(tool_plan, user_input):
                # B69: bang cu la cua ky KHAC -> khong tra loi tu no; xuong planner, cong _needs_period_question
                # ben duoi hoi ky (va kiem token ngay duoi nhu moi lan roi ve planner)
                logger.info("[HoiLai] hoi ve bang cu nhung co tu chi ky khong doc duoc -> hoi ky")
                rewrite_meta = dict(rewrite_meta, kind="data_query")
                _qa_resp = None
            else:
                _qa_resp = await _tra_loi_bang_cu()
            if _qa_resp is not None:
                return _qa_resp
            # QA and chat fallback both failed: fall through to the normal pipeline.
            # B65-4b: tuyen about_result bo qua kiem token o tren (tra loi tu bang cu khong can MES);
            # xuong planner thi can -> kiem o day (B111: khong token -> can dang nhap MES), khong goi MES.
            _kiem_quyen_mes()

        # -----------------------
        # 1.5 Intent (removed): the legacy intent parser is gone (E554);
        # the ticket (tool_plan) is the only understanding call. The
        # semantic resolver reads the raw question from user_input, so
        # the request carries no intent dict and intent stays empty here
        # for the downstream response / logging fields.
        # -----------------------
        intent = {}

        # Merge saved context with current request
        # original_input = loi NGUYEN VAN cua nguoi dung. Resolver dung no de
        # kiem chung nha may: bo viet lai co the bia ten nha may khac.
        planner_request = {"user_input": effective_input, "context": context,
                           "original_input": user_input}
        if tool_plan and tool_plan.get("kind") == "data":
            planner_request["_tool_plan"] = tool_plan
        planner_request = await context_manager.merge_context_with_request(session_id, planner_request)

        # B55a: ho so ca nhan. "chuyen toi" -> ma line ho so; khong nha may nao (request / phien / cau) -> nha may mac
        # dinh cua ho so. Chua khai -> HOI LAI (khong doan, khong goi MES). Ho so KHONG noi quyen: van mesToken nguoi hoi.
        _ho_so = {}
        try:
            _mc_cn = planner_request.get("context") if isinstance(planner_request.get("context"), dict) else {}
            _fc_cn = _mc_cn.get("factoryCode") or _mc_cn.get("factory") or ((await context_manager.get_context(session_id)) or {}).get("factory_code")
            _ho_so = await _cn.ap_dung(user_input, user_id, _resolve_turn_factory(tool_plan), _fc_cn, locale)
        except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
            raise
        except Exception as _e:
            logger.warning("[CaNhan] khong ap duoc ho so: %s", type(_e).__name__)
            _ho_so = {}
        if _ho_so.get("hoi_lai"):
            logger.info("[HoiLai] ho so ca nhan thieu %s", _ho_so.get("truong"))
            kiem_so.ghi_nguon(van_ban=_ho_so.get("hoi_lai"))  # B65-2: cau hoi lai co dinh do ma dung
            await context_manager.save_message(session_id=session_id, role="assistant", content=_ho_so["hoi_lai"])
            return JSONResponse(content={
                "user_input": user_input,
                "intent": {"intent": "clarify", "source": "ca_nhan"},
                "decision": {"mode": "clarify", "viz": None, "target": None},
                "planner_result": {"data": [], "count": 0},
                "missing": _clarify_missing(field=_ho_so.get("truong")),
                "needs_profile": True,
                "profile_field": _ho_so.get("truong"),
                "chat_text": _ho_so["hoi_lai"],
                "session_id": session_id,
            })
        if _ho_so.get("factory"):
            planner_request["context"] = dict(planner_request.get("context") or {}, factoryCode=_ho_so["factory"])
            # Ticket plan: args.factory was session-filled when the ticket named none; align it with the profile.
            if (isinstance(tool_plan, dict) and isinstance(tool_plan.get("args"), dict)
                    and not _resolve_turn_factory(tool_plan)):
                tool_plan["args"]["factory"] = _ho_so["factory"]
        if _ho_so.get("ghi_chu"):
            from app.adapters import data_notes as _dn_cn

            for _g_cn in _ho_so["ghi_chu"]:
                _dn_cn.mark_note(*_g_cn)

        # -----------------------
        # 1.9️⃣ Factory guard
        # -----------------------
        # Never answer a data question without knowing WHICH factory: falling back
        # to EXTERNAL_API_BASE_URL silently served Cloud/Test data — ask instead.
        if isinstance(tool_plan, dict) and tool_plan.get("kind") == "data":
            merged_ctx = planner_request.get("context") or {}  # E138-R2 v3: session, then profile/UI (merged), then factory in question.
            _fc_phieu = (tool_plan.get("args") or {}).get("factory") if isinstance(tool_plan, dict) and _resolve_turn_factory(tool_plan) else None  # E138-R5C V5: only a span-trusted ticket factory; untrusted args.factory must ask
            resolved_fc = _resolve_turn_factory(
                tool_plan, ((await context_manager.get_context(session_id)) or {}).get("factory_code"),
                merged_ctx.get("factoryCode"), merged_ctx.get("factory")) or _fc_phieu or (_first_factory_code(effective_input) if not isinstance(tool_plan, dict) else None)
            if not resolved_fc:
                ask = _hoi_nha_may(locale)
                await context_manager.save_message(session_id=session_id, role="assistant", content=ask)
                return {
                    "session_id": session_id, "chat_text": ask,
                    "planner_result": {"data": [], "count": 0},
                    "needs_factory": True,
                }
        _fc_args = _resolve_turn_factory(tool_plan)  # E138-R2 (B11): planner fills params.factoryCode from context only
        if _fc_args:
            planner_request["context"] = dict(planner_request.get("context") or {}, factoryCode=_fc_args)  # E150: merged_ctx exists only on the guard branch

        # B65-7 turn 2 (1860/1861): machine code/name -> CHECK in the warehouse catalogue of the turn factory (E138-R2: args.factory, never raw text); ambiguous / off -> ask back, error -> old path.
        _ma_go_kq = None
        _unchecked_filters: list = []
        _unchecked_note = ""
        try:
            _mc_mg = planner_request.get("context") if isinstance(planner_request.get("context"), dict) else {}
            _fc_mg = _resolve_turn_factory(tool_plan, (saved_ctx or {}).get("factory_code"), _mc_mg.get("factoryCode"), _mc_mg.get("factory"))
            _r_mg = await _kiem_ma_go(user_input, _fc_mg, tool_plan, context.get("ten_goi"), locale)
        except _auth_plan.LOI_KHAI_BAO:
            raise  # BAI 54 v5: chua khai / tron / token hong khong phai "kiem ma hong" -> noi len
        except Exception as _e:  # noqa: BLE001 — kiem ma hong khong lam vo cau hoi
            logger.warning("[MaGo] khong kiem duoc ma go: %s", type(_e).__name__)
            _r_mg = {}
        _ma_go_kq = _r_mg.get("kq")
        if _r_mg.get("nhieu_line"):
            planner_request["_nhieu_line"] = dict(_r_mg["nhieu_line"])
        if _r_mg.get("ma_go"):
            planner_request["_ma_go"] = dict(_r_mg["ma_go"])
            logger.info("[MaGo] %s", _r_mg["ma_go"])
        # GS E249 (3): unchecked filters of this turn (typed value + filter key +
        # cleaned display value); the answer phase verifies them against the rows.
        _mg_sources = _r_mg.get("ma_go_nguon") if isinstance(_r_mg.get("ma_go_nguon"), dict) else {}
        for _code_u, _source_u in _mg_sources.items():
            _key_u = _r_mg["ma_go"].get(_code_u) if isinstance(_r_mg.get("ma_go"), dict) else None
            if _source_u == "unchecked" and _key_u:
                _unchecked_filters.append({"code": str(_code_u), "filter_key": str(_key_u),
                                           "typed": ktl._sach_ten(_code_u)})
        if _r_mg.get("khung_51"):
            planner_request["_khung_51"] = _r_mg["khung_51"]
        if _r_mg.get("hoi"):
            _nguon_mg, _cau_mg, _opts_mg = _r_mg["hoi"]
            logger.info("[HoiLai] %s: %s", _nguon_mg, str(user_input)[:120])
            kiem_so.ghi_nguon(van_ban=_cau_mg)  # ma / ten may doc tu danh muc kho, khong qua LLM
            await _persist_exchange(_cau_mg)
            _tp_mg = (tool_plan.get("args") or {}) if isinstance(tool_plan, dict) else {}
            _chua_ht = _nguon_mg == "may_chua_ho_tro"
            _dec_mg = {"mode": "abstain" if _chua_ht else "clarify", "viz": None, "target": None,
                       "filters": _bo_loc_quyet_dinh(_fc_mg, _tp_mg.get("from"), _tp_mg.get("to"))}
            if isinstance(tool_plan, dict) and tool_plan.get("kind") == "data" and tool_plan.get("entity"):
                _dec_mg["entity"] = tool_plan["entity"]
            _body_mg = {
                "user_input": str(user_input).encode("utf-8", "replace").decode("utf-8"),
                "intent": {"intent": "chat" if _chua_ht else "clarify", "source": _nguon_mg},
                "decision": _dec_mg,
                "planner_result": {"data": [], "count": 0},
                "missing": _clarify_missing(_nguon_mg),
                "chat_text": _cau_mg,
                "session_id": session_id,
            }
            if _chua_ht:
                _body_mg["abstain"] = {"reason": _nguon_mg}
            if _opts_mg:
                _body_mg["needs_name"] = True
                _body_mg["name_options"] = _opts_mg
            return JSONResponse(content=_body_mg)

        # B07b: ten goi chu SP da duyet ("main box", "line rotor a") -> ma. Ten tro nhieu ma -> HOI LAI, khong doan.
        # Doc tren loi NGUYEN VAN: bo viet lai cau co the lam mat / doi ten. FE bam nut -> gui lai cung cau kem
        # context.ten_goi = DANH SACH ma da chon (noi them moi lan bam; chuoi don cua FE cu van nhan).
        try:
            from app.planner import ten_goi_map as _tgm

            # E138-R2: turn factory = args.factory; raw text is not read (a token matching another factory name in the
            # object phrase must not change scope). The session factory is already in the merged context (test_ten_goi_map).
            _mc = planner_request.get("context") or {}
            _fc_tg = _resolve_turn_factory(tool_plan, (saved_ctx or {}).get("factory_code"), _mc.get("factoryCode"), _mc.get("factory"))
            _tg = _tgm.tim_ten_goi(user_input, _fc_tg, chon=context.get("ten_goi")) if _fc_tg else None
        except Exception as _e:
            logger.warning("[TenGoi] khong tra duoc ten goi: %s", _e)
            _tg = None
        if _tg and _tg.get("mo_ho") or (_tg and isinstance(_tg.get("sai_loai"), dict)):
            if _tg.get("mo_ho"):
                _opts = _tg["mo_ho"]
                _ten = _opts[0].get("ten_goi") or ""
                ask_n = ktl.cau("ten_goi_mo_ho", locale, ten=_ten, n=len(_opts))
                ask_n += _tgm.rut_gon_dong(["• **%s** (%s)" % (_tgm.nhan_lua_chon(o), _tgm.nhan_loai(o.get("loai"), locale)) for o in _opts], locale)
                logger.info("[HoiLai] ten goi mo ho '%s': %s", _ten, [o.get("ma") for o in _opts])
            else:
                # B65-7 L4 reviewer: "model front flange" — loai nguoi dung noi khong co ten nay; khong loc im lang
                from app.planner.factory_registry import display_name as _ten_nm_sl
                _sl = _tg["sai_loai"]
                _opts = list(_sl.get("lua_chon") or [])
                ask_n = _tgm.cau_hoi_sai_loai(_sl, _ten_nm_sl(str(_fc_tg)), locale)
                logger.info("[HoiLai] ten goi sai loai '%s' (%s): %s", _sl.get("ten_goi"), _sl.get("loai"),
                            [o.get("ma") for o in _opts])
            kiem_so.ghi_nguon(van_ban=ask_n)  # B65-2: so lua chon + ma do ma dem / doc tu ban do ten goi
            await _persist_exchange(ask_n)
            # B53b1 (H05.1): hoi lai van phai mang nha may / ky da biet — truoc day decision rong -> eval nhan None
            _tp_args = (tool_plan.get("args") or {}) if isinstance(tool_plan, dict) else {}
            _dec_tg = {"mode": "clarify", "viz": None, "target": None,
                       "filters": _bo_loc_quyet_dinh(_fc_tg, _tp_args.get("from"), _tp_args.get("to"))}
            if isinstance(tool_plan, dict) and tool_plan.get("kind") == "data" and tool_plan.get("entity"):
                _dec_tg["entity"] = tool_plan["entity"]
            return JSONResponse(content={
                "user_input": user_input,
                "intent": {"intent": "clarify", "source": "ten_goi"},
                "decision": _dec_tg,
                "planner_result": {"data": [], "count": 0},
                "missing": _clarify_missing("ten_goi"),
                "needs_name": bool(_opts),   # khong co ung vien (sai_loai rong) -> chi la cau bao, khong nut
                "name_options": [{"value": o["ma"], "label": _tgm.nhan_lua_chon(o), "group": o.get("loai")}
                                 for o in _opts],
                "chat_text": ask_n,
                "session_id": session_id,
            })
        for _k_bo, _v_bo in (_r_mg.get("bo_ten_goi") or {}).items():
            if _tg and (_tg.get("filters") or {}).get(_k_bo) == _v_bo:
                _tg["filters"].pop(_k_bo)   # B65-7 luot 4: nguoi dung chon may, khong phai ten goi trung ten
        if _tg and _tg.get("filters"):
            planner_request["_ten_goi"] = dict(_tg["filters"])
            logger.info("[TenGoi] %s", _tg["filters"])
        if _tg is not None:
            # Khoa bo vi cau neu >= 2 ma: planner._merge_ten_goi go ca khoa resolver tu dat va ghi chu theo bo loc
            # CUOI CUNG (pham vi that). Luon dat (ke ca rong) de planner khong phai tinh lai.
            planner_request["_ten_goi_bo"] = dict(_tg.get("bo") or {})
        if _tg and _tg.get("cau_dai"):
            from app.adapters import data_notes as _dn_tg

            _dn_tg.mark_note(*_tgm.GHI_CHU_CAU_DAI)
        if _tg and _tg.get("ghi_chu"):
            logger.info("[TenGoi] ghi chu: %s", [g[0] for g in _tg["ghi_chu"]])
        # B55a: ma ho so vao CUNG kenh ten goi, setdefault: ten goi / ma go thang trong cau van thang ho so.
        # _ca_nhan danh dau khoa den tu ho so -> planner thay gia tri LLM tu dat ("line" = "toi") bang ma ho so.
        if _ho_so.get("loc"):
            _cn.gop_vao_ten_goi(planner_request, _ho_so["loc"])
            logger.info("[CaNhan] loc theo ho so: %s", _ho_so["loc"])

        # B65-8 L2: ky hoan toan o tuong lai -> noi ro "chua toi" (cau co dinh), khong goi MES roi ra 0 gia.
        # Cau tro chuyen / hoi ve ket qua cu khong chan.
        _tl = None
        if not (isinstance(tool_plan, dict) and tool_plan.get("kind") in ("chat", "about_result")):
            # E928: the hint below closes at this turn's production-day
            # start, so wire the anchor first — but only when the hint will
            # really close today (future_start says so); a missing-period
            # turn never reaches this read.
            from app.planner.future_period import future_start as _future_start_tl

            _fs_tl = _future_start_tl(tool_plan, str(gio_vn.hom_nay())[:10])
            if _fs_tl and _fs_tl[1] == str(gio_vn.hom_nay())[:10]:
                await _wire_turn_day_start(request, tool_plan, saved_ctx, factory_code, _mes_user_token)
            _tl = _cau_ky_tuong_lai(locale=locale, tool_plan=tool_plan, text=user_input)
        if _tl:
            logger.info("[HoiLai] ky tuong lai: %s", str(user_input)[:120])
            kiem_so.ghi_nguon(van_ban=_tl)  # cau co dinh, ngay do time_expressions tinh, khong qua LLM
            await _persist_exchange(_tl)
            return JSONResponse(content={
                "user_input": user_input,
                "intent": {"intent": "clarify", "source": "period_future"},
                "decision": {"mode": "clarify", "viz": None, "target": None},
                "planner_result": {"data": [], "count": 0},
                "missing": _clarify_missing("period_future"),
                "chat_text": _tl,
                "session_id": session_id,
            })

        # Thieu moc thoi gian -> HOI LAI thay vi tu lay thang hien tai.
        time_result = tool_plan.get("time_result") if isinstance(tool_plan, dict) else None
        # GS E940 C2 V2: a valid plan['hai_ky'] pair (two non-contiguous
        # periods, V1) does NOT ask back here. The plan is turned into
        # the single-period plan of its first element so the checks
        # between here and the execution site see a one-period plan; at
        # the generic execution site below, hai_ky_run_two_outcomes (the
        # single two-run path) runs BOTH elements and the two answers
        # are joined there through the per-run parts channel.
        # _hk_ranges stays None for every other plan, so the ask-back
        # below is byte for byte as on the root.
        _hk_ranges = hai_ky_applies(tool_plan) if isinstance(tool_plan, dict) else None
        _hk_plan_goc = None
        if _hk_ranges is not None:
            import copy as _copy_hk_gate
            _hk_plan_goc = _copy_hk_gate.deepcopy(tool_plan)
            _single_hk = hai_ky_single_plan(tool_plan, _hk_ranges[0])
            tool_plan.clear()
            tool_plan.update(_single_hk)
            if isinstance(planner_request, dict):
                planner_request["_tool_plan"] = tool_plan
            time_result = tool_plan.get("time_result")
        if _hk_ranges is None and _needs_period_question(tool_plan, saved_ctx or {}, time_result=time_result, text=user_input, rewritten=effective_input):
            ask_p = _hoi_ky(locale, time_result=time_result)
            logger.info("[HoiLai] cau hoi thieu moc thoi gian: %s", str(user_input)[:120])
            await _persist_exchange(ask_p)
            return JSONResponse(content={
                "user_input": user_input,
                "intent": {"intent": "clarify", "source": "period"},
                "decision": {"mode": "clarify", "viz": None, "target": None},
                "planner_result": {"data": [], "count": 0},
                "missing": _clarify_missing("period"),
                "needs_period": True,
                "chat_text": ask_p,
                "session_id": session_id,
            })

        # B11b2: hoi sau thieu line (cau khong neu, ngu canh loc 0 hoac >= 2 line) -> HOI LAI, khong chon ho.
        # Ten goi da duyet ("line rotor a" -> RA01) bu vao truoc khi hoi.
        if isinstance(tool_plan, dict) and tool_plan.get("tool") == "hoi_sau":
            _hs_args = tool_plan.setdefault("args", {})
            _tg_line = ((planner_request.get("_ten_goi") or {}).get("lineCode")
                        if isinstance(planner_request.get("_ten_goi"), dict) else None)
            if not _hs_args.get("line") and isinstance(_tg_line, str) and _tg_line.strip():
                _hs_args["line"] = _tg_line.strip().upper()
            if not _hs_args.get("line"):
                _opts_l = [str(x) for x in (tool_plan.get("line_options") or [])]
                ask_l = ktl.cau("hoi_sau_thieu_line", locale)
                if _opts_l:
                    ask_l += "\n• " + "\n• ".join("**%s**" % x for x in _opts_l)
                logger.info("[HoiLai] hoi sau thieu line: %s", str(user_input)[:120])
                await context_manager.save_message(session_id=session_id, role="assistant", content=ask_l)
                return JSONResponse(content={
                    # surrogate le trong cau (vd "line FC\ud800") lam JSONResponse vo -> 500; thay bang "?"
                    "user_input": str(user_input).encode("utf-8", "replace").decode("utf-8"),
                    "intent": {"intent": "clarify", "source": "hoi_sau_line"},
                    "decision": {"mode": "clarify", "viz": None, "target": None},
                    "planner_result": {"data": [], "count": 0},
                    "missing": _clarify_missing("hoi_sau_line"),
                    "chat_text": ask_l,
                    "session_id": session_id,
                })


        # -----------------------
        # 2️⃣ Planner / Orchestrator
        # -----------------------
        # Use Planner orchestration: semantic -> decision -> data -> response
        async def _execute_tra_kho_chon_lai(req):
            """B10s2b2b: tra_kho bao ky mo (ky_mo / sql_vuot_ky) khi co bat -> chon lai cong cu MOT lan voi tra_kho an;
            ra cong cu API thi chay lai planner (so MES API ca ky + ghi chu). Khong chon duoc / lan 2 van ve duong cu /
            loi la -> nem lai TraKhoVeDuongCu lan 1 (except ben duoi tra loi bang cu + ghi chu). Khong co lan 3.
            Loi MES co kieu (mat ket noi, quyen, thieu nha may...) cua lan 2 di qua cac except ben duoi nhu lan 1:
            noi dung su co that thay vi ghi chu ky mo."""
            # E928: the grid — wire the turn anchor now, right before the
            # first MES data tool runs. Every ask-back / clarify / auth
            # gate above has already passed, so this read is only paid by
            # a turn that really runs data. Idempotent within the turn.
            # E939: except a wh turn whose scope type is missing — the
            # service asks it back before any MES fetch, so skip the read
            # and let planner.execute raise the same CauLoi. The gate
            # reads the effective plan (req._tool_plan, as planner sees
            # it), not the closure plan.
            _plan_gate = req.get("_tool_plan") if isinstance(req, dict) and isinstance(req.get("_tool_plan"), dict) else tool_plan
            if not _wh_gate_missing_type(_plan_gate):
                await _wire_turn_day_start(request, tool_plan, saved_ctx, factory_code, _mes_user_token)
            try:
                return await planner.execute(req)
            except TraKhoVeDuongCu as e1:
                from app.planner import tool_selector as _ts_tk

                if e1.ly_do not in ("ky_mo", "sql_vuot_ky") or not _ts_tk.tra_kho_chat_bat():
                    raise
                _tok_tk = _ts_tk.an_tra_kho(True)
                try:
                    try:
                        _plan_tk = await _ts_tk.select(user_input, saved_ctx or {}, locale)
                    except Exception as _e:  # noqa: BLE001 — chon lai hong = khong chac -> duong cu
                        logger.info("[TraKho] chon lai loi %s -> duong cu", type(_e).__name__)
                        raise e1
                    _ten_tk = str((_plan_tk or {}).get("tool") or "").strip().lower() \
                        if isinstance(_plan_tk, dict) else ""
                    # hoi_sau / truy_vet cung doc kho -> khong phai cong cu API; tool_by_name kiem lai (dang an tra_kho)
                    if not isinstance(_plan_tk, dict) or _plan_tk.get("kind") != "data" or not _ten_tk \
                            or _ten_tk in (_ts_tk.TRA_KHO_TOOL, "hoi_sau", "truy_vet", "dem_serial") \
                            or _ts_tk.tool_by_name(_ten_tk) is None:
                        logger.info("[TraKho] chon lai khong ra cong cu API (%s) -> duong cu",
                                    (_plan_tk or {}).get("tool") or (_plan_tk or {}).get("kind")
                                    if isinstance(_plan_tk, dict) else None)
                        raise e1
                    logger.info("[TraKho] chon lai API: %s", _ten_tk)
                    req["_tool_plan"] = _plan_tk
                    try:
                        _kq_tk = await planner.execute(req)
                    except TraKhoVeDuongCu:
                        logger.info("[TraKho] lan 2 van ve duong cu -> ghi chu, khong lap")
                        raise e1
                    except (httpx.TransportError, httpx.HTTPStatusError, HoiSauVeDuongCu, HoiSauTraLoi, TraKhoTraLoi,
                            ThieuNhaMay, MesAuthError, MesChuaCoApi):  # B93b: MES 404/5xx o lan 2 -> cau B93, khong duong cu
                        raise
                    except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
                        raise
                    except Exception as _e:  # noqa: BLE001 — loi la o lan 2 -> duong cu + ghi chu, khong 500
                        logger.warning("[TraKho] lan 2 loi %s -> duong cu", type(_e).__name__)
                        raise e1
                finally:
                    _ts_tk.bo_an_tra_kho(_tok_tk)
                from app.adapters import data_notes as _dn_tk
                _dn_tk.ghi_cau("tk_ky_mo_ghi")
                return _kq_tk

        # B102b-loi (a, S2 11:29): loi KHAI BAO nguoi hoi (auth_plan.LOI_KHAI_BAO) bay ra khoi planner -> luot khong
        # thuoc ve nguoi hoi hop le: KHONG luu ngu canh, KHONG ghi chu phien (ke ca khi ke hoach da chot). Doc loi dang
        # bay (sys.exc_info) ngay trong _luu_ngu_canh_luot (diem luu duy nhat). Khong lan chuoi __cause__: luat R4
        # (test_bai54_v5 / quet_dong) buoc moi except rong re-raise LOI_KHAI_BAO truoc, loi khong bi boc.
        async def _luu_ngu_canh_luot(sid, uid, ke_hoach):
            """B102b: DIEM DUY NHAT luu ngu canh phien cua luot. ke_hoach = planner.ke_hoach_luot (None = chua chot:
            loi truoc buoc quyet dinh / cau khong qua planner -> khong ghi gi). Thu tu: chu phien (B68, truoc moi du
            lieu Redis cua sid) -> extract_and_save_context (dau "chua co so" roi ngu canh). Hong chi log: luu ngu
            canh la phan them, khong che ket qua / loi that cua luot."""
            if not ke_hoach:
                return
            import sys as _sys_kb
            _kb = _sys_kb.exc_info()[1]  # goi tu finally: loi dang bay ra khoi planner (None = luot ket thuc binh thuong)
            if isinstance(_kb, _auth_plan.LOI_KHAI_BAO):
                logger.info("[B102b] loi khai bao nguoi hoi (%s) -> khong luu ngu canh luot", type(_kb).__name__)
                from app.planner import turn_record as _tr_kb
                _tr_kb.note_declaration_error()
                return
            # 1B.4: only NOTE the settled plan; the single save is in _analyze_chinh (turn_record.save)
            from app.planner import turn_record as _tr_nc
            _tr_nc.note_session(sid, uid)
            _tr_nc.note_planner_plan(*ke_hoach)

        _cho_ke_hoach = _planner_mod.mo_ke_hoach_luot()
        # B102b: MOT diem luu ngu canh luot, o day, bat ke luot ket thuc the nao (thanh cong, rong, MES loi moi loai,
        # tu choi co dinh, loi la thoat khoi planner). Ke hoach da chot thi ngu canh da hieu (nha may, ky, chu de) phai
        # song sang luot sau; luot khong ghi bang moi thi dau "chua co so" o lai (set_last_result xoa dau khi co bang
        # moi). finally chay SAU khi nhanh tra loi tinh xong ket qua: nhanh "ve duong cu" van doc bang vua xem nhu cu.
        try:
            try:
                # MUSE-35-G2: multi-metric execution (design section 6). One execution block: when the frame
                # flag is on and this turn has a valid frame, plan_metrics decides the runs. One run without
                # unsupported items keeps the old single-metric call; two or more runs each reuse that same
                # single-metric call with the same period and filters, in run order. Bong mode only logs.
                _multi_parts_mm = None
                _mm_frame = None
                _mm_mode = "tat"
                try:
                    from app.planner import tool_selector as _ts_mm

                    _mm_frame = _ts_mm.khung_luot()
                    _mm_mode = _ts_mm.che_do_khung()
                except Exception:
                    _mm_frame = None
                    _mm_mode = "tat"
                _mm_is_data = isinstance(tool_plan, dict) and tool_plan.get("kind") == "data"
                # KHOAN-E971: a valid hai_ky plan never enters either
                # multi-metric branch here (che_do_khung always says
                # 'bat' on the real frame, so the block below would run
                # only the first period). It falls through to the else
                # below, whose hai_ky branch runs both periods through
                # hai_ky_run_two_outcomes. Non-hai_ky plans are
                # unaffected: _hk_ranges is None for them, so both
                # conditions below read exactly as on the root.
                if _hk_ranges is None and _mm_mode == "bong" and isinstance(_mm_frame, dict) and _mm_is_data:
                    try:
                        from app.planner.domain_registry import get_registry as _greg_bong
                        from app.planner.multi_metric import plan_metrics as _plan_bong

                        from app.planner.query_builder import QueryBuilder as _qb_bong
                        _runnable_bong = {str(t.get("entity")).strip() for t in _qb_bong()._mau() if isinstance(t, dict) and str(t.get("entity") or "").strip()}
                        _plan_bong_result = _plan_bong(_mm_frame, getattr(_greg_bong(), "_doc", None) or {}, _ts_mm.tools(), prior_frame=None, runnable_entities=_runnable_bong, chosen_tool=(tool_plan.get("tool") if isinstance(tool_plan, dict) else None))
                        logger.info("[MultiMetric] bong plan runs=%s unsupported=%s clarify=%s", _plan_bong_result.get("runs"), _plan_bong_result.get("unsupported"), _plan_bong_result.get("clarify"))
                    except Exception as _e_bong:
                        logger.warning("[MultiMetric] bong plan failed: %s", type(_e_bong).__name__)
                    planner_response = await _execute_tra_kho_chon_lai(planner_request)
                elif _hk_ranges is None and _mm_mode == "bat" and isinstance(_mm_frame, dict) and _mm_is_data:
                    from app.columns import nhan as _nhan_mm
                    from app.adapters.data_notes import ghi_cau as _ghi_cau_mm
                    import copy as _copy_mm

                    _mm_saved = saved_ctx if isinstance(saved_ctx, dict) else {}
                    _mm_prior = multi_metric_prior_frame(_mm_saved)
                    _mm_tg = _mm_frame.get("thoi_gian") if isinstance(_mm_frame, dict) else None
                    _mm_has_period = isinstance(_mm_tg, dict) and isinstance(_mm_tg.get("kieu"), str) and bool(_mm_tg["kieu"].strip()) and _mm_tg["kieu"].strip() != "khong_co"
                    _mm_inherited = None
                    if not _mm_has_period and _mm_saved.get("last_time_from") and _mm_saved.get("last_time_to"):
                        _mm_inherited = (str(_mm_saved["last_time_from"])[:10], str(_mm_saved["last_time_to"])[:10])
                    _mm_plan = None
                    # 1B: the selector already resolved the period of this plan (args from/to, e.g. from
                    # cum_ky_nguyen_van when the LLM put thoi_gian in the wrong place); the frame must not ask again.
                    _mm_args = tool_plan.get("args") if isinstance(tool_plan.get("args"), dict) else {}
                    if not _mm_has_period and _mm_args.get("from") and _mm_args.get("to"):
                        _mm_frame = dict(_mm_frame, thoi_gian={"kieu": "ky_lich", "from": str(_mm_args["from"]), "to": str(_mm_args["to"])})
                        _mm_has_period = True
                        _mm_inherited = None
                    try:
                        from app.planner.domain_registry import get_registry as _greg_mm
                        from app.planner.multi_metric import plan_metrics as _plan_metrics_mm

                        from app.planner.query_builder import QueryBuilder as _qb_mm
                        _runnable_mm = {str(t.get("entity")).strip() for t in _qb_mm()._mau() if isinstance(t, dict) and str(t.get("entity") or "").strip()}
                        _mm_plan = _plan_metrics_mm(_mm_frame, getattr(_greg_mm(), "_doc", None) or {}, _ts_mm.tools(), prior_frame=_mm_prior, runnable_entities=_runnable_mm, chosen_tool=(tool_plan.get("tool") if isinstance(tool_plan, dict) else None))
                    except Exception as _e_mm:
                        logger.warning("[MultiMetric] plan failed %s -> single-metric path", type(_e_mm).__name__)
                        _mm_plan = None
                    if _mm_plan is None:
                        planner_response = await _execute_tra_kho_chon_lai(planner_request)
                    elif _mm_plan.get("clarify"):
                        _mm_clarify = str(_mm_plan["clarify"])
                        _mm_key = {"no_period": "multi_clarify_no_period", "mixed_periods": "multi_clarify_mixed_periods", "too_many_metrics": "multi_clarify_too_many_metrics"}.get(_mm_clarify, "multi_clarify_no_period")
                        return JSONResponse(content={"user_input": user_input, "intent": {"intent": "clarify", "source": "multi_metric"}, "decision": {"mode": "clarify", "viz": None, "target": None}, "planner_result": {"data": [], "count": 0}, "needs_period": _mm_clarify == "no_period", "missing": _clarify_missing("period") if _mm_clarify in ("no_period", "mixed_periods") else None, "chat_text": ktl.cau(_mm_key, locale), "session_id": session_id})
                    else:
                        _mm_runs = _mm_plan.get("runs") or []
                        _mm_unsup = _mm_plan.get("unsupported") or []
                        def _mm_unsup_names(_lg):
                            _items = []
                            for _u in _mm_unsup:
                                _name = str(_u.get("name") or "")
                                _reason = str(_u.get("reason") or "")
                                if _reason == "not_recognized":
                                    _items.append("%s (%s)" % (_name, ktl.cau("multi_reason_not_recognized", _lg)))
                                else:
                                    _items.append("%s (%s)" % (_nhan_mm(_name, _lg), ktl.cau("multi_reason_" + _reason, _lg)))
                            return ", ".join(_items)

                        _mm_unsup_line = ktl.cau("multi_unsupported", locale, names=_mm_unsup_names(locale)) if _mm_unsup else ""
                        # MUSE-51-G3: consume the frame plan from _kiem_ma_go.
                        # Blocked metrics lose their runs (other runs still
                        # execute); denied factories never execute. Notes for
                        # blocked / denied / per-factory titles ride the
                        # data-notes channel into the answer, like the
                        # multi-metric unsupported line above.
                        _f51_mm = planner_request.get("_khung_51") if isinstance(planner_request, dict) else None
                        _f51_mm = _f51_mm if isinstance(_f51_mm, dict) else {}
                        _f51_blocked_mm = _f51_mm.get("blocked") or []
                        _f51_denied_mm = _f51_mm.get("denied") or []
                        _f51_factories_mm = _f51_mm.get("factories") or []
                        if _f51_blocked_mm:
                            _blocked_metrics_mm = {str(b.get("metric")) for b in _f51_blocked_mm if isinstance(b, dict)}
                            _mm_runs = [r for r in _mm_runs if str(r.get("metric")) not in _blocked_metrics_mm]

                        # MUSE-51-G5: factories asked for that added no rows to the
                        # cross-factory total, as (factory, reason) with reason
                        # "error" or "empty"; filled after the per-factory runs.
                        _f51_missing_mm = []

                        def _f51_note_lines_mm(_lg):
                            from app.planner.factory_registry import user_facing_factories as _display_factories_f51

                            _lines = []
                            if len(_f51_factories_mm) > 1:
                                _lines += [ktl.cau("frame_51_factory_title", _lg, factory=_display_factories_f51([f])[0]) for f in _f51_factories_mm]
                            if _f51_blocked_mm:
                                _lines.append(_f51_blocked_text(_f51_blocked_mm, _lg))
                            _lines += [ktl.cau("frame_51_no_permission", _lg, factory=_display_factories_f51([f])[0]) for f in _f51_denied_mm]
                            for f, why, metric in _f51_missing_mm:
                                _reason = ktl.cau("frame_51_total_missing_" + why, _lg)
                                if metric:
                                    _lines.append(ktl.cau("frame_51_total_missing_metric", _lg, factory=_display_factories_f51([f])[0], metric=_nhan_mm(metric, _lg), reason=_reason))
                                else:
                                    _lines.append(ktl.cau("frame_51_total_missing", _lg, factory=_display_factories_f51([f])[0], reason=_reason))
                            return "\n".join([x for x in _lines if x])

                        def _f51_has_note():
                            # MUSE-51-T1B: presence of a note, read from the raw
                            # frame-plan data the note builder renders. The check
                            # is language-independent and builds no sentence;
                            # sentences are built only through the note channel.
                            return len(_f51_factories_mm) > 1 or bool(_f51_blocked_mm) or bool(_f51_denied_mm)

                        _mm_unsup_only_mm = _mm_unsup_line
                        _f51_note_mm = _f51_note_lines_mm(locale)
                        if _f51_note_mm:
                            _mm_unsup_line = "\n\n".join([t for t in (_f51_note_mm, _mm_unsup_line) if t])

                        def _mm_error_text(_e, _run, _factory=None):
                            # Returns (per-run sentence, turn-level kind) for one failed
                            # run; kind drives ktl.merge_turn_mes_errors. MesChuaCoApi stays
                            # here (its text comes from unsupported_reason).
                            _disp = _nhan_mm(str(_run.get("metric") or ""), locale)
                            # C-4: the failed run's factory, displayed through the one
                            # user-facing mapping (factory_registry).
                            from app.planner.factory_registry import user_facing_factories as _display_factories_mm
                            _factory_display = _display_factories_mm([_factory])[0] if _factory else ""
                            _run_label = "%s (%s)" % (_disp, _factory_display) if _factory_display else _disp
                            try:
                                if isinstance(_e, MesChuaCoApi):
                                    from app.planner import unsupported_reason as _unsupported_mm
                                    _msg_mm = _unsupported_mm.answer_text(_e, locale)
                                    return ("%s: %s" % (_run_label, _msg_mm or ktl.cau_theo_ma(errors.MES_CHUA_CO_API, locale)), "chua_co_api")
                                return ktl.run_error_sentence(_e, _run_label, locale, bool(_mes_user_token),
                                                        _endpoint_label(getattr(_e, "endpoint", "") or "", locale), _factory_display or None)
                            except Exception:
                                pass
                            # MUSE-51-G3-FIX N4: the exception class name goes
                            # to the log only, never to the user sentence.
                            logger.warning("[MultiMetric] run failed: %s", type(_e).__name__)
                            return (ktl.cau("multi_run_error", locale, ten=_run_label, loi=ktl.cau("multi_run_error_detail", locale)), "chung")

                        # 1B: no metric named and none refused (tool without ontology metrics, e.g. ton_kho) = the
                        # LLM picked one tool -> run it like a single-metric plan instead of an empty answer.
                        _mm_no_metric = not _mm_runs and not _mm_unsup
                        if _mm_no_metric or (len(_mm_runs) == 1 and not _mm_unsup and len(_f51_factories_mm) <= 1):
                            if _mm_inherited:
                                _tp_single = dict(tool_plan)
                                _args_single = dict(_tp_single.get("args") or {})
                                _args_single["from"], _args_single["to"] = _ts_mm.cut_open_period_for_entity(
                                    _mm_inherited[0], _mm_inherited[1], _tp_single.get("entity"))
                                _tp_single["args"] = _args_single
                                planner_request["_tool_plan"] = _tp_single
                            planner_response = await _execute_tra_kho_chon_lai(planner_request)
                            if _f51_has_note():
                                _ghi_cau_mm("frame_51_note", lines=lambda _lg: _f51_note_lines_mm(_lg))
                        elif not _mm_runs:
                            return JSONResponse(content={"user_input": user_input, "intent": {"intent": "data", "source": "multi_metric"}, "decision": {"mode": "data", "viz": None, "target": None}, "planner_result": {"data": [], "count": 0}, "chat_text": _mm_unsup_line, "session_id": session_id})
                        else:
                            _mm_parts = []
                            _mm_first = None
                            for _fac_mm in (_f51_factories_mm if len(_f51_factories_mm) > 1 else [None]):
                                for _run_idx_mm, _run_mm in enumerate(_mm_runs):
                                    _tool_mm = _ts_mm.tool_by_name(str(_run_mm.get("tool") or ""))
                                    if _tool_mm is None:
                                        continue
                                    _tp_mm = _copy_mm.deepcopy(tool_plan)
                                    _tp_mm["tool"] = _tool_mm["name"]
                                    _tp_mm["entity"] = _tool_mm["entity"]
                                    if _mm_inherited:
                                        _a_mm = dict(_tp_mm.get("args") or {})
                                        _a_mm["from"], _a_mm["to"] = _ts_mm.cut_open_period_for_entity(
                                            _mm_inherited[0], _mm_inherited[1], _tool_mm["entity"])
                                        _tp_mm["args"] = _a_mm
                                    _req_mm = _copy_mm.deepcopy(planner_request)
                                    _req_mm["_tool_plan"] = _tp_mm
                                    if _fac_mm is not None:
                                        _ctx_mm = dict(_req_mm.get("context") or {})
                                        _ctx_mm["factoryCode"] = _fac_mm
                                        _req_mm["context"] = _ctx_mm
                                        _a_fac = dict(_tp_mm.get("args") or {})
                                        _a_fac["factory"] = _fac_mm
                                        _tp_mm["args"] = _a_fac
                                        _req_mm["_tool_plan"] = _tp_mm
                                    try:
                                        _resp_mm = await _execute_tra_kho_chon_lai(_req_mm)
                                    except _auth_plan.LOI_KHAI_BAO:
                                        raise
                                    except Exception as _e_mm2:
                                        _txt_mm, _kind_mm = _mm_error_text(_e_mm2, _run_mm, _fac_mm)
                                        _mm_parts.append({"rows": [], "execution_plan": None, "error": _txt_mm, "error_kind": _kind_mm, "factory": _fac_mm, "run": _run_idx_mm})
                                        continue
                                    _rows_mm = _resp_mm.get("data") if isinstance(_resp_mm, dict) else None
                                    _rows_mm = list(_rows_mm) if isinstance(_rows_mm, list) else []
                                    _mm_parts.append({"rows": _rows_mm, "execution_plan": _resp_mm.get("_execution_plan") if isinstance(_resp_mm, dict) else None, "error": None, "factory": _fac_mm, "run": _run_idx_mm})
                                    if _mm_first is None:
                                        _mm_first = _resp_mm
                            if _mm_first is None:
                                _mm_err_text, _mm_err_code, _mm_err_reason = ktl.merge_turn_mes_errors(_mm_parts, locale)
                                _mm_txt = "\n\n".join([t for t in (_mm_err_text, _mm_unsup_line) if t])
                                return JSONResponse(content={"user_input": user_input, "intent": {"intent": "data", "source": "multi_metric"}, "decision": {"mode": "data", "viz": None, "target": None}, "planner_result": {"data": [], "count": 0}, "chat_text": _mm_txt, "session_id": session_id, **({"error": _mm_err_code} if _mm_err_code else {}), **({"error_ly_do": _mm_err_reason} if _mm_err_reason else {})})
                            planner_response = _mm_first
                            planner_response["data"] = [r for p in _mm_parts for r in p["rows"]]
                            planner_response["count"] = len(planner_response["data"])
                            _multi_parts_mm = _mm_parts
                            if len(_f51_factories_mm) > 1:
                                # MUSE-51-G3-V3 total begin
                                # Totals use only columns declared in the ontology. A column
                                # adds up only when the metric it maps to, by its own key or
                                # by a declared source field, is declared as addable in the
                                # ontology. Any other declared column is dropped from the
                                # total row: it is never a dimension key. A string column
                                # with no declared metric keeps its old role as a dimension
                                # key, as does a numeric column listed in the declared
                                # dimension fields. Any other numeric column is dropped:
                                # it is neither summed nor used to split the total row.
                                # A total row keeps the shared dimension values of the rows
                                # it adds up, so rows from different dimensions are never merged.
                                _count_mm = {}
                                _metric_cols_mm = set()
                                _dim_cols_mm = set()
                                _ratio_mm = {}
                                _operand_cols_mm = {}
                                _ratio_names_mm = set()
                                try:
                                    _onto_mm = getattr(_greg_mm(), "_doc", None) or {}
                                    if isinstance(_onto_mm, dict):
                                        for _dim_mm in _onto_mm.get("dimension_fields") or []:
                                            if isinstance(_dim_mm, str) and _dim_mm:
                                                _dim_cols_mm.add(_dim_mm)
                                    _metrics_mm = _onto_mm.get("metrics") if isinstance(_onto_mm, dict) else None
                                    if isinstance(_metrics_mm, dict):
                                        for _metric_mm, _spec_mm in _metrics_mm.items():
                                            if not isinstance(_spec_mm, dict):
                                                continue
                                            _metric_cols_mm.add(str(_metric_mm))
                                            _cols_mm = [str(_metric_mm)]
                                            for _field_mm in _spec_mm.get("source_fields") or []:
                                                if isinstance(_field_mm, str) and _field_mm:
                                                    _metric_cols_mm.add(_field_mm)
                                                    if _field_mm not in _cols_mm:
                                                        _cols_mm.append(_field_mm)
                                            _operand_cols_mm[str(_metric_mm)] = _cols_mm
                                            if str(_spec_mm.get("rollup") or "") == "count":
                                                _count_mm[str(_metric_mm)] = True
                                                for _field_mm in _spec_mm.get("source_fields") or []:
                                                    if isinstance(_field_mm, str) and _field_mm:
                                                        _count_mm[_field_mm] = True
                                            # MUSE-51-G4: a ratio value is recomputed below
                                            # from the summed columns of the same total row,
                                            # using only the declared formula and its declared
                                            # operands. No value is averaged and no value is
                                            # summed across factories. A metric with no declared
                                            # formula stays out of the total row, as before.
                                            _formula_mm = _spec_mm.get("formula")
                                            _deps_mm = _spec_mm.get("depends_on")
                                            if str(_spec_mm.get("rollup") or "") == "ratio" and isinstance(_formula_mm, str) and _formula_mm.strip() and isinstance(_deps_mm, list) and any(isinstance(_d_mm, str) and _d_mm.strip() for _d_mm in _deps_mm):
                                                _ratio_mm[str(_metric_mm)] = _spec_mm
                                                _ratio_names_mm.add(str(_metric_mm))
                                                for _field_mm in _spec_mm.get("source_fields") or []:
                                                    if isinstance(_field_mm, str) and _field_mm:
                                                        _ratio_names_mm.add(_field_mm)
                                except Exception:
                                    _count_mm = {}
                                    _metric_cols_mm = set()
                                    _dim_cols_mm = set()
                                    _ratio_mm = {}
                                    _operand_cols_mm = {}
                                    _ratio_names_mm = set()
                                # MUSE-51-G5: contribution is per metric run. A factory
                                # contributes to a run only when its rows for that run
                                # carry at least one addable number. A run is totalled
                                # only when at least two factories contribute to it.
                                # Runs where factories returned rows but nobody had an
                                # addable number get the no-total note and no missing
                                # note; runs with no rows anywhere name every factory.
                                def _adds_mm(_rows):
                                    return any(isinstance(_r, dict) and any(_count_mm.get(str(_k)) and isinstance(_v, (int, float)) and not isinstance(_v, bool) for _k, _v in _r.items()) for _r in (_rows or []))

                                _total_runs_mm = set()
                                _no_total_mm = False
                                _many_runs_mm = len(_mm_runs) > 1
                                for _run_idx_mm, _run_mm in enumerate(_mm_runs):
                                    _run_parts_mm = [p for p in _mm_parts if p.get("run") == _run_idx_mm and p.get("factory") in _f51_factories_mm]
                                    _contrib_mm = [f for f in _f51_factories_mm if any(p.get("factory") == f and _adds_mm(p.get("rows")) for p in _run_parts_mm)]
                                    if not _contrib_mm and any(p.get("rows") for p in _run_parts_mm):
                                        _no_total_mm = True
                                        continue
                                    if len(_contrib_mm) > 1:
                                        _total_runs_mm.add(_run_idx_mm)
                                    for _fac_miss_mm in _f51_factories_mm:
                                        if _fac_miss_mm in _contrib_mm:
                                            continue
                                        _fparts_mm = [p for p in _run_parts_mm if p.get("factory") == _fac_miss_mm]
                                        if any(p.get("error") for p in _fparts_mm):
                                            _why_mm = "error"
                                        elif any(p.get("rows") for p in _fparts_mm):
                                            _why_mm = "no_numbers"
                                        else:
                                            _why_mm = "empty"
                                        _f51_missing_mm.append((_fac_miss_mm, _why_mm, str(_run_mm.get("metric") or "") if _many_runs_mm else ""))
                                _groups_mm = {}
                                _order_mm = []
                                _group_sources_mm = {}
                                _group_ratio_names_mm = {}
                                for _part_mm in _mm_parts:
                                    if _part_mm.get("factory") is None or _part_mm.get("run") not in _total_runs_mm:
                                        continue
                                    for _row_mm in _part_mm.get("rows") or []:
                                        if not isinstance(_row_mm, dict):
                                            continue
                                        _dims_mm = []
                                        _sums_mm = {}
                                        for _key_mm, _val_mm in _row_mm.items():
                                            if str(_key_mm) in ("factoryCode", "factory"):
                                                continue
                                            if _count_mm.get(str(_key_mm)) and isinstance(_val_mm, (int, float)) and not isinstance(_val_mm, bool):
                                                _sums_mm[str(_key_mm)] = _sums_mm.get(str(_key_mm), 0) + _val_mm
                                            elif str(_key_mm) in _metric_cols_mm:
                                                continue
                                            elif isinstance(_val_mm, (int, float)) and not isinstance(_val_mm, bool) and str(_key_mm) not in _dim_cols_mm:
                                                continue
                                            elif isinstance(_val_mm, (str, int, float, bool)) or _val_mm is None:
                                                _dims_mm.append((str(_key_mm), _val_mm))
                                        if not _sums_mm:
                                            continue
                                        _group_mm = tuple(_dims_mm)
                                        if _group_mm not in _groups_mm:
                                            _groups_mm[_group_mm] = dict(_dims_mm)
                                            _order_mm.append(_group_mm)
                                        for _key_mm, _val_mm in _sums_mm.items():
                                            _groups_mm[_group_mm][_key_mm] = _groups_mm[_group_mm].get(_key_mm, 0) + _val_mm
                                        # MUSE-51-G4: keep, per group and per factory,
                                        # which summed columns that factory supplied.
                                        # A ratio is recomputed only when every factory
                                        # that supplied this group also supplied every
                                        # operand, through any declared column name for
                                        # that operand. The first declared column name a
                                        # factory supplied wins for that factory, so a
                                        # factory using another declared name for the same
                                        # operand still counts, and no column is counted
                                        # twice for one factory.
                                        _fac_id_mm = str(_part_mm.get("factory"))
                                        _by_fac_mm = _group_sources_mm.setdefault(_group_mm, {})
                                        _fac_cols_mm = _by_fac_mm.setdefault(_fac_id_mm, {})
                                        for _key_mm, _val_mm in _sums_mm.items():
                                            _fac_cols_mm[_key_mm] = _fac_cols_mm.get(_key_mm, 0) + _val_mm
                                        _group_ratio_names_mm.setdefault(_group_mm, set()).update(str(_k_mm) for _k_mm in _row_mm if str(_k_mm) in _ratio_names_mm)
                                # MUSE-51-G4: recompute each declared ratio for each total row
                                # from the summed operand columns of that row, through the
                                # planner formula evaluator. An operand that any factory in
                                # the group did not supply drops the ratio for that row. An
                                # evaluator result of None, which covers a zero divisor, also
                                # drops it. The output column is the name for that metric
                                # already seen in a contributing row, if any, else the metric
                                # key itself.
                                if _ratio_mm:
                                    try:
                                        from app.planner import planner as _planner_mm
                                        _eval_mm = _planner_mm._safe_eval_formula
                                    except Exception:
                                        _eval_mm = None
                                    if _eval_mm is not None:
                                        for _group_mm in _order_mm:
                                            _total_mm = _groups_mm[_group_mm]
                                            _by_fac_mm = _group_sources_mm.get(_group_mm) or {}
                                            if not _by_fac_mm:
                                                continue
                                            for _metric_mm, _spec_mm in _ratio_mm.items():
                                                _deps_mm = [str(_d_mm) for _d_mm in (_spec_mm.get("depends_on") or []) if isinstance(_d_mm, str) and _d_mm.strip()]
                                                if not _deps_mm:
                                                    continue
                                                _variables_mm = {}
                                                _complete_mm = True
                                                for _dep_mm in _deps_mm:
                                                    _candidates_mm = _operand_cols_mm.get(_dep_mm) or [str(_dep_mm)]
                                                    _dep_total_mm = 0
                                                    for _fac_cols_mm in _by_fac_mm.values():
                                                        _picked_mm = None
                                                        for _cand_mm in _candidates_mm:
                                                            if _cand_mm in _fac_cols_mm:
                                                                _picked_mm = _fac_cols_mm[_cand_mm]
                                                                break
                                                        if _picked_mm is None:
                                                            _complete_mm = False
                                                            break
                                                        _dep_total_mm = _dep_total_mm + _picked_mm
                                                    if not _complete_mm:
                                                        break
                                                    _variables_mm[str(_dep_mm)] = _dep_total_mm
                                                if not _complete_mm:
                                                    continue
                                                try:
                                                    _value_mm = _eval_mm(str(_spec_mm.get("formula") or ""), _variables_mm)
                                                except Exception:
                                                    continue
                                                if _value_mm is None:
                                                    continue
                                                _prec_mm = _spec_mm.get("precision")
                                                try:
                                                    if _prec_mm is not None:
                                                        _value_mm = round(float(_value_mm), int(_prec_mm))
                                                except Exception:
                                                    pass
                                                _out_mm = str(_metric_mm)
                                                _seen_mm = _group_ratio_names_mm.get(_group_mm) or set()
                                                for _cand_mm in [str(_metric_mm)] + [str(_f_mm) for _f_mm in (_spec_mm.get("source_fields") or []) if isinstance(_f_mm, str) and _f_mm]:
                                                    if _cand_mm in _seen_mm:
                                                        _out_mm = _cand_mm
                                                        break
                                                _total_mm[_out_mm] = _value_mm
                                _total_rows_mm = [_groups_mm[_g_mm] for _g_mm in _order_mm]
                                if _total_rows_mm:
                                    _mm_parts.append({"rows": _total_rows_mm, "execution_plan": None, "error": None, "factory": "total", "total_for_counts": True})
                                    _multi_parts_mm = _mm_parts
                                elif _total_runs_mm or _no_total_mm:
                                    _ghi_cau_mm("frame_51_no_total")
                                # MUSE-51-G3-V3 total end
                                # MUSE-51-G5: no rows from any factory. The empty-result
                                # path would speak for the first factory only and drop
                                # the note, so answer here: errors, then the factory note.
                                if not planner_response["data"]:
                                    _mm_err_text, _mm_err_code, _mm_err_reason = ktl.merge_turn_mes_errors(_mm_parts, locale)
                                    _mm_txt = "\n\n".join([t for t in (_mm_err_text, _f51_note_lines_mm(locale), _mm_unsup_only_mm) if t])
                                    return JSONResponse(content={"user_input": user_input, "intent": {"intent": "data", "source": "multi_metric"}, "decision": {"mode": "data", "viz": None, "target": None}, "planner_result": {"data": [], "count": 0}, "chat_text": _mm_txt, "session_id": session_id, **({"error": _mm_err_code} if _mm_err_code else {}), **({"error_ly_do": _mm_err_reason} if _mm_err_reason else {})})
                            if _mm_unsup and planner_response["data"]:
                                _ghi_cau_mm("multi_unsupported", names=lambda _lg: _mm_unsup_names(_lg))
                            elif _mm_unsup and not planner_response["data"]:
                                return JSONResponse(content={"user_input": user_input, "intent": {"intent": "data", "source": "multi_metric"}, "decision": {"mode": "data", "viz": None, "target": None}, "planner_result": {"data": [], "count": 0}, "chat_text": _mm_unsup_line, "session_id": session_id})
                            if _f51_has_note():
                                _ghi_cau_mm("frame_51_note", lines=lambda _lg: _f51_note_lines_mm(_lg))
                        if isinstance(planner_response, dict) and _mm_has_period:
                            try:
                                _exec_mm = planner_response.get("_execution_plan") if isinstance(planner_response, dict) else None
                                _filt_mm = _exec_mm.get("filters") if isinstance(_exec_mm, dict) else {}
                                _upd_mm = {"last_frame": _mm_frame}
                                if isinstance(_filt_mm, dict) and _filt_mm.get("from") and _filt_mm.get("to"):
                                    _upd_mm["last_time_from"] = _filt_mm["from"]
                                    _upd_mm["last_time_to"] = _filt_mm["to"]
                                # 1B.4: noted, written by the single save point at the exit
                                from app.planner import turn_record as _tr_mm
                                _tr_mm.note_context_updates(_upd_mm)
                            except _auth_plan.LOI_KHAI_BAO:
                                raise
                            except Exception as _e_store:
                                logger.warning("[MultiMetric] frame store failed: %s", type(_e_store).__name__)
                else:
                    if _hk_ranges is not None:
                        # GS E940 C2 V2 (V2): the real site runs BOTH periods through
                        # hai_ky_run_two_outcomes, the single two-run path (no second
                        # copy of the two-run logic here). Each run is the existing
                        # one-period path with that element's single-period plan; the
                        # runs ride the per-run parts channel (_multi_parts_mm), so
                        # each answer keeps its own frame line and source block, exactly
                        # as when asked alone. A failed run (either one, symmetric)
                        # keeps its place as its own error part -- the sentence that
                        # same failure produces when the period is asked alone (a
                        # transport error gets the MES-unreachable sentence of the
                        # outer handler below) -- and the other run still answers.
                        async def _run_one_hk(_single_hk_run):
                            import copy as _copy_hk_run
                            # A future element answers as when asked alone:
                            # the fixed future sentence, never a MES call.
                            _future_hk = _cau_ky_tuong_lai(locale=locale, tool_plan=_single_hk_run, text=user_input)
                            if isinstance(_future_hk, str) and _future_hk.strip():
                                raise _HaiKyFutureRun(_future_hk)
                            try:
                                from app.planner import tool_selector as _ts_hk_mm
                                from app.planner.domain_registry import get_registry as _greg_hk_mm
                                from app.planner.multi_metric import plan_metrics as _plan_hk_mm
                                from app.planner.query_builder import QueryBuilder as _qb_hk_mm
                                _frame_hk = _single_hk_run.get("khung") if isinstance(_single_hk_run.get("khung"), dict) else {}
                                _runnable_hk = {str(t.get("entity")).strip() for t in _qb_hk_mm()._mau() if isinstance(t, dict) and str(t.get("entity") or "").strip()}
                                _mm_hk = _plan_hk_mm(_frame_hk, getattr(_greg_hk_mm(), "_doc", None) or {}, _ts_hk_mm.tools(), prior_frame=multi_metric_prior_frame(saved_ctx), runnable_entities=_runnable_hk, chosen_tool=(_single_hk_run.get("tool") if isinstance(_single_hk_run, dict) else None))
                            except Exception:
                                _mm_hk = None
                            _runs_hk = _mm_hk.get("runs") if isinstance(_mm_hk, dict) else None
                            _unsup_hk = _mm_hk.get("unsupported") if isinstance(_mm_hk, dict) else None
                            if not isinstance(_runs_hk, list) or len(_runs_hk) < 2 or _unsup_hk or (_mm_hk or {}).get("clarify"):
                                _req_hk_run = _copy_hk_run.deepcopy(planner_request)
                                _req_hk_run["_tool_plan"] = _single_hk_run
                                return await _execute_tra_kho_chon_lai(_req_hk_run)
                            # This period is itself multi-metric: each metric
                            # runs the existing one-period path with that
                            # metric's tool/entity, and the rows merge into
                            # the first response, as the multi-metric block
                            # merges its own runs. A metric that fails keeps
                            # its error only when every metric fails (then the
                            # period fails as a whole); otherwise the runs
                            # that answered carry the period.
                            _hk_mm_parts = []
                            _hk_mm_first = None
                            _hk_mm_err = None
                            for _run_hk in _runs_hk:
                                _tool_hk = _ts_hk_mm.tool_by_name(str(_run_hk.get("tool") or "")) if isinstance(_run_hk, dict) else None
                                if _tool_hk is None:
                                    continue
                                _tp_hk = _copy_hk_run.deepcopy(_single_hk_run)
                                _tp_hk["tool"] = _tool_hk["name"]
                                _tp_hk["entity"] = _tool_hk["entity"]
                                _req_hk = _copy_hk_run.deepcopy(planner_request)
                                _req_hk["_tool_plan"] = _tp_hk
                                try:
                                    _resp_hk = await _execute_tra_kho_chon_lai(_req_hk)
                                except _auth_plan.LOI_KHAI_BAO:
                                    raise
                                except Exception as _e_hk_mm:
                                    if _hk_mm_err is None:
                                        _hk_mm_err = _e_hk_mm
                                    continue
                                _hk_mm_parts.append(_resp_hk)
                                if _hk_mm_first is None:
                                    _hk_mm_first = _resp_hk
                            if _hk_mm_first is None:
                                raise _hk_mm_err if _hk_mm_err is not None else RuntimeError("hai_ky: no metric run")
                            _hk_mm_first["data"] = [r for _p_hk in _hk_mm_parts for r in (_p_hk.get("data") if isinstance(_p_hk, dict) and isinstance(_p_hk.get("data"), list) else [])]
                            _hk_mm_first["count"] = len(_hk_mm_first["data"])
                            return _hk_mm_first

                        _hk_outcomes = await hai_ky_run_two_outcomes(_hk_plan_goc, _run_one_hk)
                        _hk_parts = []
                        _hk_rows_all = []
                        _hk_first_resp = None
                        for _hk_idx, (_hk_single, _hk_resp, _hk_exc) in enumerate(_hk_outcomes or []):
                            if _hk_exc is None:
                                _hk_rows = _hk_resp.get("data") if isinstance(_hk_resp, dict) and isinstance(_hk_resp.get("data"), list) else []
                                _hk_parts.append({"rows": _hk_rows, "execution_plan": _hk_resp.get("_execution_plan") if isinstance(_hk_resp, dict) else None, "error": None, "factory": None, "run": _hk_idx})
                                _hk_rows_all.extend(_hk_rows)
                                if _hk_first_resp is None and isinstance(_hk_resp, dict):
                                    _hk_first_resp = _hk_resp
                            else:
                                logger.warning("[HaiKy] run %d failed: %s", _hk_idx + 1, type(_hk_exc).__name__)
                                if isinstance(_hk_exc, _HaiKyFutureRun):
                                    _hk_err_txt = str(_hk_exc)
                                elif isinstance(_hk_exc, httpx.TransportError):
                                    _hk_err_txt = ktl.cau_loi_mes_unreachable(locale, str((planner_request.get("context") or {}).get("factoryCode") or ""))
                                else:
                                    try:
                                        _hk_err_txt = ktl.run_error_sentence(_hk_exc, str(tool_plan.get("tool") or ""), locale, bool(_mes_user_token), "", None)
                                    except Exception:  # noqa: BLE001 - fall back to the plain error kind sentence
                                        _hk_err_txt = ktl.cau("multi_run_error", locale, ten=str(tool_plan.get("tool") or ""), loi=ktl.cau("multi_run_error_detail", locale))
                                _hk_parts.append({"rows": [], "execution_plan": None, "error": _hk_err_txt, "error_kind": "chung", "factory": None, "run": _hk_idx})
                        if _hk_first_resp is None:
                            # Both runs failed: no part can answer, so the
                            # first run's failure surfaces exactly as when
                            # that period is asked alone (the outer handlers
                            # below render it); there is no empty answer.
                            raise (_hk_outcomes or [(None, None, RuntimeError("hai_ky: no run"))])[0][2]
                        _multi_parts_mm = _hk_parts
                        planner_response = _hk_first_resp
                        planner_response["data"] = list(_hk_rows_all)
                        planner_response["count"] = len(_hk_rows_all)
                        try:
                            from app.planner import turn_record as _tr_hk
                            _tr_hk.note_context_updates(hai_ky_context_updates(_hk_plan_goc, _hk_ranges))
                        except _auth_plan.LOI_KHAI_BAO:
                            raise
                        except Exception as _e_hk_store:  # noqa: BLE001 - recording the pair never breaks the answer
                            logger.warning("[HaiKy] context update failed: %s", type(_e_hk_store).__name__)
                    else:
                        planner_response = await _execute_tra_kho_chon_lai(planner_request)
            except httpx.TransportError as e:
                # MES khong voi toi duoc (tunnel tat, may B offline, MES bao tri...)
                fc_show = str((planner_request.get("context") or {}).get("factoryCode") or "")
                msg = ktl.cau_loi_mes_unreachable(locale, fc_show)
                logger.warning("MES unreachable for %s: %s", fc_show or "?", _safe_err(e, request, authorization, context))
                await context_manager.save_message(session_id=session_id, role="assistant", content=msg)
                return {"session_id": session_id, "chat_text": msg,
                        "planner_result": {"data": [], "count": 0}, "error": errors.MES_UNREACHABLE}
            except HoiSauVeDuongCu as e:
                # B11b2: hoi sau khong doc duoc kho (khong token, routing test, kho tat / loi, token bi tu choi) -> duong
                # about_result cu + mot cau ghi chu. Khong co API MES nao tra loi duoc cau nay.
                logger.info("[HoiSau] ve duong cu: %s", e.ly_do)
                return await _tra_loi_bang_cu(e.cau(locale))
            except HoiSauTraLoi as e:
                # Tu choi ky sau ban sao / line khong ro: cau co dinh tu du lieu, khong qua LLM
                logger.info("[HoiSau] tra loi co dinh: %s", e.ly_do)
                msg = e.cau(locale)
                # B65-2: cau co dinh do ma dung tu kho (ngay ban sao, so dong...) -> so trong do co nguon
                kiem_so.ghi_nguon(van_ban=[e.vi, e.en, e.ko or e.en])
                await context_manager.save_message(session_id=session_id, role="assistant", content=msg)
                return {"session_id": session_id, "chat_text": msg, "planner_result": {"data": [], "count": 0},
                        "intent": {"intent": "chat", "source": "hoi_sau"}}
            except TraKhoVeDuongCu as e:
                # B10s2b2a: ky hoi chua dong trong kho / lich kho khong doc duoc / SQL vuot thang dong -> khong doc kho,
                # ve duong cu nhu hoi_sau (luat "ky mo di MES API, khong ghep kho voi API") + mot cau ghi chu.
                logger.info("[TraKho] ve duong cu: %s", e.ly_do)
                return await _tra_loi_bang_cu(e.cau(locale), nguon="tra_kho_ve_duong_cu")
            except TraKhoTraLoi as e:
                # B10s2b1: tra kho tu choi (routing test, kho tat, khong token / token bi tu choi) / hoi lai / 0 dong:
                # cau co dinh, khong qua LLM tra loi (khong co so nao de LLM noi)
                logger.info("[TraKho] tra loi co dinh: %s", e.ly_do)
                msg = e.cau(locale)
                # B65-2: ghi chu tra kho do ma dung (ky, gioi han dong...) -> so trong do co nguon
                kiem_so.ghi_nguon(van_ban=[e.vi, e.en, e.ko or e.en])
                await context_manager.save_message(session_id=session_id, role="assistant", content=msg)
                return {"session_id": session_id, "chat_text": msg, "planner_result": {"data": [], "count": 0},
                        "intent": {"intent": "chat", "source": "tra_kho"}}
            except ThieuNhaMay as e:
                # B10g: guard o tren khong thay nha may nhung ke hoach van toi dich vu khong co factoryCode -> hoi
                # lai nhu guard (luat cung 6), khong doan FAC01/TMS.
                logger.info("[B10g] thieu ma nha may tai %s -> hoi lai", e.noi)
                ask = _hoi_nha_may(locale)
                await context_manager.save_message(session_id=session_id, role="assistant", content=ask)
                return {
                    "session_id": session_id, "chat_text": ask,
                    "planner_result": {"data": [], "count": 0},
                    "needs_factory": True,
                }
            except ktl.CauLoi as e:
                # GS E554/E556: a plain CauLoi from an adapter (a ticket that
                # lacks a field, e.g. a warehouse scope) is an ask-back turn,
                # not an unhandled error. This branch stays AFTER every
                # specific CauLoi subclass above (HoiSau/TraKho classes), so
                # their behaviour is unchanged. The sentence comes from the
                # catalog code carried by the exception (e.cau), never from
                # the raw question text (E312). When the exception names the
                # missing slot (ly_do), record the waiting item with the
                # existing cho_bo_sung mechanism so the next turn's reply
                # ticket can merge into the waiting question. GS E556: ly_do
                # is a REASON (kho_loi, token_tu_choi, ...), not a slot, and
                # cho_bo_sung only ever merges a real slot, so record only
                # when the reason maps to a slot through the existing
                # _CLARIFY_MISSING table, and record the MAPPED slot. An
                # unmapped reason records nothing (a waiting item already
                # stored is never overwritten with the raw reason) but the
                # ask-back sentence is still returned.
                logger.info("[CauLoi] ask-back: %s", e.ly_do)
                msg = e.cau(locale)
                kiem_so.ghi_nguon(van_ban=[e.vi, e.en, e.ko or e.en])
                _slot_cl = _clarify_missing(str(getattr(e, "ly_do", "") or "").strip())
                if _slot_cl:
                    try:
                        from app.planner import cho_bo_sung as _cho_bs_cl
                        await context_manager.update_context(
                            session_id, {"cho_bo_sung": _cho_bs_cl.ghi(
                                str(tool_plan.get("tool") or "") if isinstance(tool_plan, dict) else "",
                                user_input, _slot_cl[0])})
                    except _auth_plan.LOI_KHAI_BAO:
                        raise
                    except Exception as _e_cho_cl:
                        logger.warning("[ChoBoSung] ghi muc cho loi: %s", type(_e_cho_cl).__name__)
                await context_manager.save_message(session_id=session_id, role="assistant", content=msg)
                return {"session_id": session_id, "chat_text": msg, "planner_result": {"data": [], "count": 0},
                        "intent": {"intent": "chat", "source": "cau_loi"}}
            except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
                raise
            except MesAuthError as e:
                return await _tra_loi_mes_auth(e)
            except MesChuaCoApi as e:
                # BAI 55: ke hoach khong khop API MES nao -> Sun KHONG goi MES, khong "MES loi 404".
                # B105: ONE place builds the sentence: unsupported_reason only reads the mismatch
                # recorded by the layer that knows the reason; unknown reason -> the generic sentence as before.
                from app.planner import unsupported_reason as _unsupported
                from app.response_blocks import cau_theo_ma
                msg = _unsupported.answer_text(e, locale) or cau_theo_ma(errors.MES_CHUA_CO_API, locale)
                await context_manager.save_message(session_id=session_id, role="assistant", content=msg)
                return {"session_id": session_id, "chat_text": msg, "planner_result": {"data": [], "count": 0},
                        "rewritten_input": effective_input if effective_input != user_input else None,
                        "error": errors.MES_CHUA_CO_API, "unsupported": e.to_dict()}
            except httpx.HTTPStatusError as e:
                # B93: MES 404/5xx/599... (khong phai quyen) -> cau than thien, khong 500 + traceback
                return await _tra_loi_mes_http(e)
        finally:
            await _luu_ngu_canh_luot(session_id, user_id, _planner_mod.ke_hoach_luot(_cho_ke_hoach))
        latency_ms =int((time.time() - start_time) * 1000)
        
        decision = planner_response
        result = planner_response.get("data", [])
        # Ten cot chuan (lineCode, plan_attainment_percent...) truoc khi luu,
        # phan tich, ve bang: moi client doc cung mot ten. Xem app/columns.py.
        from app.columns import standardize as _std_cols
        _std_cols(result)
        result_count = None
        try:
            if isinstance(planner_response, dict) and planner_response.get("count") is not None:
                result_count = int(planner_response.get("count"))
        except Exception:
            result_count = None

        # GS E249 (3): verify this turn's unchecked filters against its own rows
        # (no extra MES call). Empty -> the no-data sentence for the typed value;
        # a row that differs, or no column to check -> the unverified sentence
        # and no figures at all; every row matching -> figures plus a short note.
        if _unchecked_filters and isinstance(result, list):
            from app.adapters import mes_catalog as _mc_check

            _plan_check = planner_response.get("_execution_plan") if isinstance(planner_response, dict) else None
            _fs_check = (_plan_check.get("filters") if isinstance(_plan_check, dict)
                         and isinstance(_plan_check.get("filters"), dict) else {})
            _period_check = _period_phrase(str(_fs_check.get("from") or ""), str(_fs_check.get("to") or ""), locale)
            _block_sentence = ""
            _notes_check: list = []
            for _item_check in _unchecked_filters:
                if not result:
                    _block_sentence = ktl.cau("unchecked_filter_no_data", locale,
                                              typed=_item_check["typed"], period=_period_check)
                    break
                _status_check = _unchecked_filter_status(
                    result, _item_check["code"], _mc_check.response_columns(_item_check["filter_key"]))
                if _status_check != "matched":
                    _block_sentence = ktl.cau("unchecked_filter_unverified", locale, typed=_item_check["typed"])
                    break
                _notes_check.append(ktl.cau("unchecked_filter_direct_note", locale, typed=_item_check["typed"]))
            if _block_sentence:
                kiem_so.ghi_nguon(van_ban=_block_sentence)
                await _persist_exchange(_block_sentence)
                return JSONResponse(content={
                    "user_input": user_input,
                    "intent": {"intent": "data", "source": "unchecked_filter"},
                    "decision": {"mode": "data", "viz": None, "target": None},
                    "planner_result": {"data": [], "count": 0},
                    "chat_text": _block_sentence,
                    "session_id": session_id,
                })
            _unchecked_note = "\n".join(_notes_check)

        # Extract and save context for future queries
        try:
            # Ngu canh da luu o diem chot (finally ben tren, luu_ngu_canh_luot); o day chi don ban nhan.
            semantic_plan = planner_response.get("_semantic_plan")
            execution_plan = planner_response.get("_execution_plan")
            # Keep execution_plan in response for client/UI use, remove semantic_plan
            planner_response.pop("_semantic_plan", None)
            # Rename _execution_plan to decision for client
            if execution_plan:
                # KHOAN-3258-TANG1-V2: frame_metrics is an internal key (the
                # frame's asked metrics) for adapters; it must not leak into the
                # decision returned to the client, or the body shape drifts from
                # origin (B93b oee). The internal execution_plan stays intact for
                # later steps that read locals().
                decision = {k: v for k, v in execution_plan.items() if k != "frame_metrics"}
                planner_response.pop("_execution_plan", None)
        except _auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
            raise
        except Exception as e:
            logger.warning("Failed to save context: %s", _err_kind(e))

        # Save assistant message with execution details
        await context_manager.save_message(
            session_id=session_id,
            role="assistant",
            content=f"Retrieved {result_count or len(result)} records",
            query_type=intent.get("intent"),
            entity=execution_plan.get("entity") if 'execution_plan' in locals() else None,
            # B54s: bang messages luu ke hoach lau dai -> khong luu auth/token nguoi hoi
            execution_plan=(_mt_scrub.scrub_secrets(execution_plan, _mt_scrub.secret_values(_mes_user_token))
                            if isinstance(locals().get("execution_plan"), dict) else None),
            result_rows=result_count or len(result),
            latency_ms=latency_ms
        )

        # Cache the rows so follow-up questions about this result can be answered without re-querying
        if isinstance(result, list) and len(result) > 0:
            try:
                from app.cache.redis_cache import cache as redis_cache
                # Luong hoi lai ("phan tich ky hon") doc lai chinh cache nay;
                # cat con 40 dong thi cau tra loi tiep theo chi biet 40 dong.
                _keep = int(os.getenv("LAST_RESULT_CACHE_ROWS", "500"))
                from app.cache.redis_cache import SESSION_TTL as _ttl_c
                # B53b2rv(1): dat co "bi cat" TRUOC khi ghi bang moi. Ghi bang xong ma ghi co loi thi co False cua
                # bang cu di voi bang moi -> top-1 tat dinh tren bang cat. Co True = phia sau coi la cat (an toan).
                # B68: owner BEFORE the table. 1B.4 moved the context save to the turn exit, so the owner is
                # written here too: owner write fails -> no table (never a table another user could read)
                await redis_cache.set_chu_phien(session_id, user_id, ttl=_ttl_c)
                await redis_cache.set(f"session:{session_id}:last_result_cat", True, ttl=_ttl_c)
                await redis_cache.set_last_result(session_id, result[:_keep])
                from app.planner import turn_record as _tr_tab
                _tr_tab.note_table_written()
                # B53b2: cau hoi tiep tren bang nay ("line nao ... nhat?") chi duoc tra loi tat dinh khi bang
                # day du. Top N (limit), MES tra thieu trang, count > so dong, hay chinh cache tu cat _keep
                # dong deu la bang cat -> top-1 tren phan con lai co the sai. Luu co ngay canh bang.
                try:
                    from app.adapters import data_notes as _dn_c
                    _ep_c = locals().get("execution_plan")
                    _lim_c = _ep_c.get("limit") if isinstance(_ep_c, dict) else None
                    _cat = (len(result) > _keep or bool(_dn_c.snapshot()["truncated"])
                            or (isinstance(_lim_c, int) and not isinstance(_lim_c, bool) and 0 < _lim_c <= len(result))
                            or (isinstance(result_count, int) and result_count > len(result)))
                except Exception:
                    _cat = True
                await redis_cache.set(f"session:{session_id}:last_result_cat", bool(_cat), ttl=_ttl_c)
            except Exception as e:
                logger.warning("Failed to cache last result: %s", _err_kind(e))

        # -----------------------
        # 2.5️⃣ Generate Proactive Insights
        # -----------------------
        # B65-1: BAN NHAN DINH (tong Σ/Σ, trang thai, xep hang) do ma tinh MOT lan, dung chung cho prompt LLM,
        # tom tat du phong va truong `insights` cu cua response.
        insights = None
        _nd = None
        if isinstance(result, list) and len(result) > 0:
            try:
                from app.ai import nhan_dinh as _nd_mod
                entity = execution_plan.get("entity") if 'execution_plan' in locals() else "production"
                _fs_nd = ((execution_plan if isinstance(locals().get("execution_plan"), dict) else {})
                          .get("filters") or {})
                _fs_nd = _fs_nd if isinstance(_fs_nd, dict) else {}
                _nguon_nd = {"factory": _fs_nd.get("factoryCode"), "from": _fs_nd.get("from"),
                             "to": _fs_nd.get("to"), "entity": entity}
                _nhip_nd = await _nhip_cho_bang(result, _nguon_nd)
                _nd = _nd_mod.nhan_dinh(result, entity, ky=(_fs_nd.get("from"), _fs_nd.get("to")),
                                        nguon=_nguon_nd, nhip_line=_nhip_nd,
                                        lich_su=await _lich_su_cho_bang(result, _nguon_nd, _fs_nd))
                insights = insights_generator.tu_nhan_dinh(_nd, locale)
                # B65-2: so ma tinh san (Σ/Σ, xep hang, trang thai) LLM duoc phep noi lai. Rows cua `result` khong ghi
                # o day: analyze() tu lay planner_result.data (cung bang) -> khong tinh tap so hai lan.
                kiem_so.ghi_nguon(nhan_dinh=[_nd, insights])
            except _auth_plan.LOI_KHAI_BAO:
                raise  # BAI 54 v5: loi khai bao o lich ca cua nhip khong phai "insights loi" -> noi len
            except Exception as e:
                logger.warning(f"Failed to generate insights: {_safe_err(e, request, authorization, context)}")
        # B65-3 (tang 5b): duong data chi tinh DU BAO cuoi ca khi nguoi dung hoi (spec bo chon hoac tu khoa tren cau
        # goc / cau viet lai — "DJVN thi sao" sau cau du bao duoc viet lai thanh cau du bao -> tu choi co ly do).
        _kq_pt = None
        if isinstance(result, list) and len(result) > 0:
            _fs_pt = ((execution_plan if isinstance(locals().get("execution_plan"), dict) else {})
                      .get("filters") or {})
            _fs_pt = _fs_pt if isinstance(_fs_pt, dict) else {}
            _cau_pt = str(user_input) if effective_input == user_input else "%s %s" % (user_input, effective_input)
            _kq_pt = await _phep_tinh_cho_bang(
                tool_plan, _cau_pt, result,
                {"factory": _fs_pt.get("factoryCode"), "from": _fs_pt.get("from"), "to": _fs_pt.get("to")},
                locale, bool(locals().get("_cat", True)), chi_du_bao=True)

        # -----------------------
        # 2.6️⃣ LLM Synthesis — analytical narrative over the fetched data
        # -----------------------
        analysis_text = None
        _empty_in_90_days = False  # KHOAN-GAN-NHAT: rong ca 90 ngay -> chi cau co dinh, khong khung
        _pt_qua_llm = False  # B65-3: khoi phep tinh da vao prompt LLM va LLM tra loi
        _top_luot = None  # B53e2: doi tuong tra loi tat dinh vua chi ra (de nho cho luot sau)
        if isinstance(result, list) and len(result) == 0:
            # An honest empty answer beats silence: say what was searched and where.
            # "Khong co loss time nao" la CAU TRA LOI, khong phai loi truy van:
            # cau cu ("thu mo rong thoi gian hoac bo bot dieu kien loc") khien
            # nguoi dung tuong he thong hong va lam mat luon thong tin that.
            # _execution_plan da bi pop khoi planner_response o buoc luu ngu canh
            # phia tren -> doc lai o day luon rong, cau tra loi mat ca nha may lan
            # khoang thoi gian. Dung bien cuc bo da giu duoc.
            _plan_for_msg = execution_plan if isinstance(locals().get("execution_plan"), dict) else (
                decision if isinstance(decision, dict) else {})
            # KHOAN-GAN-NHAT (GS E249): da tim het cua so 90 ngay, khong co ban ghi nao khop
            # -> cau tra loi LA cau co dinh, khong them ly do / ma go (khong so, khong khung).
            _latest_day_marker = planner_response.get("latest_day_with_data") if isinstance(planner_response, dict) else None
            _empty_in_90_days = isinstance(_latest_day_marker, dict) and _latest_day_marker.get("day") is None \
                and not _latest_day_marker.get("no_date_column")
            # KHOAN-GAN-NHAT-V4 (GS E266): latest TRONG ky ghi ro ma trong ky rong -> noi ro
            # ky do (ten ky theo nhan_ky san co), khong lay ngay ngoai ky. Marker mang
            # latest_within + cua so da chay; thieu thi lui ve cau 90 ngay nhu cu.
            _ky_trong = None
            if _empty_in_90_days and isinstance(_latest_day_marker, dict) \
                    and _latest_day_marker.get("latest_within"):
                _ky_f = str(_latest_day_marker.get("from") or "")[:10]
                _ky_t = str(_latest_day_marker.get("to") or "")[:10]
                if not _ky_f or not _ky_t:
                    _fs_ep = ((execution_plan if isinstance(locals().get("execution_plan"), dict) else {})
                              .get("filters") or {})
                    _fs_ep = _fs_ep if isinstance(_fs_ep, dict) else {}
                    _ky_f = str(_fs_ep.get("from") or "")[:10]
                    _ky_t = str(_fs_ep.get("to") or "")[:10]
                _ky_trong = ktl.nhan_ky(_ky_f, _ky_t, locale) if _ky_f and _ky_t else None
            if _ky_trong:
                analysis_text = ktl.cau("no_matching_data_in_period", locale, ky=_ky_trong)
            elif _empty_in_90_days:
                analysis_text = ktl.cau("no_matching_data_in_90_days", locale)
            else:
                analysis_text = _empty_result_core(_plan_for_msg, locale)  # B101: bo loc do khung_tra_loi.lap gan cuoi
            # B65-7 (chu SP 16/10, hoi thoai 1861): ma nguoi dung go khong co trong danh muc nao -> noi ro da tim
            # o danh muc nao, nha may nao. KHONG con cau "co the chua duoc cap quyen": chua kiem duoc thi khong doan.
            _kq_mg = locals().get("_ma_go_kq")
            if isinstance(_kq_mg, dict) and _kq_mg.get("khong_thay") and not _empty_in_90_days:
                from app.planner import thuc_the as _tt_r
                _ct = _tt_r.cau_khong_thay_ma(_kq_mg, locale)
                if _ct:
                    analysis_text += "\n\n" + _ct
            kiem_so.ghi_nguon(van_ban=analysis_text)  # B65-2: cau co dinh tu ke hoach (ky, nha may)
        if isinstance(result, list) and len(result) > 0:
            try:
                from app.ai.synthesis import generate_analysis
                entity = execution_plan.get("entity") if 'execution_plan' in locals() else "production"
                # The analyst gets the ORIGINAL question (it may carry intent the
                # rewrite flattened, e.g. hypothetical thresholds), plus the rewrite
                # so it knows what data was actually fetched.
                synthesis_question = user_input
                _fs = (execution_plan or {}).get("filters") or {}
                # Chi kem cau viet lai khi nha may trong do KHOP ke hoach da chay:
                # cau viet lai sai nha may tung lam nhan xet noi "day la du lieu DJVN".
                from app.planner import thuc_the as _tt_s
                _rw_fcs = {c for c in _tt_s.ten_nha_may_go(effective_input) if _is_fc(c)}
                _plan_fc = str(_fs.get("factoryCode") or "").upper()
                if effective_input != user_input and (not _rw_fcs or _rw_fcs == {_plan_fc}):
                    synthesis_question = f"{user_input}\n(Dữ liệu được truy vấn theo: {effective_input})"
                _period = _period_phrase(_fs.get("from") or "", _fs.get("to") or "", locale)
                # Nguon THAT lay tu ke hoach da chay, khong tu cau da viet lai:
                # rewriter tung bien "TMS" thanh "may TMS, nha may DJVN" va nhan xet
                # ghi sai ten nha may tren bang cua TMS.
                from app.adapters import data_notes as _dn_mod
                _src_plan = {"factory": _fs.get("factoryCode"), "from": _fs.get("from"),
                             "to": _fs.get("to"), "entity": entity,
                             "incomplete": bool(_dn_mod.snapshot()["truncated"])}
                # B53b2: "line nao ... nhat?" -> LLM hay liet ke ca bang (H03.3/H05.4/H06.3). Nhan dien chac
                # + tinh duoc tu rows thi tra loi tat dinh, bo LLM; khong thi giu duong LLM ben duoi.
                try:
                    from app.ai import chi_ra_top as _crt
                    # Bang bi cat (MES tra thieu trang, hoac limit cua ke hoach) thi top-1 tren phan con lai
                    # co the sai -> de LLM kem ghi chu "chua du" nhu cu.
                    _ep_top = locals().get("execution_plan")
                    _lim = _ep_top.get("limit") if isinstance(_ep_top, dict) else None
                    _bi_cat = bool(_src_plan["incomplete"]) or (
                        isinstance(_lim, int) and not isinstance(_lim, bool) and 0 < _lim <= len(result))
                    _top_spec = _crt.nhan_dien_tu_phieu(locals().get("tool_plan"), entity) if entity == "production" and not _bi_cat else None
                    if _top_spec:
                        analysis_text = _crt.tra_loi(_top_spec, result, locale,
                                                     ky=(_fs.get("from"), _fs.get("to")))
                        if analysis_text:
                            logger.info("[ChiRaTop] %s -> tra loi tat dinh", _top_spec)
                            _top_luot = _crt.doi_tuong_top(_top_spec, result, ky=(_fs.get("from"), _fs.get("to")))
                    elif not _bi_cat:
                        # B53e1: dung may / loi / OEE "X nao ... nhat" (H04.2, H11.2, H12.2) cung cat LLM liet ke them
                        _top_spec = _crt.nhan_dien_tu_phieu(locals().get("tool_plan"), entity)
                        if _top_spec:
                            analysis_text = _crt.tra_loi_chi_so(_top_spec, result, locale)
                            if analysis_text:
                                logger.info("[ChiRaTop] %s -> tra loi tat dinh", _top_spec)
                                _top_luot = _crt.doi_tuong_top(_top_spec, result)
                except Exception as e:
                    logger.warning("[ChiRaTop] loi, roi ve LLM: %s",_safe_err(e))
                    analysis_text = None
                # R4: the previous question joins the analysis prompt only for a follow-up ticket (khung.tham_chieu_cau_truoc).
                _ticket_r4 = locals().get("tool_plan")
                _frame_r4 = (_ticket_r4.get("khung") if isinstance(_ticket_r4, dict) else None) or {}
                from app.planner import rerun as _rerun_mod_r4
                _prev_question_r4 = (_rerun_mod_r4.target_question(locals().get("saved_ctx"), _pending_for_rerun)
                                 if _frame_r4.get("tham_chieu_cau_truoc") is True else None)
                if not analysis_text:
                    analysis_text = await generate_analysis(
                        user_input=synthesis_question,
                        rows=result,
                        entity=entity,
                        locale=locale,
                        insights=insights,
                        period=_period or None,
                        source=_src_plan,
                        nhan_dinh=_nd,
                        **({"phep_tinh": _kq_pt} if _kq_pt else {}),
                        tool_plan=_ticket_r4 if isinstance(_ticket_r4, dict) else None,
                        execution_plan=locals().get("execution_plan") if isinstance(locals().get("execution_plan"), dict) else None,
                        previous_question=_prev_question_r4,
                    )
                    _pt_qua_llm = bool(analysis_text)
            except Exception as e:
                logger.warning(f"LLM synthesis failed: {_safe_err(e, request, authorization, context)}")
        # B53e2: luot chay du lieu -> top moi, hoac giu top cu chi khi luot nay loc dung ma do; con lai xoa
        try:
            _fs_top = ((execution_plan if isinstance(locals().get("execution_plan"), dict) else {})
                       .get("filters") or {})
            await _ngu_canh_luu_top(_nc_key, _rc_ck, _nc, _top_sau_luot_du_lieu(_top_nc, _top_luot, _fs_top),
                                    _fs_top.get("factoryCode") if isinstance(_fs_top, dict) else None)
        except Exception as _e:
            logger.warning("[NguCanh] khong cap nhat duoc top: %s", type(_e).__name__)
        # LLM co the chet (Groq 429/quota): bang co so lieu ma khong mot chu
        # nao la trai nghiem toi. BAI 49: cau do MOT bo dung (khung_tra_loi.cau_du_phong — cung cac dong voi
        # chan_so.cau_mau): so dong + tong, ty le toan bang, dat / khong dat theo nguon nguong, xep hang.
        if isinstance(result, list) and result and not (analysis_text or '').strip():
            try:
                from app.ai.khung_tra_loi import cau_du_phong
                analysis_text = cau_du_phong(result, _nd, locale)
                logger.info('Synthesis khong kha dung -> dung tom tat co ban')
            except Exception as e:
                logger.warning('Fallback summary that bai: %s', _safe_err(e, request, authorization, context))
        if _kq_pt and not _pt_qua_llm:
            # B65-3: cau tra loi khong qua LLM (tat dinh / du phong) -> khoi du bao do ma tinh dat thang vao, khong mat
            try:
                from app.ai.synthesis import khoi_phep_tinh
                _pt_txt = khoi_phep_tinh(_kq_pt, locale)
                if _pt_txt:
                    analysis_text = ((analysis_text or "").rstrip() + "\n\n" + _pt_txt).strip()
            except Exception as e:  # noqa: BLE001
                logger.warning("[PhepTinh] khong noi duoc khoi ket qua: %s", type(e).__name__)
        if _lenh_ng and _lenh_ng.get("loai") == "dat" and _xn_ng:
            # B65-3b: lenh nguong kem ky / nha may moi -> sau truy van: xac nhan da luu + phan dem do MA tinh tren bang
            # moi (nhan_dinh cua luot da dung nguong nay), roi moi den loi LLM — so dem khong phu thuoc LLM.
            try:
                from app.ai import nguong_gia_dinh as _ngd2
                _txt_ng2 = ""
                if isinstance(result, list) and result and isinstance(_nd, dict):
                    _txt_ng2 = _ngd2.tra_loi_bang(result, _nd, [x["chi_so"] for x in _lenh_ng.get("muc") or []],
                                                  locale,
                                                  bool(locals().get("_bi_cat", False)))
                analysis_text = "\n\n".join(p for p in (_xn_ng, _txt_ng2, (analysis_text or "").strip()) if p)
                kiem_so.ghi_nguon(van_ban=_xn_ng)
            except Exception as e:  # noqa: BLE001
                logger.warning("[NguongGiaDinh] khong noi duoc phan dem: %s", type(e).__name__)


        if _unchecked_note and isinstance(result, list) and result:
            kiem_so.ghi_nguon(van_ban=_unchecked_note)
            analysis_text = ((analysis_text or "").rstrip() + "\n\n" + _unchecked_note).strip()

        debug_payload = None
        if isinstance(context, dict) and context.get("debug") is True:
            try:
                if not isinstance(locals().get("semantic_plan"), dict):
                    # E312: no resolver fallback. The debug plan comes from this
                    # turn's schema tool plan when one was chosen.
                    semantic_plan = None
                    if isinstance(tool_plan, dict) and tool_plan.get("entity"):
                        from app.planner import tool_selector as _tool_selector_dbg
                        semantic_plan = _tool_selector_dbg.to_semantic_plan(tool_plan, user_input or "")
                if not isinstance(locals().get("execution_plan"), dict):
                    execution_plan = planner.decision_engine.decide(semantic_plan)
                # QueryBuilder enriches template fields; decision engine already runs it,
                # but keep this defensive in case wiring changes.
                debug_payload = {
                    "semantic": {
                        "intent": semantic_plan.get("intent"),
                        "entity": semantic_plan.get("entity"),
                        "params": semantic_plan.get("params"),
                    },
                    "execution_plan": {
                        "entity": execution_plan.get("entity"),
                        "action": execution_plan.get("action"),
                        "group_by": execution_plan.get("group_by"),
                        "metrics": execution_plan.get("metrics"),
                        "template_id": execution_plan.get("template_id"),
                        "type": execution_plan.get("type"),
                        "method": execution_plan.get("method"),
                        "endpoint": execution_plan.get("endpoint"),
                        "provides": execution_plan.get("provides"),
                    },
                }

                # Surface planner internal debug if available (env-gated in planner).
                if isinstance(planner_response, dict) and planner_response.get("_debug") is not None:
                    debug_payload["planner"] = planner_response.get("_debug")
            except Exception as _:
                debug_payload = {"error": "debug_plan_failed"}

        # -----------------------
        # 3️⃣ Adapter / Proxy (optional)
        # -----------------------
        # Chat backend integration may be unavailable in test environments;
        # provide a minimal stub instead of failing.
        chat_backend = {"stub": True, "echo": user_input}

        # -----------------------
        # 4️⃣ Return structured response
        # -----------------------
        response_content = {
            "user_input": user_input,
            "intent": intent,
            "decision": decision,
            "planner_result": {"data": result, "count": (result_count if result_count is not None else len(result))},
            "chat_backend": chat_backend,
            "session_id": session_id,
            # Frontend renders chat_text as a text bubble above the table when rows exist.
            "chat_text": analysis_text or "",
        }
        # MUSE-35-G2 carry-through only: the per-run parts of a multi-metric answer reach _analyze_chinh
        # through planner_result, so the single table block can be expanded there into one table per run.
        if isinstance(locals().get("_multi_parts_mm"), list) and _multi_parts_mm:
            response_content["planner_result"]["_multi_parts"] = _multi_parts_mm

        # Cau vua hoi so lieu vua doi bieu do ("san luong hom nay theo line, ve
        # bieu do cot"): kem luon lenh ve de client nao cung dung duoc, khong chi
        # frontend rieng cua Sun.
        # 1B.5: the LLM's khung.hien_thi.bieu_do decides (no chart regex on the text)
        _kh_dp = tool_selector.khung_luot() if tool_selector.ENABLED else None
        _bd_dp = ((_kh_dp.get("hien_thi") or {}).get("bieu_do")) if isinstance(_kh_dp, dict) else None
        if _bd_dp and isinstance(result, list) and result:
            _spec = _build_chart_spec(result, user_input, ctype=_bd_dp)
            if _spec and isinstance(decision, dict):
                decision["viz"] = "chart"
                decision["chart_spec"] = _spec

        # B98 + B101 (chu SP 21/10): thu cac phan cua cau tra loi cho moi nhanh (LLM, tat dinh, du phong, bang rong);
        # khung_tra_loi.lap_payload lap MOT cho (xem _analyze_chinh). Trinh tu: KHUNG (chi so · nha may · ky, do ma
        # dung) -> [cau mac dinh ky] -> [ghi chu doi nghia so] -> cau tra loi chinh -> khoi ghi chu ℹ️/⚠️ -> 🕒 + bo loc.
        from app.ai import khung_tra_loi as _ktl
        _vi_tl = ktl.ngon_ngu(locale) == 0  # chi cho data_notes (vi/en)
        _mac_dinh_ky = None
        _truoc_chinh: list = []
        _ghi_chu_tl: list = []
        _cuoi_tl: list = []
        _khung_tl = None

        # Range guardrail note: the user asked for more history than one query may sweep.
        td = planner_response.get("time_defaulted") if isinstance(planner_response, dict) else None
        if td:
            note_td = ktl.cau("mac_dinh_ky", locale, tu=td["from"], den=td["to"])
            kiem_so.ghi_nguon(van_ban=note_td)  # B65-2: ghi chu do ma gan -> so co nguon
            _mac_dinh_ky = note_td
            response_content["time_defaulted"] = {"from": td.get("from"), "to": td.get("to")}
            response_content["_time_note"] = note_td
            response_content["time_note_first"] = True

        rc = planner_response.get("range_clamped") if isinstance(planner_response, dict) else None
        if rc:
            note = ktl.cau("cat_pham_vi", locale, thang=rc["months"], tu=rc["applied_from"], den=rc["applied_to"], yeu_cau=rc["requested_from"])
            kiem_so.ghi_nguon(van_ban=note)  # B65-2: so thang toi da / ngay do ma gan
            _truoc_chinh.append(note)  # doi pham vi cua con so -> dat truoc cau tra loi chinh

        # KHOAN-GAN-NHAT (GS E249): the turn asked for the nearest day WITH DATA —
        # name that day before the main answer, in the same slot as the range notes.
        _latest_day = planner_response.get("latest_day_with_data") if isinstance(planner_response, dict) else None
        if isinstance(_latest_day, dict) and _latest_day.get("day"):
            _latest_day_note = ktl.cau("nearest_day_with_data", locale, day=_latest_day["day"])
            kiem_so.ghi_nguon(van_ban=_latest_day_note)
            _truoc_chinh.append(_latest_day_note)
            response_content["latest_day_with_data"] = {"day": _latest_day["day"]}

        # 4.5 G3: a resolved shift frame narrows the figures, so the frame
        # note goes before the main answer, in the same slot as range notes.
        _note_ca = (tool_plan or {}).get("shift_frame_note") if isinstance(tool_plan, dict) else None
        if _note_ca:
            kiem_so.ghi_nguon(van_ban=_note_ca)
            _truoc_chinh.append(_note_ca)

        # B55a: ghi chu ho so ("Chuyen cua ban: RA01") — chi khi bang rong ("Chua co du lieu ... TMS") de nguoi dung
        # biet Sun da loc theo ho so; co dong thi canh bao du lieu ben duoi da du.
        if _ho_so.get("ghi_chu") and not (isinstance(result, list) and result):
            _ln_cn = ["ℹ️ " + _g_cn[ktl.ngon_ngu(locale)] for _g_cn in _ho_so["ghi_chu"]]
            kiem_so.ghi_nguon(van_ban=_ln_cn)  # B65-2: ghi chu ho so do ma gan
            _ghi_chu_tl.extend(_ln_cn)

        _ep_tl = locals().get("execution_plan")
        _plan_tl = _ep_tl if isinstance(_ep_tl, dict) else (decision if isinstance(decision, dict) else {})
        _fs_tl = _plan_tl.get("filters") if isinstance(_plan_tl.get("filters"), dict) else {}
        if isinstance(result, list):
            # Dong KHUNG cho MOI cau tra loi co du lieu (ke ca bang rong): ky = nhan tu from/to da chay, khong LLM
            if _empty_in_90_days:
                _khung_tl = None  # rong ca 90 ngay: chi cau co dinh, khong khung (khung in ngay cua so)
            elif isinstance(_latest_day, dict) and _latest_day.get("day"):
                # KHOAN-GAN-NHAT: bang chi co 1 ngay -> khung hep ve ngay do thay vi cua so 90 ngay da tim.
                _latest_day_plan = dict(_plan_tl)
                _latest_day_filters = dict(_fs_tl)
                _latest_day_filters["from"] = _latest_day_filters["to"] = _latest_day["day"]
                _latest_day_plan["filters"] = _latest_day_filters
                _khung_tl = _khung_tu_ke_hoach(_latest_day_plan, locale)
            else:
                _khung_tl = _khung_tu_ke_hoach(_plan_tl, locale)
            # "Bộ lọc đã dùng" giu dung pham vi cu (chi cau bang rong — B09d2d); cau co so da co khoi nguon (source
            # block: nha may / ky / pham vi) nen khong them dong trung. Co thi luon o CUOI.
            _bl_tl = _dong_bo_loc(_plan_tl, locale).strip() if not result else ""
            if _bl_tl and not _empty_in_90_days:
                _cuoi_tl.append(_bl_tl)

        # G3.4 / G3.5: bang bi cat vi cham tran trang, so lay tu cache da cu.
        # Gan co dinh, khong qua LLM, de nguoi dung luon thay.
        if isinstance(result, list) and result:
            try:
                from app.adapters import data_notes
                from app.planner import time_expressions as _te_mod
                _open_dn = _te_mod.is_open({"to": str(_fs_tl.get("to") or "")[:10]}) if _fs_tl.get("to") else True
                _dnp = data_notes.warnings_phan(_vi_tl, _open_dn, lang=locale)
                _dn = _dnp["dau"] + _dnp["canh_bao"] + _dnp["tuoi"] + _dnp["ghi_chu"]
                if _dn:
                    kiem_so.ghi_nguon(van_ban=_dn)  # B65-2: canh bao du lieu (so trang, gio lay) do ma gan
                    _truoc_chinh = _dnp["dau"] + _truoc_chinh   # H74: doi nghia ca con so -> truoc so
                    _ghi_chu_tl.extend(_dnp["canh_bao"] + _dnp["ghi_chu"])
                    _cuoi_tl = _dnp["tuoi"] + _cuoi_tl
                    # B54s: bo "path" (URL MES noi bo 172.16.x) — client chi can so trang + ly do.
                    response_content["data_warnings"] = _truncated_public(data_notes.snapshot()["truncated"])
                    logger.info("[CanhBaoDuLieu] %s", " | ".join(_dn))
            except Exception as e:
                logger.warning("Canh bao du lieu that bai: %s", _safe_err(e, request, authorization, context))
            # B54a1: chep nguon so lieu ra day vi contextvar chi con song trong endpoint; middleware build_blocks
            # chay sau, doc tu response_content["data_source"] chu khong doc contextvar.
            try:
                from app.adapters import data_notes
                _snap_src = data_notes.snapshot()
                response_content["data_source"] = {
                    "origins": _snap_src.get("origins") or [],
                    "snapshot_date": _snap_src.get("snapshot_date") or None,
                    "oldest_fetch": _snap_src.get("oldest_fetch"),
                    "truncated": _truncated_public(_snap_src.get("truncated")),
                }
            except Exception as e:
                logger.warning("Ghi nguon du lieu that bai: %s", _safe_err(e, request, authorization, context))

        # KHOAN-NGUON-LECH (A)+(B): the actual run path is template prod.stat.* (/productionOrder/search)
        # for tool san_luong -> source "actuals per production order". The snapshot is stored only when
        # the period is ONE day (from == to), so the diff note only compares the same production day;
        # a multi-day period still states its source.
        if (isinstance(result, list) and result and isinstance(tool_plan, dict)
                and tool_plan.get("tool") == "san_luong"
                and isinstance(decision, dict) and str(decision.get("template_id") or "").startswith("prod.stat.")):
            _filters_order = decision.get("filters") if isinstance(decision.get("filters"), dict) else {}
            _from_order = str(_filters_order.get("from") or "")[:10]
            _to_order = str(_filters_order.get("to") or "")[:10]
            _source_order, _diff_order = await _production_source_note(
                session_id, str(_filters_order.get("factoryCode") or ""), _from_order if _from_order and _from_order == _to_order else "",
                _SOURCE_PRODUCTION_ORDER, _lines_by_code(result), locale)
            if _source_order:
                _truoc_chinh.append(_source_order)
            if _diff_order:
                _ghi_chu_tl.append(_diff_order)

        # Cau chinh giu trong chat_text; cac phan khac lap o MOT cho (khung_tra_loi.lap_payload trong _analyze_chinh,
        # SAU tang chan so — chan / viet lai chi ap len cau chinh, khung + ghi chu khong bao gio bi thay mat).
        response_content[_ktl.KHOA_PHAN] = {"khung": _khung_tl, "mac_dinh_ky": _mac_dinh_ky,
                                            "truoc_chinh": _truoc_chinh, "ghi_chu": _ghi_chu_tl, "cuoi": _cuoi_tl}

        # Surface the rewrite so the UI/debug can show how the follow-up was understood
        if effective_input != user_input:
            response_content["rewritten_input"] = effective_input
        
        # Add insights if generated
        if insights:
            response_content["insights"] = insights
        
        # Add debug info if requested
        if debug_payload is not None:
            response_content["debug"] = debug_payload
        
        return JSONResponse(content=response_content)
    
    except Exception as e:
        # Mot ma duy nhat cho client: ma cua meter — analyze() ghi de body.request_id bang ma nay, va lich su /
        # feedback / request_log cung khoa theo ma nay. Goi truc tiep (khong qua meter) thi lui ve rid middleware.
        try:
            from app.usage import meter as _meter
            rid = (_meter.current_request() or {}).get("request_id")
        except Exception:
            rid = None
        rid = rid or getattr(request.state, "request_id", None)
        _l = locals()
        _ctx_log = _l.get("context") if isinstance(_l.get("context"), dict) else None
        if isinstance(e, _auth_plan.LOI_KHAI_BAO):
            # BAI 54 v5b (LOI-1): MOT chu anh xa loi khai bao (cong vao / giua luot / duong planner deu noi len toi
            # day): token hong -> no_permission, chua khai / tron -> 500. Khong phan loai theo chu cua thong diep.
            _da = _l.get("_da_luu_cau")
            return await _tra_loi_loi_khai_bao(
                e, request=request, auth_api=authorization, context=_ctx_log, request_id=rid,
                locale=str(_l.get("locale") or "vi"), session_id=_l.get("session_id"), user_id=_l.get("user_id"),
                factory_code=_l.get("factory_code"), cau=_l.get("_cau_goc_luot") or _l.get("user_input"),
                _da_luu_cau=_da if isinstance(_da, dict) else {"v": False})
        _log_scrubbed_exception("ERROR in /analyze", e, request, authorization, _ctx_log, request_id=rid)
        # msg chi dung de PHAN LOAI nhanh, khong bao gio vao body: thong diep httpx mang URL day du (host noi bo
        # 172.16.x, duong dan API MES). Client nhan cau chung co dinh + request_id; chi tiet da che o log.
        msg = str(e) or e.__class__.__name__
        # If the LLM/model is still loading or returning 503, surface a 503 with small Retry-After
        if "loading model" in msg.lower() or "503" in msg or "unavailable" in msg.lower():
            return JSONResponse(
                status_code=503,
                content={"error": "llm_unavailable", "detail": _PUBLIC_ERROR_DETAIL["llm_unavailable"],
                         "request_id": rid},
                headers={"Retry-After": "2"},
            )
        if isinstance(e, httpx.TimeoutException) or "readtimeout" in msg.lower() or "timed out" in msg.lower():
            return JSONResponse(
                status_code=504,
                content={"error": "upstream_timeout", "detail": _PUBLIC_ERROR_DETAIL["upstream_timeout"],
                         "request_id": rid},
            )
        return JSONResponse(status_code=500, content={"error": "internal_error",
                                                      "detail": _PUBLIC_ERROR_DETAIL["internal_error"],
                                                      "request_id": rid})


# Cau co dinh tra client cho tung loai loi (giu khoa "detail" cho FE cu). Khong ghep str(e) vao day.
# B106 sua 2: bang cau nam o response_blocks (tang hop dong khoi) de /history dung CUNG cau khi ep bat bien ma khong
# import app.app; ten _PUBLIC_ERROR_DETAIL o day giu nguyen.
from app.response_blocks import PUBLIC_ERROR_DETAIL as _PUBLIC_ERROR_DETAIL  # noqa: E402


def _blocks_loi_noi_bo(locale: str) -> list:
    """B106: khoi cua phan hoi loi noi bo (che bi mat hong, dung khoi hong) — notice internal_error + khoi text mang
    cau co dinh, qua cung bat bien bao_dam_khoi_text nhu moi phan hoi. Cau lay tu _PUBLIC_ERROR_DETAIL (chi co ban
    vi; en / ko chua co ban dich duyet san nen dung chung cau vi, khong tu dich). Cung khoi voi nhanh du phong cua
    response_blocks.bao_dam_co_chu (cung notice_loi_noi_bo)."""
    from app.response_blocks import bao_dam_khoi_text, notice_loi_noi_bo

    return bao_dam_khoi_text([notice_loi_noi_bo()], "", locale)


def _ctx_user_id(ctx) -> str | None:
    """Chu phien lay tu context: userId (khoa trong tai lieu FE) truoc, user_id sau. Moi cho (tao phien,
    link CSV, luu lich su) phai dung ham nay — lech thu tu thi link tai ve tro sang nguoi khac va luon 404."""
    if not isinstance(ctx, dict):
        return None
    # Khoa dau chi la khoang trang / ky tu vo hinh thi xet khoa sau (khong de "   " hay ZWSP chiem cho email that).
    for k in ("userId", "user_id"):
        v = ctx.get(k)
        if isinstance(v, str) and not _blank_text(v):
            return v
    return None


def _blank_text(s: str) -> bool:
    """Rong theo mat nguoi: chi gom khoang trang + ky tu vo hinh. str.strip() khong bo ZWSP/BOM/word joiner
    (loai Cf) nen "\\u200b" lot qua thanh mot chu phien rieng ma FE khong bao gio go lai duoc."""
    return all(ch.isspace() or unicodedata.category(ch) in ("Cf", "Cc", "Zs", "Zl", "Zp") for ch in s)


# ---------------------------------------------------------------------------
# Lop boc /analyze: do token, ghi nhat ky, chuan hoa khoi hien thi
# ---------------------------------------------------------------------------
def _api_channel(authorization: str | None) -> str:
    """Kenh goi: key cua MES hay key noi bo (de bao cao tach nguon)."""
    key = (authorization or "").split(" ", 1)[-1].strip()
    if key.startswith("mes-"):
        return "mes"
    return "internal" if key else "unknown"


def _truncated_public(items) -> list:
    """Muc 'bang bi cat' an toan de dua ra body: chi so trang + ly do, khong co path (URL MES noi bo)."""
    out = []
    for t in (items or []):
        if isinstance(t, dict):
            out.append({"pages": t.get("pages"), "total_pages": t.get("total_pages"), "reason": t.get("reason")})
    return out


def _request_secrets(request: Request | None, authorization: str | None, body_ctx: dict | None) -> list:
    """Moi gia tri bi mat ma request nay co the cham toi: API key, token MES nguoi hoi (moi ten khoa), token dich vu,
    khoa Groq. Doc env tai cho, khong giu lai, khong ghi log."""
    from app.adapters import mes_token as _mt
    cands: list = [authorization]
    try:
        cands.append(request.headers.get("x-mes-token") if request is not None else None)
    except Exception:
        pass
    if isinstance(body_ctx, dict):
        cands += _mt.gia_tri_token_ctx(body_ctx) + [body_ctx.get("token")]
        # moi khoa ten bi mat (_SECRET_KEYS) -> che theo gia tri, khong chi theo ten
        cands += [v for k, v in body_ctx.items() if _mt.la_khoa_bi_mat(k)]
    for name in _mt.DICH_VU_TOKEN_ENV + ("GROQ_API_KEY", "DW_READER_PASSWORD", "ADMIN_API_KEY"):
        cands.append(os.getenv(name))
    cands += [k for k in (os.getenv("GROQ_API_KEYS") or "").split(",")]
    # Moi API key hop le (khong chi key cua request nay): loi co the in key khac lay tu settings/env.
    cands += [k for k in (os.getenv("API_KEYS") or "").split(",")]
    try:
        cands += list(settings.API_KEYS or [])
    except Exception:
        pass
    # Mat khau DSN DB chinh / Redis / kho (secret_values bo gia tri < 8 ky tu; log dung _dsn_passwords day du).
    cands += _dsn_passwords()
    return _mt.secret_values(*cands)


_DSN_ENV_NAMES = ("DATABASE_URL", "REDIS_URL", "DW_READ_DSN")
# Mat khau <= 3 ky tu khong che theo gia tri: "abc" gap khap noi trong log, che bua thi log vo nghia.
_DSN_PW_MIN_LEN = 4


def _dsn_passwords() -> list:
    """Mat khau THAT cua cac DSN cau hinh, dai truoc ngan sau. Che theo gia tri vi thu vien in nguyen DSN trong
    str(e) (SQLAlchemy "Could not parse SQLAlchemy URL from string '<DSN>'") va mau khong biet chac '@' nao la
    ranh gioi khi user la email (me@corp) hay mat khau co '@'. urlsplit tach userinfo o '@' CUOI, mat khau sau ':'
    dau -> dung cho ca hai ca. Doc env tai cho, khong giu lai."""
    from urllib.parse import unquote as _uq, urlsplit as _us
    out: set = set()
    for name in _DSN_ENV_NAMES:
        dsn = (os.getenv(name) or "").strip()
        if "://" not in dsn:
            continue
        pws = []
        try:
            pws.append(_us(dsn).password)
        except Exception:  # DSN hong (vd cong khong phai so) van khong duoc lam hong nhanh log loi
            pass
        # urlsplit cat netloc o '#'/'?' -> mat khau tho "a@b#c" chi con "a"; SQLAlchemy lai lay ca "a@b#c".
        # Tach tay them: netloc toi '/' dau (khong co '@' thi lui ve ca chuoi: mat khau co '/'),
        # userinfo toi '@' cuoi, mat khau sau ':' dau.
        rest = dsn.split("://", 1)[1]
        head = rest.split("/", 1)[0]
        if "@" not in head:
            head = rest
        userinfo = head.rpartition("@")[0]
        if ":" in userinfo:
            pws.append(userinfo.partition(":")[2])
        for pw in pws:
            if not pw:
                continue
            # Ca ban ma hoa %xx (nam trong DSN/log) lan ban giai ma (driver dung, co the in ra).
            for v in (pw, _uq(pw)):
                if len(v) >= _DSN_PW_MIN_LEN:
                    out.add(v)
    return sorted(out, key=len, reverse=True)


# Du phong cho DSN KHONG nam trong env (vd DSN nguoi van hanh go tay, DSN thu vien tu dung): che theo MAU.
# Mat khau keo toi '@' CUOI cua netloc (lookahead: khong con '@' truoc '/' hay khoang trang) -> mat khau
# co '@' / user dang email deu che het; '?'/'#' coi la mot phan mat khau nhu SQLAlchemy (che thua con hon lo).
# Moi doan gioi han do dai: chuoi dai lap "a://b:c" khong quet bac 2. Chon regex thay vi urlsplit tung ung vien:
# van phai co regex de tim ung vien trong van ban tu do, urlsplit lai cat sai o '#'/'?'.
_DSN_PW_RE = re.compile(r"(\b[A-Za-z][A-Za-z0-9+.\-]{0,30}://[^:/?#\s]{0,256}:)([^/\s]{1,256})(@)"
                        r"(?![^@/\s]{0,256}@)")


def _scrub_log_text(s: str, request: Request | None = None, authorization: str | None = None,
                    body_ctx: dict | None = None) -> str:
    """Che bi mat trong chuoi sap ghi log. Khong bao gio nem loi (goi ngay trong nhanh xu ly loi cua nguoi dung);
    che hong thi tra cau thay the, khong tra ban tho."""
    try:
        from app.adapters import mes_token as _mt
        if isinstance(s, (bytes, bytearray)):
            s = bytes(s).decode("utf-8", "replace")
        # Gop roi xep dai truoc: gia tri A la chuoi con cua B thi thay B truoc, khong de lai duoi cua B.
        secrets = set(_request_secrets(request, authorization, body_ctx if isinstance(body_ctx, dict) else None))
        secrets.update(_dsn_passwords())
        s = _mt.scrub_secrets(str(s), sorted(secrets, key=len, reverse=True))
        return _DSN_PW_RE.sub(lambda m: m.group(1) + _mt.MASK + m.group(3), s)
    except Exception:
        return "(khong che duoc, bo qua chi tiet)"


def _safe_err(e: BaseException, request: Request | None = None, authorization: str | None = None,
              body_ctx: dict | None = None) -> str:
    """Thong diep loi DA CHE de ghi log canh bao. Loi asyncpg/httpx/redis in nguyen DSN, URL ?token=, khoa API;
    log container ai van hanh cung doc duoc. Che hong thi chi tra loai loi, khong bao gio tra ban tho."""
    try:
        msg = "%s: %s" % (e.__class__.__name__, e)
    except Exception:  # __str__ cua loi tu nem loi
        return e.__class__.__name__
    return _scrub_log_text(msg, request, authorization, body_ctx)


def _err_kind(e: BaseException) -> str:
    """Chi ten loai loi, cho log loi ket noi/cau hinh DB va Redis: str(e) cua SQLAlchemy/asyncpg/redis co the
    in nguyen DSN kem mat khau; che theo gia tri/mau van co ca lot -> o cac cho nay khong ghi thong diep."""
    try:
        return type(e).__name__
    except Exception:
        return "Exception"


def _safe_rid(v) -> str:
    """Ma request dua vao dong log: x-request-id do client gui la chuoi tuy y -> bo xuong dong/ky tu dieu khien
    (gia dong log) va cat ngan."""
    s = "" if v is None else str(v)
    return "".join(ch for ch in s if ch.isprintable() and not ch.isspace())[:64] or "-"


def _log_scrubbed_exception(label: str, e: BaseException, request: Request | None, authorization: str | None,
                            body_ctx: dict | None, request_id: str | None = None) -> None:
    """Ghi loi kem traceback DA CHE bi mat. Thong diep loi httpx mang nguyen URL (?token=..., 172.16.x) va
    log container doc duoc boi nguoi van hanh -> khong ghi ban tho. Che hong thi chi ghi loai loi.

    Dong dau mang request_id (ma tra cho client trong body) VA rid middleware (header x-request-id / access log):
    nguoi dung gui ma nao cho ho tro thi grep ra dung dong loi nay."""
    import traceback as _tb
    try:
        mid = getattr(request.state, "request_id", None) if request is not None else None
    except Exception:
        mid = None
    head = "%s request_id=%s rid=%s" % (label, _safe_rid(request_id or mid), _safe_rid(mid))
    try:
        txt = "".join(_tb.format_exception(type(e), e, e.__traceback__))
        logger.error("%s\n%s", head, _scrub_log_text(txt, request, authorization, body_ctx))
    except Exception:
        logger.error("%s: %s (khong che duoc thong diep, bo qua chi tiet)", head, e.__class__.__name__)


def _scrub_response(payload: dict, request: Request | None, authorization: str | None, body_ctx: dict | None,
                    locale: str = "vi") -> dict:
    from app.adapters import mes_token as _mt
    try:
        return _mt.scrub_secrets(payload, _request_secrets(request, authorization, body_ctx))
    except Exception as e:
        # Che hong thi KHONG tra payload goc (co the mang token): tra ban toi thieu chi gom cau co dinh. B106: blocks
        # qua bat bien (notice + khoi text) — truoc day blocks [] -> bong bong trang + lich su luu content rong.
        logger.warning("Che bi mat response that bai: %s", e.__class__.__name__)
        return {"error": "internal_error", "detail": _PUBLIC_ERROR_DETAIL["internal_error"],
                "request_id": payload.get("request_id"),
                "response_version": payload.get("response_version"), "blocks": _blocks_loi_noi_bo(locale)}


@app.post("/analyze")
@limiter.limit(f"{settings.RATE_LIMIT}/minute")
async def analyze(request: Request, authorization: str | None = Header(None)):
    """Endpoint chat chinh. Xem docs/huong-dan-FE-tich-hop-Sun.md cho hop dong du lieu.
    B68b: cung (sid, user, cau hoi) gui dup trong vai giay -> chi chay mot lan, luot sau nhan lai payload."""
    from app.chong_gui_dup import chay_chong_dup, van_tay_ngu_canh
    sid = cau = None
    user = None
    loc = "vi"
    vt = ""
    try:
        require_bearer(authorization)  # chua xac thuc thi khong dedupe (de _analyze_chinh tra loi nhu cu)
        _b = await request.json()
        _c = (_b.get("context") or {}) if isinstance(_b, dict) else {}
        if isinstance(_c, dict) and isinstance(_b.get("input"), str):
            sid = _c.get("session_id") or _c.get("sessionId")
            user = _ctx_user_id(_c)
            cau = _b["input"]
            # B112-FIX (B68): the dedup locale is derived from this request only
            # (question + declared locale), never from stored session context.
            # Reading stored context here would touch another user's session
            # before session ownership is checked. The final locale, which may
            # use the previous turn's locale, is decided only inside
            # _analyze_impl, after the ownership check. Two copies of the same
            # request therefore always get the same dedup locale.
            _cau_chuan = unicodedata.normalize("NFC", cau) if isinstance(cau, str) else cau
            loc = _effective_locale(_cau_chuan, str(_c.get("locale") or "vi"))
            # Moi dau vao khac lam doi ket qua (nha may, locale, token/quyen MES, ten_goi...) phai vao khoa dup,
            # neu khong luot DJVN / token Y nhan lai ket qua cua luot TMS / token X (B68b vong 2).
            # Phan ngoai context cua body (neu FE gui them) cung tinh.
            _ngoai = {k: v for k, v in _b.items() if k not in ("input", "context")}
            vt = van_tay_ngu_canh(_c, loc, *(request.headers.getlist("x-mes-token") or [None]),
                                  authorization, van_tay_ngu_canh(_ngoai) if _ngoai else "")
    except Exception:
        sid = cau = None
    return await chay_chong_dup(sid, user, cau, loc, lambda: _analyze_chinh(request, authorization), ngu_canh=vt)


def _payload_is_clarify(payload) -> bool:
    # E214: True when the payload is an ask-back answer, from the signals the
    # payload already carries: intent clarify (ask_back, DmClarify, ScanClarify,
    # dem_serial HoiLai, ca_nhan, multi_metric...), decision mode clarify, a
    # non-empty missing slot, or a needs_period / needs_factory flag (the
    # factory ask-back dict carries neither intent nor missing).
    if not isinstance(payload, dict):
        return False
    _intent = payload.get("intent")
    if isinstance(_intent, dict) and str(_intent.get("intent") or "") == "clarify":
        return True
    _decision = payload.get("decision")
    if isinstance(_decision, dict) and str(_decision.get("mode") or "") == "clarify":
        return True
    if payload.get("missing"):
        return True
    return bool(payload.get("needs_period") or payload.get("needs_factory"))


async def _analyze_chinh(request: Request, authorization: str | None = Header(None)):
    # E904 (choice A): the turn's day-start reset lives in this finally, so
    # it runs after the body's lap_payload (which still reads the turn's
    # anchor through dong_khung/ky_con_chay_sx) and on every error exit.
    try:
        return await _analyze_chinh_body(request, authorization)
    finally:
        _reset_turn_day_start(request)


async def _analyze_chinh_body(request: Request, authorization: str | None = Header(None)):
    import json as _json
    from app.usage import meter
    from app.response_blocks import RESPONSE_VERSION, answer_kind, bao_dam_co_chu, bao_dam_khoi_text, build_blocks

    from datetime import datetime as _dt
    _started_at = _dt.utcnow()
    ctx = meter.start_request(channel=_api_channel(authorization))
    from app.adapters import data_notes
    data_notes.begin()
    # B65-2 tang 7: nguon so cua cau tra loi (rows / nhan dinh / ghi chu) — cac nhanh ghi vao, cuoi ham kiem
    kiem_so.begin()
    # B65-3b: nguong gia dinh cua luot truoc khong duoc sot sang luot nay (nhanh nao chua doc ngu canh -> khong co)
    from app.ai import nhan_dinh as _nd_luot
    _nd_luot.dat_nguong_luot(None)
    status = 200
    # BAI 54: CUA VAO DUY NHAT cua yeu cau /analyze gan token NGUOI HOI (tu context cua chinh yeu cau) cho moi giai doan
    # sau (semantic / decision / planner / adapter, ke ca ke hoach "noop" -> POST /report). Moi luot MES lay token qua
    # auth_plan.token_nguoi_hoi, khong cho nao phai chep plan["auth"] sang plan con.
    try:
        _body_nh = await request.json()
        _ctx_nh = _body_nh.get("context") if isinstance(_body_nh, dict) else None
    except Exception:  # noqa: BLE001 — body hong: _analyze_impl tu tra loi nhu cu
        _ctx_nh = None
    # BAI 54 v3: CUNG helper vao/ra voi Planner.execute (auth_plan.nguoi_hoi); body hong -> _ctx_nh None -> khai
    # "khong token" (yeu cau van di qua cua vao, khong phai chua khai).
    from app.adapters import auth_plan as _auth_plan_nh
    from app.planner import turn_record as _turn_record
    _turn_record.begin()

    async def _save_turn(payload_s, swallowed=False):
        # 1B.4: THE single save of the session state for this turn (normal exit and stray-error exit)
        try:
            return await _turn_record.save(payload_s, swallowed_declaration_error=swallowed)
        except _auth_plan.LOI_KHAI_BAO:  # BAI 54 R4: a declaration error surfaces, never swallowed here
            raise
        except Exception as e:  # noqa: BLE001 — a failed save never breaks the answer
            logger.warning("[TurnRecord] skipped: %s", type(e).__name__)
            return None
    _nuot = None
    try:
        with _auth_plan_nh.nguoi_hoi(_ctx_nh):
            raw = await _analyze_impl(request, authorization)
            # BAI 54 v7: loi khai bao nem trong luot ma bi nuot (bat ky duong doc / except nao) -> van la cau tra loi loi
            # khai bao: so loi nam tren CHINH doi tuong khai bao cua luot, khong phu thuoc ma goi.
            _nuot = _auth_plan_nh.loi_khai_bao_bi_nuot()
            if _nuot is not None:
                raw = await _tra_loi_loi_khai_bao(
                    _nuot, request=request, auth_api=authorization,
                    context=_ctx_nh if isinstance(_ctx_nh, dict) else None, request_id=ctx.get("request_id"),
                    locale=str((_ctx_nh if isinstance(_ctx_nh, dict) else {}).get("locale") or "vi"),
                    session_id=None, user_id=None, factory_code=None, cau=None, _da_luu_cau={"v": True})
            elif _auth_plan_nh.token_rejected():
                raw = _rejected_token_answer(raw, str((_ctx_nh if isinstance(_ctx_nh, dict) else {}).get("locale")
                                                      or "vi"))
    except HTTPException as he:
        meter.finish_request(answer_kind="error", status_code=he.status_code, error_code="http_%s" % he.status_code)
        raise
    except _auth_plan.LOI_KHAI_BAO:
        raise
    except Exception:
        # B102b under 1B.4: a stray error leaving the turn (-> 500) still saves the context the planner settled
        # (factory, period, topic) at this same exit; a requester-declaration error saves nothing. Then re-raise.
        await _save_turn({})
        raise

    if isinstance(raw, JSONResponse):
        status = raw.status_code
        try:
            payload = _json.loads(raw.body.decode("utf-8"))
        except Exception:
            return raw
    elif isinstance(raw, dict):
        payload = raw
    else:
        return raw
    if not isinstance(payload, dict):
        return raw

    locale = "vi"
    body_ctx: dict = {}
    question = ""
    try:
        body = await request.json()
        body_ctx = ((body or {}).get("context") or {}) if isinstance(body, dict) else {}
        question = _sua_surrogate(str((body or {}).get("input") or ""))
        # B112-FIX: blocks / column_labels use the turn locale decided by
        # _analyze_impl (recorded on state after the ownership check); only
        # when it is absent (an error path that returned before that
        # decision) detect again without a previous locale, as before.
        _loc_state = getattr(getattr(request, "state", None), "locale_luot", None)
        if isinstance(_loc_state, str) and _loc_state in ktl.MA_NGON_NGU:
            locale = _loc_state
        else:
            locale = _effective_locale(question, str(body_ctx.get("locale") or "vi"))
    except Exception:
        pass
    session_id = payload.get("session_id") or ctx.get("session_id")

    # B65-2b L2: co KIEM_SO_CHAN bat -> cau LLM viet co so la duoc viet lai / thay cau mau TRUOC khi dung blocks
    # (blocks + lich su mang cau da chan). Co tat -> None, payload khong dung toi.
    # B98+B101 (S1 22/10): luc nay chat_text = CAU CHINH (duong co du lieu dat khung / ghi chu vao payload["_phan_tl"])
    # -> chan / viet lai / cau mau chi thay cau chinh; khung + ghi chu + bo loc lap SAU, o MOT cho (lap_payload).
    _chan = None
    if status < 400:
        try:
            from app.ai import chan_so
            _chan = await chan_so.xu_ly(payload, question, locale)
        except Exception as e:  # noqa: BLE001 — chan hong khong duoc lam vo cau tra loi
            logger.warning("[KiemSo] chan bo qua: %s", type(e).__name__)
            _chan = None
    try:
        from app.ai import khung_tra_loi as _ktl_lap
        _ktl_lap.lap_payload(payload)  # luon bo khoa noi bo, ke ca loi >= 400
    except Exception as e:  # noqa: BLE001 — lap hong: bo khoa noi bo, giu cau chinh
        logger.warning("[KhungTraLoi] lap bo qua: %s", type(e).__name__)
        payload.pop("_phan_tl", None)
        payload.pop("_time_note", None)

    if status < 400:
        try:
            # B106 sua 2: quy tac 5 DUOC BAO DAM o day (khong chi ghi log): sau build_blocks van khong co khoi text co
            # chu (LLM tra content rong — gpt-oss het max_tokens) -> nhu nhanh build_blocks hong khong chat_text.
            payload["blocks"] = bao_dam_co_chu(build_blocks(payload, locale=locale, session_id=session_id,
                                                            user_id=_ctx_user_id(body_ctx)),
                                               payload.get("chat_text"), locale)
        except Exception as e:  # khoi hien thi hong thi van tra cac truong cu
            logger.warning("Khong dung duoc blocks: %s", _safe_err(e, request, authorization, body_ctx))
            # B106: van qua bat bien — con chat_text thi no la cau tra loi (mat bang / bieu do, khong mat y); rong thi
            # notice internal_error + cau co dinh, khong de khoi text rong.
            _ct = str(payload.get("chat_text") or "").strip()
            payload["blocks"] = bao_dam_khoi_text([], _ct, locale) if _ct else _blocks_loi_noi_bo(locale)
    # B54 v2: SINGLE choke point for /analyze final blocks. This runs after BOTH the try branch
    # (build_blocks) and the except branch (bao_dam_khoi_text fallback) above, so a build_blocks
    # failure no longer bypasses the source guarantee. Inside finalize_analyze_blocks the
    # MUSE-35-G2 expansion runs first (single table block -> one table per successful run, in run
    # order; a failed run keeps its place as a text block with the existing error wording; all
    # other blocks stay untouched) and the source guarantee second, so expansion can neither
    # drop nor duplicate a source block. It runs BEFORE data_source is popped below, so a real
    # origin is kept when one is available. Non-list blocks (error responses without blocks)
    # are returned unchanged by the helper.
    _pr_mm = payload.get("planner_result") if isinstance(payload.get("planner_result"), dict) else {}
    _parts_mm = _pr_mm.pop("_multi_parts", None)
    if isinstance(payload.get("blocks"), list):
        from app.response_blocks import finalize_analyze_blocks

        payload["blocks"] = finalize_analyze_blocks(payload, payload["blocks"], _parts_mm, locale,
                                                    session_id, _ctx_user_id(body_ctx))
    # B109: nhan cot cua planner_result.data theo ngon ngu cua luot — MOT nguon (columns.NHAN), MOT cho gan (cua ra duy
    # nhat cua /analyze). Client ve bang tu planner_result.data (FE Sun) doc nhan nay, khong tu dung bang nhan thu hai.
    # Bang rong / khong cot nao co nhan -> khong them khoa (hop dong cu cua luot rong giu nguyen; client roi ve).
    _pr_nhan = payload.get("planner_result")
    if isinstance(_pr_nhan, dict):
        from app.columns import all_labels as _all_labels, nhan_cot as _nhan_cot, table_for_entity as _table_for_entity
        _label_decision = payload.get("decision") if isinstance(payload.get("decision"), dict) else {}
        _label_table = _table_for_entity(_label_decision.get("entity"))
        _nhan_luot = _nhan_cot(_pr_nhan.get("data"), locale, _label_table)
        if _nhan_luot:
            _pr_nhan["column_labels"] = _nhan_luot
            # B109C: labels for columns the client derives itself (aggregateRows:
            # month/total*/avg*), from the same backend table; the client merges
            # these under column_labels, so column_labels itself keeps its B109
            # contract (exactly the data keys, per-table labels for its table).
            _pr_nhan["derived_column_labels"] = _all_labels(locale, _label_table)
    # B54s: data_source chi la dau vao cho block source; da dung xong thi bo, khong de lot ra body.
    payload.pop("data_source", None)
    # B62b: ly do chi tiet cua loi chi cho meter (error_code), khong lot ra body / cache chong gui dup
    _ly_do = payload.pop("error_ly_do", None)
    payload["response_version"] = RESPONSE_VERSION
    payload["request_id"] = ctx.get("request_id")

    decision = payload.get("decision") if isinstance(payload.get("decision"), dict) else {}
    rows = ((payload.get("planner_result") or {}).get("data") or []) if isinstance(payload.get("planner_result"), dict) else []
    _ak = "error" if status >= 400 else answer_kind(payload)
    usage = meter.finish_request(
        answer_kind=_ak,
        entity=(str(decision.get("entity"))[:60] if decision.get("entity") else None),
        result_rows=len(rows) if isinstance(rows, list) else None,
        status_code=status,
        # B62c: error_code kem ly do token ("no_permission:token_het_han"); B70a: request_log khong co cot ly do ->
        # ghi "ca_chua_tach" vao error_code (answer_kind la abstain) de bao cao su dung dem duoc cau ca bi chan.
        error_code=(((str(payload.get("error")) + (":" + str(_ly_do) if _ly_do else ""))[:60]
                     if payload.get("error") else (
            "ca_chua_tach" if isinstance(payload.get("abstain"), dict)
            and payload["abstain"].get("reason") == "ca_chua_tach" else None))),
    )
    payload["usage"] = usage

    # MUSE-B108 v2: the rerun note is attached HERE, once, for every dict
    # answer of /analyze — after lap_payload and build_blocks, so chat_text
    # and blocks are both final. _analyze_impl only records the note on
    # request state (same pattern as locale_luot); no outlet of
    # _analyze_impl attaches it itself, so no answer can miss it and none
    # can get it twice (guarded by the rerun_note key). Answers that never
    # become a dict payload here (unparseable / non-dict raw, re-raised
    # HTTPException) cannot carry a chat_text note — see XONG.txt.
    try:
        _attach_state = getattr(request, "state", None)
        _attach_note = getattr(_attach_state, "rerun_note", None)
        _attach_question = getattr(_attach_state, "rerun_question", None)
    except Exception:
        _attach_note = _attach_question = None
    if isinstance(_attach_note, str) and _attach_note and isinstance(_attach_question, str) and _attach_question and not payload.get("rerun_note"):
        # E214: an ask-back ending carries NO rerun title and no rerun_note /
        # rerun_question keys; the understood part (the rerun question,
        # verbatim) prefixes the ask-back text instead. Any other ending
        # (data, chat without numbers...) keeps the B108 v2 title as before.
        if _payload_is_clarify(payload):
            _attach_head = ktl.cau("rerun_clarify_prefix", locale, cau=_attach_question)
        else:
            payload["rerun_note"] = _attach_note
            payload["rerun_question"] = _attach_question
            _attach_head = _attach_note
        _attach_chat = str(payload.get("chat_text") or "")
        payload["chat_text"] = (_attach_head + "\n\n" + _attach_chat) if _attach_chat else _attach_head
        _attach_blocks = payload.get("blocks")
        if isinstance(_attach_blocks, list):
            for _attach_block in _attach_blocks:
                if isinstance(_attach_block, dict) and _attach_block.get("type") == "text" and isinstance(_attach_block.get("content"), str):
                    _attach_block["content"] = (_attach_head + "\n\n" + _attach_block["content"]) if _attach_block["content"] else _attach_head
                    break
            else:
                _attach_blocks.insert(0, {"type": "text", "format": "markdown", "content": _attach_head})
    # B54s: che bi mat TRUOC khi luu lich su va tra ve — decision.auth.mes_token, token trong URL loi httpx...
    # Che o day (moi nhanh tra ve cua _analyze_impl deu di qua) thay vi va tung cho tao response.
    payload = _scrub_response(payload, request, authorization, body_ctx, locale)

    # B65-2 tang 7 (CHI GHI LOG): kiem so cua chat_text — SAU khi che bi mat de doan trich / cau hoi cat 80 ky tu
    # khong mang nua token; khong sua payload / chat_text / ma HTTP. Ket qua chi vao log + response_json (lich su).
    _kiem = None
    if status < 400:
        try:
            from app.adapters import mes_token as _mt_ks
            _bm_ks = _request_secrets(request, authorization, body_ctx)
            _kiem = kiem_so.ban_ghi(payload, question, request_id=ctx.get("request_id"), answer_kind=_ak,
                                    che_bi_mat=lambda s: _mt_ks.scrub_secrets(s, _bm_ks), chan=_chan)
        except Exception as e:  # noqa: BLE001 — tang log khong duoc lam vo cau tra loi
            logger.warning("[KiemSo] bo qua: %s", type(e).__name__)
            _kiem = None

    # 1B.4: THE single save point of the session state for this turn (every branch of _analyze_impl ends here)
    # B102b: an error answer (>= 400) after the planner settled its plan still saves the understood context, marked
    # "no rows yet" (no table written); turn_record.save saves nothing when no plan was noted.
    _rec = await _save_turn(payload, swallowed=_nuot is not None)
    # Lich su chat: luu nguyen van blocks de FE hien thi lai dung nhu luc hoi.
    if status < 400 and session_id:
        from app.history import record_exchange
        await record_exchange(
            session_id=session_id,
            user_id=_ctx_user_id(body_ctx),
            factory_code=body_ctx.get("factoryCode"),
            locale=locale, question=question, payload=payload,
            started_at=_started_at, request_id=ctx.get("request_id"), kiem_so=_kiem, turn_record=_rec,
        )
    # B112: backend tra locale DA QUYET cua luot de FE dung lai, khong tu doan lai.
    payload["locale"] = locale
    return JSONResponse(status_code=status, content=payload)


@app.get("/export/last-result.csv")
async def export_last_result(session_id: str, request: Request, user_id: str = Query(...), lang: str = Query("vi"),
                             authorization: str | None = Header(None), x_mes_token: str | None = Header(None)):
    """Tai bang ket qua gan nhat cua mot phien ve dang CSV (mo duoc bang Excel).

    Dung cung API key voi /analyze. Client goi bang fetch kem header Authorization
    roi tao file tai ve — khong dung the <a href> tron vi khong gui duoc header.
    B54s: bang co the lay bang quyen MES rieng (mesToken) cua nguoi hoi, nen chi chu
    phien tai duoc — cung luat voi /history (history.owned_conversation).
    BAI 56 v5 (U1 b): dong tieu de = nhan cot theo `lang` (vi / en / ko, khac -> en; mac dinh vi) — bang luu theo
    khoa ky thuat, nhan o columns.NHAN.
    """
    import csv as _csv
    from app import columns as _columns
    import io as _io
    from fastapi.responses import Response as _Resp
    from app.history import owned_conversation
    from app.models.database import get_db_session

    require_bearer(authorization)
    # B111 (luat B1): bang la du lieu MES lay bang token nguoi hoi -> tai ve cung phai co token MES cua nguoi tai
    # (header X-Mes-Token, nhu /files/mes). Khong token -> 401 "can dang nhap MES"; token hong -> 403. Khoa API Sun
    # dung khong thay duoc token nguoi hoi. Quyet o auth_plan (khai nguoi_hoi + kiem_doc_du_lieu_mes trong
    # get_last_result), khong kiem rieng o day.
    from app.adapters import mes_token as _mt_ex
    try:
        _tok_ex = _mt_ex.chon_token(request.headers.getlist("x-mes-token") or [x_mes_token])
    except _mt_ex.TokenHong:
        raise HTTPException(403, ktl.cau("token_hong", lang))  # cau co dinh vi/en/ko (BAI 56)
    async with get_db_session() as db:
        if db is None:
            raise HTTPException(503, "Database dang tat.")
        await owned_conversation(db, session_id, user_id)
    with _auth_plan.nguoi_hoi({"mesToken": _tok_ex} if _tok_ex else None):
        try:
            from app.cache.redis_cache import cache as _rc
            rows = await _rc.get_last_result(session_id) or []
        except _auth_plan.CanDangNhapMes:
            raise HTTPException(401, ktl.cau_theo_ma(errors.MES_CAN_DANG_NHAP, lang))
        except _auth_plan.LOI_KHAI_BAO:
            raise
        except Exception:
            rows = []
    if not rows:
        raise HTTPException(404, "Phien nay chua co bang ket qua nao.")
    keys: list = []
    for r in rows:
        if isinstance(r, dict):
            for k in r.keys():
                if k not in keys:
                    keys.append(k)
    buf = _io.StringIO()
    w = _csv.writer(buf)
    w.writerow([_columns.nhan(k, lang) for k in keys])
    def _cell(v):
        if v is None:
            return ""
        if isinstance(v, dict):  # o file (bien ban kiem tra) -> ten file
            return v.get("name") or v.get("url") or ""
        return v

    for r in rows:
        if isinstance(r, dict):
            w.writerow([_cell(r.get(k)) for k in keys])
    return _Resp(content=("\ufeff" + buf.getvalue()).encode("utf-8"),
                 media_type="text/csv; charset=utf-8",
                 headers={"Content-Disposition": 'attachment; filename="sun-ket-qua.csv"'})


_MES_FILE_PATH_RE = re.compile(r"^uploads/[\w\-./ ()\[\]%+]+$", re.UNICODE)


@app.get("/files/mes")
async def mes_file(factory: str, path: str, request: Request, authorization: str | None = Header(None),
                   x_mes_token: str | None = Header(None)):
    """Tai file dinh kem cua MES (vd. bien ban kiem tra PDF) qua Sun.

    MES tra link IP noi bo (172.16.x) ma trinh duyet cua nguoi dung thuong khong
    vao duoc; Sun di qua duong ket noi rieng toi MES. Chi cho phep file trong
    thu muc uploads/ cua MES. Token MES cua nguoi dung (neu co) gui qua header
    X-Mes-Token de MES tu kiem quyen.
    """
    from urllib.parse import quote as _q
    from fastapi.responses import Response as _Resp

    require_bearer(authorization)
    rel = (path or "").strip().lstrip("/")
    if ".." in rel or "\\" in rel or not _MES_FILE_PATH_RE.match(rel):
        raise HTTPException(400, "\u0110\u01b0\u1eddng d\u1eabn file kh\u00f4ng h\u1ee3p l\u1ec7.")
    fk = (factory or "").strip().upper()
    # BAI 54 v7: URL MES doc o MOT noi (mes_cau_hinh, chung voi adapter + chot mang)
    from app.adapters import mes_cau_hinh
    bases = mes_cau_hinh.ban_do_url_nha_may(os.environ)
    base = str(bases.get(fk) or "").rstrip("/")
    if not base:
        raise HTTPException(400, "Nh\u00e0 m\u00e1y kh\u00f4ng h\u1ee3p l\u1ec7.")
    prefix = os.getenv("EXTERNAL_API_PREFIX", "/api/rest/v1")
    # B10f vong 3: cung ham lam sach voi /analyze -> X-Mes-Token "Bearer xyz" khong thanh "Bearer Bearer xyz"
    from app.adapters import mes_token as _mt
    # B62 (H72=b): X-Mes-Token co ma hong -> 403, KHONG xuong token dich vu. Doc moi header trung ten: FastAPI chi
    # dua mot gia tri, cai con lai (hop le hay hong) khong duoc bi bo qua roi roi ve token dich vu.
    try:
        _user_tok = _mt.chon_token(request.headers.getlist("x-mes-token") or [x_mes_token])
    except _mt.TokenHong:
        logger.info("[FILES] mes_403 ly_do=token_hong status=-")
        raise HTTPException(403, "Token MES không hợp lệ.")
    url = f"{base}{prefix}/file-storage/static/download"
    # BAI 55: qua mes_gateway nhu moi luot MES (gioi han dong thoi, thu lai, bo loc bi mat tham so); bytes khong cache
    try:
        # BAI 54 v7: cua vao /files cung khai nguoi hoi (token X-Mes-Token) -> chot khai bao o mes_gateway kiem luot nay
        # B111 (luat B1): header MES dung o auth_plan.authorization (MOT cho) - khong token -> CanDangNhapMes -> 401,
        # 0 luot MES; khoa API Sun dung cung khong thay duoc token nguoi hoi, khong bao gio xuong token dich vu.
        with _auth_plan.nguoi_hoi({"mesToken": _user_tok} if _user_tok else None):
            try:
                _auth = _auth_plan.authorization(None)
            except _auth_plan.CanDangNhapMes:
                logger.info("[FILES] mes_401 ly_do=can_dang_nhap status=-")
                raise HTTPException(401, ktl.cau_theo_ma(errors.MES_CAN_DANG_NHAP, "vi"))
            r = await mes_gateway.request("GET", url, params={"filePath": rel}, headers={"Authorization": _auth},
                                          timeout=60, cacheable=False, nhi_phan=True)
    except httpx.HTTPError as e:
        logger.warning("Tai file MES loi %s: %s", _scrub_log_text(str(rel), None, authorization, {"token": x_mes_token}), _safe_err(e, None, authorization, {"token": x_mes_token}))
        raise HTTPException(502, "Kh\u00f4ng k\u1ebft n\u1ed1i \u0111\u01b0\u1ee3c MES \u0111\u1ec3 t\u1ea3i file.")
    if r.status_code in (401, 403, 601):  # 601 = MES tu choi token (giong cac adapter)
        # B62c: dau vet van hanh (khong in token / duong dan); HTTP + body giu nguyen
        logger.info("[FILES] mes_403 ly_do=%s status=%s",
                    "token_het_han" if (_user_tok and r.status_code in (401, 601)) else errors.NO_PERMISSION, r.status_code)
        raise HTTPException(403, "T\u00e0i kho\u1ea3n kh\u00f4ng c\u00f3 quy\u1ec1n t\u1ea3i file n\u00e0y tr\u00ean MES.")
    if r.status_code == 404 or (r.status_code == 200 and not r.content):
        raise HTTPException(404, "Kh\u00f4ng t\u00ecm th\u1ea5y file tr\u00ean MES.")
    if r.status_code != 200:
        raise HTTPException(502, f"MES tr\u1ea3 l\u1ed7i {r.status_code} khi t\u1ea3i file.")
    name = rel.rsplit("/", 1)[-1]
    ctype = r.headers.get("content-type") or "application/octet-stream"
    if r.content[:4] == b"%PDF":
        ctype = "application/pdf"
    ascii_name = re.sub(r"[^A-Za-z0-9._-]", "_", name) or "file"
    return _Resp(content=r.content, media_type=ctype, headers={
        "Content-Disposition": f"inline; filename=\"{ascii_name}\"; filename*=UTF-8''{_q(name)}",
        "Cache-Control": "private, max-age=300",
    })
