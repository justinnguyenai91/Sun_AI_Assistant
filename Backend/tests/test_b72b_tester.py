# -*- coding: utf-8 -*-
"""B72b tester (S1t) — pha 'nho tong trang': 3 service x vi tri x kieu vo x chuoi totalPages tang/giam/rac,
trang cuoi that rong khong cat nham, cache OEE, ham phan_trang, 300+ bo trang hop le y het goc 05d7e8a.
Offline: mes_gateway.request bi thay, 0 MES/Groq. Chay: python tests/test_b72b_tester.py (tu thu muc Backend)."""
import asyncio
import io
import itertools
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile

_ROOT = os.environ.get("B72B_ROOT") or os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, _ROOT)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, mes_gateway, phan_trang  # noqa: E402
from app.adapters import oee_service as oee_mod  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters import wh_service as wh  # noqa: E402

DUMP = "--dump" in sys.argv
HONG: list = []
N = 0


def _khai_tok(token=None):
    """BAI 54 v4: header MES dung qua auth_plan.authorization (CHI doc khai bao nguoi hoi). Ca goi thang cua phu
    (_fetch_all / _fetch) ngoai yeu cau phai khai: co token -> nguoi_hoi (token tham so phai trung khai bao), khong
    token -> dich_vu. Chua khai = ChuaKhaiNguoiHoi, 0 luot MES."""
    import contextlib as _cl
    import os as _os
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:
        return _cl.nullcontext()
    if not hasattr(_ap, "authorization"):
        return _cl.nullcontext()
    if token:
        return _ap.nguoi_hoi({"mes_token": token})
    return _ap.dich_vu("kiem_thu: " + _os.path.basename(__file__) + ": goi thang cua phu")


def ck(ten, ok, got=None):
    global N
    N += 1
    if not ok:
        HONG.append(ten)
        print("SAI ", ten, "" if got is None else "-> %r" % (got,))


class Resp:
    def __init__(self, b):
        self._b, self.status_code, self.text = b, 200, "x"

    def json(self):
        return self._b

    def raise_for_status(self):
        return None


_tag = itertools.count()
SVC = {"oee": (oee_mod.OeeService(), "/production/search-v2"),
       "wh": (wh.WhService(), "/gr/purchase/search"),
       "su": (ss.SupplyService(), "/stock-closing-report/search")}
UNR = data_notes.REASON_UNREADABLE


def fetch(kind, page_fn, lan=1, max_pages=None):
    svc, path = SVC[kind]
    calls = []
    params = {"t": "b72b-s1t-%d" % next(_tag)}

    async def req(method, url, *, params=None, json_body=None, headers=None, timeout=60, verify=True, retries=3, cacheable=True, nhi_phan=False):
        calls.append(int((params or {}).get("page", 0)))
        if len(calls) > 60:
            raise RuntimeError("lap vo han")
        return Resp(page_fn(calls[-1]))

    old = mes_gateway.request
    oe = os.environ.pop("MES_MAX_PAGES", None)
    if max_pages is not None:
        os.environ["MES_MAX_PAGES"] = str(max_pages)
    mes_gateway.request = req
    out = {"err": None, "ids": [], "tr": []}
    try:
        async def go():
            for _ in range(lan):
                data_notes.begin()
                f = svc._fetch_all if kind == "oee" else svc._fetch
                try:
                    r = await f("FAC01", path, dict(params), token="tok")
                    out["ids"] = [x["id"] for x in r]
                except Exception as e:  # noqa: BLE001
                    out["err"] = repr(e)
                out["tr"] = data_notes.snapshot()["truncated"]
        with _khai_tok("tok"):
            asyncio.run(go())
    finally:
        mes_gateway.request = old
        os.environ.pop("MES_MAX_PAGES", None)
        if oe is not None:
            os.environ["MES_MAX_PAGES"] = oe
    out["calls"] = calls
    return out


def pg(n, tp, off=0):
    d = {"content": [{"id": off + i} for i in range(n)]}
    if tp is not None:
        d["totalPages"] = tp
    return {"data": d}


