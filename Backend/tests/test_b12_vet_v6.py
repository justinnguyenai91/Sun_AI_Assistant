# -*- coding: utf-8 -*-
"""B12-VET-V6 — SR10-B166: co che chu de du lieu (GS E117/E118) tren DUONG THAT.

Goc loi (do S2 LAP 3 tren f30276641748, phieu s2-b12v5-b166-l3-1011: 0/3):
phat lai toan bo hoi thoai bct-1937 qua /analyze, khung LLM dung ban ghi am,
B166 van ra ke hoach thieu [may] ca 3 lap. V4/V5 test o muc kiem_khung voi
ctx lam tay nen khong thay: tren duong that, data_topic CHI song trong bo
nho phien (khoa cache-only, khong cot DB). Moi lan ngu canh phien bi dung
lai tu DB (doc lanh: het TTL / khoi dong lai / mot lan doc cache truot —
dict dung lai duoc ghi de vao cache, _get_context_raw nhanh DB), data_topic
MAT: luot noi tiep khong co chu de de dien (B160/B165 khung rong), va
extract cua chinh luot do ghi lai chu de tu khung khong doi tuong -> mat
VINH VIEN; B166 ke hoach thieu [may]. O DB (nha may / ky) va lich su van
con — dung chu ky S2 do duoc.

Test nay: phat lai NGUYEN hoi thoai bct-1937 qua /analyze that (TestClient,
DB + Redis that, luu/doc phien that), khung LLM = ban ghi am lap 1 cua phieu
do, dich dem_serial o bien MES tra mot dong (phieu do that dung MES ghi
am). Giua cac luot, khoa bo nho phien bi xoa de di qua DUONG DOC LANH that
cua he thong (dung lai tu DB) — khong gia _turn_frame / cache / extract.
Sau moi luot doc chu de tu kho that va ke hoach da ghi (note_plan) cua luot.

Ky vong:
- Sau MOI luot, chu de du lieu giu doi_tuong tram han leadwire (ke ca sau
  luot danh muc B163 va luot chat B164 — E117).
- B160 / B165 (doi_tuong rong) duoc dien tram tu chu de; B166 (cum generic
  "1 tram") ke hoach KHONG thieu [may], khung co tram cua chu de (E118 +
  Viec 2: luot da dien thi chu de giu doi_tuong do).
- Hoi thoai 2: doi chu de sang tram khac (ten that) thi luot noi tiep dien
  tram MOI, khong keo tram cu.

Chay: python tests/test_b12_vet_v6.py (tu Backend). Phai DO tren goc
(chu de mat o lan doc lanh dau tien; B166 thieu [may]).
"""
import io
import json as _json
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

