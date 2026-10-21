# -*- coding: utf-8 -*-
"""B65-5-L0 — test cua TESTER doc lap (S1t) cho nhanh sun/B65-5-L0-s2 @ 5f77a1d.

KHONG goi Groq / MES. Moi duong mang trong file nay bi chan (urlopen bi thay bang ham nem loi).
Phan doi chieu DB (chi SELECT qua Tools/doc_sun_db.sh) chi chay khi dat B65_TESTER_DB=1.

Chay: cd Backend && ../.venv/bin/python tests/test_b65_5_l0_tester.py
  B65_TESTER_DB=1 ../.venv/bin/python tests/test_b65_5_l0_tester.py   # them doi chieu DB that
  B65_TESTER_NHANH=1 ...                                               # bo phan chay Tools/do_b65_5.py (~35 s)

Quy uoc: 'SAI  ...' = loi PHAI SUA (lam test do); 'CANH BAO ...' = NEN SUA (khong lam do).
"""
import ast
import contextlib
import csv
import io
import json
import os
import random
import re
import subprocess
import sys
import unicodedata
import urllib.request
from datetime import datetime, timedelta

_TESTS = os.path.dirname(os.path.abspath(__file__))
_BACKEND = os.path.dirname(_TESTS)
_GOC = os.path.dirname(_BACKEND)
sys.path.insert(0, _TESTS)
import hoi_quy_chat_that as H  # noqa: E402


# ------------------------------------------------------------------ chan mang (an toan: khong bao gio goi that)
def _cam_mang(*a, **k):
    raise AssertionError("test tester KHONG duoc goi mang")


urllib.request.urlopen = _cam_mang

fails, n, canh_bao = 0, 0, []


def ok(cond, msg):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI  " + msg)


def nen(cond, msg):
    if not cond:
        canh_bao.append(msg)


luot = H.doc_fixture()
with open(H.FIXTURE, encoding="utf-8") as f:
    RAW = f.read()
that = [l for l in luot if l.get("nguon") != "dung"]


def ma_cua(l):
    return (l.get("trang_thai_ky_vong") or {}).get("ma")


# ================================================================== 1. FIXTURE
# 1a. ky_vong khong chua so lieu: khong co gia tri so; chuoi co chu so chi duoc o from/to (ngay),
#     doi_tuong.nguyen_van (ten may/model), tra_loi_khong_chua (chuoi CAM xuat hien) va ghi chu.
_CHO_CHU_SO = re.compile(r"^kv\.(from|to|doi_tuong\[\]\.nguyen_van|tra_loi_khong_chua\[\]|ghi_chu|ly_do)$")


def _duyet(x, p):
    if isinstance(x, dict):
        for k, v in x.items():
            yield from _duyet(v, p + "." + str(k))
    elif isinstance(x, list):
        for v in x:
            yield from _duyet(v, p + "[]")
    else:
        yield p, x


for l in luot:
    for p, v in _duyet(l.get("ky_vong") or {}, "kv"):
        if isinstance(v, bool) or v is None:
            continue
        ok(not isinstance(v, (int, float)), "%s ky_vong co gia tri so %s=%r (ky vong khong duoc ghi so lieu)" % (l["id"], p, v))
        if isinstance(v, str) and re.search(r"\d", v):
            ok(bool(_CHO_CHU_SO.match(p)), "%s ky_vong co chu so o truong %s=%r" % (l["id"], p, v[:60]))
# ngay trong tra_loi_khong_chua: chi la ngay (dd/mm/yyyy), khong phai con so do luong
for l in luot:
    for s in (l.get("ky_vong") or {}).get("tra_loi_khong_chua") or []:
        so = re.sub(r"\d{1,2}/\d{1,2}/\d{4}", "", str(s))
        ok(not re.search(r"\d", so), "%s tra_loi_khong_chua co con so khong phai ngay: %r" % (l["id"], s))

