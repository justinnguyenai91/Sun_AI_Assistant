# BAO-KHOANH-E969-M4 — `hieu_thoi_gian` bo nam thu hai sau 'va' (KHOANH, 0$)

- Goc: `76aa269af06f` (HEAD `1fc25ca`, "goc 76aa269af06f"). Vong 1, 2026-11-21.
- Pham vi: CHI DOC + probe. Khong sua file san pham, khong goi LLM/MES that, khong noi DB.
- `groq_keys.py` thieu trong snapshot (nhu cac vong truoc) nhung KHONG can stub: probe
  `time_expressions` va `tests/test_b65_8_l2_tester2.py` chay duoc truc tiep, cay sach.
- Luat: H34 (`docs/kho-du-lieu-MES.md:131-135`: 'va' lien = 1 khoang, khong lien = rieng
  tung ky), H61 (`:152`: 'voi' / 'so voi' xu ly nhu 'va' — lay rieng tung ky).

## (1) Bang probe — `hieu_thoi_gian(cau, today=2026-11-21)`

Chay: `cd Backend && python3 -c "...hieu_thoi_gian(q, today=date(2026,11,21))..."`
(9 cau dung nhu de; script day du o cuoi bao cao, khong commit file `.py`).

| # | Cau | Ket qua hien tai (span / from-to / loai) | Dung / Sai |
|---|---|---|---|
| 1 | `nam 2023 va 2025` | 1 moc: (0,8) `nam 2023`, 2023-01-01..2023-12-31 | SAI — mat 2025 |
| 2 | `nam 2025 va 2026` | 1 moc: (0,8) `nam 2025`, 2025-01-01..2025-12-31 | SAI — mat 2026 (xem CAN-S2 C1) |
| 3 | `nam 2025 va nam 2027` | 2 moc: (0,8) 2025; (12,20) `nam 2027`, 2027-01-01..2027-12-31 (`tuong_lai`) | DUNG (danh sach) — nhung ca 2 deu `moc`, xem (4) |
| 4 | `2023 and 2025` | `[]` | SAI — mat ca 2; `2023` tran mot minh cung `[]` |
| 5 | `2023년과 2025년` | 2 moc: (0,5) `2023년`; (7,12) `2025년` | DUNG |
| 6 | `Q1 va Q3 2026` | 2 `roi` (`hoi_lai` + from/to): (0,2) Q1 2026-01-01..03-31; (6,13) `Q3 2026` 2026-07-01..09-30 | DUNG (khong lien -> rieng tung ky, H34) |
| 7 | `thang 3 va thang 7` | 2 `roi`: (0,7) T3 2026-03; (11,18) T7 2026-07 | DUNG |
| 8 | `nam 2025, 2026` | 1 moc: (0,8) `nam 2025` | SAI — mat 2026 |
| 9 | `nam 2024 so voi 2026` | 1 moc: (0,8) `nam 2024` | SAI — mat 2026 (H61: lay rieng tung ky) |

Kiem chung them: `find('nam 2023 va 2025')` = chi `{'from': '2023-01-01',
'to': '2023-12-31', 'key': 'year', 'text': 'nam 2023'}`; `find('Q1 va Q3 2026') = None`,
`find('thang 3 va thang 7') = None` (co `hoi_lai` -> `find()` None, dung bat bien
`hieu_thoi_gian` docstring `:1633-1634`).
## (2) Noi mat span thu hai

Goc re: **mau `year` trong YAML doi tien to, so nam tran khong bao gio thanh phan tu**.

- `Backend/app/config/time_expressions.yaml:727-739` (key `year`, rule `year`): vi doi
  `n[aă]m` / `của` / `trong` TRUOC so nam; en doi `in|for|during|year|of` truoc so nam;
  chi ko la hau to `(?P<year>(?:19|20)\d{2})\s*년` SAU so nam. Nen `2025` tran sau
  `va` / `,` / `so voi` / `and` khong khop muc nao — giai thich ca 3 truong hop: ko DUNG
  (moi nam mang hau to `년` rieng), `2023 and 2025` mat ca 2 (nam dau cung tran), cau 3
  DUNG (nam sau co lai `nam`).
- Khong buoc hau xu ly nao cuu duoc so tran do:
  - `_tach_liet_ke` (`time_expressions.py:2490-2568`) chi xu ly `key == "month_span"`
    (`:2498`) va chi tach bang `_TOK_QUY` / `_TOK_THANG` (`:2502-2505`) — khong co token nam.
  - `_gop_ky_rieng` (`:2588-2625`) chi xet chuoi ky le qua `_don_vi_le` (`:2571-2578`),
    chi tra `"quy"` / `"thang"` — `key == "year"`, `do_chi_tiet == "nam"` tra `None`,
    chuoi khong bao gio bat dau. `_xu_ly_chuoi` (`:2628-2725`) vi vay khong thay nam.
  - `_nam_co_duoi` (`:2027-2054`) chi xu ly nam CO cai DI SAU no (moc ke ben / `_DUOI_NAM`),
    khong phai nam tran dung SAU noi liet ke. `_DUOI_NAM_KY` (`:2280-2281`) chi bat nam
    dinh sau chuoi QUY/THANG, khong bat sau moc nam.
