# BAO-KHOANH-HAI-KY-TRONG-NGAY (M3, KHOANH chi doc, 0$)

Goc: 2197eb1526b8 (git log ws: 95a822f 'goc 2197eb1526b8'). GS E978 (2), mien soat de E84.
Phieu that: docs/phien/PHIEU-THAT-E977.json rows 6-8 (S2 do 22/11, today 2026-11-22, TMS). Phieu en/ko: TU VIET theo dung dang rows 6-8 (copy phieu vi, chi doi nguyen_van cau/tu/den/pham_vi), ghi ro 'TU VIET'.
Duong that 0 LLM (probe o cuoi bao cao, chay lai duoc): phieu -> ticket_adapter.to_legacy_obj ->
hieu_cau.kiem_khung -> reconcile_with_text (ContextVar dat nhu tool_selector.py:4686) -> /analyze
(ts.select thay bang plan cua chuoi tren; MES gia ghi params; groq_keys stub tam ngoai patch).
Luat doi chieu: kem/kho-du-lieu-MES.md:131-133 (H34), :150 (H61 'voi/so voi' = 'va', lay rieng tung ky),
:138 (H59 ca theo lich dang ky cua line), :143 (ngay SX 06:00->06:00), :145 (GS E825 ca dem).
## Bang ket qua (9 ca; en/ko giong het vi cung dang, chi ghi lech neu co)

| Cau | Phieu (thoi_gian / ca chinh) | Khung sau kiem_khung | Plan (from/to, hai_ky, group_by) | Sun lam gi | Luot MES + tham so | Dung/sai theo luat |
|---|---|---|---|---|---|---|
| R6 that vi: sang nay so voi chieu nay | khoang tu='sang nay' den='chieu nay', y_dinh=so_sanh, phep_tinh=chenh_ky; khong truong gio/buoi nao | thoi_gian=khong_ro; hai_ky = 2 x trong_ngay {ngay nay, bat_dau dau_ca, ket_thuc bay_gio} GIONG HET | hai_ky [{22/11,22/11},{22/11,22/11}]; args khong from/to; group_by [line]; time_result hoi_lai khong_ro | Chay (cong hai_ky app.py:6298 tha hoi-lai) nhung 2 luot trung nhau -> tra 1 so 'hom nay 22/11, tinh den 07:04', count=1 | vi 9 luot (gom tra line), ko/en 1 luot (cache line dung chung tien trinh); moi luot san luong deu {from 2026-11-22, to 2026-11-22}, KHONG gio | SAI H61 (kho:150): phai 2 so rieng sang/chieu; day la 1 so ca khoang dau-ca->bay-gio lap lai |
| R6 TU VIET en: this morning vs this afternoon | nhu R6, tu/den tieng Anh | giong het R6 | giong het R6 | giong het R6 | 1 luot {22/11,22/11} | SAI H61 nhu R6 |
| R6 TU VIET ko: hom nay sang vs hom nay chieu (Han) | nhu R6, tu/den tieng Han | giong het R6 | giong het R6 | giong het R6 | 1 luot {22/11,22/11} | SAI H61 nhu R6 |
| R7 that vi: ca 1 va ca 2 hom qua | ky_lich hom qua; pham_vi ca = [ca_1, ca_2] (2 muc) | ky_lich hom qua; pham_vi ca con MOI ca_2; hai_ky null | from/to 2026-11-21; group_by [line]; khong hai_ky, khong ca trong args | Khong chay: cong ca tra ca_chua_tach -> cau abstain 'chua tach duoc so theo ca, khong tra so ca ngay thay cho ca' | 0 luot | SAI muc tieu H61/H34 (2 ca = 2 so rieng); abstain dung tinh than H59 (kho:138 khong tra so ca ngay thay ca) nhung khong phai dap an |
| R7 TU VIET en: shift 1 and shift 2 yesterday | nhu R7 | con moi ca_2 ('shift 2') | nhu R7 | abstain (en) | 0 | nhu R7 |
| R7 TU VIET ko: eoje 1gyodae-wa 2gyodae | nhu R7 | con moi ca_2 | nhu R7 | abstain (ko) | 0 | nhu R7 |
| R8 that vi: ca ngay so voi ca dem hom qua | ky_lich hom qua; pham_vi ca = [ca_ngay, ca_dem]; chia_theo [shift]; y_dinh=so_sanh | ky_lich hom qua; pham_vi ca con MOI ca_dem; hai_ky null | from/to 2026-11-21; group_by [shift]; khong hai_ky | Khong chay: ca_chua_tach -> abstain (du group_by shift co mat, vi day la ca CU THE nen cong chan, app.py:830) | 0 luot | SAI muc tieu H61; E825 q3 (kho:145) khong duoc ap: duong giai ca dem chi chay cho khung kieu 'ca' |
| R8 TU VIET en: day shift vs night shift yesterday | nhu R8 | con moi ca_dem ('night shift') | nhu R8 | abstain (en) | 0 | nhu R8 |
| R8 TU VIET ko: eoje juganjo vs yaganjo | nhu R8 | con moi ca_dem | nhu R8 | abstain (ko) | 0 | nhu R8 |

