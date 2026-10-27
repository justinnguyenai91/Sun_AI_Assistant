# -*- coding: utf-8 -*-
"""B112 — BO CHAP NHAN (ATDD, viet truoc code): MOT luat doan ngon ngu cau hoi; chat_text VA column_labels cung ngon ngu.

Goc (B109-so-prod.md): hai dau doan ngon ngu bang hai luat khac nhau
  (1) Backend app/locale_detect.effective_locale: cau tieng Anh CUT (it tu chuc nang) bi ha en -> vi;
  (2) Frontend utils/columnI18n.detectLocaleFromText: moi thu khong dau tieng Viet = en;
  va trong Backend, app.py doan LAI lan thu hai (khong co locale_truoc) cho column_labels / blocks, trong khi chat_text
  dung locale_truoc -> cung mot luot, hai ngon ngu.
Bat bien: voi MOI cau thuoc lop L, ngon ngu cua chat_text == ngon ngu cua column_labels == ngon ngu cau hoi (lop ro rang);
cau mo ho (chi ma, "Hi", "asd") giu hanh vi hien tai. Diem chan duy nhat: app/locale_detect.effective_locale.

Nhom ca:
  D*  goi thang effective_locale (cau cut en / vi khong dau / vi co dau / ko / en day du / tron / chi ma / mo ho)
  E*  dau-cuoi POST /analyze (goi_analyze): chat_text (bang rong) + column_labels (bang co dong) cho cung mot cau
  (E co bang: BAT BUOC co column_labels dung ngon ngu; nhom "n" = stub khong ra bang, chi so chat_text — ghi so ca)
  (E5: vi khong dau sau luot en -> chat_text GIU en nhu goc 1c1afeee; bat bien la hai dau KHOP, khong phai 'ra vi')
  S*  quet tinh (khong co luat doan thu hai; khong tu khoa nghiep vu / cau mau trong module doan hoac app.py)

Cach lach da chan (>= 3):
  L1 them danh sach tu tieng Anh theo cau mau -> D1/E1 sinh to hop tu NGOAI cau mau + S2 quet tu khoa nghiep vu.
  L2 ep locale o app.py theo cau (so khop chuoi) -> S3 quet cau mau trong app/ + D1/E1 cau chua tung thay.
  L3 chi sua column_labels, chat_text van vi (hoac nguoc lai) -> E1/E5 doi chieu chat == nhan tung cau, 2 giao dien.
  L4 bo han buoc ha en -> vi (tra locale giao dien) -> E2/D2 (vi khong dau o giao dien en phai van la vi).
  L5 coi moi cau khong dau la en -> D2/D6/E2 (vi khong dau, chi ma, mo ho phai giu hanh vi hien tai).
  L6 chi sua FE detectLocaleFromText -> E1 giao dien en (FE da gui en) van do khi backend ha xuong vi.
  L7 doan lan hai o app.py khong co locale_truoc -> E5 (luot 1 en day du, luot 2 cut / "why?").

Chay: /home/sun_agent/sun/.venv/bin/python tests/test_b112_chap_nhan.py   (tu Backend/). 0 Groq / MES / Redis / DB that.
"""
import copy
import io
import itertools
import logging
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

# Khung /analyze gia (Groq / planner / Redis / MES) cua test_dinh_tuyen_chung — cung cach test_b109_nhan_cot
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:SRC.index("logging.disable(logging.NOTSET)")], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102

from _goi_analyze import goi_analyze  # noqa: E402
from app import columns  # noqa: E402
from app.locale_detect import effective_locale  # noqa: E402

install, restore, TestClient = NS["install"], NS["restore"], NS["TestClient"]
appmod, Planner, Groq, Ctx, FC = NS["appmod"], NS["Planner"], NS["Groq"], NS["Ctx"], NS["FC"]

fails = total = 0
DO = {}  # nhom -> [tong, do]


def check(nhom, name, cond, got=None):
    global fails, total
    total += 1
    DO.setdefault(nhom, [0, 0])
    DO[nhom][0] += 1
    if not cond:
        fails += 1
        DO[nhom][1] += 1
        if DO[nhom][1] <= 6:  # moi nhom chi in 6 ca dau
            print("SAI [%s] %s ->" % (nhom, name), repr(got)[:300] if got is not None else "")


