# -*- coding: utf-8 -*-
"""MUSE-BAI57 — MOT nguon duy nhat cho "nha may song".

  (a) AST ratchet: trong Backend/app/**/*.py, khong con tap hop (tuple/list/set/dict)
      chua ca hai ma song FAC01 + DJVN1, hay ca hai ten nguon TMS + DJVN, ngoai file
      nguon factory_registry.py va cac ngoai le co ly do trong EXCEPTIONS.
      Ngoai le la anh xa DU LIEU theo nha may (schema / pk rieng tung nha may), khong
      phai danh sach, va khoa cua no da duoc kiem luc nap module (validate_*).
  (b) Gia lap them nha may thu ba vao nguon chung (sua LIVE_MAP tai cho) -> moi cho
      danh sach thay 3 nha may; anh xa thieu khoa -> ValueError ro rang.
  (c) Voi 2 nha may hien tai, cac ham da sua tra y het gia tri chup tu goc (baseline
      ghi truc tiep duoi day, lay tu chay goc truoc khi sua).

Chay:  python tests/test_bai57.py          (tu thu muc Backend; khong MES / DB)
"""
import ast
import importlib
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
APP = os.path.join(BACKEND, "app")
SOURCE_FILE = "app/planner/factory_registry.py"

# file (duong dan tuong doi tu Backend) -> ly do ngoai le. Moi muc BAT BUOC co ly do
# khong rong; muc khong ly do, hoac muc khong con vi pham nao, deu lam test do.
EXCEPTIONS = {
    "app/adapters/dw_reader.py": "SNAPSHOT_SCHEMA: schema snapshot rieng tung nha may (core_tms/core_djvn), "
        "khong phai danh sach; khoa kiem bang validate_factory_mapping luc nap.",
    "app/dw/chup_api.py": "DEFAULT_PKS: factoryPks rieng tung nha may (snapshot 18/09), "
        "khong phai danh sach; khoa kiem bang validate_factory_mapping luc nap.",
    "app/dw/build_core.py": "SUN_CORE_SRC/EQ_SRC: schema rieng tung nguon (core_tms/core_djvn, eq_tms/eq_djvn), "
        "khong phai danh sach; khoa nguon kiem bang validate_source_mapping luc nap.",
}


def _ly_do_hop_le(exceptions):
    return isinstance(exceptions, dict) and all(
        isinstance(k, str) and isinstance(v, str) and v.strip() for k, v in exceptions.items())


def _tap_hop_vi_pham(path):
    tree = ast.parse(open(path, encoding="utf-8").read())
    out = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            vals = [e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
            if ("FAC01" in vals and "DJVN1" in vals) or ("TMS" in vals and "DJVN" in vals):
                out.append(node.lineno)
        elif isinstance(node, ast.Dict):
            keys = [k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)]
            vals = [v.value for v in node.values if isinstance(v, ast.Constant) and isinstance(v.value, str)]
            if ("FAC01" in keys and "DJVN1" in keys) or ("FAC01" in vals and "DJVN1" in vals) \
                    or ("TMS" in keys and "DJVN" in keys):
                out.append(node.lineno)
    return out


# ---------------------------------------------------------------- (a) ratchet
check("ngoai le nao cung co ly do (muc khong ly do -> do)", _ly_do_hop_le(EXCEPTIONS))
check("ly do rong bi tu choi", not _ly_do_hop_le({"app/x.py": ""}))
check("ly do khoang trang bi tu choi", not _ly_do_hop_le({"app/x.py": "   "}))
vi_pham_theo_file = {}
for root, _dirs, files in os.walk(APP):
    for fn in sorted(files):
        if not fn.endswith(".py"):
            continue
        p = os.path.join(root, fn)
        rel = os.path.relpath(p, BACKEND).replace(os.sep, "/")
        if rel == SOURCE_FILE:
            continue
        found = _tap_hop_vi_pham(p)
        if found:
            vi_pham_theo_file[rel] = found
for rel, lines in sorted(vi_pham_theo_file.items()):
    check("ratchet: %s:%s la ngoai le co ly do" % (rel, lines), rel in EXCEPTIONS)
