# -*- coding: utf-8 -*-
"""B12-VET-V4 (GS E117) — chu de du lieu gan nhat giu tach rieng.

Goc loi (hoi thoai bct-1937, SR10-B166): sau cac luot du lieu dem_serial,
mot luot danh_muc (entity catalogue) bi luu qua extract_and_save_context nhu
mot luot du lieu: last_entity thanh catalogue, last_scope_frame bi xay lai
tu khung rong cua luot danh_muc (mat bo loc doi tuong = tram), line_codes va
pham vi nha may bi xoa. Luot noi tiep vi the thieu doi tuong -> hoi lai may.

Ky vong (de bai + GS E117, viet bang loi, khong chep ma san pham):
- context_manager giu CHU DE DU LIEU GAN NHAT tach rieng: loai du lieu +
  bo loc doi tuong + nha may + ky + cac bo loc khac.
- Luot khong-du-lieu (chat / danh_muc / gop_y) KHONG ghi de chu de.
- Luot du lieu moi (chuyen chu de) thay chu de; bo loc doi tuong chi lay tu
  luot du lieu do, khong mang bo loc cu sang chu de moi.
- Ngay VN moi -> chu de bi bo cung ngu canh (nhu _drop_if_stale / Q5).
- O trong cua ngu canh duoc dien tu chu de; gia tri da co luon thang.
  Ke thua chi xay ra qua co che san co (LLM danh dau noi tiep); test kiem
  o muc do: _scope_follow_up cua hieu_cau nhan ra luot noi tiep khi
  last_entity dung, va khong nhan khi no bi ghi de thanh catalogue.
- R4.3 (V3) GIU NGUYEN: can no de LLM xep luot noi tiep la cau du lieu;
  bo no thi chu de khong bao gio duoc dung. Prompt khong doi ky tu nao.

Chay: python tests/test_b12_vet_v4.py (tu Backend). Phai DO tren goc
(muc 4: luot danh_muc ghi de chu de tren ma goc).
"""
import asyncio
import io
import os
import sys
from datetime import timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import context_manager as cm  # noqa: E402
from app.planner import prompt_build as pb  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


TRAM = {"tram": {"gia_tri": "TRAM01"}}
TOPIC1 = {"loai": "data", "last_entity": "serial_count", "factory_code": "TMS",
          "last_time_from": "2026-10-30", "last_time_to": "2026-10-30",
          "line_codes": ["CA01"], "pham_vi": TRAM}

# --- 1. next_data_topic: chi luot du lieu moi xay chu de ----------------------
t1 = cm.next_data_topic(None, TOPIC1)
check("luot du lieu dau: chu de co entity + nha may + ky + bo loc doi tuong",
      t1.get("last_entity") == "serial_count" and t1.get("factory_code") == "TMS"
      and t1.get("last_time_from") == "2026-10-30" and t1.get("pham_vi") == TRAM, t1)
for loai in ("chat", "danh_muc", "gop_y", "about_result", "ask_back", ""):
    check("luot %s khong ghi de chu de" % (loai or "rong"),
          cm.next_data_topic(t1, {"loai": loai, "last_entity": "catalogue", "pham_vi": {}}) == t1)
check("next_data_topic khong sua prev", t1.get("pham_vi") == TRAM and "catalogue" not in str(t1))
check("luot du lieu thieu nha may -> giu nha may cua chu de (luot ke thua no)",
      cm.next_data_topic(t1, {"loai": "data", "last_entity": "serial_count",
                              "pham_vi": TRAM}).get("factory_code") == "TMS")

# --- 2. Chuyen chu de: khong mang bo loc cu -----------------------------------
t2 = cm.next_data_topic(t1, {"loai": "data", "last_entity": "production",
                             "factory_code": "DJVN", "last_time_from": "2026-10-31",
                             "last_time_to": "2026-10-31", "pham_vi": {}})
