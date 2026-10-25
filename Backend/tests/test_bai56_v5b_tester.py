# -*- coding: utf-8 -*-
"""BAI 56 v5b — TESTER (doc lap). 0 Groq, 0 MES, 0 DB, 0 kho, khong mang.

Loi NUA cua v5: hau to "bang chi co cot %" (ma chi_co_pct) gan sai thanh phan. v5b sua o ktl.dung_ly_do_gop. Bo nay thu theo LOP:
  P. moi to hop trang thai {ok, thieu cot, o khong doc duoc} cua 3 thanh phan OEE (OA/OP/OQ) x co/khong cot % x vi/en/ko,
     di qua chi_so.gop THAT roi ktl.ly_do_gop: hau to dung 1 lan, o CUOI dung thanh phan sinh ra no, khong o noi khac.
  Q. ktl.dung_ly_do_gop truc tiep: vi tri chi_co_pct (dau / giua / cuoi), lap, chi co pct, nhieu thanh phan + pct o cap cau.
  R. chi so khong phai OEE (mot danh sach) co cot %: hau to 1 lan o cuoi.
  S. dau-cuoi: cau chat -> /analyze -> phep tinh tren bang OEE (vi/en/ko), hau to dung thanh phan.
  T. nhan lot_no: du 3 ngon ngu, en/ko khong chu Viet; T6 (tien to mes_) o tester HOA.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import copy
import itertools
import logging
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:SRC.index("logging.disable(logging.NOTSET)")], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102

install = NS["install"]
restore = NS["restore"]
TestClient = NS["TestClient"]
appmod = NS["appmod"]
Planner = NS["Planner"]
Groq = NS["Groq"]
Ctx = NS["Ctx"]
FC = NS["FC"]
synthesis = NS["synthesis"]

from app import columns  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner import chi_so  # noqa: E402

logging.disable(logging.CRITICAL)
LG = ("vi", "en", "ko")
HAU = {"vi": "bảng chỉ có cột %", "en": "the table has only a % column", "ko": "표에 % 열만 있어"}
DAU_VI = re.compile("[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.I)
fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:600] if got is not None else "")


def tach(s):
    return re.split(r"; (?=O[APQ]: )", s)


# ============================================================================ P. to hop thanh phan x ngon ngu (chi_so.gop that)
# cot cua tung thanh phan (chi_so._CONG_THUC): OA work/loss, OP ideal/oper, OQ actual/defect. Thieu = bo cot cuoi (loss / ideal / defect),
# hong = o 'zz' khong doc duoc.
THIEU = {"OA": "loss_minutes", "OP": "ideal_minutes", "OQ": "defect_qty"}
DU = {"work_minutes": 100, "loss_minutes": 10, "operating_minutes": 90, "ideal_minutes": 80, "actual_qty": 50, "defect_qty": 2}
COT_HONG = {"OA": "work_minutes", "OP": "operating_minutes", "OQ": "actual_qty"}


def dung_bang(trang_thai, co_pct, so_dong=2):
    rows = []
    for i in range(so_dong):
        r = {"lineCode": "L%d" % i}
        if co_pct:
            r["oee_pct"] = 80.0 - i
        r.update(DU)
        for tp, st in trang_thai.items():
            if st == "thieu":
                r.pop(THIEU[tp], None)
            elif st == "hong" and i == so_dong - 1:
                r[COT_HONG[tp]] = "zz"
        rows.append(r)
    return rows


for tt in itertools.product(("ok", "thieu", "hong"), repeat=3):
    st = dict(zip(("OA", "OP", "OQ"), tt))
    for co_pct in (True, False):
        g = chi_so.gop(dung_bang(st, co_pct), "oee")
        hong = [k for k in st if st[k] != "ok"]
        tag = "%s pct=%s" % ("/".join("%s=%s" % kv for kv in st.items()), co_pct)
        if not hong:
            check("P0 %s -> gop duoc" % tag, g["gop"] is True, g)
            continue
        check("P1 %s -> khong gop" % tag, g["gop"] is False, g)
        for lg in LG:
            s = ktl.ly_do_gop(g["ly_do_ma"], lg)
            seg = tach(s)
            check("P2 %s %s: dung %d thanh phan hong" % (tag, lg, len(hong)), len(seg) == len(hong), s)
            if len(seg) != len(hong):
                continue
            for k, sg in zip(hong, seg):
                mong = co_pct and st[k] == "thieu"
                check("P3 %s %s: %s %s hau to cot %%" % (tag, lg, k, "CO" if mong else "KHONG"),
                      sg.startswith(k + ":") and (sg.endswith(ktl.cau("pt_gop_hau", lg)) if mong else HAU[lg] not in sg), sg)
            check("P4 %s %s: hau to xuat hien dung so lan" % (tag, lg),
                  s.count(HAU[lg]) == sum(1 for k in hong if co_pct and st[k] == "thieu"), s)

# ============================================================================ Q. ktl.dung_ly_do_gop truc tiep
def tp(ky, *ds):
    return {"ma": "thanh_phan", "ky_hieu": ky, "ly_do_ma": list(ds)}


TC = {"ma": "thieu_cot", "dong": 3, "cot": ["ideal_minutes", "operating_minutes"]}
KD = {"ma": "khong_doc_so", "dong": 2, "cot": "actual_qty", "gia_tri": "zz"}
AM = {"ma": "am", "dong": 1, "cot": "loss_minutes", "gia_tri": -5}
PCT = {"ma": "chi_co_pct"}
for lg in LG:
    h = HAU[lg]
    # Q1: vi tri chi_co_pct trong danh sach cua thanh phan: dau / giua / cuoi / lap 2 lan -> van 1 hau to, dung cho
    for ten, ds in (("dau", [PCT, TC, KD]), ("giua", [TC, PCT, KD]), ("cuoi", [TC, KD, PCT]), ("lap", [PCT, TC, PCT, KD, PCT])):
        s = ktl.dung_ly_do_gop([tp("OA", AM), tp("OP", *ds), tp("OQ", AM)], lg)
        seg = tach(s)
        check("Q1 %s pct %s: 3 thanh phan" % (lg, ten), len(seg) == 3, s)
        if len(seg) == 3:
            check("Q1 %s pct %s: hau to chi o OP, 1 lan, o cuoi OP" % (lg, ten),
                  h not in seg[0] and h not in seg[2] and seg[1].count(h) == 1 and seg[1].endswith(ktl.cau("pt_gop_hau", lg)), seg)
    # Q2: pct o thanh phan DAU, GIUA, CUOI (khong chi OP) — moi cai chi hau to o chinh no
    for i in range(3):
        parts = [tp(k, AM) for k in ("OA", "OP", "OQ")]
        parts[i] = tp(("OA", "OP", "OQ")[i], TC, PCT)
        seg = tach(ktl.dung_ly_do_gop(parts, lg))
        check("Q2 %s pct o thanh phan %d" % (lg, i), len(seg) == 3 and [h in x for x in seg] == [j == i for j in range(3)], seg)
    # Q3: ca ba thanh phan deu co pct -> 3 hau to, moi cai o cuoi phan cua no
    s = ktl.dung_ly_do_gop([tp(k, TC, PCT) for k in ("OA", "OP", "OQ")], lg)
    check("Q3 %s 3 thanh phan deu pct -> 3 hau to, moi phan ket bang hau to" % lg,
          s.count(h) == 3 and all(x.endswith(ktl.cau("pt_gop_hau", lg)) for x in tach(s)), s)
    # Q4: chi co pct (khong ly do khac) o cap cau; o thanh phan
    s = ktl.dung_ly_do_gop([PCT], lg)
    check("Q4 %s chi co pct -> co hau to, khong nem" % lg, s.count(h) == 1, s)
    s = ktl.dung_ly_do_gop([tp("OA", PCT), tp("OQ", KD)], lg)
    check("Q4b %s OA chi co pct -> hau to trong OA, khong trong OQ" % lg, h in tach(s)[0] and h not in tach(s)[1], s)
    # Q5: pct o cap cau + thanh phan khong pct -> hau to 1 lan o CUOI CAU, khong vao thanh phan
    s = ktl.dung_ly_do_gop([tp("OA", KD), tp("OP", AM), PCT], lg)
    check("Q5 %s pct cap cau -> 1 hau to o cuoi cau (khong lap vao thanh phan)" % lg, s.count(h) == 1 and s.endswith(ktl.cau("pt_gop_hau", lg)), s)
    # Q6: cap cau co pct va thanh phan co pct -> 2 hau to (mot trong thanh phan, mot cuoi cau)
    s = ktl.dung_ly_do_gop([tp("OA", TC, PCT), PCT], lg)
    check("Q6 %s pct o ca thanh phan va cap cau -> 2 hau to" % lg, s.count(h) == 2, s)
    # Q7: khong co pct -> khong hau to; ma khac khong sinh hau to
    s = ktl.dung_ly_do_gop([tp("OA", TC, AM), tp("OP", KD)], lg)
    check("Q7 %s khong pct -> khong hau to" % lg, h not in s, s)
    # Q8: dung ngon ngu
    s = ktl.dung_ly_do_gop([tp("OA", TC, PCT), tp("OQ", KD)], lg)
    check("Q8 %s dung ngon ngu (dau Viet / chu Han)" % lg, bool(DAU_VI.search(s)) == (lg == "vi") and bool(re.search("[가-힣]", s)) == (lg == "ko"), s)

# Q9: ma la / kieu sai van la loi lap trinh (khong bi hau to nuot)
for xau in ([{"ma": "la"}], [tp("OA", {"ma": "la"})], "chuoi", None, [tp("OA", "x")], [{"ma": "thanh_phan", "ky_hieu": "OA", "ly_do_ma": "x"}]):
    try:
        ktl.dung_ly_do_gop(xau, "vi")
        check("Q9 dung_ly_do_gop(%r) phai nem" % (xau,), False)
    except (KeyError, TypeError, ValueError):
        check("Q9 dung_ly_do_gop(%r) nem" % (xau,), True)
    except Exception as e:  # noqa: BLE001
        check("Q9 dung_ly_do_gop(%r) nem loai la %s" % (xau, type(e).__name__), False)
    check("Q9b ly_do_gop(%r) khong nem, ra cau chung" % (xau,), isinstance(ktl.ly_do_gop(xau, "en"), str))

# ============================================================================ R. chi so mot danh sach co cot %
BANG_R = [{"lineCode": "A", "plan_attainment_percent": 90.0, "totalActualQty": 10},
          {"lineCode": "B", "plan_attainment_percent": 80.0, "totalActualQty": 20}]
for chi, ten in (("plan_attainment", "dat ke hoach"), ("defect_percent", "ty le loi"), ("yield", "yield")):
    g = chi_so.gop(copy.deepcopy(BANG_R), chi)
    if g["gop"]:
        check("R0 %s gop duoc (bo qua)" % ten, True)
        continue
    for lg in LG:
        s = ktl.ly_do_gop(g["ly_do_ma"], lg)
        check("R1 %s %s: khong gop do thieu cot + co cot %% -> hau to 1 lan o cuoi" % (ten, lg),
              s.count(HAU[lg]) == 1 and s.endswith(ktl.cau("pt_gop_hau", lg)) and "O" + "A:" not in s, s)
    g2 = chi_so.gop([{"lineCode": "A", "totalActualQty": 10}], chi)
    for lg in LG:
        check("R2 %s %s: bang KHONG co cot %% -> khong hau to" % (ten, lg), HAU[lg] not in ktl.ly_do_gop(g2["ly_do_ma"], lg),
              ktl.ly_do_gop(g2["ly_do_ma"], lg))

# ============================================================================ S. dau-cuoi: chat -> /analyze
def hoi(client, text, plan, sid, lg, saved, bang):
    Groq.plan = plan
    for k in [k for k in FC.store if k.startswith("toolsel:") or k.startswith("session:")]:
        FC.store.pop(k, None)
    FC.store["session:%s:last_result" % sid] = copy.deepcopy(bang)
    FC.store["session:%s:last_result_cat" % sid] = False
    Ctx.saved = dict(saved)
    Planner.requests = []
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": lg, "session_id": sid, "factoryCode": "TMS",
                                                                    "user_id": "nguoi-thu-b56v5b"}},
                    headers={"Authorization": "Bearer " + NS["API_KEY"]})
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {}


async def _about_none(*a, **k):
    return None


CAU = {"vi": "trung bình của bảng vừa rồi là bao nhiêu", "en": "what is the average of the table above", "ko": "방금 표의 평균은 얼마인가요"}
KY = ("2026-10-01", "2026-10-31")
nc = {"factory_code": "TMS", "last_entity": "oee", "last_time_from": KY[0], "last_time_to": KY[1]}
CA_E2E = {  # ten -> trang thai thanh phan; hau to mong doi o: danh sach thanh phan
    "OA+OQ thieu, OP hong": {"OA": "thieu", "OP": "hong", "OQ": "thieu"},
    "OA thieu, OQ hong": {"OA": "thieu", "OP": "ok", "OQ": "hong"},
    "chi OQ thieu": {"OA": "ok", "OP": "ok", "OQ": "thieu"},
}
install()
_goc = {"about": synthesis.answer_about_result}
try:
    client = TestClient(appmod.app, raise_server_exceptions=False)
    synthesis.answer_about_result = _about_none
    for ten, st in CA_E2E.items():
        bang = dung_bang(st, True)
        for lg in LG:
            code, b = hoi(client, CAU[lg], {"kind": "about_result", "phep_tinh": {"loai": "trung_binh", "cot": "oee_pct"}},
                          "b56v5b-%s-%s" % (list(CA_E2E).index(ten), lg), lg, nc, bang)
            ct = str(b.get("chat_text") or "")
            check("S1 %s %s: /analyze 200 + co chuoi" % (ten, lg), code == 200 and bool(ct), (code, str(b)[:300]))
            hong = [k for k in st if st[k] != "ok"]
            # tim tung thanh phan trong chuoi chat: doan tu 'OX:' toi 'OY:' ke tiep (hoac het)
            vt = {k: ct.find(k + ": ") for k in hong}
            check("S2 %s %s: du %d thanh phan trong chat" % (ten, lg, len(hong)), all(v >= 0 for v in vt.values()), ct[:500])
            if not all(v >= 0 for v in vt.values()):
                continue
            thu_tu = sorted(hong, key=lambda k: vt[k])
            for i, k in enumerate(thu_tu):
                cuoi = vt[thu_tu[i + 1]] if i + 1 < len(thu_tu) else len(ct)
                doan = ct[vt[k]:cuoi]
                mong = st[k] == "thieu"
                check("S3 %s %s: %s %s hau to cot %%" % (ten, lg, k, "CO" if mong else "KHONG"), (HAU[lg] in doan) == mong, doan[:300])
            check("S4 %s %s: hau to dung %d lan" % (ten, lg, sum(1 for k in hong if st[k] == "thieu")),
                  ct.count(HAU[lg]) == sum(1 for k in hong if st[k] == "thieu"), ct[:500])
            check("S5 %s %s: khong lo ma tho" % (ten, lg), all(x not in ct for x in ("thieu_cot", "chi_co_pct", "'ma'")), ct[:300])
finally:
    synthesis.answer_about_result = _goc["about"]
    restore()

# ============================================================================ T. nhan lot_no + T6
for lg in LG:
    n = columns.nhan("lot_no", lg)
    check("T1 lot_no %s co nhan khong rong" % lg, isinstance(n, str) and n.strip() != "" and n != "lot_no", n)
    if lg != "vi":
        check("T2 lot_no %s khong chu Viet (nhan khong gay dau Viet)" % lg, not DAU_VI.search(n), n)
t6 = open(os.path.join(HERE, "test_hoa_e470fff_tester.py"), encoding="utf-8").read()
check("T3 T6 loc theo tien to mes_ (khong them tay '| {NO_PERMISSION}' / '| {ERR.NO_PERMISSION}')",
      "startswith(\"mes_\")" in t6 and "| {ERR.NO_PERMISSION}" not in t6 and "| {NO_PERMISSION}" not in t6)

print("\n%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