for rel in sorted(EXCEPTIONS):
    check("ngoai le %s van con vi pham (khong thua)" % rel, rel in vi_pham_theo_file)
check("ratchet: khong co file vi pham ngoai ngoai le", set(vi_pham_theo_file) <= set(EXCEPTIONS))

# test_bai59_chap_nhan.py: khong co dong _moi moi (goc co dung 3 dong: 672, 678, 680).
with open(os.path.join(HERE, "test_bai59_chap_nhan.py"), encoding="utf-8") as fh:
    dong_moi = [ln for ln in fh if "_moi" in ln]
check("bai59: khong co dong _moi moi (goc = 3 dong)", len(dong_moi) == 3)
# ---------------------------------------------------------------- (b) nha may thu ba
from app.planner import factory_registry as fr  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
from app.services import data_freshness as df  # noqa: E402
from app.adapters import tra_kho_guard as guard  # noqa: E402
from app.adapters import dw_reader as dr  # noqa: E402
from app.dw import ten_goi as tg, danh_muc_man_hinh as dm, xem_graph as xg, bat_thuong as bt, job_dem as jd  # noqa: E402

try:
    fr.LIVE_MAP["HAI"] = "FAC99"  # sua tai cho: load_raw.LIVE la cung object nen thay luon
    check("3 nha may: live_factories", fr.live_factories() == ("FAC01", "DJVN1", "FAC99"))
    check("3 nha may: load_raw.LIVE", tuple(lr.LIVE.values()) == ("FAC01", "DJVN1", "FAC99"))
    check("3 nha may: live_display_map", fr.live_display_map() == {"FAC01": "TMS", "DJVN1": "DJVN", "FAC99": "HAI"})
    check("3 nha may: api_code/is_production/display_name",
          fr.api_code("HAI") == "FAC99" and fr.is_production("HAI")
          and fr.display_name("FAC99_PROD") == "HAI" and fr.display_name("FAC99") == "FAC99 (Cloud/Test)")
    check("3 nha may: data_freshness.factories_in (khong neu nha may)",
          df.factories_in("") == (["FAC01", "DJVN1", "FAC99"], None))
    for mod in (tg, dm, xg, bt, jd):
        check("3 nha may: %s.live_factories()" % mod.__name__, mod.live_factories() == ("FAC01", "DJVN1", "FAC99"))
    importlib.reload(guard)
    check("3 nha may: tra_kho_guard.NHA_MAY sau reload", guard.NHA_MAY == ("FAC01", "DJVN1", "FAC99"))
    try:
        fr.validate_factory_mapping(dr.SNAPSHOT_SCHEMA, "dw_reader.SNAPSHOT_SCHEMA")
        check("anh xa thieu khoa FAC99 -> loi ro rang", False)
    except ValueError as e:
        check("anh xa thieu khoa FAC99 -> loi ro rang", "FAC99" in str(e) and "thieu" in str(e))
    try:
        fr.validate_factory_mapping({"FAC01": "a", "DJVN1": "b", "FAC99": "c"}, "test")
        check("anh xa du khoa -> khong loi", True)
    except ValueError:
        check("anh xa du khoa -> khong loi", False)
    try:
        fr.validate_factory_mapping({"FAC01": "a", "DJVN1": "b", "FAC99": "c", "FAC00": "d"}, "test")
        check("anh xa thua khoa -> loi", False)
    except ValueError as e:
        check("anh xa thua khoa -> loi", "thua" in str(e))
finally:
    fr.LIVE_MAP.pop("HAI", None)
    importlib.reload(guard)

# ---------------------------------------------------------------- (c) snapshot goc (2 nha may)
check("goc: live_factories", fr.live_factories() == ("FAC01", "DJVN1"))
check("goc: LIVE_MAP", fr.LIVE_MAP == {"TMS": "FAC01", "DJVN": "DJVN1"})
check("goc: load_raw.LIVE is LIVE_MAP", lr.LIVE is fr.LIVE_MAP)
check("goc: _codes", fr._codes() == {"TMS": "FAC01", "FAC01_PROD": "FAC01", "FAC01_CLOUD": "FAC01",
                                     "FAC01_TEST": "FAC01", "DJVN": "DJVN1", "DJVN1_PROD": "DJVN1",
                                     "DJVN1_CLOUD": "DJVN1", "DJVN1_TEST": "DJVN1"})
