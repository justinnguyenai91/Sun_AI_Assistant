# -*- coding: utf-8 -*-
"""Mo hinh mien (chu SP 22/10), P1 — nap tep khai tay B (app/config/mo_hinh_mien.yaml) va kiem no theo luoc do A
(app/config/luoc_do_mes.json, sinh boi app.dw.quet_luoc_do). Tai lieu: docs/mo-hinh-mien-20261022.md muc 2, 4, 5.2, 7.

  nap_b(duong_b=None, duong_a=None) -> dict   (ném MoHinhMienLoi neu B tham chieu loai / canh khong co trong A)
  sinh_kg_tree(b, node_source)       -> tuple KG_TREE sinh tu A + B (cung dang build_core.KG_TREE)
  sinh_kg_nha_may(b)                 -> {loai KG: cot nha may trong PK cua bang cha} (phia cha cua canh cay)
  sinh_node_source(b, khai)          -> KG_NODE_SOURCE: bang t_md_* lay cot id = PK trong A; bang ngoai t_md_* khai tay
  khoa_cac_bang(b, khai)             -> CATALOG_UNIQUE: bang t_md_* lay (id, nha may) = PK trong A

MHM-P2a vong 2: moi cot FK/PK cua cay to chuc (phia con lan phia cha) lay tu A theo CUNG mot luat (_mot_cot: dung mot
cot, giong nhau moi nha may) va phai nam trong `cot` cua A; khai tay cot cho bang t_md_* -> MoHinhMienLoi (hai nguon).

Ten loai trong B = ten bang A bo tien to t_md_. Chi doc file, khong DB.
"""
import json
import os

import yaml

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
    """{nha_may: {loai (bo t_md_): [cot] | None}} va {nha_may: {(cha, con): canh A}}. Cot None = A khong giu (ban
    quet_luoc_do truoc MHM-P2a)."""
    loai, canh = {}, {}
    for nm, d in a["nha_may"].items():
        loai[nm] = {t[len(TIEN_TO):]: v.get("cot") for t, v in d["loai_cap"].items() if t.startswith(TIEN_TO)}
        canh[nm] = {(e["cha"][len(TIEN_TO):], e["con"][len(TIEN_TO):]): e for e in d["canh"]
                    if e["cha"].startswith(TIEN_TO) and e["con"].startswith(TIEN_TO)}
    return loai, canh


def _mot_cot(theo_nm, muc, truong):
    """Truong cot `truong` cua mot muc A ({nha_may: [cot] | None}): phai la MOT cot va giong nhau o moi nha may (KG
    mot ban cho ca hai). MOT luat cho cot canh va cot PK. -> (cot, loi | None)."""
    thieu = [nm for nm, v in theo_nm.items() if v is None]
    if thieu:
        return None, ("%s: A (%s) khong giu %s — sinh lai A bang python -m app.dw.quet_luoc_do --json"
                      % (muc, ", ".join(thieu), truong))
    ds = list(theo_nm.values())
    if len(ds[0]) != 1 or any(v != ds[0] for v in ds):
        return None, ("%s: %s trong A khong duy nhat / khac giua nha may: %s"
                      % (muc, truong, ", ".join("%s %r" % kv for kv in theo_nm.items())))
    return ds[0][0], None


def _cot_canh_a(canh, cha, con, truong):
    """Cot `truong` ('cot' khoa fk | 'cot_nha_may' cua cha) cua canh cha -> con trong A (cot cua bang CON). -> (cot,
    loi | None)."""
    return _mot_cot({nm: canh[nm][(cha, con)].get(truong) for nm in sorted(canh)}, "canh %s -> %s" % (cha, con), truong)


def _thieu_cot(a, loai, cot, vai):
    """KG dung cot `cot` cua loai `loai` (vai tro `vai`) -> cot phai co trong `cot` cua loai o MOI nha may cua A."""
    thieu = [nm for nm, d in sorted(a["nha_may"].items())
             if cot not in ((d["loai_cap"].get(TIEN_TO + loai) or {}).get("cot") or [])]
    return "loai %s: cot %r (%s) khong co trong cot cua A (%s)" % (loai, cot, vai, ", ".join(thieu)) if thieu else None


def _cot_khoa_a(a, loai, truong):
    """Cot `truong` ('khoa' id | 'khoa_nha_may') cua PK bang t_md_<loai> trong A — PK la phia CHA cua moi FK tro toi
    bang nay (quet_luoc_do kiem). MOT cot, giong nhau o moi nha may, co trong `cot`. -> (cot, loi | None)."""
    theo_nm = {}
    for nm, d in sorted(a["nha_may"].items()):
        v = d["loai_cap"].get(TIEN_TO + loai)
        if v is None:
            return None, "bang %s%s khong co trong A (%s)" % (TIEN_TO, loai, nm)
        theo_nm[nm] = v.get(truong)
    cot, loi = _mot_cot(theo_nm, "loai %s" % loai, truong)
    return (None, loi) if loi else (cot, _thieu_cot(a, loai, cot, truong))


