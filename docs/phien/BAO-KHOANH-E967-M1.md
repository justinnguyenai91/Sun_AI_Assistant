# BAO-KHOANH-E967-M1 — dem_serial: dem ngay / khoanh vung (M1, vong 1)

- Goc: `muse/M1-TICHHOP` = d84060999a66 (commit `803728e`). Ngay 21/11/2026.
- Loai: KHOANH 0$ — CHI DOC + probe. Khong sua file san pham, khong goi LLM/MES that, khong noi DB. 0$.
- Clock probe pin: 2026-10-19 21:00 VN (thu 2). MES gia ghi tham so; du lieu quet gia 5 dong (05:30, 06:30, 12:10, 12:20, 19:30 VN ngay 19/10).

## Ket luan tom tat

1. **1 ky 1 ngay chay; 1 ky nhieu ngay hoi lai.** `khung_tu_phieu` doi_moc khung, `d1 != d2` -> `HoiLai khung_nhieu_ngay` (dem_serial_service.py:1647-1648), 0 luot MES.
2. **2 ky (bat cu dang nao) cung hoi lai trong base nay.** Ve chi co MOT `khung.thoi_gian` / luot; cau so sanh ve duoi dang khung `khoang` thi `doi_moc` gop 2 dau thanh MOT khoang lien (kieu_thoi_gian.py:2761-2788, `frm = tu[0], to = den[1]`), roi roi dung cua `d1 != d2`. Khong co duong 2 luot trong base: `app.py` goi `chay()` 1 lan / luot (app.py:5632-5635), grep `hai_ky` toan `Backend` = 0 hit (chi trung `trang_thai_ky_vong` o test). Xac nhan ghi chu cua M2 V1 ("khong di hai luot").
3. **Luat dem serial nhieu ngay KHONG co trong kho.** Grep `so_serial` / `dem serial` trong `docs/kho-du-lieu-MES.md` = 0 hit. H34 (131-135) va H61 (152) chi noi cach chon ky, khong noi cach dem. -> **CAN CHU SP** (muc 4).
4. **Ca dem / ngay SX khong anh huong cua so dem.** `ngay_sx_cua` / `moc_ngay_sx` (lich_ca.py:95-114) khong duoc goi o duong dem (grep 0 hit trong dem_serial_service.py va kieu_thoi_gian.py); cua so dem tinh theo ngay lich.

## (1) Bang 4 loai cau

Phieu tu viet (khung viet tay theo mau test_bo_find_dem_serial.py); MES gia tra 5 dong quet 19/10.

| # | Cau (vi / en / ko) | Duong (file:dong) | Hoi lai hay chay | So lan MES | Tham so |
|---|---|---|---|---|---|
| 1 | 1 ky 1 ngay. vi "may airleak test 1 hom qua co bao nhieu so serial" / en "how many serials did air leak test 1 have yesterday" / ko "어제 에어리크 테스트 1의 시리얼은 몇 개입니까" | khung ky_lich ngay/truoc -> doi_moc 18/10..18/10 -> khung_tu_phieu (18/10, 00:00, 23:59, nhanh ngay qua khong gio, dem_serial_service.py:1651-1652) -> chay() | CHAY | 1 luot quet SCAN_PATH | from=2026-10-17, to=2026-10-18, displayType=actual, processPks=FAC01-77 (from = ngay-1, chay():1754-1757); dem 0 serial (khong quet nao 18/10) |
| 1b | 1 ky 1 ngay co gio: "tu 19h04 den 20h04" 19/10 | trong_ngay -> (19/10, 19:04, 20:04) | CHAY | 1 | from=2026-10-18, to=2026-10-19; dem 1 serial |
| 2 | 1 ky nhieu ngay. vi "may airleak test 1 tuan truoc co bao nhieu so serial" / en "how many serials last week" / ko "지난주 에어리크 테스트 1의 시리얼은 몇 개입니까" | khung ky_lich tuan/truoc -> doi_moc 12/10..18/10 -> d1!=d2 -> HoiLai khung_nhieu_ngay | HOI LAI `khung_nhieu_ngay` | 0 | — (khong goi MES) |
| 2b | 1 ky nhieu ngay: "3 ngay gan day" (gan_day) | doi_moc 17/10..19/10 -> d1!=d2 | HOI LAI `khung_nhieu_ngay` | 0 | — |
| 3 | 2 ky 1 ngay. vi "so serial hom qua so voi hom kia" / en "serials yesterday vs the day before" / ko "어제와 그저께 시리얼 비교" | Khung ve duoi dang `khoang` 18/10..19/10 -> doi_moc gop 18/10..19/10 -> d1!=d2 | HOI LAI `khung_nhieu_ngay` | 0 | — |
| 4 | 2 ky nhieu ngay. vi "so serial tuan 2 so voi tuan 4 thang 10" / en "serials in week 2 vs week 4 of October" / ko "10월 2주와 4주 시리얼 비교" | Khung `khoang` 01/06..30/09 (mau thang 6 so voi thang 9) -> doi_moc 01/06..30/09 -> d1!=d2 | HOI LAI `khung_nhieu_ngay` | 0 | — |