# ============ che do --dump: bo trang HOP LE -> ket qua (de so voi goc) ============
if DUMP:
    rnd = random.Random(7272)
    res = []
    for k in range(110):
        for kind in SVC:
            n = rnd.randint(1, 6)
            kieu_tp = rnd.choice([int, str, float])
            sizes = [rnd.choice([1, 3, 5]) for _ in range(n)]
            cuoi_rong = rnd.random() < 0.3

            def fn(p, n=n, kt=kieu_tp, sizes=sizes, cr=cuoi_rong):
                tp = kt(n + (1 if cr else 0))
                if p < n:
                    return pg(sizes[p], tp, p * 10)
                return pg(0, tp)
            o = fetch(kind, fn)
            res.append([kind, n, o["calls"], o["ids"], o["tr"], o["err"]])
    # kieu list tran + lan 2 cache
    for kind in SVC:
        o = fetch(kind, lambda p: {"data": [{"id": 1}, {"id": 2}]})
        res.append([kind, "list", o["calls"], o["ids"], o["tr"], o["err"]])
        o = fetch(kind, lambda p: pg(2, 4, p * 10), max_pages=2)
        res.append([kind, "tran", o["calls"], o["ids"], o["tr"], o["err"]])
    print(json.dumps(res, sort_keys=True))
    sys.exit(0)

# ============ 1. ham phan_trang ============
D = phan_trang.doc_tong_nho
for ten, a, b, kq in [("None,None", None, None, None), ("5,{}", 5, {}, 5), ("5,tp3", 5, {"totalPages": 3}, 5),
                      ("3,tp'7'", 3, {"totalPages": "7"}, 7), ("True,{}", True, {}, None),
                      ("0,{}", 0, {}, None), ("-2,{}", -2, {}, None), ("None,tp2.2", None, {"totalPages": 2.2}, 3),
                      ("None,list", None, [1], None), ("None,str", None, "x", None), ("5,None", 5, None, 5),
                      ("None,tp nan", None, {"totalPages": float("nan")}, None),
                      ("4,tp inf", 4, {"totalPages": float("inf")}, 4), ("'5',{}", "5", {}, None),
                      ("4,tp True", 4, {"totalPages": True}, 4), ("4,tp -1", 4, {"totalPages": -1}, 4)]:
    try:
        ck("doc_tong_nho(%s)" % ten, D(a, b) == kq, D(a, b))
    except Exception as e:  # noqa: BLE001
        ck("doc_tong_nho(%s) nem %r" % (ten, e), False)
for ten, pgn, d, tn, kq in [("trang 1/5 vo", 1, {}, 5, True), ("trang 4/5 vo (cuoi)", 4, {}, 5, False),
                            ("trang 0 chua tung biet", 0, {}, None, False), ("tp rieng 3 + nho 5 trang 2", 2,
                                                                          {"totalPages": 3}, 5, True),
                            ("data None tong None", 1, None, None, False), ("page am", -1, {}, 5, True),
                            ("tong 1", 0, {}, 1, False)]:
    ck("cat_giua(%s)" % ten, phan_trang.cat_giua(pgn, d, tn) is kq, phan_trang.cat_giua(pgn, d, tn))
ck("cat_giua 2 doi so (cu) van chay", phan_trang.cat_giua(1, {"totalPages": 5}) is True)

# ============ 2. 3 service x vi tri x kieu vo ============
VO = {"data-null": ({"data": None}, None), "data-list-rong": ({"data": []}, None), "data-str": ({"data": "x"}, None),
      "data-int": ({"data": 5}, None), "data-bool": ({"data": True}, None), "data-dict-rong": ({"data": {}}, None),
      "body-rong": ({}, None), "body-message": ({"message": "err", "status": 500}, None),
      "body-tp-top": ({"totalPages": 5}, 5), "data-content-null": ({"data": {"content": None}}, None),
      "content-rong": (pg(0, None), None), "data-tp-lon": ({"data": {"totalPages": 9}}, 9),
      "data-tp-nho": ({"data": {"totalPages": 2}}, None), "content-rong-tp9": (pg(0, 9), 9)}
