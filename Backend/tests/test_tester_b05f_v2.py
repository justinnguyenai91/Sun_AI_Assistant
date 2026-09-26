# -*- coding: utf-8 -*-
"""Tester doc lap B05f vong 2 — tan cong read_env_file viet lai, mes_step_env / step_env, chup_api.safe_url.

Ky vong lay theo `docker compose config` (v5.1.1) da doi chieu tay ngay 26/09 tren file gia. Cac goc job KHAC compose
nhung khong thuc te (nhay khong dong, '$' noi suy, '\\n' trong nhay kep, TAB+'#') chi kiem tinh chat an toan: khong
nem loi, khong lot bi mat, chup_api ma 2 thay vi goi MES voi cau hinh sai.

Chi file gia trong mkdtemp (xoa qua dung bien do). Khong MES, khong Groq, khong Docker, khong doc file env that.
Chay: python tests/test_tester_b05f_v2.py (tu thu muc Backend).
"""
import io
import json
import os
import shutil
import sys
import tempfile

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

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


for k in jd.MES_KEYS + jd.READER_KEYS + ("MES_API_TOKEN", "MES_FACTORY_DEFAULT_PARAMS"):
    os.environ.pop(k, None)

SEC = "Zq9BIMATx"
URLS = '{"TMS":"http://127.0.0.1:9","DJVN":"http://127.0.0.1:9"}'
ROOT = tempfile.mkdtemp(prefix="tester_b05f_v2_")


def rd(data):
    p = os.path.join(ROOT, "x.env")
    with open(p, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode("utf-8"))
    return jd.read_env_file(p)


def mes(data):
    p = os.path.join(ROOT, "m.env")
    with open(p, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode("utf-8"))
    logs = []
    env, why = jd.mes_step_env(dict(os.environ), p, logs.append)
    try:
        cu.config(env)
        err = None
    except cu.ChupError as e:
        err = str(e)
    return env, why, logs, err


