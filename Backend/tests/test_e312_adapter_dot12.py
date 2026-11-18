# -*- coding: utf-8 -*-
"""E312 adapter dot 12: ticket fields ride the frame (GS E603).

- dims_mode: a valid ticket value ('add' / 'replace') lands in
  khung['dims_mode']; a missing, empty or invalid value leaves the key
  absent, never ''.
- sap_xep.so_luong_nguyen_van: rides khung['sap_xep'] under its own key
  only when the span is a real count (it carries a digit, or it is exactly
  'nhung' per the prompt rule); a direction word ('nhieu nhat', 'highest',
  ...) leaves the key absent, while the merged nguyen_van stays because
  no frame reader was found for it (SUA-V1).
- detail: ticket['detail'] is True and the tool allows the key (tools.yaml
  extra) -> args['detail'] is True; any other value, or a tool without the
  key, adds nothing (SUA-V1).
- phu_dinh: already carried by to_legacy_obj (CHI-RA-TOP-SONG); only
  invariance cases here, no product change.
- Invariance: a ticket with none of the three fields converts to a
  legacy object byte-identical to the original _build_frame snapshot
  below (copied verbatim from the base commit), whole dict compared.
- kiem_khung keeps sap_xep.so_luong_nguyen_van (E574).

No network, no LLM, no MES call. Run:
python tests/test_e312_adapter_dot12.py (from Backend).
"""
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.planner import hieu_cau as _hc  # noqa: E402
from app.planner import ticket_adapter as _ta  # noqa: E402

OK = 0
BAD = 0


def check(name, cond, detail=""):
    global OK, BAD
    if cond:
        OK += 1
    else:
        BAD += 1
        print("SAI: %s %s" % (name, detail))


# ---------------------------------------------------------------- original _build_frame (base snapshot)
def _khung_goc(ticket, ontology_doc):
    """Copy of _build_frame as of base b09d68c414dd, before dot 12."""
    khung_cfg = ontology_doc.get("khung") if isinstance(ontology_doc.get("khung"), dict) else {}
    scope_keys = set((khung_cfg.get("pham_vi") or {}).keys())
    frame = {}
    chi_so = _ta._str_list(ticket.get("chi_so"))
    if chi_so:
        frame["chi_so"] = chi_so
    if _ta._str(ticket.get("y_dinh")):
        frame["y_dinh"] = _ta._str(ticket.get("y_dinh"))
    chia_theo = _ta._str_list(ticket.get("chia_theo"))
    if chia_theo:
        frame["chieu"] = ["processType" if d == "process" else d for d in chia_theo]
    thoi_gian = ticket.get("thoi_gian") if isinstance(ticket.get("thoi_gian"), dict) else {}
    if _ta._str(thoi_gian.get("nguyen_van")):
        frame["cum_ky_nguyen_van"] = _ta._str(thoi_gian.get("nguyen_van"))
    if _ta._str(ticket.get("nha_may_nguyen_van")):
        frame["nha_may_nguyen_van"] = _ta._str(ticket.get("nha_may_nguyen_van"))
    if _ta._str(ticket.get("tham_chieu")) in ("cau_truoc", "ket_qua_tren_man"):
        frame["tham_chieu_cau_truoc"] = True
    doi_tuong = [{"nguyen_van": _ta._str(i.get("nguyen_van")), "loai": _ta._str(i.get("loai"))}
                 for i in (ticket.get("doi_tuong") or []) if isinstance(i, dict)]
    if doi_tuong:
        frame["doi_tuong"] = doi_tuong
    pham_vi = {}
    scope_cfg = khung_cfg.get("pham_vi") if isinstance(khung_cfg.get("pham_vi"), dict) else {}
    for item in ticket.get("pham_vi") or []:
        if not isinstance(item, dict):
            continue
        khoa = _ta._str(item.get("khoa"))
        if khoa in scope_keys:
            entry = scope_cfg.get(khoa) if isinstance(scope_cfg.get(khoa), dict) else {}
            values = _ta._scope_values(item.get("gia_tri"))
            nv = _ta._str(item.get("nguyen_van"))
            if bool(entry.get("multi_value")):
                cur = pham_vi.get(khoa)
                if not isinstance(cur, dict) or not isinstance(cur.get("gia_tri"), list):
                    cur = {"gia_tri": [], "nguyen_van": []}
                    pham_vi[khoa] = cur
                for value in values:
                    if value not in cur["gia_tri"]:
                        cur["gia_tri"].append(value)
                        cur["nguyen_van"].append(nv)
                continue
            pham_vi[khoa] = {"gia_tri": values[0], "nguyen_van": nv}
        elif khoa and khoa not in _ta._TICKET_ONLY_SCOPE:
            _ta.logger.warning("[TicketAdapter] pham_vi khong co trong ontology khung.pham_vi: %s", khoa)
    for entry in pham_vi.values():
        if isinstance(entry, dict) and isinstance(entry.get("gia_tri"), list) and len(entry["gia_tri"]) == 1:
            entry["gia_tri"] = entry["gia_tri"][0]
            entry["nguyen_van"] = entry["nguyen_van"][0] if entry.get("nguyen_van") else ""
    if pham_vi:
        frame["pham_vi"] = pham_vi
    hien_thi = ticket.get("hien_thi") if isinstance(ticket.get("hien_thi"), dict) else {}
    if _ta._str(hien_thi.get("ten_ma")) or _ta._str(hien_thi.get("bieu_do")) or _ta._str_list(hien_thi.get("an_cot")):
        frame["hien_thi"] = {"ten_ma": _ta._str(hien_thi.get("ten_ma")),
                             "bieu_do": _ta._str(hien_thi.get("bieu_do")),
                             "cot": [], "an_cot": _ta._str_list(hien_thi.get("an_cot"))}
    sap_xep = ticket.get("sap_xep") if isinstance(ticket.get("sap_xep"), dict) else {}
    if _ta._str(sap_xep.get("chieu")):
        frame["sap_xep"] = {"chieu": _ta._str(sap_xep.get("chieu")),
                            "nguyen_van": _ta._str(sap_xep.get("so_luong_nguyen_van"))}
    nguong = ticket.get("nguong") if isinstance(ticket.get("nguong"), dict) else {}
    if _ta._str(nguong.get("che_do")):
        parts = _ta._str_list(nguong.get("nguyen_van"))
        frame["lenh_nguong"] = {"che_do": _ta._str(nguong.get("che_do")),
                                "nguyen_van": " ".join(parts),
                                "nguong": [{"nguyen_van": p} for p in parts]}
    chua_hieu = [{"nguyen_van": _ta._str(i.get("nguyen_van")), "loai": _ta._str(i.get("loai"))}
                 for i in (ticket.get("chua_hieu") or []) if isinstance(i, dict)]
    if chua_hieu:
        frame["chua_hieu"] = chua_hieu
    tg = _ta._legacy_thoi_gian(thoi_gian, ontology_doc, co_chi_so=bool(chi_so),
                               tiep_noi=_ta._str(ticket.get("tham_chieu")) in ("cau_truoc", "ket_qua_tren_man"))
    if tg:
        frame["thoi_gian"] = tg
    return frame

