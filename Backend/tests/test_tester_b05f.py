# -*- coding: utf-8 -*-
"""Tester doc lap B05f — ca co tinh lam hong job_dem.mes_step_env / read_env_file / chup_api.config.

(A) Lot bi mat: URL co userinfo / ?token / #frag, loi httpx, file snapshot, log + jsonl + trang-thai + bao-cao.
(B) Duong lui ve MES TEST: khoa chu thuong, khoang trang, _TEST/_CLOUD, MES_FACTORY_BASE_URL_<ma> (adapter backend
    coi bien nay la routing key FAC01/DJVN1 = MES TEST tren 113).
(C) File env dang kho: BOM, CRLF, export, export<TAB>, JSON nhieu dong, chu thich cuoi dong, nhay kep co escape,
    byte ngoai UTF-8 o khoa khong lien quan, bien moi truong rong.

Chi dung file gia trong mkdtemp (xoa qua dung bien do). Khong MES, khong Groq, khong Docker, khong doc .env.docker
that. Mang: chi 127.0.0.1:9 (bi tu choi ket noi).
Chay: python tests/test_tester_b05f.py (tu thu muc Backend).
"""
import io
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

from app.dw import check_api as ca  # noqa: E402
from app.dw import chup_api as cu  # noqa: E402
from app.dw import job_dem as jd  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


for k in jd.MES_KEYS + ("MES_API_TOKEN", "MES_FACTORY_DEFAULT_PARAMS", "MES_FACTORY_BASE_URL_FAC01",
                        "MES_FACTORY_BASE_URL_DJVN1", ca.SNAP_ENV):
    os.environ.pop(k, None)

PROD = '{"TMS":"http://127.0.0.1:9","DJVN":"http://127.0.0.1:9"}'
TEST_URL = "http://127.0.0.1:19"


class NoNet:
    """Client gia: ghi URL da goi, luon ConnectError (khong mang)."""

    def __init__(self, exc=None):
        self.urls, self.exc = [], exc

    def get(self, url, **k):
        self.urls.append(url)
        raise self.exc or httpx.ConnectError("[Errno 111] Connection refused")

    def close(self):
        pass


