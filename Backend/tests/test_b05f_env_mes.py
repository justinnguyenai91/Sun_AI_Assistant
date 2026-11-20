# -*- coding: utf-8 -*-
"""B05f — job_dem nap env MES cho RIENG buoc chup_api (cron cua sun_agent khong co env MES).

(1) File --env-mes co khoa MES + khoa la (mat khau DB, khoa Groq, MES_FACTORY_DEFAULT_PARAMS) -> chup_api chi thay
    MES_KEYS dung gia tri; khoa la bi bo; buoc khac (drive_fetch, check_api) khong thay khoa MES nao.
(2) Token / khoa la khong lot vao log, .jsonl, bao-cao.md, trang-thai.json, dong in ra; log co TEN khoa.
(3) Bien da co trong moi truong uu tien hon file.
(4) File thieu + moi truong khong co URL/token -> KHONG goi chup_api, buoc ma 2, job ma 1, check_api VAN chay (B30c:
    sau nhom dung kho, buoc hong khong chan buoc sau), trang-thai HONG o "2 chup_api" noi ro file thieu; dong dau
    bao-cao.md cung vay.
(5) File thieu nhung moi truong co URL + token -> chup_api van chay (chay tay).
(6) Khong chup (--bo-chup) -> khong dong toi file; mes_env=None -> hanh vi cu (khong nap).
(7) chup_api THAT voi file chi co khoa la -> ma 2 "thieu cau hinh" (dung truoc khi goi mang).
(8) main(): --env-mes mac dinh DEFAULT_MES_ENV, truyen xuong run().

Thu muc mkdtemp (xoa qua dung bien do). Khong Docker, khong MES, khong Groq, khong doc .env.docker that.
Chay: python tests/test_b05f_env_mes.py (tu thu muc Backend).
"""
import io
import json
import logging
import os
import shutil
import sys
import tempfile

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from datetime import datetime  # noqa: E402

from app.dw import chup_api as cu  # noqa: E402
from app.dw import job_dem as jd  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# Moi truong chay test co the dat san khoa MES (may dev) -> bo di de ca kiem dung
for k in jd.MES_KEYS + ("MES_API_TOKEN", "MES_FACTORY_DEFAULT_PARAMS", "JOB_GIA_F"):
    os.environ.pop(k, None)

TOKEN = "tok-BI-MAT-b05f-$(id)'\"-khong-duoc-in"
DBPW = "dbpw-BI-MAT-b05f-khong-duoc-in"
GROQ = "gsk_BI_MAT_b05f_khong_duoc_in"
URLS = '{"TMS":"http://127.0.0.1:9","DJVN":"http://127.0.0.1:9"}'
WATCH = list(jd.MES_KEYS) + ["POSTGRES_PASSWORD", "GROQ_API_KEY", "MES_FACTORY_DEFAULT_PARAMS"]

# Buoc gia: ghi TEN buoc + khoa nao co trong env (gia tri chi so sanh, khong ghi) roi thoat ma chon truoc
FAKE = r'''
import json, os, sys
mod = sys.argv[2].rsplit(".", 1)[-1]
cfg = json.loads(os.environ["JOB_GIA_F"])
seen = {k: os.environ.get(k) for k in cfg["watch"] if k in os.environ}
with open(cfg["vet"], "a", encoding="utf-8") as f:
    f.write(json.dumps({"buoc": mod, "keys": sorted(seen),
                        "dung": {k: seen.get(k) == v for k, v in cfg["mong"].items()}}) + "\n")
if mod == "chup_api" and cfg.get("that"):
    os.execv(sys.executable, [sys.executable, "-m", "app.dw.chup_api"] + sys.argv[3:])
print("KET QUA: gia %s" % mod)
sys.exit(0)
'''
STEPS = (jd.Buoc("drive_fetch", "drive_fetch", ()), jd.Buoc("chup_api", "chup_api", ()),
         jd.Buoc("check_api", "check_api", ()))
CHU_NHAT = datetime(2026, 9, 27, 1, 30, tzinfo=jd.VN)