# ---------------------------------------------------------------- tickets (hand-written, fresh wording)
def _ticket(**kw):
    t = {
        "loai_cau": "du_lieu", "cong_cu": "dung_may", "chi_so": ["loss_minutes"],
        "sap_xep": {"chieu": "giam", "so_luong_nguyen_van": ""},
        "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": "", "phu_dinh": False},
        "doi_tuong": [], "pham_vi": [], "chia_theo": ["equipment"],
        "thoi_gian": {"kieu": "khong_co", "nguyen_van": "", "gia_tri": "", "khoang": [],
                      "buoi": "", "nam": None, "thang": None, "tuan": None},
    }
    t.update(kw)
    return t


def _khung(ticket):
    return _ta.to_legacy_obj(ticket).get("khung") or {}


# ---------------------------------------------------------------- dims_mode
check("mode add", _khung(_ticket(dims_mode="add")).get("dims_mode") == "add")
check("mode replace", _khung(_ticket(dims_mode="replace")).get("dims_mode") == "replace")
check("mode padded", _khung(_ticket(dims_mode=" ADD ")).get("dims_mode") == "add")
check("mode invalid", "dims_mode" not in _khung(_ticket(dims_mode="merge")))
check("mode empty", "dims_mode" not in _khung(_ticket(dims_mode="")))
check("mode non-string", "dims_mode" not in _khung(_ticket(dims_mode=1)))
check("mode missing", "dims_mode" not in _khung(_ticket()))

# ---------------------------------------------------------------- sap_xep count span
_sx = _khung(_ticket(sap_xep={"chieu": "giam", "so_luong_nguyen_van": "top 4"})).get("sap_xep")
check("span separate", _sx == {"chieu": "giam", "nguyen_van": "top 4", "so_luong_nguyen_van": "top 4"}, str(_sx))
_sx = _khung(_ticket(sap_xep={"chieu": "tang", "so_luong_nguyen_van": "5\ub300"})).get("sap_xep")
check("span ko", _sx == {"chieu": "tang", "nguyen_van": "5\ub300", "so_luong_nguyen_van": "5\ub300"}, str(_sx))
_sx = _khung(_ticket(sap_xep={"chieu": "tang", "so_luong_nguyen_van": ""})).get("sap_xep")
check("span empty", _sx == {"chieu": "tang", "nguyen_van": ""}, str(_sx))
check("span no chieu", "sap_xep" not in _khung(_ticket(sap_xep={"chieu": "", "so_luong_nguyen_van": "top 4"})))