check("goc: is_production", [fr.is_production(k) for k in ("TMS", "DJVN", "FAC01_PROD", "DJVN1_PROD", "FAC01", "FAC01_CLOUD")] == [True, True, True, True, False, False])
check("goc: display_name", [fr.display_name(k) for k in ("TMS", "DJVN", "FAC01_PROD", "DJVN1_PROD", "FAC01", "FAC01_CLOUD", "DJVN1", "DJVN1_CLOUD", "FAC01_TEST", "XYZ")] == ["TMS", "DJVN", "TMS", "DJVN", "FAC01 (Cloud/Test)", "FAC01 (Cloud/Test)", "DJVN1 (Cloud/Test)", "DJVN1 (Cloud/Test)", "FAC01 (Cloud/Test)", "XYZ"])
check("goc: data_freshness", df.FACTORIES == ("FAC01", "DJVN1") and df.DISPLAY == {"FAC01": "TMS", "DJVN1": "DJVN"})
check("goc: guard", guard.NHA_MAY == ("FAC01", "DJVN1"))
check("goc: SNAPSHOT_SCHEMA", dr.SNAPSHOT_SCHEMA == {"FAC01": "core_tms", "DJVN1": "core_djvn"})
from app import ca_nhan as cn, ra_soat as rs, response_blocks as rb  # noqa: E402
from app.dw import chup_api as cap, build_core as bc, check_api as ca  # noqa: E402
check("goc: ca_nhan/ra_soat", cn._API_VE_KHOA == {"FAC01": "TMS", "DJVN1": "DJVN"} and rs.NHA_MAY_EVAL == {"FAC01": "TMS", "DJVN1": "DJVN"})
check("goc: response_blocks lua chon", rb.NHA_MAY_LUA_CHON == (("TMS", "production"), ("DJVN", "production"), ("FAC01_CLOUD", "test"), ("DJVN1_CLOUD", "test")))
check("goc: response_blocks web base", rb._DEFAULT_WEB_BASE == {"TMS": "http://192.168.1.49", "DJVN": "http://192.168.1.49", "FAC01_PROD": "http://192.168.1.49", "DJVN1_PROD": "http://192.168.1.49", "FAC01_CLOUD": "http://113.161.32.179:9080", "DJVN1_CLOUD": "http://113.161.32.179:9080", "FAC01": "http://113.161.32.179:9080", "DJVN1": "http://113.161.32.179:9080", "FAC01_TEST": "http://113.161.32.179:9080", "DJVN1_TEST": "http://113.161.32.179:9080"})
check("goc: response_blocks nhom", rb.nhom_nha_may() == [("production", ["TMS", "DJVN"]), ("test", ["FAC01_CLOUD", "DJVN1_CLOUD"])])
check("goc: chup_api/build_core/check_api", cap.DEFAULT_PKS == {"FAC01": "FAC01-6", "DJVN1": "DJVN1-13"} and bc.SUN_CORE_SRC == {"TMS": "core_tms", "DJVN": "core_djvn"} and bc.EQ_SRC == {"TMS": "eq_tms", "DJVN": "eq_djvn"} and ca.FOLDERS == {"TMS": "FAC01", "DJVN": "DJVN1"})
check("goc: dw scripts", tg.FACTORIES == ("FAC01", "DJVN1") and dm.FACTORIES == ("FAC01", "DJVN1") and xg.NHA_MAY == ("FAC01", "DJVN1") and bt.FACTORIES == ("FAC01", "DJVN1") and jd.CANH_BAO_NHA_MAY == ("FAC01", "DJVN1"))
from app.planner import nhieu_line as nl  # noqa: E402
check("goc: nhieu_line._nha_may_biet", nl._nha_may_biet() == {"FAC01", "DJVN1"})

print("DAT — 0 loi" if fails == 0 else "SAI — %d loi" % fails, "(%d ca)" % total)
sys.exit(1 if fails else 0)

