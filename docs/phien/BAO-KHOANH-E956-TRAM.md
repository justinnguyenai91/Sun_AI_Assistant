# BAO-KHOANH-E956-TRAM — khoanh 6 cong cu tram (CHI DOC)

Goc V1: b2e19a98a15e; goc V2: c17482a1b050 (co E937 + E942-A1 V1-V4 + E941). Ngay 21/11/2026. Chi doc, khong sua code.

V1: KG/MES gia ten bia (Tram A: 2 RUNNING + 1 DELETED), 0 LLM, 0 MES that; probe V1 o /tmp. dem() 5 rows -> so_serial=4, so_luot=5; scan_count (ii) nhan ca id DELETED; resolve_for_plan=None cho nut cong_doan/line.

V2: probe Backend/tests/probe_e956_v2.py (`cd Backend && python3 tests/probe_e956_v2.py`), dung lai harness E942 (KG: L1/P1/STAMP 07 EQ-1/EQ-2/OTHER; MES/DW gia), 0 LLM, 0 MES that; E942 DAT 0/106 sau probe.

## Bang: cong cu | nut | hanh vi | file:ham:dong | loai | vong sua

| Cong cu | Nut | Hanh vi hien tai | Vi tri | Loai | Vong |
|---|---|---|---|---|---|
| dem_serial | TRAM nhieu may | DA SUA E937 | dem_serial_service:giai_may:1527-1532; chay:1803-1807; dem:1065-1087 | da sua | - |
| dem_serial | PROCESS nhieu may | requires_one coi cong_doan nhu may; ma=_eq[0]; so = toan process, khong chi tiet may | tool_selector:781; giai_may:1527-1532 | B | V1 M4 |
| dem_serial | LINE nhieu may | Mac dinh hoi lai (B); group_by line thi qua, ma=_eq[0], so = 1 process gan cho ca line | tool_selector:781; giai_may:1527-1532 | A(dk)/B | V1 M4+M3 |
| dem_serial | tram 1 may | Dung khi process chi chua tram do; neu chung nhieu tram thi dem ca process | nhu tren | DUNG* | - |
| scan_count | TRAM nhieu may | (i)+(ii) DISTINCT, tong dem 1 lan, chi tiet tung nut khi grouped; (ii) truyen ca id DELETED | scan_count_service:chay:495-518; count_scans:119-153 | DUNG* | - |
| scan_count | PROCESS nhieu may | _frame_node bo qua loai process -> hoi lai; chi node_code moi dem | scan_count_service:379-400, 434-440 | B | V2 M3 |
| scan_count | LINE nhieu may | Nhu PROCESS | nhu tren | B | V2 M3 |
| scan_count | tram 1 may | Dung (tap 1 may) | nhu TRAM | DUNG* | - |
| san_luong | TRAM nhieu may | Loc theo TEN tram khi rows co workstation; khong co -> ghi note + tra so line | mes_api_adapter:561-568, 889-897 | B | V2 |
| san_luong | PROCESS nhieu may | Scope None -> khong loc tram; thieu chi tiet may | station_scope:resolve_for_plan; mes_api_adapter:561-568 | B | V2 |
| san_luong | LINE nhieu may | Nhu PROCESS (linePks) | nhu tren | B | V2 |
| san_luong | tram 1 may | Goi ten may -> scope may KHONG stash -> so ca line gan cho 1 may, im lang | mes_api_adapter:567-568 | A THAT (V2-1: 130) | V2 |
| oee | TRAM nhieu may | Loc scans theo tram, loss theo equipment; aggregate chi cong planned time may RUNNING khong loss (V4) | oee_service:527-552, 1599-1606 | DUNG* | - |
| oee | PROCESS nhieu may | Scope None -> so line kem ghi chu; thieu chi tiet | oee_service:527-552, 1648-1670 | B | V2 |
| oee | LINE nhieu may | Nhu PROCESS | nhu tren | B | V2 |
| oee | tram 1 may | Goi ten may -> scope may bi bo (execute:1669-1670) -> OEE ca line gan cho 1 may, im lang | oee_service:1669-1670 | A THAT (V2-2) | V2 |
| dung_may | TRAM nhieu may | mc_loss loc theo equipment (DELETED khong dong = 0), line_loss theo process | oee_service:449-470; dw:1047-1054 | DUNG | - |
| dung_may | PROCESS nhieu may | execute() tra bang ca line (V2-4), khong hoi lai | oee_service:218-266, 1698-1761 | B THAT | V2 M3 |
| dung_may | LINE nhieu may | Nhu PROCESS (V2-4: bang ca line, tong 240) | oee_service:218-266, 1698-1761 | B THAT | V2 M3 |
| dung_may | tram 1 may | loss_machine giu scope may -> loc dung theo equipment | oee_service:1661-1670 | DUNG | - |
| loi | TRAM nhieu may | Tong tram dung (DW theo workstation_code); khong chi tiet tung may (fact_defect khong co equipment) | dw_reader:765-787; mes_api_adapter:875-883 | B | V3 |
| loi | PROCESS nhieu may | Scope None -> thieu chi tiet | station_scope; mes_api_adapter:544-554 | B | V2 |
| loi | LINE nhieu may | Nhu PROCESS | nhu tren | B | V2 |
| loi | tram 1 may | Goi ten may -> dua len tram cha -> tong tram gan cho 1 may, im lang | dw_reader:765-787 | A THAT (V2-3: 12) | V2/V3 |

