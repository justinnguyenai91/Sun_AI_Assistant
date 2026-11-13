"""S2 cross-review probe for 7.2 slice B (full factory URL).

Screen catalog paths are absolute paths observed in MES traffic. Only
some start with EXTERNAL_API_PREFIX (/api/rest/v1); others start with
/api/rest/authentication, /api/rest/document-request, /api/rest/bom.
Adding the prefix in front of those gives /api/rest/v1/api/rest/...
"""
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from app.adapters import mes_cau_hinh  # noqa: E402

fails = 0
total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    if cond:
        print("ok  ", name)
    else:
        fails += 1
        print("SAI ", name, str(detail)[-400:])


env = {"MES_FACTORY_BASE_URL_FAC01": "https://mes.example", "EXTERNAL_API_PREFIX": "/api/rest/v1"}
for path in ("/api/rest/authentication/menu/search", "/api/rest/document-request/search", "/api/rest/bom/search"):
    url = mes_cau_hinh.factory_absolute_url(env, "FAC01", path)
    check("screen path %s keeps its own root" % path, url == "https://mes.example" + path, url)

check("catalogue yaml path still gets the prefix",
      mes_cau_hinh.factory_url(env, "FAC01", "/operation/line/search-v2")
      == "https://mes.example/api/rest/v1/operation/line/search-v2")
with open(os.path.join(os.path.dirname(HERE), "app", "mes_screens", "read_client.py"), encoding="utf-8") as f:
    check("read_client builds screen URLs with factory_absolute_url", "factory_absolute_url(" in f.read())

csv_path = os.path.join(os.path.dirname(HERE), "app", "mes_screens", "screen_api_catalog.csv")
if os.path.exists(csv_path):
    with open(csv_path, encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r["method"] == "GET"]
    doubled = [r["api"] for r in rows
               if "/api/rest/v1/api/" in mes_cau_hinh.factory_absolute_url(env, "FAC01", r["api"])]
    check("no GET catalog path gets a doubled /api root", not doubled, (len(doubled), sorted(set(doubled))[:5]))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
