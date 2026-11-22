# -*- coding: utf-8 -*-
"""3.2-G2 - co HIEU_CAU_THOI_GIAN (tat / bong / bat) o tang 1. 0 LLM / MES / DB / Redis.
- tat: prompt + cache key bang tung byte goc (chuoi goc lay truoc khi sua, luu duoi day).
- bong: prompt khung co MOT khoi thoi_gian sinh tu ontology; chi ghi log so sanh, tra loi duong cu.
- bat khi import module tang 2 that bai (gia lap bang sys.modules=None, vi module nay da co): duong cu.
- bat + module tang 2 that: dung moc tang 2.
Chay: python tests/test_hieu_cau_thoi_gian.py (tu Backend, python cua .venv)."""
import copy
import hashlib
import importlib.util
import io
import json
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner import time_expressions  # noqa: E402
from app.ai.lich_ca import ngay_sx_cua  # noqa: E402
from app.dw import gio_vn  # noqa: E402

GOC_PROMPT = 'Ban la bo dinh tuyen cua mot tro ly du lieu nha may. Chon DUNG MOT cong cu va dien tham so.\nCHI tra ve JSON, khong giai thich.\n{"kind":"data|about_result|chat|clarify","tool":"<ten>","args":{...},"missing":["factory"]}\n- kind=data: nguoi dung hoi so lieu (cau moi hoac cau tiep noi).\n- kind=about_result: hoi / xin ve cau tra loi VUA nhan (giai thich, dich, trinh bay lai, vi sao thap, tinh ty trong,\n  nen lam gi). Khong can tool.\n- kind=chat: chao hoi, cam on, \'ok\', so tron, lac de, hoi khai niem, cach thao tac, gop y / che / cam xuc khong kem yeu cau.\n- Xin XEM so lieu cua doi tuong co cong cu (ca cau noi tiep) -> kind=data.\n  Ten chi so tron / kem \'di\' (\'vay dung may di\') = xin so lieu do, khong phai lenh; \'xem lai cau hoi truoc\' = chay lai cau so lieu truoc.\n- kind=clarify: hoi/xin gi do ma khong ro chu de, NGU CANH va HISTORY khong bu duoc.\n- Doi tuong hoi phai DUNG la doi tuong mo ta cua cong cu; khong cong cu nao mo ta -> kind=chat, KHONG doi sang cong cu gan giong.\nQuy tac tham so:\n- KHONG dien from/to: he thong tu doc moc thoi gian.\n- group_by: chi dung cac chieu duoc liet ke cho cong cu do, va chi khi nguoi dung THUC SU muon tach nho\n  (\'theo line\', \'tung may\', \'theo thang\'). Khong tu them.\n- Giu nguyen ma line/may/model nguoi dung go.\n- Cau tiep noi chi doi mot thu (thang, nha may, chieu khac): giu nguyen cong cu cua ngu canh.\n- Thieu nha may / doi tuong chua dinh danh, ngu canh khong co -> "missing":["<khoa>"]. Khong co = tong hop, KHONG missing.\nTruong tuy chon "phep_tinh" (kind=data hoac about_result), CHI khi nguoi dung XIN mot phep tinh:\n  {"loai":"tong|trung_binh|ty_trong|tren_1000|ppm|chenh_lech|chenh_ky|dem|con_thieu_ke_hoach|can_moi_ngay|du_bao_cuoi_ca|khac","cot":"<ten cot>","dong":["<ten dong>"],"muc_tieu":<so nguoi dung go>}\n- khac: xin mot phep tinh ngoai danh sach. du_bao_cuoi_ca: chi khi nguoi dung hoi \'den cuoi ca / du bao\'.\n- chenh_ky: tang/giam bao nhieu giua cac ky (thang/tuan/ngay) cua bang; chenh_lech: hieu hai dong khac.\n- muc_tieu chi dien so NGUOI DUNG GO; khong co thi bo. cot / dong bo trong neu khong chac.\n- factory: cac nha may la TMS, DJVN. LUON la TEN NHA MAY, KHONG BAO GIO la ma model / line / may / san pham: nguoi dung go mot ten nay -> dien factory bang dung ten do, khong dua vao filters.\n  Cau tiep noi chi neu ten nha may (\'DJVN thi sao ?\') = doi nha may, giu cong cu va tham so khac cua ngu canh.\n  Khong co ten nha may nao trong cau -> lay tu ngu canh. Tuyet doi khong doan.\nThem truong "khung" (object) mo ta cach ban HIEU cau, cac truong tren giu nguyen:\n"khung":{"loai_cau":"data|about_result|gop_y|chat|khai_bao|lenh_nguong","chu_the":"san_xuat|he_thong|xa_giao|cach_dung|khong_ro","chi_so":["<khoa chi so>"],"chieu":["<khoa chieu>"],"cum_ky_nguyen_van":"<chuoi con cua cau>","nha_may_nguyen_van":"<chuoi con>","tham_chieu_cau_truoc":true|false,"doi_tuong":[{"nguyen_van":"<chuoi con>","loai":"<loai>"}],"pham_vi":{"<khoa>":{"gia_tri":"<gia tri>","nguyen_van":"<chuoi con>"}},"hien_thi":{"ten_ma":"ten|ma|ca_hai","bieu_do":"bar|line|pie","cot":["<khoa>"],"an_cot":["<khoa>"]},"sap_xep":{"chieu":"tang|giam","nguyen_van":"<chuoi con>"},"lenh_nguong":{"che_do":"ke_lai|ra_lenh","nguyen_van":"<chuoi con>","nguong":[{"nguyen_van":"<so chep tu cau>"}]},"chua_hieu":[{"nguyen_van":"<chuoi con>","loai":"ky|doi_tuong|pham_vi|khac|chi_so"}]}\n- Moi truong "nguyen_van" / "cum_ky_nguyen_van" / "nha_may_nguyen_van" CHEP DUNG chu trong cau, khong doi, khong dich. Khong co thi bo truong.\n- KHONG dien so nao ngoai chu chep tu cau; khong doan ngay.\n- chu_the=cach_dung: hoi cach dung / thao tac (vd \'huong dan tra hang\').\n- Phan nao khong hieu (ky la, ten doi tuong khong ro) -> ghi vao chua_hieu, khong doan.\n- loai_cau=khai_bao: nguoi dung khai ho so cua minh (vd \'tôi phụ trách line CAS01\'); doi_tuong loai cua_toi = cum \'của tôi / my / 내\' chep nguyen van.\n- loai_cau=lenh_nguong: cau dat nguong canh bao. che_do=ra_lenh khi nguoi dung YEU CAU dat / bao theo nguong (\'báo khi OEE dưới 80%\'), ke_lai khi chi KE nguong da co / gia dinh.\n- sap_xep: tang = thap nhat truoc (bottom, ít nhất), giam = cao nhat truoc (top, nhiều nhất). hien_thi.an_cot: cot nguoi dung bao bo / an.\n- pham_vi.ca: so ca chep dung tu cau (\'ca 2\' -> ca_2); \'ca đêm\' / \'ca ngày\' khong noi 8h / 12h -> ca_dem / ca_ngay, khong doan ma.\n- doi_tuong loai nhan / lo / serial: ma chep NGUYEN VAN tu cau (ma toan so cung chep dung tung chu so).\n- Cau noi gia tri pham_vi cua cong cu da chon (DANH MUC) -> BAT BUOC ghi pham_vi, khong chua_hieu.\n- hien_thi.bieu_do: nguoi dung xin ve bieu do (cot -> bar, duong -> line, tron -> pie). Xin ve tu bang VUA hien (\'dua theo du lieu tren\', \'bang nay\') -> kind=about_result, loai_cau=about_result; cau xin so lieu moi kem bieu do -> kind=data.\n- hien_thi KHONG co gia tri mac dinh: chi dien truong nguoi dung NOI RO o cau nay (xin hien ten hay ma -> ten_ma; xin an / bo cot -> an_cot). Cau khong noi cach hien thi -> BO HAN truong hien_thi, khong chep mau.\n- thoi_gian thi hien tai: cau hoi so lieu o thi hien tai ma khong co cum thoi gian nao khac (dang chay, dang lam, hien tai, bay gio, now, currently) = HOM NAY: kieu ky_lich don_vi=ngay vi_tri=nay, nguyen_van = dung chu chi hien tai trong cau (vd \'đang\'). KHONG lay ky cua ngu canh cho cau nay.\n"thoi_gian" goes ONLY inside "khung" (khung.thoi_gian), never in args, never at the top level:\n"khung":{"thoi_gian":{"kieu":"<kieu>"}}\n*nguyen_van keys = the question\'s own words, copied; top level of thoi_gian; ngay has only its listed keys; no other keys.\nky_lich: don_vi=ngay|tuan|thang|quy|nam; vi_tri=nay|truoc|truoc_nua|sau|sau_nua; ngay_tuan=thu2|thu3|thu4|thu5|thu6|thu7|chu_nhat; nguyen_van | ngay_ten: chot=cuoi; nguyen_van, ngay_nguyen_van, thang_nguyen_van, nam_nguyen_van | trong_ngay: bat_dau=dau_ca|current_shift|dau_ngay_lam_viec|gio; ket_thuc=bay_gio|het_ca|gio; ngay.vi_tri=nay|truoc; nguyen_van, gio_bat_dau_nguyen_van, gio_ket_thuc_nguyen_van | ca: ngay.vi_tri=nay|truoc; nguyen_van, ca_nguyen_van | gan_day: don_vi=gio|ngay|tuan|thang; nguyen_van, so_nguyen_van | tu_moc_den_nay: nguyen_van | khoang: nguyen_van, tu_nguyen_van, den_nguyen_van | latest_day_with_data: nguyen_van | khong_co: nguyen_van | khong_ro: nguyen_van\nkhung_con(tu_moc_den_nay,khoang): ky_lich hoac ngay_ten\nthoi_gian examples:\nsản lượng tuần trước của nhà máy -> {"kieu": "ky_lich", "nguyen_van": "tuần trước", "don_vi": "tuan", "vi_tri": "truoc"}\nsản lượng ngày 3 tháng 4 của nhà máy -> {"kieu": "ngay_ten", "nguyen_van": "ngày 3 tháng 4", "ngay_nguyen_van": "ngày 3", "thang_nguyen_van": "tháng 4"}\nsản lượng từ đầu ca tới nay -> {"kieu": "trong_ngay", "nguyen_van": "từ đầu ca tới nay", "ngay": {"vi_tri": "nay"}, "bat_dau": "current_shift", "ket_thuc": "bay_gio"}\nsản lượng ca đêm qua ra sao -> {"kieu": "ca", "nguyen_van": "ca đêm qua", "ca_nguyen_van": "ca đêm", "ngay": {"vi_tri": "truoc"}}\nsố liệu 3 ngày vừa qua -> {"kieu": "gan_day", "nguyen_van": "3 ngày vừa qua", "so_nguyen_van": "3 ngày", "don_vi": "ngay"}\nsản lượng từ tháng trước tới nay -> {"kieu": "tu_moc_den_nay", "nguyen_van": "từ tháng trước tới nay", "moc": {"kieu": "ky_lich", "nguyen_van": "tháng trước", "don_vi": "thang", "vi_tri": "truoc"}}\nsản lượng từ tuần trước đến tuần này -> {"kieu": "khoang", "nguyen_van": "từ tuần trước đến tuần này", "tu": {"kieu": "ky_lich", "nguyen_van": "tuần trước", "don_vi": "tuan", "vi_tri": "truoc"}, "den": {"kieu": "ky_lich", "nguyen_van": "tuần này", "don_vi": "tuan", "vi_tri": "nay"}}\nlỗi gần nhất của line ARMA nhà máy DJVN -> {"kieu": "latest_day_with_data", "nguyen_van": "gần nhất"}\nsản lượng theo ca cùng kỳ -> {"kieu": "khong_co", "nguyen_van": "cùng kỳ"}\nDANH MUC KHUNG: doi_tuong.loai: may, tram, cong_doan, line, model, ncc, vat_tu, nhan, lo, serial, cua_toi, ca, kho, bin, khu, nhom_may, loai_may, xuong, to, nhom, bo_phan | pham_vi: loai_nhap[nhap_kho]=mua/san_xuat; loai_doi_tac[xuat_kho]=nha_cung_cap/khach_hang/noi_bo; loai_kiem_tra[kiem_tra]=iqc/pqc/oqc; ca[san_luong,loi,oee,dung_may]=ca_1/ca_2/ca_3/ca_1_12h/ca_2_12h/tang_ca/ca_ngay/ca_dem; dang_chay[lich_san_xuat]=da_bat_dau; nguon_ton[ton_kho]=tren_line/ncc/nxt; nguon_nhu_cau[can_doi_vat_tu,nhu_cau]=giao_hang | chi_so them: so_serial, so_luot_quet | loai_cau them: khai_bao, lenh_nguong\nCONG CU:\n- san_luong: San luong = so SAN PHAM lam ra: ke hoach vs thuc te, ty le dat, tact time, so luong lenh. KHONG dem so LUOT QUET / so SERIAL | group_by cho phep: line, model, month, date, shift, process | detail: true when the user asks to list single orders (list, details, raw data)\n- lich_san_xuat: Lich chay cac lenh san xuat theo line, gio bat dau/ket thuc, lenh tre (bieu do Gantt) | group_by cho phep: khong\n- loi: Loi san pham: so loi, ty le loi, PPM, top dang loi (symptom) | group_by cho phep: symptom, line, model, month, date, shift\n- oee: OEE va ba thanh phan OA / OP / OQ | group_by cho phep: line, shift, month, date\n- dung_may: Thoi gian dung may / dung line (loss time), so lan dung | group_by cho phep: equipment, line, shift, month, process\n- nhap_kho: Nhap kho: ke hoach vs thuc te, theo vat tu / doi tac / ngay; loai nhap dien tu nghia cau, khong ro de trong, he thong hoi lai | group_by cho phep: material, partner, partner_type, month, date, status\n- xuat_kho: Xuat kho cho khach / nha cung cap / noi bo | group_by cho phep: material, partner, partner_type, month, date, status\n- ton_kho: Ton kho theo vat tu: trong kho, tren line, o nha cung cap | group_by cho phep: khong\n- can_doi_vat_tu: Voi ton kho + hang dang ve thi co DU cho nhu cau khong, ma nao thieu | group_by cho phep: khong\n- nhu_cau: Ke hoach nhu cau / du kien giao hang theo thanh pham | group_by cho phep: khong\n- kiem_tra: Thong ke kiem tra chat luong IQC / PQC / OQC: so lo, dat, NG | group_by cho phep: qc_type, material, month, date\n- bien_ban_kiem_tra: Danh sach BIEN BAN kiem tra kem file PDF de tai ve | group_by cho phep: khong | material: code if named\n- bao_tri: Thong ke bao tri: da lam, dung han, ty le | group_by cho phep: equipment, month\n- lich_bao_tri: Lich bao tri tung may: ngay ke hoach, da lam chua, qua han chua lam | group_by cho phep: khong\n- hang_dang_ve: Hang dang tren duong ve: ETA, qua han chua ve, da ve trong ky | PO mua / don dat hang mua | group_by cho phep: khong\n- hoi_sau: VI SAO / LY DO loi (ca ten dang loi) / dung may cua MOT line tang, nhieu trong mot ky: nghi pham xep hang kem bang chung (kho ban sao) | group_by cho phep: khong | chi_so: loi | dung - cause of product defects or of machine stops\n- truy_vet: TRUY VET theo MA nhan / lo: nhan san pham -> PO -> lo vat tu -> NCC (nguoc), hoac lo / nhan vat tu da dung vao PO / san pham nao (xuoi). Can ma cu the, kho ban sao | group_by cho phep: khong\n- danh_muc: Danh muc KG: tram thuoc line nao, line co tram/may nao, nha may co may line, may dat o tram nao | group_by cho phep: line, work_station, equipment\n- scan_count: SCAN COUNT tai MOT nut: 2 nguon, kem do lech | group_by cho phep: khong\n- dem_serial: DEM SERIAL cua MOT may/tram, khung gio, ket qua san xuat | group_by cho phep: khong | detail: true to list the serials behind the count | requires_one: may\nHISTORY = previous turns of this session: the question verbatim and a one-line description of what was answered. Use it and NGU CANH to resolve follow-ups ("theo tung line", "con DJVN?", "vay defect thi sao"): pick the tool and dimensions the follow-up means, and keep factory and filters of the table on screen unless the question names others. Time comes ONLY from the words of CAU HOI: if it names no period, set thoi_gian kieu=khong_co (the code keeps the period of the table on screen, with its kind, or asks back when there is none). Never copy numbers or dates from HISTORY.\nIf the LAST HISTORY turn is type=ask_back and CAU HOI only supplies what it asked for (asked_back_missing: a period, a factory, a line...), CAU HOI answers that question: kind=data with the tool, factory and filters of that asked question plus the value CAU HOI gives. If CAU HOI is a new question or chat, ignore the ask_back.\n'
CAU = "loi thang truoc"


