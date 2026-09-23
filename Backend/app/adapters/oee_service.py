"""
OEE / loss-time data service (adapter: "oee").

Combines four MES objects into loss-time and OEE views using the conventions
approved by the customer on 2026-08-21:
  - work-calendar/search        -> planned working minutes, grain process x date x shift
                                   (workTime already excludes rest time)
  - production/search-v2        -> LINE loss records (lossTime in SECONDS), grain workStation/process
  - loss-time/machine/search-v2 -> MACHINE loss records (lossTime in SECONDS), grain equipment
  - equipment-id/search-v2      -> machine master: equipment -> line / process
  - productionOrder/search      -> actualQty, tactTime (sec/unit) for Performance
  - process-defect/search-v2    -> defect qty (QC module) for Quality

Formulas (approved):
  OA  = (working - line_loss) / working
  OP  = sum(actualQty * tactTime / 60) / operating_minutes
  OQ  = (actual - defect) / actual
  OEE = OA * OP * OQ
Rules: machine loss is NOT added to line loss; working time is taken at process
grain (machine -> its process calendar; line -> per line x date x shift, deduped
across processes).

Views (fixed_params.view): loss_machine | loss_line | oee
Group dims supported: line, shift, equipment, process, month
"""
import os
import re
import json
import time
import logging
import asyncio
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

import httpx

from . import data_notes, mes_gateway
from .errors import MesAuthError

logger = logging.getLogger(__name__)

# Token RIENG cua user do MES truyen sang (che do per-request). Dung ContextVar
# vi service la singleton dung chung cho moi request dang chay song song.
from contextvars import ContextVar
_REQ_TOKEN: ContextVar = ContextVar("mes_user_token", default=None)

CACHE_TTL = int(os.getenv("OEE_CACHE_TTL", "600"))
PAGE_SIZE = 500
SCREEN_IDS = {
    "/work-calendar/search": "MD01010203",
    "/loss-time/machine/search-v2": "PP04010201",
    "/production/search-v2": "PP02030101",
    "/equipment-id/search-v2": "MD01040102",
    "/productionOrder/search": "PP01010101",
    "/process-defect/search-v2": "PP03020304",
}


def _shift_norm(name: Optional[str]) -> str:
    """Treat 'SHIFT 1 ( 12h)' and 'SHIFT 1' as the same shift for reporting."""
    return (name or "?").split("(")[0].strip().upper()


def _month(d: Optional[str]) -> str:
    return str(d or "")[:7]


