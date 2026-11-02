# -*- coding: utf-8 -*-
"""MUSE-51-G2 acceptance (design 5.1 section 4, cases A11-A15), written BEFORE the code.

A11: frame kinds for the organisation levels (xuong/to/nhom/bo_phan) resolve through
     node_resolver.resolve against a fake KG index holding plant/team/group/part nodes.
A12: a frame naming two factories resolves nha_may to the API codes of those factories
     (design 3.4: thuc_the.nha_may_trong_cau + factory_registry.api_code; the design table
     names the factories TMS and DJVN, whose API codes are FAC01 and DJVN1).
A13: the headquarters names of B (hq ten_vi/ten_en/ten_ko, read through mo_hinh_mien.nap_b)
     resolve to the B headquarters code.
A14: a nha_may_nguyen_van element that is not a factory yields no nha_may key and a
     chua_hieu entry of kind doi_tuong carrying the verbatim text.
A15: with the flags off, prompt and cache key stay byte-identical to the original commit
     (sha fixtures already pinned by test_rv_35_G2_V2 and test_hieu_cau_thoi_gian), and the
     new kinds never enter the prompt catalogue while a flag is off.

Deterministic, no LLM / MES / DB / network. Run (from Backend):
    python3 tests/test_51_frame_factory.py
"""
import hashlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import logging  # noqa: E402

logging.disable(logging.CRITICAL)

os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:300],))


# ------------------------------------------------------------------ fixtures
try:
    import yaml

    with open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8") as f:
        ONTOLOGY = yaml.safe_load(f)
    KHUNG = ONTOLOGY.get("khung") or {}
except Exception as e:  # noqa: BLE001
    KHUNG = {}
    print("SAI  ontology load -> %r" % (e,))
    fails += 1
    total += 1

try:
    from app.dw import mo_hinh_mien

    B = dict(mo_hinh_mien.nap_b())
    B["doi_tuong_loai"] = dict(KHUNG.get("doi_tuong_loai") or {})
    B_ERR = None
except Exception as e:  # noqa: BLE001
    B, B_ERR = None, "%s: %s" % (type(e).__name__, e)

from app.planner import factory_registry as fr  # noqa: E402
from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import node_resolver  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.dw import gio_vn  # noqa: E402


def frame(sentence, nha_may_nguyen_van=None, args=None, doi_tuong=None):
    """One kiem_khung call for a data sentence; returns the cleaned frame or None."""
    khung = {"loai_cau": "data"}
    if nha_may_nguyen_van is not None:
        khung["nha_may_nguyen_van"] = nha_may_nguyen_van
    if doi_tuong is not None:
        khung["doi_tuong"] = doi_tuong
    obj = {"khung": khung}
    if args is not None:
        obj["args"] = args
    return hc.kiem_khung(obj, sentence, {})


def chua_hieu_has(out, text, kind="doi_tuong"):
    return any(isinstance(x, dict) and x.get("nguyen_van") == text and x.get("loai") == kind
               for x in (out or {}).get("chua_hieu") or [])


# ------------------------------------------------------------------ A11: organisation kinds
MAP = (KHUNG.get("doi_tuong_loai") or {})
for kind, want in (("xuong", "plant"), ("to", "team"), ("nhom", "group"), ("bo_phan", "part")):
    check("A11 ontology doi_tuong_loai %s" % kind, MAP.get(kind) == want, MAP.get(kind))

LOC = KHUNG.get("loc_theo_cap") or {}
for level in ("plant", "team", "group"):
    check("A11 ontology loc_theo_cap has %s (null: no MES filter key exists)" % level,
          level in LOC and LOC[level] is None, LOC.get(level, "<missing>"))

FAKE_INDEX = {
    "FAC01": {
        "factory": "FAC01",
        "version": "fake-51",
        "nodes": [
            {"node_type": "factory", "node_id": 1, "code": "FAC01", "name": "TMS", "aliases": []},
            {"node_type": "plant", "node_id": 10, "code": "PLANT2", "name": "Xưởng 2", "aliases": []},
            {"node_type": "team", "node_id": 11, "code": "TEAM-A", "name": "Tổ A", "aliases": []},
            {"node_type": "group", "node_id": 12, "code": "GROUP-A", "name": "Nhóm A", "aliases": []},
            {"node_type": "part", "node_id": 13, "code": "PART-A", "name": "Bộ phận A", "aliases": []},
        ],
        "edges": [
            {"rel": "chua", "src_type": "factory", "src_id": 1, "dst_type": "plant", "dst_id": 10},
            {"rel": "chua", "src_type": "plant", "src_id": 10, "dst_type": "team", "dst_id": 11},
            {"rel": "chua", "src_type": "team", "src_id": 11, "dst_type": "group", "dst_id": 12},
            {"rel": "chua", "src_type": "group", "src_id": 12, "dst_type": "part", "dst_id": 13},
        ],
    }
}