def _can(b, khoa, kieu):
    v = b.get(khoa)
    if not isinstance(v, kieu):
        raise MoHinhMienLoi("B thieu hoac sai kieu muc %r" % khoa)
    return v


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

    def loai_ok(ten, noi):
        for nm, tap in loai.items():
            if ten not in tap:
                loi.append("%s: loai %r khong co trong A (%s)" % (noi, ten, nm))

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
    chua_loai = {x for e in chua for x in e}

    ten = _can(b, "ten_loai", dict)
    for k, v in ten.items():
        loai_ok(k, "ten_loai")
        for ng in NGON_NGU:
            if not (isinstance(v, dict) and isinstance(v.get(ng), list) and v[ng]
                    and all(str(x).strip() for x in v[ng])):
                loi.append("ten_loai.%s thieu %s" % (k, ng))
    for k in sorted(chua_loai - set(ten)):
        loi.append("ten_loai thieu loai cua canh chua: %s" % k)

    for cs, v in _can(b, "chi_so", dict).items():
        for khoa in ("cap_thap_nhat", "cap_loc_api"):
            if not isinstance(v.get(khoa), list):
                loi.append("chi_so.%s.%s phai la danh sach" % (cs, khoa))
                continue
            for x in v[khoa]:
                loai_ok(x, "chi_so.%s.%s" % (cs, khoa))
        if not v.get("cap_thap_nhat"):
            loi.append("chi_so.%s khong khai cap thap nhat" % cs)
    for lu in _can(b, "luat", list):
        for x in lu.get("cap") or []:
            loai_ok(x, "luat.%s" % lu.get("ma"))

    hq = _can(b, "hq", dict)
    for ng in NGON_NGU:
        if not (isinstance(hq.get(ng), list) and hq[ng] and all(str(x).strip() for x in hq[ng])):
            loi.append("hq thieu %s" % ng)
    if not isinstance(hq.get("nha_may"), dict) or not hq["nha_may"]:
        loi.append("hq.nha_may rong")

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
        # MHM-P2a: cot ma nha may cua cha la luoc do -> chi lay tu A; B khai lai la hai nguon cho mot su that
        if "cot_nha_may_cha" in e:
            loi.append("kg.cay_to_chuc: %s -> %s khai tay cot_nha_may_cha — bo di, cot nay lay tu A (canh.cot_nha_may)"
                       % (e.get("cha"), e.get("con")))
    for k, v in _can(kg, "la_cuoi", dict).items():
        loai_ok(k, "kg.la_cuoi")
        for x in ([v.get("tu_cap_cha")] if v.get("tu_cap_cha") else []) + list(v.get("va_khong_co") or []):
            loai_ok(x, "kg.la_cuoi.%s" % k)
        if v.get("cot") is not None:
            for nm, tap in loai.items():
                if k not in tap:
                    continue
                if tap[k] is None:
                    loi.append("kg.la_cuoi.%s: A (%s) khong giu cot cua loai %s — sinh lai A" % (k, nm, k))
                elif v["cot"] not in tap[k]:
                    loi.append("kg.la_cuoi.%s: cot %r khong co trong A (%s)" % (k, v["cot"], nm))
    if set(_can(kg, "loai_tram", dict)) != {"may", "nguoi", "khong"}:
        loi.append("kg.loai_tram phai co dung may / nguoi / khong")
    if not loi:
        # Ca hai phia FK cua moi canh cay tu A, MOT cot, giong nhau o moi nha may, co trong `cot` cua bang:
        #   phia con — cot fk (cot cha trong bang con) va cot ma nha may cua cha trong bang con (canh A);
        #   phia cha — PK cua bang cha (id + cot nha may), cung la id / cot nha may cua nut do (MHM-P2a vong 2).
        b["_cot_fk"], b["_cot_nha_may_cha"], b["_id"], b["_nha_may"] = {}, {}, {}, {}
        for e in cay:
            k = (e["cha"], e["con"])
            for truong, dich in (("cot", "_cot_fk"), ("cot_nha_may", "_cot_nha_may_cha")):
                cot, l = _cot_canh_a(canh, e["cha"], e["con"], truong)
                l = l or _thieu_cot(a, e["con"], cot, "%s cua canh %s -> %s" % (truong, e["cha"], e["con"]))
                if l:
                    loi.append("kg.cay_to_chuc: " + l)
                else:
                    b[dich][k] = cot
        for loai in dict.fromkeys(x for e in cay for x in (e["cha"], e["con"])):
            for truong, dich in (("khoa", "_id"), ("khoa_nha_may", "_nha_may")):
                cot, l = _cot_khoa_a(a, loai, truong)
                if l:
                    loi.append("kg.cay_to_chuc: " + l)
                else:
                    b[dich][loai] = cot
        b["_a"] = a
    if loi:
        raise MoHinhMienLoi("mo_hinh_mien.yaml khong khop luoc do A:\n  " + "\n  ".join(loi))
    return b


