# BAO-KHOANH-E980-M4 (V2) — replay qua duong prod, phieu that

V2, 2026-11-22, goc be6410fb5a3a. 0 LLM / 0 MES / 0 DO. V1 KHONG DAT (S2 cham +
GS E981): probe V1 dung `select(..., luot=...)` — duong tat, khong phai duong prod
(app.py:4300/6257 goi `select(q, ctx, locale)` khong luot); phieu tu viet cua V1 bo.
V2 replay 0 LLM qua duong prod, chi thay cuoc goi LLM trong `goi_tool_select` bang
ham tra phieu that. Bang duoi: plan DO = truong `plan` trong phieu that; hoi_ky_app
= `_needs_period_question` (app.py:1531); dung/sai = Sun lam dung hay sai so voi y cau
(hoi lai khi khong giai duoc = dung; chay voi ky sai im lang = sai).

## (A) Bang 8 phieu that (replay ngay 2026-11-22, trung ngay DO)

| phieu | thoi_gian (ticket) | plan DO | plan replay | khop? | hoi_ky_app | dung/sai |
|---|---|---|---|---|---|---|
| E980-0 vi "san luong TMS tuan 2 thang 10" | ky_lich tuan, thang "thang 10", so "" | from/to None; tr {hoi_lai khong_ro, nguyen_van} | giong het DO | KHOP | True | DUNG (hoi lai) |
| E980-1 vi "tuan cuoi thang 10" | ky_lich tuan, thang "thang 10", so "" | from/to None; tr {hoi_lai khong_ro} | giong het DO | KHOP | True | DUNG (hoi lai) |
| E980-2 vi "tuan dau thang nay" | ky_lich tuan, vi_tri nay, thang "" | from 2026-11-16 to 2026-11-22; tr {ky_lich, khung} | giong het DO | KHOP | False | SAI (im lang: "dau thang" -> tuan nay) |
| E980-3 en "second week of October" | ky_lich tuan, thang "October", so "" | from/to None; tr {hoi_lai khong_ro} | giong het DO | KHOP | True | DUNG (hoi lai) |
| E980-4 ko "10월 둘째 주" | ngay_ten, thang "10월" | from 2026-10-01 to 2026-10-31; tr {ngay_ten, khung} | giong het DO | KHOP | False | SAI (im lang: ca thang 10 thay vi tuan 2) |
| E980-5 vi dem_serial "may airleak test 1 tuan 2 thang 10..." | ky_lich tuan, thang "", nha_may "" | args {factory TMS, equipment "AIRLEAK TEST 1"}, KHONG time_result, missing None | giong het DO | KHOP | True | DUNG nho cong app; plan tu no khong dau ky — Hang A con lai duy nhat |
| E984-0 en "this morning vs this afternoon" | trong_ngay, vi_tri nay, khong hai_ky | from=to 2026-11-22; time_window {dau_ca, bay_gio}; tr {mac_dinh, gio_tu 06:00, gio_den 07:44} | giong het DO tru gio_den 08:14 (gio chay, xem duoi) | KHOP* | False | SAI (im lang: 1 ky thay vi so sanh 2 buoi) |
| E984-1 ko "오늘 오전 대비 오후" | trong_ngay, vi_tri nay | from/to None; tr {hoi_lai khong_ro, phep_tinh chenh_lech} | giong het DO | KHOP | True | DUNG (hoi lai) |

Ket luan A: **7/8 khop byte tren ca 6 truong so sanh** (kind/tool/entity/args/
time_result/missing). E984-0 khop 5/6 truong, chi lech `time_result.gio_den`:
DO 07:44, replay 08:11 (lan 1) / 08:14 (lan 2) / 08:16 (doi chung stage3) — vi
gio_den la gio chay "bay_gio" (`kieu_thoi_gian.py:1861` `bg.strftime("%H:%M")`), khong
phai ky quyet dinh. Lan 1 lech them args.factory TMS vs DO FAC01: do env replay
`MES_FACTORY_BASE_URLS` key TMS (ke thua script V1); `scope_filters.factory_from_llm`
(:100) giu nguyen gia tri neu no la ma da cau hinh, nen key TMS giu 'TMS'; doi env
sang key FAC01 (nhu DO; ctx select van `{'factory_code':'TMS'}` nhu de) thi khop het.
## (B) Vi sao duong luot hoi lai ma duong prod ra ky — diem khac duy nhat