Luu y dong 3: de-bai ghi "2 ky 1 ngay (da 2 luot)". Trong base nay KHONG tim thay duong 2 luot trong 1 cau hoi cho dem_serial (app.py chi goi chay() 1 lan; khong co bo tach hai ky). "2 luot" chi xay ra neu hoi 2 cau rieng (2 luot hoi thoai), hoac neu khung chi mang 1 ky — truong hop sau chay 1 luot va tra loi CHI ky do, phep so sanh bi mat im lang (khong co canh bao). Can S2 xac nhan "da 2 luot" o de-bai chi cai nao.
## (2) Vi sao _dss chi 1 cua so 1 ngay

Ba lop cua, deu 1 ngay 1 cua so; API MES thi nhan khoang nhieu ngay.

**Lop 1 — khung phieu.** `khung_tu_phieu(khung)` (dem_serial_service.py:1622-1656): `doi_moc(tg, hom_nay, bay_gio, "san_xuat")` tra `{from, to, gio_tu?, gio_den?}` (kieu_thoi_gian.py:1795-1801); `d1 != d2` -> `raise HoiLai("khung_nhieu_ngay")` (:1647-1648). Ngoai le duy nhat: 1 ngay QUA khong gio ro -> ca ngay 00:00-23:59 (:1651-1652); hom nay khong gio thi nhanh H-2 o `chay()` chay truoc. Khung `khoang` (2 ky) cung ve day: `doi_moc` kieu `khoang` (kieu_thoi_gian.py:2761-2788) lay `frm = tu[0]`, `to = den[1]` — gop 2 ky thanh 1 khoang lien roi moi tra ve, nen 2 ky khong lien cung thanh `d1 != d2`.

**Lop 2 — args.** `doc_khung_gio(text, args)` (:186-207) chi doc `args.gio_tu / gio_den / ngay`, khong doc lai text (find da bi cam, B4); tra `(ngay, gio_tu, gio_den)` 1 ngay; `den <= tu` -> `khung_dao`. Khong co tham so khoang nhieu ngay trong args.

**Lop 3 — dem.** `_mo_cua_so(ngay, gio_tu, gio_den)` (:657-667) mo 1 cua so `[t0, t1)` tren 1 ngay lich (chi qua nua dem thi `t1 + 1 ngay`); `_loc_dong` (:940-967) loc dong quet theo `productionTime` VN roi vao cua so do; `dem()` (:1017-1038) dem DISTINCT serial trong cua so do. Muon dem nhieu ngay phai goi `dem()` tung ngay hoac mo rong `_loc_dong` — hien khong co.

