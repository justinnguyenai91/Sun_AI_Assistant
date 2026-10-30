# -*- coding: utf-8 -*-
"""BAI 56 REST - the remaining functions whose internal technical messages
were still counted by the BAI 56 scanner (dw_reader.kg_index, mes_catalog
lookup_code, mo_hinh_mien.nap_b, yaml_chat._kiem_trung, plus the dw_reader
_kg_* helpers in the same file).

Contract under test (from the task, not from the product code):
  * internal technical error messages are short English codes in the code;
    the exception type is unchanged;
  * the scanner (tests/_bai56_quet_cau.py, shared with test_bai56) no longer
    counts any string in those functions, and no exception entry was added
    to tests/_bai56_viet_ngoai_le.py for them;
  * behaviour is unchanged: same failures are reported, with the same
    identifying details (key, positions, edge, type name).

Run: python tests/test_bai56_rest.py (from Backend). Prints 'DAT - 0 loi'.
"""
import asyncio
import io
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)

import yaml  # noqa: E402

import _bai56_quet_cau as scanner  # noqa: E402
import _bai56_viet_ngoai_le as exceptions  # noqa: E402

FAILS = []
TOTAL = [0]


def check(name, cond, detail=""):
    TOTAL[0] += 1
    if cond:
        print("DAT  %s" % name)
    else:
        FAILS.append(name)
        print("SAI  %s  %s" % (name, detail))


# ---------------------------------------------------------------- scanner
TARGETS = {
    "app/adapters/dw_reader.py": {"kg_index", "_kg_edge", "_kg_node_types_from_b", "_kg_rels_from_b"},
    "app/adapters/mes_catalog.py": {"lookup_code"},
    "app/dw/mo_hinh_mien.py": {"nap_b"},
    "app/yaml_chat.py": {"_kiem_trung"},
}
keys = scanner.khoa_khai_bao()
for rel, funcs in sorted(TARGETS.items()):
    with open(os.path.join(BACKEND, rel), encoding="utf-8") as fh:
        found = scanner.quet(fh.read(), rel, keys)
    bad = sorted(fn for (f, fn) in found if fn in funcs)
    check("scanner counts nothing in %s %s" % (rel, sorted(funcs)), not bad, str(found))
    listed = sorted(fn for (f, fn) in exceptions.VIET_NGOAI_LE if f == rel and fn in funcs)
    check("no exception entry added for %s" % rel, not listed, str(listed))

# ---------------------------------------------------------------- dw_reader
from app.adapters import dw_reader  # noqa: E402

try:
    dw_reader._kg_edge({"src_id": 1, "dst_id": 2, "rel": "r_x",
                        "src_type": "a", "dst_type": "b"}, rels={"r_y"})
    check("_kg_edge undeclared rel raises", False, "no exception")
except dw_reader.DwUnavailable as e:
    check("_kg_edge undeclared rel: DwUnavailable, short English code",
          str(e) == "kg edge rel undeclared", str(e))
edge = dw_reader._kg_edge({"src_id": 1, "dst_id": 2, "rel": "r_y",
                           "src_type": "a", "dst_type": "b"}, rels={"r_y"})
check("_kg_edge declared rel still returns the edge",
      edge["rel"] == "r_y" and edge["src_id"] == 1, str(edge))

_saved = os.environ.pop("DW_READ_ENABLED", None)
try:
    asyncio.run(dw_reader.kg_index("TMS"))
    check("kg_index switched off raises", False, "no exception")
except dw_reader.DwUnavailable as e:
    check("kg_index switched off: DwUnavailable, English code",
          str(e) == "warehouse reading switched off", str(e))
finally:
    if _saved is not None:
        os.environ["DW_READ_ENABLED"] = _saved

os.environ["DW_READ_ENABLED"] = "1"
try:
    asyncio.run(dw_reader.kg_index("TMS", node_types=[]))
    check("kg_index empty node types raises", False, "no exception")
except dw_reader.DwUnavailable as e:
    check("kg_index empty node types: DwUnavailable, English code",
          str(e) == "kg index: types empty", str(e))
finally:
    if _saved is None:
        os.environ.pop("DW_READ_ENABLED", None)
    else:
        os.environ["DW_READ_ENABLED"] = _saved