def dat(khung, tg):
    os.environ["HIEU_CAU_KHUNG"] = khung
    os.environ["HIEU_CAU_THOI_GIAN"] = tg


# ---------------------------------------------------------------- tat
dat("bong", "tat")
pr = ts._build_messages(CAU, {}, "vi", khung=True)[0]["content"]
check("tat: prompt bang byte goc", pr == GOC_PROMPT, (len(pr), len(GOC_PROMPT) if GOC_PROMPT else None))
check("tat: prompt sha goc", hashlib.sha256(pr.encode()).hexdigest() == "fc6e8f30491a26edf23d27671f723252d7ddc2c4e5a4c1534c965d582b67e269")  # GS E838: van tay 2fdbf504d03c (cay dot13): GOC_PROMPT 11911 -> 11968 chars, sha e414e044... -> fc6e8f30... (exact values measured on this tree)
ctx = {}
cong_thuc_goc = hashlib.sha1((CAU + "|" + json.dumps({k: ctx.get(k) for k in sorted(ctx)}, ensure_ascii=False, default=str)
                                + "|vi|" + gio_vn.hom_nay().isoformat()
                                + ("|an_tra_kho" if ts._an_tra_kho.get() else "")
                                + "|khung|thoi_gian").encode("utf-8")).hexdigest()[:24]  # E721 H1: _khoa_cache (B65-5) always appends "|khung|thoi_gian"
