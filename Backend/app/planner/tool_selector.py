"""Chon cong cu bang SCHEMA thay cho doan mo ta bang regex (G2).

Vi sao doi: truoc day cau hoi di qua "bo viet lai cau" (LLM tu viet lai bang loi
cua no) roi moi den mot loat regex doan chu de, moc thoi gian, chieu nhom. Bo
viet lai tung bia chu de ("liet ke PO dang chay" -> "liet ke xuat kho"), lam roi
cum "theo may", xoa mat "in August 2026"... Moi lan nhu vay phai va them mot luat.

Cach lam o day: LLM CHI duoc chon mot ten cong cu trong `config/tools.yaml` va
dien tham so. Moi gia tri tra ve deu duoc kiem lai o day (nha may co that khong,
ngay dung dinh dang khong, chieu nhom co nam trong danh sach cho phep khong).
Sai mot cho -> bo ca ket qua, quay ve duong cu. Nho vay LLM khong the "bia" ra
thu khong ton tai, va so tham so sai do luong duoc bang bo eval.

Tra ve None = khong dung duoc -> goi y hoi lai.
"""
from __future__ import annotations

import contextvars
import json
import logging
import os
import re
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.yaml_chat import nap_chat

from . import time_expressions
from .follow_up_dims import merge_follow_up_dims, read_dims_mode
from app.dw import gio_vn  # B61: 'hom nay' la ngay VN, may 113 chay UTC
from app.ai import khung_tra_loi as ktl  # cau nguoi dung chi dung o khung_tra_loi (BAI56)

logger = logging.getLogger(__name__)

ENABLED = str(os.getenv("TOOL_SCHEMA_ENABLED", "false")).strip().lower() in ("1", "true", "yes")
# 120b thay 20b (19/09): ban nho chon cong cu / dien tham so luc dung luc sai.
MODEL = os.getenv("TOOL_SCHEMA_MODEL", "openai/gpt-oss-120b")
TIMEOUT = float(os.getenv("TOOL_SCHEMA_TIMEOUT", "20"))
CACHE_TTL = int(os.getenv("TOOL_SCHEMA_CACHE_TTL", "600"))

_CONFIG = Path(__file__).resolve().parents[1] / "config" / "tools.yaml"
_DOC: Optional[dict] = None
_STAMP = None

def _doc() -> dict:
    global _DOC, _STAMP
    try:
        st = _CONFIG.stat()
        stamp = (st.st_mtime, st.st_size)
    except OSError:
        return {"tools": []}
    if _DOC is None or stamp != _STAMP:
        with _CONFIG.open("r", encoding="utf-8") as f:
            _DOC = nap_chat(f) or {}
        _STAMP = stamp
    return _DOC

TRA_KHO_TOOL = "tra_kho"

def tra_kho_chat_bat() -> bool:
    """B10s2b1: cong cu tra_kho (LLM viet SQL tren kho) chi vao chat khi TRA_KHO_CHAT bat. Doc moi lan goi (khong
    chot luc import) de tat bang env la tat ngay; mac dinh tat."""
    return str(os.getenv("TRA_KHO_CHAT") or "").strip().lower() in ("1", "true", "yes", "on")

# B10s2b2b: an tra_kho cho MOT luot chon lai (ky mo -> chon cong cu API). ContextVar (khong phai bien module) vi
# nhieu request chay song song tren cung event loop: bien module dat o request nay se an tra_kho cua request khac.
_an_tra_kho: contextvars.ContextVar[bool] = contextvars.ContextVar("sun_an_tra_kho", default=False)

def an_tra_kho(bat: bool = True) -> contextvars.Token:
    """Dat co an tra_kho trong context hien tai; tra token de nguoi goi reset trong finally."""
    return _an_tra_kho.set(bool(bat))

def bo_an_tra_kho(token: contextvars.Token) -> None:
    _an_tra_kho.reset(token)

def _flag_on(flag: Any) -> bool:
    """One env flag read with the TRA_KHO_CHAT rule: on only for 1/true/yes/on
    (any case, spaces ignored), read on every call, never latched at import."""
    return str(os.getenv(str(flag)) or "").strip().lower() in ("1", "true", "yes", "on")

def _tool_listed(t: dict) -> bool:
    """KHOAN-411A (A): a tool carrying requires_flag: <ENV> is listed only while
    that env flag is on; a tool without the key is always listed. This is the one
    shared filter: tools() applies it, and every prompt / schema / registry view
    reads through tools(), so a flag-off tool is invisible everywhere at once."""
    flag = str(t.get("requires_flag") or "").strip()
    return not flag or _flag_on(flag)

def tools() -> List[dict]:
    out = [t for t in (_doc().get("tools") or []) if isinstance(t, dict) and t.get("name")]
    out = [t for t in out if _tool_listed(t)]
    if not tra_kho_chat_bat() or _an_tra_kho.get():
        # Loc o day (mot cho) -> prompt, tool_by_name, supported_entities deu khong thay tra_kho khi tat
        out = [t for t in out if str(t["name"]).strip().lower() != TRA_KHO_TOOL]
    return out

def tool_by_name(name: str) -> Optional[dict]:
    n = str(name or "").strip().lower()
    return next((t for t in tools() if str(t["name"]).lower() == n), None)

# Alias pair already used by query_builder (process <-> processType): a
# dimension matches an allowed spelling directly or through its alias, and
# the returned spelling is always the one in the allowed list.
_DIMENSION_ALIASES = {"processType": "process", "process": "processType"}

def object_arg_keys() -> set:
    """Object keys generated from tools.yaml common_args, excluding the
    factory, period and ranking keys (factory/from/to/top)."""
    common = _doc().get("common_args") or {}
    if not isinstance(common, dict):
        return set()
    return {str(k) for k in common} - {"factory", "from", "to", "top"}

def _allowed_dimension(dim: Any, allowed: list) -> Optional[str]:
    dim = str(dim or "").strip()
    if not dim:
        return None
    if dim in allowed:
        return dim
    alias = _DIMENSION_ALIASES.get(dim)
    if alias and alias in allowed:
        return alias
    return None

def _normalize_dimensions(dims: Any, allowed: list) -> list:
    if isinstance(dims, str):
        dims = [dims]
    out: list = []
    for dim in (dims or []):
        canon = _allowed_dimension(dim, allowed)
        if canon and canon not in out:
            out.append(canon)
    return out

def default_dimensions(gb: Any, args: Any, allowed: Any, last_gb: Any, follow_up: bool) -> list:
    """Default grouping dimensions for one turn, in rule order.

    (1) A dimension already given and allowed is kept. (2) A detail
    listing adds nothing (the semantic plan drops group_by for detail).
    (3) A plan that already names an object (a common_args key other than
    factory/from/to/top) adds nothing. (4) A follow-up inherits every
    previous dimension that is still allowed, including time dimensions.
    (5) Otherwise, split by line when line is allowed (H64). An empty
    list means no dimension is added."""
    allowed = [str(x) for x in (allowed or []) if str(x).strip()]
    valid = _normalize_dimensions(gb, allowed)
    if valid:
        return valid
    args = args if isinstance(args, dict) else {}
    if args.get("detail"):
        return []
    for key in object_arg_keys():
        value = args.get(key)
        if value not in (None, "", [], {}):
            return []
    if follow_up:
        inherited = _normalize_dimensions(last_gb, allowed)
        if inherited:
            return inherited
    if "line" in allowed:
        return ["line"]
    return []

def supported_entities() -> List[str]:
    return [str(t.get("entity")) for t in tools() if t.get("entity")]

# --------------------------------------------------------------------- prompt
def _tool_lines() -> str:
    out = []
    for t in tools():
        gb = ", ".join(t.get("group_by") or []) or "khong"
        extra = " | ".join("%s: %s" % (k, v) for k, v in (t.get("extra") or {}).items())
        suffix = (" | " + extra) if extra else ""
        req = ", ".join(str(x) for x in (t.get("requires_one") or []) if str(x).strip())
        if req:
            suffix += " | requires_one: " + req
        out.append("- %s: %s | group_by cho phep: %s%s"
                   % (t["name"], t.get("desc") or "", gb, suffix))
    return "\n".join(out)

def tool_contract_block(doc: Optional[dict] = None) -> str:
    """Prompt section [5]: one line per tool, read from tools.yaml.

    Each line carries the tool name, its ``contract`` (returns, use when,
    do not use when, parameters), the allowed group_by dimensions and the
    extra parameters. Tool names come from tools.yaml only; nothing is
    hard-coded here. With no doc the list is tools(), the same set
    tool_by_name accepts, so the prompt never offers a tool _validate would
    reject (tra_kho while TRA_KHO_CHAT is off; PR-TICHHOP, E41 routing).
    A given doc (tests) is listed as is; a tool without a contract shows
    its desc.
    """
    out = []
    all_tools = tools() if doc is None else [t for t in (doc.get("tools") or [])
                                             if isinstance(t, dict) and t.get("name")]
    for t in all_tools:
        contract = str(t.get("contract") or t.get("desc") or "").strip()
        gb = ", ".join(t.get("group_by") or []) or "none"
        extra = " | ".join("%s: %s" % (k, v) for k, v in (t.get("extra") or {}).items())
        suffix = " | group_by: " + gb
        if extra:
            suffix += " | " + extra
        out.append("- %s: %s%s" % (t["name"], contract, suffix))
    return "\n".join(out)

from app.ai import phep_tinh as _phep_tinh  # noqa: E402 — thuan (chi chi_so), khong vong import

_LOAI_PHEP = _phep_tinh.LOAI
# Phep ngoai danh muc: giu lai de ma tra "chua tinh duoc" + goi y cac phep co (khong de LLM tu tinh)
_LOAI_KHAC = "khac"

def _spec_phep_tinh(v: Any) -> Optional[dict]:
    """Spec phep tinh LLM tra -> spec sach hoac None (bo spec, KHONG doi kind). Cot chi kiem kieu o day — bo chon
    khong thay bang; cot co that hay khong do app.py kiem tren bang (phep_tinh.kiem_spec voi cot cua bang)."""
    if not isinstance(v, dict):
        return None
    loai = v.get("loai")
    if isinstance(loai, str) and loai.strip() == _LOAI_KHAC:
        return {"loai": _LOAI_KHAC}
    cot = v.get("cot")
    if cot not in (None, "") and (not isinstance(cot, str) or len(cot) > 80):
        logger.info("[Schema] bo spec phep tinh: cot sai kieu")
        return None
    sach, ly_do = _phep_tinh.kiem_spec({k: x for k, x in v.items() if k != "cot"})
    if sach is None:
        logger.info("[Schema] bo spec phep tinh: %s", ly_do)
        return None
    if isinstance(cot, str) and cot.strip():
        sach["cot"] = cot.strip()
    return sach

_RULES = (
    "Ban la bo dinh tuyen cua mot tro ly du lieu nha may. Chon DUNG MOT cong cu va dien tham so.\n"
    "CHI tra ve JSON, khong giai thich.\n"
    "{\"kind\":\"data|about_result|chat|clarify\",\"tool\":\"<ten>\",\"args\":{...},\"missing\":[\"factory\"]}\n"
    "- kind=data: nguoi dung hoi so lieu (cau moi hoac cau tiep noi).\n"
    "- kind=about_result: hoi / xin ve cau tra loi VUA nhan (giai thich, dich, trinh bay lai, vi sao thap, tinh ty trong,\n"
    "  nen lam gi). Khong can tool.\n"
    "- kind=chat: chao hoi, cam on, 'ok', so tron, lac de, hoi khai niem, cach thao tac, gop y / che / cam xuc khong kem yeu cau.\n"
    "- Xin XEM so lieu cua doi tuong co cong cu (ca cau noi tiep) -> kind=data.\n"
    "  Ten chi so tron / kem 'di' ('vay dung may di') = xin so lieu do, khong phai lenh;"
    " 'xem lai cau hoi truoc' = chay lai cau so lieu truoc.\n"
    "- kind=clarify: hoi/xin gi do ma khong ro chu de, NGU CANH va HISTORY khong bu duoc.\n"
    "- Doi tuong hoi phai DUNG la doi tuong mo ta cua cong cu; khong cong cu nao mo ta -> kind=chat, KHONG doi sang cong cu gan giong.\n"
    "Quy tac tham so:\n"
    "- KHONG dien from/to: he thong tu doc moc thoi gian.\n"
    "- group_by: chi dung cac chieu duoc liet ke cho cong cu do, va chi khi nguoi dung THUC SU muon tach nho\n"
    "  ('theo line', 'tung may', 'theo thang'). Khong tu them.\n"
    "- Giu nguyen ma line/may/model nguoi dung go.\n"
    "- Cau tiep noi chi doi mot thu (thang, nha may, chieu khac): giu nguyen cong cu cua ngu canh.\n"
    "- Thieu nha may / doi tuong chua dinh danh, ngu canh khong co -> \"missing\":[\"<khoa>\"]. Khong co = tong hop, KHONG missing.\n"
    # B65-3 (tang 5b): LLM chi GOI TEN phep, ma tinh so (app/ai/phep_tinh.py). Khong dien = khong tinh gi them.
    "Truong tuy chon \"phep_tinh\" (kind=data hoac about_result), CHI khi nguoi dung XIN mot phep tinh:\n"
    "  {\"loai\":\"" + "|".join(_LOAI_PHEP) + "|khac\",\"cot\":\"<ten cot>\",\"dong\":[\"<ten dong>\"],"
    "\"muc_tieu\":<so nguoi dung go>}\n"
    "- khac: xin mot phep tinh ngoai danh sach. du_bao_cuoi_ca: chi khi nguoi dung hoi 'den cuoi ca / du bao'.\n"
    "- chenh_ky: tang/giam bao nhieu giua cac ky (thang/tuan/ngay) cua bang; chenh_lech: hieu hai dong khac.\n"
    "- muc_tieu chi dien so NGUOI DUNG GO; khong co thi bo. cot / dong bo trong neu khong chac.\n"
)

def _factory_rule() -> str:
    """Factory rule of the routing prompt, naming every live factory from factory_registry (read at call time).

    The model must know which words are factory names: without the list it read "DJVN" as a model code
    (args {"filters": {"model": "DJVN"}}) and the session factory answered (supervisor 04/11, L0).
    Names only, never the API codes: on production the API code of a name is the TEST routing key, and a
    model copying "FAC01" from the prompt would send a production question to the test MES (MUSE-R-1BH4 q4).
    """
    from . import factory_registry as fr

    names = ", ".join(fr.LIVE_MAP.keys())
    bare = " / ".join(fr.LIVE_MAP.keys())
    return (
        "- factory: cac nha may la " + names + ". LUON la TEN NHA MAY,"
        " KHONG BAO GIO la ma model / line / may / san pham: nguoi dung go mot ten nay -> dien factory bang dung"
        " ten do, khong dua vao filters.\n"
        "  Cau tiep noi chi neu ten nha may ('" + bare.split(" / ")[-1] + " thi sao ?') = doi nha may, giu cong cu"
        " va tham so khac cua ngu canh.\n"
        "  Khong co ten nha may nao trong cau -> lay tu ngu canh. Tuyet doi khong doan.\n"
    )

# B65-5 L2a: khung hieu cau trong CUNG luot tool_select. Mau JSON cu o _RULES dung dau, nguyen chu; _validate
# doc "khung" CHI cho luat requires_one (1B-G1-v2); cac truong khac van khong doc o day. Danh muc gia tri lay tu khoi `khung:` cua ontology.yaml.

def one_brain() -> bool:
    """1B.3/1B.5: one LLM call understands the question (frame and time included). Always on: the ONE_BRAIN flag
    and the old multi-call path were removed in 1B.5; kept as a function so call sites read as before."""
    return True

def che_do_khung() -> str:
    """1B.5: the frame is always part of the one understanding call (HIEU_CAU_KHUNG no longer read)."""
    return "bat"

def che_do_thoi_gian() -> str:
    """1B.5: the time frame is always part of the one understanding call (HIEU_CAU_THOI_GIAN no longer read)."""
    return "bat"

def _env_int(name: str, default: int, low: int, high: int) -> int:
    try:
        v = int(str(os.getenv(name) or "").strip())
    except ValueError:
        return default
    return min(max(v, low), high)

def context_turns() -> int:
    """1B.3: number of previous turns sent to the selector (plan name SO_LUOT_NGU_CANH)."""
    return _env_int("CONTEXT_TURNS", 3, 0, 20)

def context_token_cap() -> int:
    """1B.3: token cap of the HISTORY block, estimated as chars / 4 (plan name TRAN_TOKEN_NGU_CANH)."""
    return _env_int("CONTEXT_TOKEN_CAP", 600, 50, 8000)

def busy_wait_cap() -> int:
    """1B.6: longest wait (seconds) for a rate-limited Groq before the one retry of the understanding call."""
    return _env_int("LLM_BUSY_WAIT_CAP_S", 8, 0, 30)

# 1B.6: why the last select() of this request returned None. {"code": 429 | timeout | loi_goi | khong_key |
# json_hong | invalid | cau_hinh_hong, "retry_in": seconds} - app.py tells a busy turn (reply "overloaded") from
# an unclear one; cau_hinh_hong = tools/ontology config unreadable during ticket conversion (E45 (e))
_select_failure: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar("sun_select_failure", default=None)
BUSY_CODES = ("429", "timeout", "loi_goi", "khong_key", "cau_hinh_hong")

def select_failure() -> Optional[dict]:
    return _select_failure.get()

_HISTORY_QUESTION_CHARS = 300

def describe_turn(answer: Any) -> str:
    """One line describing what a previous turn answered: tool/entity, factory, period, group_by, row count.
    Never the answer text and never data values (only the row count of the table shown)."""
    if not isinstance(answer, dict):
        return "no_answer"
    plan = answer.get("execution_plan")
    plan = plan if isinstance(plan, dict) else {}
    rec = answer.get("turn_record") if isinstance(answer.get("turn_record"), dict) else (
        plan.get("turn_record") if isinstance(plan.get("turn_record"), dict) else None)
    if rec:
        period = rec.get("period") if isinstance(rec.get("period"), dict) else {}
        parts = ["type=%s" % (rec.get("question_type") or "data")]
        for key in ("tool", "entity", "factory"):
            if rec.get(key):
                parts.append("%s=%s" % (key, rec[key]))
        if period:
            parts.append("period=%s(%s..%s)" % (period.get("kind") or "?", period.get("from") or "", period.get("to") or ""))
        if rec.get("group_by"):
            parts.append("group_by=%s" % ",".join(str(x) for x in (rec["group_by"] if isinstance(rec["group_by"], list) else [rec["group_by"]])))
        if rec.get("asked_back_missing"):
            parts.append("asked_back_missing=%s" % ",".join(str(x) for x in rec["asked_back_missing"]))
        # KHOAN-CHON-MAY-V1 (A): a machine ask-back lists its candidates here, so the next
        # turn's LLM sees what it is choosing among (code, name, station when known). Only
        # the structured list the service recorded; nothing is matched or ranked here.
        _cands = rec.get("may_ung_vien")
        if isinstance(_cands, list) and _cands:
            _shown = []
            for _c in _cands[:10]:
                if not isinstance(_c, dict) or not str(_c.get("ma") or "").strip():
                    continue
                _label = str(_c["ma"]).strip()
                _ten = str(_c.get("ten") or "").strip()[:40]
                _tram = str(_c.get("tram") or "").strip()[:40]
                if _ten:
                    _label += " " + _ten
                if _tram and _tram.lower() != _ten.lower():
                    _label += " (" + _tram + ")"
                _shown.append(_label)
            if _shown:
                parts.append("may_ung_vien=%s" % "; ".join(_shown))
        if isinstance(rec.get("rows"), int):
            parts.append("rows=%d" % rec["rows"])
        return " ".join(parts)
    entity = answer.get("entity") or plan.get("entity")
    if not entity:
        return "type=%s" % (answer.get("query_type") or "chat_or_ask_back")
    filters = plan.get("filters") if isinstance(plan.get("filters"), dict) else {}
    parts = ["type=data", "entity=%s" % entity]
    if filters.get("factoryCode"):
        parts.append("factory=%s" % filters["factoryCode"])
    if filters.get("from") or filters.get("to"):
        parts.append("period=?(%s..%s)" % (filters.get("from") or "", filters.get("to") or ""))
    gb = plan.get("group_by")
    if gb:
        parts.append("group_by=%s" % ",".join(str(x) for x in (gb if isinstance(gb, list) else [gb])))
    if isinstance(answer.get("result_rows"), int):
        parts.append("rows=%d" % answer["result_rows"])
    return " ".join(parts)

def history_block(turns: Any) -> str:
    """HISTORY lines (oldest first) within context_token_cap(); the oldest turns are dropped first."""
    if not isinstance(turns, list) or not turns:
        return ""
    lines = []
    for t in turns[-context_turns():] if context_turns() else []:
        if not isinstance(t, dict):
            continue
        q = " ".join(str(t.get("question") or "").split())[:_HISTORY_QUESTION_CHARS]
        lines.append("Q: %s | A: %s" % (q, describe_turn(t.get("answer"))))
    cap = context_token_cap() * 4
    while lines and sum(len(x) + 1 for x in lines) > cap:
        lines.pop(0)
    n = len(lines)
    return "\n".join("[-%d] %s" % (n - i, x) for i, x in enumerate(lines))

# 3.2-G2v2: dem duong bat: dung moc tang 2 / thieu loai_so (roi ve duong cu) / tang 2 khong tra moc.
DEM_THOI_GIAN_BAT: Dict[str, int] = {"dung_moc": 0, "thieu_loai_so": 0, "khong_moc": 0}

def _khoi_thoi_gian_prompt() -> str:
    """MOT khoi mo ta thoi_gian cho prompt khung, sinh tu ontology.khung.thoi_gian_kieu (khong ghi cung)."""
    try:
        from .domain_registry import get_registry

        k = (getattr(get_registry(), "_doc", None) or {}).get("khung") or {}
        bang = k.get("thoi_gian_kieu") or {}
        if not isinstance(bang, dict) or not bang:
            return ""
        dong = []
        nhom_khung_con = {}
        for kieu, dac in bang.items():
            if isinstance(dac, dict) and dac:
                # khung_con la sieu du lieu cua kieu cha: khong render nhu truong liet ke,
                # ma gom theo tap con de sinh dong gioi han o duoi (ten lay tu ontology).
                kc = dac.get("khung_con") if isinstance(dac, dict) else None
                if isinstance(kc, list) and kc and all(isinstance(x, str) for x in kc):
                    nhom_khung_con.setdefault(tuple(kc), []).append(str(kieu))
                phan = []
                for truong, gia in dac.items():
                    if truong in ("khung_con", "examples"):
                        continue
                    if truong == "nguyen_van_cho_phep":
                        # Metadata, not a field: rendered as "a=x|y" the model wrote it back as a key
                        # (or inside ngay), and the frame check then dropped the whole time frame.
                        # Bare key names: a "text:" label was itself copied back as a key (G5).
                        if isinstance(gia, list) and gia:
                            phan.append(", ".join(str(x) for x in gia))
                        continue
                    if isinstance(gia, dict):
                        phan.append("%s.%s" % (truong, ",".join("%s=%s" % (sk, "|".join(str(x) for x in sv)) for sk, sv in gia.items() if isinstance(sv, list))))
                    elif isinstance(gia, list):
                        phan.append("%s=%s" % (truong, "|".join(str(x) for x in gia)))
                dong.append("%s: %s" % (kieu, "; ".join(phan)))
            else:
                dong.append(str(kieu))
        # Cau chung (chep dung nguyen_van, khong dien so/from/to) da co trong
        # _RULES_KHUNG ngay truoc khoi nay trong prompt cuoi, nen khoi nay
        # chi gom schema + cac dong sinh tu ontology, khong them cau moi.
        # Dong gioi han khung con cung sinh tu khung_con cua ontology (khong
        # ghi cung ten kieu con trong .py); ham nay chi goi khi co != tat nen
        # prompt + cache key khi tat khong doi.
        gioi_han = ["khung_con(%s): %s" % (",".join(cha), " hoac ".join(con)) for con, cha in nhom_khung_con.items()]
        # 1B.3: the separate time call is gone, so its ontology examples come here, one per kind (token budget).
        vi_du = []
        for kieu, dac in bang.items():
            for ex in (dac.get("examples") or []) if isinstance(dac, dict) else []:
                if isinstance(ex, dict) and ex.get("text") and isinstance(ex.get("frame"), dict):
                    vi_du.append("%s -> %s" % (ex["text"], json.dumps(ex["frame"], ensure_ascii=False)))
                    break
        return ("\"thoi_gian\" goes ONLY inside \"khung\" (khung.thoi_gian), never in args, never at the top level:\n"
                "\"khung\":{\"thoi_gian\":{\"kieu\":\"<kieu>\"}}\n"
                "*nguyen_van keys = the question's own words, copied; top level of thoi_gian; ngay has only its listed keys; no other keys.\n"
                + " | ".join(dong) + "\n" + ("\n".join(gioi_han) + "\n" if gioi_han else "")
                + ("thoi_gian examples:\n" + "\n".join(vi_du) + "\n" if vi_du else ""))
    except Exception:
        logger.exception("[ThoiGian] khong doc duoc ontology.khung.thoi_gian_kieu cho prompt")
        return ""

# HAM-CHET V1 (GS E516): _log_so_sanh_thoi_gian removed, no production caller.

def _loai_so_tang2(plan: Any, tool: Any, reg: Any) -> Optional[str]:
    """3.2-G2v2: loai_so cho doi_moc, tu entity cua cong cu DA chon (plan, roi tool), qua bang
    ontology.khung.thoi_gian_loai_so. Khong co trong bang hoac khong thuoc tap hop dong tang 2
    thi tra None (khong doan); noi goi roi ve duong cu + ghi dem."""
    try:
        bang = ((getattr(reg, "_doc", None) or {}).get("khung") or {}).get("thoi_gian_loai_so") or {}
        ent = None
        if isinstance(plan, dict):
            ent = plan.get("entity")
        if not ent and isinstance(tool, dict):
            ent = tool.get("entity")
        loai = bang.get(ent) if isinstance(bang, dict) else None
        return loai if loai in ("san_xuat", "kho", "mua_hang", "ke_hoach", "bao_tri") else None
    except Exception:
        return None

def _cut_open_period(period: Dict[str, Any], plan: Any, tool: Any, reg: Any) -> Dict[str, Any]:
    """H67 (owner 18/10): an open period of actual figures ends today, whichever path read it.

    doi_moc already cuts the frame path; a period inherited from the saved context
    is cut by the same rule, same table (ontology cat_ky_mo):
    planned figures keep the full period, unknown kinds are left as read.

    GS E750: "today" here is the current WORKING day (H59: the working-day
    start -> the same time next calendar day), not the calendar day: before
    the working-day start (Factory Configuration, default 06:00) VN the
    working day is still yesterday. A period that carries resolved hours
    (gio_tu/gio_den of the resolved mark, never the raw question text) and
    whose end point is at or before the working-day start on the day after
    the current working day is a finished shift/hour frame inside that
    working day, so it is kept whole; any other open period is still cut,
    to the working day. No shift name is read."""
    loai_so = _loai_so_tang2(plan, tool, reg)
    if loai_so is None:
        return period
    try:
        from .kieu_thoi_gian import _day_start_hhmm, _day_start_hm, _loai_info
        if not _loai_info(loai_so).get("cat_ky_mo"):
            return period
        now = gio_vn.bay_gio()
        work_day = now.date()
        if (now.hour, now.minute) < _day_start_hm():
            work_day = date.fromordinal(work_day.toordinal() - 1)
        today = work_day.isoformat()
    except Exception:
        return period
    frm, to = str(period.get("from") or "")[:10], str(period.get("to") or "")[:10]
    if frm and to and frm <= today < to:
        gio_den = str(period.get("gio_den") or "")[:5]
        if gio_den:
            if str(period.get("nguon") or "") == "lich" and period.get("gio_tu"):
                # GS E828 (B): this end hour was resolved from the shift
                # calendar itself (a doi_moc mark with nguon 'lich'), so
                # it IS the real chain end of the frame's shift: the
                # frame is kept whole, never cut at the working-day-start mark.
                # A period whose hours did not come from the calendar
                # keeps the E750 rule below unchanged.
                return period
            limit = date.fromordinal(work_day.toordinal() + 1).isoformat()
            if (to, gio_den) <= (limit, _day_start_hhmm()):
                return period
        return dict(period, to=today)
    return period

def cut_open_period_for_entity(frm: str, to: str, entity: Any) -> tuple:
    """H67 for a period inherited from the saved context outside reconcile_with_text (multi-metric runs)."""
    from .domain_registry import get_registry

    cut = _cut_open_period({"from": frm, "to": to}, {"entity": entity}, None, get_registry())
    return cut["from"], cut["to"]

KHUNG_CACHE_PREFIX = "khung:"