Prod: `select` (khong luot) -> `goi_tool_select` :4537 -> `groq_keys.chat_async`
:3511 (diem thay phieu that) -> `to_legacy_obj` :3533 -> `kiem_khung` :3546 ->
`_khung_luot.set(kh)` :3550 -> `_validate` :4563 -> `reconcile_with_text` :4754.
Luot: `select(luot)` bo qua `goi_tool_select` (:4532-4533) va KHONG set `_khung_luot`
(chi reset khi KHONG co luot, :4529); script V1 con set None truoc moi goi.
`reconcile_with_text` doc ky CHI tu `thoi_gian_luot()` / `khung_luot()` (:2763-2769);
comment :2745: plan["khung"] chi gan SAU reconcile. Nen duong luot tg=None ->
time_result None -> marker NHOM-0811-V7 :4763-4769 dat hoi_lai khong_ro (chi phrase,
khong nguyen_van — vi reconcile :2791-2794 moi dat du {hoi_lai, nguyen_van, phrase}).
Chung minh 1 bien (/tmp/stage3.py): luot + `_khung_luot.set(kh)` -> E980-0/2/4,
E984-0 ra dung nhu prod (row 2: 16-22/11; row 4: 01-31/10). Doi chung (/tmp/stage2.py):
go goi `_validate` + `reconcile_with_text` bang tay tren ca 2 dau vao cho ket qua
GIONG nhau -> lech khong nam o validate/reconcile ma o ContextVar `_khung_luot`.
Duong luot V1 cho 8/8 hoi_lai (/tmp/probe_luot_v2.py, ctx={}) la that bai cua probe,
khong phai cua Sun. Luot con lech them: E980-5 thieu factory (ctx={} khong co
factory_code; prod lay tu ctx TMS -> args factory TMS) — that bai cua probe.

Noi sinh from/to DAU TIEN cho 3 row S2 chi dinh (deu trong `reconcile_with_text`):
- E980-2: tg = ky_lich {don_vi tuan, vi_tri nay} -> `doi_moc(tg, hom_nay, bay_gio,
  loai_so)` :2833 -> `_ky_lich_range` (kieu_thoi_gian.py:337-352, tuan T2-CN hien tai:
  16-22/11/2026; 22/11 la Chu nhat, 16/11 la thu Hai) -> time_result = dict(raw)
  :2838 -> args from/to = _cut(time_result) :2968. "dau thang" mat tu ticket:
  vi_tri "nay" nuot het y; so_nguyen_van rong nen khong co "2" de doi.
- E980-4: tg = ngay_ten {thang_nguyen_van "10월"} -> doi_moc :2833 ->
  `_ky_ten_doi_moc` (kieu_thoi_gian.py:2615) -> ca thang 10 (01-31/10). "둘째 주"
  khong vao truong nao nen bien mat.
- E984-0: tg = trong_ngay {dau_ca -> bay_gio} -> doi_moc :2833 -> 22/11 +
  time_window dau_ca-bay_gio, gio_tu 06:00, gio_den = gio chay. 1 khung trong_ngay
  duy nhat gom ca 2 buoi -> plan khong co phep_tinh chenh_lech (khac E984-1 co
  chenh_lech nhung hoi lai) -> mat phep so sanh.

## (1) Cap nhat — thieu ky khong hoi lai (Hang A)

V1 noi plan khong mang dau vet ky thieu — SAI tren duong prod cho 7/8 row: rows
0,1,3, E984-1 plan CO time_result hoi_lai khong_ro (reconcile :2791-2794) nen cong
app hoi lai la dung duong. Chi con E980-5 la Hang A that o muc plan: kind data,
args du factory + equipment, KHONG time_result, missing None — khong khac plan day
du tru thieu from/to; chi cong app :1531 (tg vang + entity serial_count khong
period-optional -> True) va rao service `dem_serial_service.chay` (:1916, V1)
cuu. V1 dung ve R4/E977 (khoang so sanh, ngoai tap E980) nhung khong ap cho 6 row
tren. Duong mat ky cua E980-5, tung buoc: ticket ky_lich tuan, thang_nguyen_van
rong -> adapter `_legacy_thoi_gian` giu ky_lich {don_vi tuan} (khong stray vi thang
rong) -> kiem_khung: `_kiem_thoi_gian` :2175 doi du don_vi + vi_tri (ontology
ky_lich :1757-1760), thieu vi_tri -> tra None khong ghi ly do -> `_check_time_frame`
:2279-2292 -> `_e721_decide_frame` :3016 buoc (7) ('bo', None) ->
`_khong_ro_giu_lai` :3119 tra None -> thoi_gian bien khoi khung -> reconcile tg
None -> marker :4763 doi `bool(_tg2.kieu)` nen khong kich hoat (dung nhu V1 buoc 5,
nhung tren ticket that nay). Duong mat ky rows 0/1/3: adapter `_legacy_thoi_gian`
:1282-1287: thang_nguyen_van "thang 10" / "October" la stray voi ky_lich
(`_stray_value_field` :576-605: field trong _VALUE_FIELDS, ky_lich khong so huu,
khong tieu thu cau truc, lai la chuoi con cua cau hoi) -> ca khung thanh khong_ro
-> kiem_khung giu khong_ro -> reconcile :2791-2794 dat hoi_lai du nguyen_van +
phrase -> app hoi. De xuat sua an toan (vong code rieng, Hang A): GIU de xuat V1
(mo rong marker :4760 sang tg vang mat nhung ticket da neu ky) — nhung PHAM VI HEP
LAI: chi con dang E980-5 trong tap that. 5 test toi thieu: (a) replay E980-5 ->
plan time_result {hoi_lai khong_ro, phrase "tuan 2 thang 10"}; (b) E980-0 khong
doi; (c) E980-2/E980-4/E984-0 khong doi (van sai ky im lang — thuoc vong khac);
(d) cau khong neu ky van hoi qua cong cu; (e) plan hoi_lai khong bi cache thanh
plan chay duoc (select :4780-4785 chi cache plan kind != clarify — kiem tra).