check("chuyen chu de: entity + nha may + ky la cua chu de moi",
      t2.get("last_entity") == "production" and t2.get("factory_code") == "DJVN"
      and t2.get("last_time_from") == "2026-10-31", t2)
check("chuyen chu de: bo loc doi tuong cu khong sang", "pham_vi" not in t2, t2)

# --- 3. fill_from_data_topic: chi dien o trong --------------------------------
ctx_hong = {"data_topic": t1, "last_entity": "catalogue", "last_scope_frame": {},
            "line_codes": [], "factory_code": "TMS"}
ctx_dien = cm.fill_from_data_topic(ctx_hong)
check("o da co gia tri thi thang chu de (gia tri ctx duoc giu)",
      ctx_dien.get("last_entity") == "catalogue", ctx_dien.get("last_entity"))
ctx_trong = {"data_topic": t1, "last_scope_frame": {"hien_thi": {"ten_ma": "ma"}}}
ctx_dien2 = cm.fill_from_data_topic(ctx_trong)
check("dien last_entity + ky + line tu chu de",
      ctx_dien2.get("last_entity") == "serial_count" and ctx_dien2.get("last_time_from") == "2026-10-30"
      and ctx_dien2.get("line_codes") == ["CA01"], ctx_dien2)
check("dien pham_vi vao scope frame, giu hien_thi",
      (ctx_dien2.get("last_scope_frame") or {}).get("pham_vi") == TRAM
      and (ctx_dien2.get("last_scope_frame") or {}).get("hien_thi") == {"ten_ma": "ma"},
      ctx_dien2.get("last_scope_frame"))
check("fill khong sua ctx goc", "pham_vi" not in (ctx_trong.get("last_scope_frame") or {}))
check("khong co chu de -> ctx nguyen ven", cm.fill_from_data_topic({"last_entity": "x"}) == {"last_entity": "x"})
check("chu de la khoa cache-only (song qua rebuild cache)", "data_topic" in cm._CACHE_ONLY_KEYS)

# --- 4. Duong that: extract_and_save_context qua cac luot ----------------------
STORE = {}
FRAME = [None]


class _FakeCache:
    async def get_session_context(self, sid):
        return dict(STORE)

    async def danh_dau_chua_co_so(self, sid, dau):
        return None


class _CM(cm.ContextManager):
    async def update_context(self, session_id, updates):
        STORE.update(dict(updates or {}))
        return True


_cache_goc, _frame_goc = cm.cache, cm._turn_frame
cm.cache = _FakeCache()
cm._turn_frame = lambda: FRAME[0]
mgr = _CM()


def luot(sem, exe, khung):
    FRAME[0] = khung
    asyncio.run(mgr.extract_and_save_context("s1", sem, exe))


try:
    luot({}, {"entity": "serial_count", "metrics": ["scan"], "group_by": [],
              "filters": {"factoryCode": "TMS", "from": "2026-10-30", "to": "2026-10-30",
                          "lineCodes": ["CA01"]}},
         {"pham_vi": {"tram": {"gia_tri": "TRAM01", "nguyen_van": "tram 1"}}})
    # GS E843: 9d78f496 (E138-R1 V4) — request factory without a factory span is not session context.
    # Ky vong cu: data_topic.factory_code == 'TMS'; moi: khong co factory_code, factory_codes rong.
    check("luot du lieu: last_entity + scope + chu de duoc luu",
          STORE.get("last_entity") == "serial_count"
          and (STORE.get("last_scope_frame") or {}).get("pham_vi") == TRAM
          and (STORE.get("data_topic") or {}).get("pham_vi") == TRAM
          and (STORE.get("data_topic") or {}).get("factory_code") is None
          and STORE.get("factory_codes") == [], STORE)
    snapshot_topic = dict(STORE.get("data_topic") or {})
    luot({}, {"entity": "catalogue", "filters": {"factoryCode": "TMS"}}, {})
    check("luot danh_muc: last_entity khong thanh catalogue", STORE.get("last_entity") == "serial_count",
          STORE.get("last_entity"))
    check("luot danh_muc: scope frame (tram) con nguyen",
          (STORE.get("last_scope_frame") or {}).get("pham_vi") == TRAM, STORE.get("last_scope_frame"))
    check("luot danh_muc: line_codes + chu de con nguyen",
          STORE.get("line_codes") == ["CA01"] and STORE.get("data_topic") == snapshot_topic,
          {k: STORE.get(k) for k in ("line_codes", "data_topic")})
    luot({}, {"entity": "production", "filters": {"factoryCode": "DJVN", "from": "2026-10-31",
                                                   "to": "2026-10-31"}}, {})
    check("luot du lieu moi: chu de thay, tram cu mat ca o chu de lan scope",
          (STORE.get("data_topic") or {}).get("last_entity") == "production"
          and "pham_vi" not in (STORE.get("data_topic") or {})
          and not (STORE.get("last_scope_frame") or {}).get("pham_vi"), STORE.get("data_topic"))
