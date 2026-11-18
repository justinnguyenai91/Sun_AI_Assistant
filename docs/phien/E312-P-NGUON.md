# E312 — nguon cac muc P (XONG khoanh, nguyen van) — S2 gom 18/11 cho KHOAN-E312-UNG-VIEN-P-DOT11

## KHOAN-E312-M1-CON-LAI-KHOANH-V1
```
KHOAN-E312-M1-CON-LAI-KHOANH-V1 (M1 v1) — KHOANH, CHI DOC. Goc 35b34655b3ef. Khong sua/patch/DO/LLM. 0$.
|CHO|QUYET DINH|PHIEU DA MANG|SONG?|TEST
semantic_resolver.py:60,73 parse_metrics(raw)|metrics|khung.chi_so|CHET|bo_find 27
semantic_resolver.py:124-172 _find_factory, extract_scope_filters(orig/raw)|factoryCode, line/model/process|nha_may prompt_spec:88; args line/model/process|CHET|—
semantic_resolver.py:181-190 regex _fresh orig|ke thua lineCode|KHONG=DUYET PROMPT|CHET|—
semantic_resolver.py:230-308 doi_moc(_frame_time); :304-308 hieu_thoi_gian(raw+orig) chan ke thua|time_range|khung.thoi_gian prompt_spec:116, ontology:1663|CHET|—
semantic_resolver.py:318,342,436,486-697 regex hour/group/sort/top|hour_range, group_by, limit/order_by|time_window, ontology:1234; chia_theo, sap_xep, top prompt_spec:92|CHET|—
semantic_resolver.py:707-759 canonical_entity/parse_metrics(orig)|khoa entity|cong_cu/entity+khung.chi_so|CHET|—
planner.py:1423-1424 chuyen cau sang to_semantic_plan|(M3) tool_selector:4666 equipmentCode|args.equipment|SONG (execute:835->_semantic_phase:1410)|go_fb 7 check
planner.py:1471,1486 _co_trong_cau(cau)|giu/thay _ten_goi ca nhan|_ten_goi (M3); khong truong ten/ma=DUYET PROMPT|SONG|bo ten_goi
planner.py:1557-1572 tim_ten_goi(text) chi khi thieu _ten_goi_bo|ten goi bo|_ten_goi_bo app.py luon dua (:1551)|CHET tren chat|—
kieu_thoi_gian.py:1850 doi_moc chi doc frame *_nguyen_van|from/to|khung.thoi_gian|SONG|kieu_thoi_gian 48, chap_nhan 34 check
kieu_thoi_gian.py:1399 hieu_thoi_gian(nv); nv=nguyen_van khung, KHONG ca cau|hoi_lai tuan|nhu tren|SONG|—
time_expressions.py:1584,1181,2571,2576 hieu_thoi_gian/find/co/bo_cum|moc/ky theo YAML|thu vien chung|SONG (caller M2/M3)|time_expressions 169 CASES, thoi_gian_chung 40 check
(3) __init__ planner.py:605-611 chi luu tham so. Chat SONG: execute:835->_semantic_phase:1410-1438 (GO-FB V3): co _tool_plan->to_semantic_plan, khong->CauLoi llm_unclear, KHONG goi resolve (test_go_fb_planner:178). app.py:6955 resolve chi khi debug True. analysis_service.py:70 goi app.semantic.resolver (class khac, stub); AnalysisService khong ai khoi tao (grep=0) => run_analysis CHET. XONG GO-FB sai: :70 khong live.
(4) V1 X: xoa semantic_resolver.py (838 dong)+bo __init__, SAU khi M3 xoa app.py:6955+app.py:162. V2 X: planner.py:1557-1572 (~15 dong). V3 P (S2/GS): truong phieu cho ke-thua-line (:181), ten/ma _ten_goi (:1486); truong khac da co. V4 G: giu kieu_thoi_gian.py+time_expressions.py. Khong cham file M2/M3/M4.
```

