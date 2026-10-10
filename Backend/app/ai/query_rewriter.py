"""
LLM query rewriter: turn follow-up messages into self-contained data queries.

Runs BEFORE intent parsing. Given the saved session context (factory, entity,
time range, group_by of the last query) and the new message, the LLM fills in
whatever the user left implicit ("thống kê theo line đi" -> "thống kê sản lượng
tháng 8/2026 theo line, nhà máy FAC01"). The rewritten text then flows through
the unchanged deterministic pipeline (intent -> semantic -> template -> MES).
Entity-agnostic: works for production, quality/defect, OEE, ... alike.
Fail-soft: any error returns None and the original message is used as-is.
"""
import os
import json
import asyncio
import logging

from app.ai import groq_keys
from app.dw import gio_vn  # B61: 'hom nay' la ngay VN, may 113 chay UTC

logger = logging.getLogger(__name__)

GROQ_URL = groq_keys.GROQ_URL
# Small fast model: rewriting is easy, and the big model's rate limit is
# reserved for the synthesis step (Groq free tier 429s add up quickly).
REWRITER_MODEL = os.getenv("REWRITER_MODEL", "openai/gpt-oss-20b")
REWRITER_ENABLED = os.getenv("REWRITER_ENABLED", "true").strip().lower() in ("1", "true", "yes")
REWRITER_TIMEOUT = float(os.getenv("REWRITER_TIMEOUT", "15"))
# Model local chay CPU: 15s cua Groq khong du, fallback luon timeout im lang.
REWRITER_LOCAL_TIMEOUT = float(os.getenv("REWRITER_LOCAL_TIMEOUT", "60"))

# Prompt rut gon cho model local: prompt day (~8.5KB) lam suy luan CPU qua cham.
LOCAL_SYSTEM_PROMPT = (
    "Ban viet lai cau hoi cua nguoi dung thanh cau HOAN CHINH cho he thong MES.\n"
    "CHI tra ve JSON: {\"rewritten\": \"...\", \"is_followup\": true/false, \"kind\": \"...\"}\n"
    "kind = data_query (hoi so lieu) | question_about_result (hoi ve bang vua xem) | other (xa giao, lac de).\n"
    "Ke thua tu SAVED CONTEXT: nha may, khoang thoi gian, chieu nhom - neu cau moi khong neu.\n"
    "GIU NGUYEN cach noi thoi gian: hom nay, hom qua, tuan nay, tuan truoc, thu 7 tuan truoc, thang M/YYYY.\n"
    "GIU NGUYEN dong tu liet ke: liet ke, danh sach, chi tiet, theo lenh san xuat.\n"
    "Tu chuan: thong ke, san luong, ty le loi, OEE, loss time, nhap kho, xuat kho, bao tri, IQC;\n"
    "chieu: theo line, theo model, theo thang, theo ca, theo may.\n"
    "Nha may hop le: TMS, DJVN, FAC01_CLOUD, DJVN1_CLOUD (viet dang 'nha may TMS').\n"
    "TUYET DOI khong tu chon nha may: chi duoc ghi dung nha may trong SAVED CONTEXT,\n"
    "hoac dung ten nguoi dung vua go. Khong biet nha may nao thi KHONG ghi nha may.\n"
    "Cau cam on/chao hoi/lac de -> kind=other va rewritten = nguyen van cau goc."
)

