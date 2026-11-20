# BAO-KHOANH-E866 — 31B: KO L2 hoi_may chung + MAY rerun title (M3, KHOANH, KHONG sua code)

Goc: `16120b97dabc` (ban luu 1 commit `8de6ca5` trong ws). Chi doc code, chay test le va probe tam (da xoa/khoi phuc); KHONG patch file nao trong `Backend/`. Stub `Backend/app/ai/groq_keys.py` tam (snapshot thieu, theo mau `tests/_groq_keys_fallback.py`), da xoa truoc commit, KHONG commit.

## Bang truoc (tai hien)

`cd Backend && python3 tests/test_31b_ask_back_keeps_tool.py` (day va `E863_CLOCK=night`): **HONG 2/25 = 23/25 ca hai**, dung bang S2: K `KO L2 asks back listing 4 machines`, R `MAY machine reply keeps the rerun title naming L2`. Guard lien quan: `test_rerun_full_params.py` **DAT 0/45**.

## Bang KET QUA

| ca | nguyen nhan | commit | phan loai | phuong an | de xuat |
|---|---|---|---|---|---|
| K | Span may KO bi `_drop_fabricated_ticket_spans` (tool_selector.py:3848) loai vi token cau hoi KO khong chua span duoi dang lien tuc: dau ngoac `(` o giua token va `)`+tro tu dinh sau so lam `_phrase_tokens` khong tach duoc `plasma`/`1`. Frame mat `doi_tuong` -> `chay()` truyen `None` -> `giai_may` hoi_may chung | khong truy duoc trong ws (repo 1 commit); nguon ghi trong docstring: E296 (drop) + KHOAN-KO-TACH-TOKEN-LATIN-HAN-V1 / KHOAN-KO-MA-LATIN-LOP-CHAN-SUA-V1 (tach token) | CODE | `_phrase_tokens` (tool_selector.py:3801-3818): coi ngoac `()[]` la bien token (thay cho chi strip hai dau), 1 luat chung vi/en/ko | CAN GS chot phuong an roi moi giao phieu sua; kem test: ca KO 31B + ca ngoac don o vi/en |
| R | `plan_changes_parameter` = True chi vi `frame/doi_tuong` doi `may plasma 1` -> `Plasma 1B` (rerun.py:295-299 `_frame_differs`); ngoai le bo sung :307 chi bao slot CHUA tung co, khong bao slot da co dang chung chung duoc cu the hoa khi tra loi hoi-lai. `app.py:4371` vi the khong gan note | GS E237 / E138-R1 B3 (docstring rerun.py:302-307; GS-QUYET-0411.md:1968,3268) | CODE (CAN GS) | Truyen `_pending_for_rerun` vao `plan_changes_parameter` (app.py:4371); khi co pending hoi-lai, doi `frame/doi_tuong` cung `loai` chi de cu the hoa slot duoc hoi thi khong tinh la doi tham so; ngoai pending giu nguyen (U11 van True) | CAN GS: hai luat cham nhau o bien nay (xem R-ii) — GS chot CODE hay G truoc khi sua |

## K — KO L2: vi sao khac VI/EN tai giai_may

### (i) Theo tung buoc (probe e2e tren test_31b, in trong chay()/giai_may())

1. Phieu (scripted, giong phieu LLM that): VI `doi_tuong=[{may, 'may plasma 1'}]`, EN `[{may, 'machine plasma 1'}]`, KO `[{may, 'Plasma 1'}]` (test_31b:311-327). Ca ba deu qua kiem_khung/_validate con nguyen — khang dinh cua E863 dung o tang nay.
2. Nhung SAU validate, `select()` tra qua `_drop_fabricated_ticket_spans` (diem goi tool_selector.py:4163-4164; ham :3848-3982): span chi song neu `_phrase_tokens(span)` la day token lien tuc trong `_phrase_tokens(cau)` (:3962-3964 `_stated`/`_contains_tokens`), hoac thuoc `settled` (khung cu/candidate). Ket qua do truc tiep:
   - VI: q=`(vay,bao,nhieu,so,serial,di,qua,may,plasma,1)`, span=`(may,plasma,1)` -> True.
   - EN: span=`(machine,plasma,1)` -> True.
   - KO: q=`(플라즈마,1,번,기계(plasma,1)를,통과한,...)` (dang NFKD jamo trong log), span=`(plasma,1)` -> **False**.
   Ly do: `_phrase_tokens` (:3801-3818) chi `strip(_TOK_PUNCT)` o HAI DAU token (:3810) va `_split_latin_hangul` (:3744-3759) chi tach khi Latin va Hangul KE TRUC TIEP. Trong `기계(Plasma`: `(` (loai 'o') chen giua Hangul va Latin nen khong tach; trong `1)를`: `)` chen giua so va tro tu `를`, va `_split_hangul_particle` (:3778) chi chay tren token THUAN Hangul nen khong tach not. Span Latin nam trong ngoac — cach viet Han/Latin pho bien `플라즈마 1번 기계(Plasma 1)` — thanh hai token dinh, khong lien tuc.
