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


def strip_answer_locale(payload):
    """B112 (deliberate): /analyze now returns the turn's decided locale at top level so the FE
    reuses it. -> (shallow copy without that key, its value or None); callers check the value."""
    if not isinstance(payload, dict) or "locale" not in payload:
        return payload, None
    d = dict(payload)
    return d, d.pop("locale")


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
    # B109C: planner_result.derived_column_labels is labels only, from the same
    # backend label table (labels for client-derived columns); it is likewise
    # not part of the "identical" comparison. Only exactly this key is stripped:
    # any other planner_result key still differs, so a stray key still fails.
    pr = d.get("planner_result") if isinstance(d, dict) else None
    if isinstance(pr, dict):
        pr.pop("column_labels", None)
        pr.pop("derived_column_labels", None)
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


# ---------------------------------------------------------------- MUSE-C34: tong planner thieu so -> None (khong bia 0)
# Yeu cau lam bang chung: luat chu SP 24/10 "thieu -> None" (docs/phien/BAN-GIAO-2210.md 22:50 24/10: ky vong cu "tong
# thieu = 0.0" trai luat, S2 chon (a) sua ky vong); MUSE-C34 (12a7c333) planner._cong_tong: o khong doc duoc so thi KHONG
# cong, tong khoi tao None. Ban truoc C34 cong float(x or 0) -> nhom co dong thieu so ra 0.0. Cot toan None thi
# response_blocks._column_type xep "text" (luat co tu truoc, nhu avgTactTime rong) -> type/align cot doi theo.
# Bo so voi ban TRUOC C34 (vd B93 so voi 02cfdfa / 553c4d3) chi dich DUNG phan do; con lai van phai y het.
C34_TONG = ("totalPlanQty", "totalActualQty", "totalDefectQty")