# ---------------------------------------------------------------- sap_xep count span, SUA-V1 gating
# A bare digit span and 'top N' are real counts; 'nhung' (many, no number)
# is one too, matched after strip/lower. A direction word in any language
# is not a count: the key stays absent while nguyen_van keeps the span.
_sx = _khung(_ticket(sap_xep={"chieu": "giam", "so_luong_nguyen_van": "3"})).get("sap_xep")
check("span bare digit", _sx == {"chieu": "giam", "nguyen_van": "3", "so_luong_nguyen_van": "3"}, str(_sx))
_sx = _khung(_ticket(sap_xep={"chieu": "giam", "so_luong_nguyen_van": "top 5"})).get("sap_xep")
check("span top 5", _sx == {"chieu": "giam", "nguyen_van": "top 5", "so_luong_nguyen_van": "top 5"}, str(_sx))
_sx = _khung(_ticket(sap_xep={"chieu": "giam", "so_luong_nguyen_van": "nhung"})).get("sap_xep")
check("span nhung", _sx == {"chieu": "giam", "nguyen_van": "nhung", "so_luong_nguyen_van": "nhung"}, str(_sx))
_sx = _khung(_ticket(sap_xep={"chieu": "giam", "so_luong_nguyen_van": " Nhung "})).get("sap_xep")
check("span nhung padded", _sx == {"chieu": "giam", "nguyen_van": "Nhung", "so_luong_nguyen_van": "Nhung"}, str(_sx))
_sx = _khung(_ticket(sap_xep={"chieu": "giam", "so_luong_nguyen_van": "nhi\u1ec1u nh\u1ea5t"})).get("sap_xep")
check("span direction vi", _sx == {"chieu": "giam", "nguyen_van": "nhi\u1ec1u nh\u1ea5t"}, str(_sx))
_sx = _khung(_ticket(sap_xep={"chieu": "giam", "so_luong_nguyen_van": "highest"})).get("sap_xep")
check("span direction en", _sx == {"chieu": "giam", "nguyen_van": "highest"}, str(_sx))
_sx = _khung(_ticket(sap_xep={"chieu": "giam", "so_luong_nguyen_van": "\uac00\uc7a5 \ub9ce\uc740"})).get("sap_xep")
check("span direction ko", _sx == {"chieu": "giam", "nguyen_van": "\uac00\uc7a5 \ub9ce\uc740"}, str(_sx))

# ---------------------------------------------------------------- detail -> args (SUA-V1)
def _args(ticket):
    return _ta.to_legacy_obj(ticket).get("args") or {}


check("detail dem_serial true", _args(_ticket(cong_cu="dem_serial", detail=True)).get("detail") is True)
check("detail san_luong true", _args(_ticket(cong_cu="san_luong", detail=True)).get("detail") is True)
check("detail dem_serial false", "detail" not in _args(_ticket(cong_cu="dem_serial", detail=False)))
check("detail dem_serial missing", "detail" not in _args(_ticket(cong_cu="dem_serial")))
check("detail dem_serial string", "detail" not in _args(_ticket(cong_cu="dem_serial", detail="true")))
check("detail oee true", "detail" not in _args(_ticket(cong_cu="oee", detail=True)))

# ---------------------------------------------------------------- phu_dinh (no product change)
_pt = _ta.to_legacy_obj(_ticket(phep_tinh={"loai": "", "muc_tieu_nguyen_van": "", "phu_dinh": True})).get("phep_tinh")
check("neg bare", _pt == {"phu_dinh": True}, str(_pt))
_pt = _ta.to_legacy_obj(_ticket(phep_tinh={"loai": "cao_hon", "muc_tieu_nguyen_van": "90", "phu_dinh": True})).get("phep_tinh")
check("neg with kind", _pt.get("phu_dinh") is True and _pt.get("loai") == "cao_hon" and _pt.get("muc_tieu") == 90.0, str(_pt))

# ---------------------------------------------------------------- invariance vs base snapshot
_t_no_sx = _ticket(doi_tuong=[{"nguyen_van": "LX02", "loai": "line"}])
del _t_no_sx["sap_xep"]
_INV = [
    ("inv base", _ticket()),
    ("inv oee line", _ticket(cong_cu="oee", chi_so=["oee"], chia_theo=["line"],
                             sap_xep={"chieu": "tang", "so_luong_nguyen_van": ""})),
    ("inv no sap_xep", _t_no_sx),
    ("inv calc", _ticket(phep_tinh={"loai": "cao_hon", "muc_tieu_nguyen_van": "90", "phu_dinh": False})),
    ("inv chart", _ticket(chia_theo=["process"], hien_thi={"ten_ma": "", "bieu_do": "cot", "an_cot": []})),
]
_onto = _ta._ontology_doc()
for _name, _t in _INV:
    _got = _ta.to_legacy_obj(copy.deepcopy(_t))
    _exp = copy.deepcopy(_got)
    _exp["khung"] = _khung_goc(copy.deepcopy(_t), _onto)
    check(_name, _got == _exp, str(_got))

# ---------------------------------------------------------------- kiem_khung keeps the count span (E574)
_leg = _ta.to_legacy_obj(_ticket(sap_xep={"chieu": "giam", "so_luong_nguyen_van": "top 4"}))
_k = _hc.kiem_khung(_leg, "top 4 machines with the longest downtime", {}) or {}
check("keep so_luong", _k.get("sap_xep", {}).get("so_luong_nguyen_van") == "top 4", str(_k))

print("TONG: %d dat, %d sai" % (OK, BAD))
print("%s — %d loi" % ("DAT" if BAD == 0 else "HONG", BAD))
sys.exit(1 if BAD else 0)