## (1) Cho mat thong tin dau tien, theo tung cau

- R6 (ca 3 ngon ngu): mat BUOI ngay tai phieu->adapter. Phieu chi mang tu/den dang chu (khong gio_bat_dau/gio_ket_thuc/ca);
  ticket_adapter._two_period_frames (ticket_adapter.py:1039, nhanh khoang :1055-1067) dung moi phan tu bang
  _khoang_endpoint_subframe -> {ky_lich, ngay, vi_tri nay}: 'sang nay' va 'chieu nay' thanh CUNG MOT ngay lich.
  Mat tiep o kiem_khung: hieu_cau.py:3341-3355 mang hai_ky qua nhung kiem_khung_thoi_gian doi MOI phan tu thanh
  trong_ngay {bat_dau dau_ca, ket_thuc bay_gio} (khop phieu that S2 da ghi). Sau do hai_ky_ranges_of
  (app.py:1546) chi nhan from/to ngay -> hai khoang trung nhau; hai_ky_run_two_outcomes chay 2 luot trung.
- R7/R8 (ca 3 ngon ngu): mat CA THU NHAT tai ticket_adapter.py:1904: khoa pham_vi 'ca' khong co multi_value
  trong ontology (app/config/ontology.yaml:1668-1670) nen moi muc sau GHI DE muc truoc: [ca_1, ca_2] -> ca_2;
  [ca_ngay, ca_dem] -> ca_dem. Khung sau kiem_khung chi con 1 ca, khong bao gio thanh hai_ky.
  Mat thu hai: y_dinh=so_sanh khong sinh tham so nao (ticket_args.py:171 _route_y_dinh la no-op).

## (2) Can khung moi khong - DE XUAT (khong viet code)

- Can: hai_ky hien chi mang {from, to} ngay (app.py:1546-1570) nen ky TRONG NGAY khong co cho chua gio/ca.
  De xuat dang: moi phan tu hai_ky mang khung rieng day du cua ky do: {ngay, gio_tu, gio_den} (buoi giai ra gio
  theo lich ca/day-start 06:00 H59) HOAC {ngay, ca: ma ca} de nhanh app giai ca bang lich dang ky cua line
  (app.ai.lich_ca) truoc khi goi MES; hai_ky_run_two_outcomes truyen nguyen khung rieng tung luot.
- R7/R8 con can: pham_vi 'ca' nhieu gia tri (multi_value nhu nguon_ton, ontology.yaml:1673) HOAC hai_ky phan tu
  dang ca; va nhanh giai ca-cu-the trong cong ca (app.py:830) thay vi chan toan bo. Ca ngay/ca dem gia_tri=null
  (ontology.yaml:1670) nen phai giai bang lich (E825 q3: ca dem = ca vat qua nua dem theo lich line ngay do).
- Khong can khung moi cho hai_ky dang ngay: da chay dung (E940 C2/V3); thieu la phan tu TRONG NGAY.

## (3) File / lan so huu

