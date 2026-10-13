"""API quan tri: bao cao su dung token va tinh phi.

Trang nay KHONG nam trong MES. Bao ve bang ADMIN_API_KEY rieng (khac hoan toan
voi API key cua chat) — ai co key chat cua MES cung khong xem duoc bao cao phi.

Tinh tien:
  - Bang gia co hieu luc theo thoi gian (pricing_plan.effective_from). Moi ngay
    su dung ap dung bang gia moi nhat co effective_from <= ngay do. Doi gia giua
    ky thi cac ngay truoc van tinh gia cu.
  - Gia niem yet cho 1 TRIEU token, tach gia token vao (prompt) va token ra
    (completion) — dung cach cac nha cung cap LLM tinh.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import stat
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import HTMLResponse, Response
from app.dw import gio_vn  # B61: 'hom nay' la ngay VN, may 113 chay UTC
from sqlalchemy import delete, func, select

router = APIRouter()

_GROUPS = {
    "user": ["user_id", "user_name"],
    "day": ["usage_date"],
    "user_day": ["user_id", "user_name", "usage_date"],
    "factory": ["factory_code"],
    "purpose": ["purpose"],
    "provider": ["provider", "model"],
    "channel": ["channel"],
    "month": ["usage_month"],
    "year": ["usage_year"],
    "factory_month": ["factory_code", "usage_month"],
    "key": ["key_ref"],
}

# Nhan tieng Viet cho tung loai cau (purpose) — de bang bao cao doc duoc.
_PURPOSE_LABELS = {
    "analysis": "Nhận xét / phân tích",
    "qa": "Hỏi đáp trên bảng đã xem",
    "rewriter": "Viết lại câu hỏi",
    "intent": "Hiểu ý câu hỏi",
    "chat": "Trò chuyện / ngoài dữ liệu",
}


def _require_admin(authorization: Optional[str], x_admin_key: Optional[str]) -> None:
    expected = (os.getenv("ADMIN_API_KEY") or "").strip()
    if not expected:
        raise HTTPException(503, "Chua cau hinh ADMIN_API_KEY: trang bao cao dang tat.")
    got = (x_admin_key or "").strip()
    if not got and authorization and authorization.lower().startswith("bearer "):
        got = authorization.split(" ", 1)[1].strip()
    if got != expected:
        raise HTTPException(403, "Sai admin key.")


def _range(date_from: Optional[str], date_to: Optional[str]) -> tuple:
    dau, today = gio_vn.ky_mac_dinh()
    d_to = date_to or today.isoformat()
    d_from = date_from or dau.isoformat()
    if d_from > d_to:
        d_from, d_to = d_to, d_from
    return d_from, d_to


async def _pricing_plans(db) -> List[Any]:
    from app.models.conversation import PricingPlan

    res = await db.execute(select(PricingPlan).order_by(PricingPlan.effective_from.asc(), PricingPlan.id.asc()))
    return list(res.scalars().all())


def _price_for(plans: List[Any], day: str) -> Optional[Any]:
    chosen = None
    for p in plans:
        if p.effective_from <= day:
            chosen = p
        else:
            break
    return chosen


def _cost(plans: List[Any], day: str, pt: int, ct: int) -> Decimal:
    p = _price_for(plans, day)
    if not p:
        return Decimal("0")
    return (Decimal(pt) * Decimal(p.price_input_per_1m or 0)
            + Decimal(ct) * Decimal(p.price_output_per_1m or 0)) / Decimal(1_000_000)


# --------------------------------------------------------------------- tong hop
async def _summary(date_from: str, date_to: str, group_by: str, user_id: Optional[str],
                   factory: Optional[str], provider: Optional[str]) -> Dict[str, Any]:
    from app.models.conversation import LlmUsage, RequestLog
    from app.models.database import get_db_session
    from app.usage import meter

    await meter.flush_now()  # dua log dang cho vao DB de bao cao khong bi tre
    keys = _GROUPS.get(group_by) or _GROUPS["user"]
    async with get_db_session() as db:
        if db is None:
            raise HTTPException(503, "Database dang tat.")
        plans = await _pricing_plans(db)

        # Gom theo (nhom, ngay) de ap dung dung bang gia tung ngay, roi cong len.
        def _col(name):
            # usage_month / usage_year khong co trong bang: cat tu usage_date.
            if name == "usage_month":
                return func.substr(LlmUsage.usage_date, 1, 7).label("usage_month")
            if name == "usage_year":
                return func.substr(LlmUsage.usage_date, 1, 4).label("usage_year")
            return getattr(LlmUsage, name)

        cols = [_col(k) for k in keys if k != "usage_date"] + [LlmUsage.usage_date]
        q = (select(*cols,
                    func.sum(LlmUsage.prompt_tokens), func.sum(LlmUsage.completion_tokens),
                    func.count(LlmUsage.id))
             .where(LlmUsage.usage_date >= date_from, LlmUsage.usage_date <= date_to)
             .group_by(*cols))
        if user_id:
            q = q.where(LlmUsage.user_id == user_id)
        if factory:
            q = q.where(LlmUsage.factory_code == factory)
        if provider:
            q = q.where(LlmUsage.provider == provider)
        res = await db.execute(q)

        agg: Dict[tuple, Dict[str, Any]] = {}
        no_price_days = set()
        currency = None
        for row in res.all():
            vals = list(row)
            cnt = int(vals.pop() or 0)
            ct = int(vals.pop() or 0)
            pt = int(vals.pop() or 0)
            day = vals.pop()
            group_vals = dict(zip([k for k in keys if k != "usage_date"], vals))
            if "usage_date" in keys:
                group_vals["usage_date"] = day
            gk = tuple(group_vals.get(k) for k in keys)
            rec = agg.setdefault(gk, {**group_vals, "prompt_tokens": 0, "completion_tokens": 0,
                                      "total_tokens": 0, "llm_calls": 0, "cost": Decimal("0")})
            rec["prompt_tokens"] += pt
            rec["completion_tokens"] += ct
            rec["total_tokens"] += pt + ct
            rec["llm_calls"] += cnt
            rec["cost"] += _cost(plans, day, pt, ct)
            p = _price_for(plans, day)
            if p is None:
                no_price_days.add(day)
            else:
                currency = currency or p.currency

        # So cau hoi (request) theo cung nhom
        # Mot cau hoi co the dung nhieu key -> bang cau hoi khong co cot key.
        if "key_ref" in keys:
            req_counts = {}
        else:
            req_counts = None

        def _rcol(name):
            if name == "usage_month":
                return func.substr(RequestLog.usage_date, 1, 7).label("usage_month")
            if name == "usage_year":
                return func.substr(RequestLog.usage_date, 1, 4).label("usage_year")
            return getattr(RequestLog, name)

        if req_counts is None:
            req_cols = [_rcol(k) for k in keys]
            rq = (select(*req_cols, func.count(RequestLog.id))
                  .where(RequestLog.usage_date >= date_from, RequestLog.usage_date <= date_to)
                  .group_by(*req_cols))
            if user_id:
                rq = rq.where(RequestLog.user_id == user_id)
            if factory:
                rq = rq.where(RequestLog.factory_code == factory)
            req_counts = {tuple(r[:-1]): int(r[-1] or 0) for r in (await db.execute(rq)).all()}

    rows = []
    for gk, rec in agg.items():
        rec["requests"] = req_counts.get(gk, 0)
        rec["cost"] = float(round(rec["cost"], 2))
        rows.append(rec)
    for gk, n in req_counts.items():  # nhom co cau hoi nhung khong goi LLM
        if gk not in agg:
            rows.append({**dict(zip(keys, gk)), "prompt_tokens": 0, "completion_tokens": 0,
                         "total_tokens": 0, "llm_calls": 0, "cost": 0.0, "requests": n})
    rows.sort(key=lambda r: (-r["total_tokens"], str(r.get("usage_date") or "")))
    totals = {
        "requests": sum(r["requests"] for r in rows),
        "llm_calls": sum(r["llm_calls"] for r in rows),
        "prompt_tokens": sum(r["prompt_tokens"] for r in rows),
        "completion_tokens": sum(r["completion_tokens"] for r in rows),
        "total_tokens": sum(r["total_tokens"] for r in rows),
        "cost": round(sum(r["cost"] for r in rows), 2),
        "users": len({r.get("user_id") for r in rows if "user_id" in r}) if "user_id" in keys else None,
    }
    return {"from": date_from, "to": date_to, "group_by": group_by, "currency": currency or "VND",
            "rows": rows, "totals": totals,
            "days_without_price": sorted(no_price_days)}


@router.get("/admin/api/usage/summary")
async def usage_summary(
    date_from: Optional[str] = Query(None, alias="from"),
    date_to: Optional[str] = Query(None, alias="to"),
    group_by: str = "user",
    user_id: Optional[str] = None,
    factory: Optional[str] = None,
    provider: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    x_admin_key: Optional[str] = Header(None),
):
    _require_admin(authorization, x_admin_key)
    f, t = _range(date_from, date_to)
    return await _summary(f, t, group_by, user_id, factory, provider)


@router.get("/admin/api/usage/export.csv")
async def usage_export(
    date_from: Optional[str] = Query(None, alias="from"),
    date_to: Optional[str] = Query(None, alias="to"),
    group_by: str = "user_day",
    user_id: Optional[str] = None,
    factory: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    x_admin_key: Optional[str] = Header(None),
):
    _require_admin(authorization, x_admin_key)
    f, t = _range(date_from, date_to)
    data = await _summary(f, t, group_by, user_id, factory, None)
    buf = io.StringIO()
    cols = [k for k in (_GROUPS.get(group_by) or _GROUPS["user"])] + [
        "requests", "llm_calls", "prompt_tokens", "completion_tokens", "total_tokens", "cost"]
    w = csv.writer(buf)
    w.writerow(cols)
    for r in data["rows"]:
        w.writerow([r.get(c, "") for c in cols])
    w.writerow([])
    w.writerow(["TONG", "", "", data["totals"]["requests"], data["totals"]["llm_calls"],
                data["totals"]["prompt_tokens"], data["totals"]["completion_tokens"],
                data["totals"]["total_tokens"], data["totals"]["cost"]])
    # BOM de Excel doc dung tieng Viet
    body = "﻿" + buf.getvalue()
    name = f"sun-usage-{f}-{t}-{group_by}.csv"
    return Response(content=body.encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/admin/api/usage/logs")
async def usage_logs(
    date_from: Optional[str] = Query(None, alias="from"),
    date_to: Optional[str] = Query(None, alias="to"),
    user_id: Optional[str] = None,
    limit: int = 200,
    offset: int = 0,
    authorization: Optional[str] = Header(None),
    x_admin_key: Optional[str] = Header(None),
):
    _require_admin(authorization, x_admin_key)
    from app.models.conversation import RequestLog
    from app.models.database import get_db_session
    from app.usage import meter

    await meter.flush_now()
    f, t = _range(date_from, date_to)
    limit = max(1, min(int(limit), 1000))
    async with get_db_session() as db:
        if db is None:
            raise HTTPException(503, "Database dang tat.")
        plans = await _pricing_plans(db)
        q = (select(RequestLog)
             .where(RequestLog.usage_date >= f, RequestLog.usage_date <= t)
             .order_by(RequestLog.id.desc()).limit(limit).offset(max(0, int(offset))))
        cq = select(func.count(RequestLog.id)).where(RequestLog.usage_date >= f, RequestLog.usage_date <= t)
        if user_id:
            q = q.where(RequestLog.user_id == user_id)
            cq = cq.where(RequestLog.user_id == user_id)
        items = list((await db.execute(q)).scalars().all())
        total = int((await db.execute(cq)).scalar() or 0)
    return {
        "from": f, "to": t, "total": total, "limit": limit, "offset": offset,
        "items": [{
            "id": r.id, "created_at": r.created_at.isoformat() + "Z" if r.created_at else None,
            "usage_date": r.usage_date, "request_id": r.request_id, "user_id": r.user_id,
            "user_name": r.user_name, "factory_code": r.factory_code, "channel": r.channel,
            "question": r.question, "answer_kind": r.answer_kind, "entity": r.entity,
            "result_rows": r.result_rows, "error_code": r.error_code,
            "prompt_tokens": r.prompt_tokens, "completion_tokens": r.completion_tokens,
            "total_tokens": r.total_tokens, "llm_calls": r.llm_calls, "latency_ms": r.latency_ms,
            "cost": float(round(_cost(plans, r.usage_date, r.prompt_tokens, r.completion_tokens), 4)),
        } for r in items],
    }


@router.get("/admin/api/usage/users")
async def usage_users(authorization: Optional[str] = Header(None), x_admin_key: Optional[str] = Header(None)):
    _require_admin(authorization, x_admin_key)
    from app.models.conversation import RequestLog
    from app.models.database import get_db_session

    async with get_db_session() as db:
        if db is None:
            raise HTTPException(503, "Database dang tat.")
        res = await db.execute(
            select(RequestLog.user_id, func.max(RequestLog.user_name), func.count(RequestLog.id))
            .group_by(RequestLog.user_id).order_by(func.count(RequestLog.id).desc()))
        return {"items": [{"user_id": u, "user_name": n, "requests": int(c or 0)} for u, n, c in res.all()]}


# ------------------------------------------------------------------ bang gia
@router.get("/admin/api/pricing")
async def pricing_list(authorization: Optional[str] = Header(None), x_admin_key: Optional[str] = Header(None)):
    _require_admin(authorization, x_admin_key)
    from app.models.database import get_db_session

    async with get_db_session() as db:
        if db is None:
            raise HTTPException(503, "Database dang tat.")
        plans = await _pricing_plans(db)
    return {"items": [{
        "id": p.id, "effective_from": p.effective_from,
        "price_input_per_1m": float(p.price_input_per_1m or 0),
        "price_output_per_1m": float(p.price_output_per_1m or 0),
        "currency": p.currency, "note": p.note,
    } for p in plans]}


@router.post("/admin/api/pricing")
async def pricing_create(payload: Dict[str, Any], authorization: Optional[str] = Header(None),
                         x_admin_key: Optional[str] = Header(None)):
    _require_admin(authorization, x_admin_key)
    from app.models.conversation import PricingPlan
    from app.models.database import get_db_session

    eff = str(payload.get("effective_from") or "").strip()
    try:
        date.fromisoformat(eff)
    except ValueError:
        raise HTTPException(400, "effective_from phai co dang YYYY-MM-DD")
    try:
        pin = Decimal(str(payload.get("price_input_per_1m", 0)))
        pout = Decimal(str(payload.get("price_output_per_1m", 0)))
    except Exception:
        raise HTTPException(400, "Gia phai la so")
    if pin < 0 or pout < 0:
        raise HTTPException(400, "Gia khong duoc am")
    async with get_db_session() as db:
        if db is None:
            raise HTTPException(503, "Database dang tat.")
        p = PricingPlan(effective_from=eff, price_input_per_1m=pin, price_output_per_1m=pout,
                        currency=str(payload.get("currency") or "VND")[:10],
                        note=(str(payload.get("note") or "")[:300] or None))
        db.add(p)
        await db.flush()
        new_id = p.id
    return {"id": new_id, "ok": True}


@router.delete("/admin/api/pricing/{plan_id}")
async def pricing_delete(plan_id: int, authorization: Optional[str] = Header(None),
                         x_admin_key: Optional[str] = Header(None)):
    _require_admin(authorization, x_admin_key)
    from app.models.conversation import PricingPlan
    from app.models.database import get_db_session

    async with get_db_session() as db:
        if db is None:
            raise HTTPException(503, "Database dang tat.")
        await db.execute(delete(PricingPlan).where(PricingPlan.id == plan_id))
    return {"ok": True}


# ------------------------------------------------------------ phieu danh gia
def _ngay(s: Optional[str], ten: str) -> Optional[date]:
    if not s:
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise HTTPException(400, "%s phai co dang YYYY-MM-DD" % ten)


_NGAY_MIN = date(1, 1, 2)
_NGAY_MAX = date(9999, 12, 30)
_OFFSET_MAX = 10 ** 9


def _dau_ngay_vn_utc(d: date) -> datetime:
    """00:00 VN ngay d -> moc UTC khong mui gio (created_at luu UTC naive). Mui gio lay o gio_vn, khong viet tay -7h."""
    return datetime.combine(d, time.min, tzinfo=gio_vn.VN).astimezone(timezone.utc).replace(tzinfo=None)


@router.get("/admin/api/feedback")
async def feedback_list(
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    vote: Optional[str] = None,
    limit: int = 200,
    offset: int = 0,
    authorization: Optional[str] = Header(None),
    x_admin_key: Optional[str] = Header(None),
):
    """Phieu up/down cua nguoi dung (B56a) kem cau hoi goc — de ra cau tra loi bi che.

    KHONG tra user_id: muc dich la sua cau tra loi, khong phai xem ai che; bang
    nay co the dua cho nguoi ngoai nhom van hanh xem.
    """
    _require_admin(authorization, x_admin_key)
    from app.models.conversation import MessageFeedback, RequestLog
    from app.models.database import get_db_session
    from app.usage import meter

    if vote is not None and vote not in ("up", "down"):
        raise HTTPException(422, "vote chi nhan up hoac down")
    # "Hom nay" theo gio Viet Nam: may chu chay UTC, 00:00-07:00 VN se lech mot ngay
    dau, today = gio_vn.ky_mac_dinh()
    d_from = _ngay(date_from, "date_from") or dau
    d_to = _ngay(date_to, "date_to") or today
    if d_from > d_to:
        d_from, d_to = d_to, d_from
    # Kep ngay: 0001-01-01 - 7 gio / 9999-12-31 + 1 ngay tran datetime -> 500. Ngay bien = "het moc" nen kep la du
    d_from = min(max(d_from, _NGAY_MIN), _NGAY_MAX)
    d_to = min(max(d_to, _NGAY_MIN), _NGAY_MAX)
    # Ngay theo gio Viet Nam (nhu usage_date); created_at luu UTC -> ngay D = [D-1 17:00, D 17:00) UTC
    lo = _dau_ngay_vn_utc(d_from)
    hi = _dau_ngay_vn_utc(d_to + timedelta(days=1))
    limit = max(1, min(int(limit), 1000))
    # offset qua bigint lam Postgres bao loi (500); tra ve gia tri da kep de client thay dung trang dang xem
    offset = max(0, min(int(offset), _OFFSET_MAX))

    await meter.flush_now()  # cau hoi nam o request_log, co the con trong hang doi
    MF = MessageFeedback
    in_range = (MF.created_at >= lo, MF.created_at < hi)
    async with get_db_session() as db:
        if db is None:
            raise HTTPException(503, "Database dang tat.")
        # Mot request_id co the co nhieu dong request_log: lay dong moi nhat, khong nhan doi phieu
        # Loc ca user_id: request_id co the trung giua 2 nguoi -> khong gan cau hoi cua nguoi khac
        question = (select(RequestLog.question)
                    .where(RequestLog.request_id == MF.request_id, RequestLog.user_id == MF.user_id)
                    .order_by(RequestLog.id.desc()).limit(1).scalar_subquery())
        q = (select(MF.request_id, MF.vote, MF.ly_do, MF.created_at, MF.updated_at, MF.factory_code,
                    question.label("question"))
             .where(*in_range))
        cq = select(func.count(MF.id)).where(*in_range)
        if vote:
            q = q.where(MF.vote == vote)
            cq = cq.where(MF.vote == vote)
        rows = (await db.execute(q.order_by(MF.created_at.desc(), MF.id.desc())
                                 .limit(limit).offset(offset))).all()
        total = int((await db.execute(cq)).scalar() or 0)
        # Dem up/down tren ca khoang ngay (bo qua loc vote) de luon thay ty le
        counts = {v: int(c or 0) for v, c in (await db.execute(
            select(MF.vote, func.count(MF.id)).where(*in_range).group_by(MF.vote))).all()}

    def _t(dt):
        return dt.isoformat(timespec="seconds") + "Z" if dt else None

    return {
        "date_from": d_from.isoformat(), "date_to": d_to.isoformat(), "vote": vote,
        "total": total, "limit": limit, "offset": offset,
        "up": counts.get("up", 0), "down": counts.get("down", 0),
        "items": [{"request_id": r.request_id, "vote": r.vote, "ly_do": r.ly_do,
                   "created_at": _t(r.created_at), "updated_at": _t(r.updated_at),
                   "factory_code": r.factory_code, "question": r.question} for r in rows],
    }


# -------------------------------------------------------------- trang bao cao
# ===================================================================== G6.1
@router.get("/admin/api/keys")
async def llm_keys(authorization: Optional[str] = Header(None), x_admin_key: Optional[str] = Header(None)):
    """Danh sach key Groq dang dung: nhan (neu co ghi trong groq_keys.txt) va
    con dang bi cho nghi bao lau. Groq KHONG cho tra key thuoc tai khoan nao,
    nen nhan phai tu ghi tay."""
    _require_admin(authorization, x_admin_key)
    from app.ai import groq_keys

    return {"items": groq_keys.keys_overview()}


@router.get("/admin/api/providers")
async def provider_prices(authorization: Optional[str] = Header(None),
                          x_admin_key: Optional[str] = Header(None)):
    """Bang gia niem yet cua cac nha cung cap (do nguoi dung tu nhap)."""
    _require_admin(authorization, x_admin_key)
    from app.models.conversation import ProviderPrice
    from app.models.database import get_db_session

    async with get_db_session() as db:
        if db is None:
            raise HTTPException(503, "Database dang tat.")
        res = await db.execute(select(ProviderPrice).order_by(ProviderPrice.provider, ProviderPrice.model))
        return {"items": [{"id": p.id, "provider": p.provider, "model": p.model,
                           "price_input_per_1m": float(p.price_input_per_1m),
                           "price_output_per_1m": float(p.price_output_per_1m),
                           "currency": p.currency, "note": p.note} for p in res.scalars().all()]}


@router.post("/admin/api/providers")
async def provider_price_create(payload: Dict[str, Any], authorization: Optional[str] = Header(None),
                                x_admin_key: Optional[str] = Header(None)):
    _require_admin(authorization, x_admin_key)
    from app.models.conversation import ProviderPrice
    from app.models.database import get_db_session

    provider = str(payload.get("provider") or "").strip()
    model = str(payload.get("model") or "").strip()
    if not provider or not model:
        raise HTTPException(400, "Thieu ten nha cung cap hoac model.")
    try:
        pi = Decimal(str(payload.get("price_input_per_1m") or 0))
        po = Decimal(str(payload.get("price_output_per_1m") or 0))
    except Exception:
        raise HTTPException(400, "Gia khong hop le.")
    async with get_db_session() as db:
        if db is None:
            raise HTTPException(503, "Database dang tat.")
        row = ProviderPrice(provider=provider, model=model, price_input_per_1m=pi,
                            price_output_per_1m=po,
                            currency=str(payload.get("currency") or "USD").strip().upper(),
                            note=(str(payload.get("note")).strip() if payload.get("note") else None))
        db.add(row)
        await db.commit()
        return {"ok": True, "id": row.id}


@router.delete("/admin/api/providers/{row_id}")
async def provider_price_delete(row_id: int, authorization: Optional[str] = Header(None),
                                x_admin_key: Optional[str] = Header(None)):
    _require_admin(authorization, x_admin_key)
    from app.models.conversation import ProviderPrice
    from app.models.database import get_db_session

    async with get_db_session() as db:
        if db is None:
            raise HTTPException(503, "Database dang tat.")
        await db.execute(delete(ProviderPrice).where(ProviderPrice.id == row_id))
        await db.commit()
        return {"ok": True}


@router.get("/admin/api/usage/compare")
async def usage_compare(
    date_from: Optional[str] = Query(None, alias="from"),
    date_to: Optional[str] = Query(None, alias="to"),
    usd_vnd: float = Query(0, description="Ty gia de quy ve VND; 0 = giu nguyen tien te goc"),
    users_target: int = Query(32, description="So nguoi dung de du bao chi phi"),
    authorization: Optional[str] = Header(None), x_admin_key: Optional[str] = Header(None),
):
    """Cung luong token THAT da dung -> chi phi neu thue tung nha cung cap.

    Tra loi thang cau hoi "thue ben nao re hon, chenh bao nhieu", va du bao khi
    mo rong len N nguoi dung.
    """
    _require_admin(authorization, x_admin_key)
    from app.models.conversation import LlmUsage, ProviderPrice, RequestLog
    from app.models.database import get_db_session
    from app.usage import meter

    await meter.flush_now()
    f, t = _range(date_from, date_to)
    async with get_db_session() as db:
        if db is None:
            raise HTTPException(503, "Database dang tat.")
        q = (select(LlmUsage.purpose, func.sum(LlmUsage.prompt_tokens),
                    func.sum(LlmUsage.completion_tokens), func.count(LlmUsage.id))
             .where(LlmUsage.usage_date >= f, LlmUsage.usage_date <= t)
             .group_by(LlmUsage.purpose))
        by_purpose = [{"purpose": (r[0] or "khac"),
                       "label": _PURPOSE_LABELS.get(r[0] or "", r[0] or "khac"),
                       "prompt_tokens": int(r[1] or 0), "completion_tokens": int(r[2] or 0),
                       "llm_calls": int(r[3] or 0)} for r in (await db.execute(q)).all()]

        n_users = (await db.execute(
            select(func.count(func.distinct(RequestLog.user_id)))
            .where(RequestLog.usage_date >= f, RequestLog.usage_date <= t,
                   RequestLog.user_id.isnot(None)))).scalar() or 0
        n_requests = (await db.execute(
            select(func.count(RequestLog.id))
            .where(RequestLog.usage_date >= f, RequestLog.usage_date <= t))).scalar() or 0
        prices = (await db.execute(select(ProviderPrice)
                                   .order_by(ProviderPrice.provider, ProviderPrice.model))).scalars().all()

    pt = sum(x["prompt_tokens"] for x in by_purpose)
    ct = sum(x["completion_tokens"] for x in by_purpose)
    days = max(1, (date.fromisoformat(t) - date.fromisoformat(f)).days + 1)

    def _conv(v: Decimal, cur: str) -> tuple:
        if usd_vnd and cur.upper() == "USD":
            return float(round(v * Decimal(str(usd_vnd)), 0)), "VND"
        return float(round(v, 4)), cur.upper()

    rows = []
    for p in prices:
        cost = (Decimal(pt) / Decimal(1_000_000) * p.price_input_per_1m
                + Decimal(ct) / Decimal(1_000_000) * p.price_output_per_1m)
        val, cur = _conv(cost, p.currency)
        per_user = val / n_users if n_users else None
        per_month = val / days * 30
        rows.append({
            "provider": p.provider, "model": p.model, "currency": cur,
            "price_input_per_1m": float(p.price_input_per_1m),
            "price_output_per_1m": float(p.price_output_per_1m),
            "cost_period": val,
            "cost_per_user": round(per_user, 4) if per_user is not None else None,
            "cost_per_request": round(val / n_requests, 4) if n_requests else None,
            "cost_per_month_now": round(per_month, 2),
            # Du bao: giu nguyen muc dung trung binh moi nguoi, nhan len N nguoi.
            "cost_per_month_at_target": (round(per_month / n_users * users_target, 2)
                                         if n_users else None),
            "note": p.note,
        })
    rows.sort(key=lambda r: (r["currency"], r["cost_period"]))
    cheapest = rows[0] if rows else None
    for r in rows:
        if cheapest and r["currency"] == cheapest["currency"] and cheapest["cost_period"]:
            r["vs_cheapest_pct"] = round((r["cost_period"] / cheapest["cost_period"] - 1) * 100, 1)

    by_purpose.sort(key=lambda x: -(x["prompt_tokens"] + x["completion_tokens"]))
    return {"from": f, "to": t, "days": days, "users": n_users, "requests": n_requests,
            "prompt_tokens": pt, "completion_tokens": ct, "total_tokens": pt + ct,
            "tokens_per_request": round((pt + ct) / n_requests, 1) if n_requests else 0,
            "users_target": users_target, "usd_vnd": usd_vnd,
            "by_purpose": by_purpose, "providers": rows,
            "hint": ("Chua nhap bang gia nha cung cap nao — vao tab 'So sanh nha cung cap' de them."
                     if not rows else None)}


# B05h: ma cua job_dem.trang_thai -> mau bang canh bao. 1 HONG / 4 qua 26 gio (ke ca job chet giua chung -> 1)
# la do: kho dang cu that. 5 (thieu / hong file, mount sai) la vang: chua biet kho co cu khong, nhung admin can xem.
_JOB_MUC = {0: "xanh", 1: "do", 4: "do", 5: "vang"}
# thong_diep cua job co the dai vai MB (stderr buoc hong) — bang chi can doc duoc, khong can ca log
_JOB_DONG_MAX = 1000


def _job_secrets(chup_api) -> List[str]:
    """Token / feature code MES cua backend — cung bo chup_api.config dua cho mask (job doc chung .env.docker), nhung
    khong goi config(): config doi ca URL MES production, thieu thi nem loi ma van can che."""
    tok = (os.getenv("EXTERNAL_API_TOKEN") or os.getenv("MES_API_TOKEN") or "").strip()
    raw = tok[7:].strip() if tok.lower().startswith("bearer ") else tok
    feat = (os.getenv("EXTERNAL_API_FEATURE_CODE") or "").strip()
    out = {s for s in (tok, raw, "Bearer " + raw if raw else "") if s}
    if len(feat) >= chup_api.MIN_SECRET:
        out.add(feat)
    return sorted(out, key=len, reverse=True)


# def (khong async): trang_thai doc file dong bo — FastAPI chay def trong threadpool, mount mang treo / file la chi
# giu mot luong, khong treo event loop (ca worker chat)
@router.get("/admin/api/job-status")
def job_status(authorization: Optional[str] = Header(None), x_admin_key: Optional[str] = Header(None)):
    _require_admin(authorization, x_admin_key)
    # Import trong ham: job_dem keo theo load_raw/chup_api — khong de loi o do lam hong ca router admin luc khoi dong
    from app.dw import chup_api, job_dem

    log_dir = os.getenv("JOB_DEM_DIR") or "/job_dem"
    path = os.path.join(os.path.abspath(log_dir), job_dem.STATUS_NAME)
    lines: List[str] = []
    try:
        st_mode = os.stat(path).st_mode
    except OSError:
        st_mode = None  # khong co / symlink vong / khong quyen: de trang_thai tu ket luan (ma 5)
    if st_mode is not None and not stat.S_ISREG(st_mode):
        # FIFO: open() cho nguoi ghi mai mai; thiet bi / thu muc cung khong phai trang thai -> khong mo
        lines = ["KHONG CO TRANG THAI — %s khong phai file thuong" % path]
        ma = job_dem.EXIT_NO_STATUS
    else:
        try:
            ma = job_dem.trang_thai(log_dir, out=lines.append)
        except Exception as e:  # file la (vd quyen doc, thu muc la file) -> van tra vang, khong 500
            lines = ["KHONG DOC DUOC TRANG THAI — %s" % type(e).__name__]
            ma = job_dem.EXIT_NO_STATUS
    # Chi dong tom tat — khong tra nguyen trang-thai.json (thong_diep day du / duong dan backup o trong do).
    # Che TRUOC khi cat: cat truoc co the de lai nua token khong con khop de che
    dong = chup_api.mask(lines[-1] if lines else "", _job_secrets(chup_api))[:_JOB_DONG_MAX]
    return {"ma": ma, "muc": _JOB_MUC.get(ma, "vang"), "dong": dong}


# ------------------------------------------------------------ B52: tunnel MES production
# Chi doc trang thai trong RAM do task nen ghi — khong mo ket noi theo request (F5 trang admin khong thanh do MES)
@router.get("/admin/api/mes-tunnel")
async def mes_tunnel_status(authorization: Optional[str] = Header(None), x_admin_key: Optional[str] = Header(None)):
    _require_admin(authorization, x_admin_key)
    from app import mes_tunnel

    return mes_tunnel.tom_tat()


# ------------------------------------------------------------ B56d: ra soat sang
# Job ra_soat ghi <JOB_DEM_DIR>/ra_soat/<ngay VN>.json (mount /job_dem :ro gom ca thu muc con). Ten file fullmatch
# ngay: ?ngay khong bao gio thanh duong dan tuy y (../x, ten la).
# [0-9] chu khong \d: \d khop chu so Unicode (２０２６) — ten file / tham so la khong duoc lot qua
_RS_TEN_RX = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\.json")
_RS_NGAY_RX = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
# Bao cao that ~ vai tram KB (rep["cau"] <= vai tram cau, tra_loi cat 800). Tran de file la / bi ghi de khong lam
# backend doc het RAM
_RS_MAX_BYTES = 8 * 1024 * 1024
_RS_DS_MAX = 10  # viec / hoi / canh bao: = DE_XUAT_TOI_DA cua job, chu SP doc tren dien thoai
_RS_TOP = 5


def _rs_so(x) -> Optional[int]:
    # bool la int trong Python: true khong duoc thanh "1 câu"
    return x if isinstance(x, int) and not isinstance(x, bool) and x >= 0 else None


def _rs_ngay_hop_le(s: str) -> bool:
    if not _RS_NGAY_RX.fullmatch(s):
        return False
    try:
        date.fromisoformat(s)
    except ValueError:
        return False
    return True


def _rs_file_moi_nhat(thu_muc: str) -> Optional[str]:
    """Ten file ngay lon nhat la file thuong (khong theo symlink). Ten fullmatch ma ngay sai (2026-13-40) bo qua."""
    ten = []
    with os.scandir(thu_muc) as it:
        for e in it:
            if (_RS_TEN_RX.fullmatch(e.name) and _rs_ngay_hop_le(e.name[:-5])
                    and e.is_file(follow_symlinks=False)):
                ten.append(e.name)
    return max(ten) if ten else None


class _RsLoi(Exception):
    """Ly do tu viet (khong chua duong dan / noi dung file) — chi loi nay duoc hien nguyen van."""


def _rs_doc(path: str) -> Any:
    """JSON tu file thuong <= _RS_MAX_BYTES. O_NOFOLLOW + O_NONBLOCK + fstat sau khi mo: file bi doi thanh symlink /
    FIFO giua luc kiem va luc mo van khong treo luong, khong doc ra ngoai thu muc. Loi -> _RsLoi(ly do)."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        raise _RsLoi("chưa có báo cáo rà soát cho ngày này")
    if not stat.S_ISREG(st.st_mode):
        raise _RsLoi("báo cáo không phải file thường")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise _RsLoi("báo cáo không phải file thường")
        if st.st_size > _RS_MAX_BYTES:
            raise _RsLoi("báo cáo quá lớn")
        with os.fdopen(fd, "rb") as f:
            fd = None
            raw = f.read(_RS_MAX_BYTES + 1)
    finally:
        if fd is not None:
            os.close(fd)
    if len(raw) > _RS_MAX_BYTES:
        raise _RsLoi("báo cáo quá lớn")
    try:
        return json.loads(raw.decode("utf-8"))
    except ValueError:
        raise _RsLoi("báo cáo hỏng (không đọc được JSON)")