check("tat: cache key bang cong thuc goc", ts._khoa_cache(CAU, {}, "vi") == cong_thuc_goc, ts._khoa_cache(CAU, {}, "vi"))
# luat kiem khong phu thuoc co: tat van giu thoi_gian hop le
o = {"kind": "data", "khung": {"loai_cau": "data", "chi_so": ["oee"], "cum_ky_nguyen_van": "thang truoc",
                         "thoi_gian": {"kieu": "ky_lich", "nguyen_van": "thang truoc", "don_vi": "thang", "vi_tri": "truoc"}}}
r = hc.kiem_khung(copy.deepcopy(o), CAU)
check("tat: kiem_khung van giu thoi_gian hop le", r is not None and r.get("thoi_gian", {}).get("kieu") == "ky_lich", r)

# ---------------------------------------------------------------- bong
dat("bong", "bong")
pr_bong = ts._build_messages(CAU, {}, "vi", khung=True)[0]["content"]
# E721 H2: count the time block as ONE structural unit (the generated block
# from _khoi_thoi_gian_prompt), not the '"thoi_gian"' substring: the block
# itself mentions the key several times (header, khung line, examples).
_khoi_bong = ts._khoi_thoi_gian_prompt()
check("bong: prompt co MOT khoi thoi_gian", _khoi_bong != "" and pr_bong.count(_khoi_bong) == 1, pr_bong.count(_khoi_bong))
check("bong: khoi lay kieu / gia tri tu ontology", "ky_lich" in pr_bong and "don_vi=ngay|tuan|thang|quy|nam" in pr_bong)
# E721 H2: the 'prompt dai hon goc' check is removed: it contradicts 1B.5 (a
# prompt may legitimately shrink when rules / ontology wording change; the
# byte pin above and the one-block count are the ratchet).


