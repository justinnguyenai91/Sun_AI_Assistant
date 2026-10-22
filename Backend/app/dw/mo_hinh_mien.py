# -*- coding: utf-8 -*-
"""Mo hinh mien (chu SP 22/10), P1 — nap tep khai tay B (app/config/mo_hinh_mien.yaml) va kiem no theo luoc do A
(app/config/luoc_do_mes.json, sinh boi app.dw.quet_luoc_do). Tai lieu: docs/mo-hinh-mien-20261022.md muc 2, 4, 5.2, 7.

  nap_b(duong_b=None, duong_a=None) -> dict   (ném MoHinhMienLoi neu B tham chieu loai / canh khong co trong A)
  sinh_kg_tree(b, a, node_source)    -> tuple KG_TREE sinh tu A + B (cung dang build_core.KG_TREE)

Ten loai trong B = ten bang A bo tien to t_md_. Chi doc file, khong DB.
"""
import json
import os

import yaml

from app.dw import load_raw

TIEN_TO = "t_md_"
CONFIG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config")
DUONG_A = os.path.join(CONFIG, "luoc_do_mes.json")
DUONG_B = os.path.join(CONFIG, "mo_hinh_mien.yaml")
NGON_NGU = ("ten_vi", "ten_en", "ten_ko")
VAI_TRO = ("chua", "phan_loai", "tham_chieu")


class MoHinhMienLoi(ValueError):
    """B tham chieu mot loai cap / canh khong co trong A, hoac B thieu / sai cau truc."""


def nap_a(duong_a=None):
    with open(duong_a or DUONG_A, encoding="utf-8") as f:
        return json.load(f)


def _loai_a(a):
    """{nha_may: {loai (bo t_md_)}} va {nha_may: {(cha, con): [cot]}}."""
    loai, canh = {}, {}
    for nm, d in a["nha_may"].items():
        loai[nm] = {t[len(TIEN_TO):] for t in d["loai_cap"] if t.startswith(TIEN_TO)}
        canh[nm] = {(e["cha"][len(TIEN_TO):], e["con"][len(TIEN_TO):]): e["cot"] for e in d["canh"]
                    if e["cha"].startswith(TIEN_TO) and e["con"].startswith(TIEN_TO)}
    return loai, canh


def _can(b, khoa, kieu):
    v = b.get(khoa)
    if not isinstance(v, kieu):
        raise MoHinhMienLoi("B thieu hoac sai kieu muc %r" % khoa)
    return v


def _kiem_truc(lu, chi_so, loai, loi):
    """Luat L4: hai truc ngay (san_xuat 06:00, lich 00:00); chi so thuoc dung mot truc va co trong chi_so cua B."""
    ma = lu.get("ma")
    truc = lu.get("truc")
    if not isinstance(truc, dict) or set(truc) != {"san_xuat", "lich"}:
        loi.append("luat.%s phai khai `truc` voi dung hai truc san_xuat / lich" % ma)
        return
    thay = {}
    for t, v in truc.items():
        cs = v.get("chi_so") if isinstance(v, dict) else None
        if not isinstance(cs, list) or not cs:
            loi.append("luat.%s.truc.%s thieu danh sach chi_so" % (ma, t))
            continue
        for x in cs:
            if x not in chi_so:
                loi.append("luat.%s.truc.%s: chi so %r khong co trong chi_so cua B" % (ma, t, x))
            if x in thay and thay[x] != t:
                loi.append("luat.%s.truc: chi so %s o ca hai truc" % (ma, x))
            thay.setdefault(x, t)
    nguon = truc["san_xuat"].get("gio_bat_dau_tu") if isinstance(truc["san_xuat"], dict) else None
    if not nguon or any(not nguon.startswith(TIEN_TO) or nguon[len(TIEN_TO):] not in tap for tap in loai.values()):
        loi.append("luat.%s.truc.san_xuat.gio_bat_dau_tu %r khong phai bang t_md_* co trong A" % (ma, nguon))


