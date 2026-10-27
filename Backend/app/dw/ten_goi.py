"""B07a: danh sach UNG VIEN ten goi thuc the (line, may, model, vat tu, cong doan, NCC) cho chu SP danh dau dung/sai.

  python -m app.dw.ten_goi --xuat ../docs/ten-goi/ung-vien-B07.csv   # doc sun_core + chat, ghi CSV, tu kiem
  python -m app.dw.ten_goi --kiem ../docs/ten-goi/ung-vien-B07.csv   # chi kiem lai mot file co san
  python -m app.dw.ten_goi --xuat <csv> --tu-khoa FAC01=raw_tms_20260930,DJVN1=raw_djvn_20261001

  python -m app.dw.ten_goi --xuat <csv> --tu-khoa-file /tmp/sun_b07_tu_khoa_*/tu_khoa_da_khop.json  # khong quet raw

  python -m app.dw.ten_goi --sinh-alias ../docs/ten-goi/ung-vien-B07.csv app/config/ten_goi.yaml   # B07b

--sinh-alias (B07b): CSV chu SP da danh dau -> YAML ma planner nap (app/planner/ten_goi_map.py). Chay het --kiem
truoc; co loi thi KHONG ghi (YAML cu giu nguyen). Chi lay dong dung_sai = dung, moi muc ghi so dong nguon (stt). Cot
dung_sai phai du (dung/sai) va sua_thanh phai trong: dong chua duyet hay can sua ma sinh im lang thi chatbot
dung ten chu SP chua chot.

--tu-khoa (B07d gop vao, chu SP dong y 02/10): them tu khoa nguoi dung tren MES — t_user_action_log.i_param cua ban
sao raw, MOT lan quet moi DB trong BEGIN READ ONLY, 365 ngay tinh tu ngay ban sao, chi cac khoa tham so TU_KHOA_GO_TAY /
TU_KHOA_CHON / *Name (tru TU_KHOA_NAME_CAM), gop dem theo (khoa tham so, gia tri) ngay trong SQL. Khong doc user / url /
gio tung dong, khong ghi dong tho nao, khong ghi gi vao kho. Tu khoa khop danh muc (+ ten khoa tham so, so dem) duoc
ghi vao file trong mkdtemp de lan sau chinh luat xep dung --tu-khoa-file, khong quet raw nua (file do khong commit).
  * go tay (searchKeyword / keyword / search / *Name) khac ma cua nut -> nhom rieng, nguon = go_tay, so_lan_dung = so
    lan go.
  * chon (materialCode, supplier...), go tay trung dung ma, va go tay trung het ten danh muc DAY DU (> 3 tu hoac co
    [ ( _ — o chon tu dien) -> chi la tan suat chon cua nut: xep nut, nguon = chon, so_lan_dung = so lan chon.
  * Thu tu trong o (chu SP 02/10): go tay > chat > eval > tan suat chon > tan suat fact. Khop nhieu nut van la mo_ho.

Ten goi SINH THEO LUAT (khong LLM): "CA02" -> "chuyen 2" / "line 2"; ma may -> "may <loai may> so N"; "10101-RA1" ->
"model RA1"... Luat co the sai cach xuong goi — chinh phan do chu SP se danh dau (cot dung_sai / sua_thanh de trong).

Nguon:
  * Danh muc: core.kg_node (+ dim_equipment, dim_org, fact_production_order cho model) trong sun_core, doc bang role
    sun_reader nhu chatbot (build_sun_core._reader). Ma KHONG duy nhat (line TMS, vat tu, NCC, cong doan DJVN) nen moi
    dong mang (nha_may, node_id) — noi lai luon theo cap do, khong theo ma.
  * Cau nguoi dung that: tests/eval/cases_{a,b,c}.yaml (chi cot question) va messages.content role='user' trong
    sun_postgres. Chi lay noi dung tin nhan — khong user_id, email, ten — va chi dung de DEM: khong cau chat nao
    duoc ghi ra CSV, ten_goi luon sinh tu danh muc.
  * so_lan_dung = so dong fact 90 ngay gan nhat (tinh tu ngay moi nhat cua tung bang, tung nha may) cua nut: luot quet
    (line, cong doan; may theo tram cua may; model theo ma model, cong so PO theo plan_date), dong loi (line, cong doan, vat tu linh kien), dong
    nhap/xuat (vat tu; NCC chi tinh nhap mua). Day la thuoc do "ma nay hay xuat hien", dung de xep hang.

Chon dong (chon_o): moi o (nha may x loai) SO_DONG_MOI_O dong (it nut RUNNING hon thi bang so nut, toi thieu O_MIN).
Truoc het ten goi co trong chat, roi eval — moi nut mot ten; sau do lan luot tung nut (co so_lan_dung > 0 truoc, vat tu
ten ngan truoc, roi theo so_lan_dung), moi vong moi nut them toi da mot ten (de mot nut khong chiem het o). Model:
moi nut chi mot ten trong o. Ten goi mo ho (mot ten khop nhieu nut cung nha may cung loai) thi lay TAT CA nut cua no,
nguon = mo_ho. Do mo ho tinh tren TOAN BO danh muc RUNNING (khong chi TOP_CANDIDATES nut dung nhieu nhat): "lower
gasket" DJVN co 4 nut RUNNING, 3 nut ngoai top — chi xet top thi ghi nham la ten rieng cua mot nut. Khong vua cho
con lai cua o thi bo ca ten (khong cat nua chung — chu SP can thay du cac nut ma ten do co the chi); ten mo ho khong
ai noi ma qua nua o cung bo, de o con cho ten khac.

Loc truoc khi ghi: bo moi dong co "@" o bat ky cot nao, bo nut HR (to chuc nhan su), bo NCC noi bo (Dongjin), bo NCC
giong ten nguoi (2-4 chu, khong dau hieu cong ty; ho kinh doanh / DNTN / cua hang; cong ty mang ho Viet) — NCC ca
the la ten nguoi that, khong duoc lot ra file chia se. O van ban bat dau bang = + - @ tab thi them "'" (Excel khong
chay nhu cong thuc); doc_csv bo lai tien to do.
"""
import argparse
import csv
import json
import logging
import os
import re
import shlex
import subprocess
import sys
import unicodedata

from app.planner.factory_registry import live_factories  # MUSE-BAI57: nguon duy nhat

log = logging.getLogger("ten_goi")

# MUSE-BAI57: doc tu factory_registry; noi dung ham dung live_factories() luc chay, khong dung hang dong bang.
FACTORIES = live_factories()
# Thu tu cot CSV — chu SP mo bang Excel, dien hai cot cuoi
COLUMNS = ["stt", "nha_may", "loai", "ten_goi", "ma", "ten_danh_muc", "node_id", "nguon", "so_lan_dung", "dung_sai",
           "sua_thanh"]
# loai (nhan tieng Viet trong CSV) -> node_type trong core.kg_node. Model la nut material (model_material_id cua PO).
LOAI = {"line": "line", "máy": "equipment", "model": "material", "vật tư": "material", "công đoạn": "process",
        "NCC": "partner"}
SO_DONG_MOI_O = 8
# Moi nut toi da bao nhieu ten trong mot o (khong co = khong gioi han, van chia vong): "model RA1" va "model 10101-RA1"
# cung mot nut thi chu SP chi duyet mot lan
MAX_TEN_MOI_NUT = {"model": 1}
TONG_MIN, TONG_MAX, O_MIN = 90, 110, 5
NGAY = 90
# Ung vien (duoc xep vao o) chi la top theo tan suat (DJVN 4.395 vat tu RUNNING); do mo ho van tinh tren toan bo
TOP_CANDIDATES = 300

EVAL_FILES = ("cases_a.yaml", "cases_b.yaml", "cases_c.yaml")
CHAT_EXEC_ENV = "TEN_GOI_CHAT_EXEC"
CHAT_EXEC_DEFAULT = "docker exec -i sun_postgres psql -U sun_user -d sun_mes"


# ----------------------------------------------------------------------------------------------- chuoi
def chuan_hoa(s) -> str:
    """NFC + chu thuong + gop khoang trang. NFC truoc: cung chu 'e' co dau go tu hai bo go khac nhau la hai chuoi."""
    s = unicodedata.normalize("NFC", str(s or ""))
    return re.sub(r"\s+", " ", s).strip().lower()