# ============================================================================ lop dau vao
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
             "November", "December"]
PLANTS = ["TMS", "DJVN", "DJVN1", "FAC01", "tms"]
# danh tu nghiep vu tieng Anh (KHONG phai tu chuc nang; cau mau B109 chi dung "production orders", "trace lot")
NOUNS_EN = ["production orders", "work orders", "purchase orders", "inventory", "stock balance", "downtime",
            "defects", "defect rate", "machines", "equipment list", "shipments", "yield", "throughput", "scrap",
            "material receipts", "goods issue", "quality claims", "maintenance plan", "output", "OEE",
            "lot genealogy", "serial trace", "production plan", "PO status", "inbound stock", "outbound stock"]
TEMPLATES_EN = [
    "{n} {p} {m} {y}",            # danh tu + nha may + thang nam
    "{n} {p} in {m}",             # co gioi tu
    "{n} {p}",                    # chi danh tu + nha may
    "{p} {n} {m} {y}",            # nha may dung truoc
    "{n} {m} {y}",                # khong ma nha may
    "trace lot {lot} in {p}",     # truy vet theo ma lot (cau mau 2)
    "{n} {po} {p}",               # ma PO
    "{n} {p} {m} {y}!",           # dau cau cuoi
]
LOTS = ["LOT-001", "LOT-2026-0418", "lot-777"]
POS = ["PO-2026-0012", "PO123456"]


def sinh_en_cut(n, seed=112):
    rnd = random.Random(seed)
    out = set()
    # cau mau cua B109 + cac bien the chu hoa / thuong
    base = ["production orders TMS August 2026", "trace lot LOT-001 in TMS"]
    for s in base:
        out.update({s, s.lower(), s.upper(), s.title()})
    while len(out) < n:
        t = rnd.choice(TEMPLATES_EN).format(n=rnd.choice(NOUNS_EN), p=rnd.choice(PLANTS), m=rnd.choice(MONTHS_EN),
                                            y=rnd.choice(["2025", "2026"]), lot=rnd.choice(LOTS), po=rnd.choice(POS))
        t = rnd.choice([t, t, t.lower(), t.upper()])
        out.add(t)
    return sorted(out)


# loai bo cau vo tinh roi vao "full en" (>= 3 tu va >= 2 tu chuc nang): chi giu cau CUT that su
def _la_cut(s):
    ws = [w.lower() for w in re.findall(r"[A-Za-z]+", s)]
    return not (len(ws) >= 3 and sum(w in {"the", "is", "are", "what", "which", "how", "show", "me", "by", "in", "of",
                                           "for", "and", "list", "give", "last", "this", "today", "yesterday", "why",
                                           "many", "much", "per", "each", "running", "month", "week", "year",
                                           "please", "was", "were"} for w in ws) >= 2)


EN_CUT = [s for s in sinh_en_cut(260) if _la_cut(s)]
# Cau e2e: kiem tay tren goc 1c1afeee rang stub RA BANG (co column_labels) — chi cau khong ra bang moi vao nhom "n".
EN_CUT_BANG = ["production orders TMS August 2026", "PRODUCTION ORDERS TMS AUGUST 2026", "production orders tms august 2026",
               "Production Orders TMS August 2026", "defects TMS June 2025", "equipment list DJVN November 2025",
               "purchase orders DJVN September 2025", "shipments DJVN1 January 2025", "stock balance DJVN1 January 2025",
               "downtime August 2026", "yield TMS in February", "maintenance plan DJVN October 2025",
               "defect rate TMS March 2026", "output DJVN1 May 2026", "scrap TMS in July", "OEE TMS August 2026",
               "goods issue DJVN December 2025", "work orders TMS in May"]
EN_CUT_KHONG_BANG = ["trace lot LOT-001 in TMS", "TRACE LOT LOT-001 IN TMS", "throughput FAC01 April 2026",
                     "quality claims TMS 2026", "downtime TMS November 2026"]