## V2 do that

| O | Cau/phieu gia | So tra ra | So dung (:171/:178) | Ghi chu | Loai THAT | File:dong |
|---|---|---|---|---|---|---|
| V2-1 | san_luong, may EQ-1 | 130 ca line (tram 30 + OTHER 100) | so cua EQ-1 | khong | A THAT | mes_api_adapter:561-568 |
| V2-2 | oee view oee, may EQ-1 | actual 130, defect 7, OA 50.0, OP 54.17, OQ 94.62, OEE 25.62 (tram: 30/2, OA 75.0) | OEE cua EQ-1 | khong | A THAT | oee_service:1668-1669 |
| V2-3 | loi, may EQ-1 | 12 tram WS-STAMP-07 (tay chia EQ-1 2 + EQ-2 10) | loi EQ-1 (=2) | khong: recs chi co workstationCode; ktl khong co cau neu tram; label (None, None) | A THAT | dw_reader:765-787 |
| V2-4 | dung_may loss_machine DW gia, nut cong_doan P1 / line L1 | bang ca line EQ-2 180 + EQ-1 60 = 240, khong hoi lai | dung cua cong_doan/line | khong (notes rong); scope=None nhung loss_scope=machine (view quyet dinh truoc) | B THAT | oee_service:1698-1761 |

V2-4 sua V1: execute() khong goi _loss_scope_from_plan (chi test E312 dung no); ticket loss_machine luon loss_scope=machine. Doi chieu may EQ-1: loc dung, chi EQ-1 60. V2-3: cau tra loi that la recs + notes (khong LLM); mes_loi_kho chi neu ngay + ma nha may.


Ghi chu. A = sai so im lang (4 o THAT V2: dem_serial LINE khi group_by, san_luong/oee/loi may-named; dem_serial TRAM da sua E937). B = hoi lai / thieu chi tiet. DUNG* = dung voi dieu kien o cot hanh vi. May DELETED: equipment_of/equipment_codes khong loc state; chi _running_equipment_codes loc RUNNING, chi oee dung no. scan_count (ii) truyen ca id DELETED. Loi/dung: DELETED chi vao tong neu co dong trong ky (so that).

## Thu tu vong sua

V1 (M4, dem_serial_service.py, KHONG prompt): giai_may chi chon may RUNNING; chay/dem loc theo may cua nut + DISTINCT + chi tiet tung may. Khoa cau moi (S2 them, GS E946).

V2 (M3 ticket_adapter.py + tool_selector.py; + mes_api_adapter.py/oee_service.py phan scope may): ticket mang node_code cho nut PROCESS/LINE; stash + loc scope may cho san_luong (can cot equipment — neu khong co thi hoi S2) va OEE (bo dieu kien chi giu scope tram o execute:1669). Can DUYET PROMPT neu doi schema/ontology.

V3 (scan_count_service.py, dw_reader.py, mes_api_adapter.py loi): quyet DELETED/RUNNING cho scan_count (ii); chi tiet tung may cho loi; dong nhat loc RUNNING. Khoa cau moi S2 them.

V4 (tuy chon): chi tiet tung may cho san_luong — co the can doi API/nguon.

## CAN-S2

1) scan_count (ii): serial lich su cua may DELETED co vao tong khong? 2) loi may-named: chap nhan tong tram hay hoi lai/loc theo may? 3) Phan chu file V2/V3 (scan_count, oee, mes_api, dw_reader). 4) Khoa cau moi dem_serial tram/process/line, scan_count process/line (GS E946). 5) dung_may DW scope None: DA DO V2-4 (khong hoi lai, bang ca line 240, B). 6) V2: san_luong/oee/loi goi ten may — chap nhan so tram/line kem ghi chu, hoi lai, hay loc theo may? (production rows / scans / fact_defect deu khong co cot may.) 7) dung_may process/line: chap nhan bang ca line hay hoi lai o tang ticket?

Chua do: KG that FAC01/DJVN1 (chi doc S2 quet: 33+40 nut single co >=2 may) — probe tren KG gia.