finally:
    cm.cache, cm._turn_frame = _cache_goc, _frame_goc

# --- 5. Co che ke thua san co thay chu de (khong thay khi bi ghi de) ----------
try:
    from app.planner.hieu_cau import _scope_follow_up
    ctx_ok = cm.fill_from_data_topic({"data_topic": t1, "last_scope_frame": {}})
    check("_scope_follow_up nhan luot noi tiep dem_serial khi last_entity dung",
          _scope_follow_up({"tool": "dem_serial"}, ctx_ok) is True)
    check("_scope_follow_up khong nhan khi last_entity bi ghi de thanh catalogue",
          _scope_follow_up({"tool": "dem_serial"}, {"last_entity": "catalogue"}) is False)
except Exception as e:  # noqa: BLE001
    check("import duoc hieu_cau._scope_follow_up", False, type(e).__name__)

# --- 6. Ngay VN moi: chu de bi bo cung ngu canh --------------------------------
from app.dw import gio_vn  # noqa: E402
hom_qua = (gio_vn.bay_gio() - timedelta(days=1)).astimezone(timezone.utc).replace(tzinfo=None)
ctx_cu = {"data_topic": t1, "last_entity": "serial_count", "updated_at": hom_qua.isoformat()}
ctx_bo = cm._drop_if_stale(ctx_cu)
check("ngay moi: chu de khong con trong ngu canh", "data_topic" not in ctx_bo, list(ctx_bo))
check("ngay moi: fill khong dien lai gi", not cm.fill_from_data_topic(ctx_bo).get("last_entity"))

# --- 7. Tran + R4.3 giu nguyen ---------------------------------------------------
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
# GS E838: van tay 2fdbf504d03c (cay dot13): tool_selector.py 3775 -> 4975 lines, app.py 7082 -> 7813 lines.
# GS E863 (E828/E842): tool_selector.py 4975 -> 5010 lines (tang do E828/E842 da duyet); app.py giu 7837.
# GS E844: app.py +24 (E622 part B, KHOAN-E844-M3) -> 7837 lines; re-pinned by S2 at the dot13 merge.
# GS E914 (conditional approval; content diff, ws has one commit so the source commits are untraced):
# tool_selector.py 5010 -> 5035 lines, app.py 7837 -> 7898 lines. Every added segment was checked
# for rule 1B.5 (an if/regex on the user sentence choosing a tool/kind):
#   tool_selector.py:2636 (1 line) E898 docstring sentence in _time_window_for_frame; 1B.5: no.
#   tool_selector.py:2668-2680 (13 lines) E898 gio -> het_ca branch: reads tier-1 frame fields and
#     the ask_reason symbol only, builds the symbolic window for the already chosen tool; 1B.5: no.
#   tool_selector.py:2824-2828 (5 lines) E898 caller comment (comment only); 1B.5: no.
#   app.py:3145-3171 (27 lines) E889 item 3 + the E900 trio gate in _khung_tu_ke_hoach: reads plan
#     time_result / filters / the adapter end date only, formats the frame line; 1B.5: no.
#   app.py:5286-5298 (13 lines) E900 _ke_pi copy of the resolved het_ca hours, gated on the
#     time_window end symbol; 1B.5: no.
#   app.py:5679-5691 (13 lines) E900 _ke_ds copy, same gate; 1B.5: no.
# Net growth per S2: tool_selector +15 E898 (rest merge), app.py +24 E889 +35 E900 (rest merge).
# GS E957: dot-18 candidate lines (dot18 day-start + E926/E928/E937/E942-A1/F1b/F1b2/E941): tool_selector 5047, app.py 8157.
for rel, want in (("app/planner/tool_selector.py", 5047), ("app/app.py", 8157)):
    with open(os.path.join(BACKEND, rel), encoding="utf-8") as f:
        n = sum(1 for _ in f)
    check("%s giu nguyen %d dong" % (rel, want), n == want, n)