SYSTEM_PROMPT = (
    "You rewrite user messages for a factory MES analytics chatbot into fully self-contained data queries.\n"
    "You receive SAVED CONTEXT extracted from the previous query (factory, entity, time range, metrics, group_by) "
    "and the NEW MESSAGE.\n"
    "Rules:\n"
    "- If the new message is a follow-up (missing time / factory / entity / metric), fill the missing parts from saved context. "
    "Never DROP information the user said — only add.\n"
    "- Apply what the user changes (new group_by, switching topic e.g. from production to quality/defect, new time range) "
    "and inherit everything they did not mention.\n"
    "- A complete rewrite names: the metric/entity, the time period, the factory, and the group-by (if any).\n"
    "- The downstream parser is keyword-based. Use EXACTLY these canonical terms (do not paraphrase or translate them): "
    "'sản lượng' (production output), 'tỷ lệ lỗi'/'defect rate' (quality/defects), 'tỷ lệ đạt kế hoạch' (achievement), 'OEE', "
    "'loss time máy' (machine downtime), 'loss time line' (line downtime), 'OEE' (also OA/OP/OQ), 'nhập kho' (goods receipt, add 'mua hàng' or 'sản xuất' if the user narrows it), 'xuất kho' (goods issue; keep 'cho khách hàng'/'cho vendor'/'nội bộ' verbatim), 'IQC'/'PQC'/'OQC' (inspection), 'bảo trì' (maintenance/PM), 'theo máy', 'theo ca', 'theo công đoạn', 'theo line', 'theo model', 'theo tháng', 'theo đối tác', 'theo loại đối tác', 'theo vật tư', 'theo symptom' (defect type breakdown — use when the user asks WHICH defect/loại lỗi "
    "occurs most), 'nhà máy <CODE>', and time as 'tháng M/YYYY' (always include the year; use TODAY only to resolve "
    "a MENTIONED month that lacks a year, choosing the most recent occurrence).\n"
    "- Supported group_by combos are 1-2 dimensions; when the user asks 'lỗi nào ... ở line nào' prefer 'theo symptom theo line' "
    "(drop 'theo tháng' if that would make 3 dimensions).\n"
    "- An enumeration of adjacent months ('tháng 7 và tháng 8') is a RANGE: write 'từ tháng 7/YYYY đến tháng 8/YYYY'.\n"
    "- When you inherit a saved time range that is NOT a whole month (a week, a few days), write it as 'từ ngày DD/MM/YYYY đến ngày DD/MM/YYYY' using SAVED CONTEXT last_time_from/last_time_to — never widen it to the whole month.\n"
    "- Time RANGES must be written exactly as 'từ tháng M/YYYY đến tháng M/YYYY' (e.g. 'từ đầu năm đến giờ' with TODAY in 2026-08 "
    "-> 'từ tháng 1/2026 đến tháng 8/2026'). NEVER use '..' or '-' range notation.\n"
    "- KEEP weekday expressions VERBATIM too ('thứ 7 tuần trước', 'thứ 2 tuần này', 'chủ nhật') — the parser resolves them exactly; do NOT convert them to a date yourself (you get the weekday wrong). If you must write one specific day, use 'ngày DD/MM/YYYY'.\n"
    "- KEEP day/week expressions VERBATIM — 'hôm nay', 'hôm qua', 'tuần này', 'tuần trước', 'quý này', 'năm nay' are understood "
    "natively by the parser; NEVER convert them into a month.\n"
    "- Keep EVERY grouping dimension the user asks for (e.g. 'theo tháng' AND 'theo line' if they want both); never drop one.\n"
    "- NEVER invent a factory. Write a factory name ONLY if the user just typed it, or if it is exactly the "
    "factory in SAVED CONTEXT. If neither, leave the factory out entirely — guessing sends the user another "
    "plant's data without telling them.\n"
    "- PRESERVE every specific code the user types (line 'CA01', machine 'TMS-023-0001', model, process code) and keep it "
    "attached to its noun ('line CA01', 'máy TMS-023-0001'). Line/machine codes are NOT factories: only FAC01/DJVN1 are "
    "factory codes, so never write 'nhà máy CA01'.\n"
    "- PRESERVE the verb the user chose: 'liệt kê'/'danh sách'/'list'/'chi tiết'/'từng lệnh'/'detail' means they want the RAW records (a PO listing), NOT an aggregate — never rewrite those words into 'thống kê', and keep 'theo lệnh sản xuất' as-is.\n"
    "- PRESERVE ranking/limit words verbatim: 'top N', 'nhiều nhất', 'thấp nhất', 'worst N' — the parser uses them for sorting/limiting.\n"
    "- If the user asks to SORT ('từ cao đến thấp', 'cao nhất trước', 'sort desc/asc'...), express it at the END of the rewrite as "
    "'sắp xếp theo <metric> giảm dần' or 'sắp xếp theo <metric> tăng dần' — the only sort syntax the parser understands.\n"
    "- If the new message mentions NO time at all, ALWAYS inherit the saved time range from context — never substitute the "
    "current month/date.\n"
    "- Keep the rewritten query in the SAME LANGUAGE as the new message.\n"
    "- If the message is already self-contained, or is not a data query (greeting, chit-chat, UI command like hide column), "
    "return it UNCHANGED with is_followup=false.\n"
    "- Never invent values that appear in neither the message nor the saved context.\n"
    "- Also CLASSIFY the message as `kind`:\n"
    "  * 'data_query' — user wants data fetched/aggregated (new query or follow-up).\n"
    "  * 'question_about_result' — user asks about / reacts to the result they JUST received: why, how come, is that all, "
    "is this number right, what does X mean, hypothetical thresholds over the shown data, or asks for ADVICE/recommendations "
    "about a finding in the result (e.g. 'có 1 line thôi hả?', 'sao thấp vậy?', 'why so low?', 'nếu ngưỡng là 99% thì sao?', "
    "'nên làm gì để khắc phục lỗi X?', 'how do I improve this?', 'từ giờ đến cuối tháng cần sản xuất bao nhiêu để đạt KPI?'). "
    "Keep rewritten UNCHANGED for this kind.\n"
    "  * 'other' — greeting, chit-chat, UI command.\n"
    "  IMPORTANT: a request to COMPUTE/DERIVE something from the result just shown (tính giúp, tính tỷ trọng, quy đổi ra ppm, "
    "per 1000, % trên tổng, so sánh giữa các dòng, trung bình...) is 'question_about_result' — NOT a new data query — "
    "unless it needs data that is not on screen (other period/factory/entity).\n"
    "Examples (context: factory FAC01, entity production, time 2026-08-01..2026-08-31):\n"
    "- 'thống kê theo line đi' -> {\"rewritten\": \"thống kê sản lượng tháng 8/2026 theo line, nhà máy FAC01\", \"is_followup\": true, \"kind\": \"data_query\"}\n"
    "- 'thế còn tháng 7?' -> {\"rewritten\": \"thống kê sản lượng tháng 7/2026 theo line, nhà máy FAC01\", \"is_followup\": true, \"kind\": \"data_query\"}\n"
    "- 'Top 5 lỗi nhiều nhất trong 8 tháng gần nhất' -> {\"rewritten\": \"top 5 lỗi (defect) nhiều nhất theo symptom từ tháng 1/2026 đến tháng 8/2026, nhà máy FAC01\", \"is_followup\": true, \"kind\": \"data_query\"}\n"
    "- 'Sorting số lượng lỗi từ cao đến thấp được ko ?' -> {\"rewritten\": \"thống kê lỗi (defect) theo symptom từ tháng 1/2026 đến tháng 8/2026, nhà máy FAC01, sắp xếp theo số lượng lỗi giảm dần\", \"is_followup\": true, \"kind\": \"data_query\"}\n"
    "từ tháng 1/2026 đến tháng 8/2026, nhà máy FAC01\", \"is_followup\": true, \"kind\": \"data_query\"}\n"
    "- 'loss time của từng máy theo ca tháng 3' -> {\"rewritten\": \"thống kê loss time máy theo máy theo ca tháng 3/2026, nhà máy FAC01\", \"is_followup\": true, \"kind\": \"data_query\"}\n"
    "- 'có 1 line thôi hả ?' -> {\"rewritten\": \"có 1 line thôi hả ?\", \"is_followup\": false, \"kind\": \"question_about_result\"}\n"
    "- 'vậy mình nên làm gì để khắc phục lỗi NG lực?' -> {\"rewritten\": \"vậy mình nên làm gì để khắc phục lỗi NG lực?\", \"is_followup\": false, \"kind\": \"question_about_result\"}\n"
    "{\"rewritten\": \"tính giúp mình tỷ trọng % lỗi của từng line trên tổng lỗi, và số lỗi trên mỗi 1000 sản phẩm\", \"is_followup\": false, \"kind\": \"question_about_result\"}\n"
    'Return ONLY JSON, no prose: {"rewritten": "...", "is_followup": true|false, "kind": "data_query"|"question_about_result"|"other"}'
)