def nap_b(duong_b=None, duong_a=None):
    """Nap B va kiem moi tham chieu loai cap / canh voi A cua TUNG nha may. Loi -> MoHinhMienLoi (liet ke het)."""
    with open(duong_b or DUONG_B, encoding="utf-8") as f:
        b = yaml.safe_load(f)
    if not isinstance(b, dict):
        raise MoHinhMienLoi("B rong hoac khong phai dict")
    a = nap_a(duong_a)
    loai, canh = _loai_a(a)
    if not loai:
        raise MoHinhMienLoi("A khong co nha may nao")
    loi = []
    dung = set()   # MOI loai cap ma B nhac toi o bat ky dau (chi qua loai_ok) -> bat buoc co ten vi/en/ko

    def co_trong_a(ten, noi):
        for nm, tap in loai.items():
            if ten not in tap:
                loi.append("%s: loai %r khong co trong A (%s)" % (noi, ten, nm))

    def loai_ok(ten, noi):
        dung.add(ten)
        co_trong_a(ten, noi)

    def canh_ok(cha, con, noi):
        loai_ok(cha, noi)
        loai_ok(con, noi)
        for nm, tap in canh.items():
            if (cha, con) not in tap:
                loi.append("%s: canh %s -> %s khong co trong A (%s)" % (noi, cha, con, nm))

    vt = _can(b, "vai_tro_canh", dict)
    for vai in VAI_TRO:
        for e in _can(vt, vai, list):
            canh_ok(e.get("cha"), e.get("con"), "vai_tro_canh.%s" % vai)
    chua = {(e["cha"], e["con"]) for e in vt["chua"]}
    da_khai = {}
    for vai in VAI_TRO:
        for e in vt[vai]:
            k = (e.get("cha"), e.get("con"))
            if k in da_khai:
                loi.append("vai_tro_canh: canh %s -> %s khai hai lan (%s va %s); moi canh chi mot vai tro"
                           % (k[0], k[1], da_khai[k], vai))
            da_khai.setdefault(k, vai)
    con_cua = {}   # cay 'chua': cha -> {con}
    for cha, con in chua:
        con_cua.setdefault(cha, set()).add(con)

    def trong_cay(goc):
        thay, cho = set(), list(goc)
        while cho:
            x = cho.pop()
            if x not in thay:
                thay.add(x)
                cho.extend(con_cua.get(x, ()))
        return thay

    ten = _can(b, "ten_loai", dict)
    for k, v in ten.items():
        co_trong_a(k, "ten_loai")
        for ng in NGON_NGU:
            if not (isinstance(v, dict) and isinstance(v.get(ng), list) and v[ng]
                    and all(str(x).strip() for x in v[ng])):
                loi.append("ten_loai.%s thieu %s" % (k, ng))
    for cs, v in _can(b, "chi_so", dict).items():
        for khoa in ("cap_thap_nhat", "cap_loc_api"):
            if not isinstance(v.get(khoa), list):
                loi.append("chi_so.%s.%s phai la danh sach" % (cs, khoa))
                continue
            for x in v[khoa]:
                loai_ok(x, "chi_so.%s.%s" % (cs, khoa))
        if not v.get("cap_thap_nhat"):
            loi.append("chi_so.%s khong khai cap thap nhat" % cs)
    luat = _can(b, "luat", list)
    for lu in luat:
        ma = lu.get("ma")
        cap = lu.get("cap") or []
        for x in cap:
            loai_ok(x, "luat.%s" % ma)
        if cap:   # `cap` dung nghia: luat khai cay no noi toi, moi cap nam trong cay do (canh 'chua')
            goc = lu.get("cay")
            if not isinstance(goc, list) or not goc:
                loi.append("luat.%s co cap nhung thieu `cay` (goc cay 'chua' luat noi toi)" % ma)
            else:
                for x in goc:
                    loai_ok(x, "luat.%s.cay" % ma)
                ngoai = [x for x in cap if x not in trong_cay(goc)]
                if ngoai:
                    loi.append("luat.%s: cap %s khong nam trong cay %s (canh 'chua')" % (ma, ngoai, goc))
        if "truc" in lu or ma == "L4":
            _kiem_truc(lu, b.get("chi_so") or {}, loai, loi)

    hq = _can(b, "hq", dict)
    for ng in NGON_NGU:
        if not (isinstance(hq.get(ng), list) and hq[ng] and all(str(x).strip() for x in hq[ng])):
            loi.append("hq thieu %s" % ng)
    if not isinstance(hq.get("nha_may"), dict) or not hq["nha_may"]:
        loi.append("hq.nha_may rong")
    elif hq["nha_may"] != load_raw.LIVE:   # tai lieu muc 4: HQ = FAC01 + DJVN1, bo *_CLOUD = tap nha may LIVE cua load_raw
        loi.append("hq.nha_may %r khac nha may LIVE cua load_raw %r (HQ = FAC01 + DJVN1, bo *_CLOUD)"
                   % (hq["nha_may"], load_raw.LIVE))

    kg = _can(b, "kg", dict)
    for k, v in _can(kg, "ten_loai_kg", dict).items():
        loai_ok(k, "kg.ten_loai_kg")
        if not v:
            loi.append("kg.ten_loai_kg.%s rong" % k)
    cay = _can(kg, "cay_to_chuc", list)
    for e in cay:
        canh_ok(e.get("cha"), e.get("con"), "kg.cay_to_chuc")
        if (e.get("cha"), e.get("con")) not in chua:
            loi.append("kg.cay_to_chuc: %s -> %s khong phai canh 'chua' trong vai_tro_canh" % (e.get("cha"), e.get("con")))
        if not e.get("cot_nha_may_cha"):
            loi.append("kg.cay_to_chuc: %s -> %s thieu cot_nha_may_cha" % (e.get("cha"), e.get("con")))
    for k, v in _can(kg, "la_cuoi", dict).items():
        loai_ok(k, "kg.la_cuoi")
        for x in ([v.get("tu_cap_cha")] if v.get("tu_cap_cha") else []) + list(v.get("va_khong_co") or []):
            loai_ok(x, "kg.la_cuoi.%s" % k)
    if set(_can(kg, "loai_tram", dict)) != {"may", "nguoi", "khong"}:
        loi.append("kg.loai_tram phai co dung may / nguoi / khong")
    for k in sorted(dung - set(ten), key=str):
        loi.append("ten_loai thieu loai B dung: %s" % k)
    if loi:
        raise MoHinhMienLoi("mo_hinh_mien.yaml khong khop luoc do A:\n  " + "\n  ".join(loi))
    # A cua moi nha may: khoa fk cua canh chua phai la MOT cot (de dung lam cot cha trong KG_TREE)
    b["_cot_fk"] = {}
    for e in cay:
        cot = canh[sorted(canh)[0]][(e["cha"], e["con"])]
        if len(cot) != 1 or any(canh[nm][(e["cha"], e["con"])] != cot for nm in canh):
            raise MoHinhMienLoi("canh %s -> %s: cot fk khong duy nhat / khac giua nha may: %r"
                                % (e["cha"], e["con"], [canh[nm][(e["cha"], e["con"])] for nm in sorted(canh)]))
        b["_cot_fk"][(e["cha"], e["con"])] = cot[0]
    return b