- ticket_adapter.py (pham_vi, _two_period_frames, _khoang_endpoint_subframe): M3. hieu_cau.py (kiem_khung hai_ky): M3.
- ticket_args.py (_route_y_dinh), ontology.yaml (pham_vi ca, gia_tri ca_ngay/ca_dem): M3 (prompt/ontology la ung vien, can GS duyet).
- kieu_thoi_gian.py / time_expressions.py (giai buoi, ca dem E825 o kieu 'ca': kieu_thoi_gian.py:2134): M4.
- app.py (cong ca _chan_vi_ca :830, hai_ky_ranges_of :1546, hai_ky_run_two :1635): M2. app.ai.lich_ca (lich ca line): M2.

## (4) Ca nao chay dung san

- Khong ca nao trong 9 ca ra dung 2 so rieng. Phan dung san: abstain cua R7/R8 dung H59 (khong lay so ca ngay
  thay ca) va cong hai_ky ngay (E940) khong bi dung o day. Ca dem don le dang khung kieu 'ca' co duong giai
  E825/E836 (kieu_thoi_gian.py:2134, tool_selector.py:2881) nhung phieu R8 khong di duong do (ky_lich + pham_vi).

## CAN-S2

- Kho chua co luat: 'sang/chieu' trong ngay giai ra gio nao (cat theo ca dang chay? 06:00-12:00/12:00-18:00? theo
  lich ca cua line?) -> can GS chu SP quyet, khong doan. R6 hien mac dinh dau_ca->bay_gio cho ca hai buoi.
- 'ca 1 va ca 2' (noi bang 'va', khong 'so voi'): H61 bao 'voi' nhu 'va'; H34 bao ky LIEN nhau gom 1 khoang.
  Hai ca lien nhau trong ngay co gom thanh 1 khoang [dau ca 1, dau ca 3) roi chia theo ca, hay 2 luot rieng?
  Ca hai cach cho cung 2 so neu group_by shift; kho chua ghi -> ghi cau hoi, khong doan.
- TMS khong co line cu the trong cau R7/R8: lich ca lay theo line nao khi cau chi neu nha may (H59 noi lich cua line)? CAN-S2 het.

