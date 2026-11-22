# BAO-KHOANH-E993-M2 — khoanh: group_by 'month' den dem_serial_service the nao (M2, vong 1)
Goc: dee950dc63c2 (commit 3731800, 1 commit). KHOANH chi doc + probe, 0$, khong sua file san pham, khong doi prompt. 3 phieu that: `docs/phien/PHIEU-THAT-E977B.json` (vi/en/ko, cung cau "so serial may airleak test 1 thang 10 so voi thang 9"). Moi truong probe: may 113, bay_gio 2026-11-22 10:02/10:06 +07:00, hom_nay 2026-11-22. `groq_keys.py` thieu trong snapshot -> stub tam chi trong /tmp, ngoai patch, khong commit.

## (A) Replay 0 LLM qua `tool_selector.select(q, {'factory_code':'TMS'}, locale)`, fake `groq_keys.chat_async` tra phieu cua row, `has_keys -> True`, `ENABLED=True`, moi row dung 1 llm_call
- vi: KHOP BYTE toan bo: kind/tool/entity/args (equipment "AIRLEAK TEST 1", from 2026-10-01, to 2026-10-31)/missing null/phep_tinh chenh_ky/time_result; khung.chua_hieu [{thang 9, ky}].
- en/ko: CHI LECH args.group_by — replay ["line"], file ["month"]; moi truong khac khop het (factory TMS, from 2026-09-01, to 2026-10-31, phep_tinh chenh_ky, time_result khoang).
- Chay lai voi PROMPT_BUILD=spec: ket qua giong het -> lech do code, khong do replay/env. Chuoi roi (da chay truy vet, probe B): (1) `to_legacy_obj`/`_build_args` (ticket_adapter.py:1597-1623) chi lay group_by tu ticket.chia_theo — ca 3 row [] — va khong doc group_by o bat cu truong nao khac (ticket khong co khung.args; probe C: legacy args en/ko = {}, khung.args = None; khong noi nao doc khung.args); (2) `_validate` (tool_selector.py:1840-1850) khong co group_by; (3) `_rule_tool_params` -> `reconcile_with_text` (tool_selector.py:3125-3138) thay group_by rong -> `default_dimensions` rule (5) "line in allowed -> [line]" (tool_selector.py:161-162, H64) dien ["line"]. Khung kiem tra replay en/ko co args = {} trong khi file plan.khung.args = {group_by:[month]} -> plan file KHONG tai hien duoc tu ticket tren cay nay. Xem CAN-S2 (1).
## (C) Bang 3 row (plan chay (B) la plan FILE; them dong replay en de doi chieu)
| row | phieu (thoi_gian, phep_tinh) | plan replay | khop DO? | MES (luot + tham so) | cua so dem (loc) tung luot | Sun tra (nguyen van, cat 300 ky tu) | loai | dung/sai |
| vi | ngay_ten "thang 10"; chenh_ky; chua_hieu [{thang 9, ky}] | args TMS/equipment/2026-10-01..31, khong group_by | KHOP BYTE | 1 luot: from 2026-09-30, to 2026-11-01, factoryPks FAC01-6, processPks FAC01-77, displayType actual, /production-result/details/search | 06:00 01/10/2026 -> 06:00 01/11/2026 (ngay SX 06:00-06:00, H59); DISTINCT toan cua so: S1,S3,S4 = 3, so_luot 4 (S4 x2); S5 (05:30 01/10) ngoai cua so | Co **3** serial len he thong tren may **CAS01-110 (Air Leak Test) (TMS-029-0001)**, tu 06:00 den 06:00 ngay 01/10/2026-31/10/2026 (khong tinh dung 06:00). Khoang da dung: tu 06:00 01/10/2026 den 06:00 01/11/2026. Cach dem: so nhan serial khac nhau (1 luot quet trung nhan chi tinh mot lan) [het] | 1 so gop (thang 10) | SAI im lang: mat thang 9 o phieu (chi giu thang 10), chenh_ky 1 ky khong so duoc — loi o phieu/prompt, BACKLOG E979-A/E986-P, xem (D4) |
| en | khoang September -> October; chenh_ky; chua_hieu [] | args TMS/2026-09-01..10-31/group_by ["line"] | LECH group_by ([line] vs [month]) | 1 luot: from 2026-08-31, to 2026-11-01, con lai nhu vi | 06:00 01/09/2026 -> 06:00 01/11/2026; DISTINCT toan cua so: S1 (quet 2 thang chi tinh 1),S2,S3,S4,S5 = 5, so_luot 7 (S1 x2, S4 x2) | There are **5** serials registered on machine **CAS01-110 (Air Leak Test) (TMS-029-0001)**, 06:00 to 06:00 on 01/09/2026-31/10/2026 (excluding exactly 06:00). Window used: from 06:00 01/09/2026 to 06:00 01/11/2026. Counting: distinct serial labels (2 repeated scans of the same label counted once) [het] | 1 so gop (ca 2 thang) | SAI: "so voi" phai 2 so rieng (H61/H66, kem/kho-du-lieu-MES.md:146,150); DISTINCT dung theo M5 (kem:171) nhung gop 2 thang thanh 1 so nen S1 lap thang khong lo duoc |
| ko | khoang 9wol -> 10wol; chenh_ky; chua_hieu [] | nhu en (["line"]) | LECH group_by ([line] vs [month]) | 0 luot MES | chua toi MES: giai may that bai (xem (B)) | [HoiLai] "지금 MES TMS에 연결할 수 없습니다. production 공장(TMS/DJVN)이라면 공장 서버로 가는 연결 채널이 꺼져 있을 수 있습니다 — 확인해 주시거나 FAC01_CLOUD/DJVN1_CLOUD로 다시 시도해 주세요. "에어리크 테스트 1"라는 스테이션/설비를 TMS에서 찾지 못했습니다. 선택할 수 있는 실제 스테이션은 다음과 같습니다: • CAS01-110 (Air Leak Test) — 1: TMS-029-0001 • CAS01-110 (Air leak test 2) — 1: TMS-030-0001" [cat 300] | hoi lai (loi) | CHUA CHUNG MINH: loi giai may chi xay ra khi KG offline; voi KG online, ko duoc ky vong nhu en — can S2 tier-1, xem CAN-S2 (2) |
| en-replay (doi chieu) | nhu en | group_by ["line"] (replay) | — | 1 luot, tham so giong en-file | giong en-file | giong en-file, them dong "• Unknown line: 5 serials" (rows co them line "" vi du lieu GIA khong co lineCode) | 1 so gop + 1 dong line rong | SAI nhu en; dong line rong la tac dung phu cua du lieu GIA, khong phai hanh vi that |
## (B) Duong that cua plan: gates + MES GIA (du lieu tu viet, xem script)
- Gates (chay that, probe E, env BACKEND=groq): `_needs_period_question` = False (ca 3 plan co from+to, app.py:1578-1617); `hai_ky_applies` = None (khong plan nao co plan["hai_ky"] 2 range, app.py:1655-1684) -> nhan dem_serial (app.py:6103-6406) chay 1 lan `_dss.chay({filters, args, text, locale, khung})` (app.py:6332-6334). `khung_tu_phieu` (dem_serial_service.py:1880-1881): vi (2026-10-01, 2026-10-31, '06:00', '06:00'); en/ko (2026-09-01, 2026-10-31, '06:00', '06:00') -> cua so nhieu ngay E977.
- MES GIA (kieu Env test_b66_dem_serial.py: DM TMS-029-0001 Air Leak Test process 77, TMS-030-0001 test 2 process 78; loc processPks + actualDate; token tok-gia): S1 quet 15/09 + 10/10 (lap qua 2 thang); S2 chi Sep; S3 Oct; S4 Oct x2; S5 productionTime 2026-09-30T22:30Z (= 05:30 VN 01/10, ngay SX 30/09 theo H59) actual 2026-10-01; SX tren AIRLEAK2 (khac may, khong dem).
- ko: 0 luot MES. `giai_may` thu KG resolver truoc (dem_serial_service.py:1620-1638) — KG offline nen roi ve catalogue `tim_may` (1643), cum tieng Han khong khop ten may tieng Anh -> `_station_decision` = none, `_fb.available` = False -> `_MesUnreachableHoiLai` (1728). Day la gioi han probe (KG offline, khong co DW): ten tram tieng Han chi giai duoc qua KG (kg_station_resolver giu tieng Han khi chuan hoa). Khong ket luan ko that bai tren production.
## (D) Tra loi
### (D1) group_by 'month' den dem_serial_service the nao
Tren cay nay, 'month' KHONG bao gio den duoc dem_serial_service: ticket.chia_theo = [] o ca 3 row; `to_legacy_obj`/`_build_args` (ticket_adapter.py:1533,1597-1623) chi doc chia_theo, khong doc bat cu group_by nao khac; `_validate` (tool_selector.py:1840-1850) khong nhan group_by nao; `reconcile_with_text` dien ["line"] (tool_selector.py:3134-3136 -> default_dimensions:136-163). Plan file ghi group_by ["month"] khong tai hien duoc tu ticket tren cay nay (CAN-S2 (1)). Neu gia su plan mang group_by ["month"] den duoc chay (nhu plan file): app.py:6332-6334 truyen args nguyen ven vao `_dss.chay`; `chay` (dem_serial_service.py:1818) lay `_gb = args.group_by else plan.group_by` (:1971-1973); 'month' khong khop nhanh "line" (:1976-1981) cung khong khop nhanh "ngay"/"date"/"day"/"ngay_sx" (:1987-1989) -> BO QUA IM LANG, khong loi, khong tach: 1 luot MES, 1 dong tong + 1 so (:2038-2042). `tools.yaml` dem_serial:175-183 chi khai group_by: [line] — 'month' khong nam trong schema cua tool, du `month` thuoc _known_dims (co o tool khac, vd san_luong:40) nen `_validate` se giu neu no den duoc.
### (D2) File:dong dau tien bo 'month' khi ra 1 so gop
`Backend/app/planner/ticket_adapter.py:1597-1623` — `_build_args`, nhanh chia_theo -> args["group_by"]: day la noi DUY NHAT group_by tu ticket vao legacy args, va no chi doc ticket.chia_theo ([]) nen 'month' (chi ton tai trong plan file, khong co trong ticket) khong bao gio vao args. Buoc tiep theo che lap: `Backend/app/planner/tool_selector.py:161-162` (`default_dimensions` rule 5) dien ["line"] thay cho group_by rong. Khong co buoc nao "xoa" month — no chua tung ton tai trong args tren duong nay.
### (D3) Huong sua (de xuat, KHONG viet code)
(i) dem_serial ho tro group_by month — moi thang 1 cua so ngay SX, DISTINCT trong tung thang (doc truong phieu/plan, khong doc cau): file `Backend/app/adapters/dem_serial_service.py` (lan M2), nhanh group_by o :1965-1989 them nhanh "month" ben canh "line"/:1976 va "ngay_sx"/:1987; cat khoang [from,to] thanh tung thang lich, moi thang dem bang `_dem_cua_so` (:1956-1957, DISTINCT toan cua so nho) nhu `_dem_theo_ngay_sx` (:1174, 1 dong/1 ngay SX) lam theo ngay; dong tong giu DISTINCT toan khoang (M5). Test toi thieu: mo rong kieu Env test_b66_dem_serial.py — serial lap qua 2 thang dem o ca 2 thang rieng nhung tong chi 1; serial o bien 05:30/06:00 roi dung thang SX (H59); khoang 1 thang van 1 dong tong nhu cu. Rui ro: E977 (1 ky nhieu ngay) — tach thang khong duoc doi dong tong/so_luot hien tai; E977B (hai_ky) — `hai_ky_single_plan` (app.py:1734-1743) bo group_by trung don vi ky, nen plan 1 thang cua hai_ky phai giu nguyen khong tach; va can `tools.yaml` dem_serial them month vao group_by + `ticket_adapter`/`_validate` cho month di qua (lan M3/M4 tuy cho sua).
(ii) Hoi lai khi group_by khong ho tro: file `Backend/app/planner/tool_selector.py` (lan M4) + khung tra loi hoi lai (lan cua khung_tra_loi, can xac dinh chu so huu): `_validate`/`reconcile_with_text` phat hien group_by ngoai schema cua tool (vd month voi dem_serial) thi tra ve hoi lai thay vi dien ["line"] im lang, kem goi y cac chieu ho tro ([line], ngay SX). Test toi thieu: ticket khoang 2 thang group_by month -> hoi lai, 0 luot MES; ticket group_by line/ngay van chay binh thuong. Rui ro: E977 — cau 1 ky nhieu ngay khong co group_by phai khong bi hoi lai oan; E977B — hai_ky phai duoc xu ly truoc khi hoi lai (hai_ky_single_plan da bo group_by thi khong hoi); va hoi lai them 1 luot co the lam mat tinh "so voi" neu nguoi dung khong tra loi ro thang nao.
### (D4) vi mat thang 9 — chi ghi trang thai
Phieu vi: thoi_gian kieu ngay_ten chi "thang 10", chua_hieu [{thang 9, ky}]; plan 1 ky thang 10, khong hai_ky. Replay KHOP BYTE nen mat thang 9 xay ra o phieu (LLM/prompt), khong phai o duong chay xuong. Trang thai: BACKLOG E979-A/E986-P. Khong de xuat code o day.
## Script replay (A) — nguyen van, chay lai duoc (cd Backend && python3 /tmp/probe_e993a.py)
```python
# -*- coding: utf-8 -*-
"""KHOAN-E993 (A): replay 0 LLM 3 phieu THAT E977B qua select().
Chay: cd Backend && python3 /tmp/probe_e993a.py. Xoa sau khi ghi bao cao."""
import asyncio, io, json, os, sys
sys.path.insert(0, os.path.abspath("."))
sys.path.insert(0, os.path.abspath("tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from _groq_keys_fallback import install_if_missing
print("groq stub (in-memory):", install_if_missing())
import app.ai.groq_keys as gk
from app.planner import tool_selector as ts
ts.ENABLED = True  # nhu test_b66_dem_serial.py:407 (mac dinh TOOL_SCHEMA_ENABLED=false)
from app.dw import gio_vn
ROWS = json.load(open("../docs/phien/PHIEU-THAT-E977B.json", encoding="utf-8"))
CALLS = {"n": 0}
CUR = {"ticket": None}
async def fake_chat(payload=None, timeout=60, *a, **k):
    CALLS["n"] += 1
    return {"choices": [{"message": {"content": json.dumps(CUR["ticket"], ensure_ascii=False)}, "finish_reason": "stop"}]}
gk.has_keys = lambda: True
gk.chat_async = fake_chat
async def main():
    print("bay_gio:", gio_vn.bay_gio(), "hom_nay:", gio_vn.hom_nay())
    for r in ROWS:
        CUR["ticket"] = r["ticket"]
        CALLS["n"] = 0
        plan = await ts.select(r["question"], {"factory_code": "TMS"}, r["locale"])
        print("=== A", r["locale"], "llm_calls=", CALLS["n"])
        if plan is None:
            print("plan None, failure:", ts._select_failure.get()); continue
        exp = r["plan"]
        for k in ["kind", "tool", "entity", "args", "missing", "phep_tinh", "time_result"]:
            print(k, "match=" , plan.get(k) == exp.get(k), "got=", json.dumps(plan.get(k), ensure_ascii=False), "exp=", json.dumps(exp.get(k), ensure_ascii=False))
        print("khung.doi_tuong=", json.dumps((plan.get("khung") or {}).get("doi_tuong"), ensure_ascii=False))
        print("khung.thoi_gian=", json.dumps((plan.get("khung") or {}).get("thoi_gian"), ensure_ascii=False))
        print("khung.chua_hieu=", json.dumps((plan.get("khung") or {}).get("chua_hieu"), ensure_ascii=False))
asyncio.run(main())
```
## Script chay (B) — nguyen van (cd Backend && python3 /tmp/probe_e993d.py). Luu y: import app.app trong script nay FAIL (thieu env BACKEND) nen gates in "?"; gates chay that o probe E rieng (xem lenh repro).
```python
# -*- coding: utf-8 -*-
"""KHOAN-E993 (B): plan file + plan replay (group_by line) qua dem_serial_service.chay, MES GIA.
Chay: cd Backend && python3 /tmp/probe_e993d.py"""
import asyncio, contextlib, copy, io, json, os, sys
sys.path.insert(0, os.path.abspath("."))
sys.path.insert(0, os.path.abspath("tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.adapters import dem_serial_service as D
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service
from app.dw import gio_vn
from app.planner import thuc_the
ROWS = json.load(open("../docs/phien/PHIEU-THAT-E977B.json", encoding="utf-8"))
try:
    from app.app import _needs_period_question as NPQ, hai_ky_applies as HK
    print("app.app import OK")
except Exception as e:
    print("app.app import FAIL:", type(e).__name__, e); NPQ = HK = None
def row(utc, qty=1, serial=None, proc="AIRLEAK1", actual="2026-09-15"):
    d = {"factoryCode": "FAC01", "process": proc, "serialQty": qty, "productionTime": utc, "actualDate": actual}
    if serial is not None: d["serialNo"] = serial
    return d
DATA = [row("2026-09-15T03:00:00Z", serial="S1", actual="2026-09-15"), row("2026-10-10T03:00:00Z", serial="S1", actual="2026-10-10"), row("2026-09-20T03:00:00Z", serial="S2", actual="2026-09-20"), row("2026-10-05T03:00:00Z", serial="S3", actual="2026-10-05"), row("2026-10-05T03:10:00Z", serial="S4", actual="2026-10-05"), row("2026-10-05T03:20:00Z", serial="S4", actual="2026-10-05"), row("2026-09-30T22:30:00Z", serial="S5", actual="2026-10-01"), row("2026-10-05T03:00:00Z", serial="SX", proc="AIRLEAK2", actual="2026-10-05")]
DM = [{"equipment_code": "TMS-029-0001", "equipment_name": "CAS01-110 (Air Leak Test)", "equipment_class_name": "Air Leak Tester", "line_id": 1, "state": "RUNNING"}, {"equipment_code": "TMS-030-0001", "equipment_name": "CAS01-110 (Air leak test 2)", "equipment_class_name": "Air Leak Tester", "line_id": 1, "state": "RUNNING"}]
CD = {"TMS-029-0001": {"process_id": 77, "so_may": 1}, "TMS-030-0001": {"process_id": 78, "so_may": 1}}
PK = {"FAC01-77": "AIRLEAK1", "FAC01-78": "AIRLEAK2"}
CALLS = []
async def fetch(factory, path, params, token=None):
    CALLS.append((factory, path, dict(params), token))
    proc = PK.get(params.get("processPks"))
    out = _Rows(x for x in DATA if (proc is None or x["process"] == proc) and params["from"] <= x["actualDate"] <= params["to"])
    out.truncated = 0
    return out
async def cong_doan(fac, ma): return CD.get(ma)
async def nap(fac): return [dict(x, factory="FAC01") for x in DM]
async def co_quyen(fac, args=None): return []
async def main():
    print("bay_gio:", gio_vn.bay_gio(), "hom_nay:", gio_vn.hom_nay())
    svc = get_oee_service()
    sv = (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen)
    svc._fetch_all, D._cong_doan = fetch, cong_doan
    thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = nap, co_quyen
    try:
        from app.adapters import auth_plan as _ap
        khai = _ap.nguoi_hoi({"mes_token": "tok-gia"}) if hasattr(_ap, "authorization") else contextlib.nullcontext()
    except Exception as e:
        print("auth khai FAIL:", type(e).__name__, e); khai = contextlib.nullcontext()
    cases = []
    for r in ROWS:
        cases.append((r["locale"] + "-file", r, copy.deepcopy(r["plan"])))
        if r["locale"] in ("en", "ko"):
            p2 = copy.deepcopy(r["plan"]); p2["args"]["group_by"] = ["line"]
            cases.append((r["locale"] + "-replay", r, p2))
    try:
        with khai:
            for name, r, plan in cases:
                print("=== B", name, "needs_period:", (NPQ(plan, {}, text=r["question"]) if NPQ else "?"), "hai_ky:", (HK(plan) if HK else "?"))
                try:
                    print("khung_tu_phieu:", D.khung_tu_phieu(plan.get("khung")))
                except Exception as e:
                    print("khung_tu_phieu EXC:", type(e).__name__, getattr(e, "missing", None) or e)
                CALLS.clear()
                cp = {"filters": {"factoryCode": "TMS"}, "args": plan.get("args") or {}, "text": r["question"], "locale": r["locale"]}
                if isinstance(plan.get("khung"), dict): cp["khung"] = plan["khung"]
                try:
                    kq = await D.chay(cp)
                    print("mes_calls:", len(CALLS), json.dumps(CALLS, ensure_ascii=False, default=str))
                    print("rows:", json.dumps(kq.get("rows"), ensure_ascii=False))
                    print("chat_text:", repr(kq.get("chat_text")))
                except D._CauCoDinh as e:
                    print("mes_calls:", len(CALLS), json.dumps(CALLS, ensure_ascii=False, default=str))
                    print("CAU_CO_DINH:", type(e).__name__, repr(e.text(r["locale"])))
                except Exception as e:
                    print("mes_calls:", len(CALLS), "EXC:", type(e).__name__, e)
    finally:
        (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen) = sv
asyncio.run(main())
```
## CAN-S2
1. Plan file en/ko mang group_by ["month"] (plan.args va plan.khung.args) duoc sinh o buoc/cay nao? Tren goc dee950dc63c2, ticket.chia_theo = [] va khong buoc nao cua select() doc duoc 'month' tu ticket; can S2 cho biet DO chay o cay/buoc nao (co phai plan duoc lap bang tay tu ticket.khung, hay ticket DO co chia_theo=["month"] khac file hien tai).
2. Chay tier-1 (KG online, MES that) 3 row: xac nhan en tra 1 so gop 5 (hay 2 so thang); ko giai duoc cum tieng Han qua KG va tra gi; vi chi tra thang 10. Day la ket qua chua co o probe KG-offline nay.
3. Chon huong (D3)(i) ho tro month o dem_serial hay (ii) hoi lai — va chu so huu khung tra loi hoi lai cho (ii); GS duyet truoc khi vong sau viet code.

