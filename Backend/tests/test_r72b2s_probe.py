"""M3 cross-review probe for 7.2-B round 3 (full URL for screen reads).

Independent expectations, stated from the task brief, not copied from
product tables:
- catalogue yaml paths are relative to the API prefix, so none of them
  may already start with the prefix (that would double it now that
  factory_url no longer de-duplicates);
- every callable GET path in the real screen CSV, built through
  factory_absolute_url, must come out as base + the path itself: the
  path part starts with '/', contains no '//', no '{x}' placeholder and
  no doubled '/api/rest/v1/api/' root;
- the screen read client must build its URL with factory_absolute_url
  and the catalogue adapter with factory_url (source-level wiring;
  reverting the read client to factory_url must turn this probe red).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)

from app.adapters import mes_cau_hinh, mes_catalog  # noqa: E402
from app.mes_screens import catalog as screen_catalog  # noqa: E402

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


BASE = "https://mes.example"
PREFIX = "/api/rest/v1"
env = {"MES_FACTORY_BASE_URL_FAC01": BASE, "EXTERNAL_API_PREFIX": PREFIX}

# Q1: catalogue yaml paths must not already carry the prefix.
endpoints = mes_catalog._load_endpoints()
check("catalogue yaml has endpoints", len(endpoints) >= 10, len(endpoints))
prefixed = [p for p in endpoints.values() if p.startswith(PREFIX)]
check("no catalogue yaml path already starts with the API prefix",
      not prefixed, prefixed)
bad_rel = [p for p in endpoints.values()
           if mes_cau_hinh.factory_url(env, "FAC01", p) != BASE + PREFIX + p]
check("factory_url builds base + prefix + path for every yaml path",
      not bad_rel, bad_rel[:5])

# Q1 wiring: each caller uses the function matching its path kind.
with open(os.path.join(BACKEND, "app", "mes_screens", "read_client.py"),
          encoding="utf-8") as f:
    read_client_src = f.read()
check("read_client builds screen URLs with factory_absolute_url",
      "factory_absolute_url(" in read_client_src)
check("read_client does not build screen URLs with factory_url",
      "mes_cau_hinh.factory_url(" not in read_client_src)
with open(os.path.join(BACKEND, "app", "adapters", "mes_catalog.py"),
          encoding="utf-8") as f:
    catalog_src = f.read()
check("catalogue adapter builds catalogue URLs with factory_url",
      "mes_cau_hinh.factory_url(" in catalog_src)

# Q2: every callable API in the real CSV builds a sane absolute URL.
cat = screen_catalog.load_catalog()
callable_paths = []
for screen in cat.screens.values():
    for api in screen.apis:
        if api.callable:
            callable_paths.append(api.path_template)
check("real CSV yields callable GET APIs", len(callable_paths) > 100,
      len(callable_paths))
not_slash = [p for p in callable_paths if not p.startswith("/")]
check("every callable path starts with /", not not_slash, not_slash[:5])
bad_url = []
for p in callable_paths:
    url = mes_cau_hinh.factory_absolute_url(env, "FAC01", p)
    path_part = url[len(BASE):] if url.startswith(BASE) else url
    if (path_part != p or "//" in path_part or "{x}" in path_part
            or (PREFIX + "/api/") in url):
        bad_url.append((p, url))
check("every callable path builds base + path verbatim (no //, no {x}, "
      "no doubled prefix)", not bad_url, bad_url[:5])
roots = sorted({p.split("/")[2] if p.count("/") > 2 else p
                for p in callable_paths})
print("info callable=%d distinct_roots=%s" % (len(callable_paths), roots))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