def _khung_cache_key(h: str, ctx: Optional[dict]) -> str:
    """Frame-cache key (1B-G6b-v2, choice (a); key renamed in v3): on top of the
    question/context hash h, the key covers the previous frame this turn may inherit
    from (ctx last_scope_frame). The same follow-up text under a different
    last_scope_frame therefore maps to a different entry, so a cached frame that
    already carries one context's inheritance is never served to another context."""
    lf = ctx.get("last_scope_frame") if isinstance(ctx, dict) else None
    digest = __import__("hashlib").sha1(
        json.dumps(lf or {}, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]
    return KHUNG_CACHE_PREFIX + h + "|" + digest
# Dem trong tien trinh (log chi in so dem, khong in cau hoi): finish_reason=length, co / khong co khung hop le
DEM_KHUNG: Dict[str, int] = {"length": 0, "co_khung": 0, "khong_khung": 0}
# Khung da kiem cua luot tool_select gan nhat trong context request nay (ContextVar: request song song khong lan)
_khung_luot: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar("sun_khung_luot", default=None)
_thoi_gian_luot: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar("sun_thoi_gian_luot", default=None)

def khung_luot() -> Optional[dict]:
    return _khung_luot.get()

def thoi_gian_luot() -> Optional[dict]:
    return _thoi_gian_luot.get()

_RULES_KHUNG = (
    "Them truong \"khung\" (object) mo ta cach ban HIEU cau, cac truong tren giu nguyen:\n"
    "\"khung\":{\"loai_cau\":\"data|about_result|gop_y|chat|khai_bao|lenh_nguong\","
    "\"chu_the\":\"san_xuat|he_thong|xa_giao|cach_dung|khong_ro\",\"chi_so\":[\"<khoa chi so>\"],"
    "\"chieu\":[\"<khoa chieu>\"],\"cum_ky_nguyen_van\":\"<chuoi con cua cau>\","
    "\"nha_may_nguyen_van\":\"<chuoi con>\",\"tham_chieu_cau_truoc\":true|false,"
    "\"doi_tuong\":[{\"nguyen_van\":\"<chuoi con>\",\"loai\":\"<loai>\"}],"
    "\"pham_vi\":{\"<khoa>\":{\"gia_tri\":\"<gia tri>\",\"nguyen_van\":\"<chuoi con>\"}},"
    "\"hien_thi\":{\"ten_ma\":\"ten|ma|ca_hai\",\"bieu_do\":\"bar|line|pie\",\"cot\":[\"<khoa>\"],"
    "\"an_cot\":[\"<khoa>\"]},"
    "\"sap_xep\":{\"chieu\":\"tang|giam\",\"nguyen_van\":\"<chuoi con>\"},"
    "\"lenh_nguong\":{\"che_do\":\"ke_lai|ra_lenh\",\"nguyen_van\":\"<chuoi con>\","
    "\"nguong\":[{\"nguyen_van\":\"<so chep tu cau>\"}]},"
    "\"chua_hieu\":[{\"nguyen_van\":\"<chuoi con>\",\"loai\":\"ky|doi_tuong|pham_vi|khac\"}]}\n"
    "- Moi truong \"nguyen_van\" / \"cum_ky_nguyen_van\" / \"nha_may_nguyen_van\" CHEP DUNG chu trong cau, khong doi,"
    " khong dich. Khong co thi bo truong.\n"
    "- KHONG dien so nao ngoai chu chep tu cau; khong doan ngay.\n"
    "- chu_the=cach_dung: hoi cach dung / thao tac (vd 'huong dan tra hang').\n"
    "- Phan nao khong hieu (ky la, ten doi tuong khong ro) -> ghi vao chua_hieu, khong doan.\n"
    "- loai_cau=khai_bao: nguoi dung khai ho so cua minh (vd 'tôi phụ trách line CAS01'); doi_tuong loai cua_toi ="
    " cum 'của tôi / my / 내' chep nguyen van.\n"
    "- loai_cau=lenh_nguong: cau dat nguong canh bao. che_do=ra_lenh khi nguoi dung YEU CAU dat / bao theo nguong"
    " ('báo khi OEE dưới 80%'), ke_lai khi chi KE nguong da co / gia dinh.\n"
    "- sap_xep: tang = thap nhat truoc (bottom, ít nhất), giam = cao nhat truoc (top, nhiều nhất)."
    " hien_thi.an_cot: cot nguoi dung bao bo / an.\n"
    "- pham_vi.ca: so ca chep dung tu cau ('ca 2' -> ca_2); 'ca đêm' / 'ca ngày' khong noi 8h / 12h -> ca_dem /"
    " ca_ngay, khong doan ma.\n"
    "- doi_tuong loai nhan / lo / serial: ma chep NGUYEN VAN tu cau (ma toan so cung chep dung tung chu so).\n"
) + (
    # 1B: kept as its own literal so the Korean-string ratchet keeps the hash of the block above
    "- Cau noi gia tri pham_vi cua cong cu da chon (DANH MUC) -> BAT BUOC ghi pham_vi, khong chua_hieu.\n"
    "- hien_thi.bieu_do: nguoi dung xin ve bieu do (cot -> bar, duong -> line, tron -> pie). Xin ve tu bang VUA hien"
    " ('dua theo du lieu tren', 'bang nay') -> kind=about_result, loai_cau=about_result; cau xin so lieu moi kem"
    " bieu do -> kind=data.\n"
    "- hien_thi KHONG co gia tri mac dinh: chi dien truong nguoi dung NOI RO o cau nay"
    " (xin hien ten hay ma -> ten_ma; xin an / bo cot -> an_cot)."
    " Cau khong noi cach hien thi -> BO HAN truong hien_thi, khong chep mau.\n"
    "- thoi_gian thi hien tai: cau hoi so lieu o thi hien tai ma khong co cum thoi gian nao khac (dang chay, dang"
    " lam, hien tai, bay gio, now, currently) = HOM NAY: kieu ky_lich don_vi=ngay vi_tri=nay, nguyen_van = dung"
    " chu chi hien tai trong cau (vd 'đang'). KHONG lay ky cua ngu canh cho cau nay.\n"
)

def _khung_danh_muc() -> str:
    """Danh muc khoa cho prompt khung tu ontology.khung (doc moi lan; loi -> chuoi rong, prompt van hop le)."""
    try:
        from .domain_registry import get_registry

        k = (getattr(get_registry(), "_doc", None) or {}).get("khung") or {}
        pv = k.get("pham_vi") or {}
        loai = [str(x) for x in (k.get("doi_tuong_loai") or {})]
        return ("DANH MUC KHUNG: doi_tuong.loai: %s | pham_vi: %s | chi_so them: %s | loai_cau them: %s\n" % (
            ", ".join(loai),
            # 1B-G6b (S2): key[tools]=values, compact so the rule below fits the prompt budget
            "; ".join("%s[%s]=%s" % (kk, ",".join(str(c) for c in ((vv or {}).get("cong_cu") or [])),
                                     "/".join(str(g) for g in ((vv or {}).get("gia_tri") or {})))
                      for kk, vv in pv.items() if isinstance(vv, dict)),
            ", ".join(str(x) for x in (k.get("chi_so_them") or [])),
            ", ".join(str(x) for x in (k.get("loai_cau_them") or []))))
    except Exception:
        logger.exception("[Khung] khong doc duoc ontology.khung cho prompt")
        return ""

def _chua_hieu_loai_prompt() -> str:
    """Chua_hieu kinds for the tier-1 frame prompt, from the single source shared with hieu_cau
    (ontology.khung.chua_hieu_loai). No kind is typed here, so adding a kind to the ontology is enough
    for both the validator and this prompt. Read failure -> a single fallback kind, never a typed list."""
    try:
        from .domain_registry import get_registry

        kinds = ((getattr(get_registry(), "_doc", None) or {}).get("khung") or {}).get("chua_hieu_loai")
        clean = [str(x).strip().lower() for x in (kinds or []) if isinstance(x, str) and str(x).strip()]
        seen = []
        for kind in clean:
            if kind not in seen:
                seen.append(kind)
        if seen:
            return "|".join(seen)
    except Exception:
        logger.exception("[Khung] khong doc duoc ontology.khung.chua_hieu_loai cho prompt")
    return "khac"

def _build_messages(user_input: str, ctx: dict, locale: str, khung: bool = False, thoi_gian: bool = True) -> list:
    # 3.2-R: thoi_gian=False drops the time schema from the built prompt. goi_tool_select passes False when the time flag is on (time is understood by a separate call); direct callers keep the original behaviour.
    ctx_line = json.dumps({k: v for k, v in {
        "factory": ctx.get("factory_code"),
        "tool_truoc": ctx.get("last_tool"),
        "loai_du_lieu_truoc": ctx.get("last_entity"),
        "tu_ngay": ctx.get("last_time_from"),
        "den_ngay": ctx.get("last_time_to"),
        "chieu_nhom_truoc": ctx.get("last_group_by"),
        "line_dang_loc": ctx.get("line_codes"),
        # 1B.4 stores the period kind of the table on screen; follow-ups keep that kind
        "kieu_ky_truoc": ctx.get("last_time_kind"),
    }.items() if v}, ensure_ascii=False)
    # The constant keeps its original bytes (a ratchet hashes its Hangul example); the effective kind list is
    # generated from the ontology at build time, replacing the template list below. If the template ever stops
    # matching, the prompt keeps the template list and the G2 test (patched ontology) goes red.
    # MUSE-PR-BUILD: PROMPT_BUILD=spec swaps the system prompt for the spec-built one
    # (app/planner/prompt_build.py); any other value keeps the legacy assembly below,
    # byte for byte. The flag is read at call time, like tra_kho_chat_bat.
    _spec_mode = str(os.getenv("PROMPT_BUILD") or "").strip().lower() == "spec"
    rules_khung = _RULES_KHUNG.replace("ky|doi_tuong|pham_vi|khac", _chua_hieu_loai_prompt(), 1) if khung else ""
    sys = _RULES + _factory_rule() + ((rules_khung + (_khoi_thoi_gian_prompt() if thoi_gian else "") + _khung_danh_muc()) if khung else "") + "CONG CU:\n" + _tool_lines()
    if _spec_mode:
        from .prompt_build import build_system_prompt

        sys = build_system_prompt()
    if not _spec_mode:
        sys += _ONE_BRAIN_RULES
    hist = history_block(ctx.get("history"))
    usr = ("NGU CANH: %s\nHISTORY (oldest first):\n%s\nSUMMARY_OLDER:\nNOW: %s\nNGON NGU: %s\nCAU HOI: %s"
           % (ctx_line or "{}", hist or "(none)", gio_vn.bay_gio().strftime("%Y-%m-%d %H:%M"), locale, user_input))
    return [{"role": "system", "content": sys}, {"role": "user", "content": usr}]

# 1B.3: how the selector reads the window. Static text, so the system prompt stays the same across turns.
_ONE_BRAIN_RULES = (
    "\nHISTORY = previous turns of this session: the question verbatim and a one-line description of what was "
    "answered. Use it and NGU CANH to resolve follow-ups (\"theo tung line\", \"con DJVN?\", "
    "\"vay defect thi sao\"): pick the tool and dimensions the follow-up means, and keep factory and filters of the "
    "table on screen unless the question names others. Time comes ONLY from the words of CAU HOI: if it names no "
    "period, set thoi_gian kieu=khong_co (the code keeps the period of the table on screen, with its kind, or asks "
    "back when there is none). Never copy numbers or dates from HISTORY.\n"
    "If the LAST HISTORY turn is type=ask_back and CAU HOI only supplies what it asked for (asked_back_missing: a "
    "period, a factory, a line...), CAU HOI answers that question: kind=data with the tool, factory and filters of "
    "that asked question plus the value CAU HOI gives. If CAU HOI is a new question or chat, ignore the ask_back.\n"
)

# ------------------------------------------------------------------ kiem tra
def _factory_from_llm(raw: Any) -> Tuple[str, bool]:
    """Factory the model wrote -> (configured key, unknown).

    Thin delegation to the one factory rule (scope_filters.factory_from_llm,
    E138-R1 V4): this module only calls it. The name stays so the existing
    callers and their test seam keep working unchanged.
    """
    from .scope_filters import factory_from_llm

    return factory_from_llm(raw)

def _factory_from_frame(obj: dict, khung: Any, question: Any = None) -> dict:
    """args.factory empty but the same LLM answer named one factory in the frame -> use that name.

    Supervisor 04/11 L0: Haiku sometimes left args empty while writing nha_may_nguyen_van "nhà máy DJVN";
    _validate then took the session factory (TMS numbers for a DJVN question). The frame field is the
    model's own reading, already checked to be a substring of the question (hieu_cau); the verbatim name
    (never the frame's API code, which is the test key on production) goes through _factory_from_llm
    like any factory the model writes. Several factories (a list) stay with the multi-factory branch.

    Both set and different (supervisor 04/11 13:4x: "thế còn TMS ?" after a DJVN table kept DJVN1 from
    the context): the frame name is what the user typed in THIS turn, args.factory may be carried from
    the context, so the frame name wins when it resolves to a configured key. A frame name that resolves
    to nothing never overrides a factory the model did write. The override needs the question itself to
    name exactly one factory (thuc_the, the one factory reader): "sản lượng DJVN so với TMS" names two, the
    frame may carry only the compared one, so the model's args stay and the multi-factory branch decides
    (MUSE-R-1BH5 q2). No question passed -> no override.
    """
    if not isinstance(obj, dict) or not isinstance(khung, dict):
        return obj
    args = obj.get("args") if isinstance(obj.get("args"), dict) else {}
    named = khung.get("nha_may_nguyen_van")
    if str(obj.get("kind") or "").strip().lower() != "data" or not isinstance(named, str) or not named.strip():
        return obj
    if str(args.get("factory") or "").strip():
        if _factories_named(question) != 1:
            return obj
        typed, unknown = _factory_from_llm(named)
        if unknown or not typed or typed == _factory_from_llm(args.get("factory"))[0]:
            return obj
    out = dict(obj)
    out["args"] = dict(args, factory=named.strip())
    return out

def _factories_named(question: Any) -> int:
    """How many factories the question names (thuc_the.nha_may_trong_cau); "all factories" counts as two."""
    if not isinstance(question, str) or not question.strip():
        return 0
    try:
        from . import thuc_the

        found = thuc_the.nha_may_trong_cau(question)
    except Exception:  # noqa: BLE001 - reader broken: not sure -> no override
        return 0
    if found.get("tat_ca"):
        return 2
    return len({str(x).strip().upper() for x in (found.get("ma") or []) if str(x).strip()})

def _factory_out_of_codes(args: dict) -> dict:
    """args.line / model / equipment whose whole value is a factory name or code (factory_registry) -> factory.

    MUSE-R-1BH4 q2: the model may still put "DJVN" in args.model despite the prompt; _validate copied it as a
    model filter (0 rows) and kept the session factory. Real model / line codes carry digits and never equal
    a factory name, so only an exact registry match moves; args.factory the model wrote is kept.
    """
    from . import factory_registry as fr

    known = {str(x).strip().upper() for pair in fr.LIVE_MAP.items() for x in pair}
    moved = [k for k in ("line", "model", "equipment")
             if isinstance(args.get(k), str) and args[k].strip().upper() in known]
    if not moved:
        return args
    out = {k: v for k, v in args.items() if k not in moved}
    if not str(out.get("factory") or "").strip():
        out["factory"] = args[moved[0]].strip()
    return out

# 1B-G1 (S2): requires_one (dem_serial: one machine) is decided in this order.
# 1. The frame names an object of that kind (doi_tuong of the kind, a station
#    for the machine slot, or a not-understood phrase holding a machine word):
#    it is identified by a real equipment code in args, when the
#    owner-approved catalogue (ten_goi.yaml) resolves the phrase to one
#    equipment / process code for the factory, or when the phrase carries a
#    name of its own: the service resolves that name against the KG
#    (kg_station_resolver). Unidentified - no name ("1 may", "may do") -
#    asks back, even when the model did not ask. E46: naming a station is
#    enough; a station is never asked back for a machine (L0 6951c267).
# 2. Nothing named: the model's missing key is kept unless the plan is an
#    aggregate - group_by in args, dimensions in the frame, or a follow-up of
#    a data turn that had a group_by (the question inherits that breakdown).
_REQ_ONE_ITEM_KINDS = {"may": ("may", "tram", "cong_doan")}
_REQ_ONE_ARG_CODES = {"may": ("equipment",)}
_REQ_ONE_CATALOGUE_KEYS = {"may": ("equipmentCode", "processCode")}

def _frame_for_validate(obj, ctx, khung):
    if isinstance(khung, dict):
        return khung
    if isinstance(ctx, dict) and isinstance(ctx.get("khung"), dict):
        return ctx["khung"]
    try:
        current = khung_luot()
    except Exception:
        current = None
    if isinstance(current, dict):
        return current
    if isinstance(obj, dict) and isinstance(obj.get("khung"), dict):
        return obj["khung"]
    return None

def _named_items(frame, kind):
    """Verbatim phrases the frame names for a requires_one kind."""
    kinds = _REQ_ONE_ITEM_KINDS.get(kind, (kind,))
    out = []
    for item in frame.get("doi_tuong") or [] if isinstance(frame, dict) else []:
        if isinstance(item, dict) and str(item.get("loai") or "").strip().lower() in kinds:
            phrase = item.get("nguyen_van")
            if isinstance(phrase, str) and phrase.strip():
                out.append(phrase.strip())
    if kind == "may":
        import unicodedata
        for item in frame.get("chua_hieu") or [] if isinstance(frame, dict) else []:
            phrase = item.get("nguyen_van") if isinstance(item, dict) else None
            if not isinstance(phrase, str) or not phrase.strip():
                continue
            plain = unicodedata.normalize("NFD", phrase.replace("đ", "d").replace("Đ", "D"))
            plain = "".join(c for c in plain if unicodedata.category(c) != "Mn")
            if _DS_MAY_RE.search(plain) or _DS_MAY_RE.search(phrase):
                out.append(phrase.strip())
    return out

def _catalogue_resolves(phrase, factory, kind):
    try:
        from .ten_goi_map import tim_ten_goi
        hit = tim_ten_goi(phrase, factory or "")
    except Exception:  # noqa: BLE001 - no catalogue -> not identified (ask back)
        return False
    filters = hit.get("filters") if isinstance(hit, dict) else None
    return isinstance(filters, dict) and any(filters.get(k) for k in _REQ_ONE_CATALOGUE_KEYS.get(kind, ()))

def _unresolved_phrase(frame, args, kind):
    """First named phrase of this kind that is not identified, else None. GS-QUYET 04/11 B(b) + B66: only a
    phrase with no name of its own ("1 may", "may do") is unidentified at this step; any other name
    ("tram EOLE", "may airleak test 1", "tram final" on a named line) is left to the service, which resolves
    it against the KG (kg_station_resolver) and asks or answers "not found" itself. E46 removed the old
    line-conflict ask-back: naming a station is enough.
    A resolved line segment inside the phrase is not a name of its own (1B-P2)."""
    if any(isinstance(args.get(k), str) and args.get(k).strip() for k in _REQ_ONE_ARG_CODES.get(kind, ())):
        return None
    for phrase in _named_items(frame, kind):
        if _catalogue_resolves(phrase, args.get("factory"), kind):
            continue
        # E46: a named station is enough; the KG resolver (not the short
        # ten_goi.yaml catalogue) decides which line the station is on, so
        # a station the short catalogue places on another line is left to
        # the service instead of asking for a machine (L0 6951c267).
        if not _phrase_has_name(phrase, frame, args):
            return phrase
    return None

# "1 may", "mot tram", "one machine", "a station", Korean "machine/equipment one" (accent-stripped text):
# the question asks about ONE machine it does not name, so it is no aggregate even when the frame dropped the phrase.
_ONE_UNNAMED_ITEM_RE = re.compile(
    r"(?<!\w)(?:1|mot|one|a|single)\s+(?:cai\s+|chiec\s+)?(?:may|tram|thiet\s*bi|machines?|stations?|equipment)(?!\w)"
    r"|(?:\uae30\uacc4|\uc124\ube44|\uc7a5\ube44)\s*(?:\ud558\ub098|\ud55c\s*\ub300|1\s*\ub300)", re.IGNORECASE)

def _one_unnamed_item_in_question(question, args, kind):
    """The question's own words for one unnamed machine (12d9d511 "cho 1 may thi sao ?"), else None."""
    if kind != "may" or any(isinstance(args.get(k), str) and args.get(k).strip() for k in _REQ_ONE_ARG_CODES.get(kind, ())):
        return None
    from .ten_goi_map import chuan
    raw = str(question or "")
    found = _ONE_UNNAMED_ITEM_RE.search(raw)
    if found:
        return found.group(0)
    plain = chuan(raw)
    found = _ONE_UNNAMED_ITEM_RE.search(plain)
    if not found:
        return None
    return raw[found.start():found.end()] if len(raw) == len(plain) else found.group(0)

_LINE_CODE_RE = re.compile(r"^[A-Za-z]{2}\d{2}$")

def _named_lines(frame, args):
    """Line codes the turn names: the line argument and the frame's line phrases resolved by the catalogue."""
    out = set()
    if isinstance(args.get("line"), str) and args["line"].strip():
        out.add(args["line"].strip().upper())
    for item in frame.get("doi_tuong") or [] if isinstance(frame, dict) else []:
        if not isinstance(item, dict) or str(item.get("loai") or "").strip().lower() != "line":
            continue
        phrase = str(item.get("nguyen_van") or "").strip()
        if _LINE_CODE_RE.match(phrase):
            out.add(phrase.upper())
            continue
        try:
            from .ten_goi_map import tim_ten_goi
            code = (tim_ten_goi(phrase, args.get("factory") or "").get("filters") or {}).get("lineCode")
        except Exception:  # noqa: BLE001 - no catalogue -> line unknown
            code = None
        if code:
            out.add(str(code).upper())
    return out

# Grammar words that point at an object without naming it: counts,
# determiners and quantifiers only (accent-stripped, lower case). The
# object-type words themselves are NOT listed here: they come from the
# shared ontology source via _generic_object_type_phrases() below, the
# same source hieu_cau._object_type_phrases reads, so a type name the
# ontology adds (or drops) is picked up here with no second list.
_GENERIC_OBJECT_WORD_RE = re.compile(
    r"(?<!\w)(?:mot|cai|chiec|do|nay|nao|kia|ay|the|a|an|one|that|this|which|some|any|\d+)(?!\w)", re.IGNORECASE)
# Korean grammar words only (counts / determiners / quantifiers, written
# as code points so no Hangul literal lives in this file): han, eoneu,
# geu, dae. The Korean type words are NOT listed here: they come from
# the shared source below.
_GENERIC_OBJECT_WORD_KO = tuple("".join(map(chr, w)) for w in (
    (0xD55C,), (0xC5B4, 0xB290), (0xADF8,), (0xB300,)))

_TYPE_PHRASES_CACHE_KEY = None
_TYPE_PHRASES_CACHE: Tuple[Tuple[str, ...], ...] = ()


def _plural_type_phrase(phrase):
    """Regular English plural of one Latin-script type phrase, if any:
    the last token takes s, or es after s/x/ch/sh. Non-Latin tokens
    (Vietnamese, Korean) have no such plural."""
    if not phrase:
        return None
    last = phrase[-1]
    if not last or not last.isascii() or not last.isalpha():
        return None
    plural = last + ("es" if last.endswith(("s", "x", "ch", "sh")) else "s")
    return phrase[:-1] + (plural,)


def _generic_object_type_phrases():
    """All object-type phrases from the shared ontology source, longest
    first, plus their regular English plurals.

    The source is hieu_cau._object_type_phrases, called once per frame
    kind in ontology khung.doi_tuong_loai (the same mapping that function
    reads): the ontology maps the kind to a domain-model type, whose
    vi/en/ko names live in the domain-model type table. No type word is listed
    here, so the set can only change with the config. A type word the
    config does not hold (old 'node'/'nodes', and Korean gigye) is
    therefore NOT re-added here; see CAN-S2.
    The result is cached by the stamp of ontology.yaml (already read
    here) and by the identity of the shared function, so an ontology
    change or a replaced function is picked up, while the loader calls
    are not repeated for every phrase (about 0.25s uncached for all
    kinds). A domain-model name change inside one long-lived process
    is picked up only on restart: the shared source exposes no
    freshness stamp for that file, so this file cannot watch it
    without touching it (see CAN-S2). An unreadable source yields no
    phrases: a bare type word is then treated as a name, which is the
    observable failure the shared-source test guards.
    """
    global _TYPE_PHRASES_CACHE_KEY, _TYPE_PHRASES_CACHE
    try:
        from .hieu_cau import _object_type_phrases as _shared_phrases
    except Exception:  # noqa: BLE001 - no shared source -> no type phrases
        return ()
    try:
        _st = _ONTOLOGY.stat()
        stamp = (_st.st_mtime_ns, _st.st_size)
    except OSError:
        stamp = None
    key = (stamp, id(_shared_phrases))
    if stamp is not None and _TYPE_PHRASES_CACHE and _TYPE_PHRASES_CACHE_KEY == key:
        return _TYPE_PHRASES_CACHE
    phrases = set()
    try:
        mapping = _ontology_khung().get("doi_tuong_loai")
    except Exception:  # noqa: BLE001 - no config -> no type phrases
        mapping = None
    if isinstance(mapping, dict):
        for loai in mapping:
            try:
                phrases.update(_shared_phrases(loai))
            except Exception:  # noqa: BLE001 - one kind unreadable -> skip it
                continue
    for phrase in list(phrases):
        plural = _plural_type_phrase(phrase)
        if plural is not None:
            phrases.add(plural)
    result = tuple(sorted(phrases, key=len, reverse=True))
    if stamp is not None:
        _TYPE_PHRASES_CACHE_KEY = key
        _TYPE_PHRASES_CACHE = result
    return result


def _strip_type_phrases(tokens):
    """Tokens with every shared-source type phrase removed, longest
    first, in one left-to-right pass. A phrase that is only type words
    (plus the grammar words removed before this step) leaves nothing."""
    phrases = _generic_object_type_phrases()
    if not phrases:
        return list(tokens)
    kept = []
    i = 0
    while i < len(tokens):
        hit = next((p for p in phrases if tuple(tokens[i:i + len(p)]) == p), None)
        if hit is not None:
            i += len(hit)
        else:
            kept.append(tokens[i])
            i += 1
    return kept

def _line_rows(factory):
    """Catalogue rows of kind line for a factory, else []."""
    try:
        from .ten_goi_map import _load
        rows = [m for _k, ms in _load().get(str(factory or "").upper(), []) for m in ms]
    except Exception:  # noqa: BLE001 - no catalogue -> no line known
        return []
    return [m for m in rows if m.get("loai") == "line"]

def _contains_tokens(tokens, pattern):
    if not pattern or len(pattern) > len(tokens):
        return False
    return any(tuple(tokens[i:i + len(pattern)]) == pattern for i in range(len(tokens) - len(pattern) + 1))

def _line_segment_patterns(tokens, frame, args):
    """Token tuples naming a line inside a phrase, longest first.

    Sources: lines already named by the turn (args.line, the frame's
    line items resolved by the catalogue, and those items' verbatim
    text), catalogue line names resolving to a named code, and line
    segments found inside the phrase itself (a "line <code>" segment,
    a catalogue line name the catalogue resolves, or a bare code of a
    catalogue line). No new word list: every surface form comes from
    the named lines or the catalogue."""
    from .ten_goi_map import chuan, tim_ten_goi
    factory = args.get("factory") if isinstance(args, dict) else None
    patterns = set()
    named = _named_lines(frame, args)
    for code in named:
        low = code.lower()
        patterns.add(("line", low))
        patterns.add((low,))
    if isinstance(frame, dict):
        for item in frame.get("doi_tuong") or []:
            if isinstance(item, dict) and str(item.get("loai") or "").strip().lower() == "line":
                toks = tuple(chuan(str(item.get("nguyen_van") or "")).split())
                if toks:
                    patterns.add(toks)
    rows = _line_rows(factory)
    for row in rows:
        if str(row.get("ma") or "").upper() not in named:
            continue
        name = tuple(chuan(row.get("ten_goi") or "").split())
        if name:
            patterns.add(name)
            if name[0] != "line":
                patterns.add(("line",) + name)
    for i, tok in enumerate(tokens):
        if tok == "line" and i + 1 < len(tokens) and _LINE_CODE_RE.match(tokens[i + 1]):
            patterns.add(("line", tokens[i + 1]))
    known_codes = {str(row.get("ma") or "").lower() for row in rows if row.get("ma")}
    for row in rows:
        name = tuple(chuan(row.get("ten_goi") or "").split())
        if not name:
            continue
        candidates = [name]
        if name[0] != "line":
            candidates.append(("line",) + name)
        for cand in candidates:
            if not _contains_tokens(tokens, cand):
                continue
            try:
                code = (tim_ten_goi(" ".join(cand), factory or "").get("filters") or {}).get("lineCode")
            except Exception:  # noqa: BLE001 - no catalogue -> segment unresolved
                code = None
            if code:
                patterns.add(cand)
    for tok in tokens:
        if _LINE_CODE_RE.match(tok) and tok in known_codes:
            patterns.add((tok,))
    return sorted(patterns, key=len, reverse=True)

def _strip_line_segments(tokens, patterns):
    """Tokens with line segments removed, plus a connector right before one.

    A connector is removed only when it stands immediately before a
    removed line segment; it is never removed anywhere else."""
    # Folded Vietnamese/English connectors only: the BAI59 ratchet forbids
    # any new Hangul string in app code, so no Korean particle is listed
    # here (see XONG.txt). Line segments themselves still strip.
    connectors = {"o", "tai", "cua", "at", "in", "on", "of"}
    removed = [False] * len(tokens)
    i = 0
    while i < len(tokens):
        if removed[i]:
            i += 1
            continue
        match = None
        for pattern in patterns:
            end = i + len(pattern)
            if end <= len(tokens) and tuple(tokens[i:end]) == pattern and not any(removed[i:end]):
                match = pattern
                break
        if match is None:
            i += 1
            continue
        if i > 0 and not removed[i - 1] and tokens[i - 1] in connectors:
            removed[i - 1] = True
        for j in range(i, i + len(match)):
            removed[j] = True
        i += len(match)
    return [tok for tok, gone in zip(tokens, removed) if not gone]

def _phrase_has_name(phrase, frame=None, args=None):
    """True when the phrase keeps a word after resolved line segments, a
    connector right before one, and the generic object words, counts
    and determiners are removed. The object-type words are the shared
    ontology phrases (_generic_object_type_phrases); the grammar words
    are the built-in lists above. Without a frame/args context no line
    segment is known, so the old behaviour is kept."""
    from .ten_goi_map import chuan
    text = chuan(phrase)
    if frame is not None or args is not None:
        tokens = text.split()
        tokens = _strip_line_segments(tokens, _line_segment_patterns(tokens, frame or {}, args or {}))
        text = " ".join(tokens)
    rest = _GENERIC_OBJECT_WORD_RE.sub(" ", text)
    # chuan() folds through NFD, which splits Hangul syllables into jamo
    # the composed generic words above can never match; recompose before
    # removing them (KHOAN-E138-KHE19).
    import unicodedata
    rest = unicodedata.normalize("NFC", rest)
    for w in _GENERIC_OBJECT_WORD_KO:
        rest = rest.replace(w, " ")
    # Type words from the shared source. A Korean type word is glued to
    # its particle, so single-token Korean phrases are removed as a
    # substring first, exactly as the old Korean list did; every other
    # type phrase is removed as whole tokens below, so a type word inside
    # a longer Latin/Vietnamese word never strips it.
    for _phrase in _generic_object_type_phrases():
        if len(_phrase) == 1 and not _phrase[0].isascii():
            rest = rest.replace(_phrase[0], " ")
    rest = " ".join(_strip_type_phrases(rest.split()))
    # Determiner words from the shared config (ontology khung.
    # object_reference_words, GS E118) name no object either; the short
    # built-in Korean list above misses some of them, so whole tokens
    # equal to a config word are dropped as well (KHOAN-E138-KHE19).
    try:
        _refs_cfg = _ontology_khung().get("object_reference_words")
    except Exception:  # noqa: BLE001 - no config -> built-in lists only
        _refs_cfg = None
    if isinstance(_refs_cfg, dict):
        _refs = {unicodedata.normalize("NFC", str(w)).lower()
                 for _words in _refs_cfg.values() if isinstance(_words, (list, tuple))
                 for w in _words if str(w).strip()}
        if _refs:
            rest = " ".join(tok for tok in rest.split() if tok.lower() not in _refs)
    return bool(re.search(r"[^\W_]", rest))

def _aggregate_plan(args, frame, ctx, tool=None, question=""):
    # A follow-up inherits the breakdown of the last data turn: of the same tool always, of
    # another tool only when the question carries a continuation word (ontology.follow_up_markers).
    # Owner 6314caaa: "how many serials?" after an output-by-line table still asks the machine;
    # "what about serials?" after the same table continues it.
    if args.get("group_by"):
        return True
    if isinstance(frame, dict) and frame.get("chieu"):
        return True
    # E312: the breakdown comes only from the ticket frame (chieu, the
    # checked form of the ticket's chia_theo). No chieu on the frame -> no
    # breakdown here; the raw question is never re-read for one.
    follow = isinstance(frame, dict) and frame.get("tham_chieu_cau_truoc") is True
    # PR-S2 (E40, H64): a new question that states its own period and names no object asks about the whole
    # factory ("오늘 TMS에서 시리얼이 몇 개 스캔됐어?"); the service picks the machines. Callers reach this only
    # when nothing of the kind is named. A follow-up with no period of its own still goes by the history below.
    _tg = frame.get("thoi_gian") if isinstance(frame, dict) else None
    if not follow and isinstance(_tg, dict) and str(_tg.get("kieu") or "") not in ("", "khong_co", "khong_ro"):
        return True
    from . import turn_record as _tr
    for turn in reversed((ctx or {}).get("history") or []):
        rec = _tr.record_of(turn)
        if isinstance(rec, dict) and rec.get("question_type") == "data":
            if not rec.get("group_by"):
                # An answered turn of the same tool already went through without
                # recording a breakdown, so the next question of that tool does
                # not ask it again, whether or not the model flagged the
                # follow-up. The tool's declared group_by list is only the
                # dimensions it may group by (read from tools.yaml); it is
                # not the breakdown this turn recorded, so it must not
                # block the same-tool fast path for any dimension.
                _t = tool_by_name(tool) if tool else None
                return bool(_t) and rec.get("tool") == tool
            if not follow:
                return False
            if rec.get("tool") == tool:
                return True
            from .domain_registry import is_follow_up
            return is_follow_up(question)
    return False

def _ambiguous_ask(plan, frame, question):
    """1B-G1 (S2): the question names a phrase listed in ontology.ambiguous_phrases with no pin of one tool ->
    clarify plan listing the candidate tools. Applies when the plan picks a candidate tool, or chats while the
    frame keeps the phrase as not understood. Anything else -> None (the plan stands)."""
    from .domain_registry import _bo_dau, ambiguous_tools

    kind = str((plan or {}).get("kind") or "").strip().lower()
    if kind not in ("data", "chat"):
        return None
    amb = ambiguous_tools(question)
    if not amb:
        return None
    if kind == "data":
        if plan.get("tool") not in amb["tools"]:
            return None
    else:
        phrase = _bo_dau(amb["phrase"])
        items = (frame or {}).get("chua_hieu") if isinstance(frame, dict) else None
        if not any(isinstance(i, dict) and phrase in _bo_dau(str(i.get("nguyen_van") or ""))
                   for i in (items if isinstance(items, list) else [])):
            return None
    out = {"kind": "clarify", "missing": ["loai_so_lieu"], "candidates": amb["tools"], "phrase": amb["phrase"]}
    fac = ((plan.get("args") or {}).get("factory") if kind == "data" else None)
    if fac:
        out["factory"] = fac
    return out

def _normalize_llm_obj(obj: Any) -> Any:
    """New-shape LLM answer -> old shape: loai_cau becomes kind, and the frame
    (khung) gains the old loai_cau / chu_the from the mapping table, so the
    code below this point reads exactly the contract it always read. An
    unknown loai_cau passes through untouched: _validate rejects it as an
    unknown kind. Old-shape answers are returned unchanged."""
    if not isinstance(obj, dict):
        return obj
    raw = obj.get("loai_cau")
    if not isinstance(raw, str):
        return obj
    from .sentence_kind import resolve_sentence_kind

    entry = resolve_sentence_kind(raw)
    if entry is None:
        return obj
    kind, old_loai_cau, chu_the = entry
    out = {k: v for k, v in obj.items() if k != "loai_cau"}
    out["kind"] = kind
    frame = obj.get("khung")
    if isinstance(frame, dict):
        frame = dict(frame)
        if old_loai_cau is not None:
            frame.setdefault("loai_cau", old_loai_cau)
        frame.setdefault("chu_the", chu_the)
        out["khung"] = frame
    return out

def _unique_metrics_tool(frame: Any) -> Optional[dict]:
    """The one requires_one tool the frame's metrics point at, else None: every metric must be in
    that tool's list and at least one metric must be that tool's alone. A shared metric alone, or a
    set spanning several tools, names nothing."""
    if not isinstance(frame, dict):
        return None
    cs = [str(x).strip() for x in (frame.get("chi_so") or []) if str(x).strip()]
    if not cs:
        return None
    all_t = tools()
    hits = []
    for cand in all_t:
        rq = [str(x).strip() for x in (cand.get("requires_one") or []) if str(x).strip()]
        mets = [str(x) for x in (cand.get("metrics") or [])]
        if not rq or not all(c in mets for c in cs):
            continue
        if any(all(c not in [str(y) for y in (o.get("metrics") or [])] for o in all_t if o is not cand)
               for c in cs):
            hits.append(cand)
    return hits[0] if len(hits) == 1 else None

def _turn_breakdown(frame: Any, question: str = "") -> bool:
    """The turn asks for a breakdown: the ticket frame carries chieu (the
    checked form of the ticket's chia_theo). E312: the raw question is
    never re-read for a breakdown the ticket did not state. A period alone
    is not a breakdown: concept and how-to questions name periods too."""
    return bool(isinstance(frame, dict)
                and [c for c in (frame.get("chieu") or []) if str(c).strip()])

def _bare_fragment_followup(frame: Any, question: str = "") -> bool:
    """A follow-up that is only a bare fragment, read from the ticket frame
    alone (E312): the ticket marks the turn as referring to the previous
    turn (tham_chieu_cau_truoc) and its frame names no object and no
    breakdown dimension -- the turn only continues the previous query
    with a bare metric / subject name. The prompt's own follow-up rule
    (a bare metric name in a follow-up asks for data) is what the model
    is echoing when it still files such a fragment as an object ask-back.
    A turn whose frame names an object or a dimension is a full request
    about it, not a fragment. The raw question is never re-read."""
    if not isinstance(frame, dict) or frame.get("tham_chieu_cau_truoc") is not True:
        return False
    if [x for x in (frame.get("doi_tuong") or []) if x]:
        return False
    if [c for c in (frame.get("chieu") or []) if str(c).strip()]:
        return False
    return True

def _scope_frame_with_history_display(ctx: Any) -> Dict[str, Any]:
    """The scope frame a new turn inherits from: the stored scope frame,
    completed with the display mode when an earlier turn set one. The mode
    a user picks for the result on screen (name instead of code) is sticky
    until they change it, and the turn that set it records it on its turn
    record, which rides with the message history — a channel that survives
    independently of the session scope store."""
    base = ctx.get("last_scope_frame") if isinstance(ctx, dict) else None
    out: Dict[str, Any] = dict(base) if isinstance(base, dict) else {}
    ht = out.get("hien_thi") if isinstance(out.get("hien_thi"), dict) else {}
    if isinstance(ht.get("ten_ma"), str) and ht.get("ten_ma").strip():
        return out
    _prev_frame = khung_luot()
    if isinstance(_prev_frame, dict):
        _pht = _prev_frame.get("hien_thi") if isinstance(_prev_frame.get("hien_thi"), dict) else {}
        _pm = _pht.get("ten_ma")
        if isinstance(_pm, str) and _pm.strip() in ("ten", "ma", "ca_hai"):
            out["hien_thi"] = {"ten_ma": _pm.strip()}
            return out
    hist = ctx.get("history") if isinstance(ctx, dict) else None
    if isinstance(hist, list):
        from . import turn_record as _tr_hd
        for turn in reversed(hist):
            rec = _tr_hd.record_of(turn)
            if isinstance(rec, dict):
                dm = rec.get("display_mode")
                if isinstance(dm, str) and dm.strip():
                    out["hien_thi"] = {"ten_ma": dm.strip()}
                    return out
            ans = turn.get("answer") if isinstance(turn, dict) else None
            ep = ans.get("execution_plan") if isinstance(ans, dict) else None
            disp = ((ep.get("filters") or {}).get("_display") if isinstance(ep, dict) else None)
            mode = disp.get("name_code") if isinstance(disp, dict) else disp
            if isinstance(mode, str) and mode.strip() in ("ten", "ma", "ca_hai"):
                out["hien_thi"] = {"ten_ma": mode.strip()}
                return out
    return out

def _note_display_mode(frame: Any) -> None:
    """Note the name/code display mode an about_result turn's validated frame carries, while
    that frame is the current one: the exit save records it into the stored scope frame
    (turn_record), so a following data turn inherits the mode instead of clearing it unseen."""
    mode = ((frame.get("hien_thi") or {}).get("ten_ma")) if isinstance(frame, dict) else None
    if isinstance(mode, str) and mode.strip():
        from . import turn_record as _tr_dm
        _tr_dm.note_display_mode(mode)

def _plan_with_frame(plan: Any, frame: Any) -> Any:
    """Carry the turn's validated frame on the data plan itself.

    to_semantic_plan reads the frame from the plan first and only then
    from the turn ContextVar (khung_luot). That variable is not
    guaranteed to still hold this turn's frame when the planner runs:
    selection and planning can sit in different async contexts of the
    same request, and the executed plan then silently loses the
    frame's scope/display block (a display mode inherited from an
    earlier about_result turn never reached the plan). A data plan
    that carries its own validated frame is read the same way in
    every context. A plan already carrying a frame (a cached plan
    restored with its own) is left untouched."""
    if isinstance(plan, dict) and plan.get("kind") in ("data", "about_result") \
            and isinstance(frame, dict) and frame \
            and not isinstance(plan.get("khung"), dict):
        plan = dict(plan)
        plan["khung"] = frame
    return plan

def _refers_to_conversation(khung: Any, question: str = "") -> bool:
    """The turn points back at the subject already under discussion: the
    ticket's validated frame marks it as a follow-up
    (tham_chieu_cau_truoc). E312: demonstrative words in the raw question
    no longer decide this; the ticket flag is the only source."""
    return isinstance(khung, dict) and khung.get("tham_chieu_cau_truoc") is True

def _last_record_type(ctx: Any) -> Optional[str]:
    """question_type of the newest turn record in the selector window, else None."""
    from . import turn_record as _tr
    for turn in reversed((ctx or {}).get("history") or []):
        rec = _tr.record_of(turn)
        if isinstance(rec, dict) and rec.get("question_type"):
            return str(rec["question_type"])
    return None

def _window_has_record_type(ctx: Any, kind: str) -> bool:
    """True when any turn record in the selector window has this question_type. The newest
    record alone does not always show what the conversation is about: a guidance turn that
    internally re-ran a query can be recorded as data, while the turns before it are chat."""
    from . import turn_record as _tr
    for turn in (ctx or {}).get("history") or []:
        rec = _tr.record_of(turn)
        if isinstance(rec, dict) and rec.get("question_type") == kind:
            return True
    return False

def _direct_question(khung: Any) -> bool:
    """The turn actually asks something, as opposed to a bare fragment
    naming a subject: the ticket files it under a question sentence kind.
    Every known kind except the ask-back kind (hoi_lai) states a question
    or a request; a turn the ticket itself files as hoi_lai, or with no
    kind at all, is not a direct question. E312: the raw question's
    punctuation and interrogative words no longer decide.

    The frame that reaches validation (hieu_cau._kiem_khung) carries no
    loai_cau: it carries the kind / chu_the pair sentence_kind mapped the
    sentence kind to, and hoi_lai maps to no frame at all. So a checked
    frame is a direct question when its kind is one of the frame kinds
    sentence_kind's table produces. A raw ticket frame that still carries
    loai_cau keeps the old reading."""
    if not isinstance(khung, dict):
        return False
    loai = str(khung.get("loai_cau") or "").strip().lower()
    if loai:
        return loai != "hoi_lai"
    kind = str(khung.get("kind") or "").strip().lower()
    if not kind:
        return False
    from .sentence_kind import SENTENCE_KIND_MAP

    return kind in {fk for _pk, fk, _ct in SENTENCE_KIND_MAP.values() if fk}

def _factory_only_turn(question: str, khung: Optional[dict]) -> bool:
    """The turn names a factory and nothing else: the ticket's factory is
    set verbatim while every word of the question belongs to that factory
    name. A factory alone is not a guidance topic, whichever kind the
    model gave the turn."""
    khung = khung if isinstance(khung, dict) else {}
    verbatim = str(khung.get("nha_may_nguyen_van") or "").strip()
    if not verbatim:
        return False
    if khung.get("chi_so") or khung.get("doi_tuong"):
        return False
    from .domain_registry import _bo_dau
    factory_words = set(_bo_dau(verbatim.lower()).split())
    words = [w.strip("?.,!") for w in _bo_dau(str(question or "").lower()).split()]
    words = [w for w in words if w]
    return bool(words) and all(w in factory_words for w in words)

def _bare_topic_after_askback(obj: dict, khung: Any, ctx: Any, question: str = "") -> bool:
    """A bare subject said right after the system asked back for a topic:
    the ticket carries no tool and no metric, and it does not file the
    turn as a direct question (loai_cau) -- the user is naming the
    subject, not asking how to do anything; a subject alone is still not
    a complete request, so the ask-back stands. A turn the ticket files
    as a question kind (a how-to / process question included), or one
    following a normal turn, is untouched. E312: the raw question's
    punctuation and how-to wording no longer decide this."""
    if not isinstance(khung, dict) or obj.get("tool"):
        return False
    if [str(x).strip() for x in (khung.get("chi_so") or []) if str(x).strip()]:
        return False
    if _direct_question(khung):
        return False
    return _last_record_type(ctx) == "ask_back"

def _pending_askback_tool(ctx: Any) -> Optional[dict]:
    """The tool the newest ask-back turn in the selector window was about,
    or None. Turn records carry the plan's tool (turn_record.build), so an
    ask-back that asked for an object of one tool names that tool here; an
    ask-back about a topic (or with no tool) names nothing, and an older
    ask-back behind a newer one is never used."""
    from . import turn_record as _tr
    for turn in reversed((ctx or {}).get("history") or []):
        rec = _tr.record_of(turn)
        if isinstance(rec, dict) and rec.get("question_type") == "ask_back":
            name = str(rec.get("tool") or "").strip()
            return tool_by_name(name) if name else None
    return None


def _period_fragment(khung: Any) -> bool:
    """A follow-up fragment that only restates a period: the frame refers
    to the previous turn, names no object and no breakdown dimension (the
    bare-fragment reading), and states a period -- a time kind other than
    khong_co / khong_ro, with no frame time error. Guidance wording never
    decides this; only the checked frame's fields do."""
    if not _bare_fragment_followup(khung):
        return False
    tg = khung.get("thoi_gian") if isinstance(khung, dict) else None
    if not isinstance(tg, dict) or tg.get("loi"):
        return False
    return str(tg.get("kieu") or "").strip() not in ("", "khong_co", "khong_ro")


def _ontology_metrics() -> dict:
    """ontology.metrics, through the same stamp cache _ontology_khung keeps."""
    _ontology_khung()
    doc = _ONT_DOC if isinstance(_ONT_DOC, dict) else {}
    mets = doc.get("metrics")
    return mets if isinstance(mets, dict) else {}


def _tool_from_frame_metrics(frame: Any) -> Optional[dict]:
    """The tool a no-tool data frame names through its metrics alone (E298).

    The frame must carry at least two metric keys, every key must be in
    ontology.metrics, and every key must have a tool under multi_metric's
    own choice law (_tool_for_metric: the tools listing the key, preferring
    the one whose entity equals the key's ontology entity). The chosen tool
    is the FIRST key's tool, in frame order - the standing convention for
    multi-object frames, whose ticket tool is the first metric's tool;
    plan_metrics deactivates that choice there and runs each metric on its
    own tool. Anything else (fewer than two keys, an unknown key, a key
    with no tool) names nothing: no guessing. The question text is never
    read here."""
    if not isinstance(frame, dict):
        return None
    cs = [str(x).strip() for x in (frame.get("chi_so") or []) if str(x).strip()]
    if len(cs) < 2:
        return None
    mets = _ontology_metrics()
    if not mets:
        return None
    from .multi_metric import _tool_for_metric

    all_t = tools()
    names = []
    for c in cs:
        spec = mets.get(c)
        if not isinstance(spec, dict):
            return None
        name = _tool_for_metric(all_t, c, spec.get("entity"))
        if name is None:
            return None
        names.append(name)
    return tool_by_name(names[0])


def _generic_frame_objects(frame: Any) -> List[dict]:
    """Frame doi_tuong items that name no specific object (GS E136).

    The E136 rewrite keeps the generic phrase in the frame of a du_lieu
    ticket, but a hoi_lai ticket already had it dropped from the frame, so
    this is empty there and for tickets that named no object at all.
    """
    if not isinstance(frame, dict):
        return []
    try:
        from . import hieu_cau as _hc
    except Exception:  # noqa: BLE001 - no generic-object rule -> no item counts
        return []
    out = []
    for _it in frame.get("doi_tuong") or []:
        try:
            if isinstance(_it, dict) and _hc._is_generic_object(_it):
                out.append(_it)
        except Exception:  # noqa: BLE001 - unreadable item -> not generic
            continue
    return out


def _is_bare_generic_object(item: dict) -> bool:
    """A generic object phrase made ONLY of type words (GS E484 (a)).

    _is_generic_object also accepts a type word with a determiner or count
    word ("tram nay", "this machine"): that phrase still points at one
    specific object, so asking back stays right. A bare type word ("kho",
    "line") points at nothing, so the slot is vacuous. Determiner words
    come from ontology khung.object_reference_words, never hardcoded here.
    """
    try:
        from . import hieu_cau as _hc
    except Exception:  # noqa: BLE001 - no reference words -> not bare
        return False
    _refs = _hc._reference_words()
    for _tok in _hc._fold_word(item.get("nguyen_van")).split():
        if _tok in _refs or _tok.isdigit():
            return False
    return True


def _validate(obj: dict, ctx: dict, khung: Optional[dict] = None, question: str = "") -> Optional[dict]:
    """Doi ket qua cua LLM thanh ke hoach an toan, hoac None neu khong dung duoc."""
    obj = _normalize_llm_obj(obj)
    from .scope_filters import is_factory_code

    kind = str(obj.get("kind") or "").strip().lower()
    if kind not in ("data", "about_result", "chat", "clarify"):
        return None
    # E312-TS-S3 (B): a period-only fragment after an ask-back about one
    # tool continues that tool's question -- the same continuation the
    # bare-fragment rule below applies when the ticket itself names the
    # tool. It is not guidance chat and not a new topic, whichever kind
    # the model filed the fragment under. Route it as a data plan of the
    # asked tool with its requires_one keys missing; the data checks
    # below decide the object (named / inherited / ask back again).
    _continued = False
    if kind in ("chat", "clarify") or (kind == "data"
                                        and isinstance(khung, dict)
                                        and str(khung.get("chu_the") or "").strip().lower() == "cach_dung"):
        _pend = _pending_askback_tool(ctx) if _period_fragment(khung) else None
        if _pend is not None and str(obj.get("tool") or "").strip() in ("", _pend["name"]):
            logger.info("[Schema] period fragment after %s ask-back -> continue %s", _pend["name"], _pend["name"])
            obj = dict(obj, tool=_pend["name"], missing=[str(x).strip() for x in (_pend.get("requires_one") or []) if str(x).strip()])
            kind = "data"
            _continued = True
    # PR-S2 (E39): a how-to question (frame chu_the=cach_dung) is chat. This used to be a prompt line
    # ("cach_dung -> kind=chat"); the mapping is fixed, so code applies it whatever kind the model wrote.
    if not _continued and isinstance(khung, dict) and str(khung.get("chu_the") or "").strip().lower() == "cach_dung":
        if kind == "chat" and _factory_only_turn(question, khung):
            # The turn names only a factory; that is not a how-to topic, so
            # the topic ask-back stands (see the helper).
            return {"kind": "clarify", "missing": ["topic"]}
        if kind == "chat" and _bare_topic_after_askback(obj, khung, ctx, question):
            # The model read a bare subject after an ask-back as a how-to topic; it names no
            # process and asks nothing, so the topic ask-back stands (see the helper).
            return {"kind": "clarify", "missing": ["topic"]}
        _ef_cd = _frame_for_validate(obj, ctx, khung)
        _cand_cd = _unique_metrics_tool(_ef_cd) if kind == "chat" else None
        if _cand_cd and _turn_breakdown(_ef_cd, question):
            # The frame the model filed as how-to still names one tool's
            # metrics and asks for a breakdown ("cho tung line"): that is a
            # data question mislabeled, not a how-to topic, and the data
            # checks below decide it. A period alone keeps the how-to.
            obj = dict(obj, tool=_cand_cd["name"], missing=[])
            kind = "data"
        else:
            if kind != "chat":
                logger.info("[Schema] how-to frame (cach_dung) -> chat")
            return {"kind": "chat"}
    if kind == "chat":
        # Same mislabel without the how-to frame: a chat / out-of-scope label
        # whose frame names one tool's metrics and asks for a breakdown is a
        # data question for that tool; the data checks below decide it.
        _ef = _frame_for_validate(obj, ctx, khung)
        _cand = _unique_metrics_tool(_ef)
        if _cand and _turn_breakdown(_ef, question):
            obj = dict(obj, tool=_cand["name"], missing=[])
            kind = "data"
    if kind == "clarify":
        # 1B-G2 (S2): a clarify that names a tool and misses only requires_one keys of that tool is a data plan
        # with those keys missing; the data checks below decide whether they really are (aggregate, named object).
        _ct = tool_by_name(obj.get("tool"))
        _cm = [str(m).strip() for m in (obj.get("missing") or []) if str(m).strip()]
        if not _cm and isinstance(khung, dict) and any(
                isinstance(c, dict) and str(c.get("loai") or "") == "doi_tuong"
                for c in (khung.get("chua_hieu") or [])):
            # The model left the missing list empty but recorded in chua_hieu that the
            # one thing it could not resolve is an object; that is the same statement
            # as missing the object, so the branches below see it the same way.
            _cm = ["doi_tuong"]
        _req = [str(x).strip() for x in ((_ct or {}).get("requires_one") or [])]
        if _ct and _req and _cm and set(_cm) <= {"doi_tuong"}:
            # The ticket vocabulary names the missing object generically
            # ("doi_tuong"); the tool names the same slot by its requires_one
            # key. Translate only when the data checks below have something
            # to decide with (a named or unnamed object phrase, a breakdown,
            # or a bare fragment follow-up), so they decide the ask-back
            # exactly as for a legacy plan that wrote the key itself; a
            # standalone ask-back with none of those keeps the generic topic
            # clarify. The frame read here is the effective one (the checked
            # frame, else the ticket's own frame), the same frame the data
            # checks below validate against.
            _kf = _frame_for_validate(obj, ctx, khung)
            _args0 = obj.get("args") if isinstance(obj.get("args"), dict) else {}
            _decidable = isinstance(_kf, dict) and (
                _bare_fragment_followup(_kf, question) or bool(_kf.get("chieu"))
                or any(_named_items(_kf, _m) or _one_unnamed_item_in_question(question, _args0, _m)
                       for _m in _req))
            if _decidable:
                obj = dict(obj, missing=list(_req))
                _cm = list(_req)
        _dk = khung if isinstance(khung, dict) else _frame_for_validate(obj, ctx, khung)
        if not _ct and _cm and set(_cm) <= {"doi_tuong"} and isinstance(_dk, dict):
            # The model asked back for an object without naming a tool, but the
            # frame's metrics can name it: when every metric belongs to one
            # requires_one tool and at least one metric is that tool's alone,
            # the clarify is about that tool's object, and the data checks
            # below decide it (aggregate, named object) as for a named tool.
            # The frame read here is the effective one, as in the named-tool
            # translation above.
            _cs = [str(x).strip() for x in (_dk.get("chi_so") or []) if str(x).strip()]
            # Only an aggregate frame or a follow-up names the tool this way: a
            # bare metric question with just its own period stays an ask-back.
            # An aggregate frame is one whose ticket frame carries chieu (the
            # checked chia_theo), the same reading _aggregate_plan gives it
            # (E312: the raw question is never re-read for a breakdown).
            _anchored = _dk.get("tham_chieu_cau_truoc") is True or _turn_breakdown(_dk, question)
            if _cs and _anchored:
                _all_t = tools()
                for _cand in _all_t:
                    _rq = [str(x).strip() for x in (_cand.get("requires_one") or []) if str(x).strip()]
                    _mets = [str(x) for x in (_cand.get("metrics") or [])]
                    if not _rq or not all(c in _mets for c in _cs):
                        continue
                    if any(all(c not in [str(y) for y in (_o.get("metrics") or [])]
                               for _o in _all_t if _o is not _cand) for c in _cs):
                        _ct, _cm, _req = _cand, list(_rq), list(_rq)
                        obj = dict(obj, tool=_cand["name"], missing=list(_rq))
                        break
        if _ct and _cm and set(_cm) <= {"doi_tuong"} and not all(m in _req for m in _cm) \
                and _bare_fragment_followup(khung, question):
            # A bare fragment follow-up that names a tool is a continuation of the previous data
            # question, not an object ask-back: route it as a data plan of that tool with its
            # requires_one keys missing, and the data checks below decide (aggregate / named).
            obj = dict(obj, tool=_ct["name"], missing=list(_req))
            _cm = list(_req)
        if not _ct and _cm and set(_cm) <= {"doi_tuong"} \
                and (_refers_to_conversation(khung) or _direct_question(khung)) \
                and (_last_record_type(ctx) == "chat"
                     or (_direct_question(khung) and _last_record_type(ctx) != "ask_back"
                         and _window_has_record_type(ctx, "chat"))):
            # A follow-up about the subject already under discussion in an ongoing guidance
            # conversation: the ticket marks the reference (tham_chieu_cau_truoc) or files
            # the turn as a direct question (loai_cau). The topic is in the history, so there
            # is nothing to ask back for. The ask-back boundary only covers topics that
            # cannot be resolved from history. A direct question also counts when the newest
            # record is not the chat one (a guidance turn that re-ran a query is recorded as
            # data), as long as the window still holds a chat turn and the system is not
            # itself waiting for a topic.
            return {"kind": "chat"}
        _gen = _generic_frame_objects(_dk)
        _drop = False
        if _ct and _cm and set(_cm) <= {"doi_tuong"}:
            _gk = {str(_g.get("loai") or "").strip().lower() for _g in _gen}
            _covered = any(
                _k in _REQ_ONE_ITEM_KINDS.get(_r, (_r,)) for _r in _req for _k in _gk)
            if _gen and not _covered and all(_is_bare_generic_object(_g) for _g in _gen):
                # GS E484 (a): the ticket's object is only a bare type word and
                # the tool requires no object of that kind (tools.yaml
                # requires_one, expanded by _REQ_ONE_ITEM_KINDS): drop the
                # object and run the tool factory-wide; the data checks below
                # decide the plan, and the factory in args marks its scope.
                logger.info("[Schema] generic object dropped, %s runs factory-wide", _ct["name"])
                obj = dict(obj, missing=[])
                _drop = True
            elif _req:
                # GS E484 (b): the tool requires one object of a kind this
                # generic phrase belongs to, or the ticket names no object at
                # all: ask back for the tool's requires_one key, never a bare
                # topic. The decidable cases above already fell through to the
                # data checks as a data plan missing that key.
                logger.info("[Schema] generic object for %s -> clarify %s", _ct["name"], ",".join(_req))
                return {"kind": "clarify", "missing": list(_req)}
        if not _drop and not (_ct and _cm and all(m in _req for m in _cm)):
            return {"kind": "clarify", "missing": ["topic"]}
        kind = "data"
    spec = _spec_phep_tinh(obj.get("phep_tinh")) if kind != "chat" else None
    if kind != "data":
        return {"kind": kind, "phep_tinh": spec} if spec else {"kind": kind}

    t = tool_by_name(obj.get("tool"))
    if not t:
        # The model declared a data question but named no tool: the frame's metrics can still name
        # it, under the same unique-metric rule the clarify path uses. Shared or mixed metrics
        # name nothing and the answer stays unusable, exactly as before.
        _cand = _unique_metrics_tool(_frame_for_validate(obj, ctx, khung))
        if _cand:
            t = _cand
            obj = dict(obj, tool=_cand["name"])
    if not t:
        # E298: the unique rule names nothing when the metrics span several
        # tools, but a data frame whose every metric has a tool is still a
        # data question: the first metric's tool stands for the plan, and
        # plan_metrics runs each metric on its own tool.
        _cand = _tool_from_frame_metrics(_frame_for_validate(obj, ctx, khung))
        if _cand:
            logger.info("[Schema] no tool named; frame metrics name tool %s", _cand["name"])
            t = _cand
            obj = dict(obj, tool=_cand["name"])
    if not t:
        logger.info("[Schema] cong cu khong co trong danh sach: %s", obj.get("tool"))
        return None

    args = _factory_out_of_codes(obj.get("args") if isinstance(obj.get("args"), dict) else {})
    out: Dict[str, Any] = {"kind": "data", "tool": t["name"], "entity": t["entity"], "args": {}}
    # K4-E4: a from/to pair the model wrote is dropped below (dates never
    # come from the model), but it still proves the ticket stated its own
    # period; record that proof structurally before the drop, so a later
    # inheritance fill landing on the same period is not marked inherited.
    _stated_frm, _stated_to = _e4_period_from_window(args)
    if _stated_frm and _stated_to:
        out["_scope_stated"] = {"period": True}

    fac, unknown = _factory_from_llm(args.get("factory"))
    fac_inherited = False
    if unknown:
        # A factory the model named but no configured key matches: ask, never swap in the session factory.
        logger.info("[Schema] factory named by the model is not configured -> ask back")
        out["missing"] = ["factory"]
    elif not fac:
        fac = str(ctx.get("factory_code") or "").strip().upper()
        fac_inherited = bool(fac)
    if fac:
        out["args"]["factory"] = fac
        if fac_inherited:
            # K4-E4: the factory was filled from the session, not stated by
            # this ticket, so E4 must not read its match with the prior
            # table as the ticket restating the table scope.
            out["_inherited"] = {"factory": True}
    elif _factories_named(question) >= 2:
        # Several factories named in the question stay with the multi-factory
        # branch: it runs each permitted factory, never asks for one.
        pass
    else:
        # KHOAN-NHOM-0811 group 2: every data tool needs a factory. When
        # neither the question nor the session names one, ask back for it
        # instead of running with no factory. The model often leaves
        # "factory" out of its missing list when the question simply never
        # mentions one, so the missing list alone cannot be trusted here.
        out["missing"] = ["factory"]
    # 1B-G1-v2 (replaces E10): a requires_one key survives only when
    # the frame names an object of that kind that is not identified.
    # group_by is irrelevant here: an aggregate question names no such
    # object, so its key is dropped whether the model wrote group_by
    # or forgot it. No frame -> no requires_one key is kept or added.
    req_one = [str(x).strip() for x in (t.get("requires_one") or []) if str(x).strip()]
    frame = _frame_for_validate(obj, ctx, khung)
    if req_one and frame is not None:
        llm_missing = [str(m).strip() for m in (obj.get("missing") or [])]
        scope_args = dict(args, factory=out["args"].get("factory") or args.get("factory"))
        phrases = {}
        for m in req_one:
            if m in (out.get("missing") or []):
                continue
            phrase = _unresolved_phrase(frame, scope_args, m)
            if phrase is None and not _named_items(frame, m):
                phrase = _one_unnamed_item_in_question(question, scope_args, m)
            if phrase is not None:
                out.setdefault("missing", []).append(m)
                phrases[m] = phrase
            elif (m in llm_missing or ("doi_tuong" in llm_missing
                                       and not _bare_fragment_followup(frame, question))) \
                    and not _named_items(frame, m) \
                    and not _aggregate_plan(args, frame, ctx, t["name"], question):
                # "doi_tuong" in the ticket's missing list is the model's
                # generic name for this same requires_one slot (see the
                # clarify branch): it counts as the model reporting the
                # object missing, unless the plan is an aggregate, an object
                # is named, or the turn is a bare fragment continuing the
                # conversation's own query. A missing entry that already
                # names the key itself is kept under the old rule.
                out.setdefault("missing", []).append(m)
        if phrases:
            out["missing_phrases"] = phrases

    # PR-S2 (E39): dates never come from the model. reconcile_with_text and the rule parsers compute from/to
    # from the user's words or the table on screen; a from/to the model wrote is dropped here, so no path
    # (including the LLM hoi_sau plan, which skips reconcile) can carry it to a service.

    allowed =[str(x) for x in (t.get("group_by") or [])]
    # E916: a tool that declares group_by: [] (an empty list, explicitly
    # declared) offers no breakdown dimension, so a group_by the model
    # wrote is dropped below instead of leaking through the
    # known-dimension filter (an empty allowed list must not read as
    # "unlimited"). A tool that does not declare group_by keeps the old
    # behaviour, and a non-empty allowed list keeps E158-D-V2 as is.
    _group_by_empty = "group_by" in t and not allowed
    # E158-D-V2: a dimension the user asked for but this tool does not offer
    # must reach QueryBuilder (its diagnose decides unsupported, B105), not
    # be silently dropped here: keep every dimension of the known vocabulary
    # (the union of tools.yaml group_by lists, in the canonical template
    # name processType for the process alias pair); unknown words still drop.
    _known_dims = {str(d) for _t in tools() for d in (_t.get("group_by") or [])} | {"processType"}
    try:  # the ticket vocabulary also unions the ontology dimension keys
        from .domain_registry import get_registry as _gr_dims  # (ticket_schema), e.g. prodStatus
        _known_dims |= {str(k) for k in ((_gr_dims()._doc.get("dimensions") or {}) if isinstance(_gr_dims()._doc, dict) else {})}
    except Exception:  # noqa: BLE001 - no registry -> the tools.yaml union above still applies
        pass
    gb = args.get("group_by")
    gb = [gb] if isinstance(gb, str) else (gb if isinstance(gb, list) else [])
    gb = [("processType" if str(x).strip() in ("process", "processType") else str(x).strip())
          for x in gb if str(x).strip() in _known_dims or str(x).strip() in ("process", "processType")]
    seen, gb_clean = set(), []
    for g in gb:
        if g not in seen:
            seen.add(g)
            gb_clean.append(g)
    if gb_clean and not _group_by_empty:
        out["args"]["group_by"] = gb_clean[:2]          # template chi ho tro toi da 2 chieu
    elif _group_by_empty and args.get("group_by") is not None:
        logger.debug("[Schema] %s declares group_by: []; dropping group_by", t["name"])

    # d(B): the object keys come from tools.yaml common_args (object_arg_keys), so an
    # object kind the config adds (process) is not dropped by a hand-written list.
    for k in sorted(object_arg_keys()):
        v = str(args.get(k) or "").strip()
        if v:
            out["args"][k] = v.upper()
    # GS B(b): a line named by one long code-shaped token (letters and digits,
    # longer than every catalogue line code: all are 4 chars) that the name
    # catalogue cannot resolve and whose code no factory's line list holds
    # names no line that exists, so the object is not identified and the plan
    # asks back for the line. Word names and short labels (EOLE, L1, ROTOR A)
    # carry no such shape and stay with the service, whose catalogue is
    # fuller than ten_goi.yaml.
    _line_v = out["args"].get("line")
    _line_toks = _line_v.split() if isinstance(_line_v, str) else []
    if _line_toks and _line_toks[0] == "LINE":
        _line_toks = _line_toks[1:]
    _line_c = _line_toks[0] if len(_line_toks) == 1 else ""
    if len(_line_c) >= 5 and any(c.isalpha() for c in _line_c) and any(c.isdigit() for c in _line_c):
        def _line_in_catalogue(_code):
            from .ten_goi_map import _load as _tg_load, tim_ten_goi as _tg_find
            if any(str(m.get("ma") or "").upper() == _code
                   for _items in _tg_load().values() for _k, _ms in _items for m in _ms
                   if m.get("loai") == "line"):
                return True
            return bool(((_tg_find(_code, out["args"].get("factory") or "").get("filters") or {}).get("lineCode")))
        _line_known = False
        try:
            _line_known = _line_in_catalogue(_line_c)
        except Exception:  # noqa: BLE001 - no catalogue -> the shape alone does not prove a line is missing
            _line_known = True
        if not _line_known:
            # KHOAN-KO-MA-LATIN-LOP-CHAN-SUA-V1: the token may be a catalogue
            # code glued to the Korean line type name (either side). Split it
            # with the single shared script splitter (_split_latin_hangul);
            # only when the Hangul part is a line type name is the bare Latin
            # part looked up, and a catalogue hit keeps the line as that code.
            _bare = _line_bare_code(_line_c)
            if _bare:
                try:
                    if _line_in_catalogue(_bare):
                        out["args"]["line"] = _bare
                        _line_known = True
                except Exception:  # noqa: BLE001 - no catalogue -> keep the old behaviour below
                    pass
        if not _line_known:
            del out["args"]["line"]
            out.setdefault("missing", []).append("line")
    try:
        top = int(args.get("top") or 0)
        if top > 0:
            out["args"]["top"] = min(top, 100)
    except (TypeError, ValueError):
        pass
    if str(args.get("detail") or "").strip().lower() in ("true", "1", "yes"):
        out["args"]["detail"] = True
    # B11b2: chi_so chi nhan khi cong cu khai bao (hoi_sau) va dung mot trong hai gia tri
    cs = str(args.get("chi_so") or "").strip().lower()
    if cs in HOI_SAU_CHI_SO and "chi_so" in (t.get("extra") or {}):
        out["args"]["chi_so"] = cs
    # E138-R5B (C5) + KHOAN-412 (7.5, CAN-S2 A): trace keys, produced by ticket_adapter for the
    # truy_vet tool only (its code / direction / code-kind args; the serial chain adds 'serial' / 'serial_no').
    if t.get("name") == "truy_vet":
        _ma = str(args.get("ma") or "").strip()
        if _ma: out["args"]["ma"] = _ma[:200]
        _ch = str(args.get("chieu") or "").strip().lower()
        if _ch in ("nguoc", "xuoi", "serial"): out["args"]["chieu"] = _ch
        _tn = str(args.get("ten") or "").strip().lower()
        if _tn in ("label_no", "lot_no", "serial_no"): out["args"]["ten"] = _tn
        # KHOAN-76 V4 (7.6): same-lot scope from the ticket (ticket_adapter 'cung_lo').
        _cl = str(args.get("cung_lo") or "").strip()
        if _cl: out["args"]["cung_lo"] = _cl[:40]
    # E138-R3: catalogue listing keys, produced by ticket_adapter for the
    # danh_muc tool only (its listing level / parent node args).
    if t.get("name") == "danh_muc":
        _lv = str(args.get("list") or "").strip().lower()
        if _lv in ("line", "tram", "may"): out["args"]["list"] = _lv
        _pv = str(args.get("parent") or "").strip()
        if _pv: out["args"]["parent"] = _pv[:200]
    # KHOAN-411A (D): the screen tool's only own argument is screen, the span of the
    # question that names the screen (menu name or code), copied verbatim. It is
    # checked with the same verbatim rule as the *_nguyen_van fields
    # (hieu_cau._la_chuoi_con: substring on a word boundary, accents optional);
    # an empty or non-verbatim value drops the tool, as an invalid verbatim
    # field drops the field. The kept value is the span as written in the question.
    if t.get("name") == "man_hinh":
        from .hieu_cau import _bo_dau as _hc_bo_dau, _chuan as _hc_chuan, _dat_cau_hoa as _hc_case, _la_chuoi_con as _hc_span
        _hc_case(question)
        _q = _hc_chuan(str(question or ""))
        _screen = _hc_span(args.get("screen"), _q, _hc_bo_dau(_q))
        if not _screen:
            logger.info("[Schema] man_hinh screen is not a verbatim span of the question -> drop tool")
            return None
        out["args"]["screen"] = _screen
    # KHOAN-MAN-HINH-DUOC-XEM-SUA-V1: the list tool's only own argument is
    # screen, the span of the question that names one screen (menu name or
    # code), copied verbatim with the same rule as man_hinh. Unlike
    # man_hinh, a missing or non-verbatim screen does NOT drop the tool:
    # the ticket still answers as the list (the safe fallback), it just
    # loses the one-screen check. Without this branch _validate drops the
    # arg, so the check path is unreachable from the real selector.
    if t.get("name") == "danh_sach_man_hinh":
        from .hieu_cau import _bo_dau as _hc_bo_dau, _chuan as _hc_chuan, _dat_cau_hoa as _hc_case, _la_chuoi_con as _hc_span
        _hc_case(question)
        _q = _hc_chuan(str(question or ""))
        _screen = _hc_span(args.get("screen"), _q, _hc_bo_dau(_q))
        if _screen:
            out["args"]["screen"] = _screen
    if spec:
        out["phep_tinh"] = spec
    return out

_TIME_DIMS = ("month", "date", "week", "quarter", "year", "shift")
# B73: cau HOI TIEP tren bang loi ("chi tiet la loi gi the ?" sau "the hom qua ?", H1859.10) = hoi LOAI loi. Chi ap khi
# cau truoc la loi: cau dau phien "hom qua TMS co loi gi khong" la hoi co/khong (B65-4d B6), khong tu chia symptom.
_SYMPTOM_ASK_NOI = re.compile(
    r"l[oỗ]i\s+g[iì](?![^\W\d_])|chi\s*ti[eế]t\s+l[oỗ]i(?![^\W\d_])|"
    r"l[oỗ]i\s+(?:thu[oộ]c\s+)?lo[aạ]i\s+n[aà]o(?![^\W\d_])|"          # B74: "loi loai nao", "loi thuoc loai nao"
    r"what\s+(?:kinds?\s+of\s+|types?\s+of\s+)?(?:defects?|errors?)|(?:무슨|어떤)\s*불량|불량\s*(?:유형|종류)",
    re.IGNORECASE)

# ------------------------------------------- B65-4c: bang cu co tra loi duoc cau nay khong
# Eval a2bc113 (15/10): bo chon xep about_result cho cau hoi tiep xin CHIEU moi ("line nao bi loi nhieu nhat?" sau
# bang theo trieu chung), CHI SO moi, NHA MAY khac ("the con DJVN?") -> Sun doc lai bang cu roi tu choi / tra chu
# thuan. Truoc B65-4 cong regex phia sau van keo cac cau nay ve truy van. Nay so cau voi CHINH bang vua xem (cot,
# chieu nhom, nha may, ky) theo lop dau vao — khong theo cau chu. Khong chac -> truy van lai (an toan hon tu choi).
# HAM-CHET V4b (GS E516): _TACH_CHIEU_KO_RE removed, no production caller
# HAM-CHET V4b (GS E516): _NHA_MAY_KHAC_RE removed, no production caller

def _ten_nha_may_trong(text: Any) -> List[str]:
    """MOI ten nha may da biet trong cau (khoa env + khoa / ma API factory_registry, cho phep cach / gach giua ky tu
    "dj vn 1"). B65-7: mot cua thuc_the — "NXT-01" khong con bi doc thanh ten (B09c2b5a)."""
    from . import thuc_the

    return thuc_the.ten_nha_may_go(text)
# Cong cu luat (R0) da co duong rieng; khong doi sang doc bang cu
_TOOL_LUAT = ("truy_vet", "hoi_sau", "dem_serial")

def _co_cot(ten: str, cot: set) -> bool:
    # BAI59v3: bang luu chi so dang ty le duoi cot <ten>_pct (oee -> oee_pct,
    # chi_so._co_cot_pct) chu khong phai dung ten chuan; khong nhan thi cau
    # hoi bang cu co neu chi so se bi day oan sang truy van moi.
    t = str(ten or "").strip().lower()
    return t in cot or (t + "_pct") in cot or (t + "_percent") in cot

def _chi_so_co_trong_bang(mid: str, cot: set, mdefs: dict, sau: int = 0) -> bool:
    """Chi so co san trong bang (ten chuan / truong nguon) hoac tinh lai duoc tu cac cot co san (depends_on)."""
    d = mdefs.get(mid) if isinstance(mdefs.get(mid), dict) else {}
    if _co_cot(mid, cot) or any(_co_cot(f, cot) for f in (d.get("source_fields") or [])):
        return True
    deps = d.get("depends_on") or []
    return bool(deps) and sau < 3 and all(_chi_so_co_trong_bang(x, cot, mdefs, sau + 1) for x in deps)

# HAM-CHET V1 (GS E516): bang_cu_thieu, chinh_theo_bang_cu, chenh_ky_can_truy_van and
# _plan_truy_van_lai were removed here. They had no production caller: E4 routes by
# ticket via route_plan_by_prior_table. Only tests called them directly.
# _chi_so_co_trong_bang and _cot_ky stay: route_plan_by_prior_table still calls them.

# ------------------------------------------- B65-4e: hoi MUC CHENH giua hai ky tren bang cu
# Eval deploy 55b96f7 (H03.2): "so sanh san luong T7 va T8" -> "giam bao nhieu?" bi xep about_result; bang co ca cot
# Ke hoach lan Thuc te nen LLM tinh "giam so voi ke hoach" (5 253 / 1 492) thay vi T7 -> T8 (43 833), 3/3 lan. Lop
# cau: hoi tang / giam / chenh / hon / kem BAO NHIEU (vi / en / ko, co / khong dau). Doc tren cau da _chuan (bo dau).
_MUC_DOI_VI_RE = re.compile(
    r"\b(?:tang|giam|chenh(?:\s+lech)?|lech|hon|kem|khac(?:\s+nhau)?|sut|hut)\s+"
    r"(?:(?:di|len|xuong|them|lai|nhau|duoc|la|khoang|tam|mat)\s+){0,2}(?:bao\s+nhieu|bn)\b")
_MUC_DOI_EN_RE = re.compile(
    r"\bhow\s+(?:much|many)\b[^.?!]{0,40}?\b(?:more|less|fewer|higher|lower|drop\w*|fell|fall\w*|increas\w*|"
    r"decreas\w*|rose|ris\w*|grew|grow\w*|differ\w*|chang\w*|down|up|declin\w*|shr[iau]nk\w*)\b"
    r"|\bwhat(?:'s|\s+is|\s+was|\s+were)?\s+the\s+(?:difference|change|drop|gap|decline|increase|decrease|delta)\b")
# Han: _chuan tach jamo -> doc tren cau goc
_MUC_DOI_KO_RE = re.compile(
    r"(?:얼마|몇)[가-힣\s]{0,8}?(?:증가|감소|늘|줄|떨어|올랐|차이|많|적|높|낮|하락|상승)"
    r"|(?:증가|감소|차이|늘었|줄었|떨어졌|올랐|하락|상승)[가-힣\s]{0,8}?(?:얼마|몇)")
# Nguoi dung tu noi "so voi ke hoach / muc tieu" -> khong phai so ky, giu quyet dinh cua bo chon
_NOI_KE_HOACH_RE = re.compile(r"\b(?:ke\s*hoach|muc\s*tieu|chi\s*tieu|plan(?:ned)?|target|kpi)\b")
_NOI_KE_HOACH_KO_RE = re.compile(r"계획|목표")

def hoi_muc_doi(text: Any) -> bool:
    """Cau hoi MUC thay doi ("giam bao nhieu", "how much did it drop", "얼마나 줄었어")? Loi -> False."""
    try:
        t = str(text or "")[:HOI_SAU_CAU_TOI_DA]
        if not t.strip():
            return False
        from ..ai.chi_ra_top import _chuan

        s = _chuan(t)
        return bool(_MUC_DOI_VI_RE.search(s) or _MUC_DOI_EN_RE.search(s) or _MUC_DOI_KO_RE.search(t))
    except Exception:  # noqa: BLE001
        return False

def _cot_ky(rows: list) -> Optional[str]:
    """Ten cot thoi gian cua bang (month / date / workDate...) hoac None."""
    for k in (rows[0] if rows and isinstance(rows[0], dict) else {}):
        kl = str(k).strip().lower()
        if kl in _TIME_DIMS or any(kl.endswith(d) for d in ("date", "month", "week")):
            return str(k)
    return None

# ------------------------------------------- E4 by ticket (GS E509/E510)
# The selected ticket is compared with the prior table using ONLY the
# ticket's own fields (metrics, period, factory, dimensions, reference
# flag) plus the saved context and the table columns. The question text
# is never read here. A ticket that lacks a field cannot prove the
# table answers it, so it keeps the selector's route.
_E4_OPEN_PERIOD_MAX_TABLE_AGE_SECONDS = 600  # GS E510: an open-period table older than this is stale.


def _e4_iso_date(value):
    """ISO calendar date (YYYY-MM-DD) from a value, else None."""
    if not isinstance(value, str):
        return None
    text = value.strip()[:10]
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        return None
    if not (text[:4].isdigit() and text[5:7].isdigit() and text[8:10].isdigit()):
        return None
    return text


def _e4_period_from_window(window):
    """(from, to) ISO dates from one time window dict, else (None, None).

    Accepts the flat {from, to} shape and a tu/den pair whose sides may
    each carry from/to or a plain date.
    """
    if not isinstance(window, dict):
        return None, None
    frm = _e4_iso_date(window.get("from"))
    to = _e4_iso_date(window.get("to"))
    if frm and to:
        return frm, to
    for side in ("tu", "den"):
        sub = window.get(side)
        if isinstance(sub, dict):
            day = _e4_iso_date(sub.get("from") or sub.get("to") or sub.get("ngay") or sub.get("date"))
        elif isinstance(sub, str):
            day = _e4_iso_date(sub)
        else:
            day = None
        if side == "tu":
            frm = frm or day
        else:
            to = to or day
    return frm, to


def _e4_ticket_period(plan):
    """(from, to) ISO dates the ticket itself carries, else (None, None).

    Sources in order: the plan args, a time_result, then the frame's
    time window. The question text is never consulted.
    """
    if not isinstance(plan, dict):
        return None, None
    for source in (plan.get("args"), plan.get("time_result")):
        frm, to = _e4_period_from_window(source)
        if frm and to:
            return frm, to
    frame = plan.get("khung")
    if isinstance(frame, dict):
        return _e4_period_from_window(frame.get("thoi_gian"))
    return None, None


def _e4_factory_code(value):
    """Factory API code for one ticket/context value, else None.

    The value may already be a code (TMS, FAC01) or a verbatim factory
    span from the ticket ('dj vn 1'): spaces are dropped before the
    registry maps it, and only a known factory code counts. An
    unresolvable span (e.g. 'the other factory' with no code) is not a
    factory and proves no difference.
    """
    if not isinstance(value, str) or not value.strip():
        return None
    # The registry's own map decides: a routing key (TMS) maps to its API
    # code (FAC01); an API code maps to itself. scope_filters
    # is_factory_code is NOT used here: its known set holds routing keys,
    # so it rejects every API code. An unmapped span proves no factory.
    from .factory_registry import _codes
    known = _codes()
    squashed = value.strip().upper().replace(" ", "").replace("_", "").replace("-", "")
    for candidate in (value.strip().upper(), squashed):
        if candidate in known:
            return known[candidate]
        if candidate in known.values():
            return candidate
    return None


def _e4_ticket_factory(plan):
    """Factory API code the ticket names, else None.

    A data plan carries it in args; an about_result plan carries only
    the ticket's verbatim factory span in the frame, which is a ticket
    field, not the question text.
    """
    if not isinstance(plan, dict):
        return None
    args = plan.get("args")
    if isinstance(args, dict):
        code = _e4_factory_code(args.get("factory"))
        if code:
            return code
    frame = plan.get("khung")
    if isinstance(frame, dict):
        return _e4_factory_code(frame.get("nha_may_nguyen_van"))
    return None


def _e4_ticket_metrics(plan):
    """Metric ids the ticket names (frame chi_so), deduplicated."""
    if not isinstance(plan, dict):
        return []
    frame = plan.get("khung")
    if not isinstance(frame, dict):
        return []
    raw = frame.get("chi_so")
    raw = [raw] if isinstance(raw, str) else (list(raw) if isinstance(raw, (list, tuple)) else [])
    return list(dict.fromkeys(str(x).strip() for x in raw if str(x).strip()))


def _e4_ticket_dimensions(plan, allowed):
    """Dimensions the ticket asks for, deduplicated.

    Sources: the plan args group_by, the frame chieu list (from the
    ticket chia_theo), and frame doi_tuong kinds that are dimensions of
    this tool. All three are ticket fields.
    """
    if not isinstance(plan, dict):
        return []
    found = []
    args = plan.get("args")
    if isinstance(args, dict):
        gb = args.get("group_by")
        gb = [gb] if isinstance(gb, str) else (list(gb) if isinstance(gb, list) else [])
        found += [str(x).strip() for x in gb if str(x).strip()]
    frame = plan.get("khung")
    if isinstance(frame, dict):
        chieu = frame.get("chieu")
        chieu = [chieu] if isinstance(chieu, str) else (list(chieu) if isinstance(chieu, list) else [])
        found += [str(x).strip() for x in chieu if str(x).strip()]
        allowed_set = {str(x) for x in (allowed or [])}
        for item in (frame.get("doi_tuong") or []):
            if isinstance(item, dict):
                kind = str(item.get("loai") or "").strip()
                if kind and kind in allowed_set:
                    found.append(kind)
    return list(dict.fromkeys(found))


def _e4_metric_defs():
    """Metric definitions from the live registry ({}, never raises)."""
    try:
        from .domain_registry import get_registry
        reg = get_registry()
        mdefs = (reg._doc or {}).get("metrics") if isinstance(getattr(reg, "_doc", None), dict) else {}
        return mdefs if isinstance(mdefs, dict) else {}
    except Exception:  # noqa: BLE001 - registry unreadable -> column names only
        return {}


def _e4_dimension_in_table(dim, table_group_by, columns_set):
    """True when the table already groups by dim or holds its column.

    Same rule as the old step-5 check: the dimension itself, or a
    column name containing it (line -> lineCode).
    """
    if dim in (table_group_by or []):
        return True
    if columns_set and any(dim in col for col in columns_set):
        return True
    return False


def _e4_requery_plan(ctx, ticket_period, ticket_factory, new_dims):
    """Data plan that re-queries the table's subject (ticket fields + ctx only).

    Mirrors the removed text-based re-query plans without their text
    input: the tool comes from the table's entity, the grouping keeps
    the table's first non-time dimension plus the ticket's new ones
    (at most two), the factory/period come from the ticket when it
    states them, else from the context. None when no such plan can be
    built (no tool, a law tool, a line-filtered table): the caller then
    keeps about_result instead of emitting an empty plan.
    """
    c = ctx if isinstance(ctx, dict) else {}
    last_entity = c.get("last_entity")
    tool = next((x for x in tools() if x.get("entity") == last_entity), None) if last_entity else None
    if not tool or str(tool.get("name") or "") in _TOOL_LUAT or c.get("line_codes"):
        return None
    allowed = [str(x) for x in (tool.get("group_by") or [])]
    ctx_gb = c.get("last_group_by") or []
    ctx_gb = [ctx_gb] if isinstance(ctx_gb, str) else ([str(x) for x in ctx_gb] if isinstance(ctx_gb, list) else [])
    old = [g for g in ctx_gb if g in allowed and g not in _TIME_DIMS][:1]
    gb = list(old)
    for dim in (new_dims or []):
        if dim in allowed and dim not in gb:
            gb.append(dim)
    gb = gb[:2]
    if not new_dims and not gb:
        gb = [g for g in ctx_gb if g in allowed][:2]
    if not new_dims:
        frm, to = (c.get("last_time_from") or "")[:10], (c.get("last_time_to") or "")[:10]
        if "month" in allowed and not any(g in _TIME_DIMS for g in gb):
            try:
                if _so_thang(frm, to) >= 2:
                    gb = (gb + ["month"])[:2]
            except Exception:  # noqa: BLE001 - unreadable period -> no month dimension
                pass
    args = {}
    if gb:
        args["group_by"] = gb
    factory = ticket_factory or _e4_factory_code(c.get("factory_code"))
    if factory:  # already validated by _e4_factory_code
        args["factory"] = factory
    frm, to = ticket_period or (None, None)
    if not (frm and to):
        frm, to = (c.get("last_time_from") or "")[:10], (c.get("last_time_to") or "")[:10]
    if frm and to:
        args["from"] = frm
        args["to"] = to
    return {"kind": "data", "tool": tool["name"], "entity": tool["entity"], "args": args}


def _e4_delta_answerable(rows, metrics, mdefs, columns_set):
    """True when the table can answer a between-periods delta question.

    Needs exactly two rows, two distinct values of the table's time
    column, and the ticket metric available in the table. Anything
    else means the delta needs a fresh query.
    """
    if not isinstance(rows, list) or len(rows) != 2:
        return False
    col = _cot_ky(rows)
    if not col:
        return False
    if len({str(r.get(col)) for r in rows if isinstance(r, dict)}) != 2:
        return False
    if not metrics:
        return False
    if columns_set is None:
        return False
    return all(_chi_so_co_trong_bang(m, columns_set, mdefs) for m in metrics)


def route_plan_by_prior_table(plan, ctx, columns, rows=None, table_age_seconds=None, today=None):
    """Route one selected ticket against the prior table (E4, GS E509/E510).

    plan: the selector's ticket/plan (kind/tool/entity/args/khung).
    ctx: the saved session context (factory_code, last_time_from/to,
    last_group_by, last_entity). columns: the prior table's column
    names (None when the table could not be read). rows: the prior
    table's rows (needed only for a between-periods delta question).
    table_age_seconds: the table's age from the cache (None when the
    cache carries no marker). today: ISO date the period is judged
    against (defaults to the Vietnam calendar day, B61).

    Returns (plan, reason): reason None means the route stands (a data
    ticket flipped to about_result, or an about_result ticket the table
    answers); any other reason names why the table cannot answer it.
    A demoted about_result ticket comes back as a data plan built from
    the ticket and the context; when no such plan can be built the
    ticket is kept as about_result. This function never returns None
    as the plan, so its result can never fall through to llm_busy.
    """
    if not isinstance(plan, dict):
        return plan, None
    # B-3 (GS E521): the prior table's rows are at hand here (the E4 source); record a ticket
    # equipment code they prove so to_semantic_plan can promote it later. Set-only: this ctx
    # has no saved top, so a record the selector already made must survive.
    _note_prior_equipment(plan, ctx, rows, clear=False)
    kind = str(plan.get("kind") or "").strip().lower()
    if kind not in ("data", "about_result"):
        return plan, None
    c = ctx if isinstance(ctx, dict) else {}
    frame = plan.get("khung") if isinstance(plan.get("khung"), dict) else {}
    columns_set = None
    if isinstance(columns, (list, tuple, set)) and columns:
        columns_set = {str(x).strip().lower() for x in columns}
    table_period = (_e4_iso_date(c.get("last_time_from")), _e4_iso_date(c.get("last_time_to")))
    table_group_by = c.get("last_group_by") or []
    table_group_by = [table_group_by] if isinstance(table_group_by, str) else (
        [str(x) for x in table_group_by] if isinstance(table_group_by, list) else [])
    table_entity = str(c.get("last_entity") or "").strip()
    if not (table_entity or table_period[0] or table_group_by or columns_set):
        return plan, "no_prior_table"
    metrics = _e4_ticket_metrics(plan)
    mdefs = _e4_metric_defs()
    ticket_period = _e4_ticket_period(plan)
    ticket_factory = _e4_ticket_factory(plan)
    table_factory = _e4_factory_code(c.get("factory_code"))
    if kind == "data":
        if str(plan.get("tool") or "") in _TOOL_LUAT:
            return plan, "law_tool"
        if frame.get("tham_chieu_cau_truoc") is not True:
            return plan, "not_a_prior_table_reference"
        if not metrics:
            return plan, "missing_metric"
        if columns_set is None:
            return plan, "no_table_columns"
        for metric in metrics:
            if not _chi_so_co_trong_bang(metric, columns_set, mdefs):
                return plan, "metric_not_in_table:" + metric
        if not ticket_factory or not table_factory:
            return plan, "missing_factory"
        if ticket_factory != table_factory:
            return plan, "factory_differs"
        if not (ticket_period[0] and ticket_period[1]) or not (table_period[0] and table_period[1]):
            return plan, "missing_period"
        if ticket_period != table_period:
            return plan, "period_differs"
        entity = str(plan.get("entity") or "").strip()
        if not entity:
            return plan, "missing_entity"
        if table_entity and entity != table_entity:
            return plan, "entity_differs"
        tool = tool_by_name(str(plan.get("tool") or ""))
        allowed = [str(x) for x in ((tool or {}).get("group_by") or [])]
        for dim in _e4_ticket_dimensions(plan, allowed):
            if not _e4_dimension_in_table(dim, table_group_by, columns_set):
                return plan, "dimension_not_in_table:" + dim
        spec = plan.get("phep_tinh") if isinstance(plan.get("phep_tinh"), dict) else {}
        if str(spec.get("loai") or "") == "chenh_ky":
            if not _e4_delta_answerable(rows, metrics, mdefs, columns_set):
                return plan, "period_delta_not_in_table"
        day = _e4_iso_date(today) if isinstance(today, str) else None
        if day is None:
            # B61: 'hom nay' is the Vietnam day, not the machine day (113 runs UTC).
            day = gio_vn.hom_nay().isoformat()
        if ticket_period[0] <= day <= ticket_period[1]:
            if table_age_seconds is None or table_age_seconds > _E4_OPEN_PERIOD_MAX_TABLE_AGE_SECONDS:
                return plan, "table_stale_open_period"
        inherited = plan.get("_inherited") if isinstance(plan.get("_inherited"), dict) else {}
        if inherited.get("period") and inherited.get("factory"):
            # K4-E4 (GS E509/E510): the whole compared scope matches the
            # table only because an earlier step filled both the period
            # and the factory in from the prior turn; the ticket itself
            # stated neither, so the match proves nothing and the data
            # route stands. A ticket that stated either dimension anchors
            # itself to the table scope, and the flip stands.
            return plan, "inherited_scope"
        flipped = {"kind": "about_result"}
        if plan.get("phep_tinh"):
            flipped["phep_tinh"] = plan["phep_tinh"]
        if frame:
            flipped["khung"] = frame
        logger.info("[E4] data ticket matches prior table -> about_result")
        return flipped, None
    # kind == "about_result": demote only on a difference the ticket proves.
    ctx_tool = next((x for x in tools() if x.get("entity") == table_entity), None) if table_entity else None
    allowed = [str(x) for x in ((ctx_tool or {}).get("group_by") or [])]
    dims = _e4_ticket_dimensions(plan, allowed)
    reason = None
    new_dims = []
    if ticket_factory and table_factory and ticket_factory != table_factory:
        reason = "factory_differs"
    elif ticket_period[0] and ticket_period[1] and table_period[0] and table_period[1] \
            and ticket_period != table_period:
        reason = "period_differs"
    else:
        if metrics:
            if columns_set is not None:
                for metric in metrics:
                    if not _chi_so_co_trong_bang(metric, columns_set, mdefs):
                        reason = "metric_not_in_table:" + metric
                        break
            else:
                # No columns to check: a metric owned by another entity still proves the difference.
                try:
                    from .domain_registry import get_registry as _greg
                    for metric in metrics:
                        owner = _greg().metric_entity(metric)
                        if owner and table_entity and owner != table_entity:
                            reason = "metric_not_in_table:" + metric
                            break
                except Exception:  # noqa: BLE001 - registry unreadable -> no metric verdict
                    pass
        if reason is None:
            for dim in dims:
                if not _e4_dimension_in_table(dim, table_group_by, columns_set):
                    reason = "dimension_not_in_table:" + dim
                    new_dims = [dim]
                    break
        if reason is None and dims and metrics:
            # A split by a dimension plus a metric asks for a new breakdown, even when the table
            # already holds that split (the old tach_chieu rule, read off ticket fields).
            reason = "split_with_metric"
            new_dims = [d for d in dims if d in allowed]
        if reason is None:
            spec = plan.get("phep_tinh") if isinstance(plan.get("phep_tinh"), dict) else {}
            if str(spec.get("loai") or "") == "chenh_ky":
                if not _e4_delta_answerable(rows, metrics, mdefs, columns_set):
                    reason = "period_delta_not_in_table"
    if reason is None:
        return plan, None
    requery = _e4_requery_plan(c, ticket_period, ticket_factory, new_dims)
    if requery is None:
        logger.info("[E4] prior table insufficient (%s) but no re-query plan -> keep about_result", reason)
        return plan, reason
    logger.info("[E4] prior table insufficient (%s) -> re-query", reason)
    return requery, reason


def route_chat_by_ticket(plan, ctx, frame=None):
    """Route a chat ticket against the prior table (E5, GS E509/E510).

    plan: the selector's ticket (kind/khung). ctx: the saved session
    context (factory_code, last_time_from/to, last_group_by,
    last_entity). frame: the turn
    frame (khung_luot) when the ticket itself carries no frame; a
    chat ticket validated by _validate carries none, so the caller
    passes the turn frame. When frame is not a dict, the ticket's
    own frame is used.

    Returns (demote, reason): demote True means a ticket field
    names something the prior table does not hold, so the turn must
    go to the planner backup instead of chat. reason None means the
    route stands (keep chat). This function returns no plan, so its
    result can never fall through to llm_busy: the caller keeps the
    chat ticket and passes chon=None to dinh_tuyen instead.

    Only ticket fields are read; the question itself is never
    consulted, so this function takes no question parameter.

    A field proves a difference only when the ticket states it: a
    missing field keeps chat. The metric / dimension fields prove a
    difference only when the frame refers to the previous question
    (khung.tham_chieu_cau_truoc is True).
    """
    if not isinstance(plan, dict):
        return False, None
    if str(plan.get("kind") or "").strip().lower() != "chat":
        return False, None
    # HAM-CHET V4a (GS E516): the stock_only parameter was removed; its only
    # production caller (app.py) always passed False.
    c = ctx if isinstance(ctx, dict) else {}
    eff_frame = frame if isinstance(frame, dict) else (
        plan.get("khung") if isinstance(plan.get("khung"), dict) else {})
    src = {"kind": "chat", "khung": eff_frame}
    if isinstance(plan.get("args"), dict):
        src["args"] = plan["args"]
    table_entity = str(c.get("last_entity") or "").strip()
    table_period = (_e4_iso_date(c.get("last_time_from")), _e4_iso_date(c.get("last_time_to")))
    table_group_by = c.get("last_group_by") or []
    table_group_by = [table_group_by] if isinstance(table_group_by, str) else (
        [str(x) for x in table_group_by] if isinstance(table_group_by, list) else [])
    if not (table_entity or table_period[0] or table_group_by):
        return False, "no_prior_table"
    ticket_factory = _e4_ticket_factory(src)
    table_factory = _e4_factory_code(c.get("factory_code"))
    if ticket_factory and table_factory and ticket_factory != table_factory:
        return True, "factory_differs"
    ticket_period = _e4_ticket_period(src)
    if ticket_period[0] and ticket_period[1] and table_period[0] and table_period[1] \
            and ticket_period != table_period:
        return True, "period_differs"
    if eff_frame.get("tham_chieu_cau_truoc") is True:
        try:
            from .domain_registry import get_registry as _greg
            _reg = _greg()
        except Exception:  # noqa: BLE001 - registry unreadable -> no metric verdict
            _reg = None
        for metric in _e4_ticket_metrics(src):
            owner = _reg.metric_entity(metric) if _reg is not None else None
            if owner and table_entity and owner != table_entity:
                return True, "metric_not_in_table:" + metric
        ctx_tool = next((x for x in tools() if x.get("entity") == table_entity), None) if table_entity else None
        allowed = [str(x) for x in ((ctx_tool or {}).get("group_by") or [])]
        for dim in _e4_ticket_dimensions(src, allowed):
            if dim not in table_group_by:
                return True, "dimension_not_in_table:" + dim
    return False, None


_ONTOLOGY = Path(__file__).resolve().parents[1] / "config" / "ontology.yaml"
_ONT_DOC: Optional[dict] = None
_ONT_STAMP = None

def _schedule_dependent_reasons() -> set:
    """Tier-2 HoiLai reasons that only mean tier 1 has no shift calendar,
    from ontology.khung.schedule_dependent_time_reasons (cached by file stamp,
    like _doc). Tier 4 resolves these from the MES calendar, so tier 1
    must not turn them into a question when a symbolic window exists."""
    global _ONT_DOC, _ONT_STAMP
    try:
        st = _ONTOLOGY.stat()
        stamp = (st.st_mtime, st.st_size)
    except OSError:
        return set()
    if _ONT_DOC is None or stamp != _ONT_STAMP:
        try:
            with _ONTOLOGY.open("r", encoding="utf-8") as f:
                _ONT_DOC = nap_chat(f) or {}
        except Exception:
            return set()
        _ONT_STAMP = stamp
    khung = _ONT_DOC.get("khung") if isinstance(_ONT_DOC, dict) else None
    raw = khung.get("schedule_dependent_time_reasons") if isinstance(khung, dict) else None
    if not isinstance(raw, list):
        return set()
    return {str(x).strip() for x in raw if str(x).strip()}

def _ontology_khung() -> dict:
    """The khung section of ontology.yaml, cached by file stamp like _doc."""
    global _ONT_DOC, _ONT_STAMP
    try:
        st = _ONTOLOGY.stat()
        stamp = (st.st_mtime, st.st_size)
    except OSError:
        return {}
    if _ONT_DOC is None or stamp != _ONT_STAMP:
        try:
            with _ONTOLOGY.open("r", encoding="utf-8") as f:
                _ONT_DOC = nap_chat(f) or {}
        except Exception:
            return {}
        _ONT_STAMP = stamp
    khung = _ONT_DOC.get("khung") if isinstance(_ONT_DOC, dict) else None
    return khung if isinstance(khung, dict) else {}

def frame_scope_params(khung: Any, tool: Any) -> Dict[str, Any]:
    """Translate a cleaned frame into plan parameters (1B-G6b).

    For each key of khung.pham_vi whose ontology entry lists this tool in
    cong_cu, map the frame value through the ontology gia_tri table to the
    API code and put it under params["_scope"][key]; an ontology value of
    None drops the key. khung.hien_thi.ten_ma becomes
    params["_display"] = {"name_code": "ten" | "ma" | "ca_hai"}. No matching
    key means no key is set. No table is hardcoded here: every API code
    comes from ontology.yaml.
    """
    params: Dict[str, Any] = {}
    if not isinstance(khung, dict):
        return params
    ont = _ontology_khung()
    scope: Dict[str, Any] = {}
    pham_vi_def = ont.get("pham_vi") if isinstance(ont, dict) else None
    pham_vi = khung.get("pham_vi")
    if isinstance(pham_vi_def, dict) and isinstance(pham_vi, dict):
        for key, entry in pham_vi.items():
            if not isinstance(key, str) or not isinstance(entry, dict):
                continue
            spec = pham_vi_def.get(key)
            if not isinstance(spec, dict):
                continue
            tools = spec.get("cong_cu")
            if not isinstance(tools, list) or str(tool) not in [str(x) for x in tools]:
                continue
            values = spec.get("gia_tri")
            if not isinstance(values, dict):
                continue
            raw_value = entry.get("gia_tri")
            if isinstance(raw_value, list) and spec.get("multi_value"):
                # Declared multi-value key: map every stated value to its API code.
                codes = []
                for _item in raw_value:
                    if not isinstance(_item, str):
                        continue
                    _code = values.get(_item.strip().lower())
                    if _code is not None and _code not in codes:
                        codes.append(_code)
                if not codes:
                    continue
                scope[key] = codes[0] if len(codes) == 1 else codes
                continue
            if not isinstance(raw_value, str):
                continue
            api_code = values.get(raw_value.strip().lower())
            if api_code is None:
                continue
            scope[key] = api_code
    if scope:
        params["_scope"] = scope
    hien_thi = khung.get("hien_thi")
    if isinstance(hien_thi, dict):
        mode = hien_thi.get("ten_ma")
        if isinstance(mode, str):
            mode = mode.strip().lower()
            hien_thi_def = ont.get("hien_thi") if isinstance(ont, dict) else None
            allowed = hien_thi_def.get("ten_ma") if isinstance(hien_thi_def, dict) else None
            if isinstance(allowed, list) and mode in [str(x) for x in allowed]:
                params["_display"] = {"name_code": mode}
    return params

def _time_window_for_frame(frame: Any, mark: Any, today: Any, ask_reason: Any = None) -> Optional[dict]:
    """Build args["time_window"] from a tier-1 time frame and its doi_moc mark (contract, design section 3). Symbols dau_ca / bay_gio / het_ca are kept as symbols; an explicit hour becomes an ISO timestamp with +07:00. from/to stay plain dates, so this window is the only carrier of HH:MM. KHOAN-E898: when doi_moc asked back only because tier 1 has no shift calendar (ask_reason het_ca_la), a gio -> het_ca frame still builds a window: its start hour is read from the frame itself with the shared kieu_thoi_gian reader, and het_ca stays a symbol for tier 4 to resolve from the MES calendar, exactly like dau_ca -> het_ca. Any other ask-back reason, or an unreadable hour/day, keeps the old ask-back (None here)."""
    if not isinstance(frame, dict):
        return None
    kind = frame.get("kieu")
    if kind not in ("trong_ngay", "ca"):
        return None
    phrase = frame.get("nguyen_van") if isinstance(frame.get("nguyen_van"), str) else ""
    if kind == "ca":
        if not isinstance(mark, dict) or not mark.get("from") or not mark.get("gio_tu") or not mark.get("gio_den"):
            return None
        return {"start": "%sT%s+07:00" % (mark["from"], mark["gio_tu"]),
                "end": "%sT%s+07:00" % (mark["to"], mark["gio_den"]),
                "day": str(mark["from"]), "detail": "ca", "phrase": phrase}
    bat = frame.get("bat_dau")
    ket = frame.get("ket_thuc")
    if isinstance(mark, dict) and mark.get("from"):
        day = str(mark["from"])
        detail = str(mark.get("do_chi_tiet") or "")
    else:
        try:
            from datetime import timedelta as _td
            pos = (frame.get("ngay") or {}).get("vi_tri") if isinstance(frame.get("ngay"), dict) else None
            day = (today - _td(days=1)).isoformat() if pos == "truoc" else today.isoformat()
        except Exception:
            return None
        detail = ""
    if not detail:
        detail = "trong_ngay:%s" % bat if ket != "het_ca" else "trong_ngay:%s-het_ca" % bat
    if bat in ("dau_ca", "current_shift"):
        start = bat
    elif bat == "gio" and isinstance(mark, dict) and mark.get("gio_tu"):
        start = "%sT%s+07:00" % (day, mark["gio_tu"])
    elif bat == "gio" and ket == "het_ca" and str(ask_reason or "") == "het_ca_la":
        # KHOAN-E898: doi_moc asked back only for want of a shift calendar,
        # so the start hour comes from the frame itself (shared reader, no
        # new parsing) and the day above already came from the frame's
        # ngay.vi_tri, exactly as doi_moc reads it. het_ca stays symbolic.
        try:
            from .kieu_thoi_gian import _gio_khung as _kt_gio_khung
            _hour = _kt_gio_khung(frame.get("gio_bat_dau_nguyen_van"), phrase)
        except Exception:
            return None
        if not _hour:
            return None
        start = "%sT%s+07:00" % (day, _hour)
    elif bat == "dau_ngay_lam_viec":
        from .kieu_thoi_gian import _day_start_hhmm
        start = "%sT%s+07:00" % (day, _day_start_hhmm())
    else:
        return None
    if ket in ("", "bay_gio", None):
        end = "bay_gio"
    elif ket == "het_ca":
        end = "het_ca"
    elif ket == "gio" and isinstance(mark, dict) and mark.get("gio_den"):
        end_day = str(mark.get("to") or day)
        end = "%sT%s+07:00" % (end_day, mark["gio_den"])
    else:
        return None
    return {"start": start, "end": end, "day": day, "detail": detail, "phrase": phrase}

def _mark_inherited_period(plan: dict) -> None:
    """Record on the plan that its period was filled by inheritance.

    K4-E4: the mark is structural (a plan field), never read from the
    question text; route_plan_by_prior_table reads it so an inherited
    period is not mistaken for a period the ticket itself stated.
    """
    if isinstance(plan, dict):
        mark = plan.setdefault("_inherited", {})
        if isinstance(mark, dict):
            mark["period"] = True


def _hai_ky_ranges(khung: Any, bay_gio: Any, loai_so: Any) -> Optional[list]:
    """Resolve a frame's hai_ky pair to [{'from', 'to'}, {'from', 'to'}]
    (GS E940 C2 V1): each element goes through the same doi_moc as a
    single-period frame. Any element that asks back or does not resolve
    to a full range drops the whole pair (None) — this is the only place
    a hai_ky pair is dropped; the caller then keeps the base ask-back
    flow on thoi_gian exactly as before."""
    hk = khung.get("hai_ky") if isinstance(khung, dict) else None
    if not isinstance(hk, list) or len(hk) != 2 or bay_gio is None:
        return None
    try:
        from .kieu_thoi_gian import doi_moc
    except Exception:
        return None
    out = []
    for fr in hk:
        if not isinstance(fr, dict) or not fr.get("kieu") \
                or fr.get("kieu") in ("khong_ro", "khong_co") or fr.get("loi"):
            return None
        try:
            raw = doi_moc(fr, bay_gio.date(), bay_gio, loai_so)
        except Exception:
            return None
        if not (isinstance(raw, dict) and raw.get("from") and raw.get("to")):
            return None
        out.append({"from": str(raw["from"])[:10], "to": str(raw["to"])[:10]})
    return out


def reconcile_with_text(plan: dict, text: str, ctx: dict | None = None) -> dict:
    """Turn the LLM's period frame into dates (code computes, the LLM never fills dates) and keep only
    dimensions of the tool's closed set. 1B.5: nothing here overrides the LLM's tool, factory, codes or
    dimensions from the user's words any more (those regex overrides were removed)."""
    if not plan or plan.get("kind") != "data" or not text:
        return plan
    from .domain_registry import get_registry

    ctx = ctx or {}
    args = plan.setdefault("args", {})
    reg = get_registry()

    tool = tool_by_name(str(plan.get("tool") or "")) or {}
    allowed = [str(x) for x in (tool.get("group_by") or [])]
    # K4-E4: the ticket stated its period when any E4 source already
    # carries one at entry (args / time_result / frame window) or when
    # _validate recorded the model's own from/to before dropping them.
    _stated_period = bool((plan.get("_scope_stated") or {}).get("period"))
    for _src in (plan.get("args"), plan.get("time_result")):
        _f, _t = _e4_period_from_window(_src)
        _stated_period = _stated_period or bool(_f and _t)
    if isinstance(plan.get("khung"), dict):
        _f, _t = _e4_period_from_window(plan["khung"].get("thoi_gian"))
        _stated_period = _stated_period or bool(_f and _t)
    # The turn frame is attached to the plan only after reconcile, so its
    # time window must be read from the turn slots as well: a ky_lich
    # window there is a period this turn's ticket stated.
    if isinstance(khung_luot(), dict):
        _f, _t = _e4_period_from_window(khung_luot().get("thoi_gian"))
        _stated_period = _stated_period or bool(_f and _t)
    if isinstance(thoi_gian_luot(), dict):
        _f, _t = _e4_period_from_window(thoi_gian_luot())
        _stated_period = _stated_period or bool(_f and _t)

    # 2) MOC THOI GIAN: chi lay tu bo doc xac dinh (config/time_expressions.yaml), KHONG BAO GIO tu
    #    ngay LLM dien. 3.2-G2: thoi_gian hop le + module tang 2 -> doi_moc(..., bay_gio tu gio_vn);
    #    thieu loai_so thi di duong cu + ghi dem.
    moc_bat = None
    tg = None
    time_result = None
    bay_gio = None
    symbolic_time = None
    if che_do_thoi_gian() == "bat":
        tg_luot = thoi_gian_luot()
        if isinstance(tg_luot, dict) and tg_luot.get("kieu"):
            tg = tg_luot
        else:
            khung = khung_luot()
            tg = khung.get("thoi_gian") if isinstance(khung, dict) else None
        # 1B.4: a follow-up naming no period keeps the table on screen's frame, same kind, recomputed now
        _tg_inherited = False
        if isinstance(tg, dict) and tg.get("kieu") == "khong_co":
            from . import turn_record as _tr
            _hist = (ctx or {}).get("history")
            _fr = _tr.frame_from_pending(_hist)
            if not _fr:
                _fr = _tr.frame_from_history(_hist)
                _fr = _fr if _fr and _fr.get("kieu") in _tr.RELATIVE_KINDS else None
            if _fr:
                tg, _tg_inherited = _fr, True
                logger.info("[ThoiGianBat] follow-up keeps frame kind %s", _fr.get("kieu"))
        if isinstance(tg, dict) and tg.get("kieu") and not tg.get("loi"):
            from . import turn_record as _tr2
            _tr2.note_frame(tg, inherited=_tg_inherited)
        if isinstance(tg, dict) and tg.get("loi"):
            time_result = dict(tg)
            tg = None
        elif isinstance(tg, dict) and tg.get("kieu") == "khong_co":
            time_result = {"kieu": "khong_co"}
            tg = None
        elif isinstance(tg, dict) and tg.get("kieu") == "khong_ro":
            phrase = tg.get("nguyen_van") if isinstance(tg.get("nguyen_van"), str) else ""
            # (E987) A khong_ro frame may still name a week of a month
            # ("tuan 2 thang 10" on the ticket's own span): try the
            # week-of-month law before asking back. Only a resolved
            # from/to range is taken, as moc_bat and time_result; a
            # HoiLai or an unresolvable frame keeps the old ask-back.
            _wom = None
            try:
                from .kieu_thoi_gian import _loai_info as _wom_loai_info
                from .kieu_thoi_gian import _tuan_cua_thang as _wom_resolve
                _wom_loai = _loai_so_tang2(plan, tool, reg) or "kho"
                _wom_cat = bool((_wom_loai_info(_wom_loai) or {}).get("cat_ky_mo"))
                _wom_frame = {"kieu": "ky_lich", "don_vi": "tuan", "nguyen_van": phrase}
                for _k in ("thang_nguyen_van", "nam_nguyen_van", "vi_tri"):
                    if isinstance(tg.get(_k), str) and tg.get(_k):
                        _wom_frame[_k] = tg[_k]
                _wom = _wom_resolve(_wom_frame, gio_vn.bay_gio().date(), _wom_cat)
            except Exception:
                _wom = None
            if isinstance(_wom, dict) and _wom.get("from") and _wom.get("to"):
                moc_bat = dict(_wom)
                time_result = dict(_wom)
                tg = None
            else:
                time_result = {"hoi_lai": "khong_ro", "nguyen_van": phrase, "phrase": phrase}
                tg = None
        elif isinstance(tg, dict):
            loai_so = _loai_so_tang2(plan, tool, reg)
            if loai_so is None:
                # E312-TS-S2-FIX3 (GS E582): an entity the figure-kind
                # table does not classify still has its frame resolved by
                # doi_moc on the warehouse calendar axis; the counter and
                # the log keep the missing table entry visible, and the
                # frame is never read from the question text. Entities
                # are classified only through ontology.khung.
                # thoi_gian_loai_so, never by name in this code.
                DEM_THOI_GIAN_BAT["thieu_loai_so"] += 1
                _ent_fb = plan.get("entity") if isinstance(plan, dict) else None
                if not _ent_fb and isinstance(tool, dict):
                    _ent_fb = tool.get("entity")
                loai_so = "kho"
                logger.info("[ThoiGianBat] thieu loai_so cho entity %s -> truc lich %s", _ent_fb, loai_so)
            try:
                from .kieu_thoi_gian import doi_moc
            except Exception:
                doi_moc = None
            if doi_moc is not None:
                try:
                    bay_gio = gio_vn.bay_gio()
                    # KHOAN-E962 (GS E961/E962, M6): 'today' for doi_moc is
                    # the running production day on the production axis:
                    # before the 06:00 day start the production day is
                    # still yesterday, so a relative frame counts back from
                    # there. Calendar-axis kinds (kho / mua_hang) keep the
                    # calendar day. Uses the existing production-day
                    # function; any failure falls back to the calendar day.
                    hom_nay = bay_gio.date()
                    try:
                        from .kieu_thoi_gian import _loai_info
                        from app.ai.lich_ca import ngay_sx_cua
                        if _loai_info(loai_so).get("truc") == "06:00":
                            hom_nay = ngay_sx_cua(bay_gio) or hom_nay
                    except Exception:
                        pass
                    raw = doi_moc(tg, hom_nay, bay_gio, loai_so)
                except Exception:
                    raw = None
                if isinstance(raw, dict) and raw.get("from") and raw.get("to"):
                    moc_bat = raw
                    time_result = dict(raw)
                    DEM_THOI_GIAN_BAT["dung_moc"] += 1
                elif raw is not None and hasattr(raw, "ly_do"):
                    phrase = tg.get("nguyen_van") if isinstance(tg.get("nguyen_van"), str) else ""
                    reason = str(raw.ly_do)
                    # 3.2-R v3: a schedule-dependent reason is NOT a
                    # question when the frame alone builds a complete
                    # symbolic window (dau_ca -> het_ca, with or
                    # without a calendar, same-day or overnight:
                    # tier 4 resolves het_ca from the MES calendar).
                    # The mark-like time_result carries only the day
                    # (from/to), so the gate sees a valid mark and
                    # does not ask; HH:MM stays symbolic in the
                    # window. KHOAN-E898: gio -> het_ca also builds
                    # one now when the reason is het_ca_la (its start
                    # hour is read from the frame itself); any other
                    # reason, or an unreadable hour, keeps the
                    # question, as in v2.
                    _win0 = None
                    if reason in _schedule_dependent_reasons():
                        try:
                            _win0 = _time_window_for_frame(tg, None, bay_gio.date(), reason)
                        except Exception:
                            _win0 = None
                    if _win0 is not None:
                        symbolic_time = _win0
                        time_result = {"from": _win0["day"], "to": _win0["day"],
                                       "do_chi_tiet": _win0["detail"], "nguon": "ky_hieu",
                                       "nguyen_van": phrase, "phrase": phrase}
                        logger.info("[ThoiGianBat] schedule reason %s -> symbolic window %s", reason, _win0)
                    else:
                        # GS E828 (A, choice (ii)): a NUMBERED shift frame
                        # whose only failure is that tier 1 has no shift
                        # calendar (ca_chua_co_lich) is kept intact: no
                        # ask-back and no D..D period is written, so the
                        # adapter that owns the MES calendar resolves the
                        # shift there (and asks ca_chua_co_lich itself when
                        # its calendar is truly empty). No extra MES call
                        # is made on this path. GS E825 q3 (E836): an
                        # un-numbered NIGHT-shift name takes the same path:
                        # the calendar owner resolves kind=night from the
                        # MES calendar (app shift gate), so it is kept too.
                        # Any other un-numbered shift name keeps the
                        # ask-back exactly as before (known gap, GS E814
                        # territory).
                        _la_dem = False
                        try:
                            from .kieu_thoi_gian import _la_ca_dem as _kt_la_ca_dem
                            _la_dem = bool(_kt_la_ca_dem(tg.get("ca_nguyen_van")))
                        except Exception:
                            _la_dem = False
                        _keep_ca = (reason == "ca_chua_co_lich" and isinstance(tg, dict)
                                    and tg.get("kieu") == "ca"
                                    and (any(ch.isdigit() for ch in str(tg.get("ca_nguyen_van") or "")) or _la_dem))
                        if _keep_ca:
                            time_result = {"do_chi_tiet": "ca", "nguon": "ky_hieu",
                                           "nguyen_van": phrase, "phrase": phrase}
                        else:
                            time_result = {"hoi_lai": reason, "nguyen_van": phrase, "phrase": phrase}
                        # KHOAN-K6-C7B (GS E552(2)(b)): the HoiLai may
                        # carry the period span in tham_so (C7a: a whole
                        # future calendar period); forward from/to so
                        # the caller can name the period. Only the keys
                        # the exception itself carries are copied; the
                        # calendar is never recomputed here.
                        _tham_so = getattr(raw, "tham_so", None)
                        if isinstance(_tham_so, dict):
                            for _key in ("from", "to"):
                                if _tham_so.get(_key):
                                    time_result[_key] = _tham_so[_key]
                        # KHOAN-E312-TS-KY-TUONG-LAI (GS E585(2)): a whole
                        # future calendar period is a stated period, not a
                        # missing one: its span is assigned to args below
                        # (the _tr_period path accepts a "tuong_lai" mark
                        # that carries from/to). A planning turn (planning
                        # figure kind, a schedule / inbound tool, or a
                        # plan-check intent on the frame) runs the whole
                        # span, so the ask-back mark is dropped and only
                        # the span stays; an actual-figures turn keeps the
                        # mark so app._cau_ky_tuong_lai answers with the
                        # fixed not-yet sentence instead of a period
                        # question. A "tuong_lai" HoiLai without a span
                        # (an hour still ahead today, a weekday still
                        # ahead this week) keeps the old shape exactly.
                        if reason == "tuong_lai" and time_result.get("from") and time_result.get("to"):
                            _kh_tl = plan.get("khung") if isinstance(plan.get("khung"), dict) else khung_luot()
                            _yd_tl = _kh_tl.get("y_dinh") if isinstance(_kh_tl, dict) else None
                            if loai_so == "ke_hoach" or str(plan.get("tool") or "") in ("lich_san_xuat", "hang_dang_ve") \
                                    or _yd_tl == "kiem_tra_ke_hoach":
                                time_result = {"from": time_result["from"], "to": time_result["to"],
                                               "nguon": "ky_tuong_lai", "nguyen_van": phrase, "phrase": phrase}
                        DEM_THOI_GIAN_BAT["khong_moc"] += 1
                else:
                    DEM_THOI_GIAN_BAT["khong_moc"] += 1
    # GS E940 C2 V1: a frame carrying a valid hai_ky pair (two
    # non-contiguous periods, GS E940 C2) resolves each element through
    # doi_moc here, next to the thoi_gian doi_moc above, and the pair
    # rides the plan as plan['hai_ky']; the thoi_gian flow above (the
    # ask-back) is unchanged and nothing reads plan['hai_ky'] yet (V2).
    _hk_khung = plan.get("khung") if isinstance(plan.get("khung"), dict) else khung_luot()
    if isinstance(_hk_khung, dict) and _hk_khung.get("hai_ky"):
        _hk_loai = _loai_so_tang2(plan, tool, reg) or "kho"
        _hk_now = bay_gio
        if _hk_now is None:
            try:
                _hk_now = gio_vn.bay_gio()
            except Exception:
                _hk_now = None
        _hk_ranges = _hai_ky_ranges(_hk_khung, _hk_now, _hk_loai)
        if _hk_ranges:
            plan["hai_ky"] = _hk_ranges
    # KHOAN-DANHMUC-GUARD-V1 (GS E243 1B.5): the LLM's tool stands — the old
    # guard that rewrote danh_muc -> san_luong on a period in the text, a
    # metric in the frame, or a production follow-up is removed. A catalogue
    # turn has no period (B): no period from the text, the frame, or the
    # previous turn is ever written into its args below.
    _dm_no_period = str(plan.get("tool") or "") == "danh_muc"
    # E312-TS-S2: the period comes only from the ticket frame (khung.thoi_gian,
    # resolved above by doi_moc). The raw question text is never read here
    # for a period or a "latest" fallback: with no frame period the plan
    # keeps the existing behaviour below (inherit the saved period when the
    # frame states none, otherwise leave the period empty so the period gate
    # asks back). A "latest" frame's inner period likewise comes only from
    # doi_moc (time_result["latest_within"]); without it the plain latest
    # window from doi_moc stands.
    # E312-TS-S2-FIX: the assigned period is the frame's resolved result
    # (time_result carrying from/to, never a hoi_lai or a frame error): it
    # goes through the same _cut_open_period and the same "[Schema] moc thoi
    # gian" log the removed text period went through. A latest result keeps
    # the marking doi_moc set on it (do_chi_tiet latest_day_with_data), so
    # the period gate and the planner treat it exactly as on the old path.
    # KHOAN-E312-TS-KY-TUONG-LAI (GS E585(2)): the one exception is a
    # "tuong_lai" mark that carries its whole future span (from/to set by
    # the HoiLai branch above): the span is a stated period and is assigned
    # like any resolved result; the mark stays on time_result so the app
    # layer answers with the fixed not-yet sentence, never a period
    # question. Every other hoi_lai keeps the old exclusion.
    _tr_period = time_result if (isinstance(time_result, dict) and time_result.get("from")
                                 and time_result.get("to")
                                 and (not time_result.get("hoi_lai") or time_result.get("hoi_lai") == "tuong_lai")
                                 and not time_result.get("loi")) else None
    if _tr_period is not None and not _dm_no_period:
        _cut = _cut_open_period({"from": str(_tr_period["from"])[:10], "to": str(_tr_period["to"])[:10], **{k: str(_tr_period[k])[:5] for k in ("gio_tu", "gio_den") if _tr_period.get(k)}, **({"nguon": str(_tr_period["nguon"])} if _tr_period.get("nguon") else {})}, plan, tool, reg)
        if (args.get("from"), args.get("to")) != (_cut["from"], _cut["to"]):
            logger.info("[Schema] moc thoi gian '%s' -> %s..%s",
                        time_expressions.safe_log_text(str(_tr_period.get("nguyen_van") or _tr_period.get("phrase") or "")),
                        _cut["from"], _cut["to"])
        args["from"], args["to"] = _cut["from"], _cut["to"]
        if _tg_inherited and not _stated_period:
            # K4-E4: this period was computed from the prior turn's frame
            # kind (1B.4), not from a period this ticket stated.
            _mark_inherited_period(plan)
    else:
        args.pop("from", None)
        args.pop("to", None)
        # Cau tiep noi khong neu thoi gian -> GIU ky cua cau truoc ("thong ke theo
        # line di" sau khi dang xem thang 8). Khong co ky nao -> app.py hoi lai.
        c_from, c_to = ctx.get("last_time_from"), ctx.get("last_time_to")
        # KHOAN-NHOM-0811 group 2 (KH13): inherit only when the turn states
        # NO period at all (no frame time, or khong_co). When the frame
        # states a period the engine could not resolve (khong_ro, a frame
        # time error, an uncomputable doi_moc), inheriting the previous
        # turn's period would answer for a different period entirely: the
        # turn leaves its period empty and asks back for it instead. (tg
        # alone cannot tell them apart: the khong_ro / loi branches already
        # nulled it above, so the check reads time_result; a stated frame
        # that failed doi_moc keeps tg a dict and is excluded by the tg test.)
        _khong_ky = time_result is None or (isinstance(time_result, dict)
                                            and time_result.get("kieu") == "khong_co"
                                            and not time_result.get("loi"))
        if c_from and c_to and tg is None and _khong_ky and not _dm_no_period:
            logger.info("[Schema] giu ky cua cau truoc: %s..%s", c_from, c_to)
            # H67: the saved period may come from a planned-figures turn (full month); actual figures end today
            inherited = _cut_open_period({"from": str(c_from)[:10], "to": str(c_to)[:10]}, plan, tool, reg)
            args["from"], args["to"] = inherited["from"], inherited["to"]
            # K4-E4: the period came from the saved context, not from
            # this ticket; mark it so E4 does not flip on the match.
            if not _stated_period:
                _mark_inherited_period(plan)
        elif tg is None and _khong_ky and not _dm_no_period and isinstance(time_result, dict) \
                and time_result.get("kieu") == "khong_co":
            # GS E576: a khong_co frame with no saved period to inherit
            # defaults to today for a period-optional entity, the day read
            # from the VN clock (gio_vn) -- never from the question text
            # and never from find('now'). The entity set is the ontology
            # period_optional flag, the same single source app.py reads.
            # An entity whose ontology entry sets default_period to
            # snapshot is excepted: its own default is a no-period
            # current snapshot, so it keeps the empty period. The flag
            # is read from the ontology entity entry (GS E582), never
            # from the entity name in this code.
            _ent_kc = plan.get("entity") if isinstance(plan, dict) else None
            if not _ent_kc and isinstance(tool, dict):
                _ent_kc = tool.get("entity")
            _ents_kc = ((getattr(reg, "_doc", None) or {}).get("entities") or {}) if reg is not None else {}
            _flag_kc = _ents_kc.get(_ent_kc) if isinstance(_ents_kc, dict) else None
            if isinstance(_flag_kc, dict) and _flag_kc.get("period_optional") is True \
                    and _flag_kc.get("default_period") != "snapshot":
                _today_kc = gio_vn.hom_nay().isoformat()
                args["from"], args["to"] = _today_kc, _today_kc
                time_result = {"from": _today_kc, "to": _today_kc, "nguon": "hieu_la_hom_nay"}
    if time_result is not None:
        plan["time_result"] = time_result
    # 3.2-R v3: a symbolic window (schedule-dependent reason, see above)
    # overrides the inherited dates: its day IS the day asked.
    if symbolic_time is not None and not _dm_no_period:
        args["from"], args["to"] = symbolic_time["day"], symbolic_time["day"]
        args["time_window"] = symbolic_time
        if _tg_inherited and not _stated_period:
            # K4-E4: the symbolic day was built from the prior turn's
            # inherited frame kind, not a period this ticket stated.
            _mark_inherited_period(plan)
    # 3.2-R v2: a single state — when doi_moc failed with a USER reason
    # (time_result has hoi_lai), no time_window may be written, even if
    # the frame alone would build one. The gate then asks, it never
    # answers from a half-built window. Schedule-dependent reasons are
    # the v3 exception above: they carry no hoi_lai and a symbolic window.
    elif isinstance(tg, dict) and not (isinstance(time_result, dict) and time_result.get("hoi_lai")):
        try:
            today = bay_gio.date() if bay_gio is not None else gio_vn.bay_gio().date()
        except Exception:
            today = None
        window = _time_window_for_frame(tg, moc_bat, today) if today is not None else None
        if window:
            args["time_window"] = window
    # KHOAN-E751-M2-SERIAL-E681-V1 (GS E751(3)+(4), hand-applied V1+V2):
    # a resolved period whose detail is "time_window" (doi_moc's latest
    # branch: the quoted phrase really holds an explicit hour window,
    # kieu_thoi_gian.py:2261-2265) carries gio_tu/gio_den that no other
    # branch copies: _time_window_for_frame only builds windows for
    # trong_ngay/ca frames. For dem_serial only, carry those resolved
    # hours into args["time_window"] in the V1 shape, so the shared time
    # layer (thoi_gian_ghep.khung_tu_args) reads the window and the
    # E159-B1 day-so-far fallback stays off. The hours come from the
    # resolved period (time_result), never from the raw text. Other
    # tools keep their args byte-identical: no key is added for them,
    # and a window an earlier branch already wrote is never overwritten.
    if (str(plan.get("tool") or "") == "dem_serial"
            and "time_window" not in args
            and isinstance(time_result, dict)
            and not time_result.get("hoi_lai")
            and time_result.get("do_chi_tiet") == "time_window"
            and isinstance(time_result.get("gio_tu"), str)
            and isinstance(time_result.get("gio_den"), str)
            and time_result.get("gio_tu") and time_result.get("gio_den")
            and args.get("from") and args.get("to")):
        _phrase = ""
        if isinstance(tg, dict) and isinstance(tg.get("nguyen_van"), str):
            _phrase = tg["nguyen_van"]
        if not _phrase and isinstance(time_result.get("nguyen_van"), str):
            _phrase = time_result["nguyen_van"]
        if not _phrase and isinstance(time_result.get("phrase"), str):
            _phrase = time_result["phrase"]
        args["time_window"] = {"start": "%sT%s+07:00" % (str(args["from"])[:10], time_result["gio_tu"]),
                               "end": "%sT%s+07:00" % (str(args["to"])[:10], time_result["gio_den"]),
                               "day": str(args["from"])[:10],
                               "detail": "time_window",
                               "phrase": _phrase}

    # 1B gate F: the period resolved into args above (moc_bat / text period) is
    # mirrored into the turn frame when the frame carries no thoi_gian verdict
    # at all, so frame-only period consumers (the multi-metric plan) use the
    # same period instead of running with an empty one. An explicit LLM
    # verdict (khong_co / khong_ro) never reaches here with args from/to set,
    # so it is never overwritten.
    if args.get("from") and args.get("to"):
        _kh_tg = khung_luot()
        if isinstance(_kh_tg, dict) and not _kh_tg.get("thoi_gian"):
            _kh_tg["thoi_gian"] = {"kieu": "ky_lich", "from": str(args["from"])[:10], "to": str(args["to"])[:10]}
    # Shared default dimensions: a follow-up is flagged by the frame
    # (plan khung, else the turn frame); khung_luot() may be None and a
    # frame that is off means this is not a follow-up, never an error.
    _khung = plan.get("khung") if isinstance(plan.get("khung"), dict) else None
    if _khung is None:
        _turn = khung_luot()
        _khung = _turn if isinstance(_turn, dict) else {}
    follow_up = _khung.get("tham_chieu_cau_truoc") is True
    last_gb = ctx.get("last_group_by") if isinstance(ctx, dict) else []
    # E158-D-V2: dimensions the plan already carries are the user's request,
    # kept verbatim (canonical name from _validate) so an unsupported one
    # reaches QueryBuilder instead of being replaced by the default set;
    # default_dimensions only fills a plan that carries none.
    _req_gb = [str(x).strip() for x in (args.get("group_by") or []) if str(x).strip()] \
        if isinstance(args.get("group_by"), list) else ([str(args.get("group_by")).strip()] if args.get("group_by") else [])
    # E312 dot 12 (GS E603): a follow-up whose frame states dims_mode
    # 'add' merges the screen dimensions (last_gb) with the requested
    # ones; every other turn keeps the line below unchanged. The mode
    # comes from the frame only, never from the question text.
    if follow_up and read_dims_mode(_khung) == "add":
        gb = merge_follow_up_dims(_req_gb, last_gb, allowed, "add")
    else:
        gb = _req_gb or default_dimensions(args.get("group_by"), args, allowed, last_gb, follow_up)
    if gb:
        args["group_by"] = gb[:2]
    else:
        args.pop("group_by", None)
    return plan

# ------------------------------------------------------------- goi va tra ve
def _extract_json(text: str) -> Optional[dict]:
    t = (text or "").strip()
    if t.startswith("```"):
        t = t.strip("`")
        if t.lower().startswith("json"):
            t = t[4:]
    i, j = t.find("{"), t.rfind("}")
    if i == -1 or j <= i:
        return None
    try:
        obj = json.loads(t[i:j + 1])
        return _lift_time_frame(obj) if isinstance(obj, dict) else None
    except Exception:
        return None

# Number of answers whose time frame sat outside "khung" and was moved there (log prints the count only).
DEM_THOI_GIAN_LECH: Dict[str, int] = {"args": 0, "top": 0}

def _lift_time_frame(obj: dict) -> dict:
    """One field, one place: the time frame is read only from khung.thoi_gian.

    A model may put the same object in args.thoi_gian or at the top level; that is the same
    field, so it is moved into khung (khung created with loai_cau = kind when missing). A frame
    already in khung wins; the stray copy is dropped so nothing downstream reads it as an arg.
    Structure only: no sentence text is looked at.

    A ticket (SCHEMA-TONG-0611) is not a stray copy: its top-level thoi_gian
    is the ticket's own field, read by ticket_adapter during conversion, so
    a ticket-shaped answer (same test as ticket_adapter.is_ticket, spelled
    out here to keep this module import-free of the adapter) is returned
    untouched.
    """
    if ("tool" not in obj and "kind" not in obj
            and isinstance(obj.get("loai_cau"), str)
            and any(k in obj for k in ("cong_cu", "chi_so", "doi_tuong", "pham_vi"))):
        return obj
    args = obj.get("args") if isinstance(obj.get("args"), dict) else None
    stray, where = None, None
    if args is not None and "thoi_gian" in args:
        stray, where = args.pop("thoi_gian"), "args"
    if "thoi_gian" in obj:
        top = obj.pop("thoi_gian")
        if stray is None:
            stray, where = top, "top"
    if not isinstance(stray, dict):
        return obj
    kh = obj.get("khung")
    if isinstance(kh, dict) and isinstance(kh.get("thoi_gian"), dict):
        return obj
    if not isinstance(kh, dict):
        kh = obj["khung"] = {"loai_cau": obj.get("kind")}
    kh["thoi_gian"] = stray
    DEM_THOI_GIAN_LECH[where] += 1
    logger.info("[Khung] thoi_gian moved from %s into khung (count %d)", where, DEM_THOI_GIAN_LECH[where])
    return obj

# Cau HOI VE BANG VUA XEM: gia dinh nguong, tinh them tu so lieu dang hien,
# hoi vi sao. Nhan dang bang luat de khoi ton mot luot goi LLM va khoi bi xep
# nham thanh truy van moi (eval a5, 18/09).
_ABOUT_RESULT_RE = re.compile(
    r"^\s*(n[eế]u|gi[aả]\s*s[uử]|what\s*if|if\b)"
    r"|(t[ií]nh\s*(gi[uú]p|h[oộ]|d[uù]m)|t[yỷ]\s*tr[oọ]ng|tr[eê]n\s*m[oỗ]i\s*\d+|"
    r"quy\s*[dđ][oổ]i|v[iì]\s*sao|t[aạ]i\s*sao|sao\s*(l[aạ]i|th[aấ]p|cao)|"
    r"c[oó]\s*\d+\s*(line|d[oò]ng)\s*th[oô]i|th[eế]\s*th[oô]i\s*[àa]?|"
    r"n[eê]n\s*l[aà]m\s*g[iì]|kh[aắ]c\s*ph[uụ]c|c[aả]i\s*thi[eệ]n)",
    re.IGNORECASE)

# B11b2: HOI SAU = hoi NGUYEN NHAN loi / dung may cua mot line ("vi sao loi line FC01 thang 9 tang?"). Nhan bang luat
# (0 luot LLM) va xet TRUOC _ABOUT_RESULT_RE: "vi sao" nam trong ca hai, hoi sau can doc kho chu khong chi doc lai
# bang vua xem. Phai co CA tu hoi nguyen nhan VA chu de loi / dung: "vi sao san luong thap" van la about_result.
# Moi mau chi co mot luong tu, khong long nhau (cau 2000 ky tu van tuyen tinh); \s khop ca NBSP.
_HOI_SAU_RE = re.compile(
    r"v[iì]\s*sao|t[aạ]i\s*sao|nguy[eê]n\s*nh[aâ]n|(?<!\w)why(?!\w)|root\s*cause",
    re.IGNORECASE)
# "dung" khong dau chi tinh khi di voi may / line / chuyen: "dung" tron con la "dùng" / "đúng".
# Bien chu bang \w (Unicode) chu khong [a-z]: "tăng" co "ng" dung sau "ă" -> [a-z] tuong la dau tu.
_HOI_SAU_DUNG_RE = re.compile(
    r"d[ừ]ng|(?<!\w)dung\s*(?:m[aá]y|line|chuy[eề]n)|downtime|loss\s*time|(?<!\w)stop",
    re.IGNORECASE)
# "NG" chi tinh khi viet HOA (?-i:): khong thi khop "ng" cuoi moi tu tieng Viet
_HOI_SAU_LOI_RE = re.compile(
    r"(?<!\w)l[oỗ]i(?!\w)|(?<!\w)defect|(?-i:(?<!\w)NG(?!\w))|ph[eế]\s*ph[aẩ]m",
    re.IGNORECASE)
# Ma line phai co it nhat mot chu so (FC01, CA01, 3): "line rotor a" la TEN goi -> de ten_goi_map tra ma, khong doan
_HOI_SAU_LINE_RE = re.compile(
    r"(?<!\w)(?:line|chuy[eề]n)\s*(?:[:#]\s*)?([a-z]{0,6}\d[a-z0-9_\-]{0,15})(?![\w\-])",
    re.IGNORECASE)
# Ma noi tiep sau ma line dau ("chuyen FC01 va FC02", "line FC01/FC02", "FC01, FC02"): match tung buoc tu vi tri
# cuoi ma truoc (khong luong tu long nhau). Khong nhan ma dung truoc "/so" hay ".so" (ngay "9/2026") hoac don vi
# thoi gian khi ma toan so ("FC01 va 3 ngay", xet o hoi_sau_plan) -> do bat nham ngay / so luong thanh line.
_HOI_SAU_LINE_TIEP_RE = re.compile(
    r"\s*(?:(?:v[aà]|and)(?!\w)|,|/|&|\+)\s*(?:(?:line|chuy[eề]n)\s*(?:[:#]\s*)?)?([a-z]{0,6}\d[a-z0-9_\-]{0,15})"
    r"(?![\w\-]|[./]\d)",
    re.IGNORECASE)
# "3 ngay gan day" = so luong; "2 thang 9" = line 2 roi ten thang (don vi co so theo sau) -> van la ma line
_DON_VI_TG_RE = re.compile(
    r"\s*(?:ng[aà]y|th[aá]ng|tu[aầ]n|n[aă]m|gi[oờ]|days?|weeks?|months?|years?|hours?)(?!\w)(?!\s*\d)",
    re.IGNORECASE)
# Lop ky tu co '.' (ma model co the "AB1.2"), nhung dau cham cuoi cau ("model AB12.") khong thuoc ma: cat o
# hoi_sau_plan, khong thi loc model_code = 'AB12.' ra 0 dong va bao nham "khong co nghi pham"
_HOI_SAU_MODEL_RE = re.compile(
    r"(?<!\w)model\s*(?:[:#]\s*)?([a-z0-9_\-.]{0,20}\d[a-z0-9_\-.]{0,20})(?![A-Za-z0-9_\-.])",
    re.IGNORECASE)
def _model_trong_cau(t: str):
    from .scope_filters import bien_chung

    out = []
    for m in _HOI_SAU_MODEL_RE.finditer(t):
        if bien_chung(t, m.start(1), m.end(1)):
            out.append(m.group(1))
    return out

# Chu the san xuat: "vi sao" + "loi" chua du ("tai sao bao loi vay?" la hoi ve loi cua chinh Sun -> duong cu)
# B11b2v2(2) (B65-4 luot 2): "máy chủ" / "máy tính" khong phai may san xuat -> lookahead am.
_HOI_SAU_CHU_THE_RE = re.compile(
    r"(?<!\w)(?:line|chuy[eề]n|model|m[aá]y(?!\s+(?:ch[uủ]|t[ií]nh)(?!\w))|machine|equipment)(?!\w)",
    re.IGNORECASE)
# "tại sao Sun lỗi hôm qua?", "vì sao máy chủ bị lỗi" = hoi ve loi cua chinh Sun / he thong, khong phai loi san
# xuat. Can rieng vi moc thoi gian ("hôm qua") du de qua cua chu the. Chu the phai dung NGAY truoc tu loi / dung.
_HOI_SAU_HE_THONG_RE = re.compile(
    r"(?<!\w)(?:sun|m[aá]y\s+ch[uủ]|m[aá]y\s+t[ií]nh|server|computer)\s+"
    r"(?:(?:b[iị]|b[aá]o|[dđ]ang|l[aạ]i|hay|c[uứ])\s+){0,2}(?:l[oỗ]i|d[uừ]ng|h[oỏ]ng|treo|s[aậ]p|error|down)(?!\w)",
    re.IGNORECASE)
HOI_SAU_CHI_SO = ("loi", "dung")
HOI_SAU_CAU_TOI_DA = 2000
# B53b1: tu hoi MUC THAY DOI. "tăng" khong lan "tầng" (lop [aă] khong co ầ); ranh \w (Unicode) hai dau.
_THAY_DOI_RE = re.compile(
    r"(?<!\w)(?:gi[aả]m|t[aă]ng|ch[eê]nh(?:\s*l[eệ]ch)?|decreas\w*|increas\w*|drop\w*|declin\w*|differ\w*)(?!\w)",
    re.IGNORECASE)

def _ma_line_trong_cau(t: str) -> List[str]:
    """Moi ma line trong cau (sau 'line' / 'chuyen' va cac ma liet ke noi tiep), da UPPER, sap xep, khong trung.
    Ma co ky tu ngoai ASCII giu nguyen (khong UPPER): 'ſ01'.upper() = 'S01' se thanh ma that ma nguoi dung khong go."""
    def _up(c: str) -> str:
        return c.upper() if c.isascii() else c

    found = set()
    for m in _HOI_SAU_LINE_RE.finditer(t):
        found.add(_up(m.group(1)))
        pos = m.end()
        # Lay het ma liet ke sau ma dau: >= 2 ma -> hoi lai (truoc day lang le chon ma dau)
        while True:
            n = _HOI_SAU_LINE_TIEP_RE.match(t, pos)
            # Ma toan so ngay truoc don vi thoi gian la so luong ("FC01 va 3 ngay"), khong phai line
            if not n or (n.group(1).isdigit() and _DON_VI_TG_RE.match(t, n.end())):
                break
            found.add(_up(n.group(1)))
            pos = n.end()
    return sorted(found)

def _ky_tu_an_canh_ma(t: str) -> bool:
    """Co ky tu vo hinh (Cf: ZWSP/ZWNJ/WJ/SHY/LRM/BOM) hoac U+FFFD dinh lien chu/so ASCII khong. 'MO0<ZWNJ>1' thi
    regex dung o ky tu vo hinh va bat 'MO0' -> ma cat cut trong hop le; gap dang nay thi khong lay ma tu cau."""
    import unicodedata

    for i, c in enumerate(t):
        if c == "\ufffd" or unicodedata.category(c) == "Cf":
            for j in (i - 1, i + 1):
                if 0 <= j < len(t) and t[j].isascii() and t[j].isalnum():
                    return True
    return False

def _ma_line_chu_va_so(v: str) -> bool:
    # isascii: [a-z] + IGNORECASE con khop 'ſ' / Kelvin 'K', \d khop so toan kho -> ma MES khong co nhung ky tu do
    return (v.isascii() and any(c.isalpha() for c in v) and any(c.isdigit() for c in v))

def _so_thang(d_from: Any, d_to: Any) -> int:
    """So thang lich ky [from, to] cham toi; 0 khi thieu / hong / nguoc."""
    try:
        a, b = date.fromisoformat(str(d_from)[:10]), date.fromisoformat(str(d_to)[:10])
    except (TypeError, ValueError):
        return 0
    if b < a:
        return 0
    return (b.year - a.year) * 12 + (b.month - a.month) + 1

def _ma_ok(v: Any) -> bool:
    import unicodedata

    return (isinstance(v, str) and 1 <= len(v.strip()) <= 40
            and not any(unicodedata.category(c) in ("Cc", "Cs") for c in v))

def _line_cua_top(t: str, top: Any, fac: Any) -> List[str]:
    """B53e4 (H10.4): "tai sao may TMS-022-0001 dung nhieu vay?" (app.py da thay "may do" bang ma top) -> hoi sau
    phan tich LINE cua may do; truoc day thieu line nen Sun hoi lai "line nao". Chi khi cau nhac dung ma may top
    (nguyen tu, khong phai tien to cua ma dai hon), top biet line, va cung nha may. Khong chac -> [] (nhu cu)."""
    if not isinstance(top, dict) or top.get("loai") != "equipment":
        return []
    ma, ln = str(top.get("ma") or "").strip(), str(top.get("line") or "").strip()
    if not (ma and _ma_ok(ma) and ln and _ma_ok(ln)):
        return []
    nm = str(top.get("nha_may") or "").strip().upper()
    if nm and fac and nm != str(fac).strip().upper():
        return []
    if not re.search(r"(?<![\w\-])" + re.escape(ma) + r"(?![\w\-])", t, re.IGNORECASE):
        return []
    return [ln.upper()]

def _khung_period(tg: Any) -> Optional[tuple]:
    """(from, to) of a turn frame's thoi_gian via doi_moc, else None.

    hoi_sau counts production defect / downtime figures, so the frame is
    resolved with loai_so san_xuat (ontology maps defect to san_xuat).
    A frame with no usable period (khong_co / khong_ro / loi / unresolvable)
    yields None and the caller falls back to the table on screen."""
    if not isinstance(tg, dict) or not tg.get("kieu"):
        return None
    if tg.get("kieu") in ("khong_co", "khong_ro") or tg.get("loi"):
        return None
    try:
        from .kieu_thoi_gian import doi_moc
        _now = gio_vn.bay_gio()
        _raw = doi_moc(tg, _now.date(), _now, "san_xuat")
    except Exception:  # noqa: BLE001 - unresolvable frame -> ctx fallback
        return None
    if isinstance(_raw, dict) and _raw.get("from") and _raw.get("to"):
        return str(_raw["from"])[:10], str(_raw["to"])[:10]
    return None


def hoi_sau_plan(user_input: str, ctx: dict, khung: dict | None = None) -> Optional[dict]:
    """Cau hoi sau -> ke hoach tool hoi_sau (kind=data), None = khong phai hoi sau. Thieu line -> 'missing': ['line']
    (app.py hoi lai); thieu ky de app.py hoi nhu moi cau du lieu (_needs_period_question).
    khung: the turn frame of this follow-up (from the LLM ticket); its thoi_gian is the only source of
    the period, via doi_moc — the question text is never re-read for a period."""
    import unicodedata

    from .scope_filters import is_factory_code

    t = unicodedata.normalize("NFC", str(user_input or "")[:HOI_SAU_CAU_TOI_DA])
    if not _HOI_SAU_RE.search(t):
        return None

    if _HOI_SAU_HE_THONG_RE.search(t) and not _ma_line_trong_cau(t):
        # loi cua Sun / may chu -> duong cu (bo chon LLM / chat). Co ma line ("Sun bao loi line FC01") = khong
        # chac la hoi ve he thong -> giu hoi sau nhu 12273de
        return None
    chi_so = "dung" if _HOI_SAU_DUNG_RE.search(t) else ("loi" if _HOI_SAU_LOI_RE.search(t) else None)
    if not chi_so:
        return None
    ctx = ctx if isinstance(ctx, dict) else {}
    raw_ctx_lines = ctx.get("line_codes") or []
    ctx_lines = [str(x).strip().upper() for x in raw_ctx_lines if _ma_ok(str(x or ""))]
    # KHOAN-BO-DOC-GIO-HOI-SAU (E458): the period comes only from the turn
    # frame (khung.thoi_gian via doi_moc). A frame period also anchors the
    # turn, like the old text period did; the text itself is never re-read.
    _tg = khung.get("thoi_gian") if isinstance(khung, dict) else None
    _ky = _khung_period(_tg)
    # Can chu the san xuat: tu line/model/may trong cau, ky cua khung luot, hoac ngu canh dang loc
    # line (ke ca ma hong -> van hoi lai line). Khong co gi -> duong cu ("tai sao bao loi vay?").
    if not (_HOI_SAU_CHU_THE_RE.search(t) or _ky or raw_ctx_lines):
        return None
    args: Dict[str, Any] = {"chi_so": chi_so}
    fac = next((x for x in _ten_nha_may_trong(t) if is_factory_code(x)), "")
    fac = fac or str(ctx.get("factory_code") or "").strip().upper()
    if fac and is_factory_code(fac):
        args["factory"] = fac
    if _ky:
        args["from"], args["to"] = _ky
    elif ctx.get("last_time_from") and ctx.get("last_time_to"):
        args["from"], args["to"] = str(ctx["last_time_from"])[:10], str(ctx["last_time_to"])[:10]
    lines = _ma_line_trong_cau(t)
    if not lines:
        lines = _line_cua_top(t, ctx.get("doi_tuong_top"), args.get("factory"))
    if not lines:
        # Ngu canh dang loc DUNG MOT line thi dung line do; >= 2 line -> hoi lai, khong chon ho
        lines = sorted(set(ctx_lines))
    out: Dict[str, Any] = {"kind": "data", "tool": "hoi_sau", "entity": "root_cause", "args": args}
    if len(lines) == 1:
        args["line"] = lines[0]
    else:
        out["missing"] = ["line"]
        if lines:
            out["line_options"] = lines[:20]
    models = sorted({m.rstrip(".") for m in _model_trong_cau(t)})
    if len(models) == 1:
        args["model"] = models[0]
    return out

# B66: "may X tu 19h04 den 20h04 co bao nhieu so serial len he thong" — DEM serial (khong phai truy vet nhan)
_DS_SERIAL_RE = re.compile(r"(?<!\w)(?:serials?|시리얼)(?!\w)", re.IGNORECASE)
# Tin hieu MAY (cau dem la dem CUA MOT MAY): may / machine / thiet bi / tester / airleak / 설비
_DS_MAY_RE = re.compile(r"(?<!\w)(?:may|machines?|equipment|thiet\s*bi|testers?|air\s*leak\w*)(?!\w)|설비", re.IGNORECASE)
# ------------------------------------------------- B65-5 L2a: luot goi LLM tool_select (tach khoi select)
def _khoa_cache(user_input: str, ctx: dict, locale: str) -> str:
    return __import__("hashlib").sha1(
        (str(user_input) + "|" + json.dumps({k: ctx.get(k) for k in sorted(ctx)}, ensure_ascii=False, default=str)
         + "|" + locale + "|" + gio_vn.hom_nay().isoformat()
         # Danh sach cong cu khac nhau -> khoa khac: ke hoach tra_kho da nho khong duoc tra lai khi dang an tra_kho
         + ("|an_tra_kho" if _an_tra_kho.get() else "")
         # B65-5: ke hoach nho luc co khung bat khong tra cho luc tat va nguoc lai; tat -> khoa giu nguyen tung byte
         + "|khung|thoi_gian").encode("utf-8")).hexdigest()[:24]

# "429" chi tinh khi la ma HTTP dung rieng ("HTTP 429", "status 429", "429 Too Many"), khong trong "req_id=a4291b"
_MA_429 = re.compile(r"(?<![\w.=/-])429(?![\w.-])")

def _ma_loi(e: BaseException) -> str:
    """Loi goi Groq -> ma ngan cho khung (khi_khung_hong / L3a): 429 (moi key bi gioi han), timeout, loi_goi."""
    t = "%s %s" % (type(e).__name__, e)
    ma = getattr(e, "status_code", None) or getattr(getattr(e, "response", None), "status_code", None)
    if ma == 429 or "rate limit" in t.lower() or _MA_429.search(t) or "gioi han" in t:
        return "429"
    if "timeout" in t.lower() or isinstance(e, TimeoutError):
        return "timeout"
    return "loi_goi"

def _select_response_format() -> Dict[str, Any]:
    """Response format for the selection turn: a json_schema envelope on the
    Claude channel (the schema is enforced there by output_config.format),
    plain json_object elsewhere. Groq does not enforce a schema; _kiem_khung
    stays the second check on that path."""
    if (os.getenv("LLM_PROVIDER") or "").strip().lower() != "claude":
        return {"type": "json_object"}
    if (os.getenv("PROMPT_BUILD") or "").strip().lower() == "spec":
        # SCHEMA-TONG-0611: in spec mode the enforced schema is the unified
        # ticket; the adapter converts the answer back to the legacy shape.
        try:
            from .ticket_schema import build_ticket_schema

            return {"type": "json_schema",
                    "json_schema": {"name": "tool_select", "schema": build_ticket_schema()}}
        except Exception as exc:
            logger.warning("[ToolSelect] khong dung duoc schema phieu, lui ve schema legacy: %s", exc)
    from .select_schema import build_single_kind_schema

    return {"type": "json_schema",
            "json_schema": {"name": "tool_select", "schema": build_single_kind_schema()}}

def _select_messages(user_input: str, ctx: dict, locale: str, schema_rejected: bool = False) -> list:
    """Messages for the selection turn. In spec mode the ticket format
    description generated from the schema is appended to the system
    prompt ONLY when the channel cannot enforce the schema: a non-Claude
    channel (Groq, Muse), or the Claude retry after a schema rejection
    (schema_rejected=True). On the Claude channel the schema is enforced
    by output_config.format, so the description only duplicates it
    (LUAT-TOM-TAT item 1, KHOAN-B16 B5). Legacy mode is untouched."""
    messages = _build_messages(user_input, ctx, locale, khung=True, thoi_gian=True)
    schema_enforced = (os.getenv("LLM_PROVIDER") or "").strip().lower() == "claude" and not schema_rejected
    if (os.getenv("PROMPT_BUILD") or "").strip().lower() == "spec" and messages and not schema_enforced:
        try:
            from .ticket_schema import describe_ticket_format

            messages[0] = dict(messages[0])
            messages[0]["content"] = str(messages[0].get("content") or "") + "\n" + describe_ticket_format()
        except Exception as exc:
            logger.warning("[ToolSelect] khong dung duoc mo ta phieu vao prompt: %s", exc)
    return messages

async def goi_tool_select(user_input: str, ctx: dict, locale: str = "vi") -> Dict[str, Any]:
    """MOT luot LLM tool_select (co cache). Tra {obj, loi, tu_cache, cache_key[, plan_cache][, khung]}:
    obj = JSON LLM (None khi loi / cache); loi = None | khong_key | 429 | timeout | loi_goi | json_hong | cau_hinh_hong;
    plan_cache = ke hoach da nho (select tra thang). Khong nem loi. Dat ContextVar khung_luot (None khi khong co)."""
    from ..ai import groq_keys

    _khung_luot.set(None)
    ctx = ctx if isinstance(ctx, dict) else {}
    out: Dict[str, Any] = {"obj": None, "loi": None, "tu_cache": False, "cache_key": None}
    if not groq_keys.has_keys():
        out["loi"] = "khong_key"
        return out

    h = _khoa_cache(user_input, ctx, locale)
    cache_key = out["cache_key"] = "toolsel:" + h
    try:
        from ..cache.redis_cache import cache as rc

        hit = await rc.get(cache_key)
        if isinstance(hit, dict) and hit.get("kind") and str(hit.get("kind")).strip().lower() != "clarify" and not (
                _an_tra_kho.get() and str(hit.get("tool") or "").strip().lower() == TRA_KHO_TOOL):
            logger.info("[Schema] dung lai ket qua da nho")
            out["tu_cache"], out["plan_cache"] = True, hit
            kh = await rc.get(_khung_cache_key(h, ctx))
            if isinstance(kh, dict):
                out["khung"] = kh
                _khung_luot.set(kh)
            return out
    except Exception:
        pass

    payload = {
        "model": MODEL,
        "messages": _select_messages(user_input, ctx, locale),
        "temperature": 0,
        "max_tokens": 1024,
        "reasoning_effort": "low",
        "response_format": _select_response_format(),
    }
    try:
        from ..usage import meter

        with meter.purpose("tool_select"):
            data = await groq_keys.chat_async(payload, timeout=TIMEOUT)
    except Exception as e:
        logger.warning("[Schema] khong goi duoc LLM: %s -> busy reply (1B.6)", type(e).__name__)
        out["loi"] = _ma_loi(e)
        return out

    # Only the real Groq envelope is accepted: choices[0].message.content.
    # A bare dict or a bare JSON string is not a Groq response, so it
    # yields no object and falls through to the json_hong path below.
    choice = ((data or {}).get("choices") or [{}])[0] if isinstance(data, dict) else {}
    if isinstance(choice, dict) and choice.get("finish_reason") == "length":
        # JSON co the bi cat (prompt khung dai hon) — chi dem, khong in cau hoi
        DEM_KHUNG["length"] += 1
        logger.info("[Khung] finish_reason=length (dem %d)", DEM_KHUNG["length"])
    obj = _extract_json(((choice.get("message") if isinstance(choice, dict) else None) or {}).get("content") or "")
    if isinstance(obj, dict):
        # SCHEMA-TONG-0611: a ticket-shaped answer (spec mode) is converted
        # to the legacy shape before the frame check and validation below.
        from .ticket_adapter import TicketConfigError, is_ticket, to_legacy_obj

        if is_ticket(obj):
            try:
                obj = to_legacy_obj(obj, question=user_input)
            except TicketConfigError as e:
                # A config fault is Sun's own failure, not an unclear question:
                # the busy reply, never a conversion against an empty config.
                logger.error("[Schema] ticket conversion stopped: %s", e)
                out["loi"] = "cau_hinh_hong"
                return out
    if not obj:
        logger.warning("[Schema] khong doc duoc JSON tra ve -> ask back (1B.6)")
        out["loi"] = "json_hong"
        return out
    from .hieu_cau import kiem_khung

    kh = kiem_khung(obj, user_input, ctx, khung_truoc=_scope_frame_with_history_display(ctx))
    DEM_KHUNG["co_khung" if kh else "khong_khung"] += 1
    if kh:
        out["khung"] = kh
        _khung_luot.set(kh)
        try:
            from ..cache.redis_cache import cache as rc3

            await rc3.set(_khung_cache_key(h, ctx), kh, ttl=CACHE_TTL)
        except Exception:
            pass
    # The frame above was checked from the raw answer; the plan below reads
    # the old contract (kind + khung.loai_cau / chu_the).
    out["obj"] = _normalize_llm_obj(obj)
    return out

def _failure(code: str) -> dict:
    """Failure record of select(); retry_in = seconds until a Groq key is free again (at least 5)."""
    import math

    from ..ai import groq_keys

    try:
        wait = float(groq_keys.soonest_wait())
    except Exception:  # noqa: BLE001 - no key state -> default wait
        wait = 0.0
    return {"code": str(code), "retry_in": max(5, int(math.ceil(wait)))}

async def _retry_when_limited(kq: dict, user_input: str, ctx: dict, locale: str) -> dict:
    """1B.6: every key rate-limited -> wait until the soonest key is free, within busy_wait_cap(), and call ONCE
    more. A longer wait, or any other failure, is returned as is (the caller replies "overloaded")."""
    if not isinstance(kq, dict) or kq.get("loi") != "429":
        return kq
    import asyncio

    from ..ai import groq_keys

    try:
        wait = float(groq_keys.soonest_wait())
    except Exception:  # noqa: BLE001
        wait = 0.0
    cap = busy_wait_cap()
    if cap <= 0 or wait > cap:
        logger.info("[Schema] groq limited, soonest key in %.0fs > cap %ds -> busy reply", wait, cap)
        return kq
    await asyncio.sleep(wait + 0.2)
    logger.info("[Schema] groq limited, waited %.1fs, one retry", wait)
    return await goi_tool_select(user_input, ctx, locale)

def _align_tool_with_frame_metrics(plan: dict, frame: Any) -> dict:
    """Switch a data plan to the single tool whose tools.yaml metrics cover
    the whole tier-1 frame metric set, when the chosen tool cannot answer
    any of those keys. No switch when the plan is not data, the frame has
    no metric keys, the chosen tool has no metrics list (it is chosen by
    other criteria), the chosen tool already covers at least one key, or
    the frame keys are covered by zero or several tools (ambiguous: keep
    the model's choice). No metric list is typed here: every list comes
    from tools.yaml. A switch keeps group_by dimensions the new tool
    allows or that are known dimensions (E158-D-V2), for QueryBuilder to
    decide on; only dimensions outside the known vocabulary are dropped."""
    if not isinstance(plan, dict) or str(plan.get("kind") or "").strip().lower() != "data":
        return plan
    if not isinstance(frame, dict):
        return plan
    keys: List[str] = []
    for raw in (frame.get("chi_so") or []):
        key = str(raw).strip() if isinstance(raw, str) else ""
        if key and key not in keys:
            keys.append(key)
    if not keys:
        return plan
    current = tool_by_name(plan.get("tool"))
    if not current:
        return plan
    current_metrics = [str(m).strip() for m in (current.get("metrics") or []) if isinstance(m, str) and str(m).strip()]
    if not current_metrics or any(key in current_metrics for key in keys):
        return plan
    candidates = []
    for tool in tools():
        if not isinstance(tool, dict):
            continue
        tool_metrics = {str(m).strip() for m in (tool.get("metrics") or []) if isinstance(m, str) and str(m).strip()}
        if tool_metrics and set(keys) <= tool_metrics:
            candidates.append(tool)
    if len(candidates) != 1:
        return plan
    candidate = candidates[0]
    args = dict(plan.get("args") or {}) if isinstance(plan.get("args"), dict) else {}
    allowed = [str(g) for g in (candidate.get("group_by") or [])]
    if "group_by" in args:
        # E158-D-V2: a switch must not silently drop a requested dimension
        # either (same law as _validate): keep known dimensions, in either
        # name of the process alias pair, for QueryBuilder to decide on.
        _known = {str(d) for _t in tools() for d in (_t.get("group_by") or [])} | {"processType", "process"}
        kept = [g for g in args.get("group_by") if str(g) in allowed or str(g) in _known] if isinstance(args.get("group_by"), list) else []
        if kept:
            args["group_by"] = kept
        else:
            args.pop("group_by", None)
    logger.info("[Schema] tool aligned by frame metrics: %s -> %s for %s", plan.get("tool"), candidate.get("name"), ",".join(keys))
    return dict(plan, tool=candidate.get("name"), entity=candidate.get("entity"), args=args)

# 1B-G2 (S2): asking the REASON of a defect / stop listed in the table on screen is a
# root-cause question (tools.yaml hoi_sau), not a comment on the table. Keyed by the tool of
# that table; hoi_sau analyses one line, so the line comes from the context or is asked back like hoi_sau_plan.
# E312: the reason intent comes from the ticket frame (y_dinh == "tim_nguyen_nhan"), never from
# reason words in the raw question.
_REASON_TABLE_CHI_SO = {"loi": "loi", "dung_may": "dung"}

def _reason_about_table(plan, question, ctx):
    """about_result plan + the ticket frame states the root-cause intent
    (y_dinh == "tim_nguyen_nhan") + the table on screen comes from loi /
    dung_may -> hoi_sau plan. The frame is the plan's own frame when it
    carries one, else the current turn frame. Anything else (another
    kind, no stated reason intent, no history, a table of another tool)
    -> the plan unchanged. The raw question is never re-read."""
    if not isinstance(plan, dict) or plan.get("kind") != "about_result":
        return plan
    _frame = plan.get("khung") if isinstance(plan.get("khung"), dict) else khung_luot()
    if not isinstance(_frame, dict) or str(_frame.get("y_dinh") or "").strip() != "tim_nguyen_nhan":
        return plan
    from . import turn_record as _tr
    ctx = ctx if isinstance(ctx, dict) else {}
    last = None
    for turn in reversed(ctx.get("history") or []):
        rec = _tr.record_of(turn)
        if isinstance(rec, dict) and rec.get("question_type") == "data":
            last = rec
            break
    chi_so = _REASON_TABLE_CHI_SO.get(str((last or {}).get("tool") or ""))
    if not chi_so:
        return plan
    args: Dict[str, Any] = {"chi_so": chi_so}
    fac = str(last.get("factory") or ctx.get("factory_code") or "").strip().upper()
    if fac:
        args["factory"] = fac
    period = last.get("period") if isinstance(last.get("period"), dict) else {}
    if period.get("from") and period.get("to"):
        args["from"], args["to"] = str(period["from"])[:10], str(period["to"])[:10]
    elif ctx.get("last_time_from") and ctx.get("last_time_to"):
        args["from"], args["to"] = str(ctx["last_time_from"])[:10], str(ctx["last_time_to"])[:10]
    lines = sorted({str(x).strip().upper() for x in (ctx.get("line_codes") or []) if _ma_ok(str(x or ""))})
    out: Dict[str, Any] = {"kind": "data", "tool": "hoi_sau", "entity": "root_cause", "args": args}
    # GS-QUYET 04/11 C (H64): no line is no ask-back at this step; app.py settles the line before the service
    if len(lines) == 1:
        args["line"] = lines[0]
    elif lines:
        out["line_options"] = lines[:20]
    logger.info("[Schema] reason about a %s table -> hoi_sau", last.get("tool"))
    return out

def _serial_named_again(plan, question, ctx):
    """1B-G2 (S2): the model asks the topic back while the question names serials again right after a
    dem_serial table -> the same tool. A clarify with a real missing slot -> the plan unchanged."""
    if not isinstance(plan, dict) or plan.get("kind") != "clarify":
        return plan
    if [m for m in (plan.get("missing") or []) if m != "topic"]:
        return plan
    if not isinstance(question, str) or not _DS_SERIAL_RE.search(question):
        return plan
    from . import turn_record as _tr
    for turn in reversed((ctx or {}).get("history") or []):
        rec = _tr.record_of(turn)
        if isinstance(rec, dict) and rec.get("question_type") == "data":
            if rec.get("tool") != "dem_serial":
                return plan
            args = {"factory": rec["factory"]} if rec.get("factory") else {}
            logger.info("[Schema] serials named again after a dem_serial table -> dem_serial")
            return {"kind": "data", "tool": "dem_serial", "entity": "serial_count", "args": args}
    return plan

def _restore_pending_machine_choice(frame: Any, obj: Any, ctx: Any) -> Any:
    """KHOAN-CHON-MAY-V1 (A): restore a machine the LLM chose from the pending ask-back list.

    kiem_khung (hieu_cau) only keeps object phrases anchored in the current question, so a
    choice written as a listed code / name for a bare reply ("2") is already gone from the
    validated frame when select() sees it. The raw ticket still holds what the LLM wrote: an
    item of kind "may" whose normalized text exactly equals a pending candidate's code, name
    or station is put back into the frame, verbatim. Anything else stays dropped, and the
    service still resolves the written machine against the catalogue — this only re-admits
    the LLM's own choice among the machines the system itself listed. No reply text is
    parsed or ranked here: the ordinal / name mapping is the LLM's, read from the window.
    The frame is copied before the item list is extended."""
    if not isinstance(frame, dict) or not isinstance(obj, dict) or not isinstance(ctx, dict):
        return frame
    try:
        from . import turn_record as _tr_r

        cands = _tr_r.pending_machine_candidates(ctx.get("history"))
    except Exception:  # noqa: BLE001 - unreadable candidates -> no restore
        return frame
    if not cands:
        return frame
    raw = obj.get("khung") if isinstance(obj.get("khung"), dict) else {}
    items = raw.get("doi_tuong") if isinstance(raw, dict) else None
    if not isinstance(items, list) or not items:
        return frame
    try:
        from .ten_goi_map import chuan as _chuan_r
    except Exception:  # noqa: BLE001 - no normalizer -> no restore
        return frame
    have = set()
    for it in (frame.get("doi_tuong") or []):
        if isinstance(it, dict) and isinstance(it.get("nguyen_van"), str):
            have.add(_chuan_r(it["nguyen_van"]))
    allowed = {}
    for c in cands:
        for field in (c.get("ma"), c.get("ten"), c.get("tram")):
            if isinstance(field, str) and field.strip():
                allowed[_chuan_r(field)] = True
    add = []
    for it in items:
        if not isinstance(it, dict):
            continue
        if str(it.get("loai") or "").strip().lower() != "may":
            continue
        nv = it.get("nguyen_van")
        if not isinstance(nv, str) or not nv.strip():
            continue
        key = _chuan_r(nv)
        if key and key in allowed and key not in have:
            add.append({"nguyen_van": nv.strip(), "loai": "may"})
            have.add(key)
    if not add:
        return frame
    out = dict(frame)
    out["doi_tuong"] = [dict(x) if isinstance(x, dict) else x for x in (frame.get("doi_tuong") or [])] + add
    return out


def _is_hangul_char(ch):
    """Hangul by code point (the M4 splitter's ranges, KHOAN-KO-TACH-TOKEN-
    LATIN-HAN-V1): a syllable (AC00-D7A3) or a jamo NFKD produces (1100-11FF,
    3130-318F, A960-A97F, D7B0-D7FF). This is the single script classifier of
    this module: every Latin | Hangul split below goes through it."""
    o = ord(ch)
    return (0xAC00 <= o <= 0xD7A3 or 0x1100 <= o <= 0x11FF
            or 0x3130 <= o <= 0x318F or 0xA960 <= o <= 0xA97F
            or 0xD7B0 <= o <= 0xD7FF)


def _split_latin_hangul(tok):
    """Split one token at Latin-letter/digit | Hangul script boundaries
    (the M4 splitter, lifted to module level unchanged). Only boundaries
    are added; tokens are never merged."""
    parts, cur, prev = [], [], None
    for ch in tok:
        kind = ("h" if _is_hangul_char(ch)
                else "l" if ch.isascii() and (ch.isalpha() or ch.isdigit()) else "o")
        if prev is not None and kind != prev and {kind, prev} == {"h", "l"}:
            parts.append("".join(cur))
            cur = []
        cur.append(ch)
        prev = kind
    if cur:
        parts.append("".join(cur))
    return parts


_PARTICLE_FORMS = None


def _particle_forms():
    """Normalized (ten_goi_map.chuan) forms of the Korean particles, from
    the single shared source thuc_the._tro_tu_han_tat_ca, longest first so
    the longest trailing particle is split first."""
    global _PARTICLE_FORMS
    if _PARTICLE_FORMS is None:
        from .ten_goi_map import chuan as _chuan
        from .thuc_the import _tro_tu_han_tat_ca
        forms = {f for f in (_chuan(p) for p in _tro_tu_han_tat_ca()) if f}
        _PARTICLE_FORMS = sorted(forms, key=len, reverse=True)
    return _PARTICLE_FORMS


def _split_hangul_particle(tok):
    """Add a boundary before a trailing Korean particle of a Hangul-only
    token (normalized form). Only boundaries are added: the token is never
    merged or shortened, and a token that is only a particle stays whole."""
    rest, suffix = tok, []
    while rest:
        hit = None
        for part in _particle_forms():
            if len(rest) > len(part) and rest.endswith(part):
                hit = part
                break
        if hit is None:
            break
        suffix.append(hit)
        rest = rest[:len(rest) - len(hit)]
    if not suffix:
        return [tok]
    return [rest] + suffix[::-1]


_TOK_PUNCT = "?!.,;:()[]\"'"
_TOK_SPLIT = "()[]\"'"


def _phrase_tokens(phrase):
    """Normalized tokens of a phrase (ten_goi_map.chuan, accent-stripped),
    split at Latin | Hangul script boundaries and at a trailing Korean
    particle of a Hangul part. Sentence punctuation glued to a token is
    stripped from both ends first. Brackets and quotes glued INSIDE a
    token are token boundaries too (E866): a name written as
    'noun(Name)' or '[Name]' must yield the same tokens as the bare name,
    while '.', ':', '-', '/' and ',' inside a token are NOT boundaries,
    so codes and hour marks ('08:00', 'BA-01', '1.5') stay whole. The
    question and every span go through this same split, so a stated span
    matches the question tokens."""
    from .ten_goi_map import chuan as _chuan
    out = []
    for tok in _chuan(str(phrase or "")).split():
        for ch in _TOK_SPLIT:
            tok = tok.replace(ch, " ")
        for sub in tok.split():
            sub = sub.strip(_TOK_PUNCT)
            if not sub:
                continue
            for part in _split_latin_hangul(sub):
                if part and all(_is_hangul_char(c) for c in part):
                    out.extend(_split_hangul_particle(part))
                else:
                    out.append(part)
    return tuple(out)


def _line_bare_code(word):
    """Bare Latin part of a word glued to a line type name, else None.

    The word must split (the shared _split_latin_hangul) into exactly two
    parts, one Latin and one Hangul, and the Hangul part must be a single-
    word line type name from the same source RESOLVE-SUA-V2 uses for type
    names (hieu_cau._object_type_phrases: ontology doi_tuong_loai maps the
    kind to the domain type, whose names live in the domain-model type table)."""
    parts = _split_latin_hangul(word)
    if len(parts) != 2:
        return None
    if _is_hangul_char(parts[0][0]) and not _is_hangul_char(parts[1][0]):
        hangul, latin = parts[0], parts[1]
    elif _is_hangul_char(parts[1][0]) and not _is_hangul_char(parts[0][0]):
        latin, hangul = parts[0], parts[1]
    else:
        return None
    if not latin.isascii():
        return None
    try:
        from .hieu_cau import _fold_word, _object_type_phrases
        names = {p[0] for p in _object_type_phrases("line") if len(p) == 1}
    except Exception:  # noqa: BLE001 - no type source -> no bare code
        return None
    return latin if _fold_word(hangul) in names else None


def _drop_fabricated_ticket_spans(result: dict, plan: dict, user_input: str, ctx: dict) -> dict:
    """E296: drop ticket spans the question never stated (dem_serial only).

    The ticket (plan + its frame) may name a machine or a time the user never
    asked about; answering from it would return a number for the wrong machine
    or the wrong hours. Only the ticket's own spans are checked, never the
    question re-read for meaning: a span counts as stated when its
    normalized tokens (ten_goi_map.chuan, accent-stripped) appear as one
    contiguous run in the normalized question tokens (_contains_tokens).
    Sentence punctuation glued to a token ("may plasma 1?") is stripped
    from both ends of each token first, so a span the question does state
    at a sentence end is not dropped for the punctuation. Tokens are also
    split at a Latin-letter/digit | Hangul script boundary (KHOAN-KO-TACH-
    TOKEN-LATIN-HAN-V1): NFKD decomposes a Hangul syllable into jamo with
    no space, so a particle glued to a Latin name ("printer" + the jamo of
    "reul") would otherwise hide the span; only boundaries are added,
    tokens are never merged. KHOAN-KO-MA-LATIN-LOP-CHAN-SUA-V1 adds one
    more boundary in the same split: a Hangul part that ends with a Korean
    particle (thuc_the._tro_tu_han_tat_ca, compared in the same normalized
    form) is split before that particle, so a span naming the bare noun
    (PLASMA1 + equipment noun) matches the question token that carries the
    particle glued after the noun.
    A span also counts as stated when it is already settled: it appears in
    the frame of the previous turn (ctx last_scope_frame), in the topic the
    LLM already replaced (ctx data_topic), or in a turn record of the
    history (turn_record.record_of, its doi_tuong and its period frame).
    Those sources are structured data the system already settled, not new
    meaning read from the raw text. A span in none of these sources is
    still fabricated and is dropped.
    KHOAN-KHUNG-GIO-CAP-V3 (A): an hour mark (gio_bat_dau/ket_thuc_
    nguyen_van) also counts as stated when it occurs as a substring of the
    frame's own thoi_gian nguyen_van and that nguyen_van itself occurs as
    a contiguous token run in the question (_contains_tokens). The question
    often glues both marks into one token ("8h-10h", "8" plus the Korean hour
    and from particles), so the marks are substrings of the stated frame text, not new claims.
    The gate is the frame text itself: a mark outside it ("9h" inside
    "8h-10h ...") is still fabricated. The substring must start at the
    text start or after a non-alphanumeric character, so "8h" is not
    rescued by "18h". The raw question is never re-read for this: only
    the ticket frame's own text and the question tokens are compared.
    Machine spans come from
    _named_items(frame, "may"); time spans from the frame's thoi_gian
    nguyen_van and gio_bat_dau/ket_thuc_nguyen_van. A fabricated machine
    drops args equipment, adds missing "may" and removes the span from the
    frame carried on the result; a fabricated time drops from/to/time_window
    and marks time_result hoi_lai so the turn asks back instead of
    answering. A ticket with no object and no period keeps its missing list
    as it is. The frame is read from the plan first, then the current turn
    (khung_luot), then ctx: plan carries the validated ticket.
    """
    frame = plan.get("khung") if isinstance(plan.get("khung"), dict) else None
    if frame is None:
        try:
            frame = khung_luot()
        except Exception:  # noqa: BLE001 - no turn frame -> nothing to check
            frame = None
    if not isinstance(frame, dict) and isinstance(ctx, dict) and isinstance(ctx.get("khung"), dict):
        frame = ctx["khung"]
    if not isinstance(frame, dict):
        return result
    # The token split is the module-level _phrase_tokens (the M4 splitter,
    # lifted unchanged, plus the trailing-particle boundary of
    # KHOAN-KO-MA-LATIN-LOP-CHAN-SUA-V1): the question and the span go
    # through this same split.
    _toks = _phrase_tokens
    q_tokens = _toks(user_input)
    settled = set()
    def _add_frame_spans(fr):
        if not isinstance(fr, dict):
            return
        for item in fr.get("doi_tuong") or []:
            if isinstance(item, dict):
                settled.add(_toks(item.get("nguyen_van")))
            elif isinstance(item, str):
                settled.add(_toks(item))
        tg = fr.get("thoi_gian") if isinstance(fr.get("thoi_gian"), dict) else {}
        for k in ("nguyen_van", "gio_bat_dau_nguyen_van", "gio_ket_thuc_nguyen_van"):
            v = tg.get(k)
            if isinstance(v, str) and v.strip():
                settled.add(_toks(v))
    if isinstance(ctx, dict):
        _add_frame_spans(ctx.get("last_scope_frame"))
        _add_frame_spans(ctx.get("data_topic"))
        hist = ctx.get("history")
        if isinstance(hist, list):
            from . import turn_record as _tr
            for turn in hist:
                try:
                    rec = _tr.record_of(turn)
                except Exception:  # noqa: BLE001 - unreadable record -> skip it
                    continue
                if not isinstance(rec, dict):
                    continue
                _add_frame_spans(rec)
                per = rec.get("period") if isinstance(rec.get("period"), dict) else {}
                if isinstance(per.get("frame"), dict):
                    _add_frame_spans({"thoi_gian": per["frame"]})
        # KHOAN-CHON-MAY-V1 (A): the machines the pending ask-back listed are settled too.
        # A reply that only gives an order number ("2") or a short name cannot restate the
        # full code in its own words, so the LLM writes a listed code / name into the ticket;
        # that span must survive this drop. This only allow-lists spans the system itself
        # listed: a code outside the list is still dropped, and the service (giai_may) still
        # resolves the written machine against the catalogue — no reply is matched here.
        try:
            from . import turn_record as _tr_cand

            for _cand in _tr_cand.pending_machine_candidates(ctx.get("history")):
                for _field in (_cand.get("ma"), _cand.get("ten"), _cand.get("tram")):
                    if isinstance(_field, str) and _field.strip():
                        settled.add(_toks(_field))
        except Exception:  # noqa: BLE001 - unreadable candidates -> the drop runs as before
            pass
    settled.discard(())

    def _stated(span):
        toks = _toks(span)
        return bool(toks) and (_contains_tokens(q_tokens, toks) or toks in settled)

    out = dict(result)
    args = dict(out.get("args") or {})
    missing = [str(m) for m in (out.get("missing") or [])]
    new_frame = dict(frame)
    changed = False
    bad_machines = [p for p in _named_items(frame, "may") if not _stated(p)]
    if bad_machines:
        args.pop("equipment", None)
        if "may" not in missing:
            missing.append("may")
        for key in ("doi_tuong", "chua_hieu"):
            items = new_frame.get(key)
            if isinstance(items, list):
                new_frame[key] = [it for it in items
                                  if not (isinstance(it, dict)
                                          and str(it.get("nguyen_van") or "").strip() in bad_machines)]
        changed = True
    tg = frame.get("thoi_gian") if isinstance(frame.get("thoi_gian"), dict) else {}

    def _hour_span_in_stated_frame_text(span):
        """True when an hour mark is a substring of the frame's own time
        text and that text itself occurs in the question.

        Both checks use the normalized token forms (_toks): the frame text
        must occur as one contiguous token run in the question tokens, and
        the mark must occur inside the joined normalized frame text. The
        mark's first character must start the text or follow a character
        that is not a letter or digit, so a shorter mark is never rescued
        by a longer hour it sits inside ("8h" inside "18h"). A trailing
        particle ("8" plus the Korean hour particle, inside "8" plus the Korean hour
        and from particles) needs no boundary: the particle is part of the same glued token."""
        frame_text = tg.get("nguyen_van")
        if not isinstance(frame_text, str) or not frame_text.strip():
            return False
        frame_toks = _toks(frame_text)
        if not frame_toks or not _contains_tokens(q_tokens, frame_toks):
            return False
        span_text = " ".join(_toks(span))
        frame_joined = " ".join(frame_toks)
        if not span_text:
            return False
        start = 0
        while True:
            at = frame_joined.find(span_text, start)
            if at < 0:
                break
            if at == 0 or not frame_joined[at - 1].isalnum():
                return True
            start = at + 1
        # KHOAN-E637-1-SPAN-BUOI-V1: a span is hour mark + one day-part
        # word ("7h toi", "7 pm", "7 in the evening", "\uc624\ud6c4 7\uc2dc")
        # whose day-part the frame text shares with the other hour mark
        # ("tu 7h den 8h toi nay"): the mark itself is not a contiguous
        # run in the question, but its hour core and its day-part are both
        # in the stated frame text. Rescue it only when (i) the hour core
        # is a substring of the joined frame text with the same safe left
        # boundary as above ("8h" is not rescued by "18h"), (ii) the
        # span's day-part word is the LAST day-part word of the frame
        # text, and (iii) no other day-part word sits between that hour
        # core and that day-part. Day-part words come only from
        # the shared time config (kieu_thoi_gian._cau_hinh_gio, keys
        # hau_buoi / hau / truoc / buoi_sang / buoi_khac /
        # buoi_trua_12 / buoi_khong_doc); no list is typed
        # here. _stated is untouched, the raw question is never re-read.
        span_toks = _toks(span)
        if len(span_toks) < 2:
            return False
        try:
            from .kieu_thoi_gian import _cau_hinh_gio

            _cfg = _cau_hinh_gio()
        except Exception:  # noqa: BLE001 - no shared config -> no rescue
            return False
        _phrases = set()
        for _key in ("hau_buoi", "hau", "truoc"):
            _grp = _cfg.get(_key) or {}
            if isinstance(_grp, dict):
                for _vals in _grp.values():
                    for _v in _vals or []:
                        _pt = _toks(_v)
                        if _pt:
                            _phrases.add(_pt)
        for _key in ("buoi_sang", "buoi_khac", "buoi_trua_12", "buoi_khong_doc"):
            for _v in _cfg.get(_key) or []:
                _pt = _toks(_v)
                if _pt:
                    _phrases.add(_pt)
        if not _phrases:
            return False
        _phrases = sorted(_phrases, key=len, reverse=True)
        _occ = []  # (start token, end token, phrase) of day-parts in frame
        _i = 0
        while _i < len(frame_toks):
            _hit = None
            for _ph in _phrases:
                if tuple(frame_toks[_i:_i + len(_ph)]) == _ph:
                    _hit = _ph
                    break
            if _hit is not None:
                _occ.append((_i, _i + len(_hit), _hit))
                _i += len(_hit)
            else:
                _i += 1
        if not _occ:
            return False
        _last = _occ[-1]
        _last_ph = _last[2]
        if tuple(span_toks[-len(_last_ph):]) == _last_ph:
            _core = span_toks[:-len(_last_ph)]
            _mode = "after"  # day-part after the hour: "7h toi", "7 pm"
        elif tuple(span_toks[:len(_last_ph)]) == _last_ph:
            _core = span_toks[len(_last_ph):]
            _mode = "before"  # day-part before the hour: "\uc624\ud6c4 7\uc2dc"
        else:
            return False
        if not _core:
            return False
        _core_text = " ".join(_core)
        _offs = []
        _pos = 0
        for _tok in frame_toks:
            _offs.append(_pos)
            _pos += len(_tok) + 1
        _start = 0
        while True:
            _at = frame_joined.find(_core_text, _start)
            if _at < 0:
                return False
            if _at == 0 or not frame_joined[_at - 1].isalnum():
                _ci = max([_k for _k, _o in enumerate(_offs) if _o <= _at], default=0)
                _ce = _ci + len(_core)
                if _mode == "after":
                    if _ce <= _last[0] and not any(
                            _s >= _ce and _s < _last[0]
                            for _s, _e, _p in _occ):
                        return True
                elif _ci >= _last[1] and not any(
                        _s >= _last[1] and _s < _ci
                        for _s, _e, _p in _occ):
                    return True
            _start = _at + 1

    bad_times = []
    for _key, _span in (("nguyen_van", tg.get("nguyen_van")),
                        ("gio_bat_dau_nguyen_van", tg.get("gio_bat_dau_nguyen_van")),
                        ("gio_ket_thuc_nguyen_van", tg.get("gio_ket_thuc_nguyen_van"))):
        if not isinstance(_span, str) or not _span.strip():
            continue
        if _stated(_span):
            continue
        if _key != "nguyen_van" and _hour_span_in_stated_frame_text(_span):
            continue
        bad_times.append(_span)
    if bad_times:
        args.pop("from", None)
        args.pop("to", None)
        args.pop("time_window", None)
        out["time_result"] = {"hoi_lai": "khong_ro", "nguyen_van": bad_times[0], "phrase": bad_times[0]}
        new_frame.pop("thoi_gian", None)
        changed = True
    if not changed:
        return result
    out["args"] = args
    if missing:
        out["missing"] = missing
    elif "missing" in out:
        del out["missing"]
    out["khung"] = new_frame
    return out


def _rule_tool_params(plan: dict, user_input: str, ctx: dict) -> Optional[dict]:
    """Codes / time windows of dem_serial (scan count included) and hoi_sau, read by their rule
    parsers AFTER the LLM picked the tool; truy_vet reads only its ticket args (E138-R5B).
    None = not one of these tools.
    A parser that finds nothing keeps the LLM tool and asks for the missing code instead of switching tools."""
    tool = str(plan.get("tool") or "")
    if tool == "truy_vet":
        # E138-R5B (C5): the trace code comes from the ticket's own args
        # (ticket_adapter fills ma / chieu / ten from the ticket's object
        # and direction scope); the raw question is never re-read here.
        # No code on the ticket -> ask back for the code.
        args = dict(plan.get("args") or {})
        if str(args.get("ma") or "").strip():
            return dict(plan, args=args)
        return dict(plan, args=args, missing=["ma"])
    if tool == "dem_serial":
        # KHOAN-M1-39 V2 (A): the ticket must not lose its args (that
        # dropped the period and the shift gate answered ca_chua_tach).
        # _validate leaves the period in the ticket frame; only
        # reconcile turns it into args from/to + time_window, and
        # select() runs reconcile only on the non-rule path, so this
        # path runs the same reconciliation here, from the ticket frame
        # (khung_luot), so the plan carries the ticket's own window and
        # object.
        # GS E405 / E293 / 1B.5: the ticket decides the tool; no raw-text rule parser runs on this branch.
        # E296: a machine or time the ticket states but the question
        # never did is dropped by _drop_fabricated_ticket_spans.
        return _drop_fabricated_ticket_spans(
            reconcile_with_text(dict(plan, args=dict(plan.get("args") or {})), user_input, ctx),
            plan, user_input, ctx)
    if tool == "hoi_sau":
        # E312/E554 ticket-first: the LLM ticket decides this tool; the raw
        # question is never re-read here (hoi_sau_plan remains only as the
        # hoi_sau_service chi_so fallback, on that service's own path).
        return _llm_hoi_sau_plan(plan, user_input, ctx)
    return None

def _ticket_kinds_for_dimension(dimension: str) -> Tuple[str, ...]:
    """Ticket doi_tuong kinds whose ontology dimension is `dimension`.

    Kind names come from ontology khung.doi_tuong_loai (kind -> domain
    dimension), so a kind the config adds or renames is picked up here
    with no second list typed in code.
    """
    try:
        mapping = _ontology_khung().get("doi_tuong_loai")
    except Exception:  # noqa: BLE001 - no config -> no kinds
        mapping = None
    if not isinstance(mapping, dict):
        return ()
    return tuple(str(k).strip().lower() for k, v in mapping.items()
                 if isinstance(v, str) and v.strip().lower() == dimension)


def _ticket_items(frame: Any, kinds: Tuple[str, ...]) -> List[str]:
    """Verbatim phrases of the frame's doi_tuong items of the given kinds."""
    out = []
    for item in frame.get("doi_tuong") or [] if isinstance(frame, dict) else []:
        if isinstance(item, dict) and str(item.get("loai") or "").strip().lower() in kinds:
            phrase = item.get("nguyen_van")
            if isinstance(phrase, str) and phrase.strip():
                out.append(phrase.strip())
    return out


def _catalogue_code(phrase: str, factory: Any, filter_key: str) -> Optional[str]:
    """The name catalogue's code for a phrase under one filter key, else None."""
    try:
        from .ten_goi_map import tim_ten_goi
        code = (tim_ten_goi(phrase, factory or "").get("filters") or {}).get(filter_key)
    except Exception:  # noqa: BLE001 - no catalogue -> unresolved
        return None
    return str(code) if code else None


def _stated_code(phrase: str) -> Optional[str]:
    """The phrase itself as a code, when it is one bare code-shaped token
    (a single token carrying at least one digit); a name phrase is not a code."""
    if not _ma_ok(phrase) or len(phrase.split()) != 1:
        return None
    if not any(c.isdigit() for c in phrase):
        return None
    return phrase


def _hoi_sau_chi_so_from_frame(frame: Any) -> Optional[str]:
    """loi / dung from the frame's metric keys, via the tools.yaml metric
    lists of the loi and dung_may tools (the single metric source).
    Keys pointing at both or neither -> None."""
    if not isinstance(frame, dict):
        return None
    keys = [str(x).strip() for x in (frame.get("chi_so") or []) if isinstance(x, str) and x.strip()]
    if not keys:
        return None
    hits = set()
    for tool_name, value in (("loi", "loi"), ("dung_may", "dung")):
        tool = tool_by_name(tool_name) or {}
        metrics = {str(m).strip() for m in (tool.get("metrics") or []) if isinstance(m, str)}
        if any(k in metrics for k in keys):
            hits.add(value)
    return hits.pop() if len(hits) == 1 else None



def _hoi_sau_line_of_top_machine(frame: Any, top: Any, factory: Any) -> List[str]:
    """Line of the screen's top machine, when the frame names that machine.

    Ticket form of _line_cua_top: the machine code must be one of the
    frame's equipment phrases verbatim (no question-text search), the top
    must know its line, and the factories must not disagree.
    """
    if not isinstance(top, dict) or top.get("loai") != "equipment":
        return []
    ma, ln = str(top.get("ma") or "").strip(), str(top.get("line") or "").strip()
    if not (ma and _ma_ok(ma) and ln and _ma_ok(ln)):
        return []
    nm = str(top.get("nha_may") or "").strip().upper()
    if nm and factory and nm != str(factory).strip().upper():
        return []
    named = _ticket_items(frame, _ticket_kinds_for_dimension("equipment_id"))
    if not any(p.upper() == ma.upper() for p in named):
        return []
    return [ln.upper() if ln.isascii() else ln]


def _prev_turn_line_codes(ctx: Any) -> List[Any]:
    """Context line codes usable by hoi_sau: the previous turn's own filters.

    The context's line_codes are the latest data turn's filters (a data
    turn always rewrites them, even empty). They belong to the immediately
    previous turn only when that turn is a data turn; a non-data previous
    turn leaves older lines behind, and those are never inherited. With no
    history there is no previous turn to check, so the stored filters are
    used as before. A bare string is one line, never its characters (E713);
    that normalisation lives in context_manager._line_codes_list, the single
    source, and this helper delegates to it instead of keeping its own
    string branch.
    """
    if not isinstance(ctx, dict):
        return []
    history = ctx.get("history")
    if isinstance(history, list) and history:
        from . import turn_record as _tr
        rec = _tr.record_of(history[-1])
        if not (isinstance(rec, dict) and rec.get("question_type") == "data"):
            return []
    from .context_manager import _line_codes_list as _cm_line_codes

    return _cm_line_codes(ctx.get("line_codes"))


def _hoi_sau_own_lines(frame: Any, args: dict, ctx: dict) -> List[str]:
    """Lines the ticket itself resolves: the plan's line argument and the
    frame's line items (resolved by _named_lines through the catalogue,
    plus a bare stated code the catalogue cannot take), then the line of
    the top machine the frame names. Context lines are NOT included, so a
    caller can tell a ticket that names an unresolvable line or machine
    apart from a ticket that names no line at all (GS E669)."""
    lines = set(_named_lines(frame, args))
    factory = args.get("factory")
    for phrase in _ticket_items(frame, _ticket_kinds_for_dimension("line")):
        code = _catalogue_code(phrase, factory, "lineCode") or _stated_code(phrase)
        if code:
            lines.add(code.upper() if code.isascii() else code)
    if lines:
        return sorted(lines)
    return _hoi_sau_line_of_top_machine(frame, ctx.get("doi_tuong_top"), factory)


def _hoi_sau_lines_from_ticket(frame: Any, args: dict, ctx: dict) -> List[str]:
    """Lines for a hoi_sau plan, from the ticket and the context only.

    Order: the ticket's own lines (_hoi_sau_own_lines), then the previous
    turn's filtered lines only (E713: never an older turn's lines, never
    the characters of a bare string).
    """
    own = _hoi_sau_own_lines(frame, args, ctx)
    if own:
        return own
    return sorted({str(x).strip().upper() for x in _prev_turn_line_codes(ctx) if _ma_ok(str(x or ""))})


def _hoi_sau_model_from_ticket(frame: Any, factory: Any) -> List[str]:
    """Model codes named by the frame's model items, resolved through the
    name catalogue or taken as a bare stated code; name phrases the
    catalogue cannot resolve name no model here."""
    models = set()
    for phrase in _ticket_items(frame, _ticket_kinds_for_dimension("model")):
        code = _catalogue_code(phrase, factory, "modelCode") or _stated_code(phrase)
        if code:
            models.add(code.rstrip("."))
    return sorted(models)



def _llm_hoi_sau_plan(plan: dict, user_input: str, ctx: dict) -> dict:
    """hoi_sau plan built from the LLM ticket only (E312/E554 ticket-first).

    chi_so: the plan args, else the frame's metric keys, else the table on
    screen. Period (PR-S2 E39 / E458): the turn frame's thoi_gian via
    doi_moc, else the table on screen; the model's own from/to was already
    dropped in _validate. Factory: the plan args, else the context factory.
    Line and model: the frame's doi_tuong items (kinds read from ontology
    khung.doi_tuong_loai), resolved through the name catalogue. The raw
    question is never read, so one ticket yields one plan for any question
    text. Ask-back (GS E669): hoi_sau analyses one line, so a ticket that
    names a line or machine which does not resolve to a line of the plan's
    factory (an unresolved name, a machine of another factory, or a named
    machine that is not the screen's top machine) asks back with missing
    ['line'] (E201), offering the context's filtered lines as suggestions
    through line_options. A ticket that names NO line or machine is the
    only no-ask case, and only with a period: H64 (docs/kho-du-lieu-MES.md
    line 146) answers the whole factory split by line for a question with
    a period naming no line/model/machine. With no period and no factory
    settled either, the line is asked back; with the line settled but a stated time frame that
    yields no from/to, the period is asked back with missing ['period'].
    More than one resolved line asks back with missing ['line'] and
    line_options. (app.py also asks back when a hoi_sau plan reaches it
    with no line; that downstream guard is unchanged.)
    """
    ctx = ctx if isinstance(ctx, dict) else {}
    args = dict(plan.get("args") or {})
    frame = plan.get("khung") if isinstance(plan.get("khung"), dict) else None
    if frame is None:
        try:
            current = khung_luot()
        except Exception:  # noqa: BLE001 - no turn frame -> empty frame
            current = None
        frame = current if isinstance(current, dict) else {}
    if args.get("chi_so") not in ("loi", "dung"):
        args.pop("chi_so", None)
        chi_so = _hoi_sau_chi_so_from_frame(frame)
        if not chi_so:
            from . import turn_record as _tr
            for turn in reversed(ctx.get("history") or []):
                rec = _tr.record_of(turn)
                if isinstance(rec, dict) and rec.get("question_type") == "data":
                    chi_so = _REASON_TABLE_CHI_SO.get(str(rec.get("tool") or ""))
                    break
        if chi_so:
            args["chi_so"] = chi_so
    from .scope_filters import is_factory_code
    fac = str(args.get("factory") or "").strip().upper()
    if fac and is_factory_code(fac):
        args["factory"] = fac
    else:
        args.pop("factory", None)
        fac = str(ctx.get("factory_code") or "").strip().upper()
        if fac and is_factory_code(fac):
            args["factory"] = fac
        else:
            fac = ""
    args.pop("from", None)
    args.pop("to", None)
    _ky_llm = _khung_period(frame.get("thoi_gian"))
    if _ky_llm:
        args["from"], args["to"] = _ky_llm
    elif ctx.get("last_time_from") and ctx.get("last_time_to"):
        args["from"], args["to"] = str(ctx["last_time_from"])[:10], str(ctx["last_time_to"])[:10]
    out = {k: v for k, v in plan.items() if k != "missing"}
    out["args"] = args
    lines = _hoi_sau_lines_from_ticket(frame, args, ctx)
    own_lines = _hoi_sau_own_lines(frame, args, ctx)
    named_scope = bool(_ticket_items(frame, _ticket_kinds_for_dimension("line"))
                       or _ticket_items(frame, _ticket_kinds_for_dimension("equipment_id")))
    if named_scope and not own_lines:
        # GS E669: the ticket names a line or machine, but none of it
        # resolves to a line of the plan's factory -> ask back for the
        # line (E201); the context's filtered lines, when any, are the
        # suggestions (the existing line_options mechanism). H64 (docs/
        # kho-du-lieu-MES.md line 146) does not cover a named scope.
        out["missing"] = ["line"]
        if lines:
            out["line_options"] = lines[:20]
    elif len(lines) == 1:
        args["line"] = lines[0]
    elif lines:
        out["missing"] = ["line"]
        out["line_options"] = lines[:20]
    elif not (args.get("from") and args.get("to")) and not args.get("factory"):
        # GS E669: no line named, no period, and no factory settled on
        # the plan or the context either -> H64 (line 146) has no factory
        # to answer for, so ask back instead of answering an unbounded
        # scope. (With a factory settled, the no-period shape stays a
        # whole-factory plan: test_g2_kind_by_context R_llm_hoi_sau_* and
        # test_1b_ask_back_unclear D_hoi_sau_rule_path_no_line_no_ask.)
        out["missing"] = ["line"]
    if not out.get("missing") and args.get("line") and not (args.get("from") and args.get("to")):
        _tg_frame = frame.get("thoi_gian") if isinstance(frame, dict) else None
        if isinstance(_tg_frame, dict) and _tg_frame:
            # GS E669: the line is settled but the ticket's stated time
            # frame yields no period (kieu khong_co / no from-to) -> ask
            # back for the period.
            out["missing"] = ["period"]
    if not str(args.get("model") or "").strip():
        models = _hoi_sau_model_from_ticket(frame, args.get("factory"))
        if len(models) == 1:
            args["model"] = models[0]
    return out

# 1B-P1: an about_result plan whose own turn frame says feedback
# (loai_cau=gop_y) contradicts itself when it carries no request:
# feedback / emotion with no request is chat, not a question about
# the table on screen. A request is structural only, never read from
# the question text: a phep_tinh, a reply_in_language question, or a
# frame naming a metric, a dimension, or a user-stated time. A bare
# khong_ro / khong_co time frame is not a user-stated time.
def _feedback_only_about_result(plan, frame, user_input):
    if not isinstance(plan, dict) or plan.get("kind") != "about_result":
        return False
    if not isinstance(frame, dict):
        return False
    loai = frame.get("loai_cau") or frame.get("kind")
    if not isinstance(loai, str) or loai.strip().lower() != "gop_y":
        return False
    if plan.get("phep_tinh"):
        return False
    try:
        from .domain_registry import is_reply_in_language
        if is_reply_in_language(user_input):
            return False
    except Exception:
        pass
    if frame.get("chi_so") or frame.get("chieu"):
        return False
    tg = frame.get("thoi_gian")
    if isinstance(tg, dict) and tg:
        if tg.get("kieu") not in ("khong_ro", "khong_co") or len(tg) > 1:
            return False
    return True

async def select(user_input: str, saved_context: dict, locale: str = "vi",
                 luot: Optional[dict] = None) -> Optional[dict]:
    """Chon cong cu + tham so cho mot cau hoi. None = khong dung duoc.

    luot: ket qua goi_tool_select da co cho cau nay (B65-5 L2a) -> dung lai, khong goi LLM lan hai."""
    if not ENABLED:
        return None
    if not isinstance(luot, dict):
        # Cau di luat (khong qua goi_tool_select) khong duoc thay khung cua cau truoc trong cung context
        _khung_luot.set(None)
    ctx = saved_context if isinstance(saved_context, dict) else {}
    # B65-5 L2a: luot = ket qua goi_tool_select da goi truoc (L3a goi truoc 8 cong) -> KHONG goi LLM lan hai
    if isinstance(luot, dict):
        kq = luot
    else:
        # 1B.3: the only understanding call; the time frame comes from this same call
        _thoi_gian_luot.set(None)
        kq = await goi_tool_select(user_input, ctx, locale)
        kq = await _retry_when_limited(kq, user_input, ctx, locale)
    _select_failure.set(None)
    if isinstance(kq.get("plan_cache"), dict):
        _pc = kq["plan_cache"]
        if _pc.get("kind") == "about_result":
            # A cached plan returns before the validated frame is read below; its frame was
            # restored with it (goi_tool_select cache path), so note the display mode here too.
            _note_display_mode(kq.get("khung") if isinstance(kq.get("khung"), dict) else khung_luot())
        _note_prior_equipment(_pc, ctx)
        return _plan_with_frame(_pc, kq.get("khung") if isinstance(kq.get("khung"), dict) else khung_luot())
    obj = kq.get("obj")
    if not obj:
        _select_failure.set(_failure(kq.get("loi") or "json_hong"))
        return None
    obj = _normalize_llm_obj(obj)
    # 1B-G1 (ii): a calculation with no table on screen asks for the table,
    # before validation. A missing history (info None) never blocks.
    _obj_kind = str(obj.get("kind") or "").strip().lower() if isinstance(obj, dict) else ""
    if _obj_kind != "data":
        _spec0 = _spec_phep_tinh(obj.get("phep_tinh")) if isinstance(obj, dict) else None
        if _spec0 is not None:
            from .turn_record import has_table as _ht0, table_on_screen as _tos0
            _info0 = _tos0(ctx.get("history"))
            if _info0 is not None and not _ht0(_info0):
                return {"kind": "clarify", "missing": ["table"]}
    plan = _validate(_factory_from_frame(obj, kq.get("khung"), user_input), ctx,
                     kq.get("khung") if isinstance(kq.get("khung"), dict) else None, user_input)
    if not plan:
        _select_failure.set(_failure("invalid"))
        return None
    # B-3 (GS E521): record a ticket equipment code the saved top proves (ctx carries it).
    _note_prior_equipment(plan, ctx)
    # 1B-G2: about_result with no table on screen is chat, not a comment
    # on a stale table. The turn frame (loai_cau) is left untouched, so
    # the chat route still sees it. A missing history (info None)
    # never blocks: the old behaviour is kept.
    if plan.get("kind") == "about_result":
        from .turn_record import has_table as _ht_g2, table_on_screen as _tos_g2
        _info_g2 = _tos_g2(ctx.get("history"))
        _frame_g2 = kq.get("khung") if isinstance(kq.get("khung"), dict) else (khung_luot() or {})
        # A turn that itself asks for a display form (frame hien_thi.bieu_do)
        # is not a comment on a stale table: the app chart gate reads that
        # frame field for about_result and chat alike and answers the
        # no-table case itself, so downgrading here would only erase the
        # chart request the frame carries.
        _bd_g2 = ((_frame_g2.get("hien_thi") or {}).get("bieu_do")) if isinstance(_frame_g2, dict) else None
        # E51 (table A #7, owner-approved 07/11): a chart request with no
        # data before it has nothing to draw, so it asks back which data
        # to chart instead of rendering an empty chart. Prior data is
        # proven by either of two facts (S2 ruling, E45AF repair round 4):
        # the session's stored table -- the app reads it through
        # get_last_result (B102, one source for reading table content)
        # and passes the fact as ctx["has_last_result_table"] -- or a
        # table on screen in the history window, read through the same
        # _ht_g2 check the 1B-G2 branch above uses (deciding whether a
        # table is on screen is not reading its content). Context markers
        # (last_scope_frame / last_entity / last_tool / last_group_by /
        # last_time_from) are still not evidence: a session can carry all
        # of them with no table stored and no table on screen. With
        # neither fact, the model's own hoi_lai reading of the same
        # ticket (missing topic) stands.
        _has_prior_g2 = bool(ctx.get("has_last_result_table")) or _ht_g2(_info_g2)
        if _bd_g2 and not _has_prior_g2:
            logger.info("[Schema] chart request without prior data -> clarify topic")
            plan = {"kind": "clarify", "missing": ["topic"]}
        elif _info_g2 is not None and not _ht_g2(_info_g2) and not _bd_g2:
            logger.info("[Schema] about_result without a table on screen -> chat")
            plan = {"kind": "chat"}
        elif _info_g2 is not None and _feedback_only_about_result(plan, _frame_g2, user_input):
            logger.info("[Schema] about_result contradicts feedback frame -> chat")
            plan = {"kind": "chat"}
    # 1B-G2 (S2): "answer in English" with a table on screen re-presents that table -> about_result, not chat
    elif plan.get("kind") == "chat":
        from .domain_registry import is_reply_in_language
        from .turn_record import has_table as _ht_rl, table_on_screen as _tos_rl
        if is_reply_in_language(user_input):
            _info_rl = _tos_rl(ctx.get("history"))
            if _info_rl is not None and _ht_rl(_info_rl):
                logger.info("[Schema] reply in another language with a table on screen -> about_result")
                plan = {"kind": "about_result"}
    plan = _reason_about_table(plan, user_input, ctx)
    _frame = kq.get("khung") if isinstance(kq.get("khung"), dict) else (khung_luot() or {})
    # E138-R5C V2: the plan's frame carries this turn's stated intent. The
    # validated frame is rebuilt from the checked fields, so a y_dinh the
    # ticket stated would otherwise be lost here (and a stale one from an
    # earlier turn could leak in through khung_luot()): the source is the
    # answer's own khung, never a guess. When the frame is this turn's own
    # (kq["khung"]), the intent is set on it directly so the period
    # reconcile below still mirrors thoi_gian into the same object the
    # plan carries; a frame borrowed from an earlier turn is copied, never
    # mutated, and a stale intent on it is dropped.
    _yd = (obj.get("khung") or {}).get("y_dinh") if isinstance(obj.get("khung"), dict) else None
    if isinstance(_yd, str) and _yd.strip():
        if isinstance(kq.get("khung"), dict):
            _frame["y_dinh"] = _yd.strip()
        elif isinstance(_frame, dict):
            _frame = dict(_frame, y_dinh=_yd.strip())
        else:
            _frame = {"y_dinh": _yd.strip()}
    elif isinstance(_frame, dict) and "y_dinh" in _frame:
        _frame = {k: v for k, v in _frame.items() if k != "y_dinh"}
    # KHOAN-CHON-MAY-V1 (A): a dem_serial answer to a pending machine ask-back may name its
    # choice only as a listed code / name, which kiem_khung already dropped for not being
    # anchored in this turn's short reply — restore exactly such items (helper above). A bare
    # ordinal reply ("2") makes kiem_khung reject the whole frame, so the ticket carries no
    # time verdict at all (not even khong_co) and reconcile_with_text cannot inherit the asked
    # turn's period from a khong_co verdict: when the machine was restored, fill the missing
    # time frame from that same pending record (the frame reconcile would have inherited).
    # When the frame changed, the turn-frame variable follows it, so the rule parsers below
    # (_drop_fabricated_ticket_spans reads it) see the same restored frame the plan carries.
    if isinstance(plan, dict) and str(plan.get("kind") or "").strip().lower() == "data" \
            and str(plan.get("tool") or "").strip() == "dem_serial":
        _before = _frame
        _restored = _restore_pending_machine_choice(_frame, obj, ctx)
        if _restored is not _frame:
            _frame = _restored
            _tg = _frame.get("thoi_gian") if isinstance(_frame, dict) else None
            if not (isinstance(_tg, dict) and _tg.get("kieu") not in (None, "khong_co", "khong_ro")):
                try:
                    from . import turn_record as _tr_f
                    _fr = _tr_f.frame_from_pending(ctx.get("history"))
                except Exception:  # noqa: BLE001 - unreadable history -> no frame to fill
                    _fr = None
                if isinstance(_fr, dict) and _fr.get("kieu"):
                    _frame = dict(_frame, thoi_gian=dict(_fr))
        if _frame is not _before:
            _khung_luot.set(_frame)
    plan = _align_tool_with_frame_metrics(plan, _frame)
    if plan.get("kind") == "about_result":
        # Note the display mode HERE, before the early returns below (ambiguous ask,
        # vague-topic clarify, rule-parser plans): a display turn that exits through
        # any of them must still record its mode, or the turn record and the stored
        # scope frame lose it and the next data turn cannot inherit it.
        _note_display_mode(_frame)
    _amb = _ambiguous_ask(plan, _frame, user_input)
    if _amb is not None:
        return _amb
    if plan.get("kind") == "data":
        from .domain_registry import is_vague_follow_up
        if is_vague_follow_up(user_input):
            logger.info("[Schema] follow-up with a vague topic -> ask the topic")
            return {"kind": "clarify", "missing": ["topic"]}
    plan = _serial_named_again(plan, user_input, ctx)
    # 1B.5: the LLM chose the tool; rule parsers of these tools only extract their codes / windows
    rule_plan = _rule_tool_params(plan, user_input, ctx)
    if rule_plan is not None:
        # 1B-G1: a rule parser never deletes missing. missing is the union
        # of both lists, order kept, no duplicates, either side may be absent.
        _merged: List[str] = []
        for _m in ((plan.get("missing") or []) + (rule_plan.get("missing") or [])):
            _m = str(_m)
            if _m not in _merged:
                _merged.append(_m)
        rule_plan = dict(rule_plan)
        if _merged:
            rule_plan["missing"] = _merged
        elif "missing" in rule_plan:
            del rule_plan["missing"]
        logger.info("[Schema] %s params from the question: %s", rule_plan.get("tool"), rule_plan.get("missing") or "ok")
        # E201-5B: rule plans return before reconcile_with_text, which is
        # where the turn's time frame is noted for the turn record; note
        # it here when nobody did, so an ask-back rule turn's record
        # carries its period frame (frame_from_pending reads it).
        _tg_r = _frame.get("thoi_gian") if isinstance(_frame, dict) else None
        if isinstance(_tg_r, dict) and _tg_r.get("kieu") and not _tg_r.get("loi"):
            from . import turn_record as _trn
            _h_r = _trn._holder()
            if isinstance(_h_r, dict) and not _h_r.get("frame"):
                _trn.note_frame(_tg_r)
        # E201-5B: a rule plan answering an ask-back for a slot other than
        # the period keeps the asked turn's period. frame_from_pending is
        # the gate (it refuses a period / time-window ask-back, whose
        # answer must state its own period); the dates are the ones that
        # turn's record resolved. Rule plans return before
        # reconcile_with_text, so without this the asked question's
        # period was lost and asked again (deep-dive L2).
        if rule_plan.get("kind") == "data":
            _pa = rule_plan.get("args") if isinstance(rule_plan.get("args"), dict) else {}
            _ptr = rule_plan.get("time_result") if isinstance(rule_plan.get("time_result"), dict) else {}
            if not _pa.get("from") and not _pa.get("to") and not _pa.get("time_window") \
                    and not (_ptr.get("from") and _ptr.get("to")):
                from . import turn_record as _trp
                _hist_p = ctx.get("history")
                if _trp.frame_from_pending(_hist_p):
                    _rec_p = _trp.record_of(_hist_p[-1])
                    _per_p = _rec_p.get("period") if isinstance(_rec_p, dict) else None
                    if isinstance(_per_p, dict) and _per_p.get("from") and _per_p.get("to"):
                        rule_plan = dict(rule_plan)
                        _na = dict(_pa)
                        _na["from"], _na["to"] = str(_per_p["from"])[:10], str(_per_p["to"])[:10]
                        rule_plan["args"] = _na
                        logger.info("[Schema] rule plan keeps the asked turn period %s..%s", _na["from"], _na["to"])
        # KHOAN-NHOM-0811-V7: no ask-back gate in select() — the one gate
        # is app._needs_period_question (B69), reading time_result.hoi_lai.
        if rule_plan.get("kind") == "data":
            _rtr = rule_plan.get("time_result") if isinstance(rule_plan.get("time_result"), dict) else {}
            _ra = rule_plan.get("args") if isinstance(rule_plan.get("args"), dict) else {}
            _rtg = _frame.get("thoi_gian") if isinstance(_frame.get("thoi_gian"), dict) else {}
            # (E987) The turn frame may carry no period kind at all (a
            # frame dropped by _kiem_thoi_gian, e.g. a week frame with no
            # vi_tri): fall back to the ticket's own thoi_gian in obj,
            # taking only a real kind (not None / khong_co / khong_ro),
            # so the phrase still comes from the ticket, never the raw
            # question.
            if _rtg.get("kieu") in (None, "khong_co", "khong_ro"):
                _obj_khung = obj.get("khung") if isinstance(obj, dict) else {}
                _obj_tg = _obj_khung.get("thoi_gian") if isinstance(_obj_khung, dict) else {}
                if isinstance(_obj_tg, dict) and _obj_tg.get("kieu") not in (None, "khong_co", "khong_ro"):
                    _rtg = _obj_tg
            if (not _rtr.get("hoi_lai") and not _ra.get("from") and not _ra.get("to")
                    and bool(_rtg.get("kieu")) and _rtg.get("kieu") != "khong_co"
                    and not _ra.get("time_window") and not (_rtr.get("from") and _rtr.get("to"))):
                _m1 = dict(_rtr, hoi_lai="khong_ro")
                if not _m1.get("phrase") and _rtg.get("nguyen_van"):
                    _m1["phrase"] = _rtg["nguyen_van"]
                if not _m1.get("nguyen_van") and _rtg.get("nguyen_van"):
                    _m1["nguyen_van"] = _rtg["nguyen_van"]
                rule_plan = dict(rule_plan, time_result=_m1)
        _note_prior_equipment(rule_plan, ctx)
        return _plan_with_frame(rule_plan, _frame)
    # K4-E4: the checked turn frame is final here; a time window on it is
    # a period this ticket stated, so record that proof on the plan before
    # reconcile fills any missing period by inheritance.
    if isinstance(_frame, dict):
        _ftg = _frame.get("thoi_gian")
        _ff, _ft = _e4_period_from_window(_ftg)
        if (_ff and _ft) or (isinstance(_ftg, dict) and not _ftg.get("loi")
                             and _ftg.get("kieu") not in (None, "khong_co", "khong_ro")):
            plan["_scope_stated"] = {"period": True}
    plan = reconcile_with_text(plan, user_input, ctx)
    # KHOAN-NHOM-0811-V7: same single-gate rule as the rule-plan exit:
    # an unresolvable / stated-but-unresolved frame period only sets the
    # time_result.hoi_lai marker here; the app gate asks the question.
    if plan.get("kind") == "data":
        _tr2 = plan.get("time_result") if isinstance(plan.get("time_result"), dict) else {}
        _a2 = plan.get("args") if isinstance(plan.get("args"), dict) else {}
        _kh2 = plan.get("khung") if isinstance(plan.get("khung"), dict) else _frame
        _tg2 = _kh2.get("thoi_gian") if isinstance(_kh2.get("thoi_gian"), dict) else {}
        # (E987) Same obj fallback as the rule-plan marker above: a
        # dropped turn frame must not hide a real period kind the
        # ticket itself stated.
        if _tg2.get("kieu") in (None, "khong_co", "khong_ro"):
            _obj_khung2 = obj.get("khung") if isinstance(obj, dict) else {}
            _obj_tg2 = _obj_khung2.get("thoi_gian") if isinstance(_obj_khung2, dict) else {}
            if isinstance(_obj_tg2, dict) and _obj_tg2.get("kieu") not in (None, "khong_co", "khong_ro"):
                _tg2 = _obj_tg2
        if (not _tr2.get("hoi_lai") and not _a2.get("from") and not _a2.get("to")
                and bool(_tg2.get("kieu")) and _tg2.get("kieu") != "khong_co"
                and not _a2.get("time_window") and not (_tr2.get("from") and _tr2.get("to"))):
            _m2 = dict(_tr2, hoi_lai="khong_ro")
            if not _m2.get("phrase") and _tg2.get("nguyen_van"):
                _m2["phrase"] = _tg2["nguyen_van"]
            if not _m2.get("nguyen_van") and _tg2.get("nguyen_van"):
                _m2["nguyen_van"] = _tg2["nguyen_van"]
            plan = dict(plan, time_result=_m2)
    if plan.get("kind") == "about_result":
        _note_display_mode(_frame)
    _note_prior_equipment(plan, ctx)
    plan = _plan_with_frame(plan, _frame)

    logger.info("[Schema] %s -> %s %s", time_expressions.safe_log_text(user_input), plan.get("tool") or plan.get("kind"),
                plan.get("args") or "")
    try:
        from ..cache.redis_cache import cache as rc2

        if kq.get("cache_key") and plan.get("kind") != "clarify":
            await rc2.set(kq["cache_key"], plan, ttl=CACHE_TTL)
    except Exception:
        pass
    return plan

# ------------------------------------------------- B09d2h: order_by cho "top N"
# Chieu doc tren cau da bo dau (chi_ra_top._chuan). Chi tu chi DO LON: "kem/te/tot nhat", worst/best phu thuoc chi
# so cao la tot hay xau (ontology khong ghi) -> khong doan chieu. "it nhat 100" = "toi thieu", khong phai chieu.
# Tieng Viet hay chen danh tu giua: "it loi nhat", "nhieu loi nhat" -> cho toi da 2 tu o giua.
_TOP_TANG_RE = re.compile(
    r"\b(?:(?:thap|nho)(?:\s+\w+){0,2}\s+nhat|it(?:\s+\w+){1,2}\s+nhat|it\s+nhat(?!\s*\d)|lowest|least|"
    r"smallest|fewest|minimum|bottom|tang\s+dan|asc(?:ending)?)\b")
_TOP_GIAM_RE = re.compile(
    r"\b(?:(?<!bao\s)cao(?:\s+\w+){0,2}\s+nhat|(?:nhieu|lon)(?:\s+\w+){0,2}\s+nhat|highest|most|largest|biggest|"
    r"greatest|maximum|giam\s+dan|desc(?:ending)?)\b")
# "te" chi tinh khi lien "nhat": "thuc te thap nhat" khong phai "te nhat".
_TOP_MO_HO_RE = re.compile(
    r"\b(?:(?:kem|xau)(?:\s+\w+){0,2}\s+nhat|(?:te|tot|yeu|manh|cham)\s+nhat|worst|best|poorest)\b")
# Cau so sanh: "top 5 line san luong so voi ke hoach" -> sap theo plan_qty la sai y.
_TOP_SO_SANH_RE = re.compile(r"\b(?:so\s+voi|vs|versus|against|compared?)\b")
_TOI_THIEU_RE = re.compile(r"\b(?:it\s+nhat|toi\s+thieu|toi\s+da|at\s+least|at\s+most)\s*\d")
_SAP_DAN_RE = re.compile(r"(?:t[aă]ng|gi[aả]m)\s+d[aầ]n", re.IGNORECASE)
# Tu chi chieu DON LE (khong "nhat"/"-est"): "top 2 line san luong thap" = 2 dong thap nhat (tester1 07/10 bat
# truong hop nay roi ve desc -> tra nguoc chieu). Doc tren cau GIU DAU vi bo dau thi "thap" trung "thap" (thap,
# tháp), "it" trung tieng Anh "it", "nho" trung "nhớ"... Dang khong dau chi nhan tu khong co nghia khac de nham.
_TU_TANG_DON_RE = re.compile(
    r"(?<!\w)(?:thấp|nhỏ|ít|thap|nho|low|lower|small|smaller|few|fewer|less)(?!\w)")
_TU_GIAM_DON_RE = re.compile(
    r"(?<!\w)(?:cao|nhiều|lớn|nhieu|lon|high|higher|large|larger|big|bigger|more)(?!\w)")
# "bao cao" (khong dau) khong phai "cao".
_BAO_CAO_RE = re.compile(r"(?<!\w)bao\s+cao(?!\w)")
# Don le cung mo ho nhu dang "nhat": "top 3 line kem" — kem/tot theo chi so nao cao la tot, ontology khong ghi.
# Khong co "te" khong dau vi trung "thuc te".
_MO_HO_DON_RE = re.compile(
    r"(?<!\w)(?:kém|tốt|xấu|tệ|yếu|mạnh|chậm|kem|tot|xau|yeu|cham|worse|better|poor|good|bad|weak|strong)(?!\w)")
# "thap hon ke hoach", "more than 100": so sanh / dieu kien loc, khong phai chieu xep hang.
_HON_RE = re.compile(r"(?<!\w)(?:hơn|hon|than)(?!\w)")

def _chieu_top(user_input: Any) -> tuple:
    """(tang, giam, chan) cua cau xep hang. chan=True: co dau hieu khong chac (phu dinh, so sanh, mo ho, toi
    thieu, muc thay doi, chu khong phai Latin) -> nguoi goi khong duoc dat chieu theo tang/giam.
    Dung chung cho _top_order_by (duong schema) de doc chieu thong nhat."""
    import unicodedata

    from ..ai.chi_ra_top import _KHONG_RONG, _chuan
    from ..ai.phep_tinh import _PHU_DINH

    raw = str(user_input or "")
    s = _chuan(raw)
    if not s:
        return False, False, True
    # Cau giu dau: NFC (go to hop NFD van khop), bo ky tu rong, NBSP -> \s cua re da nhan.
    r = _KHONG_RONG.sub("", unicodedata.normalize("NFC", raw)).lower()
    r_ko_bao_cao = _BAO_CAO_RE.sub(" ", r)
    tang_ro, giam_ro = bool(_TOP_TANG_RE.search(s)), bool(_TOP_GIAM_RE.search(s))
    tang = tang_ro or bool(_TU_TANG_DON_RE.search(r_ko_bao_cao))
    giam = giam_ro or bool(_TU_GIAM_DON_RE.search(r_ko_bao_cao))
    # Tu don le co the nam trong ten rieng ("line LOW", model "HIGH") con "...nhat"/"-est" thi chac la chieu xep
    # hang (tester2 07/10) -> chi mot ben noi RO thi ben do thang. Hai ben cung cap (cung ro / cung don) van mo ho.
    if tang_ro != giam_ro:
        tang, giam = tang_ro, giam_ro
    # Sau _chuan chu Viet da thanh ASCII; con chu > U+024F la chu viet khac (Han, Trung, ...) -> khong doc duoc chieu.
    chan = any(c.isalpha() and ord(c) > 0x24F for c in s)
    # "co it nhat 100 loi" la dieu kien loc (toi thieu), khong phai chieu; loc do Sun chua lam -> khong doan.
    # GS E567(4): when this turn's ticket frame states its ranking (sap_xep) or its metrics
    # (chi_so), the frame decides the direction (the schema path reads it in _top_order_by /
    # nhan_dien_tu_phieu), so a negation word in the raw text no longer blocks the direction.
    # With no such frame the negation gate applies exactly as before.
    _tf = khung_luot()
    _has_frame = isinstance(_tf, dict) and (isinstance(_tf.get("sap_xep"), dict)
                                            or bool([m for m in (_tf.get("chi_so") or []) if str(m).strip()]))
    _phu_dinh = False if _has_frame else bool(_PHU_DINH.search(s))
    chan = chan or bool(_phu_dinh or _TOP_SO_SANH_RE.search(s) or _TOP_MO_HO_RE.search(s)
                        or _TOI_THIEU_RE.search(s) or _MO_HO_DON_RE.search(r) or _HON_RE.search(r))
    # "top 3 line giam nhieu nhat" hoi MUC THAY DOI, khong phai gia tri metric (B53b1 lo); "giam dan" la chieu sap.
    chan = chan or bool(_THAY_DOI_RE.search(_SAP_DAN_RE.sub(" ", raw)))
    return tang, giam, chan

def _top_order_by(plan: dict) -> Optional[Dict[str, str]]:
    """E138-R5B (C7/C8): order_by for a top-N plan, read ONLY from the
    ticket frame and the plan args — never from the raw question.
    Direction = khung.sap_xep.chieu (checked by hieu_cau._sap_xep against
    ontology.khung.sap_xep_tu: "top" alone = giam, an ambiguous word like
    "worst" is dropped). Metric = the frame's single chi_so when it names
    exactly one; otherwise the defect count for a defect plan (its only
    count metric). No checked direction or no single metric -> None
    (all rows kept, no invented order)."""
    frame = plan.get("khung") if isinstance(plan.get("khung"), dict) else (khung_luot() or {})
    sx = frame.get("sap_xep") if isinstance(frame, dict) else None
    chieu = sx.get("chieu") if isinstance(sx, dict) else None
    if chieu not in ("tang", "giam"):
        return None
    metrics = [str(m) for m in (frame.get("chi_so") or []) if isinstance(m, str) and m]
    metric = metrics[0] if len(set(metrics)) == 1 else None
    if metric is None:
        args = plan.get("args") or {}
        if args.get("chi_so") == "loi" or plan.get("entity") == "defect":
            metric = "defect_count"
    if metric is None:
        return None
    return {"field": metric, "direction": "asc" if chieu == "tang" else "desc"}

_EQUIPMENT_CODE_RE = re.compile(r"^[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*$")


def _equipment_code_value(value) -> Optional[str]:
    """The equipment value as a machine CODE, or None when it is a name phrase.

    A real equipment code is one token of letters/digits/hyphens carrying at
    least one letter and one digit (TMS-022-0001, STA0101). A name phrase has
    whitespace or non-code characters ("MAY PLASMA 1", "MÁY PLASMA 1",
    "machine plasma 1", Korean name phrases) and must never become the exact
    equipmentCode row filter: it would match no row and read as "no data".
    Name phrases stay in params["equipment"] / the frame objects for the
    machine resolver, exactly as before. When unsure, return None (no filter).
    """
    v = str(value or "").strip()
    if not v or any(ch.isspace() for ch in v) or not _EQUIPMENT_CODE_RE.match(v):
        return None
    if not any(ch.isalpha() for ch in v) or not any(ch.isdigit() for ch in v):
        return None
    return v.upper()


def _prior_equipment_code(plan, ctx=None, rows=None) -> Optional[str]:
    """The ticket's equipment code when the prior table / saved top proves it, else None.

    B-3 (GS E521): after 1B.5 the question is no longer rewritten, so a
    follow-up ("how many stops did that machine have?") carries the machine
    code only on the ticket. That code may become the equipmentCode row
    filter when it matches a code the session already showed: the saved
    top object (ctx["doi_tuong_top"], the same source hoi_sau_plan reads)
    or the equipment column of the prior table's rows (the same rows E4
    routes on; a caller may also pass them as ctx["prior_rows"]). A code
    in neither place stays unfiltered: the LLM may have invented it. The
    question text is never read here.
    """
    if not isinstance(plan, dict):
        return None
    args = plan.get("args") if isinstance(plan.get("args"), dict) else {}
    eq = _equipment_code_value(args.get("equipment"))
    if not eq:
        return None
    c = ctx if isinstance(ctx, dict) else {}
    top = c.get("doi_tuong_top")
    if isinstance(top, dict) and str(top.get("loai") or "") == "equipment" \
            and _equipment_code_value(top.get("ma")) == eq:
        return eq
    prior_rows = rows if isinstance(rows, (list, tuple)) else c.get("prior_rows")
    if isinstance(prior_rows, (list, tuple)):
        for row in prior_rows:
            if isinstance(row, dict) and (_equipment_code_value(row.get("equipment")) == eq
                                          or _equipment_code_value(row.get("equipmentCode")) == eq):
                return eq
    return None


def _note_prior_equipment(plan, ctx=None, rows=None, clear=True):
    """Record the proven prior-table equipment code on the plan itself.

    to_semantic_plan runs later, in the planner, without the selector's
    ctx (its production caller passes just the plan and the question),
    so the proof travels on the plan. With clear=False an existing
    record is kept when this call has no proof of its own (E4 sees the
    prior rows but not the selector's ctx)."""
    if not isinstance(plan, dict):
        return plan
    code = _prior_equipment_code(plan, ctx, rows)
    if code:
        plan["_equipment_prior_code"] = code
    elif clear:
        plan.pop("_equipment_prior_code", None)
    return plan


# ------------------------------------------------- doi sang ke hoach cua planner
def to_semantic_plan(plan: dict, user_input: str, ctx: dict = None) -> Dict[str, Any]:
    """Ghep thanh dung dinh dang ma DecisionEngine dang nhan (khong doi phia duoi).

    BAI 54 v4: khong chep auth (token nguoi hoi) vao plan nua: nguon duy nhat la khai bao auth_plan.nguoi_hoi."""
    args = plan.get("args") or {}
    params: Dict[str, Any] = {}
    if args.get("factory"):
        params["factoryCode"] = args["factory"]
    if args.get("from") and args.get("to"):
        params["time_range"] = {"from": args["from"], "to": args["to"]}
    if args.get("group_by"):
        params["group_by"] = list(args["group_by"])
    if isinstance(args.get("time_window"), dict):
        params["time_window"] = dict(args["time_window"])
    if args.get("line"):
        params["lineCode"] = args["line"]
    if args.get("model"):
        params["modelCode"] = args["model"]
    if args.get("process"):
        params["processCode"] = args["process"]
    if args.get("equipment"):
        params["equipment"] = args["equipment"]
        # B53e2: bo loc dong (apply_scope_filters) chi doc khoa equipmentCode -> "equipment" mot minh khong loc gi.
        # Chi khi ma co nguyen trong cau (nguoi dung go / app.py thay "may do"): ma LLM tu bia loc ra 0 dong.
        # KHOAN-PLASMA-MA: chi MA MAY that (token chu+so+gach, khong khoang trang) moi thanh equipmentCode;
        # cum ten ("MAY PLASMA 1" khi LLM bo dau) giu o params["equipment"] cho bo phan giai may, khong loc dong.
        _eq = _equipment_code_value(args["equipment"])
        # B-3 (GS E521): a code absent from the question still becomes the row filter when the
        # prior table / saved top proves it (the code recorded on the plan by select / E4, or a
        # ctx passed by the caller). A name phrase never qualifies (_equipment_code_value is None).
        if _eq and (re.search(r"(?<![\w\-])" + re.escape(_eq) + r"(?![\w\-])", str(user_input or ""), re.IGNORECASE)
                    or plan.get("_equipment_prior_code") == _eq
                    or _prior_equipment_code(plan, ctx) == _eq):
            params["equipmentCode"] = _eq
    if args.get("top"):
        params["limit"] = args["top"]
        try:
            ob = _top_order_by(plan)
        except Exception as e:  # noqa: BLE001 — khong chac thi khong sap; khong de cau hoi vo vi phan phu
            logger.info("[Schema] top: khong dat duoc order_by (%s: %s)", type(e).__name__, e)
            ob = None
        if ob:
            params["order_by"] = ob
    if args.get("chi_so") in HOI_SAU_CHI_SO:
        params["chiSo"] = args["chi_so"]
    # 1B: the metric keys the LLM read (khung.chi_so); DecisionEngine keeps them only when the catalog's default
    # template for the plan cannot provide them (e.g. defect_percent needs the production join).
    _kh = plan.get("khung") if isinstance(plan.get("khung"), dict) else (khung_luot() or {})
    _ht = _kh.get("hien_thi") if isinstance(_kh.get("hien_thi"), dict) else {}
    if not str(_ht.get("ten_ma") or "").strip():
        _kl = khung_luot() or {}
        _ht2 = _kl.get("hien_thi") if isinstance(_kl.get("hien_thi"), dict) else {}
        if str(_ht2.get("ten_ma") or "").strip():
            # The display mode is a conversation setting: it lives on the turn frame
            # (khung_luot) once set, while the plan's own frame is rebuilt per ticket
            # and usually carries no display block. Without this fallback the plan
            # frame shadows the setting and the executed plan loses it.
            _kh = dict(_kh, hien_thi=_ht2)
    _cs = [str(m) for m in (_kh.get("chi_so") or []) if isinstance(m, str) and m]
    # E312-XOA (GS E589(b)): a present frame that asked for no metric is a
    # verdict too, so the empty list still rides on the plan; DecisionEngine
    # must not invent a metric (the removed defect_percent default) for a
    # ticket that never asked for one. No frame at all (the non-ticket
    # path) keeps the old shape: no _frame_metrics key.
    if _cs or _kh:
        params["_frame_metrics"] = _cs
    # 1B-G6b: the frame scope and name/code display ride next to _frame_metrics.
    params.update(frame_scope_params(_kh, plan.get("tool") or plan.get("entity")))
    # B73: "chi tiet la loi gi" = hoi LOAI loi (chia symptom), khong phai liet ke tung dong: LLM hay dat detail vi
    # chu "chi tiet" -> group_by [] lam mat chieu symptom ma reconcile_with_text vua them (H1859.10). reconcile da
    # quyet chia symptom thi detail khong duoc xoa no.
    _detail = bool(args.get("detail"))
    if _detail and plan.get("entity") == "defect" and "symptom" in (params.get("group_by") or []):
        logger.info("[Schema] hoi LOAI loi -> bo detail, giu chieu %s", params.get("group_by"))
        _detail = False
    if _detail:
        params["_list_detail"] = True
        params["group_by"] = []
    out = {
        "intent": "query" if _detail else "statistic",
        "entity": plan.get("entity"),
        "raw_query": user_input,
        "params": params,
        "entity_locked": True,
        "_from_schema": True,
    }
    return out

# HAM-CHET V1 (GS E516): ep_doi_chieu, _ep_doi_chieu, _plan_chieu_moi, ep_khoi_chat and
# _ep_khoi_chat were removed here, together with their _EP_CHIEU_* / _E5_* helpers.
# They had no production caller: E4/E5 route by ticket via route_plan_by_prior_table /
# route_chat_by_ticket. Only tests called them directly.

# ---------------------------------------------------------------------------
# B65-4d luot 4: cau hoi can cong cu CHUA CO (luat chung tang 4/6, chu SP 15/10/2026, H1860)
# ---------------------------------------------------------------------------
def khoa_cong_cu_da_co() -> set:
    """Moi khoa (chieu group_by + muc ho_tro) ma it nhat mot cong cu dang bat lam duoc. Doc tu tools() nen
    tra_kho tat thi khoa cua no cung khong tinh."""
    out = set()
    for t in tools():
        for k in list(t.get("group_by") or []) + list(t.get("ho_tro") or []):
            out.add(str(k))
    return out

# GS E405: tra_loi_chua_co_cong_cu was deleted here; no production caller.