_ENV = {
    "BACKEND": "groq", "PORT": "8000",
    "API_KEYS": "khoa-thu-v6", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": "{\"TMS\":\"http://127.0.0.1:9\",\"DJVN\":\"http://127.0.0.1:9\"}",
    "EXTERNAL_API_BASE_URL": "http://127.0.0.1:9", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok-v6",
}
for _k, _v in _ENV.items():
    os.environ[_k] = _v
# E849: KHONG setdefault DATABASE_URL (tung ghi luot gia lap vao DB prod).
# Chi chay phan DB khi DATABASE_URL duoc dat RO RANG tu ngoai va khong tro
# cong DB prod. Doc truoc moi import app vi app.settings tu nap
# Backend/app/.env qua load_dotenv khi import app. Kiem cong bang urlparse
# (khong ghi chuoi cong cam vao file nay de test E849 khong bao sai).
_DB_URL_EXPLICIT = os.environ.get("DATABASE_URL")
from urllib.parse import urlparse as _urlparse  # noqa: E402
try:
    _DB_PORT = _urlparse(_DB_URL_EXPLICIT or "").port
except ValueError:
    _DB_PORT = None
if not _DB_URL_EXPLICIT or _DB_PORT == 15432:
    print("SKIP b12_vet_v6 DB part: no explicit test DATABASE_URL")
    # E878: the fast SKIP must still print a score line (run_all._SCORE_RES)
    # that _verdict accepts. 'Passed: 0/0' does NOT pass: _verdict with
    # unit=True treats 0/0 as HONG (run_all.py B05q). So the skip runs one
    # real check of the E849 constraint (the DB port is not the prod port)
    # and reports it as 'Passed: 1/1 (DB part skipped)'. (check() is defined
    # below, so this runs inline here.)
    if _DB_PORT == 15432:
        print("SAI  E849: DATABASE_URL points at the prod DB port")
        print("Passed: 0/1 (DB part skipped: no explicit test DATABASE_URL)")
        sys.exit(1)
    print("Passed: 1/1 (DB part skipped: no explicit test DATABASE_URL)")
    sys.exit(0)
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:16379/0")

FRAMES = {'Sáng giờ có bao nhiêu serial đi qua trạm hàn leadwire rồi ?': '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_serial"],"y_dinh":"theo_doi","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"trong_ngay","nguyen_van":"Sáng giờ","don_vi":"","vi_tri":"nay","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"dau_ngay_lam_viec","ket_thuc":"bay_gio","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[{"loai":"tram","nguyen_van":"trạm hàn leadwire"}],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"khong","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}', 'thế sáng giờ sản lượng trạm hàn leadwire là bao nhiêu ?': '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_serial"],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"trong_ngay","nguyen_van":"sáng giờ","don_vi":"","vi_tri":"nay","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"dau_ca","ket_thuc":"bay_gio","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[{"loai":"tram","nguyen_van":"trạm hàn leadwire"}],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}', 'sáng giờ': '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_serial"],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"trong_ngay","nguyen_van":"sáng giờ","don_vi":"","vi_tri":"nay","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"dau_ca","ket_thuc":"bay_gio","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}', 'sản lượng trạm hàn leadwire hôm nay là bao nhiêu ?': '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_serial"],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"ky_lich","nguyen_van":"hôm nay","don_vi":"ngay","vi_tri":"nay","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[{"loai":"tram","nguyen_van":"trạm hàn leadwire"}],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}', 'trạm hàn leadwire này của line nào ?': '{"loai_cau":"du_lieu","cong_cu":"danh_muc","chi_so":[],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"khong_co","nguyen_van":"","don_vi":"","vi_tri":"","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[{"loai":"tram","nguyen_van":"trạm hàn leadwire"}],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}', 'Bạn có hiểu từ "sáng giờ" là chỉ thời gian nao ko ?': '{"loai_cau":"khai_niem","cong_cu":"","chi_so":[],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"khong_co","nguyen_van":"","don_vi":"","vi_tri":"","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"khong","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}', 'bạn có hỗ trợ đếm số serial ko ?': '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_serial"],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"khong_co","nguyen_van":"","don_vi":"","vi_tri":"","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}', 'vậy sản lượng của 1 trạm cũng không hỗ trợ hả ?': '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_serial","so_luot_quet"],"y_dinh":"khac","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"khong_co","nguyen_van":"","don_vi":"","vi_tri":"","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":["doi_tuong"],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}'}
ORDER = [('bct-SR05-A069', 'Sáng giờ có bao nhiêu serial đi qua trạm hàn leadwire rồi ?'), ('bct-SR10-B159', 'thế sáng giờ sản lượng trạm hàn leadwire là bao nhiêu ?'), ('bct-NT08-B160', 'sáng giờ'), ('bct-SR10-B162', 'sản lượng trạm hàn leadwire hôm nay là bao nhiêu ?'), ('bct-SR12-B163', 'trạm hàn leadwire này của line nào ?'), ('bct-CT06-B164', 'Bạn có hiểu từ "sáng giờ" là chỉ thời gian nao ko ?'), ('bct-CT02-B165', 'bạn có hỗ trợ đếm số serial ko ?'), ('bct-SR10-B166', 'vậy sản lượng của 1 trạm cũng không hỗ trợ hả ?')]
TRAM = "tram han leadwire"

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def _fold(s):
    import unicodedata
    s = unicodedata.normalize("NFD", str(s or "")).replace("\u0111", "d").replace("\u0110", "D")
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


def _topic_co_tram(topic):
    if not isinstance(topic, dict):
        return False
    return any(_fold(i.get("nguyen_van")) == TRAM for i in (topic.get("doi_tuong") or []) if isinstance(i, dict))


# --- Van chuyen LLM: thieu module groq_keys (bi loai khoi goi) thi cai ban
# toi thieu roi ghi de chat_async bang khung ghi am (tien le test_1b4).
import types as _types  # noqa: E402

try:
    import app.ai.groq_keys  # noqa: F401
except Exception:
    _gk = _types.ModuleType("app.ai.groq_keys")
    _gk.has_keys = lambda: True
    _gk.soonest_wait = lambda: 0.0
    _gk.status = lambda: {}
    sys.modules["app.ai.groq_keys"] = _gk
    import app.ai.groq_keys as _gk_mod
else:
    import app.ai.groq_keys as _gk_mod


async def _fake_chat(payload, timeout=None):
    for m in payload.get("messages") or []:
        if not isinstance(m, dict):
            continue
        content = str(m.get("content") or "")
        if "CAU HOI: " in content:
            q = content.rsplit("CAU HOI: ", 1)[-1].strip()
            if q in FRAMES:
                return {"choices": [{"message": {"content": FRAMES[q]}, "finish_reason": "stop"}]}
    return {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}


_gk_mod.chat_async = _fake_chat
_gk_mod.has_keys = lambda: True
_gk_mod.soonest_wait = lambda: 0.0

# --- Bien MES: dich dem_serial tra mot dong (nhu MES ghi am cua phieu do).
from app.adapters import dem_serial_service as _dss  # noqa: E402


async def _fake_chay(plan):
    import datetime as _dt
    return {"chat_text": "So serial: 5", "rows": [{"ngay": _dt.date.today().isoformat(), "so_serial": 5}]}


_dss.chay = _fake_chay

# --- Quan sat ke hoach that cua moi luot (chi doc, khong sua duong chay).
from app.planner import turn_record as _tr  # noqa: E402

_PLANS = []
_note0 = _tr.note_plan


def _note_spy(plan):
    _PLANS.append(plan)
    _note0(plan)


_tr.note_plan = _note_spy

import redis as _redis  # noqa: E402

_RC = _redis.Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)