ROOT = tempfile.mkdtemp(prefix="sun_test_tester_b05f_")
try:
    # ------------------------------------------------------------------ (A) lot bi mat qua URL
    for tag, url in (("userinfo", "http://sun:SECRETPW1@127.0.0.1:9"),
                     ("query", "http://127.0.0.1:9/?token=SECRETQ2"),
                     ("fragment", "http://127.0.0.1:9#SECRETF3"),
                     ("userinfo-khong-mat-khau", "http://SECRETU4@127.0.0.1:9")):
        out = []
        root = os.path.join(ROOT, "snap_" + tag)
        cu.run(root, client=NoNet(), env={"MES_FACTORY_BASE_URLS": json.dumps({"TMS": url, "DJVN": url}),
                                          "EXTERNAL_API_TOKEN": "T"}, out=out.append)
        check("A %s: bi mat trong URL khong duoc in ra (dong tien trinh / KET QUA)" % tag,
              not any("SECRET" in s for s in out))

    # loi httpx khong mang token / URL
    for exc in (httpx.ConnectError("[Errno 111] Connection refused"), httpx.ReadTimeout("timed out"),
                httpx.InvalidURL("bad")):
        out = []
        cu.run(os.path.join(ROOT, "snap_exc"), client=NoNet(exc),
               env={"MES_FACTORY_BASE_URLS": PROD, "EXTERNAL_API_TOKEN": "TOKSECRET5"}, out=out.append)
        check("A %s: token khong trong dong in" % type(exc).__name__, not any("TOKSECRET5" in s for s in out))

    # ------------------------------------------------------------------ (A) job day du: log/jsonl/trang-thai/bao-cao
    # URL co ?token -> chup_api ma 2 ngay o config (khong mang); userinfo -> chup_api goi 127.0.0.1:9 (bi tu choi)
    for tag, url in (("query", "http://127.0.0.1:9/?k=SECRETJ6"), ("userinfo", "http://u:SECRETJ7@127.0.0.1:9")):
        root = os.path.join(ROOT, "job_" + tag)
        logs, dest, snap = os.path.join(root, "logs"), os.path.join(root, "dest"), os.path.join(root, "snap")
        os.makedirs(dest)
        mes = os.path.join(root, "env_gia")
        with open(mes, "w", encoding="utf-8") as f:
            f.write("MES_FACTORY_BASE_URLS=%s\nEXTERNAL_API_TOKEN=TOKJ8\n" % json.dumps({"TMS": url, "DJVN": url}))
        os.environ[ca.SNAP_ENV] = snap
        lines = []
        try:
            jd.run(logs, dest, True, os.path.join(root, "khong_co"), python=sys.executable,
                   steps=(jd.Buoc("chup_api", "chup_api", ()),), out=lines.append,
                   now=datetime(2026, 9, 27, 1, 30, tzinfo=jd.VN), mes_env=mes)
        finally:
            os.environ.pop(ca.SNAP_ENV, None)
        text = "\n".join(lines)
        for name in os.listdir(logs):
            p = os.path.join(logs, name)
            if os.path.isfile(p):
                with open(p, encoding="utf-8", errors="replace") as f:
                    text += f.read()
        check("A job %s: bi mat URL khong vao log/jsonl/trang-thai/bao-cao" % tag, "SECRETJ" not in text)
        check("A job %s: token khong vao log" % tag, "TOKJ8" not in text)

    # ------------------------------------------------------------------ (B) khong bao gio MES TEST
    def cfg_or_none(env):
        try:
            return cu.config(env)
        except cu.ChupError:
            return None

    for tag, urls in (("fac01 chu thuong", {"fac01": TEST_URL, "djvn1": TEST_URL}),
                      ("khoang trang", {" FAC01 ": TEST_URL, " DJVN1 ": TEST_URL}),
                      ("_TEST/_CLOUD", {"FAC01_TEST": TEST_URL, "DJVN1_CLOUD": TEST_URL}),
                      ("chu thuong _test", {"fac01_test": TEST_URL, "djvn1_test": TEST_URL})):
        check("B %s -> thieu cau hinh (ma 2)" % tag,
              cfg_or_none({"MES_FACTORY_BASE_URLS": json.dumps(urls), "EXTERNAL_API_TOKEN": "T"}) is None)
    c = cfg_or_none({"MES_FACTORY_BASE_URLS": json.dumps({"FAC01": TEST_URL, "tms ": "http://127.0.0.1:9",
                                                          "DJVN1_PROD": "http://127.0.0.1:8", "DJVN1": TEST_URL}),
                     "MES_FACTORY_DEFAULT_PARAMS": json.dumps({"FAC01": {"factoryPks": "TESTPK"}}),
                     "EXTERNAL_API_TOKEN": "T"})
    check("B co ca prod + test -> base prod", c is not None and c["facs"]["TMS"]["base"] == "http://127.0.0.1:9"
          and c["facs"]["DJVN"]["base"] == "http://127.0.0.1:8")
    check("B pks cua khoa TEST khong lan vao", c is not None and c["facs"]["TMS"]["pks"] == cu.DEFAULT_PKS["FAC01"])
    # mes_api_adapter: MES_FACTORY_BASE_URL_FAC01 -> routing key FAC01 = MES TEST (factory_registry)
    check("B MES_FACTORY_BASE_URL_FAC01/_DJVN1 (= khoa TEST trong adapter) khong duoc dung lam production",
          cfg_or_none({"MES_FACTORY_BASE_URL_FAC01": TEST_URL, "MES_FACTORY_BASE_URL_DJVN1": TEST_URL,
                       "EXTERNAL_API_TOKEN": "T"}) is None)
    # job_dem khong cap MES_FACTORY_BASE_URL_* tu file
    p = os.path.join(ROOT, "env_per_fac")
    with open(p, "w", encoding="utf-8") as f:
        f.write("MES_FACTORY_BASE_URL_FAC01=%s\nEXTERNAL_API_TOKEN=T\n" % TEST_URL)
    e, _ = jd.mes_step_env({}, p, lambda s: None)
    check("B job_dem khong cap MES_FACTORY_BASE_URL_FAC01 tu file", "MES_FACTORY_BASE_URL_FAC01" not in e)

    # ------------------------------------------------------------------ (C) file env dang kho
    J = '{"TMS":"http://127.0.0.1:9","DJVN":"http://127.0.0.1:8"}'

    def load(name, data):
        path = os.path.join(ROOT, "env_" + name)
        with open(path, "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode("utf-8"))
        logs = []
        env, why = jd.mes_step_env({}, path, logs.append)
        return env, why, logs, cfg_or_none(env)

    def ok_cfg(c, token="T"):
        return (c is not None and c["facs"]["TMS"]["base"] == "http://127.0.0.1:9"
                and c["headers"]["Authorization"] == "Bearer " + token)

    env, why, logs, c = load("crlf", "MES_FACTORY_BASE_URLS=%s\r\nEXTERNAL_API_TOKEN=T\r\n" % J)
    check("C CRLF doc dung", ok_cfg(c))
    env, why, logs, c = load("export", "export MES_FACTORY_BASE_URLS='%s'\nexport EXTERNAL_API_TOKEN=\"T\"\n" % J)
    check("C export + nhay doc dung", ok_cfg(c))
    env, why, logs, c = load("bom", "﻿MES_FACTORY_BASE_URLS=%s\nEXTERNAL_API_TOKEN=T\n" % J)
    check("C BOM UTF-8 o dau file: khoa dau van doc duoc", ok_cfg(c))
    env, why, logs, c = load("export_tab", "export\tEXTERNAL_API_TOKEN=T\nMES_FACTORY_BASE_URLS=%s\n" % J)
    check("C 'export<TAB>KEY=' doc duoc", ok_cfg(c))
    multi = "MES_FACTORY_BASE_URLS='{\n  \"TMS\": \"http://127.0.0.1:9\",\n  \"DJVN\": \"http://127.0.0.1:8\"\n}'\n"
    env, why, logs, c = load("multiline", multi + "EXTERNAL_API_TOKEN=T\n")
    check("C JSON nhieu dong trong nhay (docker compose chap nhan): doc duoc HOAC bao ro khoa hong",
          ok_cfg(c) or why is not None or any("MES_FACTORY_BASE_URLS" in s and ("hong" in s or "JSON" in s)
                                              for s in logs if s.startswith("CANH BAO")))
    env, why, logs, c = load("comment", "MES_FACTORY_BASE_URLS=%s # prod\nEXTERNAL_API_TOKEN=T # token MES\n" % J)
    check("C chu thich ' #' cuoi dong khong dinh vao token / URL (docker compose bo)", ok_cfg(c))
    env, why, logs, c = load("escaped", "MES_FACTORY_BASE_URLS=\"%s\"\nEXTERNAL_API_TOKEN=T\n" % J.replace('"', '\\"'))
    check("C nhay kep co \\\" (docker compose bo escape): doc duoc HOAC bao ro", ok_cfg(c) or why is not None)
    env, why, logs, c = load("latin1", b"POSTGRES_PASSWORD=p\xe9\nMES_FACTORY_BASE_URLS=" + J.encode()
                             + b"\nEXTERNAL_API_TOKEN=T\n")
    check("C byte ngoai UTF-8 o khoa KHONG lien quan khong chan chup", ok_cfg(c))
    env, why, logs, c = load("rong", "")
    check("C file rong -> chup_api thieu cau hinh, khong loi Python", c is None)
    env, why, logs, c = load("key_trung", "EXTERNAL_API_TOKEN=CU\nMES_FACTORY_BASE_URLS=%s\nEXTERNAL_API_TOKEN=T\n" % J)
    check("C khoa trung: dong sau thang (nhu docker compose)", ok_cfg(c))
    check("C log nap chi co ten khoa, khong gia tri", not any("127.0.0.1" in s or "=T" in s for s in logs))

    # Bien moi truong RONG khong duoc che gia tri file
    os.environ["EXTERNAL_API_TOKEN"] = ""
    try:
        env, why, logs, c = load("env_rong", "MES_FACTORY_BASE_URLS=%s\nEXTERNAL_API_TOKEN=T\n" % J)
        env2, _ = jd.mes_step_env(dict(os.environ), os.path.join(ROOT, "env_env_rong"), lambda s: None)
        check("C EXTERNAL_API_TOKEN='' trong moi truong khong che token cua file", ok_cfg(cfg_or_none(env2)))
    finally:
        os.environ.pop("EXTERNAL_API_TOKEN", None)
    # MES_API_TOKEN moi truong (chay tay) vs EXTERNAL_API_TOKEN file: 'moi truong uu tien'
    os.environ["MES_API_TOKEN"] = "ENVTOK"
    try:
        p = os.path.join(ROOT, "env_mix")
        with open(p, "w", encoding="utf-8") as f:
            f.write("MES_FACTORY_BASE_URLS=%s\nEXTERNAL_API_TOKEN=FILETOK\n" % J)
        env3, _ = jd.mes_step_env(dict(os.environ), p, lambda s: None)
        c = cfg_or_none(env3)
        check("C MES_API_TOKEN moi truong uu tien hon EXTERNAL_API_TOKEN file",
              c is not None and c["headers"]["Authorization"] == "Bearer ENVTOK")
    finally:
        os.environ.pop("MES_API_TOKEN", None)
finally:
    shutil.rmtree(ROOT, ignore_errors=True)

# Dang dong ket ma run_all._SCORE_RES doc duoc
print("KET QUA: %d/%d ca dung" % (n - fails, n))
print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