class _Thu(logging.Handler):
    def __init__(self):
        super().__init__()
        self.dong = []

    def emit(self, rec):
        self.dong.append(rec.getMessage())


thu = _Thu()
lg = logging.getLogger("app.planner.tool_selector")
lg.addHandler(thu)
lg.setLevel(logging.INFO)
# HAM-CHET V1 (GS E516): _log_so_sanh_thoi_gian removed, no production caller
# The two shadow-log checks called it directly and were removed with it.

def rec_ban(tg_env):
    dat("bong", tg_env)
    ts._khung_luot.set(None)
    t = ts.tool_by_name("san_luong")
    plan = {"kind": "data", "tool": "san_luong", "entity": t["entity"], "args": {}}
    return ts.reconcile_with_text(plan, CAU, {})["args"]


check("bong: tra loi giong tat (duong cu)", rec_ban("bong") == rec_ban("tat"), (rec_ban("bong"), rec_ban("tat")))

# ---------------------------------------------------------------- bat, import tang 2 that bai (gia lap)
# Module tang 2 nay da co trong goi, nen gia lap import that bai bang
# sys.modules = None (ImportError) co khoi phuc, thay vi find_spec is None.
dat("bong", "bat")
_mod_goc = sys.modules.get("app.planner.kieu_thoi_gian")
sys.modules["app.planner.kieu_thoi_gian"] = None
try:
    ts._khung_luot.set({"thoi_gian": {"kieu": "ky_lich", "nguyen_van": "thang truoc", "don_vi": "thang", "vi_tri": "truoc"}})
    t = ts.tool_by_name("san_luong")
    plan = {"kind": "data", "tool": "san_luong", "entity": t["entity"], "args": {}}
    ra = ts.reconcile_with_text(plan, CAU, {})["args"]
    # RETIRED E300 (GS E618b): "bat khong tang 2: duong cu (time_expressions)"
    # pinned the text-reading fallback that E312 removed; the period now
    # comes from the ticket frame only, so there is no text path to match.
