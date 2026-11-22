# BAO-KHOANH-E956-TRAM — khoanh 6 cong cu tram (CHI DOC)

Goc: b2e19a98a15e. Ngay: 21/11/2026. Khong sua code, khong patch code.

Phuong phap: doc code + chay THAT tren goc: KG gia tu viet (ten bia: Tram A/B/C, May A1..C1, Cong doan A/B, Line A; Tram A: 2 RUNNING + 1 DELETED) + MES gia (rows tu viet, 0 LLM, 0 MES that). Repro (may 113): `cd Backend && python3 /tmp/probe_e956.py` ; `python3 /tmp/probe_giai.py` (file probe o /tmp, khong trong patch).

Probe chinh: resolve Tram A=single eq=[EQ03(DELETED),EQ02,EQ01]; giai_may Tram A ma=EQ03, Cong doan A ma=EQ04 (may Tram B), Line A ma=EQ05; dem() 5 rows (trung S2, S4 cua may DELETED) -> so_serial=4 DISTINCT, so_luot=5; scan_count (ii) nhan ca id DELETED [200,201,202]; resolve_for_plan=None cho nut cong_doan/line.

## Bang: cong cu | nut | hanh vi | file:ham:dong | loai | vong sua

| Cong cu | Nut | Hanh vi hien tai | Vi tri | Loai | Vong |
|---|---|---|---|---|---|
| dem_serial | TRAM nhieu may | So = toan process (ca tram khac + serial may DELETED), nhan ten tram; ma = _eq[0] = may DELETED | dem_serial_service:giai_may:1527-1532; chay:1803-1807; dem:1065-1087 | A | V1 M4 |
| dem_serial | PROCESS nhieu may | requires_one coi cong_doan nhu may; ma=_eq[0] (may tram khac); so = toan process (dung tong tinh co), khong chi tiet tung may | tool_selector:781; giai_may:1527-1532 | B | V1 M4 |
| dem_serial | LINE nhieu may | Mac dinh hoi lai may (B); neu group_by line thi qua, ma=_eq[0], so = 1 process cua may do gan cho ca line | tool_selector:781; giai_may:1527-1532 | A(dk)/B | V1 M4+M3 |
| dem_serial | tram 1 may | Dung khi process chi chua tram do; neu process chung nhieu tram thi van dem ca process | nhu tren | DUNG* | - |
| scan_count | TRAM nhieu may | (i) DISTINCT tren tap tram + (ii) DISTINCT tren tap may, tong dem 1 lan, chi tiet tung nut khi grouped; (ii) truyen ca id may DELETED | scan_count_service:chay:495-518; count_scans:119-153 | DUNG* | - |
| scan_count | PROCESS nhieu may | _frame_node bo qua loai process -> hoi lai (ScanClarify); chi node_code moi dem ca hau due | scan_count_service:379-400, 434-440 | B | V2 M3 |
| scan_count | LINE nhieu may | Nhu PROCESS | nhu tren | B | V2 M3 |
| scan_count | tram 1 may | Dung (tap 1 may) | nhu TRAM | DUNG* | - |
| san_luong | TRAM nhieu may | Loc theo TEN tram khi rows co workstation; khong co -> ghi scope_tram_chua_loc + tra so line; khong chi tiet tung may | mes_api_adapter:561-568, 889-897 | B | V2 |
| san_luong | PROCESS nhieu may | Scope None -> khong loc tram; tong nho plan filters (processPks); thieu chi tiet may | station_scope:resolve_for_plan; mes_api_adapter:561-568 | B | V2 |
| san_luong | LINE nhieu may | Nhu PROCESS (linePks) | nhu tren | B | V2 |
| san_luong | tram 1 may | Dung khi goi ten tram; goi ten may truc tiep -> scope may KHONG stash -> so ca line gan cho 1 may, im lang | mes_api_adapter:567-568 | A | V2 |
| oee | TRAM nhieu may | Loc scans theo ten tram, loss theo equipment, cal theo process; aggregate chi cong planned time cho may RUNNING khong loss (V4) | oee_service:527-552, 1599-1606 | DUNG* | - |
| oee | PROCESS nhieu may | Scope None -> tra so line/nha may kem ghi chu (filtered=False); thieu chi tiet | oee_service:527-552, 1648-1670 | B | V2 |
| oee | LINE nhieu may | Nhu PROCESS | nhu tren | B | V2 |
| oee | tram 1 may | Dung khi goi ten tram; goi ten may -> scope may bi bo (execute:1669-1670) -> OEE ca line gan cho 1 may, im lang | oee_service:1669-1670 | A | V2 |
| dung_may | TRAM nhieu may | mc_loss loc theo equipment (chi may co dong loss moi vao tong; DELETED khong dong = 0), line_loss theo process; chi tiet qua loss_machine | oee_service:449-470; dw:1047-1054 | DUNG | - |
| dung_may | PROCESS nhieu may | _loss_view tra None (process khong phai may/line) -> hoi lai | oee_service:230-266 | B | V2 M3 |
| dung_may | LINE nhieu may | _loss_view tra "line" -> tong line, thieu chi tiet tram/may | oee_service:230-266 | B | V2 M3 |
| dung_may | tram 1 may | loss_machine giu scope may -> loc dung theo equipment | oee_service:1661-1670 | DUNG | - |
| loi | TRAM nhieu may | Tong tram dung (DW theo workstation_code; API filter chi tram); khong chi tiet tung may (fact_defect khong co equipment) -> trai E47(1) | dw_reader:765-787; mes_api_adapter:875-883 | B | V3 |
| loi | PROCESS nhieu may | Scope None -> tong nho plan filters; thieu chi tiet | station_scope; mes_api_adapter:544-554 | B | V2 |
| loi | LINE nhieu may | Nhu PROCESS | nhu tren | B | V2 |
| loi | tram 1 may | Dung; goi ten may -> dua len tram cha (dw_reader:769-771) -> tong tram gan cho 1 may, im lang | dw_reader:765-787 | A | V2/V3 |