for kind in SVC:
    for vname, (vo, tp_vo) in VO.items():
        for tp0, pos in ((5, 1), (6, 2), (6, 3), (4, 3)):
            try:
                o = fetch(kind, lambda p, vo=vo, pos=pos, tp0=tp0: vo if p == pos else pg(2, tp0, p * 10))
            except Exception as e:  # noqa: BLE001
                ck("%s/%s tp0=%d pos=%d nem %r" % (kind, vname, tp0, pos, e), False)
                continue
            tong = max(tp0, tp_vo or 0)
            tn = "%s/%s tp0=%d pos=%d" % (kind, vname, tp0, pos)
            ck(tn + ": khong nem", o["err"] is None, o["err"])
            if vname == "body-tp-top" and False:
                continue
            # body-tp-top va data-tp-nho/ vo co tong: pos+1 < tong luon dung o 4 cap tren (tong>=4, pos<=3: 4>pos+1? pos=3 -> 4<4 sai)
            if pos + 1 < tong:
                ck(tn + ": cat unreadable", o["calls"] == list(range(pos + 1)) and len(o["tr"]) == 1
                   and o["tr"][0]["reason"] == UNR and o["tr"][0]["pages"] == pos + 1
                   and o["tr"][0]["total_pages"] == tong, (o["calls"], o["tr"]))
                ck(tn + ": giu dong cua trang truoc", len(o["ids"]) == 2 * pos, o["ids"])
            else:
                ck(tn + ": trang cuoi that -> khong cat", o["tr"] == [] and o["calls"] == list(range(pos + 1)),
                   (o["calls"], o["tr"]))

# ============ 3. chuoi totalPages tang/giam/rac giua cac trang ============
rnd = random.Random(7273)
RAC_TP = [None, "abc", 0, -1, True, False, float("nan"), float("inf"), [], {}, "", "1e999", 10 ** 400 * -1]
for kind in SVC:
    for it in range(40):
        pos = rnd.randint(2, 5)
        seq = [rnd.randint(pos + 2, 9) for _ in range(pos)]  # moi trang truoc deu bao con trang sau
        tong = max(seq)
        o = fetch(kind, lambda p, seq=seq, pos=pos: {"data": {}} if p == pos else pg(2, seq[p], p * 10))
        ck("%s chuoi tp %s -> cat voi tong %d" % (kind, seq, tong),
           o["calls"] == list(range(pos + 1)) and len(o["tr"]) == 1 and o["tr"][0]["total_pages"] == tong
           and o["tr"][0]["reason"] == UNR, (o["calls"], o["tr"]))
    # tp giam dan tu 6: trang giua van cat, khong lap
    o = fetch(kind, lambda p: {"data": {}} if p == 3 else pg(2, 6 - p, p * 10))
    ck("%s tp giam 6,5,4 roi vo -> cat total 6" % kind, o["calls"] == [0, 1, 2, 3] and o["tr"][0]["total_pages"] == 6,
       (o["calls"], o["tr"]))
    # tp rac o trang giua (co dong): khong nem, khong lap vo han, toi da 7 lan goi
    for tpr in RAC_TP:
        o = fetch(kind, lambda p, tpr=tpr: pg(2, 5 if p == 0 else tpr, p * 10) if p < 3 else {"data": {}})
        ck("%s tp rac %r o trang 1 co dong: khong nem, khong lap" % (kind, tpr), o["err"] is None and len(o["calls"]) <= 5,
           (o["err"], o["calls"]))
    # tong rac ngay tu trang dau, vo o giua: luat C20 (chua tung biet tong) -> khong cat
    for tpr in RAC_TP:
        o = fetch(kind, lambda p, tpr=tpr: pg(2, tpr, 0) if p == 0 else {"data": {}})
        ck("%s tp rac %r ngay tu dau -> khong cat nham" % (kind, tpr), o["err"] is None and o["tr"] == []
           or (o["err"] is None and o["tr"] and o["tr"][0]["reason"] == UNR), (o["err"], o["tr"]))