secs = {s["name"]: s for s in pb.spec_sections()}
r43 = [r for r in (secs.get("history_askback", {}).get("rules") or []) if str(r.get("id")) == "R4.3"]
check("R4.3 con trong history_askback (giu, khong thua)", len(r43) == 1)
# KHOAN-B12-VET-V9 (GS E121): R4.3 doi neo (171 -> 173 ky tu) nen tong prompt
# 19719 -> 19721; ngoai cau R4.3 prompt khong doi (kiem o test_b12_vet_v9).
# KHOAN-B12-VET-V11 (GS E126): R2.6 them ve 96 ky tu -> tong 19721 -> 19817
# (chi so ghim nay cap nhat theo, logic kiem khong doi).
# KHOAN-B12-VET-V14 (GS E131): V13 contract nhap_kho +170 ky tu -> tong
# 19817 -> 19987 (chi so ghim cap nhat theo, logic kiem khong doi).
# GS E838: van tay 2fdbf504d03c (cay dot13): prompt tong 19987 -> 24097 (exact size measured on this tree; E942 +2).
check("prompt tong 24096 (R4.3 GS E121 + R2.6 GS E126 + contract GS E129 + 2 E942 - 1 GS E957)", len(pb.build_system_prompt()) == 24096,
      len(pb.build_system_prompt()))

# --- 8. Ban ghi luot: danh_muc khong phai luot du lieu (E117, duong history) ----
from app.planner import turn_record as tr  # noqa: E402
tr.begin()
tr.note_plan({"kind": "data", "tool": "dem_serial", "entity": "serial_count",
              "args": {"factory": "TMS"}})
rec_data = tr.build({"planner_result": {"data": [1, 2], "count": 2},
                     "decision": {"mode": "table"}})
check("luot dem_serial: ban ghi la data", bool(rec_data) and rec_data.get("question_type") == "data",
      rec_data)
tr.begin()
tr.note_plan({"kind": "data", "tool": "danh_muc", "entity": "catalogue",
              "args": {"factory": "TMS"}})
rec_cat = tr.build({"planner_result": {"data": [1], "count": 1},
                    "decision": {"mode": "table", "entity": "catalogue"}})
check("luot danh_muc: ban ghi khong con la data (nhung van giu tool/entity)",
      bool(rec_cat) and rec_cat.get("question_type") != "data"
      and rec_cat.get("tool") == "danh_muc" and rec_cat.get("entity") == "catalogue", rec_cat)
hist = [{"answer": {"turn_record": rec_data}}, {"answer": {"turn_record": rec_cat}}]
found = None
for _t in reversed(hist):
    _r = tr.record_of(_t)
    if isinstance(_r, dict) and _r.get("question_type") == "data":
        found = _r
        break
check("quet history tim luot du lieu gan nhat: bo qua danh_muc, thay dem_serial",
      bool(found) and found.get("tool") == "dem_serial", found)

