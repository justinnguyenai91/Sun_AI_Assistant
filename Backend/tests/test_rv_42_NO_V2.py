# -*- coding: utf-8 -*-
"""MUSE-R-42-NO-V2 reviewer tests (M1, round 2 cross-review of M2's V2 fix).

Expectations come from the V2 assignment, not from product code:
  1. Dropping ANY 'chua' edge from B must make nap_b fail with the
     specific role name (vai_tro_canh.chua), not a generic message.
     The round-1 reviewer test only covered chua edges #0 and #1.
  2. Dropping a non-'chua' edge must NOT be labelled as a 'chua' edge:
     it gets the generic assign-one-role message.
  3. A kg.to_chuc root that is not a 'chua' tree root must say so
     with the word 'chua' in the to_chuc.goc message.
  4. The eight canonical-only levels (factory, plant, team, group,
     part, work_station, stock, shift_info) must still be dropped by
     the planner validator, while real dimensions survive.
  5. Tools/templates tokens that are ontology dimensions with a cap
     (shift, equipment, processType) must resolve through that cap,
     a bogus token must still be reported, and removing a listed
     cap_khong_chieu level must re-expose its missing-dimension error.
"""
import copy
import os
import sys
import tempfile

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)

from app.dw import mo_hinh_mien as mhm  # noqa: E402
from app.planner.hieu_cau import _khoa_ontology, kiem_yeu_cau  # noqa: E402

fails = 0
total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    print(("DAT  " if cond else "SAI  ") + name + ((" | " + str(detail)[:200]) if (detail and not cond) else ""))
    if not cond:
        fails += 1


def nap_b_msg(b):
    path = os.path.join(tempfile.mkdtemp(prefix="rv42v2_"), "b.yaml")
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(b, f, allow_unicode=True)
    try:
        mhm.nap_b(duong_b=path)
    except Exception as e:  # noqa: BLE001
        return str(e)
    return ""


B0 = yaml.safe_load(open(mhm.DUONG_B, encoding="utf-8"))

# ---- 1. every remaining 'chua' edge (round-1 test covered only #0, #1) ----
for idx, edge in enumerate(B0["vai_tro_canh"]["chua"]):
    if idx < 2:
        continue
    b = copy.deepcopy(B0)
    b["vai_tro_canh"]["chua"].pop(idx)
    msg = nap_b_msg(b)
    check("nap_b drop chua #%d %s->%s -> specific vai_tro_canh.chua" % (idx, edge["cha"], edge["con"]),
          "vai_tro_canh.chua:" in msg, msg[:160])

# ---- 2. non-'chua' edges must not be mislabelled as 'chua' ----
for role, idx in (("tham_chieu", 1), ("phan_loai", 1)):
    edge = B0["vai_tro_canh"][role][idx]
    b = copy.deepcopy(B0)
    b["vai_tro_canh"][role].pop(idx)
    msg = nap_b_msg(b)
    check("nap_b drop %s #%d %s->%s -> generic, not vai_tro_canh.chua:" % (role, idx, edge["cha"], edge["con"]),
          "assign one role" in msg and "vai_tro_canh.chua:" not in msg, msg[:160])

# ---- 3. to_chuc root that is not a 'chua' root ----
for goc in ("plant", "line"):
    b = copy.deepcopy(B0)
    b["kg"]["to_chuc"]["goc"] = goc
    msg = nap_b_msg(b)
    check("nap_b to_chuc.goc=%s -> message names 'chua'" % goc,
          "to_chuc.goc" in msg and "chua" in msg, msg[:160])

# ---- 4. planner: canonical-only levels dropped, real dimensions kept ----
dims = _khoa_ontology("dimensions")
for k in ("factory", "plant", "team", "group", "part", "work_station", "stock", "shift_info"):
    check("planner whitelist has no %s" % k, k not in dims, sorted(dims))
for k in ("line", "equipment", "shift", "processType"):
    check("planner whitelist keeps %s" % k, k in dims, sorted(dims))
for chieu, mong in ((["factory"], []), (["stock", "line"], ["line"]),
                    (["shift_info", "shift"], ["shift"]), (["part", "equipment"], ["equipment"]),
                    (["work_station", "line"], ["line"]), (["team", "group", "line"], ["line"]),
                    (["plant", "model"], ["model"]), (["shift_info"], [])):
    out = kiem_yeu_cau({"kind": "data", "chieu": chieu}, "san luong theo nha may hom nay", {})
    check("kiem_yeu_cau %s -> %s" % (chieu, mong),
          out is not None and out.get("chieu") == mong,
          None if out is None else out.get("chieu"))

# ---- 5. luoc_do checker, via its own head (same exec trick as p0 tester) ----
src = open(os.path.join(HERE, "test_luoc_do.py"), encoding="utf-8").read()
dau = src[:src.index("A_PATH = os.path.join(CONFIG")]
ns = {"__file__": os.path.join(HERE, "test_luoc_do.py"), "__name__": "ld_head"}
exec(compile(dau, "test_luoc_do_head", "exec"), ns)
kiem, doc_yaml, doc_a = ns["kiem"], ns["doc_yaml"], ns["doc_a"]
CONFIG = ns["CONFIG"]
A_JSON, A_LOAI = doc_a(os.path.join(CONFIG, "luoc_do_mes.json"))
CFG = doc_yaml(CONFIG)
check("luoc_do base checker: 0 errors", len(kiem(CFG, A_JSON, A_LOAI)) == 0,
      kiem(CFG, A_JSON, A_LOAI)[:3])
for tok in ("shift", "equipment", "processType"):
    c = copy.deepcopy(CFG)
    c["tools.yaml"].setdefault("common_args", {})[tok] = None
    check("luoc_do new tools token %s resolves via ontology cap" % tok,
          len(kiem(c, A_JSON, A_LOAI)) == 0, kiem(c, A_JSON, A_LOAI)[:3])
c = copy.deepcopy(CFG)
c["tools.yaml"].setdefault("common_args", {})["chieu_la_xyz"] = None
check("luoc_do bogus token still reported",
      any("chieu_la_xyz" in l for l in kiem(c, A_JSON, A_LOAI)), kiem(c, A_JSON, A_LOAI)[:3])
for cap in ("stock", "plant"):
    c = copy.deepcopy(CFG)
    c["ontology.yaml"]["cap_khong_chieu"] = [x for x in c["ontology.yaml"]["cap_khong_chieu"] if x != cap]
    check("luoc_do removing %s from cap_khong_chieu re-exposes its error" % cap,
          any("thieu chieu cho cap `%s`" % cap in l for l in kiem(c, A_JSON, A_LOAI)),
          [l for l in kiem(c, A_JSON, A_LOAI) if "thieu chieu" in l])

# ---- 6. B42b: no line of core_98_kg.sql may exceed 125 characters ----
sql_path = os.path.join(BACKEND, "app", "dw", "sql", "core_98_kg.sql")
long_lines = [(i + 1, len(l.rstrip("\n"))) for i, l in enumerate(open(sql_path, encoding="utf-8")) if len(l.rstrip("\n")) > 125]
check("core_98_kg.sql: no line > 125 chars", not long_lines, long_lines[:3])

print("%d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi" if not fails else "CO LOI — %d loi" % fails)
sys.exit(1 if fails else 0)