class Env:
    def __init__(self):
        self.root = tempfile.mkdtemp(prefix="sun_test_b05f_")
        self.dest = os.path.join(self.root, "backups")
        self.logs = os.path.join(self.root, "job_dem")
        os.makedirs(self.dest)
        fake = os.path.join(self.root, "python_gia.py")
        with open(fake, "w", encoding="utf-8") as f:
            f.write(FAKE)
        self.py = os.path.join(self.root, "python_gia")
        with open(self.py, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\nexec %s %s \"$@\"\n" % (sys.executable, fake))
        os.chmod(self.py, 0o755)
        self.reader = os.path.join(self.root, "khong_co_reader")
        self.vet = os.path.join(self.root, "vet.jsonl")
        self.mes = os.path.join(self.root, "env_docker_gia")

    def write_mes(self, text):
        with open(self.mes, "w", encoding="utf-8") as f:
            f.write(text)

    def run(self, mes_env, chup=True, mong=None, that=False):
        os.environ["JOB_GIA_F"] = json.dumps({"vet": self.vet, "watch": WATCH, "mong": mong or {}, "that": that})
        lines = []
        rc = jd.run(self.logs, self.dest, chup, self.reader, python=self.py, steps=STEPS, out=lines.append,
                    now=CHU_NHAT, mes_env=mes_env)
        return rc, lines

    def traces(self):
        if not os.path.exists(self.vet):
            return {}
        with open(self.vet, encoding="utf-8") as f:
            return {r["buoc"]: r for r in (json.loads(x) for x in f if x.strip())}

    def all_text(self):
        out = ""
        for name in os.listdir(self.logs):
            p = os.path.join(self.logs, name)
            if os.path.isfile(p):
                with open(p, encoding="utf-8", errors="replace") as f:
                    out += f.read()
        return out

    def status(self):
        return jd.read_status(self.logs) or {}

    def head(self):
        with open(os.path.join(self.logs, jd.REPORT_NAME), encoding="utf-8") as f:
            return f.readline().strip()

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)


FULL = ("# gia .env.docker\nPOSTGRES_PASSWORD=%s\nGROQ_API_KEY='%s'\n"
        "MES_FACTORY_BASE_URLS='%s'\nMES_FACTORY_DEFAULT_PARAMS={\"TMS\":{\"factoryPks\":\"X\"}}\n"
        "EXTERNAL_API_TOKEN=\"%s\"\nEXTERNAL_API_PREFIX=/api/rest/v1\nexport EXTERNAL_API_FEATURE_CODE=SUN\n"
        "EXTERNAL_API_TIMEOUT=30\n" % (DBPW, GROQ, URLS, TOKEN.replace('"', "")))
TOK = TOKEN.replace('"', "")
MONG = {"MES_FACTORY_BASE_URLS": URLS, "EXTERNAL_API_TOKEN": TOK, "EXTERNAL_API_PREFIX": "/api/rest/v1",
        "EXTERNAL_API_FEATURE_CODE": "SUN"}

# ---------------------------------------------------------------- (1)(2) chi MES_KEYS, chi cho chup_api, khong lot
e = Env()
try:
    e.write_mes(FULL)
    rc, lines = e.run(e.mes, mong=MONG)
    t = e.traces()
    recs = []
    for name in os.listdir(e.logs):
        if name.endswith(".jsonl"):
            with open(os.path.join(e.logs, name), encoding="utf-8") as f:
                recs += [json.loads(x) for x in f if x.strip()]
    keep = [r for r in recs if r.get("buoc") == "load_raw --keep-newest-only"]
    check("(1) du 3 buoc gia -> ma 0 (+ keep load_raw --keep-newest-only)",
          rc == 0 and len(keep) == 1
          and set(t) - ({"load_raw"} if keep else set()) == {"drive_fetch", "chup_api", "check_api"})
    check("(1) chup_api thay dung 4 khoa MES, khong khoa nao khac",
          t.get("chup_api", {}).get("keys") == sorted(jd.MES_KEYS) and all(t["chup_api"]["dung"].values()))
    check("(1) buoc khac khong thay khoa MES / khoa la",
          t.get("drive_fetch", {}).get("keys") == [] and t.get("check_api", {}).get("keys") == [])
    text = e.all_text() + "\n".join(lines)
    check("(2) token / mat khau DB / khoa Groq khong lot vao log, jsonl, bao-cao, trang-thai, dong in",
          TOK not in text and DBPW not in text and GROQ not in text and "BI-MAT" not in text and "BI_MAT" not in text)
    check("(2) log ghi TEN khoa da nap + so khoa bo qua",
          any("cho chup_api" in x and "EXTERNAL_API_TOKEN" in x and "MES_FACTORY_BASE_URLS" in x
              and "bo qua 4 khoa khac" in x for x in lines))
    check("(2) trang-thai DAT", e.status().get("ket_qua") == jd.KQ_DAT)
    check("(2) os.environ cua job khong bi nhiem khoa MES", not any(k in os.environ for k in jd.MES_KEYS))
finally:
    e.close()

