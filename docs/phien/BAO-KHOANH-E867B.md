# BAO-KHOANH-E867B — Ratchet Hangul ngoai nguon chung sau E864 (M3, KHOANH, KHONG sua code)

Goc: `eee3e5e` (ban luu 1 commit cua `98f758fe0258`) trong ws. Chi doc code + chay test le; KHONG sua file san pham nao. Stub tam `Backend/app/ai/groq_keys.py` (snapshot thieu, mau `tests/_groq_keys_fallback.py` GS E655), da xoa truoc commit, KHONG commit.

## Tai hien

`cd Backend && python3 tests/test_bai59_chap_nhan.py` -> **HONG — 1 loi / 238 ca**, SAI duy nhat: `ratchet khong them hang Hangul ngoai nguon chung`. Do lai doc lap bang quet AST (cung ham bam sha256[:12] nhu bai59, gop `BASELINE_RATCHET` + moi `BASELINE_BO_SUNG_*` trich bang AST khoi test): thua dung **16** = columns.py 9, planner/kieu_thoi_gian.py 3, planner/ticket_adapter.py 1, planner/tool_selector.py 3 — khop de bai va khop phan `_moi` bai59 in ra (columns.py thay du 9 muc).

Cach tinh thua: dem hang AST chua Hangul theo hash, tru so da ghim trong baseline cua CUNG file. Ca 16 muc deu **khong co ghim baseline hop le**: hash vang mat (base 0) hoac vuot so luong da ghim (2 muc trung o columns.py). Cac muc con lai cua 4 file (columns 172, tool_selector 11, kieu_thoi_gian 1) da ghim va khong thua.

Commit them vao: repo ws chi co 1 commit nen `git log -S` cho moi chuoi chi truy duoc `eee3e5e` (goc `98f758fe0258`); commit goc them tung chuoi **chua truy** duoc trong ws (GS E846). Cot commit ghi `chua truy (ws: eee3e5e)`; rieng columns.py co dau vet trong code: khoi dong 282-289 co comment `GS E452`, dong 110 co comment `GS E441`.

## Bang KET QUA (B)

| file:dong | chuoi (viet \u) | loai | commit | de xuat |
|---|---|---|---|---|
| columns.py:110 | `\uadf8\ub8f9` (hash 5d908dddbd3a, base 0) — nhan ko cua khoa `group` trong `_NHAN` | hien-thi | chua truy (ws: eee3e5e) | ko=`""` + them khoa `group` vao `khung.korean_column_labels` (ontology.yaml) |
| columns.py:282 | `\uc124\ube44` (559b648375c6, base 1 dem 2; lan thua o :282 thuoc khoi GS E452, lan o :112 da ghim) — nhan khoa `may` | hien-thi | chua truy (ws: eee3e5e) | ko=`""` + khoa `may` vao `korean_column_labels` |
| columns.py:283 | `\ub0a0\uc9dc` (09f76a1b7a67, base 2 dem 3; lan thua o :283 khoi GS E452, :88/:240 da ghim) — nhan khoa `ngay` | hien-thi | chua truy (ws: eee3e5e) | ko=`""` + khoa `ngay` vao `korean_column_labels` |
| columns.py:284 | `\uc2dc\uc791 \uc2dc\uac01` (65bdaefd24da, base 0) — nhan khoa `gio_tu` | hien-thi | chua truy (ws: eee3e5e) | ko=`""` + khoa `gio_tu` |
| columns.py:285 | `\uc885\ub8cc \uc2dc\uac01` (26c25fca2668, base 0) — nhan khoa `gio_den` | hien-thi | chua truy (ws: eee3e5e) | ko=`""` + khoa `gio_den` |
| columns.py:286 | `\uc2dc\ub9ac\uc5bc \uc218` (f8ce959f8d03, base 0 o file nay) — nhan khoa `so_serial` | hien-thi | chua truy (ws: eee3e5e) | ko=`""` + khoa `so_serial` |
| columns.py:287 | `\uc2a4\uce94 \ud69f\uc218` (588d877ab9a4, base 0) — nhan khoa `so_luot` | hien-thi | chua truy (ws: eee3e5e) | ko=`""` + khoa `so_luot` |
| columns.py:288 | `\uc218\ub3d9 \uc785\ub825 \ud589` (06d3450dd73a, base 0) — nhan khoa `manual_dong` | hien-thi | chua truy (ws: eee3e5e) | ko=`""` + khoa `manual_dong` |
| columns.py:289 | `\uc218\ub3d9 \uc785\ub825 \uc218\ub7c9` (a5405408979e, base 0) — nhan khoa `manual_qty` | hien-thi | chua truy (ws: eee3e5e) | ko=`""` + khoa `manual_qty` |
| planner/kieu_thoi_gian.py:1306 | docstring (ham phu span gio cua `_parse_gio`): chua `7\uc2dc`, `\uc800\ub141` lam vi du (548a04458e0d, base 0) | nhan-dien (vi du trong docstring; khong chay, khong hien) | chua truy (ws: eee3e5e) | viet escape kep trong docstring (`\\uc2dc`, `\\uc800\ub141`) de gia tri AST khong con Hangul; 0 khoa moi |
| planner/kieu_thoi_gian.py:2190 | docstring `_dau_cuoi_ky`: chua `\ub9d0` (20b3d3f29379, base 0) | nhan-dien (docstring) | chua truy (ws: eee3e5e) | escape kep, dong bo voi sua o :2201 |
| planner/kieu_thoi_gian.py:2201 | `\ub9d0` trong tuple ma chay `("end", "\ub9d0")` cua `_dau_cuoi_ky` (dfbb3ea79fc8, base 0) | nhan-dien (marker doc cau: dang be mat moc cuoi ky tieng Han, khop vao van ban moc nguoi dung go) | chua truy (ws: eee3e5e) | dua vao ontology `khung.thoi_gian_kieu.ngay_ten.chot` (file mien ratchet, ham da doc enum nay) roi bo hardcode; du phong: ghim baseline co ly do |
| planner/ticket_adapter.py:497 | docstring `_standalone_digit`: chua `8\uc77c` lam vi du (2ceb45412eba, base 0) | nhan-dien (docstring) | chua truy (ws: eee3e5e) | escape kep trong docstring; 0 khoa moi |
| planner/tool_selector.py:562 | hang prompt LLM: chua `\ub0b4` trong vi du cum so huu `cua toi / my / \ub0b4` (559085a6cd8c, base 0) | nhan-dien (vi du trong prompt de LLM trich cum tieng Han cua cau hoi) | chua truy (ws: eee3e5e) | can GS chot: ghim baseline co ly do (prompt da duyet van tay) hoac vong prompt rieng thay vi du; 0 khoa khung_tra_loi |
| planner/tool_selector.py:3858 | docstring `_drop_fabricated_ticket_spans`: chua `8\uc2dc\ubd80\ud130` lam vi du (168701dc78a2, base 0) | nhan-dien (docstring) | chua truy (ws: eee3e5e) | escape kep trong docstring; 0 khoa moi |
| planner/tool_selector.py:3995 | docstring: chua `8\uc2dc`, `8\uc2dc\ubd80\ud130` lam vi du (207442cffa5b, base 0) | nhan-dien (docstring) | chua truy (ws: eee3e5e) | escape kep trong docstring; 0 khoa moi |