## KHOAN-E312-M2-CON-LAI-KHOANH-V2
```
KHOAN-E312-M2-CON-LAI-KHOANH-V2 — XONG (chi khoanh, 0$)
Goc 0854b9157693. Khong sua file SP/test, khong commit/patch, khong DO/LLM/MES that, khong tang1/run_all. A-E 0 sot: supply, hoi_sau, station_scope, scan_count, danh_muc; wh gr/gi da sua.

| # | file:dong | quyet dinh | truong phieu | test ghim | loai |
| 1 | oee_service.py:1401-1408 | loss may hay line (regex may/machine/thiet bi tren raw_query) | CO: fixed_params.view loss_line/loss_machine (templates.yaml:1056) | test_b09e_kho_nguon.py:427 | X |
| 2 | wh_service.py:547-549 | inspection iqc/pqc/oqc (regex raw) khi _scope thieu loai_kiem_tra | CO: _scope.loai_kiem_tra (ontology.yaml:1594) | test_e312_a1_wh_scope.py (21 check) | X |
| 3 | views_service.py:323-327 | reports iqc/pqc/oqc ('in' tren raw_query) | CHUA: loai_kiem_tra chi cong_cu [kiem_tra], khong co bien_ban_kiem_tra (tools.yaml:121) | test_bai56_v5.py:145 (R1 chi dem view) | P |
| 4 | mes_api_adapter.py:118-135 | cau tact -> di API thay kho (quet raw_query) | CHUA: ontology thieu synonym 'tact' cho takt_time (test_b09d2h.py:121); DW_PO_USER_KEYS:95 gom order_by/metrics | test_b09d2g.py | P |
| 5 | data_freshness.py:230-246 | cau hoi do-moi? (app.py:4326 goi) | CHUA: khong co truong y dinh do-moi | test_b58_do_moi.py (54 check) | P |
| 6 | dem_serial_service.py:1072-1082 | may: co doi_tuong chi khop cum do; khong co -> quet ca cau | CO 1 nua: khung.doi_tuong (chi duong LLM; plan rule-built khong co) | test_31c/31e/32s (giai_may) | X* |
| 7 | data_freshness.py:492-901 | guard_chat_reply: reply chi lap lai cau hoi? (echo) | — khong suy nghia moi, chi chong bia | test_b58_echo_question.py (6 check) | G |
| 8 | tra_kho_service.py:225 | dua cau sach cho LLM viet SQL (tra_kho_llm.py:125,211) | B theo V1, S2 quyet giu/bo | — | B |

G khac: views _schedule:145 raw_query khong dung; station_scope:139 khop ten KG.

Vong sua (thu tu, uoc dong, file M2 tru khi ghi khac): 1. oee+wh xoa regex (~10 dong). 2. views: them bien_ban_kiem_tra vao loai_kiem_tra (DUYET PROMPT) roi loc theo _scope (~10 dong). 3. mes_api: them synonym 'tact' (DUYET PROMPT) roi bo 'raw_query' khoi :122 (~5 dong). 4. data_freshness: truong y dinh do-moi (DUYET PROMPT); goi o app.py:4326 la M3 (~15 dong). 5. dem_serial: thieu doi_tuong thi hoi lai, duong LLM (*rule-built can S2 quyet) (~5 dong).

CAN-S2: (1) duyet mo rong loai_kiem_tra sang bien_ban_kiem_tra; (2) duyet synonym 'tact'; (3) duyet truong y dinh do-moi; (4) quyet plan rule-built o dem_serial; (5) tra_kho giu B hay bo.
```