try:
    # ---- (1) read_env_file: GIONG docker compose
    same = [
        ("nhay kep long nhay don", 'A="x\'y"\n', {"A": "x'y"}),
        ("nhay don long nhay kep", "A='x\"y'\n", {"A": 'x"y'}),
        ("'#' trong nhay kep", 'A="ab #c"\n', {"A": "ab #c"}),
        ("'#' trong nhay don", "A='ab #c'\n", {"A": "ab #c"}),
        ("'#' dinh lien khong nhay", "A=ab#c\n", {"A": "ab#c"}),
        ("' # cmt' sau nhay dong", 'A="v" # cmt\n', {"A": "v"}),
        ("'#x' dinh sau nhay don", "A='v'#x\n", {"A": "v"}),
        ("khoa lap: dong sau thang", "A=1\nA=2\n", {"A": "2"}),
        ("'=' trong gia tri", "A=b=c==\n", {"A": "b=c=="}),
        ("'=' trong nhay", 'A="b=c"\n', {"A": "b=c"}),
        ("cach quanh '='", "A = 1\n", {"A": "1"}),
        ("TAB quanh '='", "A\t=\t1\n", {"A": "1"}),
        ("dong chi 'export'", "export\nA=1\n", {"A": "1"}),
        ("'export=5' la khoa export", "export=5\n", {"export": "5"}),
        ("'exportX=1' khong bi cat", "exportX=1\n", {"exportX": "1"}),
        ("export<TAB>", "export\tA=1\n", {"A": "1"}),
        ("khoa 100000 ky tu", "K" * 100000 + "=v\n", {"K" * 100000: "v"}),
        ("gia tri rong / nhay rong", 'A=\nB=""\n', {"A": "", "B": ""}),
        ("BOM", "﻿A=1\n", {"A": "1"}),
        ("\\\\ va \\\" trong nhay kep", 'A="a\\\\b\\"c"\n', {"A": 'a\\b"c'}),
        ("\\ trong nhay don nguyen van", "A='a\\'\nB=1\n", {"A": "a\\", "B": "1"}),
        ("nhay giua gia tri khong nhay", 'A=ab"cd\n', {"A": 'ab"cd'}),
        ("'#' giua roi ' #'", "A=v#c # d\n", {"A": "v#c"}),
        ("cach cuoi gia tri", "A=v   \n", {"A": "v"}),
        ("chu sau nhay dong bi bo", 'A="a"b\n', {"A": "a"}),
    ]
    for name, src, want in same:
        got = rd(src)
        check("read_env_file %s (%r)" % (name, {k[:20]: v for k, v in got.items()}), got == want)

    # JSON nhieu dong + dong trong + CRLF: compose giu \r\n trong gia tri, job ra \n — JSON nhu nhau
    got = rd("U='{\r\n\r\n \"TMS\": \"http://a:1\",\r\n \"DJVN\": \"http://b:2\"\r\n}'\r\nB=2\r\n")
    check("read_env_file JSON nhieu dong CRLF + dong trong: khoa sau van doc, JSON parse duoc (%r)" % got,
          got.get("B") == "2" and json.loads(got.get("U", "null")) == {"TMS": "http://a:1", "DJVN": "http://b:2"})

    # ---- (2) goc KHAC compose (compose bao loi ca file) — chi kiem an toan
    for name, src in [("nhay khong dong cuoi file", "A=1\nB='abc\n"),
                      ("khoa co cach", "A B=1\n"),
                      ("JSON khong nhay nhieu dong", 'U={\n "TMS": "x"\n}\nB=1\n'),
                      ("byte ngoai UTF-8 o khoa khac", b"X=\xff\xfe\nA=1\n"),
                      ("dong chi '='", "=v\nA=1\n")]:
        try:
            got = rd(src)
            ok = got.get("A", "1") == "1" or got.get("B") == "1"
        except Exception as e:  # noqa: BLE001
            ok = False
            print("   nem", type(e).__name__)
        check("read_env_file %s: khong nem loi, khoa khac con" % name, ok)

    # ---- (3) mes_step_env: file hong khong lot bi mat, chup_api ma 2 thay vi goi MES sai
    bad_files = [
        ("nhay khong dong o token roi URLS", 'EXTERNAL_API_TOKEN="%s\nMES_FACTORY_BASE_URLS=%s\n' % (SEC, URLS)),
        ("nhay khong dong o URLS", "MES_FACTORY_BASE_URLS='%s\nEXTERNAL_API_TOKEN=%s\n" % (URLS, SEC)),
        ("URLS la list JSON", "MES_FACTORY_BASE_URLS=[\"%s\"]\nEXTERNAL_API_TOKEN=%s\n" % (SEC, SEC)),
        ("URLS hong co bi mat", 'MES_FACTORY_BASE_URLS={"TMS":"http://u:%s@h:1"\nEXTERNAL_API_TOKEN=%s\n' % (SEC, SEC)),
        ("URLS userinfo", 'MES_FACTORY_BASE_URLS={"TMS":"http://u:%s@h:1","DJVN":"http://c:2"}\nEXTERNAL_API_TOKEN=%s\n'
         % (SEC, SEC)),
        ("URLS query token", 'MES_FACTORY_BASE_URLS={"TMS":"http://h:1/?t=%s","DJVN":"http://c:2"}\nEXTERNAL_API_TOKEN=x\n'
         % SEC),
        ("token byte hong", b"MES_FACTORY_BASE_URLS=" + URLS.encode() + b"\nEXTERNAL_API_TOKEN=" + SEC.encode() + b"\xff\n"),
        ("token NUL", "MES_FACTORY_BASE_URLS=%s\nEXTERNAL_API_TOKEN=%s\x00\n" % (URLS, SEC)),
        ("khoa lap token sau rong", "MES_FACTORY_BASE_URLS=%s\nEXTERNAL_API_TOKEN=%s\nEXTERNAL_API_TOKEN=\n" % (URLS, SEC)),
    ]
    for name, data in bad_files:
        env, why, logs, err = mes(data)
        txt = "\n".join(logs) + (why or "") + (err or "")
        check("mes_step_env %s: khong lot bi mat trong log / loi" % name, SEC not in txt)
        check("mes_step_env %s: chup_api tu choi (ma 2), khong goi MES (%r)" % (name, (err or "")[:80]), err is not None)

    # Hop le: ' # chu thich' sau token khong lot vao header; JSON nhieu dong CRLF nap duoc
    env, why, logs, err = mes("MES_FACTORY_BASE_URLS=%s\nEXTERNAL_API_TOKEN=%s # het han 30/09\n" % (URLS, SEC))
    check("mes_step_env token + ' # chu thich' -> token sach", err is None and env.get("EXTERNAL_API_TOKEN") == SEC)
    env, why, logs, err = mes("MES_FACTORY_BASE_URLS='{\r\n\r\n\"TMS\":\"http://127.0.0.1:9\",\r\n"
                              "\"DJVN\":\"http://127.0.0.1:9\"}'\r\nEXTERNAL_API_TOKEN=%s\r\n" % SEC)
    check("mes_step_env JSON nhieu dong CRLF + dong trong -> config OK", err is None and SEC not in "\n".join(logs))

    # ---- (4) step_env: byte hong o DW_READER_PASSWORD -> bo + CANH BAO, khong lot
    p = os.path.join(ROOT, "r.env")
    with open(p, "wb") as f:
        f.write(b"DW_READER_PASSWORD=" + SEC.encode() + b"\xfe\n")
    logs = []
    env = jd.step_env(ROOT, p, logs.append)
    check("step_env byte hong: khong dat mat khau, co CANH BAO, khong lot",
          "DW_READER_PASSWORD" not in env and any("CANH BAO" in s for s in logs) and not any(SEC in s for s in logs))

    # ---- (5) safe_url: khong lot userinfo / duong dan / query, khong nem
    for u in ["http://[::1]:9082/api/x?t=" + SEC, "https://u:%s@h:443/p#%s" % (SEC, SEC), "http://h:99999/" + SEC,
              "http://[::1", "", "http:///" + SEC, "http://[fe80::1%25eth0]:80/" + SEC]:
        try:
            s = cu.safe_url(u)
            ok = SEC not in s
        except Exception as e:  # noqa: BLE001
            ok = False
            print("   safe_url nem", type(e).__name__)
        check("safe_url %r khong lot / khong nem" % u.replace(SEC, "<S>"), ok)
    check("safe_url IPv6 giu cong", cu.safe_url("http://[::1]:9082/x").endswith(":9082"))
    # config chap nhan IPv6 hop le
    try:
        c = cu.config({"MES_FACTORY_BASE_URLS": '{"TMS":"http://[::1]:9082","DJVN":"http://127.0.0.1:9"}',
                       "EXTERNAL_API_TOKEN": "T"})
        ok = c["facs"]["TMS"]["base"] == "http://[::1]:9082"
    except cu.ChupError:
        ok = False
    check("config chap nhan URL IPv6 production", ok)
finally:
    shutil.rmtree(ROOT, ignore_errors=True)

print("KET QUA: %d/%d ca dung" % (n - fails, n))
print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