# ---------------------------------------------------------------- (3) moi truong uu tien
e = Env()
try:
    e.write_mes(FULL)
    os.environ["EXTERNAL_API_PREFIX"] = "/tu-moi-truong"
    rc, _ = e.run(e.mes, mong={"EXTERNAL_API_PREFIX": "/tu-moi-truong", "EXTERNAL_API_TOKEN": TOK})
    ch = e.traces().get("chup_api", {})
    check("(3) bien co san trong moi truong thang file", rc == 0 and all(ch.get("dung", {1: 0}).values()))
    check("(3) bien moi truong chay tay van toi moi buoc nhu cu (khong phai tu file)",
          "EXTERNAL_API_PREFIX" in e.traces().get("drive_fetch", {}).get("keys", []))
finally:
    os.environ.pop("EXTERNAL_API_PREFIX", None)
    e.close()

# ---------------------------------------------------------------- (4) file thieu -> ma 2, HONG ro ly do
e = Env()
try:
    missing = os.path.join(e.root, "khong_co_env_docker")
    rc, lines = e.run(missing)
    t = e.traces()
    st = e.status()
    recs = []
    for name in os.listdir(e.logs):
        if name.endswith(".jsonl"):
            with open(os.path.join(e.logs, name), encoding="utf-8") as f:
                recs += [json.loads(x) for x in f if x.strip()]
    chr_ = [r for r in recs if r.get("buoc") == "chup_api"]
    check("(4) job ma 1", rc == jd.EXIT_STEP)
    check("(4) khong goi chup_api, check_api van chay (B30c)", "chup_api" not in t and "check_api" in t
          and "drive_fetch" in t)
    check("(4) buoc chup_api ma 2 trong jsonl", len(chr_) == 1 and chr_[0].get("ma") == 2)
    check("(4) trang-thai HONG o 2 chup_api, noi file thieu + --env-mes",
          st.get("ket_qua") == jd.KQ_HONG and st.get("buoc_hong") == "2 chup_api"
          and missing in (st.get("thong_diep") or "") and "--env-mes" in (st.get("thong_diep") or "")
          and (st.get("thong_diep") or "").startswith("ma 2"))
    check("(4) dong dau bao-cao.md = HONG — 2 chup_api: ... khong co file env MES",
          e.head().startswith("HONG — 2 chup_api: ma 2") and "khong co file env MES" in e.head())
    check("(4) log ngay co dong ly do", "KHONG CHUP — khong co file env MES" in e.all_text())
    check("(4) --trang-thai ma 1", jd.trang_thai(e.logs, now=CHU_NHAT, out=lambda s: None) == jd.EXIT_STEP)
finally:
    e.close()

# ---------------------------------------------------------------- (5) file thieu, moi truong du -> van chup
e = Env()
try:
    os.environ["MES_FACTORY_BASE_URLS"] = URLS
    os.environ["MES_API_TOKEN"] = TOK
    rc, lines = e.run(os.path.join(e.root, "khong_co"))
    check("(5) moi truong co URL + MES_API_TOKEN -> chup_api chay, ma 0",
          rc == 0 and "chup_api" in e.traces() and any("dung MES_FACTORY_BASE_URLS" in x for x in lines))
    check("(5) token khong lot", TOK not in e.all_text() + "\n".join(lines))
finally:
    os.environ.pop("MES_FACTORY_BASE_URLS", None)
    os.environ.pop("MES_API_TOKEN", None)
    e.close()

# ---------------------------------------------------------------- (6) bo chup / mes_env=None
e = Env()
try:
    rc, lines = e.run(os.path.join(e.root, "khong_co"), chup=False)
    check("(6) bo chup: khong dong toi file env MES, ma 0",
          rc == 0 and "chup_api" not in e.traces() and not any("env MES" in x for x in lines))
finally:
    e.close()
e = Env()
try:
    rc, lines = e.run(None)
    t = e.traces()
    check("(6) mes_env=None -> chup_api chay nhu cu, khong khoa MES",
          rc == 0 and t.get("chup_api", {}).get("keys") == [] and not any("env MES" in x for x in lines))
finally:
    e.close()

# ---------------------------------------------------------------- (7) chup_api THAT, file chi khoa la -> ma 2
e = Env()
try:
    e.write_mes("POSTGRES_PASSWORD=%s\nMES_FACTORY_BASE_URLS=\nEXTERNAL_API_TOKEN=\n" % DBPW)
    rc, lines = e.run(e.mes, that=True)
    st = e.status()
    check("(7) chup_api that: thieu cau hinh -> ma 2, job HONG o chup_api",
          rc == jd.EXIT_STEP and st.get("buoc_hong") == "2 chup_api" and "thieu cau hinh" in (st.get("thong_diep")
                                                                                              or ""))
    check("(7) canh bao thieu khoa trong dong in", any("thieu EXTERNAL_API_TOKEN" in x or
                                                     "thieu MES_FACTORY_BASE_URLS" in x for x in lines))
    check("(7) mat khau DB khong lot", DBPW not in e.all_text() + "\n".join(lines))