def bo_dau(s: str) -> str:
    # 'đ' khong tach duoc bang NFD (khong phai d + dau) -> thay tay
    s = unicodedata.normalize("NFD", s.replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def khoa(s) -> str:
    """Khoa so khop / gom mo ho: nguoi dung go "chuyen 2" hay "chuyền 2" deu la mot ten."""
    return bo_dau(chuan_hoa(s))


def dem_xuat_hien(ten_goi: str, texts) -> int:
    """So cau (da qua khoa()) chua ten_goi tron tu: "line ca01" khong duoc khop "line ca010". texts: list cau, hoac
    dict cau -> so lan (chat lap mot cau hang chuc lan — gop truoc cho nhanh, ket qua nhu nhau)."""
    k = khoa(ten_goi)
    if not k:
        return 0
    pat = re.compile(r"(?<!\w)" + re.escape(k) + r"(?!\w)")
    items = texts.items() if isinstance(texts, dict) else ((t, 1) for t in texts)
    return sum(n for t, n in items if k in t and pat.search(t))


def _tu_dau(name: str) -> str:
    m = re.match(r"[^\W\d_]+", chuan_hoa(name))
    return m.group(0) if m else ""


def _chu_cuoi(name: str) -> str:
    """'ARM-Line A' / "STATOR ASS'Y - A" -> 'a' (chu cai don cuoi ten = chuyen A/B/C cua cung mot xuong)."""
    m = re.search(r"(?:^|[\s\-])([a-z])$", chuan_hoa(name))
    return m.group(1) if m else ""


# ----------------------------------------------------------------------------------------------- bien the theo luat
def bien_the_line(code: str, name: str) -> list:
    out = []
    w, x = _tu_dau(name), _chu_cuoi(name)
    if w and w != "line":
        out.append("line %s %s" % (w, x) if x else "line " + w)
        if x:
            out.append("line " + w)
        out.append("chuyền " + w)
    m = re.match(r"^[A-Za-z]+0*(\d+)$", code or "")
    if m:
        out += ["chuyền %d" % int(m.group(1)), "line %d" % int(m.group(1))]
    if code:
        out.append("line " + code)
        out.append(code.lower())
    return _uniq(out)


def bien_the_may(code: str, name: str, class_name: str) -> list:
    out = []
    # so may in tren tem may: doan 3 so giua ma (TMS-012-0001 -> 12, 1709BL04-054-0001 -> 54)
    m = re.search(r"-(\d{3})-\d{4}$", code or "")
    loai = chuan_hoa(class_name) or chuan_hoa(name)
    if m and loai:
        out.append("máy %s số %d" % (loai, int(m.group(1))))
    if name:
        out.append("máy " + chuan_hoa(name))
    if code:
        out.append("máy " + code)
    return _uniq(out)


def bien_the_model(code: str) -> list:
    out = []
    c = code or ""
    m = re.match(r"^\d+-([A-Za-z0-9]+)$", c)
    if m:  # 10101-RA1 -> RA1: phan dau la so ho san pham, xuong goi bang duoi
        out.append("model " + m.group(1))
    m = re.match(r"^([A-Za-z]\d{3,})-", c)
    if m:  # G5097-HA0-LHD -> G5097: goi theo ho, bo bien the
        out.append("model " + m.group(1))
    if c:
        out.append("model " + c)
    return _uniq(out)


TU_VAT_TU = 3


def ten_ngan_vat_tu(name: str) -> str:
    """Phan dau ten danh muc truoc quy cach: "S/A HYBRID [IPI90] [600W] ..." -> "s/a hybrid", "CASING ( Black
    painting)" -> "casing". Xuong goi vat tu bang ten loai, quy cach trong ngoac thi khong ai doc ra."""
    s = re.split(r"[\[(]", chuan_hoa(name), maxsplit=1)[0]
    s = re.sub(r"[_,;]+", " ", s)
    words = s.split()[:TU_VAT_TU]
    return " ".join(words).strip(" -/.:")


def bien_the_vat_tu(code: str, name: str) -> list:
    out = []
    short = ten_ngan_vat_tu(name)
    if short:
        out.append(short)
    if code:
        out.append("vật tư " + code)
    return _uniq(out)


def bien_the_cong_doan(code: str, ws_names: list) -> list:
    out = []
    # cong doan ghi ten bang ma chung (D016xxx) — ten doc duoc chi co o tram; mot tram duy nhat thi muon ten tram
    names = sorted({chuan_hoa(n) for n in ws_names or [] if chuan_hoa(n)})
    if len(names) == 1:
        out.append("công đoạn " + names[0])
    if code:
        out.append("công đoạn " + code)
    return _uniq(out)


_CONG_TY = re.compile(
    r"\b(c[oô]ng ty|cty|ct|tnhh|mtv|m[oộ]t th[aà]nh vi[eê]n|c[oổ] ph[aầ]n|cp|li[eê]n doanh|co\.?|ltd\.?|limited|"
    r"pte\.?|inc\.?|gmbh|corp\.?|corporation|jsc|company|industry|industrial|electronics?|vi[eệ]t nam|vn)\b[.,]*",
    re.I)


# Cat khi rut gon ten NCC: chi hinh thuc phap ly. _CONG_TY (nhan dien "co phai cong ty") con co electronics /
# industry...: cat ca nhung chu do thi "Integrated Micro-Electronics" thanh "integrated micro-".
_HAU_TO = re.compile(
    r"(?<![\w-])(c[oô]ng ty|cty|ct|tnhh|mtv|m[oộ]t th[aà]nh vi[eê]n|c[oổ] ph[aầ]n|cp|li[eê]n doanh|co\.?|ltd\.?|"
    r"limited|pte\.?|inc\.?|gmbh|corp\.?|corporation|jsc|company)(?![\w-])[.,]*", re.I)


def ten_ngan_ncc(name: str) -> str:
    # "... | Botevgrad, Bulgaria": sau '|' la dia chi chi nhanh, khong phai ten
    s = chuan_hoa(name).split("|")[0]
    s = _HAU_TO.sub(" ", s)
    s = re.sub(r"[(),.]+", " ", s)
    return re.sub(r"\s+", " ", s).strip(" -&")


def bien_the_ncc(code: str, name: str) -> list:
    out = []
    short = ten_ngan_ncc(name)
    if short:
        out.append("ncc " + short)
    if code:
        out.append("ncc " + code.strip())
    return _uniq(out)


def _uniq(xs: list) -> list:
    seen, out = set(), []
    for x in xs:
        x = re.sub(r"\s+", " ", x).strip()
        if x and khoa(x) not in seen:
            seen.add(khoa(x))
            out.append(x)
    return out


# ----------------------------------------------------------------------------------------------- loc
_HR = re.compile(r"(?<![a-z0-9])(hr|nh[aâ]n s[uự]|human resources?|personnel)(?![a-z0-9])")


def la_nut_hr(node: dict) -> bool:
    """Nut thuoc phong nhan su (team/part/line ten HR...). Vat tu "RO LE ...-HR705" khong tinh: chi khop tron tu."""
    return any(_HR.search(chuan_hoa(node.get(k))) for k in ("code", "name"))


def giong_ten_nguoi(name: str) -> bool:
    """NCC ca the dang ky bang ten nguoi ("PHAM TRAN", "Huynh Lai"): 2-4 chu cai, khong dau hieu cong ty, khong so;
    hoac cong ty ma phan ten rieng bat dau bang ho Viet. Bo nham mot so ten cong ty ngan ("SINO STEEL") — chap nhan:
    lot ten nguoi ra file chia se te hon thieu mot NCC."""
    s = chuan_hoa(name)
    m = _CA_NHAN.match(s)
    if m:
        # ho kinh doanh / DNTN / cua hang: phap ly la mot ca nhan — phan con lai la ten nguoi tru khi ro la ten hieu
        rest = ten_ngan_ncc(s[m.end():]).split()
        return 1 <= len(rest) <= 4 and all(re.fullmatch(r"[^\W\d_]+", w) for w in rest)
    if not s or re.search(r"\d", s):
        return False
    if _CONG_TY.search(s):
        # "CTY CO PHAN NGO HAN": cong ty mang ten nguoi — bo dau hieu cong ty, con 2-4 chu bat dau bang ho Viet
        short = khoa(ten_ngan_ncc(s)).split()
        return 2 <= len(short) <= 4 and short[0] in _HO_VIET
    return _hai_bon_chu(s)


_CA_NHAN = re.compile(r"(h[oộ] kinh doanh|hkd|dntn|doanh nghi[eệ]p t[uư] nh[aâ]n|c[uử]a h[aà]ng)(?!\w)[\s.:,\-]*")
# NCC noi bo tap doan: khong phai ten xuong can hoc, chi lam nhieu o NCC
_NOI_BO_TEN = re.compile(r"dong\s*-?\s*jin")
_NOI_BO_MA = re.compile(r"^\d*dj", re.I)


# Ban ghi doi tac thuc ra la bo phan noi bo (chu SP xac nhan 02/10): ten khong mang chu Dongjin nen phai liet ke
NCC_NOI_BO = {("DJVN1", "PRTM"), ("DJVN1", "GL01")}


def la_ncc_noi_bo(node: dict) -> bool:
    if (node.get("factory"), str(node.get("code") or "").strip()) in NCC_NOI_BO:
        return True
    return bool(_NOI_BO_TEN.search(khoa(node.get("name"))) or _NOI_BO_MA.match(str(node.get("code") or "")))


_HO_VIET = {"nguyen", "tran", "le", "pham", "hoang", "huynh", "phan", "vu", "vo", "dang", "bui", "do", "ho", "ngo",
            "duong", "ly", "dinh", "truong", "trinh", "mai", "lam", "luong", "doan", "cao", "ha", "ta", "tong"}


def _hai_bon_chu(s: str) -> bool:
    words = re.sub(r"\([^)]*\)", " ", s).split()
    return 2 <= len(words) <= 4 and all(re.fullmatch(r"[^\W\d_]+", w) for w in words)


def co_email(row: dict) -> bool:
    return any("@" in str(v) for v in row.values())


# ----------------------------------------------------------------------------------------------- sinh + chon
def bi_loc(n: dict) -> bool:
    """Nut khong bao gio vao file: HR, co '@' (loc o day, khong chi o chon_dong: nut bi bo SAU khi chon thi o thieu
    dong), NCC noi bo, NCC giong ten nguoi."""
    if la_nut_hr(n) or co_email(n):
        return True
    return n.get("loai") == "NCC" and (la_ncc_noi_bo(n) or giong_ten_nguoi(n.get("name")))


def _gop_cau(texts: list) -> dict:
    out = {}
    for t in texts:
        k = khoa(t)
        out[k] = out.get(k, 0) + 1
    return out


_TU_GOI = re.compile(r"^(line|chuyền|máy|model|vật tư|công đoạn|ncc) ")
KHOA_MIN = 3


def khoa_cua_nut(n: dict) -> set:
    """Moi khoa ma nut tra loi: ten sinh theo luat, ma, ten danh muc, va ten luat bo tu goi dau ("model RA1" ->
    "ra1", "ncc posco" -> "posco") — nguoi dung go o o tim kiem MES khong kem tu goi. Khoa ngan hon KHOA_MIN ("2"
    cua "chuyen 2") khong lay: khop moi so le nguoi dung go."""
    if "variants" not in n:
        n["variants"] = _bien_the(n)
    ks = {khoa(v) for v in n["variants"]}
    extra = [n.get("code"), n.get("name")] + [_TU_GOI.sub("", chuan_hoa(v)) for v in n["variants"]]
    ks |= {khoa(x) for x in extra if len(khoa(x)) >= KHOA_MIN}
    return {k for k in ks if k}


def la_ten_day_du(name) -> bool:
    """Ten danh muc kieu "do may tu dien": dai hon 3 tu hoac co quy cach ([ ( _)."""
    s = chuan_hoa(name)
    return len(s.split()) > 3 or any(c in s for c in "[(_")


def trung_danh_muc(k: str, n: dict) -> bool:
    """Tu khoa (da qua khoa()) trung het ma cua nut, hoac trung het ten day du cua nut -> chi la tan suat chon."""
    if k == khoa(n.get("code")):
        return True
    # cong doan: ten trong danh muc la ma chung D016xxx, ten doc duoc nam o tram (ws_names) — o chon cung tu dien no
    names = [n.get("name")] + list(n.get("ws_names") or [])
    return any(k == khoa(x) and la_ten_day_du(x) for x in names)


def lap_chi_muc(nodes: list) -> dict:
    """(nha may, loai, khoa) -> [nut]. Dung chung cho sinh_ung_vien va kiem_mo_ho de hai ben cung mot dinh nghia mo ho."""
    index, seen = {}, set()
    for n in nodes:
        key_n = (n["factory"], n["loai"], n["node_id"])
        if key_n in seen or bi_loc(n):
            continue
        seen.add(key_n)
        for k in khoa_cua_nut(n):
            index.setdefault((n["factory"], n["loai"], k), []).append(n)
    return index


def sinh_ung_vien(nodes: list, chat: list, eval_q: list, toan_bo: list = None, tu_khoa: dict = None) -> list:
    """nodes: ung vien (dict factory, loai, node_id, code, name, freq, class_name | ws_names | ten_danh_muc).
    toan_bo: MOI nut RUNNING cua cac loai do (mac dinh = nodes) — chi de tinh mo ho: nhom cua mot ten gom moi nut
    trong toan_bo co cung ten, ke ca nut ngoai top. tu_khoa: {nha may: {khoa: {"hien": chuoi, "n": so lan go}}}
    (doc_tu_khoa) — tu khoa khop khoa cua nut nao (o bat ky loai nao, ke ca nut ngoai top) thanh nhom rieng.
    Tra ve nhom {factory, loai, ten_goi, khoa, nodes, chat, eval, tu_khoa} cho moi ten cua ung vien."""
    chat_k, eval_k = _gop_cau(chat), _gop_cau(eval_q)
    index = lap_chi_muc(list(nodes) + list(toan_bo or []))
    groups = {}

    def nhom(key, ten):
        if key not in groups:
            groups[key] = {"factory": key[0], "loai": key[1], "ten_goi": ten, "khoa": key[2],
                           "nodes": sorted(index[key], key=_thu_tu), "chat": dem_xuat_hien(ten, chat_k),
                           "eval": dem_xuat_hien(ten, eval_k), "tu_khoa": 0}
        return groups[key]

    for n in nodes:
        if bi_loc(n):
            continue
        for v in n["variants"]:
            nhom((n["factory"], n["loai"], khoa(v)), v)
    for ns in index.values():
        for n in ns:
            n["chon"] = 0  # goi lai nhieu lan tren cung dict nut (test) khong duoc cong don
    for fac, kws in (tu_khoa or {}).items():
        for k, kw in kws.items():
            if "@" in kw["hien"] or len(k) < KHOA_MIN:
                continue
            go, chon = so_go_chon(kw)
            for loai in LOAI:
                ns = index.get((fac, loai, k))
                if not ns:
                    continue
                # Go dung ma (sau chuan hoa) = chon ma bang tay: chi la tan suat, khong cho chu SP biet cach goi moi.
                # Ten danh muc dai trung het cung vay (vong 5): o chon tu dien, khong ai go tay ca chuoi quy cach
                c = chon
                if go and not any(trung_danh_muc(k, n) for n in ns):
                    nhom((fac, loai, k), kw["hien"])["tu_khoa"] += go
                else:
                    c += go
                for n in ns:
                    n["chon"] += c
    for g in groups.values():
        g["nodes"].sort(key=_thu_tu)  # thu tu theo so lan chon chi biet sau khi cong tu khoa
    return list(groups.values())


def _bien_the(n: dict) -> list:
    loai = n["loai"]
    if loai == "line":
        return bien_the_line(n["code"], n.get("name"))
    if loai == "máy":
        return bien_the_may(n["code"], n.get("name"), n.get("class_name"))
    if loai == "model":
        return bien_the_model(n["code"])
    if loai == "vật tư":
        return bien_the_vat_tu(n["code"], n.get("name"))
    if loai == "công đoạn":
        return bien_the_cong_doan(n["code"], n.get("ws_names"))
    if loai == "NCC":
        return bien_the_ncc(n["code"], n.get("name"))
    raise ValueError("loai la: %r" % loai)


def _ten_dai(n: dict) -> bool:
    # vat tu ma ten phai cat moi thanh ten goi: chu SP duyet ten ngan san co de hon ten bi cat
    return n.get("loai") == "vật tư" and khoa(ten_ngan_vat_tu(n.get("name"))) != khoa(n.get("name"))


def _thu_tu(n: dict) -> tuple:
    """Thu tu nut trong o: so lan nguoi dung chon ma tren MES truoc (tan suat chon > tan suat fact, chu SP 02/10), roi
    co dung trong 90 ngay (may TMS phan lon 0 luot), ten ngan, theo so lan."""
    return (-(n.get("chon") or 0), n["freq"] <= 0, _ten_dai(n), -n["freq"], n["node_id"])


def nguon_cua(g: dict) -> str:
    if len(g["nodes"]) > 1:
        return "mo_ho"
    if g.get("tu_khoa"):
        return "go_tay"
    if g["chat"]:
        return "chat"
    if g["eval"]:
        return "eval"
    if g["nodes"][0].get("chon"):
        return "chon"
    return "tan_suat"


def chon_o(groups: list, q: int = SO_DONG_MOI_O, max_per_node: int = None) -> list:
    """Chon nhom cho MOT o, tong so dong (= tong so nut cua cac nhom) toi da q. Tra ve danh sach nhom da chon."""
    picked, used = [], 0
    taken, count = set(), {}
    # Ten mo ho chi nghe tu luat (khong ai noi) toi da nua o: "model G5097" 7 nut / "magnet" 8 nut se chiem tron o,
    # chu SP khong con thay ten nao khac cua loai do
    mo_ho_max = max(2, q // 2)

    def take(g):
        nonlocal used
        size = len(g["nodes"])
        if g["khoa"] in taken or used + size > q:
            return False
        if size > mo_ho_max and not (g.get("tu_khoa") or g["chat"] or g["eval"]):
            return False
        ids = [n["node_id"] for n in g["nodes"]]
        if max_per_node is not None and any(count.get(i, 0) >= max_per_node for i in ids):
            return False
        taken.add(g["khoa"])
        picked.append(g)
        used += size
        for i in ids:
            count[i] = count.get(i, 0) + 1
        return True

    # Ten nghe trong chat/eval truoc, nhung moi nut mot ten o vong nay: chat lap mot cau 39 lan ("line CA01", "ca01",
    # "line case" cung la CA01) se lap day o bang mot hai line
    # Ma tran ("ca01") xep sau ten co tu goi kem ("line CA01"): ma tran khop moi cau co ten kia nen luon dem nhieu hon,
    # nhung khong cho chu SP biet them gi ve cach goi
    # Tu khoa nguoi dung go tren MES dung truoc het (chu SP chot thu tu tu_khoa > chat > tan_suat, 02/10), cung moi
    # nut mot ten. Tu khoa thuong la ma tran — khong ap luat "ma tran xep sau" cho no: do chinh la cach ho goi.
    typed = [g for g in groups if g.get("tu_khoa")]
    for g in sorted(typed, key=lambda g: (-g["tu_khoa"], _thu_tu(g["nodes"][0]), g["khoa"])):
        if not any(count.get(n["node_id"], 0) for n in g["nodes"]):
            take(g)
    heard = [g for g in groups if (g["chat"] or g["eval"]) and not g.get("tu_khoa")]
    for g in sorted(heard, key=lambda g: (" " not in g["ten_goi"], -g["chat"], -g["eval"], _thu_tu(g["nodes"][0]),
                                          g["khoa"])):
        if not any(count.get(n["node_id"], 0) for n in g["nodes"]):
            take(g)
    by_key = {g["khoa"]: g for g in groups}
    nodes = {}
    for g in groups:
        for n in g["nodes"]:
            nodes[n["node_id"]] = n
    order = sorted(nodes.values(), key=_thu_tu)
    # Vong r: chi nut dang co <= r ten moi duoc them mot ten -> moi nut co mot ten truoc khi nut nao co ten thu hai
    for rnd in range(max([len(n.get("variants") or []) for n in order] + [0]) + 1):
        for n in order:
            if used >= q:
                return picked
            if count.get(n["node_id"], 0) > rnd:
                continue
            for v in n.get("variants") or []:
                g = by_key.get(khoa(v))
                if g is not None and take(g):
                    break
    return picked


def so_dong_o(cell: list, q: int = SO_DONG_MOI_O) -> int:
    """It nut hon q (line TMS: 5 RUNNING) thi o bang so nut, toi thieu O_MIN — khong lap ten cua cung nut cho du."""
    n = len({m["node_id"] for g in cell for m in g["nodes"]})
    return max(O_MIN, min(q, n))


def so_lan(g: dict, n: dict, src: str) -> int:
    """so_lan_dung: go tay -> so lan go ten nay; chon -> so lan chon ma cua nut; con lai -> tan suat fact 90 ngay."""
    if g.get("tu_khoa"):
        return g["tu_khoa"]
    if src == "chon":
        return n["chon"]
    return n["freq"]


def chon_dong(groups: list, q: int = SO_DONG_MOI_O) -> list:
    """Chia theo o (nha may x loai) roi dat thanh dong CSV (chua stt). Dong co '@' bi bo o day — lop chan cuoi."""
    rows = []
    for fac in live_factories():
        for loai in LOAI:
            cell = [g for g in groups if g["factory"] == fac and g["loai"] == loai]
            for g in chon_o(cell, so_dong_o(cell, q), MAX_TEN_MOI_NUT.get(loai)):
                src = nguon_cua(g)
                for n in g["nodes"]:
                    r = {"nha_may": fac, "loai": loai, "ten_goi": g["ten_goi"], "ma": n["code"],
                         "ten_danh_muc": n.get("ten_danh_muc") or n.get("name") or "", "node_id": n["node_id"],
                         # tu khoa: so lan go (chu SP can biet ten nay duoc go bao nhieu lan), con lai: tan suat ma
                         "nguon": src, "so_lan_dung": so_lan(g, n, src), "dung_sai": "",
                         "sua_thanh": ""}
                    if not co_email(r):
                        rows.append(r)
    for i, r in enumerate(rows, 1):
        r["stt"] = i
    return rows


def kiem_mo_ho(rows: list, toan_bo: list) -> list:
    """Kiem SAU khi chon, tren toan bo danh muc RUNNING: moi ten_goi trong file phai co du moi nut cung ten (cung nha
    may, cung loai), va nguon = mo_ho khi va chi khi co hon mot nut."""
    index = {k: {int(n["node_id"]) for n in ns} for k, ns in lap_chi_muc(toan_bo).items()}
    file_ids = {}
    for r in rows:
        file_ids.setdefault((r["nha_may"], r["loai"], khoa(r["ten_goi"])), []).append(r)
    errs = []
    for key, rs in file_ids.items():
        want = index.get(key, set())
        got = {int(r["node_id"]) for r in rs}
        if not want or not got <= want:
            # ten / nut khong sinh ra tu toan_bo (vd toan_bo rong khi kiem file cu): bao, khong doan
            errs.append("%s/%s '%s': nut %s khong co trong danh muc RUNNING" % (key[0], key[1], rs[0]["ten_goi"],
                                                                              sorted(got - want)))
            continue
        if got != want:
            errs.append("%s/%s '%s' thieu nut cung ten: %s" % (key[0], key[1], rs[0]["ten_goi"], sorted(want - got)))
        mo_ho = len(want) > 1
        if any((r["nguon"] == "mo_ho") != mo_ho for r in rs):
            errs.append("%s/%s '%s': %d nut nhung nguon %s" % (key[0], key[1], rs[0]["ten_goi"], len(want),
                                                             sorted({r["nguon"] for r in rs})))
    return errs


def kiem_dong(rows: list) -> list:
    """Loi hinh dang file (khong can DB): tong dong, moi o, khong '@'."""
    errs = []
    if not TONG_MIN <= len(rows) <= TONG_MAX:
        errs.append("tong %d dong, can %d-%d" % (len(rows), TONG_MIN, TONG_MAX))
    for fac in live_factories():
        for loai in LOAI:
            k = sum(1 for r in rows if r["nha_may"] == fac and r["loai"] == loai)
            if k < O_MIN:
                errs.append("o %s / %s chi %d dong (can >= %d)" % (fac, loai, k, O_MIN))
    if any(co_email(r) for r in rows):
        errs.append("co dong chua '@'")
    # Vong 6: file da qua tay nguoi (Excel) — gia tri la thi kiem_mo_ho / kiem_db se nem loi giua chung
    seen = set()
    for i, r in enumerate(rows, 1):
        if r.get("nguon") not in NGUON:
            errs.append("dong %d: nguon la %r" % (i, r.get("nguon")))
        if r.get("loai") not in LOAI or r.get("nha_may") not in live_factories():
            errs.append("dong %d: nha_may/loai la %r/%r" % (i, r.get("nha_may"), r.get("loai")))
        # [0-9] chu khong isdigit(): "²", "①" la digit voi Python nhung int() nem loi
        if not re.fullmatch(r"[0-9]+", str(r.get("node_id", ""))):
            errs.append("dong %d: node_id khong phai so (%r)" % (i, r.get("node_id")))
        # trung theo khoa(ten_goi): "base " va "BASE" la cung mot ten voi chu SP va voi kiem_mo_ho
        key = (r.get("nha_may"), r.get("loai"), khoa(r.get("ten_goi")), str(r.get("node_id")))
        if key in seen:
            errs.append("dong %d: trung (nha_may, loai, ten_goi, node_id) %s" % (i, key))
        seen.add(key)
    return errs


NGUON = ("go_tay", "mo_ho", "chon", "chat", "eval", "tan_suat")


def kiem_tho(header: list, raw: list) -> list:
    """Kiem file NGUYEN TREN DIA (truoc mo_o): tieu de dung COLUMNS, moi dong du cot, khong o nao bat dau bang ky tu
    cong thuc ma thieu "'" (file sua tay bang Excel / script khac roi gui di se chay cong thuc)."""
    errs = []
    if header != COLUMNS:
        errs.append("tieu de %s, can %s" % (header, COLUMNS))
    for i, row in enumerate(raw, 2):
        if len(row) != len(header):
            errs.append("dong %d (tinh ca tieu de): %d cot, tieu de %d cot" % (i, len(row), len(header)))
        bad = [c for c in row if c[:1] in _NGUY_HIEM]
        if bad:
            errs.append("dong %d: o chua boc \"'\" (CSV injection): %r" % (i, bad[0][:30]))
        # ky tu dieu khien (NUL...) trong o: psql cua kiem_db se tu choi ca cau -> CoreError traceback thay vi loi gon
        ctl = [c for c in row if any(ord(ch) < 32 and ch not in "\t\r\n" or ord(ch) == 127 for ch in c)]
        if ctl:
            errs.append("dong %d: o co ky tu dieu khien: %r" % (i, ctl[0][:30]))
    return errs


# Excel coi o bat dau bang cac ky tu nay la cong thuc (CSV injection). "'" cung duoc boc de doc lai khong mat chu.
_NGUY_HIEM = ("=", "+", "-", "@", "\t", "\r")


def boc_o(v) -> str:
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in _NGUY_HIEM or s[:1] == "'" else s


def mo_o(s: str) -> str:
    if s and s[0] == "'" and len(s) > 1 and (s[1] in _NGUY_HIEM or s[1] == "'"):
        return s[1:]
    return s


def ghi_csv(rows: list, path: str) -> None:
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    # utf-8-sig: Excel tren Windows chi doc dung tieng Viet khi co BOM
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({c: boc_o(r.get(c, "")) for c in COLUMNS})


def doc_csv(path: str) -> list:
    """Doc lai file ghi_csv: bo tien to "'" chong CSV injection (ma "-RA1" phai so dung voi kg_node)."""
    return doc_csv_tho(path)[2]


def doc_csv_tho(path: str) -> tuple:
    """(tieu de, cac dong nguyen tren dia, dong dict da mo_o). Sai ma hoa / khong co file -> UnicodeError / OSError
    (main --kiem bat va bao mot dong)."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        raw = list(csv.reader(f))
    if not raw:
        return [], [], []
    header, body = raw[0], raw[1:]
    rows = [{k: mo_o(v) for k, v in zip(header, row)} for row in body]
    return header, body, rows


# ----------------------------------------------------------------------------------------------- doc nguon
def doc_eval(eval_dir: str) -> list:
    """Chi dong `question:` — phan expect co ten cot / so lieu, khong phai cach nguoi dung noi."""
    out = []
    for fn in EVAL_FILES:
        p = os.path.join(eval_dir, fn)
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8") as f:
            for ln in f:
                m = re.match(r"\s*-?\s*question:\s*(.+?)\s*$", ln)
                if m:
                    out.append(m.group(1).strip("\"'"))
    return out


def doc_chat() -> list:
    """Noi dung tin nhan nguoi dung trong sun_postgres. CHI cot content — khong user, conversation hay gio."""
    args = shlex.split(os.getenv(CHAT_EXEC_ENV, "").strip() or CHAT_EXEC_DEFAULT)
    sql = "SELECT coalesce(json_agg(content), '[]') FROM messages WHERE role = 'user';\n"
    p = subprocess.run(args + ["-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-f", "-"], input=sql,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    if p.returncode != 0:
        raise RuntimeError("doc chat thoat %d: %s" % (p.returncode, (p.stderr or "").strip()[-500:]))
    return [t for t in json.loads(p.stdout or "[]") if t]


# B07d (gop vao B07a, chu SP dong y 02/10): tu khoa nguoi dung go tren MES, tu t_user_action_log.i_param cua BAN SAO
# raw trong sun_dw. CHI cac khoa tham so la o tim kiem / chon ma — i_param con chua password, email, noi dung phieu:
# khong bao gio doc khoa nao ngoai mau nay. Khong doc i_user_id / i_url / gio cua tung dong.
# Hai nhom (B07a vong 4): "go tay" = o chu tu do (searchKeyword, keyword, search, moi khoa *Name) — cach nguoi dung
# goi; "chon" = ma chon tu o chon (materialCode, supplier, lineCode...) — chi la tan suat. Khoa danh sach
# (equipmentCodes...) KHONG doc: man hinh tu gui ca danh sach moi lan lam moi (vong 3: 11 may TMS ~21.57x lan).
TU_KHOA_GO_TAY = ("searchKeyword", "keyword", "search")
TU_KHOA_CHON = ("materialCode", "exactMaterialCode", "modelCode", "supplier", "partnerCode", "equipmentCode",
                "lineCode", "processCode", "code")
# *Name ma la ten nguoi / trang / file: khong doc (ten nguoi khong duoc vao bo nho chu dung noi gi file)
TU_KHOA_NAME_CAM = ("user", "employee", "full", "first", "last", "worker", "person", "member", "creat", "updat",
                    "modif", "approv", "login", "account", "page", "file", "sheet", "table", "sort", "column", "display",
                    "nick", "contact", "manager", "owner", "staff", "operator", "inspector", "request", "receiv",
                    "send", "sign", "writer", "author", "charge", "leader", "host", "role", "group", "dept", "department")
TU_KHOA_NGAY = 365
# i_param dai toi 29 MB (phieu, danh sach nhan) — o tim kiem khong bao gio dai vay
TU_KHOA_PARAM_MAX = 4000
TU_KHOA_GIA_TRI_MAX = 100
TU_KHOA_TIMEOUT = 1200


def la_khoa_go_tay(k: str) -> bool:
    return k in TU_KHOA_GO_TAY or (k.endswith("Name") and len(k) > 4)


def khoa_tham_so_hop_le(k: str) -> bool:
    """Cung luat voi SQL (lop chan thu hai o Python: VALUES gia / file tam sua tay khong lot khoa cam)."""
    if k in TU_KHOA_GO_TAY or k in TU_KHOA_CHON:
        return True
    return (bool(re.fullmatch(r"[A-Za-z]+Name", k)) and len(k) > 4
            and not any(k.lower().startswith(c) for c in TU_KHOA_NAME_CAM))


def sql_tu_khoa(moc: str, rel: str = "t_user_action_log", ngay: int = TU_KHOA_NGAY) -> str:
    """Mot lan quet, GOP DEM ngay trong SQL: ra (src, k, v, n) — khong co dong tho nao roi DB. rel thay duoc de chay
    cung cau SQL tren VALUES gia. Ca kich ban chay trong BEGIN READ ONLY ... ROLLBACK."""
    keys = "|".join(TU_KHOA_GO_TAY + TU_KHOA_CHON + ("[A-Za-z]+Name",))
    cam = "|".join(TU_KHOA_NAME_CAM)
    return """BEGIN READ ONLY;
SET LOCAL statement_timeout = '{to}s';
WITH src AS (SELECT i_param, i_start_time_request FROM {rel}),
p AS (SELECT i_param AS s FROM src
      WHERE i_start_time_request > DATE '{moc}' - {ngay}
        AND length(i_param) BETWEEN 3 AND {pmax}
        AND i_param ~ '({keys})'),
qs AS (SELECT 'q'::text AS src, m[1] AS k, m[2] AS v
       FROM p CROSS JOIN LATERAL regexp_matches(p.s, '(?:^|[?&])({keys})=([^&]*)', 'g') m
       WHERE p.s !~ '^\\s*[\\[{{]'),
js AS (SELECT 'j'::text AS src, kv.key AS k, kv.value #>> '{{}}' AS v
       FROM p CROSS JOIN LATERAL jsonb_each(
              CASE WHEN p.s ~ '^\\s*[{{]' AND pg_input_is_valid(p.s, 'jsonb') THEN p.s::jsonb ELSE '{{}}'::jsonb END) kv
       WHERE kv.key ~ '^({keys})$' AND jsonb_typeof(kv.value) = 'string')
SELECT coalesce(json_agg(t), '[]') FROM (
  SELECT src, k, v, count(*) AS n FROM (SELECT * FROM qs UNION ALL SELECT * FROM js) u
  WHERE v IS NOT NULL AND length(v) BETWEEN 2 AND {vmax} * 3
    AND NOT (k ~ 'Name$' AND (k = 'Name' OR k ~* '^({cam})'))
  GROUP BY 1, 2, 3) t;
ROLLBACK;
""".format(to=TU_KHOA_TIMEOUT, rel=rel, moc=moc, ngay=int(ngay), pmax=TU_KHOA_PARAM_MAX, keys=keys, cam=cam,
           vmax=TU_KHOA_GIA_TRI_MAX)


def gop_tu_khoa(rows: list) -> dict:
    """(src, k, v, n) -> {khoa: {"hien": dang go nhieu nhat, "keys": {ten khoa tham so: so lan}}}. Query string thi
    giai ma %xx / '+'. Bo gia tri co dau phay (danh sach man hinh tu gui), co '@', qua dai, khong co chu/so, va khoa
    tham so ngoai luat."""
    from urllib.parse import unquote_plus
    out, forms = {}, {}
    for r in rows:
        key = str(r.get("k") or "")
        if not khoa_tham_so_hop_le(key):
            continue
        v = str(r.get("v") or "")
        if r.get("src") == "q":
            v = unquote_plus(v)
        s = re.sub(r"\s+", " ", unicodedata.normalize("NFC", v)).strip()
        if not s or "," in s or "@" in s or len(s) > TU_KHOA_GIA_TRI_MAX or not re.search(r"\w", s):
            continue
        k = khoa(s)
        if len(k) < KHOA_MIN:
            continue
        n = int(r.get("n") or 0)
        e = out.setdefault(k, {"hien": s, "keys": {}})
        e["keys"][key] = e["keys"].get(key, 0) + n
        f = forms.setdefault(k, {})
        f[s] = f.get(s, 0) + n
    for k, f in forms.items():
        out[k]["hien"] = sorted(f.items(), key=lambda x: (-x[1], x[0]))[0][0]
    return out


def so_go_chon(kw: dict) -> tuple:
    """(so lan go tay, so lan chon) cua mot tu khoa da gop. Khoa ngoai luat (password, userName...) va so khong phai
    nguyen >= 0 bi bo: file --tu-khoa-file co the da bi sua tay, khong duoc dua khoa cam vao lai qua duong nay."""
    go = chon = 0
    for k, n in (kw.get("keys") or {}).items():
        if not _so_dem_hop_le(n) or not khoa_tham_so_hop_le(str(k)):
            continue
        if la_khoa_go_tay(k):
            go += n
        else:
            chon += n
    return go, chon


def _so_dem_hop_le(n) -> bool:
    return isinstance(n, int) and not isinstance(n, bool) and n >= 0


def loc_da_khop(kws: dict, toan_bo: list) -> dict:
    """Chi giu tu khoa khop khoa cua mot nut danh muc cung nha may (o bat ky loai nao). Ket qua nay moi duoc giu lai /
    ghi file tam — tu khoa khong khop co the la bat cu gi nguoi dung go."""
    keys = {(f, k) for (f, _l, k) in lap_chi_muc(toan_bo)}
    return {fac: {k: v for k, v in d.items() if (fac, k) in keys} for fac, d in (kws or {}).items()}


def ghi_tu_khoa_tam(kws: dict) -> str:
    """Ghi tu khoa DA KHOP vao thu muc mkdtemp (khong commit, khong nam trong repo). Tra ve duong dan file."""
    import tempfile
    d = tempfile.mkdtemp(prefix="sun_b07_tu_khoa_")
    p = os.path.join(d, "tu_khoa_da_khop.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(kws, f, ensure_ascii=False, sort_keys=True)
    os.chmod(p, 0o600)
    return p


def doc_tu_khoa_tam(path: str) -> dict:
    """Doc file ghi_tu_khoa_tam. Sai dang bat ky cho nao -> ValueError (main thoat 2); khoa tham so ngoai luat bi bo."""
    with open(path, encoding="utf-8") as f:
        d = json.load(f)  # rong / hong -> JSONDecodeError (la ValueError)
    if not isinstance(d, dict):
        raise ValueError("file tu khoa la (khong phai object): %s" % path)
    out = {}
    for fac, kws in d.items():
        if fac not in live_factories() or not isinstance(kws, dict):
            raise ValueError("file tu khoa la: nha may %r" % fac)
        out[fac] = {}
        for k, kw in kws.items():
            if not (isinstance(kw, dict) and isinstance(kw.get("hien"), str) and isinstance(kw.get("keys"), dict)
                    and all(isinstance(x, str) and _so_dem_hop_le(n) for x, n in kw["keys"].items())):
                raise ValueError("file tu khoa la: muc %s/%r can {hien: str, keys: {str: so nguyen >= 0}}" % (fac, k))
            keys = {x: n for x, n in kw["keys"].items() if khoa_tham_so_hop_le(x)}
            if keys:
                out[fac][k] = {"hien": kw["hien"], "keys": keys}
    return out


def doc_tu_khoa(raw_dbs: dict) -> dict:
    """{nha may: ten DB raw} -> {nha may: gop_tu_khoa(...)}. Doc bang role chu kho (sun_reader khong co quyen schema
    public cua raw), trong transaction READ ONLY, mot lan quet moi DB."""
    from app.dw import load_raw as lr
    out = {}
    for fac, db in raw_dbs.items():
        m = re.fullmatch(r"raw_[a-z]+_(\d{4})(\d{2})(\d{2})", db or "")
        if not m:
            raise ValueError("ten DB raw la: %r" % db)
        # moc 365 ngay = ngay cua ban sao (ten DB), khong max() tren bang: them mot lan quet 12 trieu dong
        moc = "%s-%s-%s" % m.groups()
        args = lr._exec_prefix() + ["psql", "-U", lr._pg_user(), "-d", db, "-X", "-q", "-A", "-t", "-v",
                                    "ON_ERROR_STOP=1", "-f", "-"]
        p = subprocess.run(args, input=sql_tu_khoa(moc), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=TU_KHOA_TIMEOUT + 60)
        if p.returncode != 0:
            raise RuntimeError("doc tu khoa %s thoat %d: %s" % (db, p.returncode, (p.stderr or "").strip()[-500:]))
        rows = json.loads((p.stdout or "").strip() or "[]")
        out[fac] = gop_tu_khoa(rows)
        # chi so luong — gia tri chua khop danh muc co the la bat cu gi nguoi dung go, khong ghi ra log
        log.info("%s (%s): %d nhom (khoa, gia tri), %d tu khoa sau chuan hoa", fac, db, len(rows), len(out[fac]))
    return out


def _json(sql: str, what: str) -> list:
    from app.dw import build_sun_core as bsc
    out = bsc._reader("SELECT coalesce(json_agg(t), '[]') FROM (%s) t" % sql, what).strip()
    return json.loads(out or "[]")


def _lit(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def _cutoff(table: str, f: str) -> str:
    # 90 ngay tinh tu ngay moi nhat CUA BANG: kho la ban sao ngoai tuyen, hom nay co the chua co du lieu
    return "date > (SELECT max(date) FROM core.%s WHERE factory = %s) - %d" % (table, f, NGAY)


def doc_danh_muc() -> list:
    nodes = []
    for fac in live_factories():
        f = _lit(fac)
        scan = "core.fact_production_scan WHERE factory = %s AND %s" % (f, _cutoff("fact_production_scan", f))
        defect = "core.fact_defect WHERE factory = %s AND %s" % (f, _cutoff("fact_defect", f))
        move = "core.fact_stock_move WHERE factory = %s AND %s" % (f, _cutoff("fact_stock_move", f))
        q = {
            "line": """SELECT n.node_id, n.code, n.name, coalesce(s.c, 0) + coalesce(d.c, 0) AS freq
                FROM core.kg_node n
                LEFT JOIN (SELECT line_id AS id, count(*) c FROM {scan} GROUP BY 1) s ON s.id = n.node_id
                LEFT JOIN (SELECT line_id AS id, count(*) c FROM {defect} GROUP BY 1) d ON d.id = n.node_id
                WHERE n.factory = {f} AND n.node_type = 'line' AND n.state = 'RUNNING'""",
            "công đoạn": """SELECT n.node_id, n.code, n.name, coalesce(s.c, 0) + coalesce(d.c, 0) AS freq,
                       o.lines, o.ws_names
                FROM core.kg_node n
                LEFT JOIN (SELECT process_id AS id, count(*) c FROM {scan} GROUP BY 1) s ON s.id = n.node_id
                LEFT JOIN (SELECT process_id AS id, count(*) c FROM {defect} GROUP BY 1) d ON d.id = n.node_id
                LEFT JOIN (SELECT process_id AS id, array_agg(DISTINCT line_code) AS lines,
                                  array_agg(DISTINCT workstation_name) FILTER (WHERE workstation_name IS NOT NULL
                                                                               AND state = 'RUNNING') AS ws_names
                           FROM core.dim_org WHERE factory = {f} GROUP BY 1) o ON o.id = n.node_id
                WHERE n.factory = {f} AND n.node_type = 'process' AND n.state = 'RUNNING'""",
            "máy": """SELECT n.node_id, n.code, n.name, e.equipment_class_name AS class_name, coalesce(s.c, 0) AS freq
                FROM core.kg_node n
                JOIN core.dim_equipment e ON e.factory = n.factory AND e.equipment_id = n.node_id
                LEFT JOIN (SELECT workstation_id AS id, count(*) c FROM {scan} GROUP BY 1) s ON s.id = e.workstation_id
                WHERE n.factory = {f} AND n.node_type = 'equipment' AND n.state = 'RUNNING'""",
            # model = nut material ma PO tro toi (model_material_id); ma model cua PO phai trung ma nut (kiem o --kiem)
            "model": """SELECT n.node_id, n.code, n.name, coalesce(p.c, 0) + coalesce(s.c, 0) AS freq
                FROM (SELECT DISTINCT model_material_id AS id FROM core.fact_production_order
                      WHERE factory = {f} AND model_material_id IS NOT NULL) m
                JOIN core.kg_node n ON n.factory = {f} AND n.node_type = 'material' AND n.node_id = m.id
                LEFT JOIN (SELECT model_material_id AS id, count(*) c FROM core.fact_production_order
                           WHERE factory = {f} AND plan_date > (SELECT max(plan_date) FROM core.fact_production_order
                                                                WHERE factory = {f}) - {ngay}
                           GROUP BY 1) p ON p.id = n.node_id
                LEFT JOIN (SELECT model_code AS code, count(*) c FROM {scan} GROUP BY 1) s ON s.code = n.code
                WHERE n.state = 'RUNNING' ORDER BY freq DESC, n.node_id""",
            "vật tư": """SELECT n.node_id, n.code, n.name, coalesce(mv.c, 0) + coalesce(d.c, 0) AS freq
                FROM core.kg_node n
                LEFT JOIN (SELECT material_id AS id, count(*) c FROM {move} GROUP BY 1) mv ON mv.id = n.node_id
                LEFT JOIN (SELECT part_material_id AS id, count(*) c FROM {defect} GROUP BY 1) d ON d.id = n.node_id
                WHERE n.factory = {f} AND n.node_type = 'material' AND n.state = 'RUNNING'
                  AND n.node_id NOT IN (SELECT model_material_id FROM core.fact_production_order
                                        WHERE factory = {f} AND model_material_id IS NOT NULL)
                ORDER BY freq DESC, n.node_id""",
            "NCC": """SELECT n.node_id, n.code, n.name, coalesce(mv.c, 0) AS freq
                FROM core.kg_node n
                LEFT JOIN (SELECT partner_id AS id, count(*) c FROM {move} AND move_type = 'purchase' GROUP BY 1) mv
                       ON mv.id = n.node_id
                WHERE n.factory = {f} AND n.node_type = 'partner' AND n.state = 'RUNNING'
                ORDER BY freq DESC, n.node_id""",
        }
        for loai, sql in q.items():
            rows = _json(sql.format(f=f, scan=scan, defect=defect, move=move, ngay=NGAY),
                         "danh muc %s %s" % (fac, loai))
            for r in rows:
                r.update(factory=fac, loai=loai, node_id=int(r["node_id"]), freq=int(r["freq"] or 0))
                if loai == "công đoạn":
                    lines = ", ".join(x for x in (r.get("lines") or []) if x)
                    ws = sorted(x for x in (r.get("ws_names") or []) if x)
                    r["ten_danh_muc"] = "%s (line %s; trạm: %s)" % (r.get("name") or "", lines or "-",
                                                                   "; ".join(ws[:3]) + (" ..." if len(ws) > 3 else "")
                                                                   if ws else "-")
                if loai == "máy" and r.get("class_name"):
                    r["ten_danh_muc"] = "%s (%s)" % (r.get("name") or "", r["class_name"])
                nodes.append(r)
            log.info("%s %s: %d nut RUNNING", fac, loai, len(rows))
    return nodes


def ung_vien(toan_bo: list, top: int = TOP_CANDIDATES) -> list:
    """Top `top` nut theo so_lan_dung moi (nha may, loai) — chi nhung nut nay duoc xep vao o."""
    out = []
    for fac in live_factories():
        for loai in LOAI:
            cell = [n for n in toan_bo if n["factory"] == fac and n["loai"] == loai]
            out += sorted(cell, key=lambda n: (-n["freq"], n["node_id"]))[:top]
    return out


def kiem_db(rows: list) -> list:
    """SELECT doc lap: moi (nha_may, node_type, node_id) phai co trong core.kg_node VA ma phai dung ma cua nut do."""
    if not rows:
        return ["file rong"]
    vals = ",".join("(%s, %s, %d, %s)" % (_lit(r["nha_may"]), _lit(LOAI[r["loai"]]), int(r["node_id"]), _lit(r["ma"]))
                    for r in rows)
    # Ten cot KHONG duoc la "t": _json boc "FROM (...) t" va json_agg(t) se lay cot t thay vi ca dong
    sql = ("SELECT v.f AS f, v.t AS typ, v.i AS i, v.c AS c, n.code AS code "
           "FROM (VALUES %s) v(f, t, i, c) LEFT JOIN core.kg_node n ON n.factory = v.f AND n.node_type = v.t "
           "AND n.node_id = v.i WHERE n.code IS DISTINCT FROM v.c" % vals)
    errs, mat_0 = [], []
    for r in _json(sql, "kiem (factory, node_id)"):
        if mat_so_0(r["c"], r["code"]):
            mat_0.append(r)
            continue
        errs.append("khong khop: %s %s %s %s -> %s" % (r["f"], r["typ"], r["i"], r["c"], r["code"] or "<khong co nut>"))
    if mat_0:
        # Excel doc "0208" la so 208 roi luu lai: noi theo node_id van dung nut, chi canh bao (dieu phoi quyet 02/10)
        log.warning("%d ma mat so 0 dau (Excel): %s", len(mat_0),
                    ", ".join("%s->%s" % (r["c"], r["code"]) for r in mat_0[:10]) + (" ..." if len(mat_0) > 10 else ""))
    return errs


def mat_so_0(ma_file, ma_kg) -> bool:
    """ma trong file chi khac ma kg_node o so 0 dau ("208" vs "0208") — dau vet Excel, khong phai ma sai."""
    a, b = str(ma_file or ""), str(ma_kg or "")
    # chi ma TOAN SO ASCII: Excel chi doi o trong giong so; "6S1" / "1E5" khac "06S1" / "01E5" la ma sai that
    if not (re.fullmatch(r"[0-9]+", a) and re.fullmatch(r"[0-9]+", b)):
        return False
    return a != b and b.startswith("0") and b.lstrip("0") == a.lstrip("0") and len(a) < len(b)


def phan_tich_raw(s: str) -> dict:
    out = {}
    for part in (s or "").split(","):
        fac, _, db = part.partition("=")
        if fac.strip() not in live_factories() or not db.strip():
            raise ValueError("--tu-khoa: can dang FAC01=raw_tms_YYYYMMDD,DJVN1=raw_djvn_YYYYMMDD, nhan %r" % part)
        if fac.strip() in out:
            # ghi de im lang = quet nham ban sao cua nha may do ma khong ai biet
            raise ValueError("--tu-khoa: nha may %s lap lai" % fac.strip())
        out[fac.strip()] = db.strip()
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--xuat", metavar="CSV")
    g.add_argument("--kiem", metavar="CSV")
    g.add_argument("--sinh-alias", nargs=2, metavar=("CSV", "YAML"),
                   help="CSV da duyet -> YAML ten goi cho planner (chay --kiem truoc, loi thi khong ghi)")
    ap.add_argument("--tu-khoa", metavar="FAC01=raw_tms_YYYYMMDD,DJVN1=raw_djvn_YYYYMMDD",
                    help="kem --xuat: them tu khoa nguoi dung go tren MES (i_param cua ban sao raw, doc mot lan)")
    ap.add_argument("--tu-khoa-file", metavar="JSON",
                    help="kem --xuat: dung tu khoa da khop luu tu lan --tu-khoa truoc (file mkdtemp), khong quet raw")
    a = ap.parse_args(argv)
    if (a.tu_khoa or a.tu_khoa_file) and not a.xuat:
        ap.error("--tu-khoa / --tu-khoa-file chi dung kem --xuat")
    if a.tu_khoa and a.tu_khoa_file:
        ap.error("chon mot: --tu-khoa (quet raw) hoac --tu-khoa-file")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # doi so / file tu khoa sai -> thoat 2 nhu loi doi so, TRUOC khi doc chat / danh muc / raw
    try:
        raw_dbs = phan_tich_raw(a.tu_khoa) if a.tu_khoa else None
        kw_file = doc_tu_khoa_tam(a.tu_khoa_file) if a.tu_khoa_file else None
    except (OSError, ValueError) as e:
        log.error("%s", e)
        return 2
    if a.xuat:
        here = os.path.dirname(os.path.abspath(__file__))
        eval_q = doc_eval(os.path.join(here, "..", "..", "tests", "eval"))
        chat = doc_chat()
        log.info("eval %d cau, chat %d tin nhan nguoi dung", len(eval_q), len(chat))
        toan_bo = doc_danh_muc()
        kw = None
        if raw_dbs:
            # loc + ghi file tam NGAY sau khi doc: buoc sau hong thi chinh luat roi chay --tu-khoa-file, khong quet lai
            kw = loc_da_khop(doc_tu_khoa(raw_dbs), toan_bo)
            log.info("tu khoa da khop luu o %s (khong commit)", ghi_tu_khoa_tam(kw))
        elif kw_file is not None:
            kw = loc_da_khop(kw_file, toan_bo)
        groups = sinh_ung_vien(ung_vien(toan_bo), chat, eval_q, toan_bo, kw)
        khop = sorted((g for g in groups if g.get("tu_khoa")), key=lambda g: (-g["tu_khoa"], g["factory"], g["khoa"]))
        log.info("tu khoa go tay khop danh muc (khac ma): %d nhom", len(khop))
        for g in khop[:15]:  # chi tu khoa DA KHOP danh muc moi duoc in
            log.info("  %s / %s: '%s' go %d lan -> %d nut", g["factory"], g["loai"], g["ten_goi"], g["tu_khoa"],
                     len(g["nodes"]))
        rows = chon_dong(groups)
        errs = kiem_dong(rows) + kiem_mo_ho(rows, toan_bo)
        if errs:
            for e in errs:
                log.error(e)
            return 1
        ghi_csv(rows, a.xuat)
        log.info("ghi %d dong -> %s", len(rows), a.xuat)
        path = a.xuat
    elif a.sinh_alias:
        return sinh_alias(*a.sinh_alias)
    else:
        path = a.kiem
        toan_bo = None
    errs, rows = kiem_file(path, toan_bo)
    if rows is None:
        return 1
    for e in errs:
        log.error(e)
    log.info("kiem %s: %d dong, %d loi", path, len(rows), len(errs))
    return 1 if errs else 0


def kiem_file(path: str, toan_bo: list = None) -> tuple:
    """(loi, dong) cua --kiem. Khong doc duoc file -> (loi, None)."""
    # --kiem nhan file da qua tay nguoi: khong co file / sai ma hoa (Excel luu UTF-16, ANSI) -> mot dong loi, rc 1
    try:
        header, raw, rows = doc_csv_tho(path)
    except (OSError, UnicodeError, csv.Error) as e:
        log.error("khong doc duoc %s: %s", path, e)
        return ["khong doc duoc %s: %s" % (path, e)], None
    # hinh dang truoc: cot thieu / node_id chu thi cac buoc sau nem loi giua chung
    errs = kiem_tho(header, raw)
    if not errs:
        errs = kiem_dong(rows)
    if not errs:
        if toan_bo is None:
            toan_bo = doc_danh_muc()
        # doc lai tu file (qua boc/mo CSV) va kiem mo ho lan nua tren toan bo danh muc, doc lap voi buoc chon
        errs = kiem_mo_ho(rows, toan_bo) + kiem_db(rows)
    return errs, rows


# ----------------------------------------------------------------------------------------------- B07b: CSV -> YAML
DUNG_SAI = ("dung", "sai")


def kiem_duyet(rows: list) -> list:
    """Moi dong phai da duoc chu SP danh dau; sua_thanh chua co luat ap -> bao loi chu khong bo qua."""
    errs = []
    for r in rows:
        if r.get("dung_sai") not in DUNG_SAI:
            errs.append("stt %s: dung_sai la %r, can dung/sai" % (r.get("stt"), r.get("dung_sai")))
        if (r.get("sua_thanh") or "").strip():
            errs.append("stt %s: co sua_thanh %r — --sinh-alias chua ap sua_thanh, sua CSV truoc"
                        % (r.get("stt"), r.get("sua_thanh")))
    return errs


def muc_alias(rows: list) -> list:
    """Dong dung -> muc YAML, giu thu tu stt. Ma lay nguyen chuoi (06S1, 0208 khong duoc thanh so)."""
    out = []
    for r in sorted(rows, key=lambda r: int(r["stt"])):
        if r["dung_sai"] != "dung":
            continue
        out.append({"dong": int(r["stt"]), "nha_may": r["nha_may"], "loai": r["loai"],
                    "ten_goi": r["ten_goi"].strip(), "ma": r["ma"].strip(), "ten_danh_muc": r["ten_danh_muc"].strip()})
    return out


def ghi_alias(items: list, csv_path: str) -> str:
    """YAML co dinh: cung CSV -> cung tung byte (git diff chi hien dong doi that)."""
    import yaml

    head = ("# SINH TU DONG — khong sua tay. Nguon: %s (chu SP duyet).\n"
            "# python -m app.dw.ten_goi --sinh-alias <csv> <yaml>. dong = cot stt cua CSV.\n"
            % os.path.basename(csv_path))
    body = yaml.safe_dump({"ten_goi": items}, allow_unicode=True, sort_keys=False, width=200)
    return head + body


def sinh_alias(csv_path: str, yaml_path: str, toan_bo: list = None) -> int:
    errs, rows = kiem_file(csv_path, toan_bo)
    if rows is None:
        return 1
    errs = errs + kiem_duyet(rows)
    if errs:
        for e in errs:
            log.error(e)
        log.error("khong sinh %s: %d loi", yaml_path, len(errs))
        return 1
    items = muc_alias(rows)
    text = ghi_alias(items, csv_path)
    d = os.path.dirname(os.path.abspath(yaml_path))
    os.makedirs(d, exist_ok=True)
    with open(yaml_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    log.info("ghi %d ten goi (bo %d dong sai) -> %s", len(items), len(rows) - len(items), yaml_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