class OeeService:
    def __init__(self) -> None:
        self._cache: Dict[Tuple, Tuple[float, Any]] = {}
        try:
            self._base_urls = json.loads(os.getenv("MES_FACTORY_BASE_URLS") or "{}")
        except Exception:
            self._base_urls = {}
        try:
            self._defaults = json.loads(os.getenv("MES_FACTORY_DEFAULT_PARAMS") or "{}")
        except Exception:
            self._defaults = {}
        self._prefix = os.getenv("EXTERNAL_API_PREFIX", "/api/rest/v1")
        self._token = os.getenv("OEE_API_TOKEN") or os.getenv("EXTERNAL_API_TOKEN") or ""
        self._feature_code = os.getenv("OEE_FEATURE_CODE", "user.get")

    # ------------------------------------------------------------------ HTTP
    def _headers(self, path: str, token: Optional[str] = None) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {token or _REQ_TOKEN.get() or self._token}",
            "FeatureCode": self._feature_code,
            "Feature-Code": self._feature_code,
            "ScreenId": SCREEN_IDS.get(path, "PP01010101"),
            "Accept": "application/json",
            "Referer": "http://113.161.32.179:9080/",
            "User-Agent": "Mozilla/5.0 (sun-mes-assistant)",
        }

    async def _fetch_all(self, factory: str, path: str, params: Dict[str, Any], token: Optional[str] = None) -> List[dict]:
        # Token khac nhau = pham vi quyen khac nhau -> khong duoc dung chung cache.
        import hashlib as _h
        _eff = token or _REQ_TOKEN.get()
        _tok = _h.sha256((_eff or "").encode("utf-8")).hexdigest()[:12] if _eff else "-"
        key = (factory, path, json.dumps(params, sort_keys=True), _tok)
        now = time.time()
        hit = self._cache.get(key)
        if hit and now - hit[0] < CACHE_TTL:
            data_notes.mark_fetch(hit[0])
            if len(hit) > 2 and hit[2]:
                data_notes.mark_truncated(path, max(1, int(hit[2])))
            return hit[1]
        base = (self._base_urls.get(factory.upper()) or os.getenv("EXTERNAL_API_BASE_URL") or "").rstrip("/")
        url = f"{base}{self._prefix}{path}"
        items: List[dict] = []
        max_pages = int(os.getenv("MES_MAX_PAGES", "40"))
        page = 0
        truncated = 0
        while True:
            q = {**params, "page": page, "size": PAGE_SIZE}
            resp = await mes_gateway.request("GET", url, params=q, headers=self._headers(path, token), timeout=120)
            if resp.status_code in (401, 403, 601):
                try:
                    detail = (resp.json() or {}).get("statusCode") or resp.text[:120]
                except Exception:
                    detail = resp.text[:120]
                raise MesAuthError(path, str(detail))
            resp.raise_for_status()
            d = resp.json()
            data = d.get("data", d) if isinstance(d, dict) else d
            if isinstance(data, list):
                items.extend(data)
                break
            content = data.get("content") if isinstance(data, dict) else None
            if content is None:
                items.append(data)
                break
            items.extend(content)
            tp = data.get("totalPages") or 1
            if page + 1 >= tp or not content:
                break
            page += 1
            if page >= max_pages:
                logger.warning(f"[OEE] {path}: page cap {max_pages} hit, result truncated")
                truncated = max_pages
                data_notes.mark_truncated(path, max_pages, int(tp) if tp else None)
                break
        self._cache[key] = (now, items, truncated)
        logger.info(f"[OEE] {path} factory={factory} -> {len(items)} records")
        return items

    # ------------------------------------------------------------------ loading
    async def _load(self, factory: str, date_from: str, date_to: str) -> Dict[str, Any]:
        fdef = self._defaults.get(factory.upper()) or {}
        # factory = routing key (TMS/FAC01_PROD/...); MES chỉ hiểu mã gốc FAC01/DJVN1.
        from app.planner.factory_registry import api_code
        mes_code = api_code(factory)
        fpks = fdef.get("factoryPks") or f"{mes_code}-6"
        common = {"factoryCode": mes_code, "factoryPks": fpks}
        rng = {"from": date_from, "to": date_to}
        cal, loss_line, loss_mc, equip, po, pdef = await asyncio.gather(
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
        )

        proc_line: Dict[str, str] = {}
        # calendar segments -> (process, date, shift) minutes (segments within a shift add up)
        cal_proc: Dict[Tuple[str, str, str], float] = defaultdict(float)
        for it in cal:
            for s in it.get("workCalendarSummaryItem") or []:
                p = s.get("process") or {}
                pc = p.get("code")
                ln = (p.get("line") or {}).get("code")
                if pc and ln:
                    proc_line[pc] = ln
                if pc:
                    sh = _shift_norm((s.get("shift") or {}).get("name"))
                    cal_proc[(pc, s.get("workDate") or "", sh)] += float(s.get("workTime") or 0)

        eq_info: Dict[str, Tuple[Any, Any, Any]] = {}
        for e in equip:
            eq_info[e.get("code")] = (
                e.get("name"),
                (e.get("equipmentLine") or {}).get("code"),
                (e.get("equipmentProcess") or {}).get("code"),
            )

        line_loss = []
        for it in loss_line:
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
                "minutes": float(it.get("lossTime") or 0) / 60.0,
                "productive": (lc.get("productivity") == "Y"),
                "classification": (lm.get("classification") or {}).get("name"),
                "loss_cls": (lm.get("lossCls") or {}).get("name"),
                "reason": it.get("reason"),
            })

        mc_loss = []
        for it in loss_mc:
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
                "minutes": float(it.get("lossTime") or 0) / 60.0,
            })

        po_rows = []
        for r in po:
            a = float(r.get("actualQty") or 0)
            t = float(r.get("tactTime") or 0)
            po_rows.append({
                "line": (r.get("line") or {}).get("code") or "?", "date": r.get("planDate") or "",
                "actual": a, "plan": float(r.get("planQty") or 0), "ideal_minutes": a * t / 60.0,
            })

        defects = []
        for rec in pdef:
            x = rec.get("processDefect") or {}
            ln = (((x.get("workStation") or {}).get("process") or {}).get("line") or {}).get("code") or "?"
            q = x.get("defectQty")
            defects.append({"line": ln, "date": x.get("defectDate") or "",
                            "qty": float(q) if isinstance(q, (int, float)) else 1.0})

        return {"cal_proc": cal_proc, "proc_line": proc_line, "line_loss": line_loss, "mc_loss": mc_loss,
                "po": po_rows, "defects": defects}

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
            cnt[k] += 1
            if r["productive"]:
                lossp[k] += r["minutes"]
        rows = []
        for k in sorted(set(work) | set(loss), key=lambda x: tuple(str(v) for v in x)):
            w = work.get(k, 0.0)
            l = loss.get(k, 0.0)
            row = dict(zip(dims, k))
            row.update({
                "loss_count": cnt.get(k, 0),
                "loss_minutes": round(l, 1),
                "loss_productive_minutes": round(lossp.get(k, 0.0), 1),
                "work_minutes": round(w, 1),
                "work_days": len(days.get(k, ())),
                "availability_pct": round((w - l) / w * 100, 2) if w else None,
            })
            rows.append(row)
        return rows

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
            cnt[k] += 1
            meta[k] = r
        rows = []
        for k, l in sorted(loss.items(), key=lambda x: -x[1]):
            r = meta[k]
            # working minutes = the machine's process calendar, restricted to the group's shift/month
            w = 0.0
            for (pc, d, sh), m in data["cal_proc"].items():
                if pc != r["process"]:
                    continue
                if "shift" in dims and sh != r["shift"]:
                    continue
                if "month" in dims and _month(d) != _month(r["date"]):
                    continue
                w += m
            row = dict(zip(dims, k))
            row.update({
                "equipment_name": r["equipment_name"], "line": r["line"], "process": r["process"],
                "loss_count": cnt[k], "loss_minutes": round(l, 1), "work_minutes": round(w, 1),
                "availability_pct": round((w - l) / w * 100, 2) if w else None,
            })
            rows.append(row)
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
        plan = defaultdict(float)
        dq = defaultdict(float)
        for r in data["po"]:
            k = self._key(r, po_dims)
            actual[k] += r["actual"]
            ideal[k] += r["ideal_minutes"]
            plan[k] += r["plan"]
        for r in data["defects"]:
            dq[self._key(r, po_dims)] += r["qty"]
        rows = []
        for k in sorted(set(work) | set(actual), key=lambda x: tuple(str(v) for v in x)):
            w = work.get(k, 0.0)
            l = loss.get(k, 0.0)
            oper = w - l
            pk = tuple(v for d, v in zip(dims, k) if d != "shift")
            a = actual.get(pk, 0.0)
            im = ideal.get(pk, 0.0)
            d_ = dq.get(pk, 0.0)
            oa = oper / w * 100 if w else None
            op = im / oper * 100 if ("shift" not in dims and oper > 0) else None
            # OP > 100%: thoi gian chay ly thuyet vuot ca thoi gian van hanh theo
            # lich. Thuong la lich lam viec thieu ngay, NHUNG cung co the la cai
            # tien san xuat chay nhanh hon tact chuan — khong tu ket luan duoc.
            # Van TRA RA con so that; phan nhan xet se noi ro day la bat thuong
            # va moi nguoi dung bo sung lich lam viec de tinh lai. Giau so di thi
            # khong ai biet dung sai, cung khong so sanh duoc truoc/sau khi sua.
            if op is not None and op > 100.0:
                logger.info(
                    "OP=%.1f%% cho %s: lich lam viec %.0f phut < %.0f phut can de "
                    "lam ra san luong da ghi nhan -> tra ra kem canh bao du lieu",
                    op, k, oper, im)
            oq = (a - d_) / a * 100 if a else None
            oee = oa * op * oq / 10000 if None not in (oa, op, oq) else None
            row = dict(zip(dims, k))
            row.update({
                "work_minutes": round(w, 1), "loss_minutes": round(l, 1), "operating_minutes": round(oper, 1),
                "work_days": len(days.get(k, ())),
                "oa_pct": round(oa, 2) if oa is not None else None,
                "actual_qty": a, "plan_qty": plan.get(pk, 0.0), "ideal_minutes": round(im, 1),
                "op_pct": round(op, 2) if op is not None else None,
                "defect_count": d_,
                "oq_pct": round(oq, 2) if oq is not None else None,
                "oee_pct": round(oee, 2) if oee is not None else None,
            })
            rows.append(row)
        return rows

    # ------------------------------------------------------------------ entry
    async def execute(self, plan: Dict[str, Any]) -> List[Dict[str, Any]]:
        _REQ_TOKEN.set(((plan.get("auth") or {}) or {}).get("mes_token")
                       or ((plan.get("auth") or {}) or {}).get("token"))
        filters = plan.get("filters") or {}
        factory = str(filters.get("factoryCode") or plan.get("factoryCode") or "FAC01")
        date_from = str(filters.get("from") or "")
        date_to = str(filters.get("to") or "")
        if not date_from or not date_to:
            # Unparseable/missing range: default to the current month instead of failing.
            from datetime import date as _date
            today = _date.today()
            date_from = date_from or today.replace(day=1).isoformat()
            date_to = date_to or today.isoformat()
            logger.info("[OEE] missing time range, defaulting to current month %s..%s", date_from, date_to)
        view = str((plan.get("fixed_params") or {}).get("view") or "oee")
        gb = plan.get("group_by")
        dims = [gb] if isinstance(gb, str) else [str(x) for x in (gb or [])]
        dims = ["process" if d == "processType" else d for d in dims]
        # Machine vs line view: group-by parsing only sees text after the first
        # "theo", so also look at the original wording ("loss time máy ...").
        raw = str(plan.get("raw_query") or "").lower()
        raw_wo_factory = re.sub(r"nh[àa]\s*m[áa]y", " ", raw)  # drop "nhà máy" (= factory)
        mentions_machine = bool(re.search(r"(m[áa]y|machine|equipment|thi[ếe]t\s*b[ịi])", raw_wo_factory))
        if view in ("loss_line", "loss_machine"):
            if mentions_machine or "equipment" in dims:
                view = "loss_machine"
            else:
                view = "loss_line"
                if "line" not in dims and "process" not in dims:
                    dims = ["line"] + dims
        data = await self._load(factory, date_from, date_to)
        if view == "loss_machine":
            rows = self._view_loss_machine(data, dims)
        elif view == "loss_line":
            rows = self._view_loss_line(data, dims)
        else:
            rows = self._view_oee(data, dims)
        for r in rows:
            r.setdefault("factoryCode", factory)
        return rows


_service: Optional[OeeService] = None


def get_oee_service() -> OeeService:
    global _service
    if _service is None:
        _service = OeeService()
    return _service