Ghi chu. A = sai so im lang (5 o: dem_serial TRAM, dem_serial LINE khi group_by, san_luong may-named, oee may-named, loi may-named). B = hoi lai / thieu chi tiet. DUNG* = dung voi dieu kien o cot hanh vi. May DELETED/khong RUNNING: `equipment_of`/`equipment_codes` khong loc state (kg_station_resolver:573-588); chi `station_scope._running_equipment_codes` loc RUNNING (189-202) va chi oee dung no (V4). scan_count (ii) truyen ca id DELETED vao reader. Loi/dung_may: DELETED chi vao tong neu co dong trong ky (la so that trong ky) nen khong sai tong.

## Thu tu vong sua (2-4 vong nho)

V1 (M4, dem_serial_service.py, KHONG prompt): giai_may chi chon may RUNNING (hoac hoi lai khi tram co >1 may RUNNING); chay/dem loc theo may cua nut + DISTINCT tren tap may + chi tiet tung may; PROCESS tra tong process + chi tiet; LINE aggregate dem ca line hoac hoi lai. Khoa cau moi (S2 them luc gop, GS E946).

V2 (M3 ticket_adapter.py + tool_selector.py; + mes_api_adapter.py/oee_service.py phan scope may): ticket mang node_code cho nut PROCESS/LINE (scan_count/loi/san_luong/oee nhan duoc thay vi hoi lai/bo loc); stash + loc scope may cho san_luong (can cot equipment o production rows — neu khong co thi hoi S2) va OEE (bo dieu kien chi giu scope tram o execute:1669). Can DUYET PROMPT neu doi schema/ontology (them node_code process/line, args moi); khong doi prompt thi khong can.

V3 (S2 phan chu: scan_count_service.py, dw_reader.py, mes_api_adapter.py loi): quyet DELETED/RUNNING cho scan_count (ii); chi tiet tung may cho loi (fact_defect thieu equipment -> can nguon moi hoac chap nhan chi tiet tram); dong nhat loc RUNNING. Khoa cau moi S2 them luc gop.

V4 (tuy chon, lon): chi tiet tung may cho san_luong (production rows thieu cot may) — co the can doi API/nguon, tach rieng neu V2 khong giai quyet duoc.

## CAN-S2

1) scan_count (ii): serial lich su cua may DELETED co vao tong khong? 2) loi may-named: chap nhan tong tram hay hoi lai/loc theo may? 3) Phan chu file V2/V3 (scan_count, oee, mes_api, dw_reader). 4) Khoa cau moi dem_serial tram/process/line, scan_count process/line (GS E946). 5) dung_may duong DW khi scope None (process/line-named): chua do — can vong sau do that.

Chua do: dung_may DW scope None; san_luong rows that co workstation khong (chi doc code + note); KG that FAC01/DJVN1 (chi doc S2 quet: 33+40 nut single co >=2 may) — probe tren KG gia.