- Doi chieu nhanh tach DUNG cho quy/thang (de goi y `~:624`): `quarter_span` rule
  (`:610-627`) — `:623-626` gap `noi` chua `_NOI_LIET_KE_RE` (`:2262`: `,` / `&` /
  `va` / `and` / `voi` / `vs` / `와|과|및|이랑|하고`) ma `q2 != q1 + 1` thi hoi lai thay vi
  gop Q1..Q3; roi `_tach_liet_ke` tach `month_span` thanh tung ky `roi` (`_thanh_roi`,
  `:2484-2487`: `loai = "hoi_lai"`, `nhom = "roi"`, VAN giu `from`/`to`/`do_chi_tiet`)
  va `_gop_ky_rieng`/`_xu_ly_chuoi` gop chuoi ky le: lien -> `_thanh_lien` (`:2728-2737`,
  MOT phan tu `key = "month_span"`, `nhom = "lien"`), khong lien -> tung `_thanh_roi`.
  Nam khong co ca hai co che: khong co muc gop `month_span`-tuong-duong, khong co don vi
  trong `_don_vi_le`.

## (3) 3 check DO cua `tests/test_b65_8_l2_tester2.py:159-162`

Chay: `cd Backend && python3 tests/test_b65_8_l2_tester2.py` -> `HONG — 3 loi / 114 ca`
(chi 3 loi nay; khong loi nao khac). Ca 3 cung goc (2).

| Check | Dau vao | Hien tai | Mong doi |
|---|---|---|---|
| `[NEN, co san?] 'nam A va B' khong duoc bo lang nam sau` | `sản lượng năm 2025 và 2026` | `n = 1`: `[('year', '2025-01-01')]` | `n >= 2` phan tu `key == "year"` |
| nhu tren | `sản lượng năm 2025 và 2027` | `n = 1`: `[('year', '2025-01-01')]` | `n >= 2` |
| nhu tren | `sản lượng năm 2025, 2026` | `n = 1`: `[('year', '2025-01-01')]` | `n >= 2` |

(`n` dem `[x for x in hs(q) if x["key"] == "year"]`, khong phan biet `moc`/`hoi_lai`.
Tien to `sản lượng` khong doi ket qua: cung 1 moc nhu cau tran o (1).)

## (4) Ai goi `hieu_thoi_gian` — them span anh huong o dau

`grep -rn hieu_thoi_gian Backend/app --include='*.py'` (tru `time_expressions.py`):

