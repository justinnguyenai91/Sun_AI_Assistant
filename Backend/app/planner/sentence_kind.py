"""One sentence-kind field (loai_cau) for the tool-selection turn (PR-SCHEMA).

Single source for the mapping from the one LLM-written sentence kind to the
old routing triple (plan kind, frame loai_cau, chu_the). tool_selector derives
kind / loai_cau / chu_the from this table; hieu_cau._kiem_khung reads the new
top-level loai_cau through it. Enum values are Vietnamese without diacritics.
"""
from typing import Dict, Optional, Tuple

# value -> (plan kind, old frame loai_cau, chu_the). The old frame loai_cau is
# None for hoi_lai: clarify never had a frame kind, and clarify plans carry
# no frame, so _kiem_khung returns None for it.
SENTENCE_KIND_MAP: Dict[str, Tuple[str, Optional[str], str]] = {
    "du_lieu": ("data", "data", "san_xuat"),
    "ve_ket_qua": ("about_result", "about_result", "san_xuat"),
    "huong_dan": ("chat", "chat", "cach_dung"),
    "chao_hoi": ("chat", "chat", "xa_giao"),
    "gop_y": ("chat", "gop_y", "san_xuat"),
    "khai_niem": ("chat", "chat", "he_thong"),
    "hoi_lai": ("clarify", None, "khong_ro"),
    "khai_bao": ("chat", "khai_bao", "khong_ro"),
    "lenh_nguong": ("data", "lenh_nguong", "san_xuat"),
    "ngoai_pham_vi": ("chat", "chat", "khong_ro"),
    "do_moi_du_lieu": ("chat", "do_moi_du_lieu", "san_xuat"),
}

SENTENCE_KINDS = tuple(SENTENCE_KIND_MAP)


def resolve_sentence_kind(value: object) -> Optional[Tuple[str, Optional[str], str]]:
    """Mapping triple for a loai_cau value, or None for an unknown value.

    Case and surrounding-space tolerant, like the kind checks in _kiem."""
    if not isinstance(value, str):
        return None
    return SENTENCE_KIND_MAP.get(value.strip().lower())