check("A11 B loads", B is not None, B_ERR)
if B is not None:
    for text, kind, want_type, want_id in (("xưởng 2", "xuong", "plant", 10),
                                           ("tổ A", "to", "team", 11),
                                           ("nhóm A", "nhom", "group", 12),
                                           ("bộ phận A", "bo_phan", "part", 13)):
        out = frame("sản lượng %s hôm nay" % text, doi_tuong=[{"nguyen_van": text, "loai": kind}])
        check("A11 frame keeps kind %s" % kind,
              bool(out) and any(d.get("loai") == kind for d in out.get("doi_tuong") or []), out)
        res = node_resolver.resolve([{"nguyen_van": text, "loai": kind}], FAKE_INDEX, "FAC01", B)
        got = (res.get("resolved") or [{}])[0]
        check("A11 resolve %s -> %s" % (kind, want_type),
              got.get("node_type") == want_type and got.get("node_id") == want_id, res)

# ------------------------------------------------------------------ A12: two factories
check("A12 factory_registry maps TMS/DJVN to API codes",
      fr.api_code("TMS") == "FAC01" and fr.api_code("DJVN") == "DJVN1",
      (fr.api_code("TMS"), fr.api_code("DJVN")))
out = frame("sản lượng TMS và DJVN hôm nay", ["TMS", "DJVN"])
check("A12 nha_may is the API codes in sentence order", (out or {}).get("nha_may") == ["FAC01", "DJVN1"], out)
out = frame("sản lượng DJVN và TMS hôm nay", ["DJVN", "TMS", "DJVN"])
check("A12 order follows the elements, duplicates dropped", (out or {}).get("nha_may") == ["DJVN1", "FAC01"], out)
out = frame("sản lượng TMS hôm nay", "TMS")
check("A12 single string form", (out or {}).get("nha_may") == ["FAC01"], out)
check("A12 string form keeps nha_may_nguyen_van", (out or {}).get("nha_may_nguyen_van") == "TMS", out)



# ------------------------------------------------------------------ A13: headquarters names from B
hq = (B or {}).get("hq") or {}
hq_code = hq.get("ma")
for lang_key, sentence, element in (("ten_vi", "sản lượng toàn công ty hôm nay", "toàn công ty"),
                                    ("ten_en", "company-wide production today", "company-wide"),
                                    ("ten_ko", "전사 생산량 오늘", "전사")):
    names = hq.get(lang_key) or []
    check("A13 B hq names exist (%s)" % lang_key, element in names, names)
    out = frame(sentence, element)
    check("A13 %s -> [%s]" % (lang_key, hq_code), (out or {}).get("nha_may") == [hq_code], out)

# Mutation guard for A13: the headquarters names must come from B, never from literals in the code.
with open(os.path.join(BACKEND, "app", "planner", "hieu_cau.py"), encoding="utf-8") as f:
    HIEU_CAU_SRC = f.read()
for lang_key in ("ten_vi", "ten_en", "ten_ko"):
    for name in hq.get(lang_key) or []:
        check("A13 no hard-coded headquarters name in hieu_cau.py (%s)" % name, name not in HIEU_CAU_SRC, name)

# ------------------------------------------------------------------ A13b (T1B): unaccented headquarters name
# Measured on the root commit: ten_chuan alone does NOT match "toan cong ty" against the B name
# "toàn công ty"; only the diacritic-stripped comparison did. That comparison now lives in the
# domain model (ten_chuan with strip_diacritics=True), so the behaviour stays and the second normalizer is gone.
_hq_names_t1b = tuple(x for _k in ("ten_vi", "ten_en", "ten_ko") for x in (hq.get(_k) or []))
out = frame("san luong toan cong ty hom nay", "toan cong ty")
check("A13b unaccented verbatim resolves to the headquarters code", (out or {}).get("nha_may") == [hq_code], out)
out = frame("san luong toan cong ty hom nay", "toàn công ty")
check("A13b accented element on an unaccented sentence resolves to the headquarters code",
      (out or {}).get("nha_may") == [hq_code], out)
out = frame("san luong toan cong tys hom nay", "toan cong tys")
check("A13b near-miss unaccented element is not headquarters", bool(out) and "nha_may" not in out, out)

from app.planner import node_filters as _nf_t1b  # noqa: E402

check("T1B is_headquarters_name matches the unaccented headquarters name",
      _nf_t1b.is_headquarters_name("toan cong ty", _hq_names_t1b))
check("T1B is_headquarters_name matches the upper-case unaccented headquarters name",
      _nf_t1b.is_headquarters_name("TOAN CONG TY", _hq_names_t1b))
check("T1B is_headquarters_name rejects a near-miss unaccented name",
      not _nf_t1b.is_headquarters_name("toan cong tys", _hq_names_t1b))

# T1B source guard: no call to a second B-name normalizer may remain outside the domain model.
with open(os.path.join(BACKEND, "app", "planner", "node_filters.py"), encoding="utf-8") as f:
    NODE_FILTERS_SRC = f.read()
check("T1B node_filters has no _bo_dau call or hieu_cau normalizer import",
      "_bo_dau" not in NODE_FILTERS_SRC and "from app.planner.hieu_cau import" not in NODE_FILTERS_SRC)