## KHOAN-E312-M3-CON-LAI-KHOANH-V1
```
KHOAN-E312-M3-CON-LAI-KHOANH-V1 M3 CHI-DOC 0$ goc 1dbce2c. Truong: ontology khung.phieu (DA/CHUA). Loai tru theo de.
T1|tool_selector:2636,2785 reconcile|find(text) doan ky/latest khi thieu khung|thoi_gian DA|32r_a_v2|X
T2|tool_selector:3459 _reason_about_table|_REASON_RE: about_result->hoi_sau|y_dinh=tim_nguyen_nhan DA|hoi_sau_chat|X
T3|tool_selector:1166 _ambiguous_ask|ambiguous_tools(question)->hoi lai loai so lieu|CHUA|g1_ambiguous_phrase|P
T4|tool_selector:4121,4238,4302|reply_in_language x2 + vague_follow_up doi loai cau|CHUA|g2_kind_by_context|P
T5|tool_selector:1123,1242|tu chia + parse_group_by(question) khi khung thieu chieu|chia_theo DA|1b_follow_group_by|X
T6|tool_selector:1260,1344,1372,1404|micro-gate validate: fragment/chu do/dau hoi/how|tham_chieu,loai_cau DA|g2_kind_by_context|X
T7|tool_selector:828,3496|regex '1 may'; _DS_SERIAL_RE clarify->dem_serial|luc thieu CHUA chac|g2_kind_by_context|P
T8|tool_selector:3145 hoi_sau_plan|_HOI_SAU_RE: chi_so/nha may/line/model tu cau; chi con caller hoi_sau_service:186; ticket-first :4047|phieu dich vu CHUA|hoi_sau_chat|P
T9|tool_selector:4444 _chieu_top|0 caller/4 file (caller semantic_resolver:673, M1 go); _top_order_by:4476 doc khung.sap_xep|sap_xep DA|b09d2h|G
T10|tool_selector:674,3351,3690,4604; decision_engine:17,196; dinh_tuyen:103|bao ve nguyen_van; neo span; stated-test; B-3; pass-through; du_phong da go|DA|-|G
A1|app:4160,4318|freshness truoc bo chon; is_rerun OR|CHUA do_moi/rerun|b58_do_moi|P
A2|app:425,4176 _unknown_factory|chan nha may la truoc phieu (khoa so)|nha_may DA, chuyen sau select|-|X
A3|app:661-870,1069-1262 (goi 4078,4443,4687,5536)|cum ca/khung gio tu cau -> chan, so ca|CHUA truong ca|45_g3_shift_gate|P
A4|app:2514 _phep_tinh_cho_bang|doan_loai(cau) du phong; bi_phu_dinh(cau) veto|phep_tinh DA / phu dinh CHUA|b65_3e|X+P
A5|app:1848 _kiem_ma_go, 5720 tim_ten_goi|span ma/ten tu cau tho -> danh muc/bo loc|doi_tuong.nguyen_van DA|43_g3_acceptance|X
A6|app:277,243; 4029|offline huong/chi so tu cau; phan_tich lenh nguong tu cau|sap_xep/phep_tinh/nguong DA|1b56_one_brain_busy|X
A7|app:3619,2809-2872; 3236-3448; 3586; 485,1312; 4840,4851|selector-off (E320); keep_user_* giu span; UI truc tiep; 2 cong doc phieu; nhan_dien_tu_phieu|DA|b65_4b|G
SUA: S1 TS ~120d T5+T6+T2. S2 TS ~40d T1. S3 app ~150d sau M1 intent-parser AP (E561, tru planner/semantic_resolver): A5+A4+A6+A2. S4 prompt (GS duyet): T3+T4+T7+A1+A3-ca (B70)+A4-phu-dinh.
CAN-S2: dinh_tuyen:32 ghi R0 cu.
```

