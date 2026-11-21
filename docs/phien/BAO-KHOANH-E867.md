# BAO-KHOANH-E867 — test_bai56 HONG 9/1319 (M4, KHOANH, khong sua code)

Goc: `9afd5cae3733` (snapshot 1 commit `215da0a`; `552ba3f3`/`f4023d83` khong co trong snapshot:
`git cat-file -t` bao "Not a valid object name", `git log --all` chi 1 commit — moi muc "commit" duoi day ghi
"khong tra duoc trong snapshot", can S2 tra tren prod). Bang truoc cua S2 (21/11 ~03:5x, .venv):
test_bai56 HONG 9/1319, giong het tren prod `c0faee0c`.

## Tai hien cuc bo

- `python3 Backend/tests/test_bai56.py` bang python he thong KHONG tai hien duoc nhom D: probe chay
  `python -I` (`test_bai56.py:252`, bo qua user-site), ma `httpx` cua may nay nam o user-site
  (`~/.local/lib/python3.12/site-packages/httpx`) nen probe chet o D0, keo theo D8/D9/D10 — loi moi truong,
  khong phai san pham.
- Chay probe truc tiep (khong `-I`) voi stub tam `groq_keys.py` (file vang trong snapshot, stub chi co
  `GROQ_URL/has_keys/chat_async/chat_sync/soonest_wait/status/keys_overview`, da XOA truoc commit) thi tai
  hien DUNG mau cua S2: `nhap_ko_*_user` 6 ca `http=200, error=None` + cau hoi lai tieng Han;
  `chanso_vi/en` ra cau du phong kem dong `khong_ai`; `chanso_ko` ra cau hoi lai.
- Quyet dinh GS tim duoc: luat E312-A1 chi co trong comment code (`wh_service.py:514-517`) va
  `Backend/tests/test_e312_a1_wh_scope.py`; grep `docs/phien/GS-QUYET-0411.md` va `docs/kho-du-lieu-MES.md`
  khong thay muc E312-A1 / E861 / `wh_hoi_loai`.

## Bang ket qua