| Noi goi | File:dong | Anh huong khi them span thu hai |
|---|---|---|
| `kiem_so._doc_moc` | `Backend/app/ai/kiem_so.py:670-677` | Chi doc `loai == "moc"` co `from`/`to`. Neu span moi la `moc` -> `_cum_ky` thay no; neu la `roi` (`hoi_lai`) -> VAN MU nhu cu. Day la diem CAN quyet o (5). |
| `kiem_so._cum_ky` / `kiem_ky` | `kiem_so.py:684-703` / `:730-781` | `_cum_ky` chi gop 2 moc khi noi nam trong `_KY_NOI = {"-", "~", "->", "→", "to", "den", "toi", "until", "부터"}` (`:621`) — KHONG co `va` / `,` / `so voi` — nen 2 moc nam KHONG bi gop thanh mot khoang 2023..2025; `kiem_ky` se xet nam thu hai rieng: ngoai ky da chay -> `ngoai_ky`/`nhan_ky` thay vi mu. Hien tai `kiem_ky` dung span lam ky da noi nen mu voi nam thu hai. |
| `kiem_so` kiem so | `kiem_so.py:566-570` | CANH BAO: so `2025` tran co tinh KHONG duoc coi la nam (`ly_do: "so_nam"`, "khong chac la nam hay so luong", B64-0) — sua chi duoc bat so tran KHI co moc nam + noi liet ke dung truoc, khong duoc bat so tran moi noi. |
| `chan_so` | — | `grep -c hieu_thoi_gian Backend/app/ai/chan_so.py` = **0**: khong goi truc tiep; chi dung ket qua `kiem_so` / payload — anh huong gian tiep qua `kiem_ky` neu no het mu. |
| `app._khop_ky` | `Backend/app/app.py:3672-3699` | Can `find() == ky` VA moi `moc` trong cum deu bang ky (hoac `(to, to)`); co `hoi_lai` nao -> `False`. Them span (moc hay roi) -> tra `False` cho cau 2 nam thay vi nhan nham 1 ky: fail-closed, dung. |
| `app._cum_thoi_gian` / `_has_time_phrase` | `app.py:3364-3395` | Tra toan bo `moc`/`hoi_lai` (tru `now`); them span khong doi dang boolean, chi them phan tu vao danh sach. |
| `app._co_hoi_lai_tg` | `app.py:657` | `any(loai == "hoi_lai")`: neu span moi la `roi` thi cau 2 nam tinh la "co hoi lai" (giong Q1 va Q3 hien tai); neu la `moc` thi khong. |
| `app.py:705` | `app.py:705` | Chi xet `key == "time_window"` — khong anh huong. |
| `hieu_cau._la_ngay` | `Backend/app/planner/hieu_cau.py:778-780` | Can MOT `moc` phu kin toan `nv` — cau 2 nam da khong thoa, them span khong doi. |
| `hieu_cau` helper `quarter_year` | `hieu_cau.py:1486-1495` | Can `len(_els) == 1` va `key == "quarter_year"` — chi cho cum quy, khong anh huong boi span nam. |
| `kieu_thoi_gian._whole_phrase_week_ask_back` | `Backend/app/planner/kieu_thoi_gian.py:1679` | Can `len(hs) == 1`, chi cho cum tuan — khong anh huong. |
| `ticket_adapter._parse_time_span` | `Backend/app/planner/ticket_adapter.py:186-201` | Can CHINH XAC 1 `moc` phu kin ca text (`len(spans) != 1` -> `None`); cau 2 nam da `None`, them span khong doi. Cac cho khac: `:319`, `:336`, `:376`, `:659`, `:1222` doc span theo cum — can soat lai o vong code neu span moi la `moc`. |
| Khac | `ten_goi_map.py:485`, `thuc_the.py:1215` (can 1 moc phu kin), `chart_spec.py:78`, `dau_hieu_ca.py:409`, `dem_serial_service.py:154`, `data_freshness.py:621`, `ca_nhan.py:195` (da xu ly `nhom == "roi"`) | Khong noi nao lay "phan tu dau tien" lam ky duy nhat ma khong kiem so luong, tru `find()` (xem duoi). |

**Co ai dua vao 'chi 1 span' khong?** Khong co cho nao viet tuong minh "chi 1 span",
nhung 2 dang dua ngam: (a) moi noi dung **`find()`** (vd `_khop_ky` `app.py:3683`) —
`find()` chi tra moc DAU TIEN, nen hien tai lang le lay 2023/2025 bo 2025/2026; neu span
moi la `moc` thi tinh trang nay VAN CON (chi doi tu "khong thay" sang "thay nhung bo qua");
neu span moi la `roi` thi `find()` -> `None` theo bat bien `hoi_lai` (`:1634`) nen cac
noi do hoi lai thay vi lay nham. (b) 4 cho can CHINH XAC 1 phan tu (`_khop_ky`,
`_parse_time_span`, `hieu_cau.py:1486`, `kieu_thoi_gian.py:1679`) — deu fail-closed
(`False`/`None`) khi co 2 phan tu, nen them span khong lam chung tra sai, chi lam chung
tu choi nhan dang (dung).

## (5) De xuat vong code — 1 vong

**Pham vi (file, ham):** `Backend/app/planner/time_expressions.py` — them 1 buoc hau xu ly
sau `_gop_ky_rieng` trong `hieu_thoi_gian` (`:1716-1717`), goi tam `_nam_liet_ke` (ten
chinh thuc do vong code dat): khi 1 moc `year` duoc noi boi `_GAP_LIET_KE` (`:2263-2265`,
da co `va`/`and`/`,`/`so voi`/`voi`) voi so `(19|20)\d{2}` tran dung ngay sau ma so do
chua la phan tu nao, tong hop them 1 phan tu `key = "year"`, span = dung 4 chu so do,
`from`/`to` = ca nam do. Khong sua YAML `year` (sua mau chung se bat so tran moi noi,
pha vo canh bao `kiem_so.py:566-570`); khong them regex cau-rieng (luat chung: ke thua
moc nam + noi liet ke, giong `_DUOI_NAM_KY` `:2280`). Khong doi `find()` — no tu doi
theo bat bien `hoi_lai`.