## KHOAN-E312-M4-CON-LAI-KHOANH-V1
```
KHOAN-E312-M4-CON-LAI-KHOANH-V1 — XONG (M4, 2026-11-18, KHOANH chi doc, 0$)
Goc 4a234fc3ebb1 (ws 9b334ce). Khong sua file san pham, khong patch, khong DO.
|#|Cho doc cau tho|Quyet dinh|Truong phieu|Loai|Test ghim|
|1|phep_tinh.py:1002 doan_loai, :983 co_phu_dinh, :992 bi_phu_dinh|loai phep + phu dinh|CO phep_tinh.loai (prompt_spec.yaml:108)|P|chung 167, noi 86|caller app.py:778,2702,2712,2715,2726|
|2|chi_ra_top.py:81 nhan_dien|kind/order/metric top-1 line|CO khung.sap_xep+chi_so (nhan_dien_tu_phieu:491)|X|b53b2_chi_ra_top 108|0 caller live|
|3|chi_ra_top.py:536 nhan_dien_chi_so|kind/order/metric bang loss/defect/oee|CO nhu (2)|X|b53b2_*|0 caller live|
|4|nguong_gia_dinh.py:264 phan_tich, :410 _phan_tich|lenh dat/bo/xem/hoi_lai + nguong|CO lenh_nguong (ontology.yaml:1552, prompt_spec.yaml:69)|P|nguong_gia_dinh 123|caller app.py:4200|
|5|hieu_cau.py:592 _so_canh, :454 _nha_may_duoc_phep, :724 _co_tu_toi, :741 _ten_hay_moc, :1078 _cau_noi_12h, :1691 _buoi_cua_cum, :1093 _sap_xep, :1107 _lenh_nguong|chi kiem ticket so/span (so canh tu khoa, factory registry, tu trong span, buoi cua span)|CO sap_xep.chieu ontology:1563; lenh_nguong:1552|G|b65_5_schema 119|—|
|6|oee_service.py:218 _loss_scope_from_plan|0 cho doc cau, ticket-only (da sua E554)|CO view/filters/args/khung.doi_tuong|G|e312_oee_loss_scope 20|—|
|7|nhan_dinh.py|0 cho (chi rows/entity/ky; 'cau' chi trong comment)|—|G|—|caller synthesis.py:21, khung_tra_loi.py:261, app.py:4196|
|8|prompt_spec.yaml|0 cho doc cau (chi text prompt)|CO lenh_nguong:69, sap_xep:120, phep_tinh:108|G|—|—|
Chu ai: phep_tinh goi tu app.py:480,778,2702; tool_selector.py:206; ticket_args.py:27; ticket_schema.py:65; synthesis.py:925. chi_ra_top goi tu app.py:1538,5009,5020,6862,6871 (chi nhan_dien_tu_phieu+tra_loi); tool_selector.py:1978,2065,2092,4567,4738,4865 (chi _chuan/_PHU_DINH). nguong_gia_dinh goi tu app.py:4195,4200,6935. nhan_dinh goi tu synthesis.py:21; khung_tra_loi.py:261,277,293,349; app.py:4196,5074,6744,7487; metrics_insights.py:119.
SUA: R1 XOA chet chi_ra_top:81+536 (~120 dong + test b53b2) — chu chi_ra_top.py — truoc. R2 PHEP_TINH: app.py dung ticket phep_tinh.loai, xoa doan_loai fallback (~60 dong) — chu app.py (M3)+phep_tinh.py. R3 NGUONG: app.py:4200 dung ticket lenh_nguong, xoa phan_tich (~250 dong) — chu app.py (M3)+nguong_gia_dinh.py. Khong vong cho hieu_cau/oee/nhan_dinh/prompt_spec (G).
```