| Nhom | Nguyen nhan | Commit | G/CODE | Phuong an | De xuat |
|---|---|---|---|---|---|
| D1 x6 `nhap_ko_{conn,h500,html,q401,q403,q601}_user`: `http=200, error=None` | Cau hoi lai `wh_hoi_loai` chan TRUOC moi luot MES: `wh_service.py:516-517` raise `CauLoi.tu_ma("wh_hoi_loai", ...)` khi `_scope.loai_nhap` khong thuoc `{"PURCHASE","PRODUCTION"}` (`wh_service.py:51`); cau ko o `khung_tra_loi.py:726`. Cau ko trong test (`_bai56_hanh_vi.py:47-48`: "TMS 2026년 9월 goods receipt 보여줘") khong chua cum chi loai nhap: catalogue `ontology.yaml:1902-1903` cho purchase ko=`구매 입고`, production ko=`생산 입고`; trong khi vi "nhập kho mua hàng" va en "purchase goods receipt" khop dung cum catalogue. Luat E312-A1 (`wh_service.py:514-517`) cam doan tu cau chu nen hoi lai la DUNG luat. | Khong tra duoc trong snapshot (cau ko da nhu vay tu khi nao — CAN-S2) | G | Sua cau ko trong test thanh "TMS 2026년 9월 구매 입고 보여줘" (hoac doi ky vong thanh cau hoi lai). | Vong sau sua test theo phuong an; khong sua code. |
| D9 `chanso_ko` + D12 `chanso_vi/en` (chung 1 goc) | Probe goi sai ham: `_bai56_hanh_vi.py:162` `_pt` goi `chan_so.danh_dau_llm()`, nhung ham nay chi co o `kiem_so.py:97`; `chan_so.py` khong co thuoc tinh do (moi noi khac goi `kiem_so.danh_dau_llm()`: `synthesis.py:1122`, `test_b65_2b_l2_tester.py:142,186,213,220,233`). `_pt` nem `AttributeError` -> `app.py:6860-6880` synthesis chet -> `cau_du_phong` (`khung_tra_loi.py:405-410`, ghep `_MAU[lang]["khong_ai"]`, `khung_tra_loi.py:239/245/251`) -> D9 vi/en dau NHO duong du phong, D12 vi/en lech voi goc (van ban goc la cau chan so). Thi nghiem: sua probe trong /tmp thanh `chan_so.kiem_so.danh_dau_llm()` -> `chanso_vi/en` ra cau `CO_DINH_BANG` (`khung_tra_loi.py:3238-3243`), khong con dong `khong_ai`, log `[KiemSo] chan: cau_co_dinh (loi_RuntimeError, 1 so la...)`; `chanso_ko` van cau hoi lai (do D1). | Khong tra duoc trong snapshot (chan_so mat re-export / probe viet sai tu commit nao — CAN-S2 chay `git log -S danh_dau_llm` tren prod) | G (dong goi probe) + CAN GS (ky vong D9) | Vong sau sua 1 dong probe `_bai56_hanh_vi.py:162` ve `kiem_so.danh_dau_llm()`; D9 sau do se SAI ca vi/en vi `cau_mau`/`CO_DINH` khong chua `khong_ai` (`dong_nhan_dinh`, `khung_tra_loi.py:318`, khong ghep `khong_ai`) — GS chot truoc: (a) D9 ky vong cau `CO_DINH`, hay (b) chan so viet lai that bai phai tra `cau_du_phong`. | CAN GS muc nay; khong sua code khi chua co quyet dinh. |
| I2 danh sach chuoi Viet (1 check, 6 muc lech) | Chay lai may quet dung logic test (kem dieu chinh `test_bai56.py:621-648`): I1 khong co muc moi. 6 muc lech: (1) `danh_muc_service._named_node_asked` ghi (1,RE) thuc 0 — regex "nhà máy" nay viet bang `\u` escapes (`danh_muc_service.py:105-107`), may quet chi dem ky tu co dau viet truc tiep; (2) `oee_service.execute` ghi (2,RE) thuc 0 — than `execute` (`oee_service.py:1430+`) khong con regex doc cau chu (ghi chu E312/E740 trong ham: "The question text is never read here"); (3) `wh_service.execute` ghi (5,RE) thuc 0 — tuong tu (`wh_service.py:475+`), scope lay tu frame/ticket; (4-5) `groq_keys._chat_async_groq` (4,PR) va `_chat_sync_groq` (3,PR) thuc 0 — file vang trong snapshot; (6) `dw/job_dem._run_locked` ghi (7,LOG) thuc 9 — them 2 chuoi LOG (`job_dem.py:683+`). | Khong tra duoc trong snapshot (cmt xoa regex / doi `\u` — CAN-S2 neu can) | G | Vong sau cap nhat `_bai56_viet_ngoai_le.py`: bo 5 muc ve 0 (danh_muc 1->0, oee 2->0, wh 5->0, groq_keys 4->0, 3->0), sua `job_dem._run_locked` 7->9. | Vong sau sua danh sach theo phuong an. |

## Doi chieu D1 (de-bai muc 2)

- Nhanh vi/en cung ma loi CO tra `error=`: probe `nhap_vi_conn_user` / `nhap_en_conn_user` -> `error=mes_unreachable`;
  `sl_ko_conn_user` -> `mes_unreachable`, `oee_ko_q401_user` -> `no_permission`. Plumbing `error=` theo locale ko
  van tot o loai cau khac — gia thuyet "1 luat chung thieu error" BI BAC; chi ko + nhap kho thieu error vi re
  nhanh hoi lai truoc MES.
- D12 loai `_ko_` theo thiet ke (`test_bai56.py:331-333`), nen `chanso_ko` khong co trong D12.

## CAN-S2

1. D9: chot ky vong chanso khi viet lai that bai — cau `CO_DINH` hay cau `cau_du_phong` (kem `khong_ai`)?
2. Tren prod, tra commit: (a) cau ko nhap kho co tu khi nao; (b) `git log -S danh_dau_llm -- Backend/app/ai/chan_so.py`.
3. Xac nhan stub `groq_keys.py` cua S2 co 2 ham `_chat_async_groq/_chat_sync_groq` khong (anh huong muc I2 4-5).

## File de xuat cho vong sau

- Vong sau (SUA test, khong sua `Backend/`): `_bai56_hanh_vi.py:47-48` (cau ko -> "구매 입고"),
  `_bai56_hanh_vi.py:162` (`kiem_so.danh_dau_llm()`), `_bai56_viet_ngoai_le.py` (6 muc I2 tren),
  ky vong D9 theo quyet dinh CAN-S2 muc 1.