def _rs_tom_tat(rep: dict, ngay: str, rs) -> Dict[str, Any]:
    """DANH SACH TRANG: chi truong ke duoi ra khoi backend. Moi chuoi qua rs._che_cat (gop khoang trang + che email /
    sdt / khoa + cat) — json do job ghi nhung file la / ban cu / sua tay khong duoc lam lo du lieu ca nhan.
    rep["cau"] (phien, request_id, tra_loi) KHONG bao gio tra nguyen."""
    def c(s, n):
        if not isinstance(s, str) or not s.strip():
            return None
        # Surrogate le ("\ud800" trong JSON) qua json.loads duoc nhung lam JSONResponse encode utf-8 vo -> 500
        return rs._che_cat(s.encode("utf-8", "replace").decode("utf-8"), n)

    def d(x):
        return x if isinstance(x, dict) else {}

    def ds(x):
        return x if isinstance(x, list) else []

    ma_hop_le = set(rs.MA_NGUYEN_NHAN) | {rs.KHONG_RO}

    def ma(x):
        # Ma nguyen nhan la (ban cu / sua tay) khong phai chuoi tuy y hien len trang
        return x if isinstance(x, str) and x in ma_hop_le else None

    dem = d(rep.get("dem"))
    ph = rep.get("phieu")
    phieu = None
    if isinstance(ph, dict) and _rs_so(ph.get("up")) is not None and _rs_so(ph.get("down")) is not None:
        up, down = ph["up"], ph["down"]
        phieu = {"up": up, "down": down,
                 "ti_le_down": round(100.0 * down / (up + down), 1) if up + down else None}
    top: Dict[str, int] = {}
    for x in ds(rep.get("cau")):
        m = ma(d(d(x).get("chan_doan")).get("nguyen_nhan"))
        if m:
            top[m] = top.get(m, 0) + 1
    dx = d(rep.get("de_xuat"))

    def muc(x):
        x = d(x)
        cau = c(x.get("cau_hoi"), 300)
        return {"nguyen_nhan": ma(x.get("nguyen_nhan")), "so_cau": _rs_so(x.get("so_cau")), "cau_mau": cau}

    viec = []
    for x in ds(dx.get("viec"))[:_RS_DS_MAX]:
        v = muc(x)
        v["tieu_de"] = c(d(x).get("tieu_de"), 120)
        viec.append(v)
    hoi = []
    for x in ds(dx.get("hoi"))[:_RS_DS_MAX]:
        h = muc(x)
        h["lua_chon"] = c(d(x).get("lua_chon"), 300)
        h["de_xuat"] = c(d(x).get("de_xuat"), 200)
        hoi.append(h)
    cam = 0
    for x in d(dx.get("cam")).values():
        cam += _rs_so(d(x).get("so_cau")) or 0
    pv = d(rep.get("pham_vi"))
    return {
        "co": True,
        "ngay": ngay,
        "ket_qua": c(rep.get("ket_qua"), 40),
        "ly_do": c(rep.get("ly_do"), 300),
        "che_do": rep.get("che_do") if rep.get("che_do") in ("llm", "khong_llm") else None,
        "tu": c(rep.get("tu"), 40),
        "den": c(rep.get("den"), 40),
        "tong_cau": _rs_so(rep.get("tong_cau")),
        "loai_eval": _rs_so(rep.get("loai_eval")),
        "so_cau_dinh": _rs_so(rep.get("so_cau_dinh")),
        "dem": [{"nhom": g, "nhan": rs.NHAN[g], "so_cau": _rs_so(dem.get(g))} for g in rs.NHOM],
        "phieu": phieu,
        "top_nguyen_nhan": [{"ma": k, "so_cau": v}
                            for k, v in sorted(top.items(), key=lambda kv: (-kv[1], kv[0]))[:_RS_TOP]],
        "pham_vi": {k: _rs_so(pv.get(k)) for k in ("tu_lam", "hoi", "cam", rs.CHUA_PHAN_LOAI)} if pv else None,
        "viec": viec,
        "hoi": hoi,
        "so_cau_cam": cam if dx else None,
        "canh_bao": [x for x in (c(s, 300) for s in ds(rep.get("canh_bao"))[:_RS_DS_MAX]) if x],
    }