# --- 9. Chu de mang doi_tuong; luot noi tiep dien doi_tuong tu chu de (E117) ---
TRAM_NV = [{"nguyen_van": "tram han leadwire", "loai": "tram"}]
t_dt = cm.next_data_topic({}, {"loai": "data", "last_entity": "serial_count", "doi_tuong": TRAM_NV})
check("next_data_topic: luu doi_tuong cua luot du lieu", t_dt.get("doi_tuong") == TRAM_NV, t_dt)
t_dt2 = cm.next_data_topic(t_dt, {"loai": "data", "last_entity": "serial_count"})
check("next_data_topic: luot du lieu khong ten doi_tuong -> chu de het doi_tuong",
      "doi_tuong" not in t_dt2, t_dt2)
check("next_data_topic: luot khong-du-lieu giu doi_tuong",
      cm.next_data_topic(t_dt, {"loai": "chat"}).get("doi_tuong") == TRAM_NV)

STORE.clear()
_cache_goc2, _frame_goc2 = cm.cache, cm._turn_frame
cm.cache = _FakeCache()
cm._turn_frame = lambda: FRAME[0]
try:
    luot({}, {"entity": "serial_count", "filters": {"factoryCode": "TMS"}}, {"doi_tuong": TRAM_NV})
    check("extract + khung luot co doi_tuong: chu de co doi_tuong tram",
          (STORE.get("data_topic") or {}).get("doi_tuong") == TRAM_NV, STORE.get("data_topic"))
    luot({}, {"entity": "serial_count", "filters": {"factoryCode": "TMS"}}, {})
    check("extract + khung luot rong: doi_tuong bi xoa khoi chu de",
          "doi_tuong" not in (STORE.get("data_topic") or {}), STORE.get("data_topic"))
finally:
    cm.cache, cm._turn_frame = _cache_goc2, _frame_goc2

try:
    from app.planner.hieu_cau import kiem_khung as _kk
    _ctx_topic = {"factory_code": "TMS",
                  "data_topic": {"last_entity": "serial_count", "doi_tuong": TRAM_NV}}

    def _obj(tool="dem_serial", tham_chieu=True, doi_tuong=None, chi_so=("so_luot_quet",)):
        return {"kind": "data", "tool": tool, "args": {},
                "khung": {"loai_cau": "data", "chu_the": "san_xuat",
                          "chi_so": list(chi_so), "doi_tuong": doi_tuong or [],
                          "tham_chieu_cau_truoc": tham_chieu,
                          "thoi_gian": {"kieu": "khong_co"}}}

    _cau = "vay san luong cua 1 tram cung khong ho tro ha ?"
    _out = _kk(_obj(), _cau, dict(_ctx_topic))
    check("kiem_khung: noi tiep + o doi_tuong trong -> dien tu chu de",
          bool(_out) and _out.get("doi_tuong") == TRAM_NV, _out)
    _out = _kk(_obj(tham_chieu=False), _cau, dict(_ctx_topic))
    check("kiem_khung: khong noi tiep -> khong dien", bool(_out) and not _out.get("doi_tuong"), _out)
    _out = _kk(_obj(tool="ton_kho"), _cau, dict(_ctx_topic))
    check("kiem_khung: chuyen chu de (tool khac entity) -> khong dien",
          bool(_out) and not _out.get("doi_tuong"), _out)
    _cau2 = "san luong tram han leadwire hom nay la bao nhieu ?"
    _out = _kk(_obj(doi_tuong=[{"nguyen_van": "tram han leadwire", "loai": "tram"}]), _cau2,
               dict(_ctx_topic))
    check("kiem_khung: cau tu ten doi_tuong -> giu nguyen, khong dien de",
          bool(_out) and _out.get("doi_tuong") == TRAM_NV, _out)
except Exception as e:  # noqa: BLE001
    check("kiem_khung chay duoc cho muc 9", False, "%s: %s" % (type(e).__name__, e))

print("B12_VET_V4: %d/%d ca dung" % (total - fails, total))
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
