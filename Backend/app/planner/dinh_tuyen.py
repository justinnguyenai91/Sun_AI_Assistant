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

# Thu tu uu tien: R0 chay truoc LLM (trong tool_selector.select / app.py), E1 ngay sau
# select, E2 trong select, E3 trong dinh_tuyen. Ngoai cac muc nay, quyet dinh cua bo chon la cuoi cung.
BANG_UU_TIEN = (
    {
        "ma": "R0",
        "ten": "luat chay truoc LLM",
        "o_dau": "tool_selector.select: truy_vet_plan, hoi_sau_plan, _ABOUT_RESULT_RE; app.py: is_freshness_question",
        "ly_do": "cau co dau hieu cung (ma nhan/lo, 'vi sao loi line X', 'tinh giup', hoi do moi du lieu) "
                 "-> tra loi dung ma khong ton luot LLM; LLM tung xep nham cac cau nay",
        "viec_goc": "B10b-2c (truy vet), B11b2 (hoi sau), G2/B53b2 (about_result), B58 (do moi); B58v (cau xa giao "
                    "bi thay oan / nhan dien do moi lot) thuoc R0 is_freshness_question, sua regex o B65-5",
    },
    {
        "ma": "E1",
        "ten": "ep_doi_chieu",
        "o_dau": "tool_selector.ep_doi_chieu, goi ngay sau select",
        "ly_do": "'theo model thi sao?' bi LLM xep about_result / chat -> phai truy van theo chieu moi "
                 "(bang cu khong co chieu do)",
        "viec_goc": "B53e3 (H07.4)",
    },
    {
        "ma": "E2",
        "ten": "_names_data ha about_result",
        "o_dau": "tool_selector.select, sau _validate",
        "ly_do": "'Liet ke PO dang chay hom qua' bi xep about_result -> tra bang cu sai. B65-4 thu hep: chi ha "
                 "khi cau neu thuc the khac last_entity hoac moc thoi gian (khac 'now') khac ky ngu canh",
        "viec_goc": "G2 (PO hom qua); thu hep B65-4 (loi 13/10)",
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
        "ten": "bang cu co du khong",
        "o_dau": "tool_selector.chinh_theo_bang_cu, goi ngay sau ep_doi_chieu (app.py doc cot bang cu)",
        "ly_do": "about_result chi khi chieu / chi so / nha may / ky duoc hoi CO trong bang vua xem; thieu -> "
                 "luong cu truy van lai (khong cho rewriter keo ve bang cu). Data + 'bang vua roi' ma bang du "
                 "-> about_result. Cau tach chieu kem chi so ('ty le dat tung line') = xin bang moi -> truy van",
        "viec_goc": "B65-4c (eval a2bc113: H11.2, H07.2, H08.2, DTH4.4, DTH2.3)",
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
    Khoa them: "nguon" (tu du_phong, giu intent.source cu), "gop_y" (about_result tu cau khong hoi so).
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
    out["gop_y"] = out.get("tuyen") == "about_result" and not hoi_so(cau)
    return out
