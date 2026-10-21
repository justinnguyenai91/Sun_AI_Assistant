# -*- coding: utf-8 -*-
"""Tro giup test dung chung cho dong KHUNG cua B98+B101 (khung_tra_loi.lap).

Moi cau co du lieu mo dau bang dong khung do ma gan (chi so · nha may · ky). Test so voi ban TRUOC B98 (vd B93 so
voi 02cfdfa) thi bo doan khung dau roi so phan con lai y het; dong thoi kiem dong khung co mat (co_khung).
"""


def _tach(s):
    dau, _, sau = s.partition("\n\n")
    la_khung = " · " in dau and "\n" not in dau and not dau.startswith(("ℹ️", "⚠️", "Bộ lọc", "Filters"))
    return la_khung, dau, sau


def bo_khung(s):
    """Bo dong khung dau (mot dong, co " · "); khong co khung thi tra nguyen chuoi."""
    if not isinstance(s, str):
        return s
    la_khung, _, sau = _tach(s)
    return sau if la_khung else s


def co_khung(s):
    """True neu chuoi mo dau bang dong khung."""
    return isinstance(s, str) and _tach(s)[0]