## Script probe (nguyen van, khop byte voi probe da chay o /tmp/probe_hai_ky_trong_ngay.py)
```python
# -*- coding: utf-8 -*-
"""Probe KHOAN-M3-HAI-KY-TRONG-NGAY-KHOANH-V1: hai ky trong mot ngay.
Duong that 0 LLM: phieu -> ticket_adapter.to_legacy_obj -> kiem_khung
-> reconcile_with_text (khung_luot/thoi_gian_luot dat nhu ts.select,
tool_selector.py:4686) -> /analyze voi ts.select thay bang plan cua
chuoi tren va MES gia ghi moi params. Today ghim 2026-11-22 (ngay cua
phieu that E977) qua gio_vn.hom_nay. Phieu that: rows 6-8 cua
docs/phien/PHIEU-THAT-E977.json; phieu en/ko TU VIET theo dung dang
do (ghi ro trong ket qua). Chay tu goc ws: python3 /tmp/probe_hai_ky_trong_ngay.py
"""
import copy, datetime as _dt, io, json, os, sys, types as _types
BACKEND = os.path.abspath("Backend")
sys.path.insert(0, BACKEND); sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"BACKEND": "groq", "API_KEYS": "khoa-thu-probe", "RATE_LIMIT": "100000",
  "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
  "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
  "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083"}),
  "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
  "EXTERNAL_API_TOKEN": "tok-probe", "DATABASE_ENABLED": "false",
  "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co"})
_stub = _types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False
async def _nope(*a, **k): raise RuntimeError("probe: LLM khong duoc goi")
def _nope_sync(*a, **k): raise RuntimeError("probe: LLM khong duoc goi")
_stub.chat_async = _nope; _stub.chat_sync = _nope_sync
_stub.soonest_wait = lambda: 0.0; _stub.status = lambda: {}; _stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub
from app import app as appmod
from app.dw import gio_vn as _gv
from app.planner import ticket_adapter as ta, tool_selector as ts
from app.planner.hieu_cau import kiem_khung
_gv.hom_nay = lambda now=None: _dt.date(2026, 11, 22)
_ROWS = json.load(open("docs/phien/PHIEU-THAT-E977.json", encoding="utf-8"))["rows"]

def _chain(ticket, cau):
    leg = ta.to_legacy_obj(copy.deepcopy(ticket), question=cau)
    kk = kiem_khung({"loai_cau": leg.get("loai_cau"), "tool": leg.get("tool"),
                     "args": leg.get("args"), "missing": leg.get("missing"),
                     "khung": copy.deepcopy(leg.get("khung") or {})}, cau, {})
    ts._khung_luot.set(kk); ts._thoi_gian_luot.set((kk or {}).get("thoi_gian"))
    plan = {"kind": "data", "tool": leg.get("tool"), "entity": (ts.tool_by_name(leg.get("tool")) or {}).get("entity"),
            "args": copy.deepcopy(leg.get("args") or {}), "khung": copy.deepcopy(kk)}
    return leg, kk, ts.reconcile_with_text(plan, cau, {})

def _self(base, cau, tg=None, pv_nv=None):
    t = copy.deepcopy(base["ticket"])
    if tg: t["thoi_gian"].update(tg)
    if pv_nv:
        for item, nv in zip(t["pham_vi"], pv_nv): item["nguyen_van"] = nv
    return {"question": cau, "ticket": t}

_R6, _R7, _R8 = _ROWS[6], _ROWS[7], _ROWS[8]
CASES = [("R6-that vi", _R6), ("R7-that vi", _R7), ("R8-that vi", _R8),
  ("TU-VIET en6", _self(_R6, "TMS production this morning vs this afternoon",
     {"nguyen_van": "this morning vs this afternoon", "tu_nguyen_van": "this morning", "den_nguyen_van": "this afternoon"})),
  ("TU-VIET ko6", _self(_R6, "TMS \uc0dd\uc0b0\ub7c9 \uc624\ub298 \uc624\uc804 vs \uc624\ub298 \uc624\ud6c4",
     {"nguyen_van": "\uc624\ub298 \uc624\uc804 vs \uc624\ub298 \uc624\ud6c4", "tu_nguyen_van": "\uc624\ub298 \uc624\uc804", "den_nguyen_van": "\uc624\ub298 \uc624\ud6c4"})),
  ("TU-VIET en7", _self(_R7, "TMS production shift 1 and shift 2 yesterday",
     {"nguyen_van": "yesterday"}, ["shift 1", "shift 2"])),
  ("TU-VIET ko7", _self(_R7, "TMS \uc0dd\uc0b0\ub7c9 \uc5b4\uc81c 1\uad50\ub300\uc640 2\uad50\ub300",
     {"nguyen_van": "\uc5b4\uc81c"}, ["1\uad50\ub300", "2\uad50\ub300"])),
  ("TU-VIET en8", _self(_R8, "TMS production day shift vs night shift yesterday",
     {"nguyen_van": "yesterday"}, ["day shift", "night shift"])),
  ("TU-VIET ko8", _self(_R8, "TMS \uc0dd\uc0b0\ub7c9 \uc5b4\uc81c \uc8fc\uac04\uc870 vs \uc57c\uac04\uc870",
     {"nguyen_van": "\uc5b4\uc81c"}, ["\uc8fc\uac04\uc870", "\uc57c\uac04\uc870"]))]
from fastapi.testclient import TestClient
from app import history
from app.adapters import mes_gateway
from app.ai import llm_router, synthesis
from app.planner import turn_record as _tr
from _goi_analyze import goi_analyze
_E2E = {"plan": None, "kk": None, "calls": []}
async def _fake_select(user_input, ctx, locale):
    ts._khung_luot.set(copy.deepcopy(_E2E["kk"])); ts._thoi_gian_luot.set(copy.deepcopy((_E2E["kk"] or {}).get("thoi_gian")))
    return copy.deepcopy(_E2E["plan"])
async def _fake_mes(method, url, *a, **kw):
    params = kw.get("params") or {}
    _E2E["calls"].append(dict(params))
    frm = str(params.get("from") or "")
    qty = 111 if frm.endswith("-21") else 222
    row = {"lineCode": "L1", "lineName": "Line 1", "qty": qty, "goodQty": qty,
           "productionQty": qty, "actualQty": qty, "date": frm, "productionDate": frm}
    return mes_gateway.CachedResponse(200, json.dumps({"data": {"content": [row], "totalPages": 1, "totalElements": 1}}), url=str(url))
class _Ctx:
    async def get_or_create_conversation(self, **kw): return None
    async def save_message(self, **kw): return None
    async def get_context(self, session_id): return {}
    async def update_context(self, *a, **kw): return None
    async def merge_context_with_request(self, session_id, request): return request
    async def extract_and_save_context(self, *a, **kw): return None
    async def recent_turns(self, *a, **kw): return []
async def _rong(**kw): return None
async def _pt(**kw): return "nhan xet gia"
async def _prior(session_id, token): return False
_REAL = {"select": ts.select, "req": mes_gateway.request, "ctx": appmod.context_manager,
         "record": history.record_exchange, "route": llm_router.route_llm,
         "analysis": synthesis.generate_analysis, "prior": _tr.has_prior_table}
ts.select = _fake_select; mes_gateway.request = _fake_mes; appmod.context_manager = _Ctx()
history.record_exchange = _rong; llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
synthesis.generate_analysis = _pt; _tr.has_prior_table = _prior
_CLIENT = TestClient(appmod.app, raise_server_exceptions=False)
try:
    for _name, _e in CASES:
        _leg, _kk, _plan = _chain(_e["ticket"], _e["question"])
        _E2E["plan"], _E2E["kk"], _E2E["calls"] = _plan, _kk, []
        _r = goi_analyze(_CLIENT, "/analyze", json={"input": _e["question"],
            "context": {"locale": _e.get("locale", "vi"), "factoryCode": "TMS", "mesToken": "TOK-USER-probe"},
            "session_id": "probe-" + _name}, headers={"Authorization": "Bearer khoa-thu-probe"})
        try: _body = _r.json()
        except Exception: _body = {}
        print("=== %s | %s" % (_name, _e["question"]))
        print(" leg.khung.thoi_gian:", json.dumps((_leg.get("khung") or {}).get("thoi_gian"), ensure_ascii=False))
        print(" leg.khung.pham_vi:", json.dumps((_leg.get("khung") or {}).get("pham_vi"), ensure_ascii=False),
              "| leg.khung.hai_ky:", json.dumps((_leg.get("khung") or {}).get("hai_ky"), ensure_ascii=False))
        print(" kk.thoi_gian:", json.dumps((_kk or {}).get("thoi_gian"), ensure_ascii=False),
              "| kk.hai_ky:", json.dumps((_kk or {}).get("hai_ky"), ensure_ascii=False))
        print(" plan.args:", json.dumps(_plan.get("args") or {}, ensure_ascii=False), "| plan.hai_ky:", json.dumps(_plan.get("hai_ky"), ensure_ascii=False),
              "| time_result:", json.dumps(_plan.get("time_result"), ensure_ascii=False)[:220])
        print(" MES calls=%d" % len(_E2E["calls"]), json.dumps(_E2E["calls"], ensure_ascii=False)[:400])
        print(" http=%s needs_period=%s count=%s chat=%s" % (_r.status_code, _body.get("needs_period"),
              (_body.get("planner_result") or {}).get("count"), str(_body.get("chat_text") or "")[:110]))
finally:
    ts.select = _REAL["select"]; mes_gateway.request = _REAL["req"]; appmod.context_manager = _REAL["ctx"]
    history.record_exchange = _REAL["record"]; llm_router.route_llm = _REAL["route"]
    synthesis.generate_analysis = _REAL["analysis"]; _tr.has_prior_table = _REAL["prior"]
print("KET THUC PROBE")
```
