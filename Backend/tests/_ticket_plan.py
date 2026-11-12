# -*- coding: utf-8 -*-
"""Shared helper for E158 (GS E158): turn one legacy selector plan into a ticket (phieu).

The B102 probes fake the ONE selector LLM call with legacy plans built by
_mig_plan (kind/tool/args/khung). Prod runs TOOL_SCHEMA_ENABLED=true and the
real selector answers a ticket, which goi_tool_select converts through
ticket_adapter.to_legacy_obj before validation. This helper converts the
same legacy plan into the ticket a correct LLM would have written, so the
probes exercise the prod ticket path (is_ticket -> to_legacy_obj ->
_normalize_llm_obj -> _validate -> _rule_tool_params) without changing any
plan table or assertion: every ticket field comes from the legacy plan
itself, never from the question text. A plan shape this helper does not
know raises ValueError instead of silently producing a wrong ticket.
"""

_TIME_FIELDS = ("kieu", "nguyen_van", "don_vi", "vi_tri", "so_nguyen_van",
                "ngay_nguyen_van", "thang_nguyen_van", "nam_nguyen_van", "bat_dau",
                "ket_thuc", "gio_bat_dau_nguyen_van", "gio_ket_thuc_nguyen_van",
                "ca_nguyen_van", "tu_nguyen_van", "den_nguyen_van")


def _empty_ticket():
    return {
        "loai_cau": "", "cong_cu": "", "chi_so": [], "y_dinh": "", "nha_may": "",
        "nha_may_nguyen_van": "",
        "thoi_gian": {f: "" for f in _TIME_FIELDS},
        "doi_tuong": [], "pham_vi": [], "chia_theo": [],
        "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
        "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
        "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
        "tham_chieu": "khong", "thieu": [],
        "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": [],
    }


def _nm_text(nm):
    """Verbatim factory words: one string as is; a list joined the way the
    question states it, so the frame resolver still finds every code."""
    if isinstance(nm, str):
        return nm
    if isinstance(nm, list):
        return " và ".join(str(x) for x in nm if isinstance(x, str) and x)
    return ""


def to_ticket(plan):
    """Legacy selector plan (fs.data / fs.about_result / fs.chat shape) -> ticket."""
    if plan is None:
        return None
    if not isinstance(plan, dict):
        raise ValueError("ticket_plan: plan is not a dict: %r" % (plan,))
    kind = plan.get("kind")
    khung = plan.get("khung") if isinstance(plan.get("khung"), dict) else {}
    args = plan.get("args") if isinstance(plan.get("args"), dict) else {}
    t = _empty_ticket()
    if kind == "data":
        t["loai_cau"] = "du_lieu"
        t["cong_cu"] = plan.get("tool") or ""
    elif kind == "about_result":
        t["loai_cau"] = "ve_ket_qua"
    elif kind == "chat":
        # The only chat plan in the B102 probes is an off-topic question
        # (chu_the khong_ro); it maps to the ngoai_pham_vi sentence kind,
        # whose routing triple is (chat, chat, khong_ro).
        if khung.get("chu_the") == "khong_ro":
            t["loai_cau"] = "ngoai_pham_vi"
        else:
            raise ValueError("ticket_plan: unsupported chat plan: %r" % (plan,))
    else:
        raise ValueError("ticket_plan: unknown plan kind: %r" % (plan,))
    t["chi_so"] = [str(x) for x in (khung.get("chi_so") or []) if isinstance(x, str)]
    if khung.get("y_dinh"):
        t["y_dinh"] = str(khung["y_dinh"])
    factory = args.get("factory")
    t["nha_may"] = factory if isinstance(factory, str) else ""
    t["nha_may_nguyen_van"] = _nm_text(khung.get("nha_may_nguyen_van"))
    tg = khung.get("thoi_gian") if isinstance(khung.get("thoi_gian"), dict) else {}
    for f in _TIME_FIELDS:
        if isinstance(tg.get(f), str) and tg[f]:
            t["thoi_gian"][f] = tg[f]
    if not t["thoi_gian"]["kieu"]:
        t["thoi_gian"]["kieu"] = "khong_co"
    for item in khung.get("doi_tuong") or []:
        if isinstance(item, dict) and item.get("nguyen_van"):
            t["doi_tuong"].append({"loai": str(item.get("loai") or ""),
                                    "nguyen_van": str(item["nguyen_van"])})
    pham_vi = khung.get("pham_vi") if isinstance(khung.get("pham_vi"), dict) else {}
    for khoa, gia in pham_vi.items():
        if isinstance(gia, dict):
            t["pham_vi"].append({"khoa": str(khoa), "gia_tri": str(gia.get("gia_tri") or ""),
                                  "nguyen_van": str(gia.get("nguyen_van") or "")})
    gb = args.get("group_by")
    if isinstance(gb, list):
        t["chia_theo"] = [str(x) for x in gb if isinstance(x, str)]
    elif isinstance(gb, str) and gb:
        t["chia_theo"] = [gb]
    sap = khung.get("sap_xep") if isinstance(khung.get("sap_xep"), dict) else {}
    if sap.get("chieu"):
        t["sap_xep"] = {"chieu": str(sap["chieu"]),
                         "so_luong_nguyen_van": str(sap.get("nguyen_van") or "")}
    ht = khung.get("hien_thi") if isinstance(khung.get("hien_thi"), dict) else {}
    if ht.get("bieu_do") or ht.get("ten_ma") or ht.get("an_cot"):
        t["hien_thi"] = {"ten_ma": str(ht.get("ten_ma") or ""),
                          "bieu_do": str(ht.get("bieu_do") or ""),
                          "an_cot": [str(x) for x in (ht.get("an_cot") or []) if isinstance(x, str)]}
    if khung.get("tham_chieu_cau_truoc"):
        t["tham_chieu"] = "cau_truoc"
    return t