finally:
    if _mod_goc is None:
        sys.modules.pop("app.planner.kieu_thoi_gian", None)
    else:
        sys.modules["app.planner.kieu_thoi_gian"] = _mod_goc

# ---------------------------------------------------------------- G2v2: kiem truong theo kieu (ontology)
def _kk_v2(cau, tg, cum=None):
    k = {"loai_cau": "data", "chi_so": ["oee"]}
    if cum is not None:
        k["cum_ky_nguyen_van"] = cum
    k["thoi_gian"] = tg
    return hc.kiem_khung(copy.deepcopy({"kind": "data", "khung": k}), cau)


def _bo_v2(ten, cau, tg, cum=None):
    r = _kk_v2(cau, tg, cum)
    check(ten, r is not None and "thoi_gian" not in r, r.get("thoi_gian") if r else None)


_ky = {"kieu": "ky_lich", "nguyen_van": "thang truoc", "don_vi": "thang", "vi_tri": "truoc"}

# ------------------------------------------------- E721 (GS E721): foreign-field decisions
# (supersedes SUA-V3 (GS E502) and KHOAN-E631-B at this point; see
# _e721_decide_frame in hieu_cau.py)
# Hand-written expectations from the rule, not from code output:
# class (1) verbatim copy (*_nguyen_van) -> drop the field, keep the rest of
# the frame, period unchanged; class (2) time-value field (ngay in ky_lich /
# khoang) -> ask back (khong_ro), NEVER the whole month of the named day.
# Today is fixed explicitly for every doi_moc call below: 2026-11-17.
import datetime as _dt_v3