3. He qua drop (:3971-3982): `bad_machines=['Plasma 1']` -> bo `args.equipment`, them `missing='may'`, va XOA item khoi `frame.doi_tuong` cua result. Probe o `chay()` (dem_serial_service.py:1693-1694): VI/EN `khung.doi_tuong=[{...}]`, KO `khung.doi_tuong=[]` -> `_cum_ds=[]`.
4. `chay()` :1699/:1711 goi `giai_may(text, routing, None)`; `giai_may` :1425-1427 `_phrases` rong -> `raise HoiLai('hoi_may')` — hoi_may CHUNG, khong liet ke. VI/EN vao `thuc_the.tim_may` (dem_serial_service.py:1464): probe cho `mo_ho` = 4 may PLASMA-1A..D -> `HoiLai('nhieu_may', ten=...)` :1476-1488 liet ke dung. Chuan hoa ten/khop danh muc KHONG phai cho lech: chung minh nhan qua — vo hieu tam `_drop_fabricated_ticket_spans` (tra nguyen result) thi KO L2 QUA, bo test 24/25 (chi con R do), tuc `tim_may('Plasma 1')` tren cung danh muc gia lap van ra mo_ho 4 may nhu VI/EN. Da khoi phuc file sau probe.

### (ii) Tren prod c0faee0c?

**Khong kiem duoc**: `git cat-file -t c0faee0c` -> `fatal: Not a valid object name` trong ws nay; khong co cay prod trong ws. CAN-S2 chay test_31b tren cay prod neu can ket luan. (Co che lech nam o code chung, khong phu thuoc du lieu.)

### (iii) Commit dua vao hanh vi

**Khong truy duoc trong ws**: repo la ban luu 1 commit (`8de6ca5 goc 16120b97dabc`), `git log -S _drop_fabricated_ticket_spans` va `-S _split_hangul_particle` deu chi tra commit goc do. Nguon ghi ngay trong code: drop = **E296** (docstring :3849); tach Latin|Hangul = **KHOAN-KO-TACH-TOKEN-LATIN-HAN-V1** (:3860-3864); tach tro tu cuoi = **KHOAN-KO-MA-LATIN-LOP-CHAN-SUA-V1** (:3864-3869, :3908-3911). Ca hai vong KO truoc deu chua ngoac don: chung chi them BIEN, khong xu ly dau cau o GIUA token.

### (iv) Phuong an sua nho nhat (1 luat chung vi/en/ko)

Trong `_phrase_tokens` (tool_selector.py:3809-3810): coi cac dau ngoac `()[]` la bien token nhu khoang trang (dich sang khoang trang truoc khi split), thay vi chi strip dau cau o hai dau token. Ngoac khong bao gio la mot phan cua ten ma/so; luat ap cho moi ngon ngu, khong rieng KO. Mo phong ngoai code (khong sua san pham): q KO -> `(..,기계,plasma,1,를,..)`, span `(plasma,1)` lien tuc -> True; token VI/EN khong doi (kiem bang `==` tren hai cau mau). Rui ro can guard khi sua: `_phrase_tokens` cung dung cho span GIO — ngoac trong span gio hiem va cung duoc loi tu bien nay; chay lai cac bo span KO/E296/E637 khi lam phieu sua.

## R — MAY: rerun title khi chi doi_tuong doi

### (i) Luat hien tai + quyet dinh GS/chu SP