finally:
    e.close()

# ---------------------------------------------------------------- (7b) read_env_file gan docker compose (vong 1 tester)
t = tempfile.mkdtemp(prefix="sun_test_b05f_")
try:
    p = os.path.join(t, "env")
    with open(p, "wb") as f:
        f.write(b"PW=ab#c\nPW2=x # chu thich\nOPEN='khong dong\nSAU=1\nQ=\"a\\\"b\\\\c\" # c\nBAD=\xff\n")
    r = jd.read_env_file(p)
    check("(7b) '#' dinh lien la gia tri, ' #' la chu thich", r.get("PW") == "ab#c" and r.get("PW2") == "x")
    check("(7b) nhay khong dong khong nuot dong sau", r.get("OPEN") == "'khong dong" and r.get("SAU") == "1")
    opn = set()
    jd.read_env_file(p, opn)
    check("(7b) nhay khong dong -> bao ten khoa cho nguoi goi", opn == {"OPEN"})
    with open(p, "w", encoding="utf-8") as f:
        # token khong co nhay ben trong (TOK co ' se dong nhay som)
        f.write("MES_FACTORY_BASE_URLS=%s\nEXTERNAL_API_TOKEN='%s\nEXTERNAL_API_PREFIX=/p\n" % (URLS, DBPW))
    lines = []
    e1, _ = jd.mes_step_env({}, p, lines.append)
    check("(7b) mes_step_env: token nhay khong dong -> bo + CANH BAO, khong lot",
          "EXTERNAL_API_TOKEN" not in e1 and e1.get("EXTERNAL_API_PREFIX") == "/p"
          and any("EXTERNAL_API_TOKEN co nhay khong dong" in x for x in lines) and DBPW not in "\n".join(lines))
    with open(p, "w", encoding="utf-8") as f:
        f.write("A='x\nA=y\n")
    opn = set()
    check("(7b) khoa trung: dong sau hop le xoa danh dau nhay mo", jd.read_env_file(p, opn) == {"A": "y"} and not opn)
    with open(p, "w", encoding="utf-8") as f:
        f.write("DW_READER_PASSWORD='abc\n")
    lines = []
    e2 = jd.step_env(t, p, lines.append)
    check("(7b) DW_READER_PASSWORD nhay khong dong -> khong cap, canh bao",
          e2.get("DW_READER_PASSWORD") == os.environ.get("DW_READER_PASSWORD")
          and any("nhay khong dong" in x for x in lines))
    check("(7b) safe_url: IPv6 co ngoac, cong 0 van in", cu.safe_url("http://[::1]:9082/x?t=1") == "http://[::1]:9082"
          and cu.safe_url("http://h:0/") == "http://h:0" and cu.safe_url("https://u:p@h/") == "https://h")
    check("(7b) nhay kep: \\\" va \\\\ la escape", r.get("Q") == 'a"b\\c')
    check("(7b) byte ngoai UTF-8 -> BAD_BYTE, khong nem", jd.BAD_BYTE in r.get("BAD", ""))
    # Doc reader env: mat khau co byte hong -> bo qua, canh bao
    with open(p, "wb") as f:
        f.write(b"DW_READER_PASSWORD=p\xe9\n")
    lines = []
    e2 = jd.step_env(t, p, lines.append)
    check("(7b) DW_READER_PASSWORD co byte hong -> khong cap, canh bao",
          e2.get("DW_READER_PASSWORD") == os.environ.get("DW_READER_PASSWORD")
          and any("byte ngoai UTF-8" in x for x in lines))
finally:
    shutil.rmtree(t, ignore_errors=True)

# ---------------------------------------------------------------- (8) main()
got = {}
orig = jd.run
try:
    jd.run = lambda *a, **kw: got.update(kw) or 0
    jd.main(["--bo-chup"])
    check("(8) main: --env-mes mac dinh DEFAULT_MES_ENV", got.get("mes_env") == jd.DEFAULT_MES_ENV)
    jd.main(["--bo-chup", "--env-mes", "/x/y.env"])
    check("(8) main: --env-mes truyen xuong", got.get("mes_env") == "/x/y.env")
finally:
    jd.run = orig
check("(8) DEFAULT_MES_ENV = .env.docker checkout chinh", jd.DEFAULT_MES_ENV == "/home/sun_agent/sun/Backend/.env.docker")
check("(8) MES_KEYS dung 4 khoa duoc duyet", set(jd.MES_KEYS) == {
    "MES_FACTORY_BASE_URLS", "EXTERNAL_API_TOKEN", "EXTERNAL_API_PREFIX", "EXTERNAL_API_FEATURE_CODE"})
os.environ.pop("JOB_GIA_F", None)

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
