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


# ---------------------------------------------------------------- B106 (HOA-e470fff): khoi text do bao_dam_khoi_text them
# Yeu cau moi lam bang chung: docs/huong-dan-FE-tich-hop-Sun.md quy tac 6 (dong 121, 292): "message cua notice luon co
# trong khoi text ma text_ref tro toi" + BACKLOG B106 (P0, "doc rieng khoi text la du y"). Hai bo so voi ban TRUOC B106
# (vd B93 so voi 02cfdfa) chi duoc bo DUNG phan B106 them: khoi text co `id` ma mot khoi khac (notice / clarify) tro toi
# bang `text_ref`, va khoa `text_ref` tren khoi tro toi. Khong bo truong nao khac -> doi ma / cau / level cua notice,
# them khoi la, deu van lech.
def bo_khoi_text_b106(payload):
    """-> (payload sao chep da bo phan B106 them, [(khoi_text, khoi_tro_toi)...])."""
    import copy
    d = copy.deepcopy(payload)
    da_bo = []
    if not isinstance(d, dict) or not isinstance(d.get("blocks"), list):
        return d, da_bo
    bl = d["blocks"]
    tro = {b.get("text_ref"): b for b in bl if isinstance(b, dict) and b.get("type") != "text"
           and b.get("text_ref") is not None}
    moi = []
    for b in bl:
        if isinstance(b, dict) and b.get("type") == "text" and b.get("id") is not None and b.get("id") in tro:
            da_bo.append((b, tro[b["id"]]))
            continue
        moi.append(b)
    for b in moi:
        if isinstance(b, dict) and b.get("type") != "text":
            b.pop("text_ref", None)
    d["blocks"] = moi
    return d, da_bo


def loi_khoi_text_b106(raw, can_co=True):
    """Danh sach loi cua phan B106 them trong body JSON `raw`: moi khoi tro (text_ref) phai tro toi khoi text DUNG TRUOC
    no, chu = message (notice) / question (clarify); can_co=True: phai co >= 1 cap neu body co notice."""
    import json
    try:
        d = json.loads(raw)
    except Exception:  # noqa: BLE001
        return ["body khong phai JSON"]
    bl = d.get("blocks") if isinstance(d, dict) else None
    if not isinstance(bl, list):
        return ["khong co blocks"]
    loi = []
    cap = 0
    for i, b in enumerate(bl):
        if not isinstance(b, dict) or b.get("text_ref") is None:
            continue
        j = next((k for k, x in enumerate(bl) if isinstance(x, dict) and x.get("type") == "text"
                  and x.get("id") == b["text_ref"]), None)
        chu = b.get("message") if b.get("type") == "notice" else b.get("question")
        if j is None or j >= i:
            loi.append("text_ref %r khong tro toi khoi text dung truoc" % b["text_ref"])
        elif str(bl[j].get("content") or "").strip() != str(chu or "").strip():
            loi.append("chu khoi text != %s" % ("message" if b.get("type") == "notice" else "question"))
        else:
            cap += 1
    if can_co and any(isinstance(b, dict) and b.get("type") == "notice" for b in bl) and cap < 1:
        loi.append("notice khong co khoi text (text_ref)")
    return loi


# ---------------------------------------------------------------- BAI 56 v5: nhan cot / nhan link theo ngon ngu
# Ban truoc v5: cot khong co trong bang nhan cu hien khoa tho ('fulfillment_pct'), ko dung nhan en, link ban en/ko chu
# Viet. Nay nhan tu columns.NHAN + khung_tra_loi. Bo so voi ban truoc v5 chi bo DUNG truong `label` cua cot (`columns`)
# va cua link (`items`); khoa, kieu, hang, so van phai y het. Nhan kiem rieng bang loi_nhan_v5.
def bo_nhan_v5(d):
    """Bo `label` cua columns[*] / items[*] trong moi khoi (sua tai cho, tra lai d)."""
    for b in (d.get("blocks") or []) if isinstance(d, dict) else []:
        for x in ((b.get("columns") or []) + (b.get("items") or [])) if isinstance(b, dict) else []:
            if isinstance(x, dict):
                x.pop("label", None)
    # B109: planner_result.column_labels cung la nhan (kiem rieng o loi_nhan_v5), khong thuoc phan so "y het"
    pr = d.get("planner_result") if isinstance(d, dict) else None
    if isinstance(pr, dict):
        pr.pop("column_labels", None)
    return d


def loi_nhan_v5(raw, loc):
    """Loi nhan trong body `raw`: cot co khoa trong columns.NHAN phai co nhan = columns.nhan(khoa, loc); link ban en/ko
    khong chu Viet."""
    import json
    import os
    import re
    import sys
    be = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if be not in sys.path:
        sys.path.insert(0, be)
    from app import columns
    try:
        d = json.loads(raw)
    except Exception:  # noqa: BLE001
        return ["body khong phai JSON"]
    dau_vi = re.compile("[ăâđêôơưàáạảãầấậẩẫằắặẳẵèéẹẻẽềếệểễìíịỉĩòóọỏõồốộổỗờớợởỡùúụủũừứựửữỳýỵỷỹ]", re.I)
    loi = []
    for b in (d.get("blocks") or []) if isinstance(d, dict) else []:
        if not isinstance(b, dict):
            continue
        for c in b.get("columns") or []:
            if isinstance(c, dict) and c.get("key") in columns.NHAN and c.get("label") != columns.nhan(c["key"], loc):
                loi.append((c.get("key"), c.get("label")))
        for it in b.get("items") or []:
            if loc != "vi" and isinstance(it, dict) and dau_vi.search(str(it.get("label") or "")):
                loi.append(("link", it.get("label")))
    # B109: nhan FE doc (planner_result.column_labels) cung mot nguon columns.nhan
    pr = d.get("planner_result") if isinstance(d, dict) else None
    for k, v in ((pr.get("column_labels") or {}) if isinstance(pr, dict) else {}).items():
        if v != columns.nhan(k, loc):
            loi.append(("column_labels", k, v))
    return loi
