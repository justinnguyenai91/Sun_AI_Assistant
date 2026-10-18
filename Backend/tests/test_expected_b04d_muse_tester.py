# -*- coding: utf-8 -*-
"""Ca pha cua tester cho MUSE-C1 vong 3 (expected.py: _row_id, _junk_token, _key_part_ok).
Chi stdlib + du lieu gia; khong doc snapshot, khong mang, khong xoa gi.
Ca [NEN] chi in INFO, khong tinh hong. Chay: python tests/test_expected_b04d_muse_tester.py (tu Backend).
"""
import io
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "eval"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import expected as ex  # noqa: E402

fails = []
n = [0]


def ca(ten, cond, info=False):
    n[0] += 1
    if info:
        print("INFO-%s %s" % ("tot" if cond else "loi", ten))
    elif not cond:
        fails.append(ten)
        print("SAI ", ten)


RAC = ["N/A", "n/a", "na", "NA", " NA ", "  N/A\t", "", "   ", None, "null", "NULL", " Null ", "None", "nil", "NaN",
       "undefined", "-", " - "]
P = "/api/rest/v1/production/search-v2"


def _ids(rows):
    return [ex._row_id(r) for r in rows]


def _dung(rows):
    """id khac nhau == dong JSON khac nhau."""
    return len(set(_ids(rows))) == len({json.dumps(r, sort_keys=True, default=str) for r in rows})


# 1) tung truong rac trong to hop (line, serial, gio): moi truong rac -> hai dong khac nhau van 2 id
for field in ("lineCode", "serialNo", "productionTime"):
    for v in RAC:
        base = {"lineCode": "L1", "serialNo": "S1", "productionTime": "2026-10-01 08:00:00"}
        a = dict(base, **{field: v}, serialQty=1)
        b = dict(base, **{field: v}, serialQty=2)
        if field == "serialNo":
            ca("truong %s=%r rac: 2 dong khac serialQty -> 2 id" % (field, v), ex._row_id(a) != ex._row_id(b))
        else:  # serialNo hop le 'S1' la khoa phang rieng (thiet ke vong 3) -> cung serial coi la 1 dong
            ca("truong %s=%r rac, serial S1 hop le: khoa phang serialNo, khong sap" % (field, v), isinstance(ex._row_id(a), str))
        ca("truong %s=%r rac: hai dong y het -> 1 id" % (field, v), ex._row_id(a) == ex._row_id(dict(a)))
        ca("truong %s=%r rac: id khong chua 'combo:' (khong dung to hop rac)" % (field, v),
           not ex._row_id(a).startswith("combo:lineCode"))
# 2) to hop kho: materialCode rac
for v in RAC:
    a = {"factoryCode": "FAC01", "materialCode": v, "stockDate": "2026-09-30", "month": "2026-09", "qty": 1}
    b = dict(a, qty=2)
    ca("materialCode=%r rac: 2 dong khac qty -> 2 id" % (v,), ex._row_id(a) != ex._row_id(b))
# 3) khoa phang rac
for k in ("factoryPk", "pk", "id", "serialNo"):
    for v in RAC + ["FAC01-null", "FAC01-None", "null-FAC01", "FAC01-NaN"]:
        a = {k: v, "x": 1}
        b = {k: v, "x": 2}
        ca("khoa phang %s=%r rac: 2 dong khac -> 2 id" % (k, v), ex._row_id(a) != ex._row_id(b))
# 4) khoa that van la khoa
for v in ("NA-001", "LINE_NA", "FAC01-123", "S-1", "naomi", "N/A-7", "nullable"):
    a = {"serialNo": v, "x": 1}
    b = {"serialNo": v, "x": 2}
    ca("serialNo=%r la khoa that: cung id" % (v,), ex._row_id(a) == ex._row_id(b))
ca("id=0 (int) la khoa that", ex._row_id({"id": 0, "x": 1}) == ex._row_id({"id": 0, "x": 2}))
ca("id=-5 (so am) khong sap", isinstance(ex._row_id({"id": -5}), str))
ca("id=True khong duoc coi la so khoa", not ex._row_id({"id": True, "x": 1}).startswith("id:True"))
ca("id=NaN (float): hai dong khac nhau khong bi gop", ex._row_id({"id": float("nan"), "x": 1}) != ex._row_id({"id": float("nan"), "x": 2}), info=True)
ca("id=inf (float): hai dong khac nhau khong bi gop", ex._row_id({"id": float("inf"), "x": 1}) != ex._row_id({"id": float("inf"), "x": 2}), info=True)
# 5) kieu la: khong dict, long nhau
for bad in (None, [], [1, 2], "abc", 5, {"pk": {"id": None, "factoryCode": None}}, {"pk": {}}, {"pk": []},
            {"factoryPk": {"id": 1}}, {"processDefect": "x"}, {"processDefect": None}, {"processDefect": {}},
            {"processDefect": {"workStation": "x", "defectSymptomDetail": 5}},
            {"processDefect": {"workStation": {"process": None}}},
            {"processDefect": {"workStation": {"process": {"line": "x"}}}}):
    try:
        ok = isinstance(ex._row_id(bad), str)
    except Exception as e:  # noqa: BLE001
        ok = False
        print("   sap voi %r: %r" % (bad, e))
    ca("_row_id khong sap voi %r" % (bad,), ok)
