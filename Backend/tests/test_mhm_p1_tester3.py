# -*- coding: utf-8 -*-
"""MHM-P1 vong 3 — sun-tester vong 3 (22/10). Doc lap voi test_mo_hinh_mien / tester / tester2.
  1. Dau vao B hong CUNG LOP nhung KHAC ca coder: khoa la long sau, list rong, chuoi thay list, hoa/thuong, NFD/NFC,
     YAML trung khoa, nha may moi trong lr.LIVE, A thieu DJVN. Moi ca PHAI nem MoHinhMienLoi (khong KeyError/TypeError).
  2. Bat bien da mat khi bo khoa `cay`: ghi nhan hanh vi that (INFO), khong lam do.
  3. KG_TREE/KG_RELS sinh ra == b10e6904 (git archive) — so sanh that.
  4. Dau-cuoi: cau chat -> /analyze (TestClient, MES + LLM gia) voi B moi; B hong trong ban sao khong tra loi bia.
Moi file ghi vao mkdtemp cua chinh test."""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unicodedata

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
REPO = os.path.dirname(BACKEND)
sys.path.insert(0, BACKEND)
from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
from app.dw import mo_hinh_mien as mhm  # noqa: E402

fails = 0
total = 0


def check(name, cond, chi_tiet=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, chi_tiet)


tmp = tempfile.mkdtemp(prefix="mhm_t3_")
B0 = yaml.safe_load(open(mhm.DUONG_B, encoding="utf-8"))
A0 = json.load(open(mhm.DUONG_A, encoding="utf-8"))
_n = [0]


def thu(sua_b=None, sua_a=None, live=None, raw=None):
    """-> ('ok', b) | ('loi', msg) | ('KHAC', repr)  (KHAC = ngoai le khong phai MoHinhMienLoi = lo)."""
    _n[0] += 1
    b, a = copy.deepcopy(B0), copy.deepcopy(A0)
    if sua_b:
        sua_b(b)
    if sua_a:
        sua_a(a)
    jb, ja = os.path.join(tmp, "b%d.yaml" % _n[0]), os.path.join(tmp, "a%d.json" % _n[0])
    with open(jb, "w", encoding="utf-8") as f:
        f.write(raw if raw is not None else yaml.safe_dump(b, allow_unicode=True))
    with open(ja, "w", encoding="utf-8") as f:
        json.dump(a, f)
    cu = lr.LIVE
    if live is not None:
        lr.LIVE = live
    try:
        return "ok", mhm.nap_b(jb, ja)
    except mhm.MoHinhMienLoi as e:
        return "loi", str(e)
    except BaseException as e:  # noqa: BLE001
        return "KHAC", "%s: %s" % (type(e).__name__, e)
    finally:
        lr.LIVE = cu


def phai_loi(ten, mong, **kw):
    kq, msg = thu(**kw)
    check("%s -> MoHinhMienLoi" % ten, kq == "loi", (kq, str(msg)[:200]))
    if kq == "loi" and mong:
        check("%s: thong bao nhac %r" % (ten, mong), mong in msg, msg[:300])


def lu(d, ma):
    return [x for x in d["luat"] if x["ma"] == ma][0]


