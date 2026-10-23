# -*- coding: utf-8 -*-
"""Mo hinh mien (chu SP 22/10), P1 — nap tep khai tay B (app/config/mo_hinh_mien.yaml) va kiem no theo luoc do A
(app/config/luoc_do_mes.json, sinh boi app.dw.quet_luoc_do). Tai lieu: docs/mo-hinh-mien-20261022.md muc 2, 4, 5.2, 7.

  nap_b(duong_b=None, duong_a=None) -> dict   (nem MoHinhMienLoi neu B sai cau truc / tham chieu loai, canh khong co trong A)
  sinh_kg_tree(b, node_source)       -> tuple KG_TREE sinh tu A + B (cung dang build_core.KG_TREE)
  nha_may_hq(b)                      -> {nguon: ma} cua HQ = load_raw.LIVE tru quy tac loai tru trong B

Ten loai trong B = ten bang A bo tien to t_md_. Chi doc file, khong DB.

THIET KE (mot cho cho moi viec — tester vong 2 chi ra benh "quen mot cho"):
  * SCHEMA (duoi) la MOT khai bao duy nhat cho hinh dang cua B: moi muc co tap khoa cho phep va kieu tung khoa. Mot ham
    duyet chung (`_kiem`) dung no de (a) bao khoa la / sai kieu bang MoHinhMienLoi, (b) tu GOM moi gia tri co kieu LOAI
    (tap "loai B dung") va kiem no co trong A cua tung nha may. Khong co loi goi tay `loai_ok` o tung cho.
  * Moi loai B dung phai co ten vi / en / ko (kiem mot lan tren tap gom do).
  * Danh sach nha may cua HQ KHONG nam trong B: lay tu load_raw.LIVE roi tru quy tac `hq.bo_ma_nha_may`.
  * Goc cua cay 'chua' KHONG khai tay: la loai khong co cha 'chua'. `cap` cua luat phai thuoc mot cay do.
  * Cay to chuc cua KG (KG_TREE) KHONG khai lai cac canh: B chi khai goc + cot ma nha may cua tung cha; canh suy ra tu cac
    canh 'chua' (duyet sau tu goc), nen khong the lech vai_tro_canh.
  * YAML nap qua app/yaml_chat.nap_chat: khoa trung (moi do sau) la loi, khong "khoa sau thang".
  * RANH GIOI: bat bien "`cap` cua luat DUNG NGHIA tai lieu" (vd L2 khong co bin, L4 cap = shift_info) KHONG thuoc schema/loader
    (A va B khong noi duoc cay nao dung cho luat nao): thuoc lop test DOI CHIEU TAI LIEU (LUAT_CAP_DOC trong
    tests/test_mhm_p1_tester.py, chay tier 1). Loader chi bao dam cap nam trong MOT cay 'chua' co that.
"""
import fnmatch
import json
import os
import unicodedata

from app.dw import load_raw
from app.yaml_chat import YamlChatLoi, nap_chat

TIEN_TO = "t_md_"
CONFIG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config")
DUONG_A = os.path.join(CONFIG, "luoc_do_mes.json")
DUONG_B = os.path.join(CONFIG, "mo_hinh_mien.yaml")
NGON_NGU = ("ten_vi", "ten_en", "ten_ko")
VAI_TRO = ("chua", "phan_loai", "tham_chieu")
BANG_GIO_BAT_DAU = "t_md_factory_configuration"   # tai lieu muc 2.4 luat 4: gio bat dau ngay san xuat lay tu bang nay
LUAT_TRUC = "L4"                                  # luat khai hai truc ngay (tai lieu muc 2.4 / 8 cau 5)
TRUC_NGAY = ("san_xuat", "lich")


class MoHinhMienLoi(ValueError):
    """B tham chieu mot loai cap / canh khong co trong A, hoac B thieu / sai cau truc."""


# ---- SCHEMA: kieu = tuple. str / str_ne / bool / enum / bang_a / loai (gom) / loai_def (khong gom) / list / dict / obj ----
STR = ("str",)
STR_NE = ("str_ne",)
BOOL = ("bool",)
LOAI = ("loai",)             # mot ten LOAI cap B DUNG -> tu gom vao tap "loai B dung" (bat buoc co ten vi/en/ko)


def ENUM(*gt):
    return ("enum", gt)


def LIST(e, ne=False):
    return ("list", e, ne)


def DICT(k, v, ne=False):
    return ("dict", k, v, ne)