**API MES dem serial nhan tham so gi.** `GET /production-result/details/search` (oee_service.py:73 `SCAN_PATH`): `from`, `to` (ngay `YYYY-MM-DD`), `factoryCode`, `factoryPks`, `displayType=actual`, `processPks` (+ `finalYn`, `reflect`, `state` theo templates; docs/api-mes-da-cung-cap.md:41-48). `from`/`to` la khoang ngay — **nhan khoang nhieu ngay**: tham do B08d (27/09/2026, MES that) `from=2026-08-01..2026-08-02` tra HTTP 200, TMS 4.295 dong / 5,9 MB trong 1 phan hoi. Chinh `chay()` da gui khoang 2 ngay: `from = ngay - 1 ngay`, `to = max(ngay, t1.date())` (:1754-1757) vi MES loc theo `actualDate` va co do tre quet. **Khong co gioi han so ngay / so lan goi trong code dem_serial**: khong co hang so gioi han khoang ngay; tran trang la cua client (`_fetch_all`, oee_service.py:498-608, `MES_MAX_PAGES`, mac dinh 40, toi da 1000 — phan_trang.py:10-11) nhung MES **bo qua `page`/`size`**, tra toan bo trong 1 phan hoi (B08d: `size=1000` van 4.295 dong). He qua: mo rong khoang ngay khong bi chan o lop goi, nhung phan hoi se rat nang (1 thang ~ 60k dong / ~90 MB theo ti le B08d) va `bi_cat` (`truncated`) chi danh dau o client khi vuot tran trang.

## (3) Ca dem / ngay san xuat anh huong cua so nhieu ngay the nao

**Khong anh huong — vi duong dem khong dung no.** `ngay_sx_cua(now)` (lich_ca.py:105-114): ngay SX chua `now`; truoc gio day-start (mac dinh 06:00, E902 lay tu day_start context) thi thuoc ngay hom truoc. `moc_ngay_sx(ngay_sx)` (:95-103): moc bat dau ngay SX (06:00 VN) dang UTC. Probe (pin 19/10): 02:00 VN -> ngay SX 18/10; 05:59 VN -> 18/10; 07:00 VN -> 19/10; `moc_ngay_sx(19/10)` = 2026-10-18T23:00Z (= 06:00 VN 19/10).

Nhung grep `ngay_sx_cua|moc_ngay_sx` trong dem_serial_service.py va kieu_thoi_gian.py = **0 hit**. Cua so dem dung **ngay lich**: `_mo_cua_so` cat theo `ngay` lich, `_loc_dong` so `productionTime` (gio quet VN) voi cua so lich do. He qua hien tai: quet 00:00-05:59 VN ngay D duoc tinh cho ngay lich D, du MES ghi `actualDate` = D-1 (ngay SX, docs/api-mes-da-cung-cap.md:50: "luot quet 00:00-05:59 gio VN ghi ve ngay hom truoc"). Voi 1 ngay thi lech nay nam trong 1 cua so; voi khoang nhieu ngay, neu cong tung ngay theo lich thi cac quet rang sang bi doi sang ngay lich sau so voi ngay SX — luat can chot o muc 4, cau (d). Luat lien quan da co: H55 (kho-du-lieu-MES.md:116, nhip chi tinh cho ngay SX dang chay), H59 (ca theo lich dang ky, :137-138), H69 (ca dem sang nay = ca dem cua ngay lam viec hom qua, :150).
## (4) De xuat vong code — CAN CHU SP (thieu luat)

**Ket luan: CAN CHU SP, chua du luat de viet vong code.** Kho-du-lieu-MES.md khong co luat dem serial nhieu ngay (grep 0 hit). H34 (:131-135) chi noi chon ky: 2 ky lien ("Q3 va Q4") = 1 khoang lien de chon du lieu; 2 ky khong lien thi lay rieng tung ky. H61 (:152): 2 ky khong lien noi bang "voi / so voi" xu ly nhu "va" — lay rieng tung ky. Ca hai khong tra loi: dem the nao (cong tung ngay hay 1 cua so lien), serial trung ngay tinh may lan, tra loi dang tong hay theo ngay, gioi han khoang bao nhieu ngay.