ca("pk dict factoryCode None -> khong ra 'None-1'", "None-1" not in ex._row_id({"pk": {"factoryCode": None, "id": 1}, "x": 1}))
ca("dong khong serialise duoc JSON (set) khong sap", isinstance(ex._row_id({"s": {1, 2}}), str))
# 6) processDefect: 2 dong loi khac nhau o truong liet ke khong gop
pd1 = {"factoryPk": None, "defectDate": "2026-10-01", "defectQty": 1, "workStation": {"code": "WS1"}}
pd2 = dict(pd1, defectQty=2)
ca("processDefect khac defectQty -> 2 id", ex._row_id({"processDefect": pd1}) != ex._row_id({"processDefect": pd2}))
ca("processDefect y het -> 1 id", ex._row_id({"processDefect": pd1}) == ex._row_id({"processDefect": dict(pd1)}))
ca("processDefect toan rac -> roi xuong json (khong id rong)", ex._row_id({"processDefect": {"factoryPk": "N/A", "defectDate": "-"}, "z": 1}) != ex._row_id({"processDefect": {"factoryPk": "N/A", "defectDate": "-"}, "z": 2}))
# 7) dung dan so id == so dong JSON khac nhau tren du lieu gia nhieu trung + rac
rnd = random.Random(18102026)
POOL = ["S1", "S2", "N/A", None, "", " na ", "null", "-", "LINE_", "NA-1"]
for rep in range(40):
    rows = []
    for _ in range(rnd.randint(5, 60)):
        r = {"lineCode": rnd.choice(["L1", "L2", None, "N/A"]), "serialNo": rnd.choice(POOL),
             "productionTime": rnd.choice(["2026-10-01 08:00:00", None, "-"]), "serialQty": rnd.randint(1, 3)}
        if rnd.random() < 0.3:
            r["qty"] = rnd.randint(1, 2)
        rows.append(r)
    rows += [dict(r) for r in rows[:rnd.randint(0, 10)]]  # lan ghi chong nhau
    # Luu y: dong co serialNo hop le (S1/S2/NA-1/LINE_) duoc gop theo serialNo (co chu y), nen chi so voi dong serial rac
    sub = [r for r in rows if ex._junk_token(r["serialNo"])]
    ca("du lieu gia #%d (serial rac): so id == so dong JSON khac nhau" % rep, _dung(sub))
# 8) _junk_token / _key_part_ok truc tiep
for v in RAC:
    ca("_junk_token(%r) la rac" % (v,), ex._junk_token(v))
for v in ("0", 0, "NA-001", "LINE_", "naomi", "a-b", "A"):
    ca("_junk_token(%r) KHONG la rac" % (v,), not ex._junk_token(v))
for v in ("FAC01-null", "null-1", "A|None|B", "x_nan", "a/null", "a, none"):
    ca("_key_part_ok(%r) -> False" % (v,), not ex._key_part_ok(v))
for v in ("NA-001", "LINE_NA", "FAC01-123", "a b", "nullable-1"):
    ca("_key_part_ok(%r) -> True" % (v,), ex._key_part_ok(v))
# 9) qua rows(): 2 lan ghi chong nhau cung dong chi dem mot lan, dong khac nhau khong mat
rec = lambda rows: {"path": P, "params": [["from", "2026-10-01"], ["to", "2026-10-02"]],
                    "body": json.dumps({"data": {"content": rows}}, ensure_ascii=False)}
x = {"lineCode": "L1", "serialNo": "N/A", "productionTime": "2026-10-01 08:00:00", "serialQty": 1}
y = dict(x, serialQty=2)
ex._INDEX["TMUSE"] = [rec([x, y]), rec([dict(x), dict(y)])]
got = ex.rows("TMUSE", "/production/search-v2")
ca("2 lan ghi chong nhau, serial N/A: ra dung 2 dong (ra %d)" % len(got), len(got) == 2)
# [NEN] thong tin
ca("'LINE_' (dau phan cach cuoi) la khoa that", ex._key_part_ok("LINE_"), info=True)
# serialNo phang dung truoc processDefect: cung serial, 2 loi khac nhau
d1 = {"serialNo": "S9", "processDefect": {"defectDate": "2026-10-01", "defectSymptomCode": "A", "defectQty": 1}}
d2 = {"serialNo": "S9", "processDefect": {"defectDate": "2026-10-01", "defectSymptomCode": "B", "defectQty": 1}}
ca("cung serialNo phang nhung processDefect khac trieu chung -> 2 id (khoa moi 'serialNo' lan truoc processDefect)",
   ex._row_id(d1) != ex._row_id(d2), info=True)
c1 = {"serialNo": "S9", "workStation": {"code": "W1"}, "qty": 1}
c2 = {"serialNo": "S9", "workStation": {"code": "W2"}, "qty": 1}
ca("cung serialNo phang, khac tram -> 2 id (khoa serialNo don ngan lan khoa that)", ex._row_id(c1) != ex._row_id(c2), info=True)

if fails:
    print("HONG — %d loi / %d ca" % (len(fails), n[0]))
    sys.exit(1)
print("DAT — 0 loi / %d ca" % n[0])