## (2) Cap nhat — khong bieu dien duoc "tuan N cua thang" (bang phieu THAT)

- so_nguyen_van: row 0/3 rong (LLM khong dien "2" / "second"); ky_lich khong so
huu no (`_kind_owned_fields` :401), no khong nam trong _VALUE_FIELDS (:553) nen
khong nhanh nao tieu thu (V1, con dung).
- thang_nguyen_van: row 0/1/3 co nhung stray -> khong_ro; row 5 rong.
- vi_tri "nay" (row 2) duoc so huu -> khung song nhung doc thanh "tuan nay",
"dau thang" mat han.
- ngay_ten (row 4) so huu thang_nguyen_van -> song nhung chi con thang.
- doi_moc: `_ky_ten_doi_moc` :2615 chi co month_part cho don_vi thang;
`_ky_lich_range` :337 chi tuan tuong doi (nay/truoc/truoc_nua). DET week
(time_expressions.yaml:480) la hoi_lai "tuan N"; week_iso (:119-157) la tuan cua
NAM. De xuat (chi de xuat, khong code): nhu V1 — ky_lich don_vi tuan + truong
tuan_trong_thang (1..5 | dau/cuoi) + cho ky_lich so huu thang_nguyen_van, hoac
kieu tuan_cua_thang; can GS quyet luat tuan (3) truoc.

## (3) Luat tuan 1 / tuan cuoi — van khong co (CAN GS)

H70 (docs/kho-du-lieu-MES.md:151): "dau tuan", "dau thang" -> hoi lai, khong tu
do an khoang — NHUNG row 2 "tuan dau thang nay" KHONG hoi lai vi vi_tri "nay"
bypass H70 (H70 la luat cho DET/cau, khong phai cong chan vi_tri). H30 (:961):
"tuan gan nhat" = tuan lich T2-CN da ket thuc gan nhat. H67 (:147): "tuan nay"
cat tai hom nay (so thuc te) / du tuan (so ke hoach). Khong cau nao dinh nghia tuan
1 / tuan cuoi cua thang. Cau hoi GS nhu V1: (a) tuan 1 = ngay 1-7 hay tuan lich
chua ngay 1; (b) tuan cuoi = 7 ngay cuoi hay tuan lich chua ngay cuoi thang;
(c) tuan bat dau ngay 1 hay thu Hai.

## CAN-S2

