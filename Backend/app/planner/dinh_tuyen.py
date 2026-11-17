"""Dinh tuyen mot cau hoi: data / about_result / chat (B65-4).

Vi sao co file nay: truoc day bo chon cong cu (LLM) da phan loai xong nhung ba cong
regex o app.py van chay sau va DE len quyet dinh do. Loi 13/10: "Sao bạn lại phán
định KPI khi đang diễn ra sản xuất ?" — bo chon noi chat / about_result, regex thay
tu "sản xuất" roi truy van MES lai, tra mot bang moi thay vi tra loi gop y.

Quy tac: bo chon da quyet (kind hop le) thi KHONG regex nao duoc de. Ngoai le duy
nhat nam trong BANG_UU_TIEN (chay ben trong / ngay sau bo chon, truoc ham nay).
Bo chon tra None (Groq ban, JSON hong, kind la) -> goi `du_phong` = cac cong regex
cu, giu nguyen hanh vi truoc B65-4.

Ham thuan: khong I/O, khong goi LLM, khong nem loi.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Callable, Dict, Optional

TUYEN = ("data", "about_result", "chat")

# Priority order: R0 runs before the LLM (in tool_selector.select / app.py), E2 inside
# select, E4/E5 by ticket right after select (route_plan_by_prior_table /
# route_chat_by_ticket), E3 in dinh_tuyen. Outside these rows, the selector's
# decision is final. HAM-CHET V1 (GS E516): the old E1 row (ep_doi_chieu) was
# removed; it pointed at a function with no production caller.
BANG_UU_TIEN = (
    {
        "ma": "R0",
        "ten": "luat chay truoc LLM",
        "o_dau": "tool_selector.select: hoi_sau_plan, _ABOUT_RESULT_RE; app.py: is_freshness_question",
        "ly_do": "cau co dau hieu cung (ma nhan/lo, 'vi sao loi line X', 'tinh giup', hoi do moi du lieu) "
                 "-> tra loi dung ma khong ton luot LLM; LLM tung xep nham cac cau nay",
        "viec_goc": "B10b-2c (truy vet), B11b2 (hoi sau), G2/B53b2 (about_result), B58 (do moi); B58v (cau xa giao "
                    "bi thay oan / nhan dien do moi lot) thuoc R0 is_freshness_question, sua regex o B65-5",
    },
    {
        "ma": "E2",
        "ten": "about_result only with a table on screen",
        "o_dau": "tool_selector.select, after _validate (1B-G2)",
        "ly_do": "about_result with no table on screen is chat, not a comment on a result; "
                 "a ticket naming a different factory / period / metric / dimension than the "
                 "table is routed by E4/E5 below, by ticket fields only",
        "viec_goc": "G2 / 1B-G2. HAM-CHET V1 (GS E516): the former _names_data demotion "
                    "named here was already removed and has no production caller; the same "
                    "fallback law stays in app._dinh_tuyen_du_phong (question_about_result -> "
                    "data_query when the prior table is insufficient, B65-4d note, unchanged)",
    },
    {
        "ma": "E3",
        "ten": "chu de chi kho (luot quet)",
        "o_dau": "dinh_tuyen: chon=chat + ngu_canh['chu_de_chi_kho'] (domain_registry.chu_de_chi_kho, app.py tinh)",
        "ly_do": "khong cong cu API nao co luot quet -> bo chon tra chat la DU KIEN; khoi B10s2b2g phia sau "
                 "(tra_kho / cau co dinh / hoi ky) can nhan cau nay -> giu duong cu (du phong), khong tra chat. "
                 "Luot 2: cong tu khoa chay cho E3; cau co ky ro rang (T15) -> data du khong co tu khoa du lieu",
        "viec_goc": "B10s2b2g (T05/T06)",
    },
    {
        "ma": "E4",
        "ten": "route_plan_by_prior_table",
        "o_dau": "tool_selector.route_plan_by_prior_table, called right after select (app.py passes the prior table columns / rows)",
        "ly_do": "about_result only when the ticket's factory / period / metrics / dimensions are all "
                 "answered by the table just viewed; a difference the ticket proves -> re-query "
                 "(the rewriter never pulls the turn back to the prior table). Data + a ticket that "
                 "only repeats the prior table -> about_result. The question text is never read here. "
                 "A ticket splitting by a dimension plus a metric asks for a new table -> re-query",
        "viec_goc": "B65-4c/4d/4e by question text (eval a2bc113: H11.2, H07.2, H08.2, DTH4.4, DTH2.3; "
                    "H03.2 period delta); E4 by ticket (GS E509/E510). HAM-CHET V1 (GS E516): the "
                    "text-based chinh_theo_bang_cu / _plan_chieu_moi named here before were removed, "
                    "no production caller",
    },
    {
        "ma": "E5",
        "ten": "route_chat_by_ticket",
        "o_dau": "tool_selector.route_chat_by_ticket, called right after E4 (app.py, only when kind==chat); "
                 "a demotion lends tool_plan as None for the dinh_tuyen call only (restored right after), "
                 "never tool_plan=None into the busy branch",
        "ly_do": "the selector said chat, the session HAS a table, but the ticket names a different factory, "
                 "a different period, or (only when khung.tham_chieu_cau_truoc is True) a metric / dimension "
                 "the table does not hold -> the keyword backup runs instead of chat. A ticket that repeats "
                 "the table / a greeting stays chat",
        "viec_goc": "B65-4d (H1859: 'the con TMS ?' read as Transportation Management System); E5 by ticket "
                     "(GS E509/E510)",
    },
)

# Cau hoi SO tren bang cu ("bao nhieu", "ty trong", "line nao nhat"). Khong khop = phan ung /
# gop y / phan bien -> ghi log [GopY] (H44 phuong an tam b). Chi de ghi log, khong doi tuyen.
_HOI_SO_RE = re.compile(
    r"\b(bao\s*nhieu|may\s+(?:line|may|ca|dong|lan|phan|%)|ty\s*(?:le|trong)|phan\s*tram|tinh\b|tong\b|"
    r"trung\s*binh|nhat\b|chiem|so\s*sanh|chenh|how\s+(?:many|much)|percent|ratio|share|total|average|"
    r"sum\b|highest|lowest|most|least)|%|\d")


def _bo_dau(s: str) -> str:
    try:
        s = unicodedata.normalize("NFD", s)
        s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    except Exception:  # noqa: BLE001 — chuoi hong (surrogate) -> dung nguyen ban
        pass
    return s.replace("đ", "d").replace("Đ", "D").lower()


def hoi_so(cau: Any) -> bool:
    """Cau co hoi mot con so / phep tinh tren bang khong? Khong chac -> True (khong ghi gop y)."""
    try:
        t = _bo_dau(str(cau or ""))
    except Exception:  # noqa: BLE001
        return True
    if not t.strip():
        return True
    return bool(_HOI_SO_RE.search(t))


# B65-4d: cau HOI THONG TIN tren bang ("chi tiet la loi gi?", "line nao", "what/which", "liet ke") khong phai gop y /
# phan bien. Truoc day chi loai cau hoi so -> tin 1864 bi ghi gop_y. Chi doi nhan log, khong doi tuyen.
_HOI_THONG_TIN_RE = re.compile(r"\b(?:gi|nao|what|which|liet\s*ke|chi\s*tiet|list)\b")


def hoi_thong_tin(cau: Any, chieu: Any = None) -> bool:
    """Cau hoi xin thong tin (tu hoi gi / nao / what / which / liet ke / chi tiet, hoac cau neu mot chieu ontology)?
    chieu: ket qua parse_group_by do noi goi tinh (ham nay thuan, khong doc ontology). Khong doc duoc -> False."""
    try:
        if isinstance(chieu, (list, tuple)) and chieu:
            return True
        t = _bo_dau(str(cau or ""))
        return bool(t.strip()) and bool(_HOI_THONG_TIN_RE.search(t))
    except Exception:  # noqa: BLE001
        return False


def _kind(chon: Any) -> Optional[str]:
    if not isinstance(chon, dict):
        return None
    k = chon.get("kind")
    if not isinstance(k, str):
        return None
    k = k.strip().lower()
    # kind la (LLM bia, cache cu) = coi nhu bo chon khong quyet -> du phong nhu cu
    return k if k in TUYEN else None


def dinh_tuyen(cau: Any, chon: Any, ngu_canh: Any = None,
               du_phong: Optional[Callable[[Any, Any], Any]] = None) -> Dict[str, Any]:
    """Tra {"tuyen": "data"|"about_result"|"chat"|None, "ly_do": str, ...}.

    - chon co kind hop le -> tuyen = kind, khong goi du_phong (regex khong duoc de).
    - chon None / kind la / E3 (chat + ngu_canh["chu_de_chi_kho"] is True) -> du_phong(cau, ngu_canh)
      (cac cong regex cu).
      du_phong thieu / loi / tra rac -> tuyen None: noi goi giu duong mac dinh cu (planner).
    Khoa them: "nguon" (tu du_phong, giu intent.source cu), "gop_y" (ngu_canh["loai_cau"] == "gop_y":
    the single source for the label, on every route. The question text
    is never read for this label; a missing frame labels nothing.
    """
    k = _kind(chon)
    if k == "chat" and isinstance(ngu_canh, dict) and ngu_canh.get("chu_de_chi_kho") is True:
        k = None  # E3: chat vi khong co cong cu API, du lieu chi o kho -> duong cu
    if k:
        out: Dict[str, Any] = {"tuyen": k, "ly_do": "bo_chon:" + k}
    elif not callable(du_phong):
        out = {"tuyen": None, "ly_do": "khong_co_du_phong"}
    else:
        try:
            kq = du_phong(cau, ngu_canh)
        except Exception as e:  # noqa: BLE001 — regex du phong hong thi giu duong mac dinh, khong 500
            kq = {"tuyen": None, "ly_do": "du_phong_loi:" + type(e).__name__}
        if not isinstance(kq, dict) or kq.get("tuyen") not in TUYEN + (None,):
            kq = {"tuyen": None, "ly_do": "du_phong_tra_la"}
        out = dict(kq)
        out["ly_do"] = "du_phong:" + str(kq.get("ly_do") or "")
    _loai_cau = ngu_canh.get("loai_cau") if isinstance(ngu_canh, dict) else None
    out["gop_y"] = _loai_cau == "gop_y"
    return out