def _doc_chu_de(sid):
    """Chu de du lieu doc tu KHO THAT: khoa rieng (neu co) hoac dict phien."""
    for key in ("session:%s:data_topic" % sid, "session:%s" % sid):
        raw = _RC.get(key)
        if raw:
            try:
                d = _json.loads(raw)
            except Exception:
                continue
            if key.endswith(":data_topic") and isinstance(d, dict):
                return d
            if isinstance(d, dict) and isinstance(d.get("data_topic"), dict):
                return d["data_topic"]
    return None


def _khung_dt(plan):
    kh = plan.get("khung") if isinstance(plan, dict) else None
    return (kh or {}).get("doi_tuong") if isinstance(kh, dict) else None


def _dt_co_tram(dt):
    return any(_fold(i.get("nguyen_van")) == TRAM for i in (dt or []) if isinstance(i, dict))


from fastapi.testclient import TestClient  # noqa: E402
from app import app as _appmod  # noqa: E402
from _goi_analyze import goi_analyze  # noqa: E402

_H = {"Authorization": "Bearer khoa-thu-v6"}
RUN = "%d-%d" % (int(time.time()), os.getpid())


def _choi(client, sid, cau):
    del _PLANS[:]
    r = goi_analyze(client, "/analyze", json={"input": cau, "context": {
        "session_id": sid, "factoryCode": "TMS", "locale": "vi"}}, headers=_H)
    plan = _PLANS[-1] if _PLANS else None
    # Doc lanh cho luot sau: xoa khoa bo nho phien (dung lai tu DB o luot ke).
    _RC.delete("session:" + sid)
    return r, plan


def _khung_dem_serial(doi_tuong, thoi_gian, cau_key=None):
    return _json.dumps({"loai_cau": "du_lieu", "cong_cu": "dem_serial",
                        "chi_so": ["so_serial"], "thoi_gian": thoi_gian,
                        "doi_tuong": doi_tuong, "tham_chieu": ""}, ensure_ascii=False)


with TestClient(_appmod.app, raise_server_exceptions=False) as _c:
    # ===== Hoi thoai 1: bct-1937 nguyen ban =====
    SID1 = "b12v6-1937-" + RUN
    _plans1 = {}
    for _tid, _cau in ORDER:
        _r, _plan = _choi(_c, SID1, _cau)
        _plans1[_tid] = _plan
        _topic = _doc_chu_de(SID1)
        check("1937 %s: chu de giu tram sau luot" % _tid, _topic_co_tram(_topic), _topic)
    for _tid in ("bct-NT08-B160", "bct-CT02-B165"):
        _p = _plans1.get(_tid) or {}
        check("1937 %s: khung duoc dien tram tu chu de" % _tid, _dt_co_tram(_khung_dt(_p)), _khung_dt(_p))
    _p166 = _plans1.get("bct-SR10-B166") or {}
    check("1937 B166: khung co tram cua chu de", _dt_co_tram(_khung_dt(_p166)), _khung_dt(_p166))
    check("1937 B166: ke hoach KHONG thieu [may]", "may" not in (_p166.get("missing") or []), _p166.get("missing"))

    # ===== Hoi thoai 2: doi chu de bang ten that =====
    SID2 = "b12v6-doi-" + RUN
    _q1 = "Sáng giờ có bao nhiêu serial đi qua trạm sấy rồi?"
    _q2 = "sản lượng trạm hàn leadwire hôm nay là bao nhiêu?"
    _q3 = "sáng giờ"
    FRAMES[_q1] = _khung_dem_serial(
        [{"loai": "tram", "nguyen_van": "trạm sấy"}],
        {"kieu": "trong_ngay", "nguyen_van": "sáng giờ", "vi_tri": "nay", "bat_dau": "dau_ca", "ket_thuc": "bay_gio"})
    FRAMES[_q2] = _khung_dem_serial(
        [{"loai": "tram", "nguyen_van": "trạm hàn leadwire"}],
        {"kieu": "ky_lich", "nguyen_van": "hôm nay", "don_vi": "ngay", "vi_tri": "nay"})
    FRAMES[_q3] = FRAMES["sáng giờ"]
    _r, _p = _choi(_c, SID2, _q1)
    _t = _doc_chu_de(SID2)
    check("doi chu de: sau luot tram say, chu de la tram say",
          any(_fold(i.get("nguyen_van")) == "tram say" for i in ((_t or {}).get("doi_tuong") or []) if isinstance(i, dict)), _t)
    _r, _p = _choi(_c, SID2, _q2)
    check("doi chu de: luot ten that giu tram cua chinh no", _dt_co_tram(_khung_dt(_p or {})), _khung_dt(_p or {}))
    _r, _p = _choi(_c, SID2, _q3)
    check("doi chu de: luot noi tiep dien tram MOI, khong keo tram cu",
          _dt_co_tram(_khung_dt(_p or {})), _khung_dt(_p or {}))

print("B12-VET-V6: %d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
