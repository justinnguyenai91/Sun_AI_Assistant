# -*- coding: utf-8 -*-
"""B102b — ngu canh phien luu o MOT diem (app.py: finally quanh planner -> context_manager.luu_ngu_canh_luot), cho MOI
cach luot ket thuc sau khi planner chot ke hoach: thanh cong, MES tra rong / hong, MES loi httpx / quyen, loi la
(RuntimeError, TimeoutError, ValueError thoat khoi buoc doc du lieu), tu choi co dinh. Reviewer cham B102 la NUA vi
chi bat 3 loai loi httpx + get_chua_co_so khong ai goi + nhanh loi khong ghi chu phien.

E2E: TestClient /analyze nhieu luot cung phien (probe tests/_b102_hanh_vi.py, MES gia o mes_gateway.request, Planner
va ContextManager THAT). Ban goc 04530792 (git archive) phai DO; dot bien phai DO. 0 Groq / MES / DB.
Chay: python tests/test_b102b.py (tu Backend). Doi ban goc bang bien B102B_GOC.
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
PROBE = os.path.join(HERE, "_b102_hanh_vi.py")
GOC = os.environ.get("B102B_GOC", "04530792")
fails = total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def chay_probe(backend, chon):
    r = subprocess.run([sys.executable, PROBE, backend, ",".join(chon)], cwd=BACKEND, capture_output=True,
                       text=True, timeout=1500)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        print("GHI CHU probe %s loi: %s" % (backend, (r.stderr or "")[-1500:]))
        return {"kq": {}, "log": ""}


NAY = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
HN = NAY.isoformat()
T2 = NAY - timedelta(days=NAY.weekday())
# 1B: the current calendar week runs from Monday to today (kieu_thoi_gian.doi_moc), not to Sunday
TUAN_NAY = (T2.isoformat(), NAY.isoformat())
TUAN_TRUOC = ((T2 - timedelta(days=7)).isoformat(), (T2 - timedelta(days=1)).isoformat())
T9 = ("2026-09-01", "2026-09-30")
HOI_KY = "khoảng thời gian nào"

# ten -> [(luot, ctx mong doi, co "chua co so" (True/False), goi MES mong doi (nha may, from, to)|None, error)]
# Luot khong ghi bang moi (loi / rong / tu choi) -> ngu canh la cua CHINH luot do + dau "chua co so" + chu phien;
# luot sau "thế còn DJVN?" -> goi MES DJVN dung ky va khong hoi lai ky.
KY_VONG = {
    # MES 599 (httpx.HTTPStatusError-loai cu) + cau goc eval H1859
    "h1859_dj": [(0, {"factory_code": "TMS", "last_time_from": HN}, True, None, "mes_http_error"),
                 (1, {"factory_code": "DJVN", "last_time_from": HN}, False, ("DJVN", HN, HN), None)],
    # RuntimeError trong adapter: tu B93 (job) loi KHONG phai httpx khong con bi nuot -> 500 internal_error, nhung van la
    # luot khong ghi bang: ke hoach da chot van luu ngu canh (finally) va dau "chua co so" o lai
    "b_runtime": [(0, {"factory_code": "TMS", "last_time_from": T9[0]}, True, None, "internal_error"),
                  (1, {"factory_code": "DJVN", "last_time_from": T9[0]}, False, ("DJVN",) + T9, None)],
    "b_timeout_asyncio": [(0, {"factory_code": "TMS", "last_time_from": HN}, True, None, "internal_error"),  # nhu b_runtime (B93)
                          (1, {"factory_code": "DJVN", "last_time_from": HN}, False, ("DJVN", HN, HN), None)],
    # du lieu hong (200 khong phai JSON) -> mes_du_lieu_hong
    "b_hong": [(0, {"factory_code": "TMS", "last_time_from": T9[0]}, True, None, "mes_du_lieu_hong"),
               (1, {"factory_code": "DJVN", "last_time_from": T9[0]}, False, ("DJVN",) + T9, None)],
    # MES tra 0 dong
    "b_rong": [(0, {"factory_code": "TMS", "last_time_from": T9[0]}, True, None, None),
               (1, {"factory_code": "DJVN", "last_time_from": T9[0]}, False, ("DJVN",) + T9, None)],
    "b_en_runtime": [(0, {"factory_code": "TMS", "last_time_from": T9[0]}, True, None, "internal_error"),
                     (1, {"factory_code": "DJVN", "last_time_from": T9[0]}, False, ("DJVN",) + T9, None)],
    "b_ko_rong": [(0, {"factory_code": "TMS", "last_time_from": T9[0]}, True, None, None),
                  (1, {"factory_code": "DJVN", "last_time_from": T9[0]}, False, ("DJVN",) + T9, None)],
    # loi la THOAT khoi planner (500 internal_error) sau khi chot ke hoach
    "b_pha_runtime": [(0, {"factory_code": "TMS", "last_time_from": T9[0]}, True, None, "internal_error"),
                      (1, {"factory_code": "DJVN", "last_time_from": T9[0]}, False, ("DJVN",) + T9, None)],
    "b_pha_value_en": [(0, {"factory_code": "TMS", "last_time_from": T9[0]}, True, None, "internal_error"),
                       (1, {"factory_code": "DJVN", "last_time_from": T9[0]}, False, ("DJVN",) + T9, None)],
    # doi ky "còn tuần trước?" gap loi la -> "thế còn DJVN?" phai o tuan truoc, khong phai tuan nay
    "b_pha_doi_ky": [(0, {"factory_code": "TMS", "last_time_from": TUAN_NAY[0]}, False, None, None),
                     (1, {"factory_code": "TMS", "last_time_from": TUAN_TRUOC[0], "last_time_to": TUAN_TRUOC[1]},
                      True, None, "internal_error"),
                     (2, {"factory_code": "DJVN", "last_time_from": TUAN_TRUOC[0]}, False,
                      ("DJVN",) + TUAN_TRUOC, None)],
    "b_doi_ky": [(0, {"factory_code": "TMS", "last_time_from": TUAN_NAY[0]}, False, None, None),
                 (1, {"factory_code": "TMS", "last_time_from": TUAN_TRUOC[0]}, True, None, "internal_error"),
                 (2, {"factory_code": "DJVN", "last_time_from": TUAN_TRUOC[0]}, False,
                  ("DJVN",) + TUAN_TRUOC, None)],
}
# luot sau 0-dong: bang cu (thang 9) con trong Redis nhung KHONG duoc ve bieu do nhu so hom nay
EXTRA = "b_rong_bd"
# B102b-loi (a, S2 11:29): luot 2 gap loi KHAI BAO nguoi hoi (TokenHong tran / boc trong RuntimeError) SAU khi chot
# ke hoach "DJVN tuan nay" -> KHONG luu ngu canh, KHONG dau chua co so: ngu canh = y het sau luot 1 (TMS thang 9).
# Ung vien BAI54: b_kb_boc (TokenHong boc trong RuntimeError) BO — luat R4 (test_bai54_v5 / quet_dong) buoc moi except
# rong re-raise LOI_KHAI_BAO truoc, nen ma app khong the boc loi khai bao; chi con dang tran.
# B111: luot gui token nguoi hoi (token hong tran) -> no_permission (truoc B111 khong token = dich vu -> mes_unauthorized)
KHAI_BAO = {"b_kb_tran": "no_permission"}
TAT_CA = list(KY_VONG) + [EXTRA] + list(KHAI_BAO)


def dat_kb(ten, kq_ten, in_sai=False):
    ls = kq_ten or []
    v0 = ls[0] if ls else {}
    v1 = ls[1] if len(ls) > 1 else {}
    c0, c1 = v0.get("ctx") or {}, v1.get("ctx") or {}
    ds = [("%s.0: luot 1 thanh cong, ngu canh TMS thang 9" % ten,
           v0.get("http") == 200 and c0.get("factory_code") == "TMS" and c0.get("last_time_from") == T9[0]),
          ("%s.1: loi khai bao tra %s (duoc %s/%s)" % (ten, KHAI_BAO[ten], v1.get("http"), v1.get("error")),
           v1.get("error") == KHAI_BAO[ten]),
          ("%s.1: da goi MES DJVN (ke hoach da chot truoc loi)" % ten, any(g[0] == "DJVN" for g in v1.get("goi") or [])),
          ("%s.1: ngu canh KHONG doi sau loi khai bao (duoc %s)" % (ten, c1), bool(c0) and c1 == c0),
          ("%s.1: khong dau chua co so (duoc %s)" % (ten, v1.get("chua_co_so")), v1.get("chua_co_so") is None)]
    if in_sai:
        for nhan, d in ds:
            check(nhan, d)
    return all(d for _, d in ds)
CHU_Y = {"b_pha_doi_ky": 1, "b_doi_ky": 1}  # luot dau tien co dau chua_co_so/chu: phan con lai xet theo bang


def dat(ten, kq_ten, in_sai=False):
    ok = True
    ls = kq_ten or []
    ds = []
    for i, ctx, co_dau, goi, err in KY_VONG[ten]:
        v = ls[i] if i < len(ls) else {}
        c = v.get("ctx") or {}
        ds.append(("%s.%d: http (duoc %s)" % (ten, i, v.get("http")), v.get("http") == (500 if err == "internal_error" else 200)))
        ds.append(("%s.%d: error %s (duoc %s)" % (ten, i, err, v.get("error")), v.get("error") == err))
        for k, gt in ctx.items():
            ds.append(("%s.%d: ctx %s = %s (duoc %s)" % (ten, i, k, gt, c.get(k)), c.get(k) == gt))
        ds.append(("%s.%d: dau chua co so = %s (duoc %s)" % (ten, i, co_dau, v.get("chua_co_so")),
                   isinstance(v.get("chua_co_so"), dict) == co_dau))
        ds.append(("%s.%d: chu phien da ghi" % (ten, i), v.get("chu") is True))
        ds.append(("%s.%d: phien_hop_le (nhanh Redis, DB bat) van True" % (ten, i), v.get("hop_le") is True))
        if goi is not None:
            fc, f, t = goi
            ds.append(("%s.%d: goi MES %s %s..%s (duoc %s)" % (ten, i, fc, f, t, (v.get("goi") or [])[:3]),
                       any(g[0] == fc and g[2] == f and g[3] == t for g in v.get("goi") or [])))
            ds.append(("%s.%d: khong hoi lai ky" % (ten, i), HOI_KY not in (v.get("chat_text") or "")))
    for nhan, d in ds:
        ok = ok and d
        if in_sai:
            check(nhan, d)
    return ok


def dat_bd(kq_ten, in_sai=False):
    ls = kq_ten or []
    v1 = ls[1] if len(ls) > 1 else {}
    v2 = ls[2] if len(ls) > 2 else {}
    ds = [("b_rong_bd.1: luot 0 dong danh dau chua co so", isinstance(v1.get("chua_co_so"), dict)),
          ("b_rong_bd.2: ve bieu do khong dung bang thang 9 cu", v2.get("chart") is False),
          ("b_rong_bd.2: dau van con (chua co bang moi)", isinstance(v2.get("chua_co_so"), dict))]
    if in_sai:
        for nhan, d in ds:
            check(nhan, d)
    return all(d for _, d in ds)


def tong(kq, in_sai=False):
    ok = all([dat(t, kq.get(t), in_sai) for t in KY_VONG])  # list: every chain reports its SAI lines, no short-circuit
    return dat_bd(kq.get(EXTRA), in_sai) and ok


# ---------------------------------------------------------------- 1. cay hien tai
out = chay_probe(BACKEND, TAT_CA)
kq = out.get("kq") or {}
check("probe tra du %d chuoi (duoc %d)" % (len(TAT_CA), len(kq)), set(kq) == set(TAT_CA))
tong(kq, in_sai=True)
for _t in KHAI_BAO:
    dat_kb(_t, kq.get(_t), in_sai=True)
check("log khong co 'Failed to save turn context'", "Failed to save turn context" not in (out.get("log") or ""))

# ---------------------------------------------------------------- 2. mot co che, khong hai
APP = os.path.join(BACKEND, "app")
nguon = {}
for d, _, fs in os.walk(APP):
    for f in fs:
        if f.endswith(".py"):
            nguon[os.path.join(d, f)] = open(os.path.join(d, f), encoding="utf-8").read()


def dem(mau, tru=()):
    return sum(s.count(mau) for p, s in nguon.items() if not p.endswith(tru))


APPPY = nguon[os.path.join(APP, "app.py")]
TRPY = nguon[os.path.join(APP, "planner", "turn_record.py")]
# 1B.4: the save point is turn_record.save (called once per turn exit by app.py _save_turn); app.py's exit helper only
# NOTES the settled plan. One definition + one call of each saver, none left in app.py.
check("extract_and_save_context: 1 dinh nghia + 1 noi goi (turn_record.save)",
      dem("extract_and_save_context(") == 2 and "await context_manager.extract_and_save_context(sid, *planner)" in TRPY)
check("set_chu_phien: ghi chu phien o turn_record.save va truoc bang moi (2 noi goi + 1 dinh nghia)",
      dem("set_chu_phien(") == 3 and "await _rc.set_chu_phien(sid, h.get(\"user_id\"), ttl=_ttl)" in TRPY
      and "await redis_cache.set_chu_phien(session_id, user_id, ttl=_ttl_c)" in APPPY)
check("app.py goi _luu_ngu_canh_luot 1 lan, trong finally, va nó chi ghi chu ke hoach (khong luu)",
      APPPY.count("await _luu_ngu_canh_luot(") == 1 and
      "        finally:\n            await _luu_ngu_canh_luot(" in APPPY and "_tr_nc.note_planner_plan(*ke_hoach)" in APPPY)
check("get_chua_co_so (ham chet) da xoa", dem("get_chua_co_so") == 0)
check("app.py khong con bat 3 loai loi de luu ngu canh", "Failed to save context after MES error" not in
      nguon[os.path.join(APP, "app.py")])

# ---------------------------------------------------------------- 3. ban goc phai do
tmp = tempfile.mkdtemp(prefix="b102b_goc_")
try:
    g = subprocess.run(["git", "-C", os.path.dirname(BACKEND), "archive", GOC, "Backend"], capture_output=True,
                       timeout=120)
    check("tao duoc ban %s de so (git archive)" % GOC, g.returncode == 0 and bool(g.stdout))
    if g.returncode == 0 and g.stdout:
        with tarfile.open(fileobj=io.BytesIO(g.stdout)) as tf:
            tf.extractall(tmp, filter="data")
        kq_cu = chay_probe(os.path.join(tmp, "Backend"), TAT_CA).get("kq") or {}
        check("ban %s tra du chuoi" % GOC, set(kq_cu) == set(TAT_CA))
        for t in KY_VONG:
            check("ban %s DO o %s" % (GOC, t), not dat(t, kq_cu.get(t)))
        check("ban %s DO o %s" % (GOC, EXTRA), not dat_bd(kq_cu.get(EXTRA)))
        # loi thoat khoi planner: ban goc KHONG luu ngu canh luot do (ctx rong)
        for t in ("b_pha_runtime", "b_pha_value_en"):
            c0 = ((kq_cu.get(t) or [{}])[0].get("ctx") or {})
            check("ban %s: %s luot loi la mat ngu canh (tai hien)" % (GOC, t), not c0.get("last_time_from"))
        c1 = ((kq_cu.get("b_pha_doi_ky") or [{}, {}, {}])[2].get("goi") or [])
        check("ban %s: b_pha_doi_ky 'thế còn DJVN' doc nham tuan nay (tai hien)" % GOC,
              any(x[2] == TUAN_NAY[0] for x in c1) and not any(x[2] == TUAN_TRUOC[0] for x in c1))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ---------------------------------------------------------------- 4. dot bien (ban sao trong mkdtemp)
CTXM = "app/planner/context_manager.py"
DOT_BIEN = {
    # retired 1B.4: "bo finally luu ngu canh", "planner khong ghi ke hoach da chot" and "chi luu khi thanh cong
    # (finally -> else)" cut the planner's NOTE; the single save (turn_record.save) still rebuilds the context from
    # the selector plan, so they no longer change behaviour. The two mutants below cut the single save itself.
    "1B: save only answers below 400": [("app/app.py",
                                         "    _rec = await _save_turn(payload, swallowed=_nuot is not None)\n",
                                         "    _rec = await _save_turn(payload, swallowed=_nuot is not None) if status < 400 else None\n")],
    "khong ghi chu phien": [("app/planner/turn_record.py",
                             "        await _rc.set_chu_phien(sid, h.get(\"user_id\"), ttl=_ttl)\n", "")],
    "khong danh dau chua co so": [(CTXM, "            await cache.danh_dau_chua_co_so(session_id, {", "            await cache.set(\"khac\", {")],
    # E932 re-anchor (F3): since the dot18 split, a bare TokenHong surfaces from the E904 wiring inside
    # _selector_turn (before note_plan / the planner finally that fed the old _luu anchors) and is decided
    # by _analyze_impl's outer handler -> _tra_loi_loi_khai_bao. The old anchors (turn_record.save's
    # declaration_error term, _luu's exc_info isinstance) are no longer decisive: removing either alone
    # leaves b_kb_tran green (measured). Each mutant below removes the same kind of guard at the line
    # that now decides it, in _analyze_impl / _tra_loi_loi_khai_bao (the functions the body calls).
    "1B: selector fallback ignores the declaration error": [("app/app.py",
                                                             "    if not isinstance(e, _mt.TokenHong):\n",
                                                             "    if True:\n")],
    "bo chan loi khai bao (a)": [("app/app.py", "        if isinstance(e, _auth_plan.LOI_KHAI_BAO):\n",
                                  "        if False:\n")],
    "khong doc loi dang bay (exc_info -> None)": [("app/app.py",
                                                   "                e, request=request, auth_api=authorization, context=_ctx_log, request_id=rid,\n",
                                                   "                None, request=request, auth_api=authorization, context=_ctx_log, request_id=rid,\n")],
}
DOT_BIEN_KB = {"bo chan loi khai bao (a)", "khong doc loi dang bay (exc_info -> None)",
               "1B: selector fallback ignores the declaration error"}
CHON_DB = ["h1859_dj", "b_hong", "b_rong", "b_pha_runtime", "b_pha_doi_ky", "b_rong_bd", "b_runtime"]
for ten_db, sua in DOT_BIEN.items():
    d = tempfile.mkdtemp(prefix="b102b_db_")
    try:
        ban = os.path.join(d, "Backend")
        shutil.copytree(BACKEND, ban, ignore=shutil.ignore_patterns("tests", ".env*", "__pycache__", "*.pyc"))
        ok = True
        for f, a, b in sua:
            p = os.path.join(ban, f)
            s = open(p, encoding="utf-8").read()
            ok = ok and s.count(a) == 1
            open(p, "w", encoding="utf-8").write(s.replace(a, b))
        check("dot bien %r: chuoi goc co dung 1 lan" % ten_db, ok)
        chon = list(KHAI_BAO) if ten_db in DOT_BIEN_KB else CHON_DB
        kq_db = chay_probe(ban, chon).get("kq") or {}
        do = [t for t in chon if not (dat_bd(kq_db.get(t)) if t == EXTRA else
                                      dat_kb(t, kq_db.get(t)) if t in KHAI_BAO else dat(t, kq_db.get(t)))]
        check("dot bien %r bi bat (%d chuoi do)" % (ten_db, len(do)), len(kq_db) == len(chon) and bool(do))
    finally:
        shutil.rmtree(d, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