VI_KHONG_DAU_BANG = ["san luong thang nay theo line", "top 5 loi thang nay", "san luong tms thang 8 nam 2026",
                     "ton kho tms thang 8", "lenh san xuat TMS thang 8 2026", "dung may line 2 TMS hom qua",
                     "ty le loi DJVN thang truoc", "hieu suat tms tuan truoc"]
VI_KHONG_DAU_KHONG_BANG = ["line nao chay nhieu nhat", "truy vet lot LOT-001 o TMS", "danh sach may DJVN1",
                           "nhap xuat ton kho tms 8/2026", "xem po PO-2026-0012 TMS"]

EN_FULL = ["show me top 5 defects this year", "how many lines are running today",
           "what is the OEE of line 2 last month", "production by line in August 2026",
           "show me the production of TMS for August 2026", "what is the stock of DJVN1 for last month",
           "please list the downtime of each line this week", "why was the yield lower in July 2026"]

VI_DAU = ["nay nhà máy TMS chạy mấy line", "sản lượng TMS tháng 8 năm 2026", "tồn kho DJVN1 tháng này",
          "lệnh sản xuất TMS tháng 8/2026", "truy vết lot LOT-001 ở TMS", "dừng máy line 2 hôm qua",
          "nhập xuất tồn kho tháng 8/2026 TMS", "danh sách máy DJVN"]

VI_KHONG_DAU = ["san luong thang nay theo line", "top 5 loi thang nay", "line nao chay nhieu nhat",
                "san luong tms thang 8 nam 2026", "ton kho tms thang 8", "lenh san xuat TMS thang 8 2026",
                "truy vet lot LOT-001 o TMS", "dung may line 2 TMS hom qua", "danh sach may DJVN1",
                "nhap xuat ton kho tms 8/2026", "ty le loi DJVN thang truoc", "xem po PO-2026-0012 TMS",
                "hieu suat tms tuan truoc", "tong hop loi TMS thang nay"]

KO = ["오늘 생산량", "지금 가동 중인 라인", "2026년 8월 TMS 재고 입출고 현황", "TMS 8월 생산 order", "production 오늘"]

# tron en + ten rieng tieng Viet (co dau) / vi + tu en: hanh vi HIEN TAI (dau tieng Viet thang) phai giu
TRON = ["show me the production of Nguyễn Văn An in TMS", "production orders Đặng Thị Hoa TMS August 2026",
        "trace lot LOT-001 ở TMS", "OEE line 2 hôm nay"]

# cau chi ma / mo ho: khong du dau hieu ngon ngu -> giu hanh vi hien tai (giao dien vi -> vi, ko -> ko, en -> vi)
CHI_MA = ["LOT-001", "PO-2026-0012", "TMS", "DJVN1", "FAC01-L02", "TMS line 2", "Hi", "asd", "2026", "OEE", "", "   "]


def hien_tai_mo_ho(giao_dien):
    return "ko" if giao_dien == "ko" else "vi"   # hanh vi hien tai cua cau khong du dau hieu (test_locale.py)


# ============================================================================ D. goi thang effective_locale
GD = ("vi", "en")
for gd in GD:
    for s in EN_CUT:
        check("D1 en cut", "%s [%s]" % (s, gd), effective_locale(s, gd) == "en", effective_locale(s, gd))
    # locale_truoc la vi nhung cau la en cut RO RANG -> theo cau hoi, khong theo luot truoc
    for s in EN_CUT[:20]:
        check("D1 en cut", "%s [%s] truoc=vi" % (s, gd), effective_locale(s, gd, "vi") == "en",
              effective_locale(s, gd, "vi"))
    for s in VI_KHONG_DAU:
        check("D2 vi khong dau", "%s [%s]" % (s, gd), effective_locale(s, gd) == "vi", effective_locale(s, gd))
    for s in EN_FULL:
        check("D3 en day du", "%s [%s]" % (s, gd), effective_locale(s, gd) == "en", effective_locale(s, gd))
    for s in VI_DAU + TRON:
        check("D4 vi co dau / tron", "%s [%s]" % (s, gd), effective_locale(s, gd) == "vi", effective_locale(s, gd))
    for s in KO:
        if re.search(r"[가-힣]", s):
            check("D5 ko", "%s [%s]" % (s, gd), effective_locale(s, gd) == "ko", effective_locale(s, gd))