def ten_kg(b, loai):
    return b["kg"]["ten_loai_kg"].get(loai, loai)


def sinh_kg_tree(b, node_source):
    """KG_TREE = (loai con, bang con, cot id con, cot fk cha trong con, cot nha may cha, loai cha, bang cha, cot id cha).
    MOI cot tu A (nap_b): cot fk / cot nha may cua cha trong con tu canh A, cot id con / cha tu PK trong A (MHM-P2a vong
    2); bang = t_md_ + loai. B chi chon canh nao vao cay. `node_source` (build_core.KG_NODE_SOURCE, sinh boi
    sinh_node_source) phai co nut va KHOP A — lech (khai tay rieng) thi loi, khong de hai nguon im lang."""
    ns = {x[0]: x for x in node_source}
    kq = []
    for e in b["kg"]["cay_to_chuc"]:
        c, p = ten_kg(b, e["con"]), ten_kg(b, e["cha"])
        for t, loai in ((c, e["con"]), (p, e["cha"])):
            if t not in ns:
                raise MoHinhMienLoi("loai KG %r khong co trong KG_NODE_SOURCE" % t)
            if ns[t][1:3] != ("public." + TIEN_TO + loai, b["_id"][loai]):
                raise MoHinhMienLoi("KG_NODE_SOURCE %r %r lech A (public.%s%s, id %s) — sinh bang sinh_node_source"
                                    % (t, ns[t][1:3], TIEN_TO, loai, b["_id"][loai]))
        k = (e["cha"], e["con"])
        kq.append((c, TIEN_TO + e["con"], b["_id"][e["con"]], b["_cot_fk"][k], b["_cot_nha_may_cha"][k], p,
                   TIEN_TO + e["cha"], b["_id"][e["cha"]]))
    return tuple(kq)


def sinh_kg_nha_may(b):
    """{loai KG: cot ma nha may trong PK cua bang nut} cho moi nut cay (tu A) — phia cha cua FK cay (_kg_edge_src_sql)."""
    return {ten_kg(b, loai): cot for loai, cot in b["_nha_may"].items()}


def _loi_nguon(ten, loi):
    if loi:
        raise MoHinhMienLoi("%s khong khop luoc do A:\n  %s" % (ten, "\n  ".join(loi)))


def sinh_node_source(b, khai):
    """KG_NODE_SOURCE tu phan khai tay `khai` = ((loai KG, bang, cot id | None, cot ma, cot ten, cot trang thai), ...).
    Bang public.t_md_* (A quet): cot id = PK trong A — khai tay (khac None) la hai nguon -> loi; cot ma / ten / trang
    thai khac 'NULL' phai co trong A. Bang ngoai t_md_* (A khong quet: t_partner_code, t_loss_cause, fact cua Sun):
    cot id khai tay, bat buoc."""
    loi, kq = [], []
    for loai_kg, bang, cot_id, *khac in khai:
        ten = bang.split(".", 1)[-1]
        if ten.startswith(TIEN_TO):
            loai = ten[len(TIEN_TO):]
            if cot_id is not None:
                loi.append("nut %s: khai tay cot id %r cho %s — hai nguon, cot id lay tu PK trong A" % (loai_kg, cot_id,
                                                                                                     ten))
            cot_id, l = _cot_khoa_a(b["_a"], loai, "khoa")
            if l:
                loi.append("nut %s: %s" % (loai_kg, l))
            else:
                loi += [x for x in (_thieu_cot(b["_a"], loai, c, "nut %s" % loai_kg) for c in khac if c != "NULL") if x]
        elif not cot_id:
            loi.append("nut %s: bang %s ngoai A (khong phai t_md_*) phai khai cot id" % (loai_kg, bang))
        kq.append((loai_kg, bang, cot_id) + tuple(khac))
    _loi_nguon("KG_NODE_SOURCE", loi)
    return tuple(kq)


def khoa_cac_bang(b, khai):
    """(bang, cot id, cot nha may) cua tung bang trong `khai`: ten bang t_md_* -> PK trong A; bang ngoai t_md_* (A
    khong quet) -> tuple (bang, cot id, cot nha may) khai tay. Khai tay khoa cho bang t_md_* = hai nguon -> loi."""
    loi, kq = [], []
    for x in khai:
        if isinstance(x, str):
            if not x.startswith(TIEN_TO):
                loi.append("%s: bang ngoai A (khong phai t_md_*) phai khai (bang, cot id, cot nha may)" % x)
                continue
            r = [_cot_khoa_a(b["_a"], x[len(TIEN_TO):], t) for t in ("khoa", "khoa_nha_may")]
            loi += [l for _c, l in r if l]
            kq.append((x, r[0][0], r[1][0]))
        elif x[0].startswith(TIEN_TO):
            loi.append("%s: khai tay khoa %r — hai nguon, khoa lay tu PK trong A" % (x[0], tuple(x[1:])))
        else:
            kq.append(tuple(x))
    _loi_nguon("CATALOG_UNIQUE", loi)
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