def OBJ(bat_buoc, tuy_chon=None):
    return ("obj", bat_buoc, tuy_chon or {})


_TEN = OBJ({ng: LIST(STR_NE, True) for ng in NGON_NGU})
_CANH = OBJ({"cha": LOAI, "con": LOAI})
_LOAI_TRAM = OBJ({"dieu_kien": STR_NE}, {"trang_thai": STR_NE})

SCHEMA = OBJ({
    "vai_tro_canh": OBJ({v: LIST(_CANH, True) for v in VAI_TRO}),
    "ten_loai": DICT(STR_NE, _TEN, True),   # khoa la ten loai: phai khop tap loai B dung (kiem o nap_b), nen khong gom
    "chi_so": DICT(STR_NE, OBJ({"cap_thap_nhat": LIST(LOAI, True), "cap_loc_api": LIST(LOAI)},
                               {"nguon": STR, "ghi_chu": STR, "can_kiem": BOOL}), True),
    "gop_len_cha": OBJ({"so_dem": ENUM("cong"), "ti_le": ENUM("tinh_lai_tu_tu_mau")}),
    "luat": LIST(OBJ({"ma": STR_NE, "cap": LIST(LOAI), "noi_dung": STR_NE}, {
        "truc": OBJ({
            "san_xuat": OBJ({"chi_so": LIST(STR_NE, True), "gio_bat_dau_tu": ("bang_a", BANG_GIO_BAT_DAU)}),
            "lich": OBJ({"chi_so": LIST(STR_NE, True)}, {"nhom_khac": LIST(STR_NE, True)}),
        }, {"khong_gan": LIST(STR_NE)})}), True),   # khong_gan: chi so khai ro la KHONG thuoc truc nao (tai lieu khong noi)
    "hq": OBJ({"ma": ENUM("HQ"), "bo_ma_nha_may": LIST(STR_NE, True), **{ng: LIST(STR_NE, True) for ng in NGON_NGU}}),   # KHONG co `nha_may`: lay tu load_raw.LIVE tru bo_ma_nha_may
    "kg": OBJ({
        "ten_loai_kg": DICT(LOAI, STR_NE),
        "to_chuc": OBJ({"goc": LOAI, "cot_nha_may_cha": DICT(LOAI, STR_NE, True)}),
        "la_cuoi": DICT(LOAI, OBJ({}, {"cot": STR_NE, "gia_tri": STR_NE, "tu_cap_cha": LOAI, "va_khong_co": LIST(LOAI)})),
        "loai_tram": OBJ({"may": _LOAI_TRAM, "nguoi": _LOAI_TRAM, "khong": _LOAI_TRAM}),
    }),
})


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


class _BoVoHinh:
    """Bang str.translate bo ky tu vo hinh theo LUAT Unicode, khong theo danh sach diem ma: moi ky tu loai Cf (dinh dang:
    ZWSP/ZWJ, BOM, soft hyphen, LRM/RLM, word joiner, dieu khien chieu...) + U+034F (CGJ, loai Mn nhung vo hinh). NFKC khong
    bo cac ky tu nay. LookupError = giu nguyen ky tu."""

    def __getitem__(self, cp):
        if cp == 0x034F or unicodedata.category(chr(cp)) == "Cf":
            return None
        raise LookupError(cp)


_BO_VO_HINH = _BoVoHinh()