try:
    check("B goc nap duoc", thu()[0] == "ok", thu())

    # ---- 1. Dau vao hong (KHAC ca coder) ----
    phai_loi("khoa la long sau kg.la_cuoi.process.cot_x", "cot_x", sua_b=lambda d: d["kg"]["la_cuoi"]["process"].update(cot_x=1))
    phai_loi("khoa la long sau luat[L4].truc.lich.mua", "mua", sua_b=lambda d: lu(d, "L4")["truc"]["lich"].update(mua=[1]))
    phai_loi("khoa la o phan tu ten_loai.bin", "ten_zh", sua_b=lambda d: d["ten_loai"]["bin"].update(ten_zh=["x"]))
    phai_loi("khoa la o gop_len_cha", "them", sua_b=lambda d: d["gop_len_cha"].update(them="x"))
    phai_loi("list rong vai_tro_canh.phan_loai", "phan_loai", sua_b=lambda d: d["vai_tro_canh"].update(phan_loai=[]))
    phai_loi("list rong chi_so.san_luong.cap_thap_nhat", "cap_thap_nhat", sua_b=lambda d: d["chi_so"]["san_luong"].update(cap_thap_nhat=[]))
    phai_loi("list rong hq.ten_en", "ten_en", sua_b=lambda d: d["hq"].update(ten_en=[]))
    phai_loi("list rong ten_loai.line.ten_ko", "ten_ko", sua_b=lambda d: d["ten_loai"]["line"].update(ten_ko=[]))
    phai_loi("chuoi thay list hq.ten_vi", "ten_vi", sua_b=lambda d: d["hq"].update(ten_vi="toàn công ty"))
    phai_loi("chuoi thay list luat.L6.cap", "cap", sua_b=lambda d: lu(d, "L6").update(cap="line"))
    phai_loi("chuoi thay list kg.la_cuoi.work_station.va_khong_co", "va_khong_co",
             sua_b=lambda d: d["kg"]["la_cuoi"]["work_station"].update(va_khong_co="equipment_id"))
    phai_loi("chuoi thay list hq.bo_ma_nha_may", "bo_ma_nha_may", sua_b=lambda d: d["hq"].update(bo_ma_nha_may="*_CLOUD"))
    phai_loi("hoa/thuong cap Work_Station", "Work_Station", sua_b=lambda d: lu(d, "L1")["cap"].append("Work_Station"))
    phai_loi("hoa/thuong canh Plant", "Plant", sua_b=lambda d: d["vai_tro_canh"]["chua"][1].update(cha="Plant"))
    phai_loi("hoa/thuong khoa ten_loai Factory", "Factory", sua_b=lambda d: d["ten_loai"].update(Factory=d["ten_loai"]["factory"]))
    phai_loi("khoang trang quanh ten loai", "factory", sua_b=lambda d: lu(d, "L1")["cap"].append(" factory "))
    # NFD vs NFC: hai loai cung ten 'nhà máy' khac dang chuan hoa Unicode -> phai bi coi la trung
    nfd = unicodedata.normalize("NFD", "nhà máy")
    phai_loi("ten_vi trung nhau chi khac NFC/NFD", "trung", sua_b=lambda d: d["ten_loai"]["plant"].update(ten_vi=[nfd]))
    phai_loi("ten_ko trung giua hai loai", "trung", sua_b=lambda d: d["ten_loai"]["zone"].update(ten_ko=d["ten_loai"]["bin"]["ten_ko"]))
    phai_loi("ten_en trung khac hoa/thuong", "trung", sua_b=lambda d: d["ten_loai"]["zone"].update(ten_en=["BIN"]))
    # nha may moi trong LIVE (A khong co) / A thieu DJVN / A thua nha may
    phai_loi("LIVE co nha may moi ZZ", "ZZ", live=dict(lr.LIVE, ZZ="FAC77"))
    phai_loi("A thieu DJVN", "DJVN", sua_a=lambda a: a["nha_may"].pop("DJVN"))
    phai_loi("A thua nha may ZZ", "ZZ", sua_a=lambda a: a["nha_may"].update(ZZ=copy.deepcopy(a["nha_may"]["TMS"])))
    phai_loi("LIVE thieu DJVN (A con)", "DJVN", live={"TMS": "FAC01"})
    phai_loi("bo_ma_nha_may ['*'] loai het LIVE", "hq", sua_b=lambda d: d["hq"].update(bo_ma_nha_may=["*"]))
    # YAML hong
    for ten, raw in [("yaml rong", ""), ("yaml la list", "- a\n- b\n"), ("yaml la chuoi", "xin chao\n")]:
        phai_loi(ten, "", raw=raw)
    # kieu nhom
    phai_loi("chi_so.oee = list", "oee", sua_b=lambda d: d["chi_so"].update(oee=["line"]))
    phai_loi("luat[...] thieu noi_dung", "noi_dung", sua_b=lambda d: lu(d, "L5").pop("noi_dung"))
    phai_loi("luat.cap chua None", "cap", sua_b=lambda d: lu(d, "L5").update(cap=[None]))
    phai_loi("can_kiem la chuoi 'false'", "can_kiem", sua_b=lambda d: d["chi_so"]["ton_kho"].update(can_kiem="false"))
    phai_loi("gop_len_cha.so_dem sai gia tri", "so_dem", sua_b=lambda d: d["gop_len_cha"].update(so_dem="trung_binh"))
    phai_loi("ten_loai co loai mo coi (khong ai dung)", "khong dung",
             sua_b=lambda d: d["ten_loai"].update(zone_x=d["ten_loai"]["zone"]))
    phai_loi("chua co 2 cha cho process", "cha", sua_b=lambda d: d["vai_tro_canh"]["chua"].append({"cha": "team", "con": "process"}))

    # ---- 1b. YAML trung khoa: PyYAML nuot khoa trung (khoa sau thang) ----
    with open(mhm.DUONG_B, encoding="utf-8") as f:
        raw = f.read()
    raw_trung = raw.replace("  ton_kho:\n    cap_thap_nhat: [bin]", "  ton_kho:\n    cap_thap_nhat: [zone]\n    cap_thap_nhat: [bin]")
    check("(dung dinh dang) raw_trung khac raw", raw_trung != raw)
    kq, msg = thu(raw=raw_trung)
    check("YAML trung khoa (cap_thap_nhat 2 lan) PHAI bi bao, khong nuot am tham", kq == "loi", (kq, str(msg)[:120]))
    raw_trung2 = raw.replace("\ngop_len_cha:", "\nhq:\n  ma: HQ\ngop_len_cha:", 1)
    kq, msg = thu(raw=raw_trung2)
    check("YAML trung khoa cap tren cung (hq 2 lan) PHAI bi bao", kq == "loi", (kq, str(msg)[:120]))

    # ---- 2. Bat bien da mat khi bo `cay` (ghi nhan hanh vi that) ----
    for ten, sua in [("L2 cap them bin", lambda d: lu(d, "L2")["cap"].append("bin")),
                     ("L4 cap [line] (doc: shift_info)", lambda d: lu(d, "L4").update(cap=["line"])),
                     ("L6 cap them shift_info", lambda d: lu(d, "L6")["cap"].append("shift_info")),
                     ("oee chuyen sang truc lich", lambda d: (lu(d, "L4")["truc"]["san_xuat"]["chi_so"].remove("oee"),
                                                              lu(d, "L4")["truc"]["lich"]["chi_so"].append("oee")))]:
        kq, msg = thu(sua_b=sua)
        print("INFO nap_b %s: %s" % ("CHAP NHAN (chi test doi chieu tai lieu bat)" if kq == "ok" else "BAO LOI", ten))
    ts = open(os.path.join(HERE, "test_mhm_p1_tester.py"), encoding="utf-8").read()
    check("LUAT_CAP_DOC (doi chieu tai lieu) con trong tier 1",
          "LUAT_CAP_DOC" in ts and '"L2": {"line", "process", "work_station", "equipment_id"}' in ts)
    kq, b = thu(sua_b=lambda d: d["vai_tro_canh"]["chua"].reverse())
    if kq == "ok":
        print("INFO nap_b CHAP NHAN vai_tro_canh.chua dao thu tu (KG_TREE doi thu tu: %s)" %
              ("khac" if repr(mhm.sinh_kg_tree(b, bc.KG_NODE_SOURCE)) != repr(bc.KG_TREE) else "khong khac"))
    else:
        print("INFO nap_b bao loi vai_tro_canh.chua dao thu tu")

    # ---- 3. KG_TREE / KG_RELS == b10e6904 ----
    cu_root = tempfile.mkdtemp(dir=tmp)
    ar = subprocess.run("git -C %s archive b10e6904 Backend/app | tar -x -C %s" % (REPO, cu_root), shell=True, capture_output=True)
    check("git archive b10e6904", ar.returncode == 0, ar.stderr[-200:])
    so = os.path.join(tmp, "so.py")
    with open(so, "w", encoding="utf-8") as f:
        f.write("import sys, json, os\nsys.path.insert(0, sys.argv[1]); os.chdir(sys.argv[1])\n"
                "from app.dw import build_core as bc\n"
                "print('KQ=' + json.dumps({'t': [list(x) for x in bc.KG_TREE], 'r': [list(x) for x in bc.KG_RELS]}))\n")

    def kg_cua(bd):
        r = subprocess.run([sys.executable, so, bd], capture_output=True, text=True, cwd=bd, timeout=280,
                           env=dict(os.environ, PYTHONPATH=bd))
        d = [x for x in r.stdout.splitlines() if x.startswith("KQ=")]
        return json.loads(d[-1][3:]) if d else r.stderr[-300:]
    moi, cu = kg_cua(BACKEND), kg_cua(os.path.join(cu_root, "Backend"))
    # MHM-P2b1: KG them cay moi theo B (kg.rel) — phan CU == b10e6904 tung o; rel cay moi chen ngay sau rel cay to chuc
    ok = isinstance(moi, dict) and isinstance(cu, dict) and len(cu["t"]) == 8 and len(moi["t"]) > 8
    if ok:
        n, them = len(cu["t"]), moi["t"][len(cu["t"]):]
        ok = (moi["t"][:n] == cu["t"] and moi["r"][:n] == cu["r"][:n] and moi["r"][n + len(them):] == cu["r"][n:]
              and [(x[0], x[2]) for x in moi["r"][n:n + len(them)]] == [(x[5], x[0]) for x in them])
    check("KG_TREE + KG_RELS sinh ra: phan cu == b10e6904 (that), them dung cay moi", ok, str(cu)[:200])

    # ---- 4. Dau-cuoi: cau chat -> /analyze ----
    probe = os.path.join(tmp, "probe.py")
    with open(probe, "w", encoding="utf-8") as f:
        f.write(r'''# -*- coding: utf-8 -*-
import json, os, sys
BACKEND = os.path.abspath(sys.argv[1])
for k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")]:
    os.environ.pop(k, None)
os.environ.update({"EXTERNAL_API_BASE_URL": "http://mes-gia.invalid", "EXTERNAL_API_TOKEN": "x", "OEE_API_TOKEN": "x",
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "API_KEYS": "khoa-probe-t3", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "false",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b:x@127.0.0.1:1/khong_co"})
sys.path.insert(0, BACKEND)
os.chdir(BACKEND)
from fastapi.testclient import TestClient
import app.app as A
c = TestClient(A.app)
out = []
for loc, q in json.loads(sys.argv[2]):
    r = c.post("/analyze", json={"input": q, "context": {"locale": loc}}, headers={"Authorization": "Bearer khoa-probe-t3"})
    j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    out.append({"loc": loc, "q": q, "http": r.status_code, "intent": (j.get("intent") or {}).get("intent"), "chat": (j.get("chat_text") or "")})
from app.dw import build_core as bc
print("KQ=" + json.dumps({"kq": out, "tree": len(bc.KG_TREE), "hq": list(bc.KG_HQ["nha_may"])}, ensure_ascii=False))
''')
    CAU = [("vi", "dữ liệu của DJVN được cập nhật tới ngày nào"), ("vi", "dữ liệu TMS mới nhất đến khi nào?"),
           ("en", "how fresh is the DJVN data?")]

    def sao(ten, sua_a=None, sua_y=None):
        dst = os.path.join(tmp, ten)
        shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("tests", "__pycache__", ".venv", "*.log", "*.pyc"))
        if sua_a:
            p = os.path.join(dst, "app", "config", "luoc_do_mes.json")
            a = json.load(open(p, encoding="utf-8"))
            sua_a(a)
            json.dump(a, open(p, "w", encoding="utf-8"))
        if sua_y:
            p = os.path.join(dst, "app", "config", "mo_hinh_mien.yaml")
            d = yaml.safe_load(open(p, encoding="utf-8"))
            sua_y(d)
            yaml.safe_dump(d, open(p, "w", encoding="utf-8"), allow_unicode=True)
        return dst
    ok_dir = sao("ok_thu", sua_y=lambda d: d["ten_loai"]["plant"]["ten_vi"].append("xưởng sản xuất"))   # B moi hop le
    hong_a = sao("hong_a", sua_a=lambda a: a["nha_may"].pop("DJVN"))
    hong_y = sao("hong_y", sua_y=lambda d: d["kg"].update(khoa_la=1))
    tien = {k: subprocess.Popen([sys.executable, probe, bd, json.dumps(CAU)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, cwd=bd, env=dict(os.environ, PYTHONPATH=bd))
            for k, bd in [("repo", BACKEND), ("ok", ok_dir), ("hong_a", hong_a), ("hong_y", hong_y)]}
    kq = {}
    for k, p in tien.items():
        try:
            o, e = p.communicate(timeout=290)
        except subprocess.TimeoutExpired:
            p.kill()
            o, e = p.communicate()
        d = [x for x in o.splitlines() if x.startswith("KQ=")]
        kq[k] = (json.loads(d[-1][3:]), "") if p.returncode == 0 and d else (None, e[-500:])
    for k in ("repo", "ok"):
        r, e = kq[k]
        check("e2e [%s] probe chay duoc" % k, r is not None, e)
        if r:
            for x in r["kq"]:
                check("e2e [%s] %r: HTTP 200 + intent data_freshness" % (k, x["q"][:25]),
                      x["http"] == 200 and x["intent"] == "data_freshness", (x["http"], x["intent"]))
            check("e2e [%s] cau DJVN co moc 06/2026" % k,
                  any("06/2026" in x["chat"] for x in r["kq"] if "DJVN" in x["q"]), [x["chat"][-120:] for x in r["kq"]])
            check("e2e [%s] KG_TREE = moi canh cay KG cua B (to chuc 8 + cay moi MHM-P2b1), HQ = lr.LIVE" % k,
                  r["tree"] == len(mhm.canh_kg(mhm.nap_b())) > 8 and sorted(r["hq"]) == sorted(lr.LIVE.values()), (r["tree"], r["hq"]))
    for k, tu in (("hong_a", "DJVN"), ("hong_y", "khoa_la")):
        r, e = kq[k]
        if r is None:
            check("e2e B hong [%s]: fail-closed, loi nhac %r" % (k, tu), tu in e, e[-300:])
        else:   # app len duoc: khong duoc tra loi dung-nhu-binh-thuong
            bia = [x for x in r["kq"] if x["http"] == 200 and "DJVN" in x["q"] and "06/2026" in x["chat"]]
            check("e2e B hong [%s]: khong tra loi nhu B tot" % k, not bia, [x["http"] for x in r["kq"]])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