**Cau hoi ngan cho chu SP (CAN-S2):**
(a) 1 ky nhieu ngay ("tuan truoc"): cong so tung ngay, hay 1 cua so lien 00:00 ngay dau .. 23:59 ngay cuoi?
(b) Serial quet o 2 ngay khac nhau trong tong: tinh 1 lan (DISTINCT toan khoang) hay moi ngay 1 lan (tong cac ngay)?
(c) 2 ky so sanh ("tuan 2 so voi tuan 4"): tra 2 so rieng + chenh lech (theo H61/H62), co kem chi tiet theo ngay khong?
(d) Quet 00:00-05:59 VN: tinh theo ngay lich hay ngay SX (06:00, lich_ca.py) khi cong nhieu ngay?
(e) Gioi han khoang: toi da bao nhieu ngay / bao nhieu dong MES 1 luot (MES bo qua phan trang; 1 thang ~60k dong)?

**Phuong an co dieu kien (chi lam khi SP chot (a)-(e)).** Pham vi: `Backend/app/adapters/dem_serial_service.py` — `khung_tu_phieu` tra danh sach cua so ngay (thay vi raise khi `d1 != d2`); `chay()` lap tung ngay: 1 `_fetch_all` cho ca khoang (from = ngay_dau - 1, to = ngay_cuoi) roi `dem()` tung ngay tren cung `items`, hoac 1 fetch / ngay neu SP gioi han dong; `soan_tra_loi` them cau tong + chi tiet theo ngay (khoa moi o khung_tra_loi, khong viet chu truc tiep). `Backend/app/app.py` (nhanh dem_serial, ~:5587): cau 2 ky -> goi `chay()` 2 lan (moi ky 1 plan) roi ghep 2 so + chenh lech, thay vi dua ca khoang vao 1 `chay()`. `Backend/tests/test_e967_*.py` (moi): khung viet tay theo mau test_bo_find_dem_serial.py. Tieu chi: bang muc (1) doi het sang CHAY voi so MES nhu bang; hoi quy: test_bo_find_dem_serial, test_b99, test_32r, bai59_chap_nhan khong doi. **DOT BIEN BAT BUOC:** M1 bo nhanh nhieu-ngay o khung_tu_phieu (ca B/C/D phai do lai ve hoi lai); M2 dem() khong loc theo ngay (so tong phai doi — bat trung ngay); M3 fetch chi 1 ngay (so tuan truoc phai thieu). **FILE SO HUU du kien:** dem_serial_service.py, app.py (nhanh dem_serial), khung_tra_loi.py (khoa moi, neu SP chot cau tra loi), test moi; khong cham tools.yaml / prompt / fixture L0.

## Bang bang chung (probe /tmp/probe_e967_m1.py, xem script duoi)

| Khung | doi_moc | khung_tu_phieu | chay() | MES scan (tham so) |
|---|---|---|---|---|
| A ky_lich ngay/truoc | 18/10..18/10, gio_tu=06:00 | (18/10, 00:00, 23:59) | CHAY, dem 0 | 1 — from=2026-10-17, to=2026-10-18 |
| A2 trong_ngay 19h04-20h04 | 19/10..19/10, 19:04-20:04 | (19/10, 19:04, 20:04) | CHAY, dem 1 | 1 — from=2026-10-18, to=2026-10-19 |
| B ky_lich tuan/truoc | 12/10..18/10 | HoiLai khung_nhieu_ngay | HOI LAI | 0 |
| B2 gan_day 3 ngay | 17/10..19/10 | HoiLai khung_nhieu_ngay | HOI LAI | 0 |
| C khoang 18/10..19/10 | 18/10..19/10 | HoiLai khung_nhieu_ngay | HOI LAI | 0 |
| D khoang 01/06..30/09 | 01/06..30/09 | HoiLai khung_nhieu_ngay | HOI LAI | 0 |

`doc_khung_gio` args 19:04-20:04 19/10 -> (19/10, 19:04, 20:04). `ngay_sx_cua`: 02:00 -> 18/10; 07:00 -> 19/10.