- Code: app.py:4371 chi gan note khi `plan_same_tool` va (`tham_chieu_cau_truoc` va `not plan_changes_parameter(...)`) hoac `is_rerun`. `plan_changes_parameter` (rerun.py:302-337, GS E237 hoan thien E138-R1 V4): MOI tham so deu tinh — tool/kind/entity/metrics/period/group_by/args/frame; `_frame_differs` (:295-299) chi xet cac path frame CO O CA HAI luot, lech gia tri la True. Ngoai le bo sung E138-R1 B3 (:307): luot truoc hoi-lai, luot nay chi dien slot luot truoc CHUA CO — period/factory dien vao args, va bat cu thu gi CHI XUAT HIEN trong frame (ke ca doi tuong duoc hoi) thi giu note.
- GS-QUYET-0411.md: grep `rerun`/`chay lai`: :1968 (R1 V4: doi ky -> khong note; CAN-S2: doi nha may trong bo sung van giu note theo B3), :3268 (Rerun V1 DAT, ghim B3 theo E237, test_rerun_full_params 45/45). `docs/kho-du-lieu-MES.md` khong co luat rerun title rieng (chi :197 GS E638: luot chay lai phai ra cung chi so/bang — khong lien quan ca nay).
- Bo ghim luat: test_rerun_full_params.py:7-9 + U10 (:435-437, slot frame chua co -> False) va U11 (:438-440, doi doi tuong frame -> True).

### (ii) Ky vong test_31b co khop luat? -> CODE (CAN GS)

Probe diff tham so o luot MAY: lech DUY NHAT la `frame/doi_tuong: [{may,'may plasma 1'}] -> [{may,'Plasma 1B'}]`; khong scalar/period/args/group_by nao lech. Theo chu cai U11 thi True la dung. NHUNG luot MAY khong phai cau moi nhu U11: no la luot BO SUNG tra loi dung cau hoi-lai `nhieu_may` cua L2 — co pending `cho_bo_sung` (app.py:3917-3930 `_pending_for_rerun`), `target_question` tra L2, `plan_same_tool` dung, phieu co `tham_chieu_cau_truoc=True`, va gia tri moi la mot trong 4 ung vien he thong vua liet ke. Muc dich cua ngoai le B3 (:307, 'the object the ask-back asked for included') la giu note cho dung luot dien slot duoc hoi nay; B3 chi hong o cho slot may o L2 DA CO MAT dang chung chung (`may plasma 1`, chua giai ra mot may) nen viec cu the hoa bi tinh nhu 'doi'. Ky vong test_31b (giu title ten L2) khop MUC DICH B3 va dinh nghia 31B (note chi ten cau luot nay that su chay lai), khong khop chu cai U11. Hai bo ghim cham nhau dung o bien 'chung chung -> cu the trong luot bo sung': **phan loai CODE, CAN GS chot** — neu GS doc U11 la luat bao phu ca luot bo sung thi dao thanh G (sua ghim 31b), M3 khong tu quyet.

### (iii) Neu CODE: phuong an nho nhat

1. `rerun.plan_changes_parameter` (rerun.py:302) nhan them `pending` (tham so tuy chon, mac dinh None nhu `target_question`/`plan_same_tool` da nhan o :142/:154), va app.py:4371 truyen `_pending_for_rerun` — hien chi hai ham kia duoc nhan, `plan_changes_parameter` thi khong (app.py la FILE M2 chong ghi — phieu sua can S2 dieu phoi).
2. Khi `pending` ton tai (luot truoc hoi-lai): trong `_frame_differs`, bo qua path `frame/doi_tuong` neu tap `loai` khong doi (chi cu the hoa slot duoc hoi); moi lech khac giu nguyen. Khong pending -> hanh vi cu: U11 van True, U10 van False, test_rerun_full_params giu 45/45.
3. Test phai co khi sua: 31B MAY DAT; them ca am — luot bo sung doi sang loai doi tuong khac / doi period kem theo -> van mat note.

## Bang chung (bang chung file:dong + lenh)

| kiem | truoc (goc) | sau (khoanh nay) |
|---|---|---|
| test_31b day | HONG 2/25 | giu nguyen 2/25 (khong sua code) |
| test_31b night (`E863_CLOCK=night`) | HONG 2/25 | giu nguyen 2/25 |
| test_rerun_full_params | DAT 0/45 | DAT 0/45 |
| Dot bien 1: tat `_drop_fabricated_ticket_spans` | — | 24/25, KO L2 QUA -> drop la nguyen nhan duy nhat cua K (da khoi phuc) |
| Dot bien 2 (mo phong, ngoai code): ngoac = bien token trong `_phrase_tokens` | span KO contains=False | contains=True, token VI/EN khong doi |
| Probe tham so luot MAY | — | lech duy nhat `frame/doi_tuong` (da khoi phuc rerun.py) |

Lenh repro: `cd Backend && python3 tests/test_31b_ask_back_keeps_tool.py` (va ban `E863_CLOCK=night`); can stub groq_keys tam (xem dau bao cao). Tien: 0$.