from app.planner import kieu_thoi_gian as _kt_v3

_HN_V3 = _dt_v3.date(2026, 11, 17)
_BG_V3 = _dt_v3.datetime(2026, 11, 17, 10, 0, tzinfo=_dt_v3.timezone.utc)


def _giu_v3(ten, cau, tg, cum, kieu, ky=None):
    r = _kk_v2(cau, tg, cum)
    fr = r.get("thoi_gian") if r else None
    ok = isinstance(fr, dict) and fr.get("kieu") == kieu and "ca_nguyen_van" not in fr
    if ky is not None and isinstance(fr, dict):
        moc = _kt_v3.doi_moc(fr, _HN_V3, _BG_V3, "san_xuat")
        ok = ok and isinstance(moc, dict) and (moc.get("from"), moc.get("to")) == ky
    check(ten, ok, fr)


def _hoi_lai_v3(ten, cau, tg, cum):
    r = _kk_v2(cau, tg, cum)
    fr = r.get("thoi_gian") if r else None
    check(ten, isinstance(fr, dict) and fr.get("kieu") == "khong_ro", fr)


_giu_v3("v3: ky_lich + ca_nguyen_van loai 1 -> giu ky_lich, ky = thang truoc",  # E721
        "loi ca 2 thang truoc", dict(_ky, ca_nguyen_van="ca 2"), "thang truoc",
        "ky_lich", ("2026-10-01", "2026-10-31"))
_giu_v3("v3: gan_day + ca_nguyen_van loai 1 -> giu gan_day, ky = 3 ngay toi hom nay",  # E721
        "loi ca 2 3 ngay gan day",
        {"kieu": "gan_day", "nguyen_van": "3 ngay gan day", "don_vi": "ngay", "so_nguyen_van": "3 ngay", "ca_nguyen_van": "ca 2"},
        "3 ngay gan day", "gan_day", ("2026-11-15", "2026-11-17"))