## Bang chung / lenh repro (goc dee950dc63c2, khong doi file san pham)
- (A) `cd Backend && python3 /tmp/probe_e993a.py` (log /tmp/probe_e993a.log, rc=0; chay lai PROMPT_BUILD=spec -> giong het, log /tmp/probe_e993a_spec.log); truy vet /tmp/probe_e993b.py + /tmp/probe_e993c.py (to_legacy_obj truc tiep: legacy args en/ko = {}).
- (B) `cd Backend && python3 /tmp/probe_e993d.py` (log /tmp/probe_e993d.log, rc=0); gates `python3 /tmp/probe_e993e.py` voi env BACKEND=groq API_KEYS=khoa-thu-e993 REDIS_ENABLED=false TOOL_SCHEMA_ENABLED=true DATABASE_ENABLED=false DW_READ_ENABLED=false RATE_LIMIT=100 ALLOW_ORIGINS=http://localhost PORT=8000 (log /tmp/probe_e993e.log, rc=0: needs_period False, hai_ky None ca 5 bien the plan).
- Cac file probe .py chi o /tmp, da xoa sau khi chep script vao bao cao nay (log van giu o /tmp/probe_e993*.log); stub groq chi in-memory, khong tao file.
- Luat: H61/H66 kem/kho-du-lieu-MES.md:146,150; H59 kem:143 (ngay SX 06:00-06:00); M5 kem:171 (dem DISTINCT serial). Nguon commit theo GS E846: git log chi 1 commit 3731800 goc dee950dc63c2.