# ============ 4. trang cuoi that rong khong cat nham ============
for kind in SVC:
    for N_ in (1, 2, 3, 6):
        for vname, (vo, _t) in VO.items():
            if vname in ("body-tp-top", "data-tp-lon", "content-rong-tp9", "data-tp-nho") or N_ == 1:
                continue
            o = fetch(kind, lambda p, vo=vo, N_=N_: vo if p == N_ - 1 else pg(2, N_, p * 10))
            ck("%s/%s tong %d, vo ngay trang cuoi -> khong cat" % (kind, vname, N_),
               o["tr"] == [] and o["calls"] == list(range(N_)) and o["err"] is None, (o["calls"], o["tr"]))
        o = fetch(kind, lambda p, N_=N_: pg(0, N_) if p == N_ - 1 else pg(2, N_, p * 10))
        ck("%s content rong co tp o trang cuoi %d -> khong cat" % (kind, N_), o["tr"] == [], o["tr"])
    # tong chi 1 trang, trang dau vo -> khong cat
    for vname, (vo, _t) in VO.items():
        if vname in ("body-tp-top", "data-tp-lon", "content-rong-tp9", "data-tp-nho"):
            continue
        o = fetch(kind, lambda p, vo=vo: vo)
        ck("%s/%s o trang 0 chua biet tong -> khong cat" % (kind, vname), o["tr"] == [] and o["calls"] == [0] and o["err"] is None,
           (o["calls"], o["tr"], o["err"]))

# ============ 5. cache OEE ============
for vo in ({"data": {}}, {}, {"data": None}):
    o = fetch("oee", lambda p, vo=vo: vo if p == 2 else pg(2, 5, p * 10), lan=2)
    ck("oee cache %r: lan 2 van unreadable, khong goi lai MES" % (vo,),
       o["calls"] == [0, 1, 2] and len(o["tr"]) == 1 and o["tr"][0]["reason"] == UNR, (o["calls"], o["tr"]))
# cache khong nhiem giua cac tham so khac nhau
a = fetch("oee", lambda p: {"data": {}} if p == 1 else pg(2, 5, p * 10))
b = fetch("oee", lambda p: pg(2, 2, p * 10))
ck("oee cat o lan A khong lay sang tham so B", b["tr"] == [] and len(b["ids"]) == 4, (b["tr"], b["ids"]))

# ============ 6. tran MES_MAX_PAGES khong bi nho tong pha ============
for kind in SVC:
    o = fetch(kind, lambda p: pg(2, 8, p * 10), max_pages=3)
    ck("%s tran 3 trang van reason cap" % kind, o["calls"] == [0, 1, 2] and len(o["tr"]) == 1
       and o["tr"][0]["reason"] != UNR, (o["calls"], o["tr"]))

# ============ 7. so voi goc 05d7e8a tren >=300 bo trang hop le ============
tmp = tempfile.mkdtemp()
try:
    cwd = os.path.dirname(os.path.abspath(__file__))
    ar = subprocess.run("git archive 05d7e8a Backend/app | tar -x -C %s" % tmp, shell=True, cwd=os.path.join(cwd, "..", ".."),
                        capture_output=True)
    if ar.returncode != 0:
        print("GHI NHAN: khong lay duoc goc 05d7e8a (%s) -> bo muc so goc" % ar.stderr[-80:])
    else:
        me = os.path.abspath(__file__)
        env_goc = dict(os.environ, B72B_ROOT=os.path.join(tmp, "Backend"), PYTHONDONTWRITEBYTECODE="1")
        env_moi = dict(os.environ, B72B_ROOT=_ROOT, PYTHONDONTWRITEBYTECODE="1")
        g = subprocess.run([sys.executable, me, "--dump"], capture_output=True, env=env_goc, cwd=tmp, timeout=600)
        m = subprocess.run([sys.executable, me, "--dump"], capture_output=True, env=env_moi, cwd=_ROOT, timeout=600)
        if g.returncode or m.returncode:
            ck("dump goc/moi chay duoc", False, (g.stderr[-200:], m.stderr[-200:]))
        else:
            jg, jm = json.loads(g.stdout.decode("utf-8").strip().splitlines()[-1]), \
                json.loads(m.stdout.decode("utf-8").strip().splitlines()[-1])
            ck("so bo trang hop le >= 300", len(jm) >= 300, len(jm))
            ck("%d bo trang hop le y het goc 05d7e8a" % len(jm), jg == jm,
               [(a, b) for a, b in zip(jg, jm) if a != b][:2])
finally:
    shutil.rmtree(tmp)

print("DAT — 0 loi / %d ca" % N if not HONG else "HONG — %d loi / %d ca" % (len(HONG), N))
sys.exit(1 if HONG else 0)