## KHOAN-E312-APP-S3-SUA-V1
```
KHOAN-E312-APP-S3-SUA-V1 (M3) root 301bf6211adf, commit 03bdadd, 1 patch; clean-apply on pristine root OK, new test DAT 26/26 there.
item | file:line | ticket field | X/P | test
A2 | app.py:480 _unknown_factory_in_plan, :4447 guard after selector, :4256 text scan only when selector off | khung.nha_may_nguyen_van + filters/args.factoryCode vs registry | X | A2 x12 vi/en/ko
A4 | app.py:2592 _phep_tinh_cho_bang | plan phep_tinh.loai + muc_tieu (from muc_tieu_nguyen_van) | X | A4 x6
A4 | app.py:2592 cot_theo_cau kept | phep_tinh.cot/dong have no ticket source (adapter always empties them) | P | -
A4 | app.py:2592 bi_phu_dinh kept (H-437 veto) | no negation field on the ticket | P | -
A6 | app.py:292 offline + :244 _chi_so_khong_la_tot | khung.sap_xep.chieu + khung.chi_so | X | A6 x8
A6 | app.py:4109 _ngd.phan_tich kept | khung.lenh_nguong carries only nguong[].gia_tri spans; ontology has no metric/direction key | P | -
EVIDENCE: new test_e312_app_s3 root crash AttributeError (_unknown_factory_in_plan absent) -> patch DAT 26/26. Mutations: restore doan_loai(cau) fallback -> A4_no_field_no_guess red; pre-ticket text guard unconditional -> A2_text_scan_only_when_selector_off red.
Acceptance (groq stub, root->patch): identical b65_4b 0/449, 45_g3 0/40, 1b56 0/77, b58 0, b65_2_luot2 0/321, b65_3d 0/1454, oee 0, 43_g3 2/41, b65_7 5/146, bai54_v5_tester 50/234, khoan_nhom2 5/17, b65_2_tester crash identical (pre-existing). bai54_v5 >4 min under stub both sides, unmeasured; plain run_all crashes all app suites on missing groq_keys.py, identical.
Worse -> CAN-S2, other lanes' tests NOT edited: phep_tinh_noi 5->17/205 (new C2 C12-C20 C25 F3, pin keyword fallback); b65_3e 5->13/107 (new C1 C2 C5 C6 C9 D1 D1b D2, pin keyword spec); kiem_so_chung 0->1/400 (E99: harness ticket for 'doanh thu nha may XYZ9' has no factory span -> no abstain); b65_2_vong_sua 0->1/52 (A7 pins text scan in _chi_so_khong_la_tot).
go_intent_factory_guard: no such file/suite on this root (grep empty).
```

## KHOAN-E312-M2-ANALYSIS-KHOANH2-V1
```
KHOAN-E312-M2-ANALYSIS-KHOANH2-V1 — XONG (chi khoanh, 0$)
Goc b1326bc6cb36. Khong sua file, khong commit/patch, khong DO/LLM/MES that. (1) S2 da xac nhan analysis_service.py chet.

(2) dem_serial: plan rule-built tool_selector.py:3223-3245 tra args {} (khong khung/doi_tuong). chay() dem_serial_service.py:1309-1310 lay khung.doi_tuong[].nguyen_van -> giai_may() :1315/:1327; khong co -> giai_may :1081-1083 quet ca cau (KG :1101-1102, catalogue :1118). tools.yaml:183-195 requires_one [may], khong co arg may. Phieu LLM that CO qua: hoi_quy_chat_that.yaml:59 cong_cu dem_serial, doi_tuong 'airleak test 1' loai may, chi_so so_serial. Ca toan nha may :1598 khong doi_tuong, group_by line (H64) -> quet ca cau roi hoi lai. doc_khung_gio :153-169 chi doc cau de chon ly do hoi lai (:114), khong lay khung gio.

| # | file:dong | quyet dinh | truong phieu | test ghim | loai |
| 1 | dem_serial_service.py:1072-1082 | may: co doi_tuong chi khop cum do; khong co -> quet ca cau | CO 1 nua: khung.doi_tuong (chi duong LLM) | test_31c/31e/32s | X* |
| 2 | oee_service.py:1401-1408 | loss may hay line (regex raw_query) | CO: fixed_params.view loss_line/loss_machine | test_b09e_kho_nguon.py | X |
| 3 | views_service.py:323-327 | reports iqc/pqc/oqc ('in' raw_query) | CHUA: loai_kiem_tra khong co bien_ban_kiem_tra | test_bai56_v5.py | P |
| 4 | mes_api_adapter.py:118-135 | cau tact -> di API thay kho | CHUA: ontology thieu synonym 'tact' | test_b09d2g.py | P |
| 5 | data_freshness.py:230-246 | cau hoi do-moi? (app.py:4326) | CHUA: khong co truong y dinh do-moi | test_b58_do_moi.py | P |
| 6 | tra_kho_service.py:225 | dua cau sach cho LLM viet SQL | B theo V1, S2 quyet giu/bo | — | B |
| 7 | data_freshness.py:492-901 | guard: reply chi lap lai cau hoi? | — chi chong bia | test_b58_echo_question.py | G |

(3) Khong con cho moi: danh_muc_service.py:67-81 chi doc 1 cum doi_tuong (:260-269); scan_count/danh_muc/hoi_sau/supply/truy_vet chi doc truong phieu; tra_kho_guard chi doc SQL do LLM sinh. wh_service.py:540-545 da sua xong o goc nay, rut khoi danh sach.

(4) Vong sua: 1. oee (~5 dong). 2. views (~10, DUYET PROMPT). 3. mes_api (~5, DUYET PROMPT). 4. data_freshness (~15; app.py:4326 la M3). 5. dem_serial (~5, S2 quyet rule-built). 6. tra_kho (S2 quyet).

CAN-S2: (1) mo rong loai_kiem_tra sang bien_ban_kiem_tra; (2) synonym 'tact'; (3) truong y dinh do-moi; (4) rule-built dem_serial; (5) tra_kho giu B hay bo.
```