## De xuat vong code (tong hop)

- **columns.py — 0 khoa khung_tra_loi, +9 khoa ontology.** `_NHAN` la bang nhan cot hien cho nguoi dung theo locale (comment `columns.py:82`), nhung nguon chung cho nhan ko da co san: `khung.korean_column_labels` trong `config/ontology.yaml` (file mien ratchet), nap boi `_korean_column_labels()` (`columns.py:27-60`) khi phan tu ko cua `_NHAN` de `""` (`columns.py:291-297`); hien yaml moi co 3 khoa (`serial`, `scan_time`, `station`, ontology.yaml:1582). Vong code: dat ko=`""` cho 9 khoa tren + them 9 khoa vao yaml (gia tri giu nguyen tung chu). Rui ro THAP: thieu khoa yaml thi `KeyError` loi ngay (khong hien sai nhan), gia tri khong doi nen khong doi hien thi; can chay `test_bai56_v5` + `test_columns`. Du phong neu GS khong muon mo rong yaml: ghim baseline co ly do nhu 172 muc co san cua chinh file nay — kem sach hon.
- **planner/kieu_thoi_gian.py — 0 khoa khung_tra_loi, +1 tu ontology.** Hai docstring (:1306, :2190) chi can escape kep (rui ro gan 0, docstring khong chay). `:2201` la du lieu nhan dien that: docstring cua ham tu ghi no la dang be mat cua enum `chot` trong ontology; dua `\ub9d0` vao `ngay_ten.chot` giu nguyen dau ra `_dau_cuoi_ky` (ham da doc enum + dedup). Rui ro TRUNG BINH THAP: can grep nguoi dung khac cua `chot` truoc khi them.
- **planner/ticket_adapter.py — 0 khoa.** Chi docstring :497, escape kep, rui ro gan 0.
- **planner/tool_selector.py — 0 khoa khung_tra_loi.** Hai docstring (:3858, :3995) escape kep, rui ro gan 0. Hang prompt :562 la diem duy nhat can GS: prompt thuoc diem then chot duyet van tay; bo vi du `\ub0b4` co the lam LLM trich cum so huu `cua_toi` cho cau tieng Han kem di, nen hoac ghim baseline co ly do (1 hash), hoac giao vong prompt rieng co do lai.
- **Tong khoa khung_tra_loi moi can them: 0.** Khong muc nao la cau tra loi mau can dua ve `ai/khung_tra_loi.py` nhu E864 (E864 dua CAU hien thi; o day nhan cot co nguon chung rieng la ontology, con lai la docstring/prompt/marker).

## Ghi chu phuong phap

- Phan loai dua tren duong di cua gia tri: nhan `_NHAN` di vao bang tra cho nguoi dung (hien-thi); marker/prompt/docstring chi doc cau hoi hoac mo ta cach doc (nhan-dien).
- Hai muc trung hash o columns.py khong phan dinh duoc bang hash thuan (ratchet dem so luong, khong dem dong); quy thuoc lan thua ve khoi GS E452 (:282/:283) dua tren comment khoi va viec cac lan con lai nam o khoi cu da co trong baseline — S2 doi chieu lai khi mo vong code.
- BAO-KHOANH-E867.md cua M4 (file chong, chi doc): khong thay trong ws lan `/srv/muse` tai thoi diem khoanh — chua doi chieu duoc, da ghi CAN-S2 trong XONG.txt.