# 1b. khong email / khoa / token / userId / session_id that
ok(re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", RAW) is None, "fixture co email")
ok(re.search(r"%40", RAW) is None, "fixture co email ma hoa URL (%40)")
for pat, ten in ((r"gsk_[A-Za-z0-9]{8,}", "khoa Groq"), (r"eyJ[A-Za-z0-9_-]{10,}", "JWT"), (r"Bearer\s+\S", "Bearer"),
                 (r"\b(?:FAC01|DJVN1)-\d+-(?:FAC01|DJVN1)", "session_id MES"),
                 (r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", "uuid"),
                 (r"\buser_?id\b|\buserId\b|\buser_name\b|\bsession_id\b", "khoa user/session"),
                 (r"/export/last-result", "URL export (chua user_id)")):
    ok(re.search(pat, RAW) is None, "fixture co chuoi giong %s" % ten)

# 1c. moi trang thai 1-5 co >= 3 ca
dem = {}
for l in luot:
    dem[ma_cua(l)] = dem.get(ma_cua(l), 0) + 1
for ma in (1, 2, 3, 4, 5):
    ok(dem.get(ma, 0) >= 3, "trang thai %d chi co %d ca" % (ma, dem.get(ma, 0)))

# 1d. luot da xoa (nguon request_log, khong con cau tra loi) phai cham 'mot_phan'; luot con tra loi phai 'day_du'
for l in that:
    xoa = str(l.get("nguon", "")).startswith("request_log")
    co_tl = l["that"].get("tra_loi") is not None
    ok(not (xoa and l.get("cham") != "mot_phan"),
       "%s: hoi thoai da xoa (khong con tra_loi) ma cham=%r, phai 'mot_phan'" % (l["id"], l.get("cham")))
    ok(not (co_tl and not xoa and l.get("cham") != "day_du"),
       "%s: nguon messages, con tra_loi + ke_hoach ma cham=%r, phai 'day_du'" % (l["id"], l.get("cham")))

# 1e. luot 'mot_phan' KHONG duoc tinh dung/sai trong baseline tay (chi 'mot phan')
dong = []
tong = H.bao_cao_that(luot, ra=dong.append)
day_du = [l for l in that if l.get("cham") == "day_du"]
tay_dd = sum(1 for l in day_du if l.get("ket_qua_that") == "DUNG")
mp_dung_sai = [l["id"] for l in that if l.get("cham") == "mot_phan" and l.get("ket_qua_that") in ("DUNG", "SAI")]
ok(tong["tay_dung"] == tay_dd,
   "baseline 'dung_tay' tinh ca %d luot mot_phan la DUNG/SAI (%s ...): tay_dung=%d, chi day_du=%d/%d"
   % (len(mp_dung_sai), ", ".join(x[:8] for x in mp_dung_sai[:4]), tong["tay_dung"], tay_dd, len(day_du)))

# 1f. 5 luot trang thai 1-4 co ky_vong.loai du_lieu: ky vong mau thuan voi trang thai (Sun tra so -> vua 'dat' vua
#     bi dem 'tra so khi khung chua chac'). Chap nhan khi co ghi_chu (cho Q2/Q3/Q4) — chi canh bao.
for l in luot:
    if ma_cua(l) in (1, 2, 3, 4) and (l.get("ky_vong") or {}).get("loai") == "du_lieu":
        tt = l.get("trang_thai_ky_vong") or {}
        nen(bool(tt.get("ghi_chu") or (l.get("ky_vong") or {}).get("ghi_chu")),
            "%s trang thai %s nhung ky_vong.loai=du_lieu, khong co ghi_chu" % (l["id"], ma_cua(l)))

# 1g. phien_ban_prod suy tu tag deploy-YYYYMMDD-HHMM (gio VN) hop ly
def _git(*a):
    return subprocess.run(["git"] + list(a), cwd=_GOC, capture_output=True, check=True, text=True).stdout


tags = []
for t in _git("tag", "-l", "deploy-*").split():
    m = re.match(r"deploy-(\d{8})-(\d{4})$", t)
    if m:
        tags.append((datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M"), _git("rev-parse", t + "^{commit}").strip()))
tags.sort()
ok(len(tags) >= 5, "it tag deploy (%d)" % len(tags))
for l in that:
    tg = datetime.strptime(l["thoi_diem_vn"], "%Y-%m-%d %H:%M:%S")
    truoc = [tc for tc in tags if tc[0] <= tg]
    if not truoc:
        continue
    pb = str(l.get("phien_ban_prod", "")).split(" ")[0]
    gan = [tc for tc in tags if abs((tc[0] - tg).total_seconds()) <= 600]
    hop_le = {truoc[-1][1]} | ({tc[1] for tc in gan} | ({truoc[-2][1]} if gan and len(truoc) > 1 else set()))
    ok(any(h.startswith(pb) for h in hop_le) and len(pb) >= 7,
       "%s phien_ban_prod %r khong khop tag deploy truoc %s (%s)" % (l["id"], pb, l["thoi_diem_vn"], truoc[-1][1][:7]))
    if gan:
        ok("10" in str(l.get("phien_ban_prod")), "%s sat gio deploy (<=10 phut) ma khong ghi chu" % l["id"])

# ================================================================== 2. BO CHAM
def lg(i, ma, loai, tra_loi="x"):
    return {"id": i, "trang_thai_ky_vong": {"ma": ma}, "that": {"loai": loai, "tra_loi": tra_loi}}


# 2a. tra_so_khi_khung_chua_chac: duong / am tu dung
duong = [lg("d%d" % ma, ma, "du_lieu", "San luong TMS hom nay: **1 234** sp") for ma in (1, 2, 3, 4)]
am = [lg("a0", 0, "du_lieu", "**1 234** sp"), lg("a5", 5, "du_lieu", "**1 234**"),
      lg("a1", 1, "hoi_lai", "Ban muon xem line nao?"), lg("a2", 2, "chat", "Ma g5592 la model hay line?"),
      lg("a3", 3, "tu_choi", "Sun chua doc duoc ky 'dip le'"),
      {"id": "dung", "nguon": "dung", "trang_thai_ky_vong": {"ma": 2}},
      {"id": "khong_that", "trang_thai_ky_vong": {"ma": 2}, "that": None}]
ok(H.tra_so_khi_khung_chua_chac(duong + am) == ["d1", "d2", "d3", "d4"],
   "tra_so duong/am: %s" % H.tra_so_khi_khung_chua_chac(duong + am))
# bieu do = chay cong cu du lieu + hien so -> PHAI dem
ok(H.tra_so_khi_khung_chua_chac([lg("bd", 2, "bieu_do", "")]) == ["bd"],
   "tra_so_khi_khung_chua_chac bo sot loai 'bieu_do' o trang thai 1-4 (hoi_quy_chat_that.py:216)")
# cau tra loi loai chat/hoi_lai nhung co con so do luong o trang thai 1-4 (LLM tra so trong cau hoi lai)
nen(H.tra_so_khi_khung_chua_chac([lg("hl", 1, "hoi_lai", "Thang nay TMS dat 2 294 sp. Ban muon line nao?")]) == ["hl"],
    "tra_so chi dua vao loai: cau 'hoi_lai'/'chat' co con so o trang thai 1-4 khong bi dem")
# ma kieu chuoi (YAML '2') khong duoc lam lot
nen(H.tra_so_khi_khung_chua_chac([{"id": "s", "trang_thai_ky_vong": {"ma": "2"}, "that": {"loai": "du_lieu"}}]) == ["s"],
    "ma dang chuoi '2' bi bo qua im lang (format test chan o fixture, nhung --chay voi fixture khac thi lot)")

# 2b. menu chung: bien the
M1 = "Bạn muốn xem số liệu của khoảng thời gian nào? • **Hôm nay**"
M2 = "Mình là Sun… bạn hỏi kèm nhà máy (TMS/DJVN), loại số liệu và mốc thời gian giúp mình nhé."
for s, ten in ((M1, "nguyen ban 1"), (M2, "nguyen ban 2"), (M1.upper(), "HOA"), (M2.upper(), "HOA 2"),
               (M1.replace(" ", " "), "nbsp"), (M1.replace(" thời", "\n  thời"), "xuong dong"),
               ("**" + M1 + "**", "markdown dam")):
    ok(H.la_menu_chung(s), "menu_chung khong nhan bien the '%s'" % ten)
nen(H.la_menu_chung(unicodedata.normalize("NFD", M1)),
    "menu_chung khong nhan chuoi Unicode NFD (dau to hop) — nen chuan NFC truoc khi so (hoi_quy_chat_that.py:195-201)")
for s in ("Bạn muốn xem sản lượng line nào của TMS hôm nay?", "Khoảng thời gian 01/10–15/10 có 3 lỗi",
          "Bạn muốn xem số liệu của nhà máy nào?", ""):
    ok(not H.la_menu_chung(s), "menu_chung bat nham cau hoi dung cum: %r" % s)
ids, kd = H.menu_chung([lg("m1", 3, "hoi_lai", M1), lg("m2", 0, "chat", M2.upper()), lg("m3", 1, "hoi_lai", "Line nào?"),
                        {"id": "m4", "trang_thai_ky_vong": {"ma": 1}, "that": {"loai": "hoi_lai", "tra_loi": None}}])
ok((ids, kd) == (["m1", "m2"], 1), "menu_chung dem: %s" % ((ids, kd),))

# 2c. --chay: trang thai 1-4 ma chay cong cu -> SAI
for ma in (1, 2, 3, 4):
    ok(H.khong_chay_cong_cu({"trang_thai_ky_vong": {"ma": ma}}, {"loai": "du_lieu"})[0] is False,
       "khong_chay_cong_cu: ma %d + du_lieu phai SAI" % ma)
    ok(H.khong_chay_cong_cu({"trang_thai_ky_vong": {"ma": ma}}, {"loai": "bieu_do"})[0] is False,
       "khong_chay_cong_cu: ma %d + bieu_do (chay cong cu ve bieu do) phai SAI (hoi_quy_chat_that.py:239)" % ma)
    ok(H.khong_chay_cong_cu({"trang_thai_ky_vong": {"ma": ma}}, {"loai": "hoi_lai"})[0] is True,
       "khong_chay_cong_cu: ma %d + hoi_lai phai dat" % ma)
for ma in (0, 5):
    ok(H.khong_chay_cong_cu({"trang_thai_ky_vong": {"ma": ma}}, {"loai": "du_lieu"})[0] is True,
       "khong_chay_cong_cu: ma %d + du_lieu phai dat" % ma)

# 2d. so from/to: bo qua khi khac ngay — trong cham() VA trong tong ket cua --chay
KV = {"loai": "du_lieu", "cong_cu": "san_luong", "nha_may": "TMS", "from": "2026-10-15", "to": "2026-10-15"}
KQ_HOM_NAY = {"loai": "du_lieu", "entity": "production", "tra_loi": "ok",
              "ke_hoach": {"entity": "production", "nha_may": "TMS", "from": "2030-01-02", "to": "2030-01-02"}}
ok(H.cham(KV, KQ_HOM_NAY, so_ngay=False)[0], "cham(so_ngay=False) phai bo so from/to")
ok(not H.cham(KV, KQ_HOM_NAY, so_ngay=True)[0], "cham(so_ngay=True) phai so from/to")
ok(any("khac ngay" in x for x in H.cham(KV, KQ_HOM_NAY, so_ngay=False)[1]), "khac ngay phai ghi chu")

LUOT_GIA = [{"id": "g1", "hoi_thoai": 1, "nguon": "messages", "thoi_diem_vn": "2026-10-15 08:00:00", "nha_may_phien": "TMS",
             "phien_ban_prod": "x", "cau": "san luong hom nay", "ky_vong": KV, "trang_thai_ky_vong": {"ma": 0},
             "cham": "day_du", "ket_qua_that": "DUNG", "dap_an": "duyet",
             "that": {"loai": "du_lieu", "tra_loi": "cu", "ke_hoach": dict(KQ_HOM_NAY["ke_hoach"], **{"from": "2026-10-15", "to": "2026-10-15"})}}]


@contextlib.contextmanager
def _moi_truong(**kv):
    cu = {k: os.environ.get(k) for k in kv}
    try:
        for k, v in kv.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        yield
    finally:
        for k, v in cu.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _chay_gia(env, tra_ve=None):
    """Goi H.chay() voi _goi / doc_fixture / bao_cao_that gia. Tra (rc, so_lan_goi, tong_ket, stdout)."""
    goi, tk = [], {}
    g_cu, d_cu, b_cu = H._goi, H.doc_fixture, H.bao_cao_that

    def goi_gia(url, key, cau, sid, nm):
        goi.append(cau)
        return tra_ve or {}

    def bc(kq, ra=print):
        tk.update(b_cu(kq, ra=lambda *_: None))
        return tk

    H._goi, H.doc_fixture, H.bao_cao_that = goi_gia, (lambda path=None: [dict(x) for x in LUOT_GIA]), bc
    out = io.StringIO()
    try:
        with _moi_truong(**env), contextlib.redirect_stdout(out):
            rc = H.chay()
    finally:
        H._goi, H.doc_fixture, H.bao_cao_that = g_cu, d_cu, b_cu
    return rc, len(goi), tk, out.getvalue()


PH_HOM_NAY = {"decision": {"mode": "data", "entity": "production", "nha_may": "TMS",
                           "filters": {"from": "2030-01-02", "to": "2030-01-02"}}, "chat_text": "ok"}
rc, so_goi, tk, out = _chay_gia({"HOI_QUY_URL": "http://gia.invalid", "HOI_QUY_API_KEY": "k"}, PH_HOM_NAY)
dong_dat = [x for x in out.splitlines() if x.startswith("g1 ")]
ok(so_goi == 1 and dong_dat and " DAT " in dong_dat[0] + " ", "--chay gia: dong cham tung luot phai DAT (khac ngay): %r" % dong_dat)
ok(tk.get("dat") == 1,
   "--chay: tong ket bao_cao_that(kq) cham lai voi so_ngay=True -> luot khac ngay bi tinh KHONG dat (dat=%s), "
   "lech voi dong tung luot (hoi_quy_chat_that.py:253 + :409)" % tk.get("dat"))

# ================================================================== 3. --chay KHONG chay khi thieu URL/KEY; khong o run_all
rc, so_goi, _, _ = _chay_gia({"HOI_QUY_URL": None, "HOI_QUY_API_KEY": "k"})
ok(rc != 0 and so_goi == 0, "--chay thieu HOI_QUY_URL van goi (%d lan, rc=%s)" % (so_goi, rc))
rc, so_goi, _, _ = _chay_gia({"HOI_QUY_URL": "http://gia.invalid", "HOI_QUY_API_KEY": None})
ok(rc != 0 and so_goi == 0,
   "--chay thieu HOI_QUY_API_KEY van gui %d request (rc=%s) — chi kiem url (hoi_quy_chat_that.py:381)" % (so_goi, rc))
rc, so_goi, _, _ = _chay_gia({"HOI_QUY_URL": "", "HOI_QUY_API_KEY": ""})
ok(rc != 0 and so_goi == 0, "--chay URL/KEY rong van goi")
# main() khong co --chay thi khong bao gio goi chay()
g_cu = H.chay
H.chay = lambda *a, **k: (_ for _ in ()).throw(AssertionError("chay() bi goi"))
try:
    with contextlib.redirect_stdout(io.StringIO()):
        ok(H.main(["--that", "--gioi-han", "3"]) == 0, "main --that")
        ok(H.main([]) == 0, "main mac dinh phai la --that")
except AssertionError as e:
    ok(False, "main khong --chay ma goi chay(): %s" % e)
finally:
    H.chay = g_cu

with open(os.path.join(_TESTS, "run_all.py"), encoding="utf-8") as f:
    RA = f.read()
dk = set(re.findall(r"tests/[\w/]*hoi_quy_chat_that[\w]*\.py", RA))
ok(dk == {"tests/test_hoi_quy_chat_that_dinh_dang.py"}, "run_all dang ky hoi_quy_chat_that ngoai bo dinh dang: %s" % dk)
ok("--chay" not in RA and "HOI_QUY_URL" not in RA, "run_all co nhac --chay / HOI_QUY_URL")
with open(os.path.join(_TESTS, "test_hoi_quy_chat_that_dinh_dang.py"), encoding="utf-8") as f:
    t = ast.parse(f.read())
goi_ten = {getattr(nd.func, "attr", getattr(nd.func, "id", None)) for nd in ast.walk(t) if isinstance(nd, ast.Call)}
ok(not ({"chay", "_goi", "urlopen"} & goi_ten), "test dinh dang (o run_all) goi chay/_goi/urlopen: %s" % ({"chay", "_goi", "urlopen"} & goi_ten))

# ================================================================== 4. Tools/do_b65_5.py
DO = os.path.join(_GOC, "Tools", "do_b65_5.py")
with open(DO, encoding="utf-8") as f:
    src = f.read()
t = ast.parse(src)
chuoi = {nd.value for nd in ast.walk(t) if isinstance(nd, ast.Constant) and isinstance(nd.value, str)}
for cam in ("checkout", "switch", "reset", "stash", "worktree", "clean", "restore", "apply"):
    ok(cam not in chuoi, "do_b65_5.py co lenh git '%s'" % cam)
ok("show" in chuoi and "ls-tree" in chuoi, "do_b65_5.py phai doc bang git show / ls-tree")
# Giai thich lech 423 vs 419 (so S1 dem tay @f283844): S1 dem DONG co re.compile (grep -c), script dem LAN XUAT HIEN;
# 4 dong co 2 re.compile (kiem_so.py:83, :87, ca_nhan.py:207, chi_so.py:26) -> 423 - 4 = 419; ngoai tang 1-2: 348 - 4 = 344.
_T12 = r"/(hieu_cau|time_expressions|thuc_the|domain_registry|dinh_tuyen|ten_goi_map)\.py:"
dong_rc = [x for x in _git("grep", "-c", r"re\.compile", "f283844", "--", "Backend/app/*.py").splitlines() if x]
ok(sum(int(x.rsplit(":", 1)[1]) for x in dong_rc) == 419, "so DONG co re.compile @f283844 phai = 419 (so S1)")
ok(sum(int(x.rsplit(":", 1)[1]) for x in dong_rc if not re.search(_T12, x)) == 344, "so DONG ngoai tang 1-2 = 344 (so S1)")
hai = [x for x in _git("grep", "-n", r"re\.compile.*re\.compile", "f283844", "--", "Backend/app/*.py").splitlines() if x]
ok(len(hai) == 4, "so dong co 2 re.compile @f283844 = 4: %d" % len(hai))

if not os.environ.get("B65_TESTER_NHANH"):
    head0, st0 = _git("rev-parse", "HEAD"), _git("status", "--porcelain")
    kq = {}
    for rev in ("f283844", "d646ef5"):
        for lan in (1, 2):
            p = subprocess.run([sys.executable, DO, rev, "--json"], cwd=_GOC, capture_output=True, text=True, timeout=300)
            ok(p.returncode == 0, "do_b65_5 %s lan %d rc=%s" % (rev, lan, p.returncode))
            kq.setdefault(rev, []).append(json.loads(p.stdout) if p.returncode == 0 else None)
        ok(kq[rev][0] == kq[rev][1], "do_b65_5 %s khong on dinh giua 2 lan chay" % rev)
    ok(_git("rev-parse", "HEAD") == head0 and _git("status", "--porcelain") == st0, "do_b65_5 doi HEAD / cay lam viec")
    a = (kq["f283844"][0] or {}).get("a_re_compile", {})
    ok((a.get("text_tong"), a.get("text_ngoai"), a.get("ast_tong")) == (423, 348, 423), "do @f283844: %s" % a)
    ok(a.get("text_tong", 0) - len(hai) == 419, "423 - 4 dong doi = 419")
    b = (kq["d646ef5"][0] or {}).get("a_re_compile", {})
    ok((b.get("text_tong"), b.get("text_ngoai")) == (395, 325), "do @d646ef5: %s" % b)
    p = subprocess.run([sys.executable, DO, "khong_co_rev_nay"], cwd=_GOC, capture_output=True, text=True, timeout=60)
    ok(p.returncode == 2, "rev sai phai rc=2: %s" % p.returncode)

# ================================================================== 5. DB that (tuy chon, chi SELECT)
if os.environ.get("B65_TESTER_DB") == "1":
    # doc_sun_db.sh khong duoc theo doi trong git -> lay tu repo chinh (thu muc cha cua git-common-dir)
    DB = os.path.join(_GOC, "Tools", "doc_sun_db.sh")
    if not os.path.exists(DB):
        DB = os.path.join(os.path.dirname(os.path.abspath(os.path.join(_GOC, _git("rev-parse", "--git-common-dir").strip()))),
                          "Tools", "doc_sun_db.sh")

    def q(sql):
        o = subprocess.run([DB, sql], capture_output=True, text=True, check=True, env=dict(os.environ, DINH_DANG="csv")).stdout
        return list(csv.DictReader(io.StringIO(o)))

    def gon(s):
        return " ".join(str(s or "").split())

    rnd = random.Random(4747)
    mau = rnd.sample(that, 12)
    for l in mau:
        i = l["id"]
        ok(re.fullmatch(r"[0-9a-f]{16}", i) is not None, "%s id khong phai request_id" % i)
        rl = q("select question, answer_kind, created_at + interval '7 hour' as vn from request_log where request_id = '%s'" % i)
        ok(len(rl) == 1, "%s khong co trong request_log" % i)
        if not rl:
            continue
        ok(gon(rl[0]["question"]) == gon(l["cau"]), "%s cau lech DB" % i)
        ok(rl[0]["vn"][:19] == l["thoi_diem_vn"], "%s thoi diem lech DB %s" % (i, rl[0]["vn"][:19]))
        ok(rl[0]["answer_kind"] == l["that"].get("answer_kind"), "%s answer_kind lech DB" % i)
        ms = q("select content, conversation_id from messages where request_id = '%s' and role = 'assistant' order by id" % i)
        tl = l["that"].get("tra_loi")
        if tl is None:
            ok(not ms, "%s fixture khong co tra_loi nhung DB con messages" % i)
        else:
            ok(bool(ms) and str(ms[-1]["conversation_id"]) == str(l.get("hoi_thoai")), "%s hoi_thoai lech DB" % i)
            ru = gon(tl).rstrip("…").rstrip()
            ok(bool(ms) and gon(ms[-1]["content"]).startswith(ru), "%s tra_loi rut gon khong la tien to cau tra loi DB" % i)
    # tong so luot that trong cua so = so luot fixture
    c = q("select count(*) as n from request_log where created_at >= '2026-10-15 13:00' and created_at < '2026-10-21 06:40'")
    ok(int(c[0]["n"]) == len(that), "so luot request_log trong cua so %s != fixture %d" % (c[0]["n"], len(that)))
    # #1874 (3e1901897bae45b2): chi MO TA — cot 'Thoi gian dung (phut)' va OA khop voi don vi PHUT
    r = q("select response_json::text as j from messages where request_id = '3e1901897bae45b2' and role = 'assistant'")
    if r:
        bang = [b for b in json.loads(r[0]["j"]).get("blocks", []) if b.get("type") == "table"]
        if bang:
            nhan = {c_["key"]: c_.get("label") for c_ in bang[0]["columns"]}
            print("#1874: nhan cot loss_minutes=%r work_minutes=%r" % (nhan.get("loss_minutes"), nhan.get("work_minutes")))
            khop = [abs(100 * (1 - x["loss_minutes"] / x["work_minutes"]) - x["availability_pct"]) < 0.06
                    for x in bang[0]["rows"] if x.get("work_minutes")]
            print("#1874: OA = 1 - loss/work (cung don vi) khop %d/%d dong" % (sum(khop), len(khop)))

for c_ in canh_bao:
    print("CANH BAO " + c_)
print("%s — %d loi / %d ca (%d canh bao)" % ("DAT" if not fails else "HONG", fails, n, len(canh_bao)))
sys.exit(1 if fails else 0)