1. Luat tuan (a/b/c) o (3). 2. Duyet ten truong/kieu tuan_trong_thang o (2).
3. Duyet mo rong marker :4760 hep cho E980-5 o (1). 4. H70 vs row 2: "dau thang"
phai hoi lai theo H70 nhung vi_tri nay bypass — S2/GS xac nhan day co phai lo hong
H70 khong, va 16-22/11 co tinh la dap an dung tam thoi hay phai hoi lai. 5. E984-0:
1 khung trong_ngay cho 2 buoi so sanh — co tach hai_ky khong, hay hoi lai. 6. Xac
nhan env DO dung MES_FACTORY_BASE_URLS key FAC01 (replay khop khi doi key TMS->
FAC01; ctx select van factory_code TMS).
## Script replay — nguyen van (chay lai duoc, khop byte /tmp/probe_e980_v2.py)
```python
# KHOAN-E980-M4 V2 probe 0 LLM, 0 MES. Chay: PYTHONPATH=Backend python3 /tmp/probe_e980_v2.py
# Duong PROD: select(q, {'factory_code': 'TMS'}, locale) KHONG luot -> goi_tool_select
# (tool_selector.py:4537) -> groq_keys.chat_async:3511 BI MONKEYPATCH tra phieu that
# (envelope Groq that, khong goi mang) -> is_ticket -> to_legacy_obj -> kiem_khung
# -> _validate -> reconcile_with_text -> marker NHOM-0811-V7 -> plan.
# MES_FACTORY_BASE_URLS key FAC01 (nhu DO): scope_filters.factory_from_llm:100
# giu nguyen gia tri neu no la ma da cau hinh, nen key TMS giu 'TMS',
# key FAC01 map 'TMS' -> 'FAC01' qua thuc_the. Hom nay 2026-11-22
# (trung ngay DO cua phieu). So sanh voi truong 'plan'
# trong PHIEU-THAT-E980.json (6 row) + PHIEU-THAT-E984.json (2 row).
import asyncio, copy, json, os, sys
from datetime import date
sys.path.insert(0, "Backend")
os.environ.update({"BACKEND": "groq", "API_KEYS": "khoa-thu-e980", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false", "MES_FACTORY_BASE_URLS": json.dumps({"FAC01": "http://khong-duoc-dung:1"}), "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1", "EXTERNAL_API_TOKEN": "tokE980", "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://e980:x@127.0.0.1:1/khong_co"})
from app.ai import groq_keys
from app.planner import tool_selector
from app.app import _needs_period_question
import logging
logging.disable(logging.INFO)  # log INFO (hieu_cau...) khong dinh vao dong JSON stdout
WS = "/home/muse_dev/ws/M4/KHOAN-M4-TUAN-CUA-THANG-KHOANH-V2"
CUR = {}


async def _fake_chat_async(payload, timeout=None):
    return {"choices": [{"message": {"content": json.dumps(CUR["ticket"], ensure_ascii=False)}, "finish_reason": "stop"}]}


groq_keys.chat_async = _fake_chat_async


def _cmp(a, b):
    return a == b


async def one(rid, row):
    CUR["ticket"] = copy.deepcopy(row["ticket"])
    q = row["question"]
    plan = await tool_selector.select(q, {"factory_code": "TMS"}, row["locale"])
    exp = row["plan"]
    got = plan or {}
    det = {
        "kind": _cmp(got.get("kind"), exp.get("kind")),
        "tool": _cmp(got.get("tool"), exp.get("tool")),
        "entity": _cmp(got.get("entity"), exp.get("entity")),
        "args": _cmp(got.get("args"), exp.get("args")),
        "time_result": _cmp(got.get("time_result"), exp.get("time_result")),
        "missing": _cmp(got.get("missing"), exp.get("missing")),
    }
    khop = all(det.values())
    hoi = _needs_period_question(got, {"factory_code": "TMS"}, text=q)
    print(json.dumps({"id": rid, "q": q, "locale": row["locale"],
                      "plan_do": {"kind": exp.get("kind"), "tool": exp.get("tool"), "entity": exp.get("entity"), "args": exp.get("args"), "time_result": exp.get("time_result"), "missing": exp.get("missing"), "khung_tg": (exp.get("khung") or {}).get("thoi_gian"), "scope": exp.get("_scope_stated"), "inherited": exp.get("_inherited")},
                      "plan_replay": {"kind": got.get("kind"), "tool": got.get("tool"), "entity": got.get("entity"), "args": got.get("args"), "time_result": got.get("time_result"), "missing": got.get("missing"), "khung_tg": (got.get("khung") or {}).get("thoi_gian"), "scope": got.get("_scope_stated"), "inherited": got.get("_inherited")},
                      "khop_chi_tiet": det, "khop": khop, "hoi_ky_app": hoi}, ensure_ascii=False))
    print(json.dumps({"id": rid + "-full", "plan_replay_full": got}, ensure_ascii=False))


async def main():
    print(json.dumps({"today": str(date.today()), "stub_groq": True, "llm": "monkeypatch-chat_async-tra-phieu-that"}, ensure_ascii=False))
    rows = [(f"E980-{i}", r) for i, r in enumerate(json.load(open(WS + "/docs/phien/PHIEU-THAT-E980.json")))]
    rows += [(f"E984-{i}", r) for i, r in enumerate(json.load(open(WS + "/docs/phien/PHIEU-THAT-E984.json")))]
    for rid, row in rows:
        await one(rid, row)


asyncio.run(main())
```
Doi chung khong kem nguyen van (file /tmp): probe_luot_v2.py — V1-style luot voi phieu that, ctx={}, 8/8 hoi_lai; stage2.py — _validate + reconcile_with_text bang tay tren ca 2 duong, ket qua giong nhau; stage3.py — luot + _khung_luot.set(kh) tai hien dung prod cho E980-0/2/4, E984-0; stage4/5.py — _check_time_frame / _kiem_thoi_gian cho E980-5 (thieu vi_tri -> reject :2175).