## KHOAN-E312-OEE-VIEWS-KHOANH-V1
```
XONG — KHOAN-E312-OEE-VIEWS-KHOANH-V1 (M4, vong 1, KHOANH, 0$)
Goc 30555fa91f43 (b9d91b4). Khong sua file, khong patch/commit. Khong DO/LLM/MES that.
Bang E312 M2 KHONG co trong goc; chi co DE-E312-OEE-VIEWS-KHOANH.txt.

(A) OEE loss may/line: oee_service.py:1401-1403. (B) VIEWS bien ban: views_service.py:323-327.

1. Chuoi goi (ca hai duong prod chinh): POST /analyze app.py:7417 -> _analyze_impl:3725 -> select():4180 -> Planner.execute planner.py:1411 -> to_semantic_plan:4639 dat raw_query=user_input (:4710) -> (A) execute() doc :1401; (B) execute:332, view=reports -> _reports :370, doc :323.
2. Truong thay the: (A) CO mot phan: args/filters.equipment, args.node_code (station_scope.station_query :40-65, KG); group_by equipment -> :1405. Tu tran "may" khong ma/ten thi khong co truong: parse_group_by chi xet sau "theo" (ontology:646). (B) CO o ontology, CHUA toi adapter: khung.pham_vi.loai_kiem_tra {iqc,pqc,oqc} ontology:1590; wh_service doc _scope.loai_kiem_tra :545-547. Nhung cong_cu chi [kiem_tra] nen frame_scope_params (tool_selector:2727) khong dat _scope cho bien_ban_kiem_tra (tools.yaml:121-125, group_by []).
3. Views loai_kiem DA CO o ontology/khung. Chi thieu cong_cu bien_ban_kiem_tra -> sua 1 dong ontology, khong can enum moi. (A: khong ap dung.)
4. Khi vang: (A) HOI LAI: kho-du-lieu-MES.md:22-25 production vs machine loss loai tru nhau, scope production|machine, "phai noi ro dang hoi loai nao; tong gop hai loai la sai nghia" -> khong mac dinh. Co che CauLoi (khung_tra_loi.py:3242). (B) HOI LAI: khong co luat nguon cho mac dinh; _reports hien tra tat ca khi khong co tu khoa. Hoi lai loai kiem (ma IQC/PQC/OQC da co).
5. Ca that: (A) hoi_quy_chat_that.yaml id 3e1901897bae45b2 ("the con dung may tuan nay?", template loss.line.default, group_by line/symptom/equipment) — cau noi "may" nhung template line: mo ho. (B) Khong co ca nao: grep iqc|oqc|pqc trong fixture = 0.
6. Test ghim regex: (A) test_dw_month_b09d3.py:177-180 oplan() truyen raw_query "dung may", nhung :571-572 chi goi _load_dw, khong qua execute() -> regex khong duoc ghim. test_oee_b08e.py:209 chi truyen "san luong theo line". (B) Khong test nao goi _reports/execute voi raw_query chua iqc/oqc/pqc. -> Khong co test ghim truc tiep; them test moi, khong co ung vien retire E300.
7. De xuat (1 file/vong + test bat bien raw_query): SUA 1: chi oee_service.py — doc _scope/args.equipment truoc, regex chi khi vang, mo ho -> hoi lai. Test: cung plan, raw_query "dung may"/"dung line"/"" -> view/hoi lai khong doi. SUA 2: ontology.yaml them bien_ban_kiem_tra vao cong_cu loai_kiem_tra (:1590) + _reports doc _scope.loai_kiem_tra truoc; test bat bien tuong tu.

CAN-S2: (1) Bang E312 M2 khong co trong goc — S2 gui lai duong dan? (2) Cau chi co tu "may" khong ma/ten, khong "theo may": hoi lai hay mac dinh loss_line (template loss.line.default o ca 3e1901897bae45b2)? (3) Them bien_ban_kiem_tra vao cong_cu loai_kiem_tra co can DUYET PROMPT khong, hay chi sua ontology?
Chi phi: 0$.
```