def ten_kg(b, loai):
    return b["kg"]["ten_loai_kg"].get(loai, loai)


def sinh_kg_tree(b, node_source):
    """KG_TREE = (loai con, bang con, cot id con, cot fk cha trong con, cot nha may cha, loai cha, bang cha, cot id cha).
    Loai/bang/cot id lay tu `node_source` (build_core.KG_NODE_SOURCE: 1 cho khai id cua moi nut); cot fk lay tu A;
    cot ma nha may cua cha lay tu B (A khong giu)."""
    ns = {x[0]: x for x in node_source}
    kq = []
    for e in b["kg"]["cay_to_chuc"]:
        c, p = ten_kg(b, e["con"]), ten_kg(b, e["cha"])
        for t in (c, p):
            if t not in ns:
                raise MoHinhMienLoi("loai KG %r khong co trong KG_NODE_SOURCE" % t)
        bang = lambda t: ns[t][1].split(".", 1)[-1]  # noqa: E731
        kq.append((c, bang(c), ns[c][2], b["_cot_fk"][(e["cha"], e["con"])], e["cot_nha_may_cha"], p, bang(p), ns[p][2]))
    return tuple(kq)


def sinh_kg_them(b):
    """Phan KG them o P1 (khong doi SQL dung KG): HQ ao, co la_cuoi, loai tram."""
    hq = b["hq"]
    return {
        "hq": {"ma": hq["ma"], "nha_may": tuple(hq["nha_may"].values()), "bo": tuple(hq.get("bo_ma_nha_may") or ()),
               **{k: tuple(hq[k]) for k in NGON_NGU}},
        "la_cuoi": {ten_kg(b, k): dict(v) for k, v in b["kg"]["la_cuoi"].items()},
        "loai_tram": {k: dict(v) for k, v in b["kg"]["loai_tram"].items()},
    }
