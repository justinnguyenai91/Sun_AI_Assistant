# -*- coding: utf-8 -*-
"""MHM-P0 — quet_luoc_do: ban JSON va Markdown ra tu CUNG ket qua quet; so_sanh bat doi luoc do; main --json ghi file
va tra ma 6 khi doi. Du lieu gia (khong pg_restore, khong DB). Dot bien: bo mot canh / them bang -> so_sanh phai bao."""
import copy
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from app.dw import quet_luoc_do as q  # noqa: E402

fails = 0
total = 0


def check(name, cond, chi_tiet=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, chi_tiet)


def kq(bang_them=()):
    bang = {"t_md_factory": ["factory_code"], "t_md_plant": ["plant_id", "factory_code"],
            "t_md_line": ["line_id", "plant_id"], "t_md_x_history": ["a"], "other": ["a"]}
    for b in bang_them:
        bang[b] = ["a"]
    fk = [("t_md_plant", ["factory_code"], "t_md_factory", ["factory_code"], "fk1"),
          ("t_md_line", ["plant_id"], "t_md_plant", ["plant_id"], "fk2"),
          ("t_md_line", ["factory_code"], "t_md_factory", ["factory_code"], "fk3")]  # bac cau -> bi bo
    canh, tu_tro, ra_ngoai = q.canh_cha_con(bang, fk)
    dong = {b: 3 for b in bang if b.startswith("t_md_")}
    r = {"file": "/x/TMS_backup.sql", "bang": bang, "canh": canh, "tu_tro": tu_tro, "ra_ngoai": ra_ngoai, "dong": dong}
    return {"TMS": r, "DJVN": copy.deepcopy(r)}


KQ = kq()
J = q.ve_json(KQ, {"t_md_line"})
nm = J["nha_may"]["TMS"]
check("loai cap = t_md_* tru *_history: %s" % sorted(nm["loai_cap"]),
      sorted(nm["loai_cap"]) == ["t_md_factory", "t_md_line", "t_md_plant"])
check("canh rut gon bac cau: chi line>plant, plant>factory (%s)" % nm["canh"],
      [(c["con"], c["cha"], c["nguon"]) for c in nm["canh"]] == [("t_md_line", "t_md_plant", "fk"),
                                                                  ("t_md_plant", "t_md_factory", "fk")]
      and nm["bo_bac_cau"] == 1)
check("so dong + co kho + goc", nm["loai_cap"]["t_md_line"] == {"so_dong": 3, "kho": True, "goc": False, "le": False}
      and nm["loai_cap"]["t_md_factory"]["goc"] is True)
md = q.ve_markdown(KQ, {"t_md_line"})
check("Markdown cung ket qua: co cay factory > plant > line", "**t_md_factory**" in md and "**t_md_line [kho]**" in md)
check("JSON tuan tu hoa duoc va khong co dau thoi gian", "tao_luc" not in json.dumps(J) and json.loads(json.dumps(J)) == J)
check("so_sanh ban giong nhau -> []", q.so_sanh(J, copy.deepcopy(J)) == [])
J2 = copy.deepcopy(J)
J2["nha_may"]["TMS"]["loai_cap"]["t_md_dot_bien"] = {"so_dong": 1}
check("dot bien: them bang -> so_sanh bao", any("them bang t_md_dot_bien" in x for x in q.so_sanh(J, J2)))
J3 = copy.deepcopy(J)
J3["nha_may"]["DJVN"]["canh"].pop()
check("dot bien: bo mot canh o DJVN -> so_sanh bao", any(x.startswith("DJVN: mat canh") for x in q.so_sanh(J, J3))
      or any(x.startswith("DJVN: them canh") for x in q.so_sanh(J3, J)))
J4 = copy.deepcopy(J)
J4["nha_may"]["TMS"]["loai_cap"]["t_md_line"]["so_dong"] = 999
check("chi so dong doi -> KHONG coi la luoc do doi", q.so_sanh(J, J4) == [])
J5 = copy.deepcopy(J)
J5["nha_may"]["TMS"]["canh"][0]["nguon"] = "ten"
check("dot bien: nguon canh fk -> ten -> so_sanh bao", len(q.so_sanh(J, J5)) >= 2)

# main --json / --so-sanh voi doc_luoc_do gia
tmp = tempfile.mkdtemp(prefix="sun_test_quet_luoc_do_")
saved = (q.doc_luoc_do, q.dem_dong, q.LUOC_DO_REPO)
try:
    state = {"them": ()}

    def gia_doc(_f):
        r = kq(state["them"])["TMS"]
        fk = [("t_md_plant", ["factory_code"], "t_md_factory", ["factory_code"], "fk1"),
              ("t_md_line", ["plant_id"], "t_md_plant", ["plant_id"], "fk2")]
        return r["bang"], fk
    q.doc_luoc_do, q.dem_dong = gia_doc, lambda f, b: 3
    q.LUOC_DO_REPO = os.path.join(tmp, "khong_co.json")
    out = os.path.join(tmp, "luoc.json")
    argv = ["--backup", "TMS=/x/f.sql", "--manifest", os.path.join(tmp, "m.json"), "--json", out, "--so-sanh"]
    rc = q.main(argv)
    check("lan dau (chua co ban truoc) -> ma 0, ghi JSON", rc == 0 and os.path.exists(out))
    check("lan 2 cung luoc do -> ma 0", q.main(argv) == 0)
    state["them"] = ("t_md_moi",)
    rc = q.main(argv)
    check("luoc do doi (them bang) -> ma %d" % q.EXIT_DOI, rc == q.EXIT_DOI)
    check("ban moi da ghi de (bao mot lan)", "t_md_moi" in json.load(open(out, encoding="utf-8"))["nha_may"]["TMS"]["loai_cap"]
          and q.main(argv) == 0)
finally:
    q.doc_luoc_do, q.dem_dong, q.LUOC_DO_REPO = saved
    shutil.rmtree(tmp, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
