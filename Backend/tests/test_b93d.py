# -*- coding: utf-8 -*-
"""B93d — thong diep loi quyen MES khong mang than tra loi / query / tham so (token co the bi MES / proxy lap lai).

Goc: moi adapter (mes_api_adapter, wh, oee, supply) tu dung MesAuthError.detail = statusCode HOAC resp.text[:120]
-> token / phien proxy / URL co query trong than vao thong diep loi -> log, chat_text nhanh mes_unauthorized, tin luu
DB, lich su, warnings da nha may. Sua: MOT cho dung loi quyen mes_gateway.loi_quyen (endpoint bo query, detail = ma
MES co cau truc hoac ma HTTP, phan loai FeatureCode tinh tu than roi bo than).

A. Don vi: ma_loi_mes / loi_quyen / la_loi_cau_hinh (phan loai y het cong thuc cu tren moi kieu than).
B. Probe _b93d_hanh_vi.py tren cay hien tai: /analyze that x 401/403/601 x 8 kieu than lap bi mat x token nguoi hoi /
   dich vu x san luong / OEE x vi/en + 404/500/200-hong; goi thang mes_api_adapter / wh / oee / supply / gateway.
   4 bi mat (token dich vu, token nguoi hoi, phien proxy khong ai biet, token trong query / tham so) KHONG o log (moi
   muc, ke ca DEBUG), payload, tin luu, meter, lich su, thong diep loi adapter. Nhanh FeatureCode giu nguyen.
C. So voi e032142 (git archive vao mkdtemp): http / error / error_code meter y het moi ca; chat_text + tin luu y het
   o nhanh no_permission va FeatureCode; nhanh token dich vu chi khac dung phan "(detail)" (than tho -> ma).
D. Tai hien tren e032142: bi mat lot vao tin luu / payload / log / lich su / thong diep loi adapter.
E. Dot bien (ban sao Backend trong mkdtemp): moi dot bien phai lam bo nay do.
Chay:  python tests/test_b93d.py   (tu thu muc Backend).
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CAY = os.environ.get("B93D_CAY") or BACKEND
DOT_BIEN_CON = bool(os.environ.get("B93D_CAY"))
sys.path.insert(0, CAY)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
PY = sys.executable
GOC = "e032142"
PROBE = os.path.join(BACKEND, "tests", "_b93d_hanh_vi.py")
BI_MAT = ("TOK-SVC-b93d-dich-vu-bi-mat", "TOK-USER-b93d-nguoi-hoi-bi-mat", "PROXYSESS-b93d-khong-ai-biet",
          "URLTOK-b93d-trong-query", "QTOK-b93d-base-url-access-token")

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:400])


def co_bi_mat(s):
    return [b for b in BI_MAT if b in s]


# ================================================================ A. don vi
import httpx  # noqa: E402

from app.adapters import errors, mes_api_adapter, mes_gateway as mg  # noqa: E402

sys.path.insert(0, os.path.join(BACKEND, "tests"))
import _b93d_hanh_vi as P  # noqa: E402
from _khung_chung import sign_in_sentence, swap_sentence  # noqa: E402  HF-B1: intentional sign-in sentence

URL_Q = "http://mes-a.invalid/api/rest/v1/report/production?token=%s&from=1#frag" % BI_MAT[3]


def _cu_detail(resp):
    """Cong thuc detail cua e032142 (chep lai de so phan loai, khong dung trong ma)."""
    try:
        d = (json.loads(resp.text) or {}).get("statusCode") or resp.text[:120]
    except Exception:
        d = (resp.text or "")[:120]
    return str(d or resp.status_code)


for st in (401, 403, 601):
    for kieu in P.THAN_QUYEN:
        b = P.than_quyen(kieu, "Bearer " + BI_MAT[0], URL_Q)
        than = b["text"] if "text" in b else json.dumps(b["json"])
        for r in (mg.CachedResponse(st, than, url=URL_Q), httpx.Response(st, text=than)):
            e = mg.loi_quyen(r, URL_Q)
            ten = "A %d %s %s" % (st, kieu, type(r).__name__)
            check(ten + ": la MesAuthError dung status", isinstance(e, errors.MesAuthError) and e.status == st,
                  (type(e), e.status))
            for nhan, gt in (("str", str(e)), ("repr", repr(e)), ("args", repr(e.args)), ("detail", e.detail),
                             ("endpoint", e.endpoint)):
                check(ten + ": %s khong bi mat" % nhan, not co_bi_mat(gt), gt)
            check(ten + ": endpoint bo query + fragment", e.endpoint == URL_Q.split("?")[0], e.endpoint)
            mong = {"jsc": "unauthorized_invalid_token", "fcsc": "unauthorized_missing_feature_code"}.get(kieu, str(st))
            check(ten + ": detail = ma co cau truc hoac ma HTTP", e.detail == mong, e.detail)
            cu = errors.MesAuthError("/x", _cu_detail(r), status=st)
            check(ten + ": phan loai FeatureCode y het cong thuc cu", errors.la_loi_cau_hinh(e) == errors.la_loi_cau_hinh(cu),
                  (errors.la_loi_cau_hinh(e), cu.detail[:80]))
            check(ten + ": la_loi_token khong doi", errors.la_loi_token(e) == errors.la_loi_token(cu))
        # mes_api_adapter._raise_if_auth: endpoint tu URL co query
        try:
            mes_api_adapter._raise_if_auth(mg.CachedResponse(st, than), URL_Q)
            check("A _raise_if_auth %d %s: phai nem" % (st, kieu), False)
        except errors.MesAuthError as e:
            check("A _raise_if_auth %d %s: endpoint /report/production, khong bi mat" % (st, kieu),
                  e.endpoint == "/report/production" and not co_bi_mat(str(e)), str(e))
for sc, mong in ((401, "401"), ("unauthorized_invalid_token", "unauthorized_invalid_token"), ("FORBIDDEN", "FORBIDDEN"),
                 (" forbidden ", "forbidden"), ("x" * 64, "x" * 64), ("x" * 65, None), ("Bearer abc", None),
                 ("eyJh.eyJz.sig", None), ("<html>", None), ("", None), (True, None), (None, None), ([1], None),
                 ("lỗi", None)):
    got = mg.ma_loi_mes(httpx.Response(401, json={"statusCode": sc}))
    check("A ma_loi_mes(statusCode=%r) -> %r" % (sc, mong), got == mong, got)
for than in ("401 " + BI_MAT[0], "[1, 2]", '"chuoi"', "0", "", "{}"):
    got = mg.ma_loi_mes(httpx.Response(401, text=than))
    check("A ma_loi_mes(than=%r) -> None (khong lay nguyen than)" % than[:20], got is None, got)
# Loi dung tay (khong qua gateway) giu phan loai theo detail nhu cu
check("A MesAuthError tay: feature_code -> cau hinh",
      errors.la_loi_cau_hinh(errors.MesAuthError("/x", "unauthorized_missing_feature_code", status=601)))
check("A MesAuthError tay: invalid_token -> khong cau hinh",
      not errors.la_loi_cau_hinh(errors.MesAuthError("/x", "unauthorized_invalid_token", status=601)))
check("A TokenHong khong doi", errors.la_loi_token(__import__("app.adapters.mes_token", fromlist=["x"]).TokenHong("t")))


# ================================================================ B. probe cay hien tai
def probe(cay):
    r = subprocess.run([PY, os.path.join(cay, "tests", "_b93d_hanh_vi.py"), cay], cwd=cay, capture_output=True,
                       text=True, timeout=900)
    m = re.search(r"^KQ=(.*)$", r.stdout, re.M)
    if not m:
        print("PROBE HONG", r.returncode, r.stdout[-600:], r.stderr[-1500:])
        return None
    return json.loads(m.group(1))


def _error_code(v):
    out = []
    for x in v["meter"]:
        try:
            d = json.loads(x)
        except ValueError:
            continue
        if isinstance(d, dict) and "error_code" in d:
            out.append(d.get("error_code"))
    return out


FC = {"vi": "Sun đang gọi MES sai cấu hình FeatureCode", "en": "Sun called the MES with a wrong FeatureCode"}
kq = probe(CAY)
check("B probe chay duoc", kq is not None)
if kq:
    K, DV, L = kq["kq"], kq["dv"], kq["log"]
    check("B so ca /analyze", len(K) == len(P.ca_analyze()), len(K))
    check("B log co noi dung (muc DEBUG da bat)", "DEBUG" in L and "MES returned non-200" in L, len(L))
    check("B log khong bi mat (moi muc)", not co_bi_mat(L), [x[:200] for x in L.splitlines() if co_bi_mat(x)][:3])
    for ten, v in sorted(K.items()):
        check("B %s: HTTP 200" % ten, v["http"] == 200, v["http"])
        for nhan in ("raw", "luu", "meter", "lich_su"):
            s = v[nhan] if isinstance(v[nhan], str) else json.dumps(v[nhan], ensure_ascii=False)
            check("B %s: %s khong bi mat" % (ten, nhan), not co_bi_mat(s), co_bi_mat(s))
        if "_svc_" in ten:
            # B111: khong mesToken -> khong co che do dich vu, chi bao can dang nhap MES
            check("B %s: khong token -> mes_login_required (B111)" % ten, v["error"] == "mes_login_required", v["error"])
            continue
        if ten.startswith("q"):
            st, kieu, ai, loai, loc = ten[1:].split("_")
            if kieu.startswith("fc"):
                check("B %s: FeatureCode -> mes_unauthorized cau cau hinh" % ten,
                      v["error"] == "mes_unauthorized" and v["chat_text"].startswith(FC[loc]), (v["error"], v["chat_text"][:80]))
            else:
                check("B %s: nhanh quyen dung" % ten,
                      v["error"] == ("no_permission" if ai == "user" else "mes_unauthorized"), v["error"])
    check("B so ca goi thang adapter", len(DV) >= 100, len(DV))
    for ten, d in sorted(DV.items()):
        check("B dv %s: co nem loi" % ten, d.get("lop") != "khong nem", d)
        check("B dv %s: thong diep loi khong bi mat" % ten, not co_bi_mat(json.dumps(d, ensure_ascii=False)),
              {k: d.get(k) for k in ("str", "endpoint", "req_url")})
        if ten.split("_")[0] in ("wh", "oee", "supply") or ten.startswith(("ad_401", "ad_403", "ad_601")):
            kieu = ten.split("_")[-1]
            check("B dv %s: MesAuthError, phan loai FeatureCode giu" % ten,
                  d.get("lop") == "MesAuthError" and d.get("cau_hinh") == kieu.startswith("fc"), (d.get("lop"), d.get("cau_hinh")))

# ================================================================ F. quet cau hinh: moi logger.* trong module MES
import _quet_log_mes as Q  # noqa: E402

for m in Q.MODULES:
    vp = Q.vi_pham(os.path.join(CAY, m))
    check("F %s: khong lenh log nao dua url / params / payload / than / str(e) tho vao log" % m, not vp, vp[:5])
# Bo quet phai bat duoc dung kieu loi (mau tu e032142 va tu tester BAI 46), tren ma nguon gia
_MAU = {
    "base URL f-string": 'def f(self):\n    base = self._factory_base_urls.get("TMS")\n    logger.info(f"base {base}")\n',
    "url + params + payload": 'def f(url, params, payload):\n    logger.debug("MES %s %s %s", url, params, payload)\n',
    "resp.text": 'async def f(u):\n    r = await mes_gateway.request("GET", u)\n    logger.warning("x %s", r.text)\n',
    "str(e)": 'def f():\n    try:\n        g()\n    except Exception as e:\n        logger.warning("x %s", e)\n',
    "f-string e": 'def f():\n    try:\n        g()\n    except Exception as e:\n        logger.warning(f"x {e}")\n',
    "env URL": 'def f():\n    u = os.getenv("EXTERNAL_API_BASE_URL")\n    logger.info("u=%s", u)\n',
    "url.rsplit": 'def f(url):\n    logger.info("x %s", url.rsplit("/", 1)[-1])\n',
    "closure": 'def f(url):\n    def g():\n        logger.info("x %s", url)\n    return g\n',
    "headers": 'def f(headers):\n    logger.debug("h=%s", headers)\n',
}
_SACH = {
    "log_an_toan": 'def f(url, params):\n    logger.debug("x %s", mes_gateway.log_an_toan(url, params=params))\n',
    "type(e)": 'def f():\n    try:\n        g()\n    except Exception as e:\n        logger.warning("x %s", type(e).__name__)\n',
    "%d tu than": 'async def f(u):\n    r = await mes_gateway.request("GET", u)\n    logger.info("n=%d", r.json()["n"])\n',
    "status_code": 'async def f(u):\n    r = await mes_gateway.request("GET", u)\n    logger.info("st=%s", r.status_code)\n',
    "ten khoa": 'def f(params):\n    logger.info("k=%s", sorted(params))\n',
}
_tmpq = tempfile.mkdtemp(prefix="sun_b93d_quet_")
try:
    for ds, mong in ((_MAU, True), (_SACH, False)):
        for ten, src in ds.items():
            fp = os.path.join(_tmpq, "m.py")
            open(fp, "w", encoding="utf-8").write(src)
            check("F bo quet: mau '%s' -> %s" % (ten, "bat" if mong else "khong bat"), bool(Q.vi_pham(fp)) == mong,
                  Q.vi_pham(fp))
finally:
    shutil.rmtree(_tmpq, ignore_errors=True)

# ================================================================ C/D. so voi + tai hien tren e032142
if not DOT_BIEN_CON and kq:
    tmp = tempfile.mkdtemp(prefix="sun_b93d_goc_")
    try:
        cay_goc = os.path.join(tmp, "Backend")
        os.mkdir(cay_goc)
        ar = subprocess.run("git -C %s archive %s:Backend | tar -x -C %s" % (os.path.dirname(BACKEND), GOC, cay_goc),
                            shell=True, capture_output=True, text=True)
        check("C git archive %s" % GOC, ar.returncode == 0 and os.path.isdir(os.path.join(cay_goc, "app")), ar.stderr)
        shutil.copy(PROBE, os.path.join(cay_goc, "tests"))
        # B111-t1: probe import helper _goi_analyze (ban goc chua co) -> chep kem helper
        shutil.copy(os.path.join(BACKEND, "tests", "_goi_analyze.py"), os.path.join(cay_goc, "tests"))
        # E158 V2: probe V1 imports _fake_selector + _mig_plan, which the e032142 tree
        # does not have yet -> without these copies the probe crashes on import and
        # section C reports only "C probe chay duoc tren e032142 -> None".
        for _h in ("_fake_selector.py", "_mig_plan.py"):
            shutil.copy(os.path.join(BACKEND, "tests", _h), os.path.join(cay_goc, "tests"))
        g = probe(cay_goc)
        check("C probe chay duoc tren %s" % GOC, g is not None)
        if g:
            G = g["kq"]
            HAU = {"vi": ". Cần cấp lại token (OEE_API_TOKEN) rồi thử lại.", "en": ". Please renew OEE_API_TOKEN and retry."}
            so_y_het = so_doi = 0
            for ten, v in sorted(K.items()):
                o = G[ten]
                if "_svc_" in ten:
                    # B111: ca khong token co chu y doi hanh vi (e032142 dung token dich vu) -> khong so
                    so_doi += 1
                    continue
                check("C %s: http / error y het %s" % (ten, GOC), (v["http"], v["error"]) == (o["http"], o["error"]),
                      ((v["http"], v["error"]), (o["http"], o["error"])))
                check("C %s: error_code meter y het" % ten, _error_code(v) == _error_code(o), (_error_code(v), _error_code(o)))
                check("C %s: so tin luu y het" % ten, len(v["luu"]) == len(o["luu"]), (len(v["luu"]), len(o["luu"])))
                svc_token = ten.startswith("q") and v["error"] == "mes_unauthorized" and not ten.split("_")[1].startswith("fc")
                _p = ten.split("_")
                if _p[0] in ("q401", "q601") and _p[2] == "user" and not _p[1].startswith("fc"):
                    # HF-B1 (owner 31/10, intentional): MES 401/601 (not FeatureCode) to the user token -> fixed sign-in
                    # sentence; swap it back to GOC's sentence so everything else must still be identical
                    _new = sign_in_sentence(_p[-1])
                    check("C %s: sign-in sentence (HF-B1)" % ten, v["chat_text"] == _new and v["luu"] == [_new],
                          (v["chat_text"][:120], v["luu"][:1]))
                    v = swap_sentence(v, _new, o["chat_text"])
                if not svc_token:
                    check("C %s: chat_text + tin luu y het %s" % (ten, GOC), v["chat_text"] == o["chat_text"] and v["luu"] == o["luu"],
                          (v["chat_text"][:120], o["chat_text"][:120]))
                    so_y_het += 1
                    continue
                # Nhanh token dich vu: cau giu nguyen, chi "(detail)" doi tu than tho sang ma
                loc = ten.rsplit("_", 1)[1]
                st, kieu = ten[1:].split("_")[:2]
                moi = "unauthorized_invalid_token" if kieu == "jsc" else st
                cu = o["luu"][0] if o["luu"] else ""
                if loc == "vi":
                    dau = cu.find("token tích hợp bị từ chối (") + len("token tích hợp bị từ chối (")
                else:
                    dau = cu.find(" (", cu.find("integration token for ")) + 2
                cuoi = cu.rfind(")" + HAU[loc])
                mong = cu[:dau] + moi + cu[cuoi:]
                check("C %s: tin luu = cau %s, chi doi phan detail -> %s" % (ten, GOC, moi),
                      dau > 2 and cuoi > dau and v["luu"] == [mong], (v["luu"][:1], mong))
                check("C %s: chat_text = tin luu" % ten, v["chat_text"] == mong, v["chat_text"][:160])
                if kieu == "jsc":
                    check("C %s: statusCode chuan -> chat_text y het %s" % (ten, GOC), v["chat_text"] == o["chat_text"],
                          (v["chat_text"][:120], o["chat_text"][:120]))
                so_doi += 1
            check("C co ca y het va ca doi detail", so_y_het >= 100 and so_doi >= 40, (so_y_het, so_doi))
            # D. tai hien
            GL = g["log"]
            luu_g = json.dumps([v["luu"] for v in G.values()], ensure_ascii=False)
            raw_g = json.dumps([v["raw"] for v in G.values()], ensure_ascii=False)
            ls_g = json.dumps([v["lich_su"] for v in G.values()], ensure_ascii=False)
            dv_g = json.dumps(g["dv"], ensure_ascii=False)
            check("D %s: token dich vu lot vao tin luu DB (tai hien)" % GOC, BI_MAT[0] in luu_g)
            check("D %s: phien proxy lot vao payload tra client (tai hien)" % GOC, BI_MAT[2] in raw_g)
            check("D %s: phien proxy lot vao log (tai hien)" % GOC, BI_MAT[2] in GL)
            check("D %s: phien proxy lot vao lich su (tai hien)" % GOC, BI_MAT[2] in ls_g)
            check("D %s: token dich vu + token query lot vao thong diep loi adapter (tai hien)" % GOC,
                  BI_MAT[0] in dv_g and BI_MAT[3] in dv_g)
            vp_goc = {m: Q.vi_pham(os.path.join(cay_goc, m)) for m in Q.MODULES}
            dong_goc = json.dumps(vp_goc, ensure_ascii=False)
            check("D %s: bo quet bat log base URL / params / payload tho (tai hien, cho tester BAI 46 chi)" % GOC,
                  "Resolved base URL" in dong_goc and "payload if method" in dong_goc and "Using fallback" in dong_goc,
                  dong_goc[:300])
            check("D %s: httpx INFO in nguyen URL co access_token (tai hien)" % GOC,
                  any("httpx" in x and BI_MAT[4] in x for x in GL.splitlines()))
            for dvn in ("wh", "oee", "supply", "ad"):
                check("D %s: adapter %s mang than vao MesAuthError (tai hien)" % (GOC, dvn),
                      any(k.startswith(dvn + "_") and co_bi_mat(d.get("str", "")) for k, d in g["dv"].items()))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

# ================================================================ E. dot bien
if not DOT_BIEN_CON:
    GW, AD, ER = "app/adapters/mes_gateway.py", "app/adapters/mes_api_adapter.py", "app/adapters/errors.py"
    WH, OE, SU = "app/adapters/wh_service.py", "app/adapters/oee_service.py", "app/adapters/supply_service.py"
    DONG_DV = "raise mes_gateway.loi_quyen(resp, path)  # B93d: khong mang than MES vao thong diep loi"
    DOT_BIEN = {
        "detail lay than": (GW, "ma_loi_mes(resp) or str(status)", 'ma_loi_mes(resp) or getattr(resp, "text", "")[:120]'),
        "statusCode tu do khong loc dang ma": (GW, "    if isinstance(sc, str) and _la_ma(sc.strip()):", "    if isinstance(sc, str):"),
        "bo phan loai FeatureCode o gateway": (GW, "cau_hinh=la_ma_cau_hinh(phan_loai))", "cau_hinh=None)"),
        "la_loi_cau_hinh bo qua cau_hinh": (ER, "    if c is not None:\n        return bool(c)\n", ""),
        "mes_api_adapter tu dung loi tu than": (AD, '        raise mes_gateway.loi_quyen(resp, goc.rsplit("/api/rest/v1", 1)[-1] or goc)',
                                                '        raise MesAuthError(goc, resp.text[:120], status=resp.status_code)'),
        "wh tu dung loi tu than": (WH, DONG_DV, "raise MesAuthError(path, resp.text[:120], status=resp.status_code)"),
        "oee tu dung loi tu than": (OE, DONG_DV, "raise MesAuthError(path, resp.text[:120], status=resp.status_code)"),
        "supply tu dung loi tu than": (SU, DONG_DV, "raise MesAuthError(path, resp.text[:120], status=resp.status_code)"),
        "loi_quyen endpoint khong bo query": (GW, "    return MesAuthError(_bo_query(endpoint),", "    return MesAuthError(str(endpoint),"),
        "log base URL tho": (AD, 'fc_upper, mes_gateway.log_an_toan(base))', "fc_upper, base)"),
        "log params / payload tho": (AD, 'method, mes_gateway.log_an_toan(url, params=params),',
                                     'method, mes_gateway.log_an_toan(url, params=params), params, payload,'),
        # BAI 55 (co chu y): dong log "MES response not JSON" trong adapter da bo cung khoi except nuot loi; than
        # khong JSON nay chi con MOT cho xu ly la mes_gateway.doc_json -> dot bien tuong duong: ghi than o do.
        "log than khi khong JSON": (GW, "    except ValueError:\n        raise loi_khong_doc_duoc(",
                                    "    except ValueError:\n        logger.warning(\"MES response not JSON: %s\", "
                                    "resp.text)\n        raise loi_khong_doc_duoc("),
        "httpx INFO lai": ("app/app.py", 'logging.getLogger("httpx").setLevel(logging.WARNING)\n', ""),
    }
    for ten, (f, a, b) in DOT_BIEN.items():
        d = tempfile.mkdtemp(prefix="sun_b93d_db_")
        try:
            shutil.copytree(BACKEND, d, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("docs", "__pycache__", ".env*"))
            p = os.path.join(d, f)
            src = open(p, encoding="utf-8").read()
            if src.count(a) != 1:
                check("E dot bien %s: chuoi goc co dung 1 lan" % ten, False, src.count(a))
                continue
            open(p, "w", encoding="utf-8").write(src.replace(a, b))
            r = subprocess.run([PY, os.path.join(d, "tests", "test_b93d.py")], cwd=d, env=dict(os.environ, B93D_CAY=d),
                               capture_output=True, text=True, timeout=900)
            check("E dot bien %s -> test do" % ten, r.returncode != 0 and "SAI " in r.stdout,
                  (r.returncode, r.stdout[-300:], r.stderr[-300:]))
        finally:
            shutil.rmtree(d, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