## Ghi chu

- `/tmp/probe_e967.py` (lan khac) co san tren may, dung khung `khoang` + `hai_ky` — KHONG chep, KHONG dung (GS E416). Trong base nay `hai_ky` khong ton tai (grep toan Backend = 0 hit); probe cua M1 viet tay doc lap tu mau test_bo_find_dem_serial.py trong repo.
- Tien trinh: TIEN-DO.md (ws, khong commit). XONG.txt <= 2500 kem theo.
## Probe (script day du, khong commit .py)

Chay: `python3 /tmp/probe_e967_m1.py` tu thu muc ws (Backend o duoi). 0 LLM / 0 MES that / 0 DB.

```python
# -*- coding: utf-8 -*-
# Probe KHOAN-E967 (M1, tu viet): dem_serial 1ky/2ky x 1ngay/nhieu ngay.
# 0 LLM / 0 MES that / 0 DB. MES gia ghi tham so. Clock pin 2026-10-19 21:00 VN (thu 2).
import asyncio, os, sys
from datetime import date, datetime, timedelta, timezone
sys.path.insert(0, os.path.abspath("/home/muse_dev/ws/M1/KHOAN-E967-M1-DEM-NGAY-KHOANH-V1/Backend"))
os.environ.setdefault("BACKEND", "groq")
from app.adapters import dem_serial_service as D
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service
from app.dw import gio_vn
from app.planner import thuc_the
from app.planner import kieu_thoi_gian as KT
from app.ai import lich_ca
VN = timezone(timedelta(hours=7))
HOM_NAY = date(2026, 10, 19)
BAY_GIO = datetime(2026, 10, 19, 21, 0, tzinfo=VN)
DM = [{"equipment_code": "TMS-029-0001", "equipment_name": "CAS01-110 (Air Leak Test)", "equipment_class_name": "Air Leak Tester", "line_id": 1, "state": "RUNNING"}]
def row(utc, serial=None):
    r = {"factoryCode": "FAC01", "process": "AIRLEAK1", "serialQty": 1, "productionTime": utc, "actualDate": "2026-10-19", "modelCode": "M1", "prodOrderNo": "PO1", "lineCode": "CA01", "workstation": "WS1"}
    if serial is not None:
        r["serialNo"] = serial
    return r
DATA = [row("2026-10-18T22:30:00Z", "S1"), row("2026-10-18T23:30:00Z", "S2"), row("2026-10-19T05:10:00Z", "S3"), row("2026-10-19T05:20:00Z", "S4"), row("2026-10-19T12:30:00Z", "S5")]
class Env:
    def __init__(self, data):
        self.data, self.calls = data, []
    async def fetch(self, factory, path, params, token=None):
        self.calls.append((factory, path, dict(params)))
        return _Rows(self.data)
    async def cong_doan(self, fac, ma):
        return {"process_id": 77, "so_may": 1}
    async def nap(self, fac):
        return [dict(x, factory="FAC01") for x in DM]
    async def co_quyen(self, fac, args=None):
        return []
    async def lich(self, factory, ngay, token=None, bao_loi=False):
        return {"_loi": "mes"}
    def run(self, args=None, khung=None):
        svc = get_oee_service()
        sv = (svc._fetch_all, svc.lich_hom_nay, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen, gio_vn.bay_gio)
        svc._fetch_all, svc.lich_hom_nay = self.fetch, self.lich
        D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = self.cong_doan, self.nap, self.co_quyen
        gio_vn.bay_gio = lambda now=None: BAY_GIO if now is None else sv[5](now)
        try:
            plan = {"filters": {"factoryCode": "TMS"}, "args": args or {}, "text": "may airleak test 1 co bao nhieu so serial", "locale": "vi"}
            if khung is not None:
                plan["khung"] = dict(khung, doi_tuong=[{"nguyen_van": "airleak test 1", "loai": "may"}])
            from app.adapters import auth_plan as _ap
            with _ap.nguoi_hoi({"mes_token": "tok-gia"}):
                try:
                    return asyncio.run(D.chay(plan))
                except D.HoiLai as e:
                    return {"loi": e.ly_do}
        finally:
            svc._fetch_all, svc.lich_hom_nay = sv[0], sv[1]
            D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = sv[2], sv[3], sv[4]
            gio_vn.bay_gio = sv[5]
def doi_moc(tg):
    r = KT.doi_moc(tg, HOM_NAY, BAY_GIO, "san_xuat")
    return ("from=%s to=%s gio_tu=%s gio_den=%s" % (r.get("from"), r.get("to"), r.get("gio_tu"), r.get("gio_den"))) if isinstance(r, dict) else ("HoiLai %s" % getattr(r, "ly_do", r))
NT = lambda d, m, y: {"kieu": "ngay_ten", "nguyen_van": "%02d/%02d/%04d" % (d, m, y), "ngay": d, "thang": m, "nam": y}
FRAMES = {
    "A 1ky-1ngay ky_lich ngay/truoc": {"kieu": "ky_lich", "nguyen_van": "hom qua", "don_vi": "ngay", "vi_tri": "truoc"},
    "A2 1ky-1ngay trong_ngay 19h04-20h04": {"kieu": "trong_ngay", "nguyen_van": "tu 19h04 den 20h04", "ngay": {"vi_tri": "nay"}, "bat_dau": "gio", "gio_bat_dau_nguyen_van": "19h04", "ket_thuc": "gio", "gio_ket_thuc_nguyen_van": "20h04"},
    "B 1ky-nhieunay ky_lich tuan/truoc": {"kieu": "ky_lich", "nguyen_van": "tuan truoc", "don_vi": "tuan", "vi_tri": "truoc"},
    "B2 1ky-nhieunay gan_day 3 ngay": {"kieu": "gan_day", "nguyen_van": "3 ngay gan day", "don_vi": "ngay", "so_nguyen_van": "3"},
    "C 2ky-1ngay khoang 18/10..19/10": {"kieu": "khoang", "nguyen_van": "18/10 so voi 19/10", "tu": NT(18, 10, 2026), "den": NT(19, 10, 2026)},
    "D 2ky-nhieunay khoang 01/06..30/09": {"kieu": "khoang", "nguyen_van": "thang 9 so voi thang 6 nam 2026", "tu": NT(1, 6, 2026), "den": NT(30, 9, 2026)},
}
gio_vn.bay_gio = lambda now=None: BAY_GIO
gio_vn.hom_nay = lambda now=None: HOM_NAY
for ten, tg in FRAMES.items():
    print("doi_moc |", ten, "->", doi_moc(tg))
    try:
        print("  khung_tu_phieu ->", D.khung_tu_phieu({"thoi_gian": tg}))
    except D.HoiLai as e:
        print("  khung_tu_phieu -> HoiLai", e.ly_do)
    e = Env(DATA)
    r = e.run(khung={"thoi_gian": tg})
    scans = [c for c in e.calls if c[1] == SCAN_PATH]
    print("  chay ->", r.get("loi") or (r.get("rows") or [{}])[0].get("so_serial"), "| MES scan:", len(scans), scans[0][2] if scans else None)
print("doc_khung_gio args 1 ngay ->", D.doc_khung_gio("x", {"gio_tu": "19:04", "gio_den": "20:04", "ngay": "2026-10-19"}))
print("ngay_sx_cua 19/10 02:00 VN ->", lich_ca.ngay_sx_cua(datetime(2026, 10, 19, 2, 0, tzinfo=VN)))
print("ngay_sx_cua 19/10 07:00 VN ->", lich_ca.ngay_sx_cua(datetime(2026, 10, 19, 7, 0, tzinfo=VN)))
print("moc_ngay_sx 19/10 ->", lich_ca.moc_ngay_sx(date(2026, 10, 19)))
print("PROBE XONG")
```