## KHOAN-E312-M1-MA-GO-KHOANH-V1
```
KHOAN-E312-M1-MA-GO-KHOANH-V1 (M1, vong 1) — CHI DOC, KHONG sua, KHONG patch. Goc f7b71d6739ce. 0$.
X=xoa duong doc cau tho; P=sua prompt (can duyet); G=giu nguyen.
| # | Ket luan (file:dong) | Loai |
| 1 | _gop_ma_go_thang (planner.py:1566) doc cau tho: text=original_input (planner.py:1557) -> extract_multi_codes (scope_filters.py:333, chi noi , & / va and voi); hoac/so voi/vs qua _ma_go (planner.py:1587). Phieu LLM CHI mang ma go thang dang nguyen_van don: ticket_adapter.py:561 args[key]=nguyen_van (ontology.yaml:1407), khong co list da gop/da kiem; pham_vi khong mang ma doi tuong (ticket_adapter.py:639 chi huong_truy_vet/cung_lo). Duong song tren chat: app.py:5822 _kiem_ma_go(user_input) -> 5832 _ma_go -> planner.py:1490 _ap_ma_go. Test ghim: test_b07f_nhieu_ma.py (67 check). | G |
| 2 | _co_trong_cau (planner.py:1486; ten_goi_map.py:221) thay duoc bang khung.doi_tuong[*].nguyen_van (ticket_adapter.py:692) + pham_vi.nguyen_van (:720), TRU loai cua_toi (ontology.yaml:1423): gia tri params[k] khong nam trong span nao -> thay bang ma ho so nhu hien tai. Neu muon chac: truong moi doi_tuong[*].go_thang (bool, span go thang hay suy tu ngu canh) — cho DUYET PROMPT. | P |
| 3 | 3 ca fixture deu mang ten trong ky_vong doi_tuong -> thay bang span KHONG mat ten theo bao phu: 6951c267 (fixture:2758, tram final, mang: final/tram); 1566a67e (fixture:3228, Line Motor/Final, mang gop 1 span); 802739a9 (fixture:3269, nhu tren). Mat o cau truc: span gop loai line_tram KHONG map args (grep line_tram trong ontology/ticket_adapter/tool_selector = 0) -> lookup theo loai mat ca 2 ten; ten LLM bo/chua_hieu; bo >=2 ma khong tinh duoc tu 1 item. | G |
| 4 | Xep loai: (1) G, (2) P, (3) G. Vong SUA: M1 them go_thang + tach line_tram thanh 2 item doi_tuong (prompt_spec.yaml/ontology.yaml + ticket_adapter.py, can duyet PROMPT); app.py/tool_selector.py la M3, khong dung. | - |
```