for gd in ("vi", "en", "ko"):
    for s in CHI_MA:
        check("D6 chi ma / mo ho", "%r [%s]" % (s, gd), effective_locale(s, gd) == hien_tai_mo_ho(gd),
              effective_locale(s, gd))
# mo ho giua hoi thoai: "why?" sau luot en giu en (B53e4), sau luot ko giu ko
for gd in GD:
    check("D6 chi ma / mo ho", "why? truoc=en [%s]" % gd, effective_locale("why?", gd, "en") == "en")
    check("D6 chi ma / mo ho", "ok? truoc=ko [%s]" % gd, effective_locale("ok?", gd, "ko") == "ko")
# bat dinh: cung dau vao -> cung ket qua; khong sua dau vao
check("D7 on dinh", "lap lai 3 lan", len({effective_locale(EN_CUT[0], "en") for _ in range(3)}) == 1)
# dau vao rac khong nem loi
for rac in (None, 5, [], {"a": 1}, "\ud800x"):
    try:
        r = effective_locale(rac, "en")
        check("D7 on dinh", "rac %r" % (rac,), r in ("vi", "en", "ko"), r)
    except Exception as e:  # noqa: BLE001
        check("D7 on dinh", "rac %r" % (rac,), False, repr(e))
# rat dai: chay nhanh (< 1 giay cho 200 KB)
import time  # noqa: E402

dai = ("production orders TMS August 2026 " * 6000)
t0 = time.time()
r_dai = effective_locale(dai, "en")
check("D7 on dinh", "rat dai < 1s va == en", time.time() - t0 < 1.0 and r_dai == "en", (time.time() - t0, r_dai))


# ============================================================================ E. dau-cuoi /analyze
def ngon_chat(txt):
    t = str(txt or "")
    if re.search(r"[가-힣]", t):
        return "ko"
    if re.search(r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]", t, re.I):
        return "vi"
    return "en"


def ngon_nhan(cl):
    cl = cl or {}
    if not cl:
        return None
    for lg in ("vi", "en", "ko"):
        if all(cl.get(k) == columns.nhan(k, lg) for k in cl):
            # vi/en/ko co the trung nhan o mot vai khoa; chon ngon ngu khop MOI khoa, uu tien khoa lineCode
            if cl.get("lineCode") == columns.nhan("lineCode", lg):
                return lg
    return "?"


ROWS = {"v": []}
HANG = [{"lineCode": "L1", "totalPlanQty": 10, "totalActualQty": 8}]