def _extract_json(text: str) -> dict | None:
    """Parse the model output into a dict, tolerating code fences / stray prose."""
    t = (text or "").strip()
    if t.startswith("```"):
        t = t.strip("`")
        if t.lower().startswith("json"):
            t = t[4:]
    start, end = t.find("{"), t.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        obj = json.loads(t[start : end + 1])
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


async def rewrite_query(user_input: str, saved_context: dict, locale: str = "vi",
                        allow_local: bool = True) -> dict | None:
    """Return {"rewritten": str, "is_followup": bool} or None to keep the original input."""
    if not REWRITER_ENABLED or not groq_keys.has_keys():
        return None
    if not isinstance(saved_context, dict) or not saved_context:
        return None  # first query in a session: nothing to inherit

    # Only ship the fields that matter, dropping empties to keep the prompt small.
    ctx = {
        k: v
        for k, v in {
            "factory_code": saved_context.get("factory_code"),
            "last_entity": saved_context.get("last_entity"),
            "last_time_from": saved_context.get("last_time_from"),
            "last_time_to": saved_context.get("last_time_to"),
            "last_metrics": saved_context.get("last_metrics"),
            "last_group_by": saved_context.get("last_group_by"),
            "line_codes": saved_context.get("line_codes"),
            "model_codes": saved_context.get("model_codes"),
        }.items()
        if v
    }
    if not ctx:
        return None

    from datetime import date

    # Cung mot cau hoi + cung ngu canh -> cung ket qua viet lai. Nho lai trong
    # 10 phut de khong goi LLM hai lan: buoc viet lai chiem 54% token cua ca he
    # thong (do ngay 18/09), va het luot Groq la hong ca phien lam viec.
    import hashlib as _hl

    _ck = "rewrite:" + _hl.sha1(
        (str(user_input) + "|" + json.dumps(ctx, sort_keys=True, ensure_ascii=False, default=str)
         + "|" + str(locale) + "|" + gio_vn.hom_nay().isoformat()).encode("utf-8")
    ).hexdigest()[:24]
    try:
        from app.cache.redis_cache import cache as _rc

        _hit = await _rc.get(_ck)
        if isinstance(_hit, dict) and _hit.get("rewritten"):
            logger.info("[Rewriter] dung lai ket qua da nho (khong goi LLM)")
            return _hit
    except Exception:
        pass

    user_msg = (
        f"TODAY: {gio_vn.hom_nay().isoformat()}\n"
        f"SAVED CONTEXT (from previous query): {json.dumps(ctx, ensure_ascii=False, default=str)}\n"
        f"USER LOCALE: {locale}\n"
        f"NEW MESSAGE: {user_input}"
    )
    payload = {
        "model": REWRITER_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ],
        "temperature": 0,
        # gpt-oss is a reasoning model: internal reasoning consumes max_tokens
        # before any visible output, so keep the budget generous and effort low.
        "max_tokens": 768,
        "reasoning_effort": "low",
    }
    try:
        # Be key tu doi sang key khac khi mot key dinh 429, thay vi ngoi cho.
        from app.usage import meter as _meter
        with _meter.purpose("rewriter"):
            data = await groq_keys.chat_async(payload, timeout=REWRITER_TIMEOUT)
        content = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
        obj = _extract_json(content)
        if not obj:
            return None
        rewritten = str(obj.get("rewritten") or "").strip()
        if not rewritten:
            return None
        kind = str(obj.get("kind") or "data_query").strip()
        if kind not in ("data_query", "question_about_result", "other"):
            kind = "data_query"
        _out = {"rewritten": rewritten, "is_followup": bool(obj.get("is_followup")), "kind": kind}
        try:
            from app.cache.redis_cache import cache as _rc2

            await _rc2.set(_ck, _out, ttl=int(os.getenv("REWRITER_CACHE_TTL", "600")))
        except Exception:
            pass
        return _out
    except Exception as e:
        logger.warning(f"Query rewrite via Groq failed: {e} -> thu model local")

    from app.ai.llm_router import local_llm_enabled

    if not allow_local or not local_llm_enabled():
        # Cau nay luong xac dinh tu hieu duoc ("thang 3 thi sao ?"), hoac model
        # noi bo da tat (19/09: 100% Groq) -> tra ve ngay, khong cho 60s vo ich.
        logger.info("[Rewriter] khong dung model noi bo (%s)",
                    "da tat" if not local_llm_enabled() else "cau tiep noi da co luat xu ly")
        return None

    # Fallback: model local (llama.cpp) de khong phu thuoc han vao Groq free tier.
    # Groq 429 tung khien follow-up that ("tuan nay nhe") bi ha xuong thanh chit-chat.
    try:
        import asyncio as _asyncio
        from app.ai.llm_router import route_llm

        local_messages = [
            {"role": "system", "content": LOCAL_SYSTEM_PROMPT},
            {"role": "user", "content": payload["messages"][1]["content"]},
        ]

        def _call_local():
            from app.usage import meter as _meter
            with _meter.purpose("rewriter"):
                return route_llm(local_messages, temperature=0, max_tokens=256)

        content = await _asyncio.wait_for(
            _asyncio.to_thread(_call_local), timeout=REWRITER_LOCAL_TIMEOUT
        )
        obj = _extract_json(content or "")
        if not obj:
            return None
        rewritten = str(obj.get("rewritten") or "").strip()
        if not rewritten:
            return None
        kind = str(obj.get("kind") or "data_query").strip()
        if kind not in ("data_query", "question_about_result", "other"):
            kind = "data_query"
        logger.info("[Rewriter] dung model local (Groq khong kha dung)")
        return {"rewritten": rewritten, "is_followup": bool(obj.get("is_followup")), "kind": kind}
    except Exception as e2:
        logger.warning(
            "Query rewrite fallback local that bai (non-fatal): %s: %s",
            type(e2).__name__, str(e2) or "(khong co thong bao)",
        )
        return None
