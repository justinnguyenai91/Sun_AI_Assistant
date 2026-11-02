# -*- coding: utf-8 -*-
"""Mo hinh mien (chu SP 22/10), P1 — nap tep khai tay B (app/config/mo_hinh_mien.yaml) va kiem no theo luoc do A
(app/config/luoc_do_mes.json, sinh boi app.dw.quet_luoc_do). Tai lieu: docs/mo-hinh-mien-20261022.md muc 2, 4, 5.2, 7.

  nap_b(duong_b=None, duong_a=None) -> dict   (nem MoHinhMienLoi neu B sai cau truc / tham chieu loai, canh khong co trong A)
  sinh_kg_tree(b, node_source)       -> tuple KG_TREE sinh tu A + B (cung dang build_core.KG_TREE)
  nha_may_hq(b)                      -> {nguon: ma} cua HQ = load_raw.LIVE tru quy tac loai tru trong B
  sinh_kg_nha_may(b)                 -> {loai KG: cot nha may trong PK cua bang cha} (phia cha cua canh cay)
  sinh_node_source(b, khai)          -> KG_NODE_SOURCE: bang t_md_* lay cot id = PK trong A; bang ngoai t_md_* khai tay
  khoa_cac_bang(b, khai)             -> CATALOG_UNIQUE: bang t_md_* lay (id, nha may) = PK trong A

MHM-P2a: moi cot FK/PK cua cay to chuc (phia con lan phia cha) lay tu A theo CUNG mot luat (_mot_cot: dung mot cot,
giong nhau moi nha may) va phai nam trong `cot` cua A; khai tay cot cho bang t_md_* -> MoHinhMienLoi (hai nguon).

Ten loai trong B = ten bang A bo tien to t_md_. Chi doc file, khong DB.

THIET KE (mot cho cho moi viec — tester vong 2 chi ra benh "quen mot cho"):
  * SCHEMA (duoi) la MOT khai bao duy nhat cho hinh dang cua B: moi muc co tap khoa cho phep va kieu tung khoa. Mot ham
    duyet chung (`_kiem`) dung no de (a) bao khoa la / sai kieu bang MoHinhMienLoi, (b) tu GOM moi gia tri co kieu LOAI
    (tap "loai B dung") va kiem no co trong A cua tung nha may. Khong co loi goi tay `loai_ok` o tung cho.
  * Moi loai B dung phai co ten vi / en / ko (kiem mot lan tren tap gom do).
  * Danh sach nha may cua HQ KHONG nam trong B: lay tu load_raw.LIVE roi tru quy tac `hq.bo_ma_nha_may`.
  * Goc cua cay 'chua' KHONG khai tay: la loai khong co cha 'chua'. `cap` cua luat phai thuoc mot cay do.
  * Cay to chuc cua KG (KG_TREE) KHONG khai lai cac canh: B chi khai goc; canh suy ra tu cac canh 'chua' (duyet sau tu
    goc), nen khong the lech vai_tro_canh. Moi COT cua canh (fk, ma nha may cua cha, PK cua cha / con) la luoc do -> chi lay
    tu A (MHM-P2a); B khong co cho khai cot (SCHEMA khong co khoa do -> khai la "khoa la").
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
# MHM-P2b1: quy uoc dat cot cua MES cho bang danh muc t_md_*: ma / ten / trang thai. Loai khac quy uoc khai ngoai le o
# kg.cot_nut cua B (vd work_form: work_form_no / work_form_name). Day la quy uoc cua MES, khong phai danh sach bang.
COT_NUT_QUY_UOC = {"ma": "i_code", "ten": "i_name", "trang_thai": "i_state"}
KHONG_COT = "NULL"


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
                               {"nguon": STR, "ghi_chu": STR, "can_kiem": BOOL, "metrics": LIST(STR_NE)}), True), 
    "gop_len_cha": OBJ({"so_dem": ENUM("cong"), "ti_le": ENUM("tinh_lai_tu_tu_mau")}),
    "luat": LIST(OBJ({"ma": STR_NE, "cap": LIST(LOAI), "noi_dung": STR_NE}, {
        "truc": OBJ({
            "san_xuat": OBJ({"chi_so": LIST(STR_NE, True), "gio_bat_dau_tu": ("bang_a", BANG_GIO_BAT_DAU)}),
            "lich": OBJ({"chi_so": LIST(STR_NE, True)}, {"nhom_khac": LIST(STR_NE, True)}),
        }, {"khong_gan": LIST(STR_NE)})}), True),   # khong_gan: chi so khai ro la KHONG thuoc truc nao (tai lieu khong noi)
    "hq": OBJ({"ma": ENUM("HQ"), "bo_ma_nha_may": LIST(STR_NE, True), **{ng: LIST(STR_NE, True) for ng in NGON_NGU}}),   # KHONG co `nha_may`: lay tu load_raw.LIVE tru bo_ma_nha_may
    "kg": OBJ({
        "ten_loai_kg": DICT(LOAI, STR_NE),
        "to_chuc": OBJ({"goc": LOAI}),   # MHM-P2a: cot ma nha may cua cha lay tu A (canh.cot_nha_may), khong khai o B
        # MHM-P2b1: vai tro nao cua vai_tro_canh thanh canh KG (rel = ten vai tro) va walk co di qua rel do khong. Canh KG
        # = MOI canh B co vai tro khai o day (goc suy tu canh, khong khai cay / goc); vai tro khong khai (tham_chieu) khong vao KG.
        "rel": DICT(ENUM(*VAI_TRO), OBJ({"di_walk": BOOL}), True),
        # MHM-P2b1: cot ma / ten / trang thai cua nut loai MOI theo quy uoc MES (COT_NUT_QUY_UOC); loai nao khac quy uoc
        # thi khai NGOAI LE o day ("NULL" = khong co cot do). nap_b kiem cot co trong A; trung quy uoc = khai thua -> loi.
        "cot_nut": DICT(LOAI, OBJ({}, {v: STR_NE for v in ("ma", "ten", "trang_thai")})),
        "la_cuoi": DICT(LOAI, OBJ({}, {"cot": STR_NE, "gia_tri": STR_NE, "tu_cap_cha": LOAI, "va_khong_co": LIST(LOAI)})),
        "loai_tram": OBJ({"may": _LOAI_TRAM, "nguoi": _LOAI_TRAM, "khong": _LOAI_TRAM}),
    }),
}, {"unmapped": LIST(STR_NE)})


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
        # Regenerate A with: python -m app.dw.quet_luoc_do --json
        return None, ("%s: A (%s) missing %s" % (muc, ", ".join(thieu), truong))
    ds = list(theo_nm.values())
    if len(ds[0]) != 1 or any(v != ds[0] for v in ds):
        return None, ("%s: %s non-unique across factories: %s"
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
    return "type %s: column %r (%s) missing in A (%s)" % (loai, cot, vai, ", ".join(thieu)) if thieu else None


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


class _BoVoHinh:
    """Bang str.translate bo ky tu vo hinh theo LUAT Unicode, khong theo danh sach diem ma: moi ky tu loai Cf (dinh dang:
    ZWSP/ZWJ, BOM, soft hyphen, LRM/RLM, word joiner, dieu khien chieu...) + U+034F (CGJ, loai Mn nhung vo hinh). NFKC khong
    bo cac ky tu nay. LookupError = giu nguyen ky tu."""

    def __getitem__(self, cp):
        if cp == 0x034F or unicodedata.category(chr(cp)) == "Cf":
            return None
        raise LookupError(cp)


_BO_VO_HINH = _BoVoHinh()


def ten_chuan(x, strip_diacritics=False):
    """Dang so sanh cua mot ten hien thi: NFKC (gop NFC/NFD, ky tu tuong thich: full-width, NBSP, U+3000...) + bo ky tu rong 0
    (moi ky tu Unicode loai Cf + U+034F, xem _BoVoHinh) + gop moi doan khoang trang (Unicode) thanh MOT dau cach va cat hai dau + casefold (khong phan
    biet hoa thuong, ss/ß...). Ten chi khac nhau o khoang trang / ky tu vo hinh la MOT ten. MOT ham cho moi phep so sanh ten
    trong B. (Khong dung ra_soat.chuan_hoa vi no con bo dau cau -> se gop nham hai ten khac nhau.)
    THU TU la mot phan cua luat: bo vo hinh TRUOC (ky tu Cf chen giua chu va dau ket hop / giua jamo chan phep ghep NFC; NFKC
    khong bao gio sinh ra Cf) -> NFKC -> casefold -> NFKC lai (casefold khong dong voi NFKC: U+01F0, U+0390... casefold ra
    dang tach) => ham luy dang (ap dung hai lan = mot lan).
    With strip_diacritics=True the input is first stripped of diacritics (NFD, drop every combining mark; the letter with
    stroke maps to plain d first) and then goes through the standard pipeline above, so a name typed without
    diacritics compares equal to the accented name. This
    variant lives here, in the single comparison function, so no caller ever builds a second normalizer for a B name;
    the default form keeps diacritics, so accented and unaccented names stay distinct everywhere else."""
    if strip_diacritics:
        x = "".join(c for c in unicodedata.normalize("NFD", x.replace("đ", "d").replace("Đ", "D")) if not unicodedata.combining(c))
    return " ".join(unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", x.translate(_BO_VO_HINH)).casefold()).split())


def _duyet_sau(canh, goc):
    """Duyet sau tu `goc` (list loai, phan tu dau duyet truoc) tren `canh` ({cha, con}): cha truoc con, anh em theo thu tu
    khai, moi dinh mot lan (do thi co vong van ket thuc). -> list (cha, con)."""
    con_cua = {}
    for e in canh:
        con_cua.setdefault(e["cha"], []).append(e["con"])
    kq, cho, da = [], list(reversed(goc)), set()
    while cho:
        x = cho.pop()
        if x in da:
            continue
        da.add(x)
        for c in con_cua.get(x, ()):
            kq.append((x, c))
        cho.extend(reversed(con_cua.get(x, ())))
    return kq


def canh_to_chuc(b):
    """Cac canh cua cay to chuc KG = canh 'chua' duoi `kg.to_chuc.goc`, duyet sau tu goc (cha truoc con; anh em theo thu tu khai).
    -> list {cha, con}. Thu tu khong phu thuoc thu tu khai cua `chua` giua cac nhanh khac nhau. Cot cua canh KHONG o day
    (B khong giu cot): nap_b lay tu A (b["_cot_fk"], b["_cot_nha_may_cha"], b["_id"]) — MHM-P2a."""
    return [{"cha": p, "con": c} for p, c in _duyet_sau(b["vai_tro_canh"]["chua"], [b["kg"]["to_chuc"]["goc"]])]


def canh_kg(b):
    """MHM-P2b1: MOI canh cay cua KG = moi canh B co vai tro khai o `kg.rel` (rel = ten vai tro). Khong khai cay / goc:
    goc cua tung vai tro = loai la cha ma khong la con trong vai tro do. Thu tu: vai tro theo VAI_TRO; trong mot vai tro
    duyet sau tu goc (goc `kg.to_chuc.goc` truoc — cay to chuc dung bang canh_to_chuc — goc khac theo ten).
    -> list {cha, con, vai}."""
    kq = []
    for vai in VAI_TRO:
        if vai not in b["kg"]["rel"]:
            continue
        canh = b["vai_tro_canh"][vai]
        la_con = {e["con"] for e in canh}
        goc = sorted({e["cha"] for e in canh} - la_con)
        goc.sort(key=lambda x: x != b["kg"]["to_chuc"]["goc"])
        kq += [{"cha": p, "con": c, "vai": vai} for p, c in _duyet_sau(canh, goc)]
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
                self.loi.append("%s: non-empty string required" % duong)
        elif loai == "bool":
            if not isinstance(v, bool):
                self.loi.append("%s phai la true / false" % duong)
        elif loai == "enum":
            if not isinstance(v, str) or v not in k[1]:
                self.loi.append("%s phai la mot trong %s" % (duong, list(k[1])))
        elif loai == "bang_a":   # bang t_md_* phai la DUNG bang tai lieu neu va co trong A cua MOI nha may
            if v != k[1]:
                self.loi.append("%s: expected %s, got %r" % (duong, k[1], v))
            elif any(v[len(TIEN_TO):] not in tap for tap in self.loai_a.values()):
                for nm, tap in self.loai_a.items():
                    if v[len(TIEN_TO):] not in tap:
                        self.loi.append("%s: bang %r khong co trong A (%s)" % (duong, v, nm))
        elif loai == "loai":
            if not isinstance(v, str) or not v.strip():
                return self.loi.append("%s: level type name required" % duong)
            self.dung.add(v)
            for nm, tap in self.loai_a.items():
                if v not in tap:
                    self.loi.append("%s: loai %r khong co trong A (%s)" % (duong, v, nm))
        else:  # pragma: no cover
            raise AssertionError("kieu schema la: %r" % (k,))

    def _obj(self, v, k, duong):
        bat_buoc, tuy_chon = k[1], k[2]
        if not isinstance(v, dict):
            return self.loi.append("%s: dict with keys %s required" % (duong, sorted(bat_buoc)))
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


def _allowed_metrics(duong_b=None):
    """Allowed metric keys for B chi_so metrics / unmapped: ontology.metrics
    keys plus khung.chi_so_them. Read from the ontology.yaml next to the B
    file, else from the shipped config dir. None when unreadable: the
    caller then still checks duplicates, but not membership."""
    base = os.path.dirname(os.path.abspath(duong_b or DUONG_B))
    for path in (os.path.join(base, "ontology.yaml"), os.path.join(CONFIG, "ontology.yaml")):
        if not os.path.exists(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                ont = nap_chat(f)
        except YamlChatLoi:
            return None
        if not isinstance(ont, dict):
            return None
        khung = ont.get("khung")
        them = khung.get("chi_so_them") if isinstance(khung, dict) else None
        metrics = ont.get("metrics")
        if not isinstance(metrics, dict):
            return None
        allowed = set(metrics)
        if isinstance(them, list):
            allowed.update(x for x in them if isinstance(x, str))
        return allowed
    return None


def nap_b(duong_b=None, duong_a=None):
    """Nap B, kiem hinh dang theo SCHEMA va moi tham chieu loai cap / canh voi A cua TUNG nha may.
    Loi -> MoHinhMienLoi (liet ke het trong mot pha)."""
    with open(duong_b or DUONG_B, encoding="utf-8") as f:
        try:
            b = nap_chat(f)
        except YamlChatLoi as e:            # hop dong loi cua loader (mot lop): trung khoa, cu phap, ma hoa
            raise MoHinhMienLoi("mo_hinh_mien.yaml %s (%s): %s" % (e.loai, f.name, e)) from e
    if not isinstance(b, dict):
        raise MoHinhMienLoi("B empty or not dict")
    a = nap_a(duong_a)
    # Old A is reported before any B matching: a pre-P2a A (JSON version
    # below the current one, 2 in app.dw.quet_luoc_do, or no level column
    # list anywhere) cannot be judged against B at all, it must be
    # regenerated from the MES backup. A single missing column is NOT old
    # A: it stays a specific B-mismatch error below, so this check requires
    # every level in every factory to lack "cot" (or a lower version),
    # never one missing entry.
    if isinstance(a, dict) and isinstance(a.get("nha_may"), dict):
        _old_version = a.get("phien_ban")
        _levels = [v for d in a["nha_may"].values() if isinstance(d, dict)
                   for v in (d.get("loai_cap") or {}).values()]
        _all_missing_cols = bool(_levels) and all("cot" not in v for v in _levels if isinstance(v, dict))
        if (isinstance(_old_version, (int, float)) and _old_version < 2) or _all_missing_cols:
            _regen = " ".join(("python", "-m", "app.dw.quet_luoc_do", "--json", "app/config/luoc_do_mes.json",
                               "--so-sanh"))
            raise MoHinhMienLoi("old A v%s, missing cot; regenerate: %s"
                                % (_old_version if _old_version is not None else "none", _regen))
    loai, canh = _loai_a(a)
    if set(a["nha_may"]) != set(load_raw.LIVE):
        raise MoHinhMienLoi("A factories %s vs LIVE %s" % (sorted(a["nha_may"]), sorted(load_raw.LIVE)))

    # ---- pha 1: hinh dang + loai co trong A + ten cho MOI loai dung (tap loai dung do SCHEMA tu gom) ----
    kiem = _Kiem(loai)
    kiem(b, SCHEMA, "")
    ten = b.get("ten_loai")
    if isinstance(ten, dict):
        for k in sorted(kiem.dung - set(ten), key=str):
            kiem.loi.append("ten_loai missing: %s" % k)
        for k in sorted(set(ten) - kiem.dung, key=str):   # ten khong loai nao dung = cau hinh chet / troi lech
            kiem.loi.append("ten_loai unknown: %s" % k)
    if kiem.loi:
        raise MoHinhMienLoi("B mismatch:\n  " + "\n  ".join(kiem.loi))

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
                loi.append("vai_tro_canh: %s -> %s twice (%s, %s)" % (k[0], k[1], da_khai[k], vai))
            da_khai.setdefault(k, vai)
    # Moi canh A (co o MOI nha may) giua hai loai B dung phai co vai tro: B la mo hinh cua cac loai no dung, canh A
    # khong vai tro = mo hinh thieu. Vd bo mot canh 'chua' giua cay (process -> work_station) lam cay to chuc KG dut ma
    # hai nua van "hop le"; truoc MHM-P2a chi lo ra gian tiep qua cot_nha_may_cha thua — nay cot do lay tu A nen luat
    # phai noi thang. Canh chi co o mot nha may khong xet o day (B khong khai duoc: canh_ok doi co o moi nha may).
    # An A edge with no role: if its child is an org-tree node that lost
    # its only chua parent, the missing role is chua (dropping a chua edge
    # orphans exactly that child); otherwise name the vai_tro_canh section
    # and its roles so the fixer knows where to restore the edge.
    chua_canh = {(e["cha"], e["con"]) for e in vt["chua"]}
    chua_con = {con for _cha, con in chua_canh}
    chua_cha = {cha for cha, _con in chua_canh}
    chua_nut = {x for e in chua_canh for x in e}
    # Nodes still assigned any role: a missing edge whose endpoints both
    # vanished from every role was the single edge of its own tree (in
    # this B, the work_form -> shift_info shift tree, which is chua).
    nut_co_vai = {x for k2 in da_khai for x in k2}
    for k in sorted(set.intersection(*(set(t) for t in canh.values()))):
        if k[0] in kiem.dung and k[1] in kiem.dung and k not in da_khai:
            if k[1] not in chua_con and (k[1] in chua_nut or (k[0] in chua_nut and k[0] not in chua_cha) or not ({k[0], k[1]} & nut_co_vai)):
                loi.append("canh A %s -> %s (%s: %s has no parent)" % (k[0], k[1], "vai_tro_canh.chua", k[1]))
            else:
                loi.append("canh A %s -> %s (%s: assign one role: %s)" % (k[0], k[1], "vai_tro_canh", ", ".join(VAI_TRO)))
    chua = {(e["cha"], e["con"]) for e in vt["chua"]}
    cha_cua, goc, cay_cua = _cay_chua(chua)
    for con, chas in sorted(cha_cua.items()):
        if len(chas) > 1:
            loi.append("vai_tro_canh.chua: %s x%d (%s)" % (con, len(chas), ", ".join(sorted(chas))))

    # luat: ma duy nhat; cap thuoc mot cay 'chua' (goc suy ra tu canh, khong khai tay)
    luat = b["luat"]
    ma_luat = [lu["ma"] for lu in luat]
    for ma in sorted({m for m in ma_luat if ma_luat.count(m) > 1}):
        loi.append("luat: ma %s khai %d lan" % (ma, ma_luat.count(ma)))
    for lu in luat:
        for x in lu["cap"]:
            if x not in cay_cua:
                loi.append("luat.%s: %s not in tree (%s)" % (lu["ma"], x, goc))

    # truc ngay: luat L4 phai khai; moi chi so thuoc dung mot truc hoac khai 'khong_gan'
    l4 = [lu for lu in luat if lu["ma"] == LUAT_TRUC]
    if not l4 or "truc" not in l4[0]:
        loi.append("luat.%s needs truc (%s)" % (LUAT_TRUC, "/".join(TRUC_NGAY)))
    else:
        truc = l4[0]["truc"]
        o_dau = {}
        for t, cs in [(t, truc[t]["chi_so"]) for t in TRUC_NGAY] + [("khong_gan", truc.get("khong_gan", []))]:
            for x in cs:
                if x not in b["chi_so"]:
                    loi.append("luat.%s.truc.%s: %r unknown" % (LUAT_TRUC, t, x))
                if x in o_dau:
                    loi.append("luat.%s.truc: %s in %s, %s" % (LUAT_TRUC, x, o_dau[x], t))
                o_dau.setdefault(x, t)
        for x in sorted(set(b["chi_so"]) - set(o_dau)):
            loi.append("luat.%s.truc: %s unassigned" % (LUAT_TRUC, x))

    # ten: khong hai loai chung mot ten (tung ngon ngu)
    for ng in NGON_NGU:
        dem = {}
        for k, v in b["ten_loai"].items():
            for x in v[ng]:
                dem.setdefault(ten_chuan(x), set()).add(k)
        for x, ks in sorted(dem.items()):
            if len(ks) > 1:
                loi.append("ten_loai: %s %r shared (trung) %s" % (ng, x, sorted(ks)))

    # HQ: quy tac loai tru khong duoc loai het nha may
    if not nha_may_hq(b):
        loi.append("hq: %r excludes %r" % (b["hq"]["bo_ma_nha_may"], load_raw.LIVE))

    # kg.la_cuoi.cot (co final_yn) la cot cua loai -> phai co trong `cot` cua loai do trong A o moi nha may (MHM-P2a).
    # Loai da co trong A (pha 1); A ban cu khong giu cot (None) -> bao sinh lai A, khong doan.
    for k, v in b["kg"]["la_cuoi"].items():
        if v.get("cot") is not None:
            for nm, tap in sorted(loai.items()):
                if tap[k] is None:
                    loi.append("kg.la_cuoi.%s: A (%s) missing %s" % (k, nm, k))
                elif v["cot"] not in tap[k]:
                    loi.append("la_cuoi.%s: %r missing (%s)" % (k, v["cot"], nm))

    # kg.to_chuc: goc phai la goc cay 'chua' va co canh
    goc_tc = b["kg"]["to_chuc"]["goc"]
    if goc_tc not in goc:
        loi.append("%s %r invalid: not %s root (%s)" % ("to_chuc.goc", goc_tc, "'chua'", goc))
    elif not canh_to_chuc(b):
        loi.append("%s %r: %s tree under root empty" % ("to_chuc.goc", goc_tc, "'chua'"))
    # Design 5.1 section 3.1: a metric belongs to at most one B item, and
    # every listed metric must be an ontology metric or a khung extra;
    # unmapped keys must be known too and must not overlap any item.
    allowed = _allowed_metrics(duong_b)
    owner = {}
    for item, spec in sorted(b["chi_so"].items()):
        for metric in spec.get("metrics") or []:
            if allowed is not None and metric not in allowed:
                loi.append("chi_so.%s.metrics: %r unknown" % (item, metric))
            if metric in owner:
                loi.append("metric %r twice: %s, %s" % (metric, owner[metric], item))
            else:
                owner[metric] = item
    seen_unmapped = set()
    for metric in b.get("unmapped") or []:
        if allowed is not None and metric not in allowed:
            loi.append("unmapped: metric %r unknown" % metric)
        if metric in owner:
            loi.append("unmapped metric %r twice: %s" % (metric, owner[metric]))
        if metric in seen_unmapped:
            loi.append("unmapped metric %r twice" % metric)
        seen_unmapped.add(metric)
    if VAI_TRO[0] not in b["kg"]["rel"]:   # cay to chuc (canh 'chua') la khung cua KG
        loi.append("kg.rel needs %s" % VAI_TRO[0])
    if loi:
        raise MoHinhMienLoi("B mismatch:\n  " + "\n  ".join(loi))

    # ---- pha 3: MOI cot cua cay KG tu A (MHM-P2a), MOT cot, giong nhau o moi nha may, co trong `cot` cua bang:
    #   phia con — cot fk (cot cha trong bang con) va cot ma nha may cua cha trong bang con (canh A);
    #   phia cha — PK cua bang cha (id + cot nha may), cung la id / cot nha may cua nut do.
    cay = canh_kg(b)
    b["_cot_fk"], b["_cot_nha_may_cha"], b["_id"], b["_nha_may"] = {}, {}, {}, {}
    for e in cay:
        k = (e["cha"], e["con"])
        for truong, dich in (("cot", "_cot_fk"), ("cot_nha_may", "_cot_nha_may_cha")):
            cot, l = _cot_canh_a(canh, e["cha"], e["con"], truong)
            l = l or _thieu_cot(a, e["con"], cot, "%s cua canh %s -> %s" % (truong, e["cha"], e["con"]))
            if l:
                loi.append("kg (cay KG): " + l)
            else:
                b[dich][k] = cot
    for x in dict.fromkeys(y for e in cay for y in (e["cha"], e["con"])):
        for truong, dich in (("khoa", "_id"), ("khoa_nha_may", "_nha_may")):
            cot, l = _cot_khoa_a(a, x, truong)
            if l:
                loi.append("kg (cay KG): " + l)
            else:
                b[dich][x] = cot
    # MHM-P2b1: ngoai le cot nut (kg.cot_nut) chi cho nut cay KG, cot co trong A, khong trung quy uoc MES (khai thua)
    nut_cay = {y for e in cay for y in (e["cha"], e["con"])}
    for x, v in b["kg"].get("cot_nut", {}).items():
        if x not in nut_cay:
            loi.append("cot_nut.%s: %s off-tree" % (x, x))
            continue
        for vai, cot in v.items():
            qu = COT_NUT_QUY_UOC[vai]
            if cot == qu:
                loi.append("cot_nut.%s.%s: %r default" % (x, vai, cot))
            elif cot == KHONG_COT:
                if _thieu_cot(a, x, qu, vai) is None:
                    loi.append("cot_nut.%s.%s: NULL vs A %r" % (x, vai, qu))
            else:
                l = _thieu_cot(a, x, cot, "kg.cot_nut.%s.%s" % (x, vai))
                if l:
                    loi.append(l)
    if loi:
        raise MoHinhMienLoi("B mismatch:\n  " + "\n  ".join(loi))
    b["_a"] = a
    return b


def ten_kg(b, loai):
    return b["kg"]["ten_loai_kg"].get(loai, loai)


def sinh_kg_tree(b, node_source):
    """KG_TREE = (loai con, bang con, cot id con, cot fk cha trong con, cot nha may cha, loai cha, bang cha, cot id cha).
    MOI cot tu A (nap_b): cot fk / cot nha may cua cha trong con tu canh A, cot id con / cha tu PK trong A (MHM-P2a);
    bang = t_md_ + loai. B chi chon canh (vai tro trong kg.rel, MHM-P2b1: canh_kg). `node_source` (build_core.KG_NODE_SOURCE,
    sinh boi sinh_node_source) phai co nut va KHOP A — lech (khai tay rieng) thi loi, khong de hai nguon im lang.
    Rel cua tung hang: sinh_kg_rel (dict rieng de KG_TREE giu dang 8 o)."""
    ns = {x[0]: x for x in node_source}
    kq = []
    for e in canh_kg(b):
        c, p = ten_kg(b, e["con"]), ten_kg(b, e["cha"])
        for t, loai in ((c, e["con"]), (p, e["cha"])):
            if t not in ns:
                raise MoHinhMienLoi("KG type %r unknown" % t)
            if ns[t][1:3] != ("public." + TIEN_TO + loai, b["_id"][loai]):
                raise MoHinhMienLoi("KG_NODE_SOURCE %r %r vs A" % (t, ns[t][1:3]))
        k = (e["cha"], e["con"])
        kq.append((c, TIEN_TO + e["con"], b["_id"][e["con"]], b["_cot_fk"][k], b["_cot_nha_may_cha"][k], p,
                   TIEN_TO + e["cha"], b["_id"][e["cha"]]))
    return tuple(kq)


def sinh_kg_rel(b):
    """MHM-P2b1: {(loai KG cha, loai KG con): rel} cho moi hang KG_TREE — rel = ten vai tro cua canh trong B."""
    return {(ten_kg(b, e["cha"]), ten_kg(b, e["con"])): e["vai"] for e in canh_kg(b)}


def sinh_kg_to_chuc(b):
    """MHM-P2b1: {(loai KG cha, loai KG con)} cua cay to chuc (canh_to_chuc) — chi de phan loai canh,
    khong phai tap ngoai le loc nha may (MHM-B1-LOC: moi canh cay, ke ca cay to chuc, deu loc nha may)."""
    return {(ten_kg(b, e["cha"]), ten_kg(b, e["con"])) for e in canh_to_chuc(b)}


def rel_khong_walk(b):
    """MHM-P2b1: rel cay KG ma walk (build_sun_core.walk_sql) KHONG di qua — vai tro `kg.rel.<vai>.di_walk: false` (vd
    phan_loai: may cung loai o line khac khong phai bang chung cua line nay). Sinh tu B, khong go chuoi."""
    return tuple(v for v in VAI_TRO if v in b["kg"]["rel"] and not b["kg"]["rel"][v]["di_walk"])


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
                loi.append("node %s: manual id %r for %s" % (loai_kg, cot_id, ten))
            cot_id, l = _cot_khoa_a(b["_a"], loai, "khoa")
            if l:
                loi.append("nut %s: %s" % (loai_kg, l))
            else:
                loi += [x for x in (_thieu_cot(b["_a"], loai, c, "nut %s" % loai_kg) for c in khac if c != "NULL") if x]
        elif not cot_id:
            loi.append("node %s: %s needs id" % (loai_kg, bang))
        kq.append((loai_kg, bang, cot_id) + tuple(khac))
    # MHM-P2b1: nut cay KG chua co trong `khai` (loai MOI) -> SINH: id = PK trong A, ma / ten / trang thai = quy uoc MES
    # (COT_NUT_QUY_UOC) hoac ngoai le kg.cot_nut (nap_b da kiem co trong A). Loai cu giu khai tay (P5 se doi).
    da_khai = {x[0] for x in khai}
    ngoai_le = b["kg"].get("cot_nut", {})
    for loai in dict.fromkeys(y for e in canh_kg(b) for y in (e["cha"], e["con"])):
        loai_kg = ten_kg(b, loai)
        if loai_kg in da_khai:
            if loai in ngoai_le:
                loi.append("node %s: double source" % loai_kg)
            continue
        cot = []
        for vai, qu in COT_NUT_QUY_UOC.items():
            c = ngoai_le.get(loai, {}).get(vai, qu)
            l = None if c == KHONG_COT else _thieu_cot(b["_a"], loai, c, "nut %s" % loai_kg)
            if l:
                loi.append(l + " — see kg.cot_nut.%s.%s" % (loai, vai))
            cot.append(c)
        kq.append((loai_kg, "public." + TIEN_TO + loai, b["_id"][loai]) + tuple(cot))
    _loi_nguon("KG_NODE_SOURCE", loi)
    return tuple(kq)


def nut_sinh(b, khai):
    """MHM-P2b1: cac hang KG_NODE_SOURCE do sinh_node_source SINH (loai cay KG khong co trong `khai`) — core_98 dung SQL nut
    cho dung cac loai nay (build_core._kg_cay_nut_sql); loai cu giu dong viet tay cua core_98 (vd equipment doc dim)."""
    da_khai = {x[0] for x in khai}
    return tuple(x for x in sinh_node_source(b, khai) if x[0] not in da_khai)


def khoa_cac_bang(b, khai):
    """(bang, cot id, cot nha may) cua tung bang trong `khai`: ten bang t_md_* -> PK trong A; bang ngoai t_md_* (A
    khong quet) -> tuple (bang, cot id, cot nha may) khai tay. Khai tay khoa cho bang t_md_* = hai nguon -> loi."""
    loi, kq = [], []
    for x in khai:
        if isinstance(x, str):
            if not x.startswith(TIEN_TO):
                loi.append("%s: external table needs key" % x)
                continue
            r = [_cot_khoa_a(b["_a"], x[len(TIEN_TO):], t) for t in ("khoa", "khoa_nha_may")]
            loi += [l for _c, l in r if l]
            kq.append((x, r[0][0], r[1][0]))
        elif x[0].startswith(TIEN_TO):
            loi.append("%s: manual key %r vs A PK" % (x[0], tuple(x[1:])))
        else:
            kq.append(tuple(x))
    _loi_nguon("CATALOG_UNIQUE", loi)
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