**Loai phan tu moi (de xuat mac dinh):** `roi` (`_thanh_roi`, `:2484-2487`: `loai =
"hoi_lai"`, `nhom = "roi"`, giu `from`/`to`/`do_chi_tiet`) cho ca lien lan khong lien,
giong Q1 va Q3 — de `find()` -> `None`, khong ai lang le lay 1 nam, va 3 check tester2
(dem `key == "year"`, khong phan biet loai) deu xanh. Xem CAN-S2 C1 truoc khi chot.

**Tieu chi xong:** test moi `Backend/tests/test_e969_nam_va_khoanh.py` (9 cau (1) +
bien the `sản lượng...` / en `year 2025 and 2026` / ko / dau phay / `so voi`, + guard
`2023` tran -> `[]`, + `find()` None cho cac cau roi) DAT het; `test_b65_8_l2_tester2.py`
3 check (3) xanh (tong 114 ca, 0 loi); bo canh goc-vs-patch khong doi: `thoi_gian_chung`,
`kieu_thoi_gian`, `kieu_thoi_gian_chap_nhan`, `e949`, `b65_tester3`, `hieu_cau_thoi_gian`
(nhu guard E962).

**DOT BIEN BAT BUOC (khoi phuc het sau moi dot bien):** M1 bo buoc `_nam_liet_ke` ->
probe (1) ve 4 SAI + tester2 3 HONG; M2 chi nhan noi `va` (bo `,` / `so voi` / `and`)
-> cau 8, 9, 4 (en) do; M3 phat `moc` thay `roi` -> `find('nam 2023 va 2025')` tra
2023 thay vi `None` (test `find()` bat); M4 gop 2 nam lien thanh 1 `lien` (`month_span`)
-> check tester2 `2025 va 2026` do (`n = 1`, xem C1); M5 bat so nam tran moi noi (khong
can moc nam truoc) -> guard `hieu_thoi_gian('2023') == []` do (pha `kiem_so.py:566`).

**FILE SO HUU du kien:** `Backend/app/planner/time_expressions.py` (+ test moi tren).
**Cham ngoai `time_expressions.py` (neu bat buoc):** `Backend/app/ai/kiem_so.py`, ham
`_doc_moc` (`:670-677`) — LY DO: no loc `loai != "moc"`, nen neu span thu hai la `roi`
thi `kiem_ky` VAN MU (muc dich goc cua de: het mu). Vong code chi cham file nay neu S2
chon phuong an "roi + `_doc_moc` doc ca `roi` co `from`/`to`" thay vi phat `moc`; khong
cham `app.py` / `ticket_adapter.py` / `hieu_cau.py` o vong 1 (chung da fail-closed).

## CAN-S2

- **C1 (chan vong code):** `nam 2025 va 2026` lien nhau — H34 noi 'va' lien = 1 khoang
  (2025-01-01..2026-12-31, 1 phan tu `lien` nhu Q3 va Q4), nhung check tester2 doi
  `n >= 2` phan tu `key == "year"`. Hai ky vong mau thuan nhau cho chinh cau nay: chon
  (a) 2 `roi` (tester2 xanh, lech H34-lien) hay (b) 1 `lien` (theo H34, sua check tester2
  thanh `n == 1` + `nhom == "lien"`)? De xuat mac dinh (a) vi muc dich de la "2 span".
- **C2:** `nam 2025 va nam 2027` da co 2 `moc` — vong code co doi chung thanh 2 `roi`
  (de `find()` -> `None`, dong nhat voi Q1 va Q3) hay giu nguyen 2 `moc`? Neu giu, cac
  noi dung `find()` van lang le lay 2025.
- **C3:** `2023 and 2025` (khong co tu `nam`/`year` nao) hien `[]` — co nam trong pham vi
  vong code khong (can them luat "so tran sau noi liet ke" cho ca khi moc dau cung tran),
  hay de lai vong sau? De xuat: ngoai pham vi vong 1 (can quyet rieng vi so tran de
  nham voi so luong, `kiem_so.py:566`).

## Phu luc — script probe (chay tay, khong commit)

```python
import sys; sys.path.insert(0, '.')
from datetime import date
from app.planner.time_expressions import hieu_thoi_gian, find
qs = ['nam 2023 va 2025', 'nam 2025 va 2026', 'nam 2025 va nam 2027',
      '2023 and 2025', '2023년과 2025년', 'Q1 va Q3 2026', 'thang 3 va thang 7',
      'nam 2025, 2026', 'nam 2024 so voi 2026']
for q in qs:
    print(repr(q), '->', hieu_thoi_gian(q, today=date(2026, 11, 21)))
print('bare 2023:', hieu_thoi_gian('2023', today=date(2026, 11, 21)))
print('find:', find('nam 2023 va 2025', date(2026, 11, 21)),
      find('Q1 va Q3 2026', date(2026, 11, 21)), find('thang 3 va thang 7', date(2026, 11, 21)))
```

