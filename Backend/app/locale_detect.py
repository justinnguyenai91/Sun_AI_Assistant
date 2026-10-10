"""Chon ngon ngu tra loi theo CAU HOI (vi / en / ko).

Tach khoi app.py de kiem thu khong can cai du thu vien web.
Kiem thu: python tests/test_locale.py
"""
import re

_VI_MARK_RE = re.compile(
    r"[àáạảãâầấậẩẫăằắặẳẵ"
    r"èéẹẻẽêềếệểễìíịỉĩ"
    r"òóọỏõôồốộổỗơờớợởỡ"
    r"ùúụủũưừứựửữỳýỵỷỹđ]",
    re.IGNORECASE,
)
_HANGUL_RE = re.compile(r"[가-힣]")
# Khong dua cac tu trung voi tieng Viet khong dau ("top", "do", "can", "line").
_EN_FUNCTION_WORDS = {"the", "is", "are", "what", "which", "how", "show", "me", "by", "in", "of", "for",
                      "and", "list", "give", "last", "this", "today", "yesterday", "why", "many",
                      "much", "per", "each", "running", "month", "week", "year", "please", "was", "were"}


_LOCALE_HOP_LE = ("vi", "en", "ko")


def effective_locale(text: str, client_locale: str, locale_truoc: str | None = None) -> str:
    """Tra loi theo NGON NGU CAU HOI, khong theo ngon ngu giao dien.

    Giao dien tieng Viet ma go tieng Anh / tieng Han -> tra loi tieng Anh / Han.
    Cau ngan khong ro ngon ngu ('Hi', 'asd', 'TMS line 2') giu locale giao dien,
    rieng giao dien en thi ha ve vi nhu truoc (frontend doan theo tung tin).
    B53e4 (H08.4): cau mo ho giua hoi thoai ("why?", "ok?") giu ngon ngu luot truoc (locale_truoc) — dang noi
    tieng Anh ma "why?" bi ha ve vi la doi giong giua chung. Khong co / la -> nhu cu.
    """
    loc = str(client_locale or "vi").lower()
    t = str(text or "").strip()
    if _HANGUL_RE.search(t):
        return "ko"
    if _VI_MARK_RE.search(t):
        return "vi"
    words = [w.lower() for w in re.findall(r"[A-Za-z]+", t)]
    if len(words) >= 3 and sum(w in _EN_FUNCTION_WORDS for w in words) >= 2:
        return "en"
    lt = str(locale_truoc or "").strip().lower()
    if lt in _LOCALE_HOP_LE:
        return lt
    if loc.startswith("en"):
        return "vi"
    return client_locale or "vi"