# ---------------------------------------------------------------- mes_catalog
from app.adapters import mes_catalog  # noqa: E402

_env_save = dict(os.environ)
for k in list(os.environ):
    if k.startswith("MES_FACTORY_BASE_URL") or k == "EXTERNAL_API_BASE_URL":
        os.environ.pop(k)
try:
    asyncio.run(mes_catalog.lookup_code("TMS", "SOME_CODE"))
    check("lookup_code without factory base raises", False, "no exception")
except RuntimeError as e:
    check("lookup_code without factory base: RuntimeError, English code",
          str(e) == "catalogue: factory base missing", str(e))
finally:
    os.environ.clear()
    os.environ.update(_env_save)
check("lookup_code of blank code is None, no network",
      asyncio.run(mes_catalog.lookup_code("TMS", "  ")) is None)

# ---------------------------------------------------------------- yaml_chat
from app import yaml_chat  # noqa: E402

try:
    yaml_chat.nap_chat(io.StringIO("a: 1\na: 2\n"))
    check("duplicate key raises", False, "no exception")
except yaml_chat.YamlTrungKhoa as e:
    check("duplicate key: YamlTrungKhoa with key, line:col and first line",
          re.search(r"key 'a' dup \(line 2:\d+, first 1\)", str(e)) is not None, str(e))
except yaml_chat.YamlChatLoi as e:
    check("duplicate key: YamlTrungKhoa with key, line:col and first line",
          False, type(e).__name__)

try:
    yaml_chat.nap_chat(io.StringIO("a: &a {p: 1}\nc: &c {q: 2}\nb:\n  <<: *a\n  <<: *c\n"))
    check("duplicate merge key raises", False, "no exception")
except yaml_chat.YamlTrungKhoa as e:
    check("duplicate merge key: message names '<<'", "key '<<' dup (line" in str(e), str(e))

merged = yaml_chat.nap_chat(io.StringIO("a: &a {p: 1}\nb: {<<: *a, q: 2}\n"))
check("merge key is not a duplicate", merged == {"a": {"p": 1}, "b": {"p": 1, "q": 2}}, str(merged))

# ---------------------------------------------------------------- mo_hinh_mien nap_b
from app.dw import mo_hinh_mien  # noqa: E402

with open(mo_hinh_mien.DUONG_B, encoding="utf-8") as fh:
    base_b = yaml.safe_load(fh)
check("valid B still loads", isinstance(mo_hinh_mien.nap_b(), dict))


def broken_b(mutate):
    import copy
    doc = copy.deepcopy(base_b)
    mutate(doc)
    fd, path = tempfile.mkstemp(suffix=".yaml")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        yaml.safe_dump(doc, fh, allow_unicode=True)
    try:
        mo_hinh_mien.nap_b(duong_b=path)
        return ""
    except mo_hinh_mien.MoHinhMienLoi as e:
        return str(e)
    finally:
        os.unlink(path)


msg = broken_b(lambda d: d["vai_tro_canh"]["chua"].append(dict(d["vai_tro_canh"]["chua"][3])))
check("nap_b duplicated edge: MoHinhMienLoi says 'twice' in English", "twice" in msg, msg[:160])
msg = broken_b(lambda d: d["ten_loai"].update(zone_x=d["ten_loai"]["zone"]))
check("nap_b unused type name: 'ten_loai unknown: zone_x'", "ten_loai unknown: zone_x" in msg, msg[:160])
msg = broken_b(lambda d: d["vai_tro_canh"]["chua"].append({"cha": "team", "con": "process"}))
check("nap_b two parents: reports 'process x2'", "process x2" in msg, msg[:200])
msg = broken_b(lambda d: d["kg"]["to_chuc"].update(goc="zone"))
check("nap_b wrong org root: 'to_chuc.goc zone invalid'", "to_chuc.goc 'zone' invalid" in msg, msg[:200])

print("%d/%d ca dung" % (TOTAL[0] - len(FAILS), TOTAL[0]))
print("DAT — 0 loi" if not FAILS else "CO LOI — %d loi" % len(FAILS))
sys.exit(1 if FAILS else 0)