# def (khong async) nhu job_status: doc file dong bo tren mount, khong treo event loop
@router.get("/admin/api/ra-soat")
def ra_soat_sang(ngay: Optional[str] = Query(None), authorization: Optional[str] = Header(None),
                 x_admin_key: Optional[str] = Header(None)):
    _require_admin(authorization, x_admin_key)
    ngay = (ngay or "").strip()
    if ngay and not _rs_ngay_hop_le(ngay):
        raise HTTPException(422, "ngay phai co dang YYYY-MM-DD")
    # Import trong ham: ra_soat keo theo job_dem — loi o do khong lam hong ca router admin luc khoi dong
    from app import ra_soat as rs

    thu_muc = os.path.join(os.path.abspath(os.getenv("JOB_DEM_DIR") or "/job_dem"), "ra_soat")
    try:
        if not ngay:
            try:
                ten = _rs_file_moi_nhat(thu_muc)
            except (FileNotFoundError, NotADirectoryError):
                ten = None
            if not ten:
                return {"co": False, "ly_do": "chưa có báo cáo rà soát (job rà soát chưa chạy trên máy này)"}
            ngay = ten[:-5]
        rep = _rs_doc(os.path.join(thu_muc, ngay + ".json"))
        if not isinstance(rep, dict):
            return {"co": False, "ngay": ngay, "ly_do": "báo cáo hỏng (không phải đối tượng JSON)"}
        return _rs_tom_tat(rep, ngay, rs)
    except _RsLoi as e:
        return {"co": False, "ngay": ngay or None, "ly_do": str(e)}
    except Exception as e:  # noqa: BLE001 — quyen doc / thu muc la file / mount hong: bang bao, khong 500
        return {"co": False, "ngay": ngay or None, "ly_do": "không đọc được báo cáo rà soát — %s" % type(e).__name__}


@router.get("/admin/usage", response_class=HTMLResponse)
async def usage_page():
    page = Path(__file__).parent / "static" / "usage_report.html"
    return HTMLResponse(page.read_text(encoding="utf-8"),
                        headers={"Cache-Control": "no-store"})