_hoi_lai_v3("v3: ky_lich + ngay=ngay_ten loai 2 -> HoiLai, khong bao gio ca thang 10",  # E721
            "loi ngay 21/10 thang truoc",
            dict(_ky, ngay={"kieu": "ngay_ten", "nguyen_van": "ngay 21/10", "ngay_nguyen_van": "21", "thang_nguyen_van": "10"}), "thang truoc")
_hoi_lai_v3("v3: khoang + ngay=ngay_ten loai 2 -> HoiLai, khong bao gio ca thang",  # E721
            "san luong ngay 21/10",
            {"kieu": "khoang", "nguyen_van": "ngay 21/10", "ngay": {"kieu": "ngay_ten", "nguyen_van": "ngay 21/10", "ngay_nguyen_van": "21"}}, "ngay 21/10")
_giu_v3("v3: trong_ngay + ca_nguyen_van loai 1 -> giu trong_ngay, ky = hom nay",  # E721
        "san luong ca 2 sang gio",
        {"kieu": "trong_ngay", "nguyen_van": "sang gio", "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca", "ket_thuc": "bay_gio", "ca_nguyen_van": "ca 2"},
        "sang gio", "trong_ngay", ("2026-11-17", "2026-11-17"))
_giu_v3("v3 en: ky_lich + ca_nguyen_van loai 1 -> giu, ky = last month",  # E721
        "defects in shift 2 last month",
        {"kieu": "ky_lich", "nguyen_van": "last month", "don_vi": "thang", "vi_tri": "truoc", "ca_nguyen_van": "shift 2"},
        "last month", "ky_lich", ("2026-10-01", "2026-10-31"))
_giu_v3("v3 ko: gan_day + ca_nguyen_van loai 1 -> giu, ky = 3 ngay toi hom nay",  # E721
        "\uad50\ub300 2 3\uc77c \uc804 \ubd88\ub7c9",
        {"kieu": "gan_day", "nguyen_van": "3\uc77c \uc804", "don_vi": "ngay", "so_nguyen_van": "3\uc77c", "ca_nguyen_van": "\uad50\ub300 2"},
        "3\uc77c \uc804", "gan_day", ("2026-11-15", "2026-11-17"))
_hoi_lai_v3("v3 en: ky_lich + ngay=ngay_ten loai 2 -> HoiLai",  # E721
            "output on 21/10 last month",
            {"kieu": "ky_lich", "nguyen_van": "last month", "don_vi": "thang", "vi_tri": "truoc",
             "ngay": {"kieu": "ngay_ten", "nguyen_van": "on 21/10", "ngay_nguyen_van": "21", "thang_nguyen_van": "10"}}, "last month")
_hoi_lai_v3("v3 ko: ky_lich + ngay=ngay_ten loai 2 -> HoiLai",  # E721
            "10\uc6d4 21\uc77c \uc9c0\ub09c\ub2ec \ubd88\ub7c9",
            {"kieu": "ky_lich", "nguyen_van": "\uc9c0\ub09c\ub2ec", "don_vi": "thang", "vi_tri": "truoc",
             "ngay": {"kieu": "ngay_ten", "nguyen_van": "10\uc6d4 21\uc77c", "ngay_nguyen_van": "21\uc77c", "thang_nguyen_van": "10\uc6d4"}}, "\uc9c0\ub09c\ub2ec")
r = _kk_v2("san luong ca 2", {"kieu": "khoang", "nguyen_van": "ca 2", "ca_nguyen_van": "ca 2"}, "ca 2")
_fr_khoang = r.get("thoi_gian") if r else None
_moc_khoang = _kt_v3.doi_moc(_fr_khoang, _HN_V3, _BG_V3, "san_xuat") if isinstance(_fr_khoang, dict) else None
check("v3: khoang thieu tu/den sau khi bo loai 1 -> doi_moc HoiLai khoang_la (duong san co)",  # E721
      isinstance(_fr_khoang, dict) and _fr_khoang.get("kieu") == "khoang"
      and isinstance(_moc_khoang, _kt_v3.HoiLai) and str(_moc_khoang) == "khoang_la",
      (_fr_khoang, _moc_khoang))
r = _kk_v2("san luong ca 2 hom qua", {"kieu": "ca", "nguyen_van": "ca 2 hom qua", "ca_nguyen_van": "ca 2", "ngay": {"vi_tri": "truoc"}}, "ca 2 hom qua")
check("v2: GIU ca + ca_nguyen_van", r is not None and r.get("thoi_gian", {}).get("kieu") == "ca", r)
r = _kk_v2("loi ngay 21/10", {"kieu": "ngay_ten", "nguyen_van": "ngay 21/10", "ngay_nguyen_van": "21", "thang_nguyen_van": "10"}, "ngay 21/10")
check("v2: GIU ngay_ten + ngay/thang_nguyen_van", r is not None and r.get("thoi_gian", {}).get("kieu") == "ngay_ten", r)

