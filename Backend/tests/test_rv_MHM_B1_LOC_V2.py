# -*- coding: utf-8 -*-
"""Reviewer guard test for MUSE-R-MHM_B1_LOC_V2 (cross-review of MUSE-MHM-B1-LOC-V2).

No error was found in the reviewed article, so this is not a red test on the
article's code: every check below PASSES on the article's code and FAILS on
the pre-fix code. It guards the properties the review verified: (a) bai56
reports no unlisted strings in app/dw/quet_luoc_do.py, (b) the committed
luoc_do_mes.json source value equals the value ve_json now produces and
its JSON keys are unchanged, (c) ve_markdown keeps all counts, sources,
trees, orphans, self-references, multiple parents, external keys and
cross-plant differences on fixtures the article did not list. It does not
copy any product table or regex; it checks behaviour through the scanner
and through the public ve_json / ve_markdown outputs.

Run: python tests/test_rv_MHM_B1_LOC_V2.py (from Backend).
"""
import copy
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import _bai56_quet_cau as _qc  # noqa: E402
import _bai56_viet_ngoai_le as _vnl  # noqa: E402
from app.dw import quet_luoc_do as q  # noqa: E402

fails = 0
total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS  " if cond else "FAIL  ") + name + (" | %s" % detail if detail and not cond else ""))
    if not cond:
        fails += 1


def build(extra_bang=None, extra_fk=()):
    bang = {"t_md_factory": ["factory_code"], "t_md_plant": ["plant_id", "factory_code", "i_factory_code"], "t_md_line": ["line_id", "plant_id", "plant_i_factory_code", "final_yn"], "t_md_x_history": ["a"], "other": ["a"]}
    fk = [("t_md_plant", ["factory_code"], "t_md_factory", ["factory_code"], "fk1"), ("t_md_line", ["plant_id", "plant_i_factory_code"], "t_md_plant", ["plant_id", "i_factory_code"], "fk2"), ("t_md_line", ["factory_code"], "t_md_factory", ["factory_code"], "fk3")]
    bang.update(extra_bang or {})
    fk.extend(extra_fk)
    canh, tu_tro, ra_ngoai = q.canh_cha_con(bang, fk)
    dong = {b: 3 for b in bang if b.startswith("t_md_")}
    return {"file": "/x/TMS_backup.sql", "bang": bang, "canh": canh, "tu_tro": tu_tro, "ra_ngoai": ra_ngoai, "dong": dong, "khoa": {"t_md_factory": ["factory_code"], "t_md_plant": ["plant_id", "i_factory_code"], "t_md_line": ["line_id", "i_factory_code"]}}


# (a) Scanner verdict on the shipped file.
rel = "app/dw/quet_luoc_do.py"
with open(os.path.join(BACKEND, rel), encoding="utf-8") as fh:
    found = _qc.quet(fh.read(), rel, _qc.khoa_khai_bao())
unlisted = sorted(k for k in found if k not in _vnl.VIET_NGOAI_LE)
check("bai56: quet_luoc_do.py has no unlisted strings", not unlisted, str(unlisted))

# (b) JSON source consistency and unchanged keys.
base = build()
with open(os.path.join(BACKEND, "app", "config", "luoc_do_mes.json"), encoding="utf-8") as fh:
    committed = json.load(fh)
check("JSON source equals ve_json source", q.ve_json({"TMS": base}, set())["nguon"] == committed["nguon"], committed["nguon"])
check("JSON keys unchanged", sorted(committed.keys()) == ["nguon", "nha_may", "phien_ban"])
check("ve_json plant keys unchanged", sorted(q.ve_json({"TMS": base}, set())["nha_may"]["TMS"].keys()) == ["bang_lich_su", "bo_bac_cau", "canh", "file", "loai_cap", "ra_ngoai", "tu_tro"])

# (c1) Base markdown: counts, sources, tree, no-difference branch.
md = q.ve_markdown({"TMS": base, "DJVN": copy.deepcopy(base)}, {"t_md_line"})
for line in ("sources: TMS `TMS_backup.sql`, DJVN `TMS_backup.sql`", "base-plant: TMS", "t_md_tables: 4", "history-tables: 1", "examined-tables: 3", "direct-edges: 2", "fk-edges: 2", "name-inferred-edges: 0", "dropped-transitive-edges: 1", "roots: 1", "orphans: 0", "loaded-into: mes_raw", "loaded-from: load_manifest", "legend: (ten)=name-inferred", "legend: (ten)=no-FK", "legend: \u21ba=self-referencing", "legend: \u21c8=multiple-parents"):
    check("base markdown keeps: %s" % line, line in md)
check("base markdown keeps tree factory > plant > line", "**t_md_factory**" in md and "**t_md_line [kho]**" in md and "via `plant_id`" in md)
check("base markdown keeps no-difference branch", "- No difference" in md and "same-tables,same-edges" in md)

# (c2) Rich fixture not listed by the article: orphan, self-reference,
# multiple parents, name-inferred edge, external key.
rich = build({"t_md_orphan": ["orphan_id"], "t_md_node": ["node_id"], "t_md_dept": ["dept_id"], "t_md_assign": ["assign_id", "plant_id", "dept_id"], "t_md_shift": ["shift_id", "plant_id"]}, [("t_md_node", ["node_id"], "t_md_node", ["node_id"], "fk_self"), ("t_md_assign", ["plant_id"], "t_md_plant", ["plant_id"], "fk_a1"), ("t_md_assign", ["dept_id"], "t_md_dept", ["dept_id"], "fk_a2"), ("t_md_line", ["common_id"], "t_common_code", ["common_id"], "fk_ext")])
md_rich = q.ve_markdown({"TMS": rich}, {"t_md_line"})
check("rich markdown keeps orphan and self-reference", "- t_md_orphan" in md_rich and "- t_md_node" in md_rich and "\u21ba `node_id`" in md_rich)
check("rich markdown keeps multiple parents", "\u21c8 parents: t_md_dept, t_md_plant" in md_rich)
check("rich markdown keeps name-inferred edge", "**t_md_shift**" in md_rich and "via `plant_id` (name)" in md_rich)
check("rich markdown keeps external key", "- t_md_line \u2192 t_common_code(common_id)" in md_rich)

# (c3) Cross-plant difference branch.
djvn = build({"t_md_process": ["process_id", "line_id"]}, [("t_md_process", ["line_id"], "t_md_line", ["line_id"], "fk_p")])
md_diff = q.ve_markdown({"TMS": base, "DJVN": djvn}, {"t_md_line"})
check("diff markdown keeps tables-only-in and edges-only-in", "- tables-only-in DJVN: t_md_process" in md_diff and "- edges-only-in DJVN: t_md_process\u2192t_md_line" in md_diff)

print("RESULT: %d failed / %d cases" % (fails, total))
sys.exit(1 if fails else 0)