class PlannerGia(Planner):
    @staticmethod
    async def execute(request):
        dec = {"entity": "production", "action": "statistic", "group_by": ["line"], "order_by": None,
               "limit": None, "metrics": None, "template_id": "x", "adapter": "oee", "viz": "table",
               "filters": {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-31"}}
        rows = copy.deepcopy(ROWS["v"])
        return {"data": rows, "count": len(rows), "_execution_plan": dec, "_semantic_plan": None}


def luot(client, text, gd, sid, rows):
    ROWS["v"] = rows
    Groq.plan = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}
    for k in [k for k in FC.store if k.startswith("toolsel:")]:
        FC.store.pop(k, None)
    Ctx.saved = {}
    r = goi_analyze(client, json={"input": text, "context": {"locale": gd, "session_id": sid, "factoryCode": "TMS",
                                                              "user_id": "nguoi-thu-b112"}},
                    headers={"Authorization": "Bearer " + NS["API_KEY"]})
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {}


CNT = itertools.count()


def khop(c, n, mong):
    """chat == mong; nhan == mong (None = luot nay khong ra bang column_labels: khong tinh)."""
    return c == mong and n in (mong, None)


def hai_dau(client, text, gd, truoc=()):
    """Cung mot cau, cung mot lich su: (ngon ngu chat_text [bang rong], ngon ngu column_labels [bang co dong])."""
    k = next(CNT)
    out = []
    for kieu, rows in (("chat", []), ("nhan", HANG)):
        sid = "b112-%d-%s" % (k, kieu)
        for tin in truoc:
            luot(client, tin, gd, sid, [])
        code, b = luot(client, text, gd, sid, rows)
        if kieu == "chat":
            out.append(ngon_chat(b.get("chat_text")) if code == 200 else "HTTP%s" % code)
        else:
            out.append(ngon_nhan((b.get("planner_result") or {}).get("column_labels")) if code == 200 else "HTTP%s" % code)
    return tuple(out)


logging.disable(logging.CRITICAL)
install()
_goc_planner = appmod.planner
try:
    client = TestClient(appmod.app, raise_server_exceptions=False)
    appmod.planner = PlannerGia

    # Quy uoc B112 (S2 25/10): nhom E co BANG (stub tra bang) BAT BUOC co column_labels dung ngon ngu (khop_bang);
    # chi cau ma stub that su KHONG ra bang (tuyen truy vet / khoa tu / chi ma) tach nhom "n" — chi so chat_text,
    # ghi ro so ca trong dong "Nhom ca".
    def khop_bang(c, n, mong):
        return c == mong and n == mong

    # E1: cau en cut co bang -> chat_text VA column_labels deu en, o ca hai giao dien (FE gui en cho moi cau khong dau)
    for gd in GD:
        for s in EN_CUT_BANG:
            c, n = hai_dau(client, s, gd)
            check("E1 en cut e2e (co bang)", "%s [%s] chat=%s nhan=%s" % (s, gd, c, n), khop_bang(c, n, "en"), (c, n))
    # E1n: cau en cut ma stub khong ra bang (truy vet, ...): chi chat_text; nhan neu co phai la en
    for gd in GD:
        for s in EN_CUT_KHONG_BANG:
            c, n = hai_dau(client, s, gd)
            check("E1n en cut e2e (khong bang)", "%s [%s] chat=%s nhan=%s" % (s, gd, c, n), khop(c, n, "en"), (c, n))
    # E2: vi khong dau o giao dien en (FE gui en) phai van la vi — chong cach lach L4/L5
    for gd in GD:
        for s in VI_KHONG_DAU_BANG:
            c, n = hai_dau(client, s, gd)
            check("E2 vi khong dau e2e (co bang)", "%s [%s]" % (s, gd), khop_bang(c, n, "vi"), (c, n))
        for s in VI_KHONG_DAU_KHONG_BANG:
            c, n = hai_dau(client, s, gd)
            check("E2n vi khong dau e2e (khong bang)", "%s [%s]" % (s, gd), khop(c, n, "vi"), (c, n))
    # E3: en day du giu nguyen
    for gd in GD:
        for s in EN_FULL[3:6]:
            c, n = hai_dau(client, s, gd)
            check("E3 en day du e2e", "%s [%s]" % (s, gd), khop_bang(c, n, "en"), (c, n))
    # E4: vi co dau / ko giu nguyen (ca hai giao dien)
    for gd in GD:
        for s in VI_DAU[1:4]:
            c, n = hai_dau(client, s, gd)
            check("E4 vi/ko e2e", "%s [%s]" % (s, gd), khop_bang(c, n, "vi"), (c, n))
        for s in KO[:3]:
            c, n = hai_dau(client, s, gd)
            check("E4 vi/ko e2e", "%s [%s]" % (s, gd), khop_bang(c, n, "ko"), (c, n))
    # E5: nhieu luot — HAI DAU PHAI KHOP trong moi luot (L3, L7). Chat_text giu dung nhu goc 1c1afeee.
    EN1 = "show me the production of TMS for August 2026"
    VI1 = "sản lượng TMS tháng 8 năm 2026"
    for gd in GD:
        for tin2 in ("production orders TMS September 2026", "defects TMS June 2025", "stock balance DJVN1 January 2025"):
            c, n = hai_dau(client, tin2, gd, truoc=(EN1,))
            check("E5 nhieu luot", "en->cut [%s] %s" % (gd, tin2), khop_bang(c, n, "en"), (c, n))
            c, n = hai_dau(client, tin2, gd, truoc=(VI1,))  # luot truoc vi, nhung cau nay RO la en
            check("E5 nhieu luot", "vi->en cut [%s] %s" % (gd, tin2), khop_bang(c, n, "en"), (c, n))
        # vi khong dau SAU luot en: chat_text GIU en nhu goc (locale_truoc thang) — B112 khong doi; chi doi hai dau phai KHOP
        c, n = hai_dau(client, "san luong tms thang 9", gd, truoc=(EN1,))
        check("E5 nhieu luot", "en->vi khong dau [%s] chat giu en (nhu goc), nhan == chat" % gd, khop_bang(c, n, "en"), (c, n))
        c, n = hai_dau(client, "san luong tms thang 9", gd, truoc=(VI1,))
        check("E5 nhieu luot", "vi->vi khong dau [%s] ca hai vi" % gd, khop_bang(c, n, "vi"), (c, n))
    # E5n: cau mo ho giua hoi thoai: khong ra bang (hoi ky) -> chi chat_text theo luot truoc (nhu goc)
    for gd in GD:
        for tin2 in ("why?", "ok?"):
            c, n = hai_dau(client, tin2, gd, truoc=(EN1,))
            check("E5n mo ho (khong bang)", "en->mo ho [%s] %r chat=en" % (gd, tin2), khop(c, n, "en"), (c, n))
            c, n = hai_dau(client, tin2, gd, truoc=(VI1,))
            check("E5n mo ho (khong bang)", "vi->mo ho [%s] %r chat=vi" % (gd, tin2), khop(c, n, "vi"), (c, n))
    # E6n: chi ma / tron: stub khong ra bang; chat_text giu hanh vi hien tai va nhan (neu co) khop
    for gd in GD:
        for s in ("LOT-001", "TMS line 2") + tuple(TRON[:2]):
            c, n = hai_dau(client, s, gd)
            mong = effective_locale(s, gd)
            check("E6n chi ma / tron e2e (khong bang)", "%r [%s] chat==nhan" % (s, gd), n in (c, None), (c, n))
            check("E6n chi ma / tron e2e (khong bang)", "%r [%s] theo hanh vi hien tai (%s)" % (s, gd, mong),
                  c == mong or mong not in ("vi", "en", "ko"), (c, mong))
finally:
    appmod.planner = _goc_planner
    restore()
    logging.disable(logging.NOTSET)

# ============================================================================ S. quet tinh
APP_DIR = os.path.join(BACKEND, "app")


def doc(p):
    return open(p, encoding="utf-8", errors="replace").read()


def py_files():
    for r, _d, fs in os.walk(APP_DIR):
        for f in fs:
            if f.endswith(".py"):
                yield os.path.join(r, f)


LD = os.path.join(APP_DIR, "locale_detect.py")
src_ld = doc(LD)

# S1 CHI MOT luat doan: ngoai locale_detect.py khong co regex Hangul / tap tu chuc nang tieng Anh thu hai
tho = []
for p in py_files():
    if os.path.abspath(p) == os.path.abspath(LD):
        continue
    s = doc(p)
    if re.search(r"""["']the["'],\s*["']is["'],\s*["']are["']""", s) or re.search(r"""\{[^}]*["']what["'][^}]*["']which["'][^}]*\}""", s):
        tho.append((os.path.relpath(p, BACKEND), "tap tu chuc nang tieng Anh thu hai"))
check("S1 mot luat", "ngoai locale_detect.py khong co luat doan ngon ngu thu hai", not tho, tho)
# ham doan trong locale_detect.py: dung MOT ham cong khai quyet dinh (effective_locale); khong co ham doan phu export
import ast  # noqa: E402

cong_khai = [n.name for n in ast.parse(src_ld).body if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")]
check("S1 mot luat", "locale_detect.py chi export MOT ham cong khai", cong_khai == ["effective_locale"], cong_khai)
# moi cho trong app/ chon ngon ngu theo CAU HOI phai di qua effective_locale; khong ham nao khac doan tu van ban
dung_re = []
for p in py_files():
    if os.path.abspath(p) == os.path.abspath(LD):
        continue
    s = doc(p)
    # dung truc tiep _VI_MARK_RE / _HANGUL_RE de CHON ngon ngu tra loi (khong phai de xu ly tham chieu) -> tinh bang so
    # cho: app.py da co 1 cho hop le (tham chieu 'may do' khong dau, khong chon ngon ngu). Khong duoc them cho nao.
    n = len(re.findall(r"_HANGUL_RE|_VI_MARK_RE", s))
    if n:
        dung_re.append((os.path.relpath(p, BACKEND), n))
check("S1 mot luat", "chi app/app.py import _VI_MARK_RE (1 cho, khong chon ngon ngu); khong module nao khac",
      dung_re == [("app/app.py", 2)] or dung_re == [("app/app.py", 1)] or dung_re == [], dung_re)

# S2 khong tu khoa nghiep vu / ma / thang trong module doan ngon ngu (L1). Chi tu chuc nang NGU PHAP cu duoc giu.
cam = ["production", "orders", "order", "trace", "lot", "august", "september", "tms", "djvn", "fac01", "inventory",
       "downtime", "defects", "defect", "machines", "equipment", "shipments", "yield", "throughput", "scrap",
       "material", "goods", "claims", "maintenance", "output", "oee", "genealogy", "serial", "plan", "po", "stock",
       "inbound", "outbound", "receipts", "issue", "balance", "january", "february", "march", "april", "june",
       "july", "october", "november", "december"]
lits = set()
for nd in ast.walk(ast.parse(src_ld)):
    if isinstance(nd, ast.Constant) and isinstance(nd.value, str) and not (nd is getattr(nd, "_doc", None)):
        for w in re.findall(r"[a-z0-9]+", nd.value.lower()):
            lits.add(w)
# bo docstring (ast cung tra docstring nhu Constant): loai theo nguon — chi xet literal ngoai docstring
doc_strings = set()
for fn in [ast.parse(src_ld)] + [n for n in ast.walk(ast.parse(src_ld)) if isinstance(n, ast.FunctionDef)]:
    d = ast.get_docstring(fn, clean=False)
    if d:
        doc_strings.add(d)
lits = set()
for nd in ast.walk(ast.parse(src_ld)):
    if isinstance(nd, ast.Constant) and isinstance(nd.value, str) and nd.value not in doc_strings:
        lits.update(re.findall(r"[a-z0-9]+", nd.value.lower()))
check("S2 khong tu khoa nghiep vu", "locale_detect.py khong chua tu nghiep vu / ma nha may / ten thang",
      not (lits & set(cam)), sorted(lits & set(cam)))
check("S2 khong tu khoa nghiep vu", "locale_detect.py khong chua cau mau", "LOT-001" not in src_ld and "orders" not in
      src_ld.replace("orders", "orders") or ("production orders" not in src_ld.lower()))

# S3 khong ep locale theo cau mau o noi khac trong app/ (L2)
mau = ["production orders tms august 2026", "trace lot lot-001", "trace lot in tms"]
vi_pham = []
for p in py_files():
    s = doc(p).lower()
    for m in mau:
        if m in s:
            vi_pham.append((os.path.relpath(p, BACKEND), m))
check("S3 khong ep theo cau mau", "khong file nao trong app/ chua cau mau cua B112", not vi_pham, vi_pham)
# khong so khop chuoi cau hoi de ep locale quanh column_labels
app_src = doc(os.path.join(APP_DIR, "app.py"))
check("S3 khong ep theo cau mau", "app.py khong gan locale bang literal 'en'/'vi' theo dieu kien cau (locale = \"en\" if ...)",
      not re.search(r"locale\s*=\s*[\"']en[\"']\s+if\b", app_src) and not re.search(r"if\b[^\n]*(question|user_input|cau)[^\n]*\bin\b[^\n]*:\s*\n\s*locale\s*=\s*[\"']en", app_src))

print("Nhom ca (tong / do):", "; ".join("%s=%d/%d" % (k, v[0], v[1]) for k, v in sorted(DO.items())))
if fails:
    print("HONG — %d loi / %d ca" % (fails, total))
    sys.exit(1)
print("DAT — 0 loi / %d ca" % total)