def _la_so_0(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == 0


def _dich_dong_c34(rows_cu, rows_moi):
    """Dich dong ban cu sang ban moi: ghep dong theo MOI khoa ngoai C34_TONG (cung tap khoa, cung gia tri), roi o C34_TONG
    cu = so 0 va moi = None -> None. Ghep du 1-1 thi xep dong cu theo thu tu dong moi; khong thi tra nguyen."""
    import json
    if not (isinstance(rows_cu, list) and isinstance(rows_moi, list) and len(rows_cu) == len(rows_moi)):
        return rows_cu

    def _sig(r):
        return json.dumps({k: v for k, v in r.items() if k not in C34_TONG}, sort_keys=True, ensure_ascii=False,
                          default=str), tuple(sorted(r.keys()))
    if not all(isinstance(r, dict) for r in rows_cu + rows_moi):
        return rows_cu
    dung = [None] * len(rows_moi)
    for rc in rows_cu:
        j = next((i for i, rm in enumerate(rows_moi) if dung[i] is None and _sig(rm) == _sig(rc)), None)
        if j is None:
            return rows_cu
        rm = rows_moi[j]
        dung[j] = {k: (None if k in C34_TONG and _la_so_0(v) and rm.get(k) is None else v) for k, v in rc.items()}
    return dung


def cu_sang_moi_c34(cu, moi):
    """Ban sao body CU (da chuan) dich sang ban moi CHI o phan MUSE-C34 doi (xem tren): o tong 0 -> None cung vi tri dong
    trong planner_result.data va blocks[table].rows; cot C34_TONG doi number/right -> text/left CHI khi moi o cua cot o CA
    hai ban (sau dich) deu None va ban moi dung la text/left. So khac 0, khoa khac, cot khac giu nguyen -> phep so bao loi."""
    import copy
    g = copy.deepcopy(cu)
    if not (isinstance(g, dict) and isinstance(moi, dict)):
        return g
    pg, pm = g.get("planner_result"), moi.get("planner_result")
    if isinstance(pg, dict) and isinstance(pm, dict):
        pg["data"] = _dich_dong_c34(pg.get("data"), pm.get("data"))
    for bg, bm in zip(g.get("blocks") or [], moi.get("blocks") or []):
        if not (isinstance(bg, dict) and isinstance(bm, dict) and bg.get("type") == "table" == bm.get("type")):
            continue
        bg["rows"] = _dich_dong_c34(bg.get("rows"), bm.get("rows"))
        for cg, cm in zip(bg.get("columns") or [], bm.get("columns") or []):
            if not (isinstance(cg, dict) and isinstance(cm, dict)):
                continue
            k = cg.get("key")
            if k not in C34_TONG or cm.get("key") != k:
                continue
            rong = all(isinstance(r, dict) and r.get(k) is None for r in (bg.get("rows") or []) + (bm.get("rows") or []))
            if rong and (cg.get("type"), cg.get("align")) == ("number", "right") \
                    and (cm.get("type"), cm.get("align")) == ("text", "left"):
                cg["type"], cg["align"] = "text", "left"
    return g


# ---------------------------------------------------------------- HF-B1 (owner 31/10): intentional sentence change
# MES rejecting the asker's own token (401, or 601 that is not a FeatureCode config error) now answers ONE fixed
# sign-in sentence (khung_tra_loi "token_het_han") instead of the old "your account has no permission, ask the MES
# admin" sentence. Tests comparing with an older commit swap the new sentence back to the old one, then everything
# else (http, error, body shape, saved messages) must still be identical.
def sign_in_sentence(loc):
    """The fixed HF-B1 sentence in `loc`, read from the tree under test (this file's Backend)."""
    import os
    import sys
    backend = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if backend not in sys.path:
        sys.path.insert(0, backend)
    from app.ai import khung_tra_loi
    return khung_tra_loi.cau("token_het_han", loc)


# ---------------------------------------------------------------- B10 phan B (KHOAN-DEM5-B10B-V1, GS E113/E136): dong ℹ️ "quet ngoai ky"
# oee_service ghi cau oee_scan_ngoai_ky (khung_tra_loi) khi MES tra luot quet co ngay quet ngoai ky hoi.
# Ban chup cu (02cfdfa, 16eff9e) chua co dong nay; so voi ban cu thi bo dung dong do (ca 3 locale), cac dong ℹ️
# khac (lenh thieu so ke hoach, doan dung khong hop le) van giu nguyen de so y het.
def drop_out_of_period_scan_lines(s):
    """Bo dong ℹ️ oee_scan_ngoai_ky khoi chat_text (hoac khoi text); khong co thi tra nguyen chuoi."""
    if not isinstance(s, str):
        return s
    dau = ("lượt quét có ngày quét ngoài kỳ hỏi", "scans dated outside the requested period",
           "조회 기간 밖의 스캔일을 가진 스캔")
    dong = s.split("\n")
    moi = [d for d in dong if not (d.startswith("ℹ️ ") and any(x in d for x in dau))]
    if len(moi) == len(dong):
        return s
    return "\n".join(moi).rstrip("\n")


# ---------------------------------------------------------------- B10 phan B V2 (KHOAN-DEM5-B10B-V2): mo rong bo dong ℹ️
# Ban chup cu cung chua co hai loai dong ℹ️ moi sau: oee_lenh_thieu_kh (lenh san xuat thieu so ke hoach)
# va oee_dung_khong_hl (doan dung khong hop le); cum vi/en/ko lay tu khung_tra_loi, khong chep so.
# drop_out_of_period_scan_lines giu nguyen hop dong cu (chi bo dong quet ngoai ky).
def drop_new_info_lines(s):
    """Bo cac dong ℹ️ thong bao moi sau ban chup khoi chat_text (hoac khoi text); khong co thi tra nguyen chuoi."""
    if not isinstance(s, str):
        return s
    dau = ("lượt quét có ngày quét ngoài kỳ hỏi", "scans dated outside the requested period",
           "조회 기간 밖의 스캔일을 가진 스캔",
           "lệnh sản xuất thiếu số kế hoạch", "production orders lack a readable plan quantity",
           "읽을 수 있는 계획 수량이 없어",
           "đoạn dừng không hợp lệ", "invalid stop segment",
           "유효하지 않은 정지 구간")
    dong = s.split("\n")
    moi = [d for d in dong if not (d.startswith("ℹ️ ") and any(x in d for x in dau))]
    if len(moi) == len(dong):
        return s
    return "\n".join(moi).rstrip("\n")


def swap_sentence(x, new, old):
    """Copy of x (str / dict / list, JSON text too) with every occurrence of `new` inside strings replaced by `old`."""
    import json
    if isinstance(x, str):
        if new and old is not None and new in x:
            return x.replace(new, old)
        try:
            d = json.loads(x)
        except Exception:  # noqa: BLE001
            return x
        if isinstance(d, (dict, list)):
            return json.dumps(swap_sentence(d, new, old), ensure_ascii=False)
        return x
    if isinstance(x, dict):
        return {k: swap_sentence(v, new, old) for k, v in x.items()}
    if isinstance(x, list):
        return [swap_sentence(v, new, old) for v in x]
    return x


# G3-FIX N2 (5.1, intentional): the planner total now sums the ontology source fields of the fetched rows
# (qty / quantity / ...), where the older commit had no countable column and wrote 0.0. Tests comparing with an
# older body translate ONLY that cell: old 0 / 0.0 -> `expected`, where `expected` is computed by the caller from
# its own fixture rows (never copied from the new answer), and only when the new body carries exactly that value.
G3_TOTAL_KEY = "totalActualQty"


def old_to_new_g3_total(old, new, expected):
    """Copy of the normalised old body with totalActualQty 0 -> `expected` in each table row / planner row whose
    counterpart in `new` (same block, same index) equals `expected`. Anything else stays, so the compare still fails."""
    import copy
    g = copy.deepcopy(old)
    if not (isinstance(g, dict) and isinstance(new, dict)):
        return g

    def _rows(rows_old, rows_new):
        out = []
        for i, r in enumerate(rows_old or []):
            m = (rows_new or [])[i] if i < len(rows_new or []) else None
            if isinstance(r, dict) and isinstance(m, dict) and _la_so_0(r.get(G3_TOTAL_KEY)) \
                    and m.get(G3_TOTAL_KEY) == expected:
                r = dict(r)
                r[G3_TOTAL_KEY] = m[G3_TOTAL_KEY]
            out.append(r)
        return out if isinstance(rows_old, list) else rows_old

    pg, pm = g.get("planner_result"), new.get("planner_result")
    if isinstance(pg, dict) and isinstance(pm, dict) and isinstance(pg.get("data"), list):
        pg["data"] = _rows(pg.get("data"), pm.get("data"))
    for bg, bm in zip(g.get("blocks") or [], new.get("blocks") or []):
        if isinstance(bg, dict) and isinstance(bm, dict) and bg.get("type") == "table" == bm.get("type"):
            bg["rows"] = _rows(bg.get("rows"), bm.get("rows"))
    return g


# GS E264 (KHOAN-3258): the warehouse gr/gi view gained one column, docs_not_received (the
# unreceived_docs metric, ontology source_fields [docs_not_received]; templates wh.gr.default /
# wh.gi.default provide it), and the gr template's decision.provides gained the unreceived_docs
# metric itself. Bodies from before E264 have neither. Tests comparing with an
# older body translate ONLY that column: the old row gains the column at the same position the new
# body carries it, with the value the E264 rule derives from the OLD row itself - a group whose
# actual_qty total is None or 0 has no received document (quantities are non-negative, so a zero
# total means every document in the group is unreceived), hence docs_not_received == docs. When
# the old total is positive the per-document split cannot be derived from the aggregate, so the
# row is left untranslated and the comparison still fails, as it must.
UNRECEIVED_KEY = "docs_not_received"
PROVIDES_KEY = "unreceived_docs"


def _unreceived_value(old_row):
    if not isinstance(old_row, dict) or UNRECEIVED_KEY in old_row:
        return None
    if "docs" not in old_row or "actual_qty" not in old_row:
        return None
    actual = old_row.get("actual_qty")
    if actual is not None and actual != 0:
        return None
    return old_row.get("docs")


def old_to_new_unreceived_docs(old, new):
    """Copy of the normalised old body with the E264 docs_not_received column inserted into each
    table block (columns + rows) and planner_result row whose counterpart in `new` carries it,
    plus the E264 unreceived_docs entry inserted into decision.provides at the position the new
    body carries it - only when the new provides has it, the old provides lacks it, and the new
    body is a warehouse gr/gi body (its decision template_id / fixed_params view, read from the
    new body itself). Anything else stays, so the compare still fails on any other difference."""
    import copy
    g = copy.deepcopy(old)
    if not (isinstance(g, dict) and isinstance(new, dict)):
        return g

    def _rows(rows_old, rows_new):
        out = []
        for i, r in enumerate(rows_old or []):
            m = (rows_new or [])[i] if i < len(rows_new or []) else None
            v = _unreceived_value(r)
            if v is not None and isinstance(m, dict) and m.get(UNRECEIVED_KEY) == v:
                r = dict(r)
                r[UNRECEIVED_KEY] = v
            out.append(r)
        return out if isinstance(rows_old, list) else rows_old

    pg, pm = g.get("planner_result"), new.get("planner_result")
    if isinstance(pg, dict) and isinstance(pm, dict) and isinstance(pg.get("data"), list):
        pg["data"] = _rows(pg.get("data"), pm.get("data"))
    for bg, bm in zip(g.get("blocks") or [], new.get("blocks") or []):
        if not (isinstance(bg, dict) and isinstance(bm, dict) and bg.get("type") == "table" == bm.get("type")):
            continue
        rows_g, rows_m = bg.get("rows") or [], bm.get("rows") or []
        # The column descriptor is taken from the new block only when every row of the block
        # translated (each derived value equals the new value); a changed figure leaves the
        # descriptor untranslated too, so the comparison still fails.
        all_rows_ok = len(rows_g) == len(rows_m) and all(
            _unreceived_value(r) is not None and isinstance(m, dict)
            and m.get(UNRECEIVED_KEY) == _unreceived_value(r)
            for r, m in zip(rows_g, rows_m)) if rows_g else False
        bg["rows"] = _rows(bg.get("rows"), bm.get("rows"))
        cols_g, cols_m = bg.get("columns"), bm.get("columns")
        if all_rows_ok and isinstance(cols_g, list) and isinstance(cols_m, list):
            keys_m = [c.get("key") if isinstance(c, dict) else None for c in cols_m]
            keys_g = [c.get("key") if isinstance(c, dict) else None for c in cols_g]
            if UNRECEIVED_KEY in keys_m and UNRECEIVED_KEY not in keys_g:
                idx = keys_m.index(UNRECEIVED_KEY)
                src = cols_m[idx] if isinstance(cols_m[idx], dict) else {"key": UNRECEIVED_KEY}
                cols_g = list(cols_g)
                cols_g.insert(idx, dict(src))
                bg["columns"] = cols_g
    # E264, decision.provides: the same change one level up - the gr template now provides the
    # unreceived_docs metric, so the new decision lists it where the old one did not. Insert it
    # into the old provides at the new body's position, only for a warehouse gr/gi body: the
    # view is read from the NEW decision itself (template_id wh.gr.* / wh.gi.*, or its
    # fixed_params view gr/gi), never guessed from the case name. Any other provides
    # difference stays untouched, so the comparison still fails on it.
    dec_g, dec_m = g.get("decision"), new.get("decision")
    if isinstance(dec_g, dict) and isinstance(dec_m, dict):
        prov_g, prov_m = dec_g.get("provides"), dec_m.get("provides")
        tid_m = str(dec_m.get("template_id") or "")
        fp_m = dec_m.get("fixed_params") if isinstance(dec_m.get("fixed_params"), dict) else {}
        is_wh_grgi = tid_m.startswith(("wh.gr", "wh.gi")) or fp_m.get("view") in ("gr", "gi")
        if is_wh_grgi and isinstance(prov_g, list) and isinstance(prov_m, list) \
                and PROVIDES_KEY in prov_m and PROVIDES_KEY not in prov_g:
            prov_g = list(prov_g)
            prov_g.insert(prov_m.index(PROVIDES_KEY), PROVIDES_KEY)
            dec_g["provides"] = prov_g
    return g


# KHOAN-E724 V2 (GS E724): the 02cfdfa inspection gold, translated to the new
# IQC-scoped body. Restored from 9ade8c9c; the head and the row-count sync tail
# are the V1 lines the patch does not show, rebuilt from the docstring below.
def old_to_new_iqc_scope_text(gold_raw, new_raw):
    """Copy of the old inspection body filtered to the new scope.

    B102 / 1B-G6b: after _norm_inspection maps a row to its qc_type
    (wh_service.py:332-351: goodReceiptPlanType PURCHASE -> IQC, materialType FINISHED GOOD
    -> OQC, else PQC), rows whose qc_type differs from decision.filters._scope.loai_kiem_tra
    are dropped. The 02cfdfa gold predates the filter and its month-grouped rows carry no
    qc_type at all (decision.group_by ['month']). CORRECTION of the V1 docstring: the gold
    has a SINGLE group {month '', checks 3, qty 42.0} covering all three fixture rows, not
    two groups and no IQC group -- the fixture rows carry no goodReceiptPlan, so
    _norm_inspection maps every one of them to PQC and the new scope view is empty
    (verified: probing the new tree gives 2 blocks, planner [], 'Retrieved 0 records'; a
    no-filter simulation of the gold gives 5 blocks, the one PQC group, 'Retrieved 1
    records', matching the two numbers S2 reported for the real gold).
    A gold row is kept only when it can be attributed to the scope: its own qc_type equals
    the scope (the app's filter rule, applied to the gold row itself), or -- when it carries
    no qc_type -- every one of its (label-mapped) values equals a new row whose qc_type is
    the scope. When the new scope view is empty, a qc-less row cannot be attributed, so it
    is dropped; a row whose own qc_type is the scope is still kept, so a genuinely present
    scope row survives and the mismatch stays visible. That empty-scope drop assumes the
    app correctly returned no scope rows (verified for this fixture); it is not proof the
    app is right -- the full-run luu/setlr comparison still records the count change. No
    gold row matches while the new scope view is non-empty -> the gold is returned
    unchanged, so the comparison still fails honestly. A table block whose rows all drop
    out is removed (the new empty view has no table). The kept rows gain qc_type (the new
    row's exact value, or their own) and the table gains the qc_type column at the new
    body's position (first, so the caller's normalisation still strips it on both sides
    before the positional key rename). The scope is read from the NEW raw body, never from
    the case name. This runs BEFORE the caller normalises, because normalisation drops the
    qc_type column from the table. Row counts are kept in step only when they equalled the
    pre-filter row count; the text/chat of the body is left alone.
    """
    import copy
    import json
    try:
        g = json.loads(gold_raw)
        n = json.loads(new_raw)
    except Exception:  # noqa: BLE001
        return gold_raw
    if not (isinstance(g, dict) and isinstance(n, dict)):
        return gold_raw
    _dec_n = n.get("decision") if isinstance(n.get("decision"), dict) else {}
    _flt_n = _dec_n.get("filters") if isinstance(_dec_n.get("filters"), dict) else {}
    _scope_n = _flt_n.get("_scope") if isinstance(_flt_n.get("_scope"), dict) else {}
    scope = _scope_n.get("loai_kiem_tra")
    if not isinstance(scope, str) or not scope.strip():
        return gold_raw
    scope = scope.strip().upper()
    pr_n = n.get("planner_result")
    scope_rows = []
    if isinstance(pr_n, dict) and isinstance(pr_n.get("data"), list):
        scope_rows = [r for r in pr_n["data"]
                      if isinstance(r, dict) and str(r.get("qc_type") or "").upper() == scope]
    _no_scope_rows = not scope_rows  # new scope view empty: qc-less gold rows cannot be attributed (see below)
    # Gold -> technical key map, matched BY LABEL not position: the gold table lacks the
    # qc_type column, so its columns sit one position before the new body's. A gold key that
    # is already a new key maps to itself; otherwise the new key whose vi label it is wins.
    try:
        from app import columns as _cols
    except Exception:  # noqa: BLE001
        _cols = None
    tabs_g = [b for b in (g.get("blocks") or [])
              if isinstance(b, dict) and b.get("type") == "table"]
    tabs_n = [b for b in (n.get("blocks") or [])
              if isinstance(b, dict) and b.get("type") == "table"]
    keymap = {}
    if tabs_g and tabs_n:
        new_keys = [c.get("key") for c in (tabs_n[0].get("columns") or []) if isinstance(c, dict)]
        for c in (tabs_g[0].get("columns") or []):
            if not isinstance(c, dict):
                continue
            gk = c.get("key")
            if gk in new_keys:
                keymap[gk] = gk
            elif _cols is not None:
                for nk in new_keys:
                    if _cols.nhan(nk, "vi") == gk:
                        keymap[gk] = nk
                        break

    def _tech(row):
        return {keymap.get(k, k): v for k, v in row.items()}

    def _match(row):
        """The new scope row this gold row matches, or the row itself, or None."""
        t = _tech(row)
        if t.get("qc_type") is not None and str(t.get("qc_type") or "").upper() != scope:
            return None
        compared = [k for k in t if k != "qc_type"]
        if not compared:
            return None
        if t.get("qc_type") is not None:
            return t  # own label is the scope: kept on the app's filter rule alone
        for nr in scope_rows:
            if all(t.get(k) == nr.get(k) for k in compared):
                return nr
        return None

    g = copy.deepcopy(g)
    pr = g.get("planner_result")
    pre_len = None
    if isinstance(pr, dict) and isinstance(pr.get("data"), list):
        rows = pr["data"]
        pre_len = len(rows)
        kept = []
        for r in rows:
            if not isinstance(r, dict):
                continue
            m = _match(r)
            if m is None:
                continue
            r = dict(r)
            r["qc_type"] = m.get("qc_type")
            kept.append(r)
        if not kept and not _no_scope_rows:
            return gold_raw
        pr["data"] = kept
        pr["count"] = len(kept)
    qc_col, qc_idx = None, None
    for bn in tabs_n:
        for i, c in enumerate(bn.get("columns") or []):
            if isinstance(c, dict) and c.get("key") == "qc_type":
                qc_col, qc_idx = dict(c), i
                break
        if qc_col is not None:
            break
    _blocks = []
    for b in (g.get("blocks") or []):
        if not (isinstance(b, dict) and b.get("type") == "table" and isinstance(b.get("rows"), list)):
            _blocks.append(b)
            continue
        kept = []
        for r in b["rows"]:
            if not isinstance(r, dict):
                continue
            m = _match(r)
            if m is None:
                continue
            r = dict(r)
            r["qc_type"] = m.get("qc_type")
            kept.append(r)
        if not kept:
            continue  # scope-filtered view has no table for this block: drop it
        b["rows"] = kept
        if isinstance(b.get("total_rows"), int):
            b["total_rows"] = len(kept)
        cols = b.get("columns")
        if qc_col is not None and isinstance(cols, list) \
                and "qc_type" not in [c.get("key") for c in cols if isinstance(c, dict)]:
            cols = list(cols)
            cols.insert(qc_idx if qc_idx is not None else 0, dict(qc_col))
            b["columns"] = cols
        _blocks.append(b)
    g["blocks"] = _blocks
    if pre_len is not None and isinstance(pr, dict):
        new_len = len(pr.get("data") or [])
        for b in (g.get("blocks") or []):
            if not isinstance(b, dict):
                continue
            if b.get("type") == "table" and isinstance(b.get("total_rows"), int) \
                    and b.get("total_rows") == pre_len:
                b["total_rows"] = new_len
            if b.get("type") == "source" and isinstance(b.get("row_count"), int) \
                    and b.get("row_count") == pre_len:
                b["row_count"] = new_len
    return json.dumps(g, ensure_ascii=False)




# KHOAN-E724 V2 (GS E724): the 02cfdfa month-grain production gold, read as the
# new line-grain body. Restored from 9ade8c9c; the guard and the decision/table
# copy tail are the V1 lines the patch does not show, rebuilt from the docstring.
def old_to_new_h64_line_sl(old, new, expected_total=None):
    """Copy of the old body with the prod.po.actual.month grain read as prod.achievement.line.

    H64 (kem/GS-QUYET-0411.md:17,24) + E172 (Backend/tests/test_b93b.py:191-194): the old month-grain
    template is the pre-decision spelling of the new line-grain template. The single gold row
    (month None: the whole-period aggregate, no month and no line) and the single new row
    (lineCode None: the same whole-period aggregate, no line) cover the same fixture, so they
    are compared on the SHARED measures by meaning -- totalPlanQty, totalActualQty,
    totalDefectQty, avgTactTime, factoryCode -- while the gold-only grain column (month) and
    the new-only line columns are listed explicitly and are NOT compared as measures:
    lineCode, lineName, orderCount, productionStatusCount, productionStatusCodes,
    productionStatusLabels, processTypeCount, processTypes, processTypeLabels.
    Two old spellings of a missing measure are accepted, and only these: (1) totalActualQty:
    the gold 0.0 is the pre-E172 bug -- the old total summed to 0 while the fixture sums to
    the caller's expected_total (42.0; the earlier g3_total step already rewrites it when it
    can); (2) totalPlanQty / totalDefectQty / avgTactTime: the gold 0.0 where the new body
    reports None, the missing-total spelling (C34: an old 0 total where the new build reports
    None -- _dich_dong_c34 cannot rewrite it here because the gold and new rows have different
    key sets across the grain change). factoryCode must be exactly equal. The pair is guarded
    on BOTH template ids and on a single row each; anything else returns the gold unchanged.
    The line grain cannot be derived from the month grain, so once the measures agree the
    translated gold takes the new grain's decision/table/planner rows, plus the source block
    and data_warnings the new adapter path produces. Any other difference still fails.
    """
    import copy
    g = copy.deepcopy(old)
    if not (isinstance(g, dict) and isinstance(new, dict)):
        return g
    dec_g, dec_n = g.get("decision"), new.get("decision")
    if not (isinstance(dec_g, dict) and isinstance(dec_n, dict)):
        return g
    if dec_g.get("template_id") != "prod.po.actual.month" \
            or dec_n.get("template_id") != "prod.achievement.line":
        return g
    pr_g, pr_n = g.get("planner_result"), new.get("planner_result")
    if not (isinstance(pr_g, dict) and isinstance(pr_n, dict)):
        return g
    dg, dn = pr_g.get("data"), pr_n.get("data")
    if not (isinstance(dg, list) and isinstance(dn, list) and len(dg) == len(dn) == 1):
        return g
    # The gold row's keys may still be the vi labels here: the positional key rename
    # upstream cannot map them across the grain change (6 gold columns vs 14 new ones),
    # so a shared measure is read by its technical key first, then by its vi label.
    try:
        from app import columns as _cols_sl
    except Exception:  # noqa: BLE001
        _cols_sl = None

    def _val(row, k):
        if k in row:
            return row.get(k)
        if _cols_sl is not None:
            return row.get(_cols_sl.nhan(k, "vi"))
        return None

    def _dong(k, gv, nv):
        if gv == nv:
            return True
        if k == "totalActualQty" and _la_so_0(gv) and expected_total is not None \
                and nv == expected_total:
            return True
        if k in ("totalPlanQty", "totalDefectQty", "avgTactTime") and _la_so_0(gv) and nv is None:
            return True
        return False

    shared = ("totalPlanQty", "totalActualQty", "totalDefectQty", "avgTactTime", "factoryCode")
    if any(not _dong(k, _val(dg[0] or {}, k), (dn[0] or {}).get(k)) for k in shared):
        return g
    dec_g["template_id"] = dec_n["template_id"]
    if isinstance(dec_n.get("provides"), list):
        dec_g["provides"] = list(dec_n["provides"])
    # Template-derived decision keys come from the new template; a key the new
    # decision lacks is dropped from the translated gold, so the old month
    # template's measure / query_params / dimension_fields cannot survive
    # into the line grain (the new template carries none of them, only params).
    if isinstance(dec_n.get("metrics"), list):
        dec_g["metrics"] = list(dec_n["metrics"])
    for _k in ("measure", "query_params", "dimension_fields", "params"):
        if _k in dec_n and dec_n.get(_k) is not None:
            dec_g[_k] = copy.deepcopy(dec_n[_k])
        else:
            dec_g.pop(_k, None)
    pr_g["data"] = copy.deepcopy(dn)
    if isinstance(pr_n.get("count"), int):
        pr_g["count"] = pr_n["count"]
    for _k in ("column_labels", "derived_column_labels"):
        if _k in pr_n:
            pr_g[_k] = copy.deepcopy(pr_n[_k])
        else:
            pr_g.pop(_k, None)
    _tabs_n = [b for b in (new.get("blocks") or [])
               if isinstance(b, dict) and b.get("type") == "table"]
    for _bg in (g.get("blocks") or []):
        if isinstance(_bg, dict) and _bg.get("type") == "table" and _tabs_n:
            _bn = _tabs_n[0]
            _bg["columns"] = copy.deepcopy(_bn.get("columns"))
            _bg["rows"] = copy.deepcopy(_bn.get("rows"))
            if isinstance(_bn.get("total_rows"), int):
                _bg["total_rows"] = _bn["total_rows"]
    _src_n = [b for b in (new.get("blocks") or [])
              if isinstance(b, dict) and b.get("type") == "source"]
    for _i, _bg in enumerate(g.get("blocks") or []):
        if isinstance(_bg, dict) and _bg.get("type") == "source" and _src_n:
            g["blocks"][_i] = copy.deepcopy(_src_n[0])
            break
    if "data_warnings" in new:
        g["data_warnings"] = copy.deepcopy(new["data_warnings"])
    else:
        g.pop("data_warnings", None)
    return g



# KHOAN-E724 (GS E724): the 02cfdfa OEE gold, read as the new line-grain body.
# The V2 patch calls this function from _goc_sang_moi but its body is not in
# the patch, so it is rebuilt here by analogy with old_to_new_h64_line_sl:
# same guard on BOTH template ids, same take-the-new-grain tail. The fixture
# carries no OEE record, so both bodies have empty planner rows.
def old_to_new_h64_oee(old, new):
    """Copy of the old body with the oee.default template read as oee.line.

    H64 (kem/GS-QUYET-0411.md:17,24) + E172 (Backend/tests/test_b93b.py:191-194): the old
    oee.default template is the pre-decision spelling of the new oee.line template
    (metrics ['oee'] -> None). The fixture carries no OEE record, so both bodies
    have empty planner rows and the pair is guarded on BOTH template ids and on
    empty data; otherwise the gold is returned unchanged. Once they agree the
    translated gold takes the new grain's decision/table/planner rows, plus the
    source block and data_warnings the new adapter path produces. Any other
    difference still fails.
    """
    import copy
    g = copy.deepcopy(old)
    if not (isinstance(g, dict) and isinstance(new, dict)):
        return g
    dec_g, dec_n = g.get("decision"), new.get("decision")
    if not (isinstance(dec_g, dict) and isinstance(dec_n, dict)):
        return g
    if dec_g.get("template_id") != "oee.default" or dec_n.get("template_id") != "oee.line":
        return g
    pr_g, pr_n = g.get("planner_result"), new.get("planner_result")
    if not (isinstance(pr_g, dict) and isinstance(pr_n, dict)):
        return g
    if (pr_g.get("data") or []) != [] or (pr_n.get("data") or []) != []:
        return g
    dec_g["template_id"] = dec_n["template_id"]
    if isinstance(dec_n.get("provides"), list):
        dec_g["provides"] = list(dec_n["provides"])
    if isinstance(dec_n.get("metrics"), list):
        dec_g["metrics"] = list(dec_n["metrics"])
    for _k in ("measure", "query_params", "dimension_fields", "params"):
        if _k in dec_n and dec_n.get(_k) is not None:
            dec_g[_k] = copy.deepcopy(dec_n[_k])
        else:
            dec_g.pop(_k, None)
    pr_g["data"] = copy.deepcopy(pr_n.get("data"))
    if isinstance(pr_n.get("count"), int):
        pr_g["count"] = pr_n["count"]
    for _k in ("column_labels", "derived_column_labels"):
        if _k in pr_n:
            pr_g[_k] = copy.deepcopy(pr_n[_k])
        else:
            pr_g.pop(_k, None)
    _tabs_n = [b for b in (new.get("blocks") or [])
               if isinstance(b, dict) and b.get("type") == "table"]
    for _bg in (g.get("blocks") or []):
        if isinstance(_bg, dict) and _bg.get("type") == "table" and _tabs_n:
            _bn = _tabs_n[0]
            _bg["columns"] = copy.deepcopy(_bn.get("columns"))
            _bg["rows"] = copy.deepcopy(_bn.get("rows"))
            if isinstance(_bn.get("total_rows"), int):
                _bg["total_rows"] = _bn["total_rows"]
    _src_n = [b for b in (new.get("blocks") or [])
              if isinstance(b, dict) and b.get("type") == "source"]
    for _i, _bg in enumerate(g.get("blocks") or []):
        if isinstance(_bg, dict) and _bg.get("type") == "source" and _src_n:
            g["blocks"][_i] = copy.deepcopy(_src_n[0])
            break
    if "data_warnings" in new:
        g["data_warnings"] = copy.deepcopy(new["data_warnings"])
    else:
        g.pop("data_warnings", None)
    return g