# ---------------------------------------------------------------- G2v2: bat + tang 2 (stub dung hop dong)
import datetime as _dt
import types as _types


class _HoiLaiV2(Exception):
    pass


def _doi_moc_v2(tg, hom_nay, bay_gio, loai_so, lich=None):
    if not isinstance(bay_gio, _dt.datetime) or loai_so not in ("san_xuat", "kho", "mua_hang", "ke_hoach"):
        return _HoiLaiV2("tham_so_khong_hop_le")
    ngay = hom_nay.isoformat() if hasattr(hom_nay, "isoformat") else str(hom_nay)
    return {"from": ngay, "to": ngay}


_stub = _types.ModuleType("app.planner.kieu_thoi_gian")
_stub.doi_moc = _doi_moc_v2
sys.modules["app.planner.kieu_thoi_gian"] = _stub
dat("bong", "bat")
ts._khung_luot.set({"thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "sang gio", "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca", "ket_thuc": "bay_gio"}})
_t = ts.tool_by_name("san_luong")
_plan = {"kind": "data", "tool": "san_luong", "entity": _t["entity"], "args": {}}
_ra = ts.reconcile_with_text(_plan, "san luong sang gio", {})["args"]
_hn = gio_vn.hom_nay().isoformat()
check("v2: bat + tang 2 cho moc ngay hom nay", (_ra.get("from"), _ra.get("to")) == (_hn, _hn), _ra)
check("v2: bat + tang 2 ghi dem dung_moc", ts.DEM_THOI_GIAN_BAT.get("dung_moc", 0) >= 1, ts.DEM_THOI_GIAN_BAT)
_truoc = ts.DEM_THOI_GIAN_BAT.get("thieu_loai_so", 0)
_plan2 = {"kind": "data", "tool": "hoi_sau", "entity": "root_cause", "args": {}}
ts._khung_luot.set({"thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "sang gio", "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca", "ket_thuc": "bay_gio"}})
ts.reconcile_with_text(_plan2, "san luong sang gio", {})
check("v2: bat thieu loai_so -> ghi dem", ts.DEM_THOI_GIAN_BAT.get("thieu_loai_so", 0) > _truoc, ts.DEM_THOI_GIAN_BAT)
del sys.modules["app.planner.kieu_thoi_gian"]

# ---------------------------------------------------------------- bat + module that (tang 2)
# Khung gan_day 3 thang: moc tang 2 (tu 3 thang truoc den hom nay) khac han
# duong cu time_expressions cho cau "loi thang truoc" (thang truoc tron thang).
dat("bong", "bat")
from app.planner import kieu_thoi_gian as _kt_that
_tg_that = {"kieu": "gan_day", "nguyen_van": "3 thang gan day", "don_vi": "thang", "so_nguyen_van": "3 thang"}
ts._khung_luot.set({"thoi_gian": _tg_that})
_tt = ts.tool_by_name("san_luong")
_pl = {"kind": "data", "tool": "san_luong", "entity": _tt["entity"], "args": {}}
_dem_truoc = ts.DEM_THOI_GIAN_BAT.get("dung_moc", 0)
_ra_that = ts.reconcile_with_text(_pl, CAU, {})["args"]
_bg_that = gio_vn.bay_gio()
_moc_that = _kt_that.doi_moc(_tg_that, ngay_sx_cua(_bg_that), _bg_that, "san_xuat")
_cu_that = time_expressions.find(CAU)
check("bat + module that: dung moc tang 2", isinstance(_moc_that, dict) and (_ra_that.get("from"), _ra_that.get("to")) == (_moc_that["from"], _moc_that["to"]) and ts.DEM_THOI_GIAN_BAT.get("dung_moc", 0) > _dem_truoc, _ra_that)
check("bat + module that: khac duong cu", (_ra_that.get("from"), _ra_that.get("to")) != (_cu_that["from"], _cu_that["to"]), (_ra_that, _cu_that))

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))  # result line for run_all (_SCORE_RES)
sys.exit(1 if fails else 0)