check("T1B node_filters does no Unicode normalization or casefold of its own",
      "unicodedata" not in NODE_FILTERS_SRC and ".casefold(" not in NODE_FILTERS_SRC)

# ------------------------------------------------------------------ A14: not a factory
out = frame("sản lượng Hà Nội hôm nay", "Hà Nội")
check("A14 no nha_may key", bool(out) and "nha_may" not in out, out)
check("A14 chua_hieu carries the verbatim text as doi_tuong", chua_hieu_has(out, "Hà Nội"), out)
out = frame("sản lượng TMS và Hà Nội hôm nay", ["TMS", "Hà Nội"])
check("A14 mixed list keeps the resolved factory only", (out or {}).get("nha_may") == ["FAC01"], out)
check("A14 mixed list still reports the unresolved element", chua_hieu_has(out, "Hà Nội"), out)
out = frame("sản lượng hôm nay", "Đà Nẵng")
check("A14 element that is not a substring is dropped silently",
      bool(out) and "nha_may" not in out and not chua_hieu_has(out, "Đà Nẵng"), out)
out = frame("sản lượng hôm nay")
check("A14 no nha_may_nguyen_van -> no nha_may key", bool(out) and "nha_may" not in out, out)

# Old contract: args.factory is decided by the old rules alone, never by the new nha_may field,
# and nha_may is resolved from nha_may_nguyen_van, never from args.factory (mutation guard).
out = frame("sản lượng TMS và DJVN hôm nay", ["DJVN"], args={"factory": "FAC01"})
check("contract: args.factory unchanged", ((out or {}).get("args") or {}).get("factory") == "FAC01", out)
check("contract: nha_may comes from nha_may_nguyen_van, not args.factory",
      (out or {}).get("nha_may") == ["DJVN1"], out)



# ------------------------------------------------------------------ A15: flags off, byte-identical
OLD_KINDS = "may, tram, cong_doan, line, model, ncc, vat_tu, nhan, lo, serial, cua_toi"
ADDED_43 = OLD_KINDS + ", ca, kho, bin, khu, nhom_may, loai_may"
ADDED_51 = ADDED_43 + ", xuong, to, nhom, bo_phan"
_env = {k: os.environ.get(k) for k in ("HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN")}


def set_flags(khung, thoi_gian):
    os.environ["HIEU_CAU_KHUNG"] = khung
    os.environ["HIEU_CAU_THOI_GIAN"] = thoi_gian


def catalogue_segment():
    line = ts._khung_danh_muc()
    return line.split(" | ")[0].split("doi_tuong.loai: ", 1)[-1] if "doi_tuong.loai: " in line else ""


try:
    set_flags("tat", "tat")
    msgs = ts._build_messages("loi thang truoc", {}, "vi", khung=ts.che_do_khung() != "tat")
    prompt = msgs[0]["content"]
    check("A15 off: prompt length", len(prompt) == 4265, len(prompt))
    check("A15 off: prompt sha (test_rv_35_G2_V2 fixture)",
          hashlib.sha256(prompt.encode()).hexdigest()
          == "3ae4759cd7d74d181d4c8b73fc4f02c6d45cc9adf6a2a6909e8a521e4c1e90c9",
          hashlib.sha256(prompt.encode()).hexdigest())
    ctx = {}
    formula = hashlib.sha1(("loi thang truoc" + "|" + json.dumps({k: ctx.get(k) for k in sorted(ctx)},
                                                                  ensure_ascii=False, default=str)
                            + "|vi|" + gio_vn.hom_nay().isoformat()
                            + ("|an_tra_kho" if ts._an_tra_kho.get() else "")
                            + ("|khung" if ts.che_do_khung() != "tat" else "")).encode("utf-8")).hexdigest()[:24]
    check("A15 off: cache key equals the original formula", ts._khoa_cache("loi thang truoc", {}, "vi") == formula,
          ts._khoa_cache("loi thang truoc", {}, "vi"))
    set_flags("bong", "tat")
    msgs = ts._build_messages("loi thang truoc", {}, "vi", khung=True)
    prompt = msgs[0]["content"]
    check("A15 frame-on/time-off: prompt sha (test_hieu_cau_thoi_gian fixture)",
          hashlib.sha256(prompt.encode()).hexdigest()
          == "fc79229ac1cee11c3bdc55bede0c769f99262af087cf47dfb82058c2d7d75f74",
          hashlib.sha256(prompt.encode()).hexdigest())
    check("A15 catalogue with time flag off has no added kinds", catalogue_segment() == OLD_KINDS, catalogue_segment())
    set_flags("tat", "bat")
    check("A15 catalogue with frame flag off has no 5.1 kinds", catalogue_segment() == ADDED_43, catalogue_segment())
    set_flags("bat", "bat")
    check("A15 catalogue with both flags on lists the 5.1 kinds last", catalogue_segment() == ADDED_51, catalogue_segment())
finally:
    for k, v in _env.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)