def ten_chuan(x):
    """Dang so sanh cua mot ten hien thi: NFKC (gop NFC/NFD, ky tu tuong thich: full-width, NBSP, U+3000...) + bo ky tu rong 0
    (moi ky tu Unicode loai Cf + U+034F, xem _BoVoHinh) + gop moi doan khoang trang (Unicode) thanh MOT dau cach va cat hai dau + casefold (khong phan
    biet hoa thuong, ss/ß...). Ten chi khac nhau o khoang trang / ky tu vo hinh la MOT ten. MOT ham cho moi phep so sanh ten
    trong B. (Khong dung ra_soat.chuan_hoa vi no con bo dau cau -> se gop nham hai ten khac nhau.)
    THU TU la mot phan cua luat: bo vo hinh TRUOC (ky tu Cf chen giua chu va dau ket hop / giua jamo chan phep ghep NFC; NFKC
    khong bao gio sinh ra Cf) -> NFKC -> casefold -> NFKC lai (casefold khong dong voi NFKC: U+01F0, U+0390... casefold ra
    dang tach) => ham luy dang (ap dung hai lan = mot lan)."""
    return " ".join(unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", x.translate(_BO_VO_HINH)).casefold()).split())


def canh_to_chuc(b):
    """Cac canh cua cay to chuc KG = canh 'chua' duoi `kg.to_chuc.goc`, duyet sau tu goc (cha truoc con; anh em theo thu tu khai).
    -> list {cha, con, cot_nha_may_cha}. Thu tu khong phu thuoc thu tu khai cua `chua` giua cac nhanh khac nhau."""
    con_cua = {}
    for e in b["vai_tro_canh"]["chua"]:
        con_cua.setdefault(e["cha"], []).append(e["con"])
    tc, kq, cho, da = b["kg"]["to_chuc"], [], [b["kg"]["to_chuc"]["goc"]], set()
    while cho:
        x = cho.pop()
        if x in da:
            continue
        da.add(x)
        for c in con_cua.get(x, ()):
            kq.append({"cha": x, "con": c, "cot_nha_may_cha": tc["cot_nha_may_cha"].get(x)})
        cho.extend(reversed(con_cua.get(x, ())))
    return kq


def nha_may_hq(b):
    """Nha may cua HQ ao = nha may LIVE cua load_raw tru ma khop quy tac `hq.bo_ma_nha_may` (tai lieu muc 4)."""
    bo = b["hq"]["bo_ma_nha_may"]
    return {k: v for k, v in load_raw.LIVE.items() if not any(fnmatch.fnmatchcase(v, p) for p in bo)}


class _Kiem:
    """Duyet B theo SCHEMA: ghi loi vao `loi`, gom loai B dung vao `dung`. Khong bao gio nem ngoai le ngoai MoHinhMienLoi."""

    def __init__(self, loai_a):
        self.loai_a = loai_a
        self.loi = []
        self.dung = set()

    def __call__(self, v, k, duong):
        loai = k[0]
        if loai == "obj":
            return self._obj(v, k, duong)
        if loai == "list":
            if not isinstance(v, list):
                return self.loi.append("%s phai la danh sach" % duong)
            if k[2] and not v:
                self.loi.append("%s khong duoc rong" % duong)
            for i, x in enumerate(v):
                self(x, k[1], "%s[%d]" % (duong, i))
        elif loai == "dict":
            if not isinstance(v, dict):
                return self.loi.append("%s phai la dict" % duong)
            if k[3] and not v:
                self.loi.append("%s khong duoc rong" % duong)
            for kk, vv in v.items():
                self(kk, k[1], "%s.<khoa %r>" % (duong, kk))
                self(vv, k[2], "%s.%s" % (duong, kk))
        elif loai == "str":
            if not isinstance(v, str):
                self.loi.append("%s phai la chuoi" % duong)
        elif loai == "str_ne":
            if not isinstance(v, str) or not v.strip():
                self.loi.append("%s phai la chuoi khong rong" % duong)
        elif loai == "bool":
            if not isinstance(v, bool):
                self.loi.append("%s phai la true / false" % duong)
        elif loai == "enum":
            if not isinstance(v, str) or v not in k[1]:
                self.loi.append("%s phai la mot trong %s" % (duong, list(k[1])))
        elif loai == "bang_a":   # bang t_md_* phai la DUNG bang tai lieu neu va co trong A cua MOI nha may
            if v != k[1]:
                self.loi.append("%s phai la %s (bang tai lieu neu), khong phai %r" % (duong, k[1], v))
            elif any(v[len(TIEN_TO):] not in tap for tap in self.loai_a.values()):
                for nm, tap in self.loai_a.items():
                    if v[len(TIEN_TO):] not in tap:
                        self.loi.append("%s: bang %r khong co trong A (%s)" % (duong, v, nm))
        elif loai == "loai":
            if not isinstance(v, str) or not v.strip():
                return self.loi.append("%s phai la ten loai cap (chuoi khong rong)" % duong)
            self.dung.add(v)
            for nm, tap in self.loai_a.items():
                if v not in tap:
                    self.loi.append("%s: loai %r khong co trong A (%s)" % (duong, v, nm))
        else:  # pragma: no cover
            raise AssertionError("kieu schema la: %r" % (k,))

    def _obj(self, v, k, duong):
        bat_buoc, tuy_chon = k[1], k[2]
        if not isinstance(v, dict):
            return self.loi.append("%s phai la dict co khoa %s" % (duong, sorted(bat_buoc)))
        for kk in v:
            if kk not in bat_buoc and kk not in tuy_chon:
                self.loi.append("%s.%s: khoa la (cho phep: %s)" % (duong, kk, sorted(set(bat_buoc) | set(tuy_chon))))
        for kk, kieu in bat_buoc.items():
            if kk not in v:
                self.loi.append("%s thieu khoa %s" % (duong, kk))
            else:
                self(v[kk], kieu, "%s.%s" % (duong, kk) if duong else kk)
        for kk, kieu in tuy_chon.items():
            if kk in v:
                self(v[kk], kieu, "%s.%s" % (duong, kk) if duong else kk)


def _cay_chua(chua):
    """Tu cac canh 'chua' -> (cha_cua, con_cua, goc, cay_cua): moi loai co cha 'chua' thi khong phai goc; cay_cua[x] = goc."""
    cha_cua, con_cua = {}, {}
    for cha, con in chua:
        cha_cua.setdefault(con, []).append(cha)
        con_cua.setdefault(cha, []).append(con)
    nut = {x for e in chua for x in e}
    goc = sorted(x for x in nut if x not in cha_cua)
    cay_cua = {}
    for g in goc:
        cho = [g]
        while cho:
            x = cho.pop()
            if x not in cay_cua:
                cay_cua[x] = g
                cho.extend(con_cua.get(x, ()))
    return cha_cua, goc, cay_cua


def nap_b(duong_b=None, duong_a=None):
    """Nap B, kiem hinh dang theo SCHEMA va moi tham chieu loai cap / canh voi A cua TUNG nha may.
    Loi -> MoHinhMienLoi (liet ke het trong mot pha)."""
    with open(duong_b or DUONG_B, encoding="utf-8") as f:
        try:
            b = nap_chat(f)
        except YamlChatLoi as e:            # hop dong loi cua loader (mot lop): trung khoa, cu phap, ma hoa
            raise MoHinhMienLoi("mo_hinh_mien.yaml %s (%s): %s" % (e.loai, f.name, e)) from e
    if not isinstance(b, dict):
        raise MoHinhMienLoi("B rong hoac khong phai dict")
    a = nap_a(duong_a)
    loai, canh = _loai_a(a)
    if set(a["nha_may"]) != set(load_raw.LIVE):
        raise MoHinhMienLoi("A co nha may %s nhung load_raw.LIVE la %s" % (sorted(a["nha_may"]), sorted(load_raw.LIVE)))

    # ---- pha 1: hinh dang + loai co trong A + ten cho MOI loai dung (tap loai dung do SCHEMA tu gom) ----
    kiem = _Kiem(loai)
    kiem(b, SCHEMA, "")
    ten = b.get("ten_loai")
    if isinstance(ten, dict):
        for k in sorted(kiem.dung - set(ten), key=str):
            kiem.loi.append("ten_loai thieu loai B dung: %s" % k)
        for k in sorted(set(ten) - kiem.dung, key=str):   # ten khong loai nao dung = cau hinh chet / troi lech
            kiem.loi.append("ten_loai co ten cho loai B khong dung o dau: %s" % k)
    if kiem.loi:
        raise MoHinhMienLoi("mo_hinh_mien.yaml khong khop luoc do A / schema:\n  " + "\n  ".join(kiem.loi))

    # ---- pha 2: ngu nghia (du lieu da dung hinh dang) ----
    loi = []

    def canh_ok(cha, con, noi):
        for nm, tap in canh.items():
            if (cha, con) not in tap:
                loi.append("%s: canh %s -> %s khong co trong A (%s)" % (noi, cha, con, nm))

    vt = b["vai_tro_canh"]
    da_khai = {}
    for vai in VAI_TRO:
        for e in vt[vai]:
            k = (e["cha"], e["con"])
            canh_ok(k[0], k[1], "vai_tro_canh.%s" % vai)
            if k in da_khai:
                loi.append("vai_tro_canh: canh %s -> %s khai hai lan (%s va %s); moi canh chi mot vai tro"
                           % (k[0], k[1], da_khai[k], vai))
            da_khai.setdefault(k, vai)
    chua = {(e["cha"], e["con"]) for e in vt["chua"]}
    cha_cua, goc, cay_cua = _cay_chua(chua)
    for con, chas in sorted(cha_cua.items()):
        if len(chas) > 1:
            loi.append("vai_tro_canh.chua: loai %s co %d cha 'chua' (%s); cong don chi dung khi moi loai co mot cha"
                       % (con, len(chas), ", ".join(sorted(chas))))

    # luat: ma duy nhat; cap thuoc mot cay 'chua' (goc suy ra tu canh, khong khai tay)
    luat = b["luat"]
    ma_luat = [lu["ma"] for lu in luat]
    for ma in sorted({m for m in ma_luat if ma_luat.count(m) > 1}):
        loi.append("luat: ma %s khai %d lan" % (ma, ma_luat.count(ma)))
    for lu in luat:
        for x in lu["cap"]:
            if x not in cay_cua:
                loi.append("luat.%s: cap %s khong thuoc cay 'chua' nao (cay: goc %s)" % (lu["ma"], x, goc))

    # truc ngay: luat L4 phai khai; moi chi so thuoc dung mot truc hoac khai 'khong_gan'
    l4 = [lu for lu in luat if lu["ma"] == LUAT_TRUC]
    if not l4 or "truc" not in l4[0]:
        loi.append("luat.%s phai co mat va khai `truc` (hai truc ngay %s)" % (LUAT_TRUC, "/".join(TRUC_NGAY)))
    else:
        truc = l4[0]["truc"]
        o_dau = {}
        for t, cs in [(t, truc[t]["chi_so"]) for t in TRUC_NGAY] + [("khong_gan", truc.get("khong_gan", []))]:
            for x in cs:
                if x not in b["chi_so"]:
                    loi.append("luat.%s.truc.%s: chi so %r khong co trong chi_so cua B" % (LUAT_TRUC, t, x))
                if x in o_dau:
                    loi.append("luat.%s.truc: chi so %s o ca %s va %s" % (LUAT_TRUC, x, o_dau[x], t))
                o_dau.setdefault(x, t)
        for x in sorted(set(b["chi_so"]) - set(o_dau)):
            loi.append("luat.%s.truc: chi so %s chua gan truc (khai vao san_xuat / lich hoac khong_gan)" % (LUAT_TRUC, x))

    # ten: khong hai loai chung mot ten (tung ngon ngu)
    for ng in NGON_NGU:
        dem = {}
        for k, v in b["ten_loai"].items():
            for x in v[ng]:
                dem.setdefault(ten_chuan(x), set()).add(k)
        for x, ks in sorted(dem.items()):
            if len(ks) > 1:
                loi.append("ten_loai: %s %r trung giua cac loai %s" % (ng, x, sorted(ks)))

    # HQ: quy tac loai tru khong duoc loai het nha may
    if not nha_may_hq(b):
        loi.append("hq.bo_ma_nha_may %r loai het nha may LIVE %r" % (b["hq"]["bo_ma_nha_may"], load_raw.LIVE))

    # kg.to_chuc: goc phai la goc cay 'chua'; cot ma nha may khai dung cho MOI loai la cha cua cay (khong thieu, khong thua)
    tc = b["kg"]["to_chuc"]
    if tc["goc"] not in goc:
        loi.append("kg.to_chuc.goc %r khong phai goc cay 'chua' (goc: %s)" % (tc["goc"], goc))
    else:
        cay = canh_to_chuc(b)
        if not cay:
            loi.append("kg.to_chuc.goc %r khong co canh 'chua' nao" % tc["goc"])
        cha_cay = {e["cha"] for e in cay}
        for x in sorted(cha_cay - set(tc["cot_nha_may_cha"])):
            loi.append("kg.to_chuc.cot_nha_may_cha thieu cot cua cha %s (canh %s)" % (
                x, ", ".join("%s -> %s" % (e["cha"], e["con"]) for e in cay if e["cha"] == x)))
        for x in sorted(set(tc["cot_nha_may_cha"]) - cha_cay):
            loi.append("kg.to_chuc.cot_nha_may_cha co %s khong la cha cua canh 'chua' nao trong cay goc %s" % (x, tc["goc"]))
    if loi:
        raise MoHinhMienLoi("mo_hinh_mien.yaml khong khop luoc do A / schema:\n  " + "\n  ".join(loi))

    # A cua moi nha may: khoa fk cua canh chua phai la MOT cot (de dung lam cot cha trong KG_TREE)
    b["_cot_fk"] = {}
    for e in canh_to_chuc(b):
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
    for e in canh_to_chuc(b):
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
        "hq": {"ma": hq["ma"], "nha_may": tuple(nha_may_hq(b).values()), "bo": tuple(hq["bo_ma_nha_may"]),
               **{k: tuple(hq[k]) for k in NGON_NGU}},
        "la_cuoi": {ten_kg(b, k): dict(v) for k, v in b["kg"]["la_cuoi"].items()},
        "loai_tram": {k: dict(v) for k, v in b["kg"]["loai_tram"].items()},
    }
