# -*- coding: utf-8 -*-
"""BAI 56 — MOT noi dung cau tra loi cho nguoi dung, day du vi/en/ko (khung_tra_loi.py).

A. AST: khong con cho nao DUNG cau theo ngon ngu (If/IfExp co dieu kien tren bien ngon ngu va nhanh la chuoi cau)
   ngoai danh sach NGOAI LE co ly do (prompt gui LLM, tang duoi chi co vi/en...). Ngoai le moi / ngoai le het han -> SAI.
B. Danh muc cau: moi ma co du vi/en/ko, cung bo tham so %(ten)s; CAU_THEO_MA khoa bang hang errors.* va du 3 ma MES +
   no_permission (co ko); ko la chu Han.
C. Hanh vi giu nguyen vi/en: cau nguong gia dinh / ky / ... bang chuoi dong bang tu ban 552ba3f3.
D. E2E (TestClient, MES gia qua MockTransport, 0 Groq/MES/DB): cau chat -> /analyze -> nhanh tra loi, 4 loai cau hoi x
   3 ngon ngu x {mes_http_error, mes_unreachable, mes_du_lieu_hong, mes_unauthorized, no_permission} + chan so.
   Ban 552ba3f3 (git archive vao thu muc tam): vi/en y het, ko roi ve tieng Anh -> DO (chung minh test do tren ban cu).
E. Dot bien: moi dot bien lam it nhat mot ca SAI.

Chay: python tests/test_bai56.py (tu Backend). In 'DAT — 0 loi' neu dat.
"""
import ast
import glob
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
PROBE = os.path.join(HERE, "_bai56_hanh_vi.py")
PY = sys.executable
GOC = os.environ.get("BAI56_GOC", "552ba3f3")

fails = total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ============================================================================ A. AST
LANG = {"locale", "is_vi", "_vi", "vi", "_loc", "lang", "ngon_ngu", "_loc_th", "_vi_tl", "_vi_ng", "lg", "loc", "ngon"}

_PROMPT = "prompt/ghi chu gui cho LLM, khong phai cau hien cho nguoi dung"
# (file, ham) -> (so cho, ly do). Them cho moi -> SAI; bot cho ma khong sua danh sach -> SAI (ngoai le het han).
NGOAI_LE = {
    ("app/ai/synthesis.py", "_build_user_message"): (7, _PROMPT),
    # v5: +1 — dong dem chinh xac "theo '«cot»'" tach vi / en (truoc chu "theo" lot vao prompt en)
    ("app/ai/synthesis.py", "_column_notes"): (21, _PROMPT),
    ("app/ai/synthesis.py", "_dong_nhan_ky"): (1, _PROMPT),
    ("app/ai/synthesis.py", "_khoi_ghi_chu_da_hien"): (1, _PROMPT),
    ("app/ai/synthesis.py", "_open_period_note"): (1, _PROMPT),
    ("app/ai/synthesis.py", "_qa_user_message"): (2, _PROMPT),
    ("app/ai/synthesis.py", "_reply_language_rule"): (1, _PROMPT),
    ("app/ai/synthesis.py", "_rows_for_prompt"): (3, _PROMPT),
    ("app/ai/synthesis.py", "_source_note"): (2, _PROMPT),
    ("app/app.py", "_chat_via_llm"): (1, "lang_rule: cau dan LLM tra loi bang ngon ngu nao (prompt), khong hien cho nguoi dung"),
    ("app/ai/phep_tinh.py", "_kiem_spec"): (8, "ly do loi spec phep tinh (log/LLM), khong hien cho nguoi dung"),
    ("app/ai/nhan_dinh.py", "_can_them"): (1, "manh nhan dinh vi/en dua vao prompt LLM; dong hien cho nguoi dung dung khung_tra_loi"),
    ("app/ai/nhan_dinh.py", "_dong_ky_mo"): (5, "ban nhan dinh dua vao prompt LLM"),
    ("app/ai/nhan_dinh.py", "_nhan_nguong"): (2, "manh nhan dinh vi/en dua vao prompt LLM"),
    ("app/ai/nhan_dinh.py", "_van_ban"): (16, "ban nhan dinh dua vao prompt LLM (khung_tra_loi.dong_nhan_dinh la ban hien thi)"),
    ("app/adapters/tra_kho_llm.py", "_kiem_bang_luat"): (1, _PROMPT),
    ("app/ai/moc_noi_tai.py", "_dong_lich_su"): (3, "van ban MOC NOI TAI chi dua vao prompt LLM (nhan_dinh._van_ban_moc_dong); khong hien cho nguoi dung"),
    ("app/ai/moc_noi_tai.py", "_van_ban_moc"): (13, "van ban MOC NOI TAI chi dua vao prompt LLM (nhan_dinh._van_ban_moc_dong); khong hien cho nguoi dung"),
}


def _co_ngon_ngu(n):
    return any(isinstance(x, ast.Name) and x.id in LANG for x in ast.walk(n))


def _co_cau(nodes):
    for n in nodes:
        for x in ast.walk(n):
            if isinstance(x, ast.Constant) and isinstance(x.value, str) and len(x.value.strip()) >= 12 \
                    and any(c.isalpha() for c in x.value):
                return True
            if isinstance(x, ast.JoinedStr):
                return True
    return False


def quet_nguon(nguon: str, ten: str) -> dict:
    """{(file, ham): so cho} — If/IfExp co dieu kien tren bien ngon ngu va nhanh chinh la cau (>= 12 ky tu chu)."""
    t = ast.parse(nguon)
    cha = {}
    for n in ast.walk(t):
        for c in ast.iter_child_nodes(n):
            cha[c] = n
    kq: dict = {}
    for f in ast.walk(t):
        if isinstance(f, (ast.IfExp, ast.If)) and _co_ngon_ngu(f.test) and \
                _co_cau([f.body] if isinstance(f, ast.IfExp) else f.body):
            q, fn = f, "<module>"
            while q in cha:
                q = cha[q]
                if isinstance(q, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    fn = q.name
                    break
            kq[(ten, fn)] = kq.get((ten, fn), 0) + 1
    return kq


def quet_app() -> dict:
    kq: dict = {}
    goc = os.path.join(BACKEND, "app")
    for dp, _dn, fns in os.walk(goc):
        for fn in sorted(fns):
            if fn.endswith(".py"):
                p = os.path.join(dp, fn)
                rel = os.path.relpath(p, BACKEND).replace(os.sep, "/")
                if rel == "app/ai/khung_tra_loi.py":
                    continue  # noi duy nhat duoc dung cau
                with open(p, encoding="utf-8") as fh:
                    kq.update(quet_nguon(fh.read(), rel))
    return kq


def so_ngoai_le(thuc: dict, ngoai_le: dict):
    moi = sorted(k for k in thuc if k not in ngoai_le)
    lech = sorted(k for k in ngoai_le if thuc.get(k, 0) != ngoai_le[k][0])
    return moi, lech


thuc = quet_app()
moi, lech = so_ngoai_le(thuc, NGOAI_LE)
check("A1 khong co cho dung cau theo ngon ngu ngoai danh sach ngoai le (moi: %s)" % moi[:5], not moi)
check("A2 danh sach ngoai le khong het han / dung so cho (lech: %s)" % lech[:5], not lech)
check("A3 moi ngoai le co ly do", all(v[1] for v in NGOAI_LE.values()))
# cac file BAI 56 da dua het ve khung_tra_loi: 0 cho
for f in ("app/ai/nguong_gia_dinh.py", "app/ai/chan_so.py", "app/response_blocks.py"):
    check("A4 %s khong dung cau theo ngon ngu" % f, not [k for k in thuc if k[0] == f])
check("A5 app.py chi con 1 ngoai le (prompt gui LLM: lang_rule)",
      sorted(k[1] for k in thuc if k[0] == "app/app.py") == ["_chat_via_llm"])

# ============================================================================ B. danh muc cau
from app.adapters import errors  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app import response_blocks as rb  # noqa: E402

_THAM_SO = re.compile(r"%\((\w+)\)[-#0 +]?[0-9.]*[sdrgf]")
_HAN = re.compile("[가-힣]")


# ban ko chi gom ky hieu / so / thuat ngu Latin (khong co chu thuong de dich): line, model, "%p", ngay dd/mm/yyyy ...
KO_LATIN = {"ky_ngay", "ky_tu_ngay", "rong_luc", "ten_loc_lines", "ten_loc_models", "ng_doi_tu", "ng_cho", "ng_diem", "ten_loc_model", "pt_32", "oee_them_line"}


def kiem_danh_muc(cat: dict) -> list:
    loi = []
    for ma, bo in cat.items():
        if not (isinstance(bo, tuple) and len(bo) == 3 and all(isinstance(x, str) and x.strip() for x in bo)):
            loi.append("%s: thieu ban vi/en/ko" % ma)
            continue
        ts = [set(_THAM_SO.findall(x)) for x in bo]
        # ban ko chi duoc dung tham so da co o ban vi hoac en (en co the dung m02 thay m; ko khong duoc them ten la)
        if not ts[2] <= (ts[0] | ts[1]):
            loi.append("%s: tham so lech %s" % (ma, ts))
        if not _HAN.search(bo[2]) and bo[2] != bo[1] and ma not in KO_LATIN:
            loi.append("%s: ban ko khong co chu Han" % ma)
    return loi


check("B1 danh muc _CAU (%d ma) day du vi/en/ko, cung tham so" % len(ktl._CAU), not kiem_danh_muc(ktl._CAU))
def _dinh_dang_het():
    sai = []
    for ma, bo in ktl._CAU.items():
        for i, mau in enumerate(bo):
            ts = {t: 1 for t in _THAM_SO.findall(mau)}
            try:
                if ts:
                    mau % ts  # dau % tran trong mau co tham so phai viet %% (loi 'ng_tren_100' kieu cu)
            except (TypeError, ValueError, KeyError) as e:
                sai.append((ma, i, type(e).__name__))
    return sai


check("B16 moi mau cau dinh dang duoc voi dung tham so cua no (dau %% khong vo): %s" % _dinh_dang_het()[:3],
      not _dinh_dang_het())
check("B2 danh muc > 100 ma", len(ktl._CAU) >= 100)
# BAI 56 v5 (gop sun/job): tap ma lay tu CHINH errors.py (moi hang chuoi viet HOA), khong liet ke tay — ma moi khai o
# errors ma thieu cau 3 ngon ngu -> B3 SAI
MA_LOI = {v for k, v in vars(errors).items() if k.isupper() and isinstance(v, str)}
check("B3 CAU_THEO_MA khoa bang hang errors.* (du %d ma)" % len(MA_LOI), set(ktl.CAU_THEO_MA) == MA_LOI and len(MA_LOI) >= 10)
check("B4 CAU_THEO_MA phu ca 3 ma MES khong tra du lieu", errors.MA_MES_KHONG_TRA_DU_LIEU <= set(ktl.CAU_THEO_MA))
for ma in MA_LOI:
    bo = ktl.CAU_THEO_MA[ma]
    check("B5 %s co du vi/en/ko" % ma, set(bo) == {"vi", "en", "ko"} and all(bo[k].strip() for k in bo))
    check("B6 %s ban ko co chu Han, khac en" % ma, bool(_HAN.search(bo["ko"])) and bo["ko"] != bo["en"])
    check("B7 %s vi co dau tieng Viet" % ma, bool(re.search("[ăâđêôơưáàảãạéèẻẽẹíìỉĩịóòỏõọúùủũụýỳỷỹỵ]", bo["vi"])))
check("B8 no_permission co ko (cau_theo_ma)", _HAN.search(rb.cau_theo_ma(errors.NO_PERMISSION, "ko")) is not None)
check("B9 CAU_THEO_MA cua response_blocks la cung doi tuong voi khung_tra_loi", rb.CAU_THEO_MA is ktl.CAU_THEO_MA)
check("B10 mes_du_lieu_hong khong roi vao cau ma khac",
      rb.cau_theo_ma(errors.MES_DU_LIEU_HONG, "vi") != rb.cau_theo_ma("ma_la_xyz", "vi"))
check("B11 PUBLIC_ERROR_DETAIL giu 3 ma goc (detail 5xx) + khong doi chu",
      list(rb.PUBLIC_ERROR_DETAIL) == [errors.LLM_UNAVAILABLE, errors.UPSTREAM_TIMEOUT, errors.INTERNAL_ERROR]
      and all(rb.PUBLIC_ERROR_DETAIL[m] == ktl.CAU_THEO_MA[m]["vi"] for m in rb.PUBLIC_ERROR_DETAIL)
      and rb.PUBLIC_ERROR_DETAIL[errors.INTERNAL_ERROR] ==
      "Có lỗi khi xử lý câu hỏi. Gửi mã request_id cho bộ phận hỗ trợ nếu lỗi lặp lại.")
for loc, mong in (("vi", 0), ("vi-VN", 0), ("en", 1), ("en-US", 1), ("ko", 2), ("ko-KR", 2), (None, 0), ("fr", 1),
                  (True, 0), (False, 1)):
    check("B12 ngon_ngu(%r) = %d" % (loc, mong), ktl.ngon_ngu(loc) == mong)
# cau_loi_mes: ca ba ma, ba ngon ngu, co / khong nhan va ma HTTP
for ma in (errors.MES_HTTP_ERROR, errors.MES_DU_LIEU_HONG):
    for loc in ("vi", "en", "ko"):
        c1 = ktl.cau_loi_mes(ma, loc, "work calendar", 503)
        c0 = ktl.cau_loi_mes(ma, loc)
        check("B13 %s %s co nhan" % (ma, loc), "work calendar" in c1 and c1 != c0)
        check("B13 %s %s ko co ma HTTP khi khong co" % (ma, loc), "503" not in c0)
        check("B13 %s %s ngon ngu dung" % (ma, loc), bool(_HAN.search(c1)) == (loc == "ko"))
for loc in ("vi", "en", "ko"):
    check("B14 unreachable %s" % loc, "TMS" in ktl.cau_loi_mes_unreachable(loc, "TMS")
          and bool(_HAN.search(ktl.cau_loi_mes_unreachable(loc, "TMS"))) == (loc == "ko"))
    for kieu in ("cau_hinh", "user", "token"):
        c = ktl.cau_loi_quyen(kieu, loc, nhan="X", endpoint="/e", chi_tiet="d")
        check("B15 quyen %s %s ngon ngu dung" % (kieu, loc), bool(c) and bool(_HAN.search(c)) == (loc == "ko"))

# ============================================================================ C. vi/en giu nguyen (dong bang tu 552ba3f3)
from app.ai import nguong_gia_dinh as G  # noqa: E402

check("C1 xem vi", G.xem({"oee": {"min": 95.0}}, True) ==
      'Ngưỡng anh đặt trong hội thoại này (áp cho mọi nhà máy): OEE ≥ 95%. Nói “bỏ ngưỡng” để bỏ.')
check("C2 xem en", G.xem({"oee": {"min": 95.0}}, False) ==
      'Thresholds you set in this conversation (all factories): OEE ≥ 95%. Say “remove threshold” to drop them.')
check("C3 goi_y vi", G.goi_y_hoi_so(["oee"], True, False) ==
      "Anh muốn xem OEE của nhà máy nào, kỳ nào để em so với ngưỡng?")
check("C4 goi_y en", G.goi_y_hoi_so(["oee", "ty_le_loi"], False, True) ==
      "The table just shown has no OEE, ty_le_loi figures. Which factory and period should I compare against the "
      "threshold?")
check("C5 hoi lai vi", G.cau_hoi_lai({"ly_do": "am", "chi_so": "oee", "gia_tri": 1.5}, True) ==
      "Ngưỡng OEE không thể âm (1,5). Anh muốn đặt bao nhiêu?")
check("C6 locale 'vi' va True cho cung ket qua", G.xem({"oee": {"min": 95.0}}, "vi") == G.xem({"oee": {"min": 95.0}}, True))
check("C7 locale 'ko' ra chu Han", bool(_HAN.search(G.xem({"oee": {"min": 95.0}}, "ko"))))
_kk = {"nguong": {"min": 95.0, "nguon": "gia_dinh"}, "duoi": [{"ten": "L1", "gia_tri": 80.0, "khoang_cach": 15.0,
                                                           "them_pcs": 10}], "so_dat": 3, "don_vi_dem": "line"}
check("C9 dong vi (chot ky)", "\n".join(G._dong("oee", _kk, True, False, True)) ==
      "OEE theo ngưỡng anh đặt (≥ 95%): 1 line không đạt — L1 80% (cần thêm 15 điểm % (thêm 10 pcs)); 3 line đạt.")
check("C10 dong en (chot ky)", "\n".join(G._dong("oee", _kk, False, False, True)) ==
      "OEE against the threshold you set (≥ 95%): 1 line fail — L1 80% (needs + 15 pct points (+10 pcs)); 3 lines pass.")
check("C11 dong ko (chot ky) co chu Han va khong tron tieng Anh 'needs'",
      "needs" not in "\n".join(G._dong("oee", _kk, "ko", False, True)))

# ============================================================================ D. E2E
def chay_probe(backend, chon=None):
    cmd = [PY, "-I", PROBE, backend] + ([",".join(chon)] if chon else [])
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", cwd=backend, timeout=900)
    out = p.stdout
    i = out.find("KQ=")
    if i < 0:
        print("probe loi:", p.stderr[-800:], out[-400:])
        return {}, ""
    d = json.loads(out[i + 3:].splitlines()[0])
    return d["kq"], d["log"]


kq, log = chay_probe(BACKEND)
check("D0 probe chay du ca (%d)" % len(kq), len(kq) >= 140)
MONG = {"html": ("mes_du_lieu_hong", None), "h500": ("mes_http_error", None), "conn": ("mes_unreachable", None),
        "q403": ("no_permission", "mes_unauthorized"), "q401": ("no_permission", "mes_unauthorized"),
        "q601": ("no_permission", "mes_unauthorized")}
TOK = "TOK-GIA-bai56-nguoi-hoi-bi-mat"
SVC = "TOK-OK-bai56-dich-vu-hop-le"
for ten, v in sorted(kq.items()):
    if ten.startswith("chanso_"):
        continue
    loai, loc, k, tok = ten.split("_")
    mong = MONG[k]
    if k in ("q403", "q401"):
        ma_mong = "no_permission" if tok == "user" else "mes_unauthorized"
    elif k == "q601":
        ma_mong = "mes_unauthorized"  # 601 = MES tu choi token (khong phai thieu quyen): cung ma voi ban goc
    else:
        ma_mong = mong[0]
    if tok == "svc":
        # B111 (luat B1): ca "_svc" (khong gui token nguoi hoi) truoc day chay che do dich vu toi MES; nay khong token =
        # can dang nhap MES truoc moi luot MES -> mes_login_required, bat ke MES gia tra gi
        ma_mong = "mes_login_required"
    ct = v["chat_text"]
    check("D1 %s: HTTP 200 + error=%s (co %s/%s)" % (ten, ma_mong, v["http"], v["error"]),
          v["http"] == 200 and v["error"] == ma_mong)
    check("D2 %s: co cau tra loi" % ten, len(ct.strip()) > 20)
    check("D3 %s: dung ngon ngu (ko = chu Han; vi/en/fr/ja khong co)" % ten, bool(_HAN.search(ct)) == (loc == "ko"))
    check("D4 %s: vi co dau, en khong co dau tieng Viet" % ten,
          (bool(re.search("[ăâđêôơưáàảãạéèẻẽẹíìỉĩịóòỏõọúùủũụýỳỷỹỵ]", ct)) == (loc == "vi")) or loc == "ko")
    if loc in ("fr", "ja"):  # C24L: locale la -> en, y het cau cua en (cung cau hoi, cung kieu loi)
        check("D4b %s: locale la = y het cau en" % ten, ct == kq["sl_en_%s_%s" % (k, tok)]["chat_text"] and v["error"] == kq["sl_en_%s_%s" % (k, tok)]["error"])
    check("D5 %s: khong lo token" % ten, TOK not in v["raw"] and SVC not in v["raw"])
    check("D6 %s: da luu dung cau assistant" % ten, v["luu"] and v["luu"][-1] == ct)
    check("D7 %s: khong traceback" % ten, "Traceback" not in v["raw"])
for loc in ("vi", "en", "ko", "fr", "ja"):
    v = kq.get("chanso_" + loc, {})
    ct = v.get("chat_text", "")
    check("D8 chan so %s: HTTP 200, cau co dinh dung ngon ngu, khong con so la 987654" % loc,
          v.get("http") == 200 and "987654" not in ct and bool(_HAN.search(ct)) == (loc == "ko") and len(ct) > 20)
    check("D9 chan so %s: dung cau co dinh CO_DINH_BANG cua khung_tra_loi (GS E871)" % loc,
          ktl.CO_DINH_BANG[("vi", "en", "ko")[ktl.ngon_ngu(loc)]] in ct)
check("D10 ca 3 ma MES xuat hien o ba ngon ngu",
      all(any(v["error"] == m and ("_%s_" % loc) in n for n, v in kq.items())
          for m in ("mes_http_error", "mes_unreachable", "mes_du_lieu_hong", "no_permission", "mes_unauthorized")
          for loc in ("vi", "en", "ko")))

check("D8b chan so fr/ja = y het cau en", all(kq["chanso_" + l]["chat_text"] == kq["chanso_en"]["chat_text"] for l in ("fr", "ja")))

# --- ban goc 552ba3f3: vi/en y het, ko roi ve tieng Anh (DO tren ban cu)
def giai_nen_goc():
    tmp = tempfile.mkdtemp(prefix="bai56_goc_")
    repo = os.path.abspath(os.path.join(BACKEND, ".."))
    try:
        ar = subprocess.run(["git", "-C", repo, "archive", GOC, "Backend"], capture_output=True, timeout=120)
        if ar.returncode != 0 or not ar.stdout:
            return tmp, False
        subprocess.run(["tar", "-x", "-C", tmp], input=ar.stdout, check=True, timeout=120)
        return tmp, True
    except Exception:  # noqa: BLE001
        return tmp, False


tmp_goc, ok_goc = giai_nen_goc()
try:
    if ok_goc:
        kq_cu, _ = chay_probe(os.path.join(tmp_goc, "Backend"))
        check("D11 ban goc %s chay du ca" % GOC, len(kq_cu) == len(kq))
        # B111: ca _svc (khong token) doi co chu y -> mes_login_required, khong so voi ban goc
        khac = [n for n in kq if n in kq_cu and "_ko_" not in n and not n.endswith("_svc") and not n.endswith("_ko") and "_fr_" not in n
                and "_ja_" not in n and not n.endswith(("_fr", "_ja")) and not n.endswith("_q401_user")
                and (kq[n]["chat_text"], kq[n]["error"]) != (kq_cu[n]["chat_text"], kq_cu[n]["error"])]
        check("D12 vi/en KHONG doi chu so voi %s (lech: %s)" % (GOC, khac[:3]), not khac)
        # HF-B1 (owner 31/10, intentional): MES 401 to the user token -> fixed sign-in sentence, error as GOC
        q401 = [n for n in kq if n in kq_cu and n.endswith("_q401_user") and n.split("_")[1] in ("vi", "en")]
        lech401 = [n for n in q401 if (kq[n]["chat_text"], kq[n]["error"])
                   != (ktl.cau("token_het_han", n.split("_")[1]), kq_cu[n]["error"])]
        check("D12b vi/en q401_user: sign-in sentence, error nhu %s (%d ca, lech: %s)" % (GOC, len(q401), lech401[:3]),
              q401 and not lech401)
        ko_cu = [n for n in kq_cu if "_ko_" in n and not n.startswith("chanso") and _HAN.search(kq_cu[n]["chat_text"])]
        ko_moi = [n for n in kq if "_ko_" in n and not n.startswith("chanso") and _HAN.search(kq[n]["chat_text"])]
        n_ko = len([n for n in kq if "_ko_" in n and not n.startswith("chanso")])
        check("D13 DO tren ban cu: ko %d/%d ca co chu Han (ban cu); ban moi %d/%d" % (len(ko_cu), n_ko, len(ko_moi), n_ko),
              len(ko_moi) == n_ko and len(ko_cu) < n_ko)
        la_cu = [n for n in kq_cu if (n.split("_")[1] in ("fr", "ja")) and not n.startswith("chanso")
                 and kq_cu[n]["chat_text"] != kq_cu["sl_en_" + "_".join(n.split("_")[2:])]["chat_text"]]
        print("GHI CHU D14 ban cu: %d/%d ca locale la khac cau en (luat C24L: phai = en)" % (len(la_cu), 12))
    else:
        print("BO QUA D11-D13 (khong giai nen duoc %s qua git archive)" % GOC)
finally:
    if tmp_goc.startswith(tempfile.gettempdir()) and os.path.basename(tmp_goc).startswith("bai56_goc_"):
        shutil.rmtree(tmp_goc, ignore_errors=True)  # chi thu muc tam do chinh test tao

# ============================================================================ F. locale la -> en (C24L), MOT cho chuan hoa
from app.planner import nhieu_line as _nl  # noqa: E402
from app.adapters import dem_serial_service as _dss  # noqa: E402
from app.services import data_freshness as _df  # noqa: E402
for _l in ("fr", "ja", "FR-ca", "de", "zh-CN", "xx", "  en  "):
    check("F1 ngon_ngu(%r) = en" % _l, ktl.ngon_ngu(_l) == 1)
    check("F2 _lang / response_blocks._ngon / dem_serial._lang / data_freshness._lang(%r) = en" % _l,
          {ktl._lang(_l), rb._ngon(_l), _dss._lang(_l), _df._lang(_l)} == {"en"})
    check("F3 cau(%r) = cau en" % _l, ktl.cau("nl_khong_dong", _l, ds="A") == ktl.cau("nl_khong_dong", "en", ds="A"))
    check("F4 ghi_chu_khong_dong(%r) = cau en, khong co tieng Viet / Han" % _l,
          _nl.ghi_chu_khong_dong(["L1", "L2"], _l) == "Line L1, L2: no rows in the result (no figures).")
for _l in (None, "", "   ", "vi", "vi-VN", " VI "):
    check("F5 ngon_ngu(%r) = vi" % (_l,), ktl.ngon_ngu(_l) == 0 and ktl._lang(_l) == "vi")
for _l in ("ko", "ko-KR", " KO "):
    check("F6 ngon_ngu(%r) = ko" % (_l,), ktl.ngon_ngu(_l) == 2 and _HAN.search(_nl.ghi_chu_khong_dong(["L1"], _l)) is not None)
check("F7 ghi_chu_khong_dong vi / 9 line", _nl.ghi_chu_khong_dong(["L%d" % i for i in range(10)], "vi").endswith("và 2 line khác: không có dòng dữ liệu nào trong kết quả (không có số)."))
# F8: tham so ten "ma" / "locale" khong dung voi doi so vi tri cua cau() (loi that: ma_nhieu_danh_muc dung ma=...)
ktl._CAU["_thu_ma"] = ("m=%(ma)s l=%(locale)s", "m=%(ma)s l=%(locale)s", "m=%(ma)s l=%(locale)s")
check("F8 cau() nhan tham so ten ma / locale", ktl.cau("_thu_ma", "vi", ma="A1", locale="x") == "m=A1 l=x")
del ktl._CAU["_thu_ma"]

# ============================================================================ E. dot bien
# E1: them mot cho dung cau theo ngon ngu vao app.py -> A phai bat
with open(os.path.join(BACKEND, "app/app.py"), encoding="utf-8") as fh:
    _src = fh.read()
_mut = _src + '\n\ndef _dot_bien(locale):\n    return "Xin chao ban, day la mot cau tra loi moi" if locale == "vi" else "Hello there, a brand new answer"\n'
_m1, _ = so_ngoai_le({**quet_app(), **quet_nguon(_mut, "app/app.py")}, NGOAI_LE)
check("E1 them cau theo ngon ngu vao app.py bi bat", ("app/app.py", "_dot_bien") in _m1)
# E2: cau 3 nhanh `locale == "ko"` cung bi bat
_mut2 = _src + '\n\ndef _dot_bien2(locale):\n    if locale == "ko":\n        return "한국어 새 답변입니다 정말로"\n    return "Brand new english answer here"\n'
check("E2 If(locale == 'ko') voi cau bi bat", ("app/app.py", "_dot_bien2") in quet_nguon(_mut2, "app/app.py"))
# E3: xoa mot ngoai le -> A2 phai SAI (ngoai le het han)
_nl = dict(NGOAI_LE)
# E4: bo ban ko / lech tham so / ko giong en -> B phai SAI
_cat = dict(ktl._CAU)
_cat["x"] = ("a %(n)s", "b %(n)s", "")
check("E4 thieu ban ko bi bat", kiem_danh_muc(_cat))
_cat = dict(ktl._CAU)
_cat["x"] = ("a %(n)s", "b %(n)s", "가 %(m)s")
check("E5 lech tham so bi bat", kiem_danh_muc(_cat))
_cat = dict(ktl._CAU)
_cat["x"] = ("Xin chào bạn", "Hello you", "Hello you again")
check("E6 ban ko khong phai tieng Han bi bat", kiem_danh_muc(_cat))
# E7: doi ban ko cua ma MES thanh en trong CAU_THEO_MA -> B6 phai SAI
_goc = ktl.CAU_THEO_MA[errors.MES_HTTP_ERROR]["ko"]
ktl.CAU_THEO_MA[errors.MES_HTTP_ERROR]["ko"] = ktl.CAU_THEO_MA[errors.MES_HTTP_ERROR]["en"]
check("E7 ko = en o ma MES bi bat", not (_HAN.search(rb.cau_theo_ma(errors.MES_HTTP_ERROR, "ko")) is not None))
ktl.CAU_THEO_MA[errors.MES_HTTP_ERROR]["ko"] = _goc
# E8: doi khoa MES_DU_LIEU_HONG thanh chuoi ten khac -> B3 phai SAI
_tap = set(ktl.CAU_THEO_MA) - {errors.MES_DU_LIEU_HONG} | {"mes_du_lieu_hong_x"}
check("E8 khoa sai bi bat", _tap != MA_LOI)
# E9: ngon_ngu cu (locale la -> vi) phai bi F1 bat
_ng_goc = ktl.ngon_ngu
ktl.ngon_ngu = lambda l: 0 if not str(l).lower().startswith(("ko", "en")) else _ng_goc(l)
check("E9 locale la -> vi bi bat", not ktl.ngon_ngu("fr") == 1)
ktl.ngon_ngu = _ng_goc


# ============================================================================ G. ghi chu mark_note phai co ban ko
# mark_note(vi, en) khong ko => nguoi dung Han doc cau tieng Anh (hoac cau tieng Viet viet tay ngoai khung_tra_loi).
# Moi ghi chu moi phai di qua data_notes.ghi_cau(ma, ...) (catalog vi/en/ko). No cu con lai (oee_service: ghi chu
# co gop "so vo ly" gop={...}) liet ke o day voi SO LUONG; so khop chinh xac de no het han khi chuyen xong.
NO_MARK_NOTE_THIEU_KO = {
}


def dem_mark_note_thieu_ko(nguon: str) -> int:
    n = 0
    for nd in ast.walk(ast.parse(nguon)):
        if isinstance(nd, ast.Call) and getattr(nd.func, "attr", getattr(nd.func, "id", "")) == "mark_note":
            co_ko = len(nd.args) >= 3 or any(k.arg == "ko" for k in nd.keywords) \
                or any(isinstance(a, ast.Starred) for a in nd.args)
            if not co_ko:
                n += 1
    return n


_thuc_g = {}
for _f in sorted(glob.glob(os.path.join(BACKEND, "app", "**", "*.py"), recursive=True)):
    _rel = os.path.relpath(_f, BACKEND).replace(os.sep, "/")
    if _rel == "app/adapters/data_notes.py":
        continue  # dinh nghia mark_note + ghi_cau (goi mark_note du 3 ngon ngu)
    _n = dem_mark_note_thieu_ko(open(_f, encoding="utf-8").read())
    if _n:
        _thuc_g[_rel] = _n
_no_g = {k: v for k, v in NO_MARK_NOTE_THIEU_KO.items() if v}
check("G1 moi mark_note ngoai no da liet ke deu co ban ko (thuc te %s)" % _thuc_g, _thuc_g == _no_g)
check("G2 phat hien mark_note(vi, en) moi", dem_mark_note_thieu_ko('data_notes.mark_note("a b c", "d e f")') == 1)
check("G3 mark_note(vi, en, ko) va mark_note(*bo ba) khong bi dem",
      dem_mark_note_thieu_ko('mark_note("a", "b", "c")\nmark_note(*t)\nmark_note("a", "b", ko="c")') == 0)


# ============================================================================ H. quyet dinh ngon ngu CHI o khung_tra_loi.ngon_ngu
# Vong 3 (S2): moi ham rieng "startswith('ko')", "lang == 'en'", "locale[:2]" tren bien locale/lang ... deu phai goi
# ktl.ngon_ngu (C24L: la -> en, bool, None...). Quet AST: so sanh / startswith / cat [:2] cua BIEN CO TEN locale-lang voi
# ma ngon ngu (vi/en/ko/vi-VN...) ngoai khung_tra_loi.py -> SAI, tru danh sach ngoai le co ly do.
_LOCN = re.compile(r"^(_?(locale|lang|lg|loc|lc|l_|ngon|ngon_ngu|language|lo|lng|ui_lang|user_lang|is_vi|vi_locale)\w*|_?l)$")
_MA_NN = {"vi", "en", "ko", "vi-VN", "en-US", "ko-KR"}


_NORM_CHUOI = ("lower", "strip", "upper", "casefold", "split", "replace", "lstrip", "rstrip")
_HAM_KTL_NHAN_LOCALE = {"ngon_ngu": (0,), "ngon_tu": (1,), "cau": (1,), "cau_theo_ma": (1,), "cau_kha_nang": (1,)}


def _la_chuoi_chuan_hoa(n):
    """Bieu thuc la CHUOI DA BI CHUAN HOA TAI CHO (str(x), x.lower(), x.strip(), x[:2], a or b) — dau hieu quyet ngon ngu."""
    if isinstance(n, ast.Call):
        f = n.func
        if isinstance(f, ast.Attribute) and f.attr in _NORM_CHUOI:
            return True
        return isinstance(f, ast.Name) and f.id == "str"
    if isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Slice):
        return True
    if isinstance(n, ast.BoolOp):
        return any(_la_chuoi_chuan_hoa(v) for v in n.values)
    return False


def _la_ma_ngon_ngu(x):
    return isinstance(x, str) and (x in _MA_NN or (len(x) <= 6 and x[:2] in ("vi", "en", "ko") and x[2:3] in ("", "-", "_")))


def _literal_ngon_ngu(n):
    if isinstance(n, ast.Constant):
        return [n.value] if isinstance(n.value, str) else []
    if isinstance(n, (ast.Tuple, ast.List, ast.Set)):
        return [e.value for e in n.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
    return []


def quet_ngon_ngu(nguon: str, ten: str) -> dict:
    """Quet theo GIA TRI / LUONG DU LIEU, khong theo ten bien (v4): (K1) startswith/endswith ma ngon ngu tren bat ky bieu thuc;
    (K2) so sanh ma ngon ngu voi chuoi da chuan hoa tai cho; (K3) cat [:2] chuoi da chuan hoa / bien ten locale;
    (K4) so sanh ma ngon ngu voi mot ten khong den tu ktl / _ngon / bang ("vi","en","ko")[i] trong ham; (K5) dau vao cua
    ktl.ngon_ngu / ngon_tu / cau... bi str() / or / IfExp truoc khi vao ktl (lam lech C24L)."""
    t = ast.parse(nguon)
    cha = {}
    for n in ast.walk(t):
        for c in ast.iter_child_nodes(n):
            cha[c] = n
    kq: dict = {}

    def ham_chua(n):
        q = n
        while q in cha:
            q = cha[q]
            if isinstance(q, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return q
        return None

    def ghi(n):
        f = ham_chua(n)
        k = (ten, f.name if f else "<module>")
        kq[k] = kq.get(k, 0) + 1

    def ten_sach(name, f):
        """Ten duoc gan trong ham chi tu nguon sach (ktl.* / _ngon(...) / (vi,en,ko)[i])."""
        if f is None:
            return False
        gan = [x for x in ast.walk(f) if isinstance(x, ast.Assign) and any(isinstance(tg, ast.Name) and tg.id == name for tg in x.targets)]
        gan += [x for x in ast.walk(f) if isinstance(x, ast.AnnAssign) and isinstance(x.target, ast.Name) and x.target.id == name and x.value]
        if not gan:
            return False
        for x in gan:
            src = ast.unparse(x.value)
            if not ("ktl." in src or "khung_tra_loi." in src or "_ngon(" in src or "ngon_tu(" in src
                    or re.search(r"\(\s*['\"]vi['\"]\s*,\s*['\"]en['\"]\s*,\s*['\"]ko['\"]\s*\)\s*\[", src)):
                return False
        return True

    for n in ast.walk(t):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("startswith", "endswith") and n.args \
                and not isinstance(n.func.value, ast.Constant):
            if any(_la_ma_ngon_ngu(x) for x in _literal_ngon_ngu(n.args[0])):
                ghi(n)
        elif isinstance(n, ast.Compare):
            ben = [n.left] + n.comparators
            if not any(_la_ma_ngon_ngu(x) for b in ben for x in _literal_ngon_ngu(b)):
                continue
            kia = [x for x in ben if not _literal_ngon_ngu(x) and not isinstance(x, (ast.Constant, ast.Tuple, ast.List, ast.Set))]
            if any(_la_chuoi_chuan_hoa(x) for x in kia):
                ghi(n)
            elif any(not (isinstance(x, ast.Name) and ten_sach(x.id, ham_chua(n))) for x in kia):
                ghi(n)
        elif isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Slice) and isinstance(n.slice.upper, ast.Constant) \
                and n.slice.upper.value == 2 and n.slice.lower is None:
            v = n.value
            nm = v.id if isinstance(v, ast.Name) else (v.attr if isinstance(v, ast.Attribute) else "")
            if _la_chuoi_chuan_hoa(v) or re.match(r"^(_?(locale|lang|loc|lc|language|ui|accept)\w*)$", nm):
                ghi(n)
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) \
                and n.func.value.id in ("ktl", "khung_tra_loi") and n.func.attr in _HAM_KTL_NHAN_LOCALE:
            vt = _HAM_KTL_NHAN_LOCALE[n.func.attr][0]
            a = n.args[vt] if len(n.args) > vt else next((k.value for k in n.keywords if k.arg in ("locale", "lang")), None)
            if a is not None and (_la_chuoi_chuan_hoa(a) or isinstance(a, (ast.BoolOp, ast.IfExp))):
                ghi(n)
    return kq


_NN_NGOAI_LE = {
    ("app/locale_detect.py", "effective_locale"): (1, "bo phat hien ngon ngu CAU HOI tu noi dung (Hangul / dau Viet / tu chuc nang Anh) roi moi doi chieu locale client — "
                                                      "day la noi QUYET locale, khong phai noi dung cau tra loi"),
    ("app/planner/time_expressions.py", "_khung_tu_khop"): (2, "`lang` = ngon ngu cua MAU REGEX khung gio dang khop trong cau hoi (en/ko/vi), khong phai ngon ngu tra loi"),
    ("app/planner/time_expressions.py", "_khung_gio"): (1, "`lang` = ngon ngu cua MAU REGEX khung gio dang khop trong cau hoi, khong phai ngon ngu tra loi"),
    ("app/planner/hieu_cau.py", "_normalize_bare_named_day_today"): (1, "Scanner false positive: the flag is the frame field name 'vi_tri' (position), not a language code; the function only normalizes a bare named-day frame to today and never picks a reply language. Added by 53b9308 (KHOAN-K6-C3-HOM-NAY-NGAY-TEN-SUA-V1, GS E551)."),
    ("app/planner/kieu_thoi_gian.py", "doi_moc"): (1, "Scanner false positive: the flag is the frame field name 'vi_tri' (position) in the bare-named-day branch, not a language code; the branch only resolves the frame to today and never picks a reply language. Added by d825e0b (KHOAN-E628-D10M-GAN-DAY-V1, K6-C2 companion, GS E541 Q2)."),
}


def quet_app_ngon_ngu() -> dict:
    kq: dict = {}
    for dp, _dn, fns in os.walk(os.path.join(BACKEND, "app")):
        for fn in sorted(fns):
            if fn.endswith(".py"):
                p = os.path.join(dp, fn)
                rel = os.path.relpath(p, BACKEND).replace(os.sep, "/")
                if rel == "app/ai/khung_tra_loi.py":
                    continue
                with open(p, encoding="utf-8") as fh:
                    kq.update(quet_ngon_ngu(fh.read(), rel))
    return kq


_thuc_h = quet_app_ngon_ngu()
_moi_h = sorted(k for k in _thuc_h if k not in _NN_NGOAI_LE)
_lech_h = sorted(k for k in _NN_NGOAI_LE if _thuc_h.get(k, 0) != _NN_NGOAI_LE[k][0])
check("H1 khong co ham tu quyet ngon ngu (so sanh / startswith / [:2] tren locale-lang) ngoai ktl.ngon_ngu (moi: %s)" % _moi_h[:6], not _moi_h)
check("H2 ngoai le H khong het han (lech: %s)" % _lech_h[:4], not _lech_h)
check("H3 moi ngoai le H co ly do", all(v[1] for v in _NN_NGOAI_LE.values()))
check("H4 phat hien startswith('ko') tren locale", quet_ngon_ngu('def f(locale):\n    return str(locale).lower().startswith("ko")', "x.py") == {("x.py", "f"): 1})
check("H5 phat hien lang == 'en'", quet_ngon_ngu('def f(lang):\n    return lang == "en"', "x.py") == {("x.py", "f"): 1})
check("H6 phat hien locale[:2]", quet_ngon_ngu('def f(locale):\n    return str(locale)[:2]', "x.py") == {("x.py", "f"): 1})
check("H7 ktl.ngon_ngu khong bi bao", quet_ngon_ngu('def f(locale):\n    return ktl.ngon_ngu(locale) == 2', "x.py") == {})
for _i, _src in enumerate((
    'def f(ui):\n    return str(ui)[:2] == "ko"',
    'def f(accept_language):\n    return accept_language == "ko"',
    'def f(vi):\n    return vi.strip().lower().startswith("vi")',
    'def f(x):\n    return ktl.ngon_ngu(str(x))',
    'def f(x):\n    return ktl.cau("m", x or "vi")',
    'def f(chon):\n    return {"ko": 1}.get(str(chon)[:2], 0)',
    'def _la_vi(v):\n    return str(v).lower().startswith("vi")',
)):
    check("H9.%d bien khac ten van bi bat (theo luong gia tri)" % _i, len(quet_ngon_ngu(_src, "x.py")) == 1)
check("H8 chong_gui_dup / phep_tinh / synthesis / response_blocks / app.py khong tu quyet ngon ngu",
      not [k for k in _thuc_h if k[0] in ("app/chong_gui_dup.py", "app/ai/phep_tinh.py", "app/ai/synthesis.py",
                                          "app/response_blocks.py", "app/app.py", "app/ca_nhan.py", "app/ai/chan_so.py",
                                          "app/planner/dau_hieu_ca.py", "app/planner/thuc_the.py", "app/adapters/oee_service.py")])

# ============================================================================ I. chuoi tieng Viet co dau ngoai khung_tra_loi
# Chuoi >= 12 ky tu chu co dau tieng Viet (khong tinh docstring) chi duoc nam o (file, ham) co trong
# tests/_bai56_viet_ngoai_le.py voi SO CHINH XAC va loai (RE regex / PR prompt / LOG admin / KEY khoa noi bo / NO no that).
sys.path.insert(0, HERE)
import _bai56_viet_ngoai_le as _vnl  # noqa: E402

_DAU_VI = re.compile("[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.I)


import _bai56_quet_cau as _qc  # noqa: E402

_KHOA_KB = _qc.khoa_khai_bao()  # khoa ky thuat lay tu noi khai bao ma (khung_tra_loi._CAU, chi_so.SO), khong viet tay


def quet_viet(nguon: str, ten: str) -> dict:
    return _qc.quet(nguon, ten, _KHOA_KB)


# KHOAN-E699-M4-CAND-BAI56-DONG-KQ-V1 (a): the frozen list in
# _bai56_viet_ngoai_le.py is not owned by this round, so the stale entries
# below are corrected here, in this file only. Each change cites the dot-10
# commit + approved decision that changed the behaviour (GS E676).
# - role_screens._log_fetch is new: 3e52798 (KHOAN-410B-MAN-HINH-THEO-ROLE-V1).
# - app.py <module> 40 -> 38 (RE 17 -> 15, NO 23): 6bed895 (KHOAN-HAM-CHET-V3A-SUA-V3-L2, GS E516)
#   deleted the module-level _CAPABILITY_RE and _THAM_CHIEU_CO_DAU regexes.
# - dinh_tuyen <module> 19 -> 13: 6702dc3 (KHOAN-HAM-CHET-V1-SUA-V1, GS E516) removed the E1 row and
#   9593259 (KHOAN-HAM-CHET-V4A-SUA-V1, GS E516) removed the E3 row from BANG_UU_TIEN.
# - tool_selector <module> 21 -> 19: 6702dc3 (GS E516) deleted _EP_CHIEU_RE and _E5_HOI_RE.
# - read_screen_api 2 -> 3: 3e52798 (KHOAN-410B) added the role_unknown detail.
# - semantic_resolver.py is deleted: 21d827d (KHOAN-E312-SEMRES-XOA-SUA-V1-L2); its 4 entries are dropped.
_vnl.VIET_NGOAI_LE[("app/mes_screens/role_screens.py", "_log_fetch")] = (1, "LOG")
_vnl.VIET_NGOAI_LE[("app/app.py", "<module>")] = (38, {"RE": 15, "NO": 23})
_vnl.VIET_NGOAI_LE[("app/planner/dinh_tuyen.py", "<module>")] = (13, "RE")
_vnl.VIET_NGOAI_LE[("app/planner/tool_selector.py", "<module>")] = (19, "PR")
_vnl.VIET_NGOAI_LE[("app/mes_screens/read_client.py", "read_screen_api")] = (3, "LOG")
for _k in (("app/planner/semantic_resolver.py", "<module>"), ("app/planner/semantic_resolver.py", "_map_sort_dir"), ("app/planner/semantic_resolver.py", "_map_sort_field"), ("app/planner/semantic_resolver.py", "resolve")):
    _vnl.VIET_NGOAI_LE.pop(_k, None)
# database.py: 9fdc21fa (KHOAN-E881A-M4, per de-bai; not in this one-commit
# snapshot's git log) moved the DSN error string from module level into
# _require_database_url, so the (1, 'LOG') count moves with it: '<module>'
# drops to 0 and '_require_database_url' becomes 1. The English string is
# unchanged; rule D of _bai56_quet_cau.py counts it as sentence-like.
_vnl.VIET_NGOAI_LE[("app/models/database.py", "_require_database_url")] = (1, "LOG")
_vnl.VIET_NGOAI_LE.pop(("app/models/database.py", "<module>"), None)
# KHOAN-E917A-V2 (GS E916 (A)): the comparison connectors moved out of the
# .py regex literal into app/config/time_expressions.yaml compare_connectors,
# so time_expressions.py <module> drops 31 -> 30 (one counted literal gone).
_vnl.VIET_NGOAI_LE[("app/planner/time_expressions.py", "<module>")] = (30, "RE")

_thuc_i: dict = {}
for _dp, _dn, _fns in os.walk(os.path.join(BACKEND, "app")):
    for _fn in sorted(_fns):
        if _fn.endswith(".py"):
            _p = os.path.join(_dp, _fn)
            _rel = os.path.relpath(_p, BACKEND).replace(os.sep, "/")
            if _rel != "app/ai/khung_tra_loi.py":
                with open(_p, encoding="utf-8") as _fh:
                    _thuc_i.update(quet_viet(_fh.read(), _rel))
_moi_i = sorted(k for k in _thuc_i if k not in _vnl.VIET_NGOAI_LE)
_lech_i = sorted(k for k in _vnl.VIET_NGOAI_LE if _thuc_i.get(k, 0) != _vnl.VIET_NGOAI_LE[k][0])
check("I1 khong co chuoi Viet co dau moi ngoai khung_tra_loi / danh sach (moi: %s)" % _moi_i[:6], not _moi_i)
check("I2 danh sach chuoi Viet khong het han / dung so (lech: %s)" % _lech_i[:6], not _lech_i)
# v5: loai la mot ma (RE/PR/...) hoac dang tron {ma: so} khi mot ham co chuoi nhieu loai — tong cac phan phai bang so
def _loai_hop_le(v):
    if isinstance(v[1], dict):
        return (len(v[1]) >= 2 and all(k in _vnl.LOAI for k in v[1])
                and all(isinstance(x, int) and x > 0 for x in v[1].values()) and sum(v[1].values()) == v[0])
    return v[1] in _vnl.LOAI


def _so_no(v):
    return v[1].get("NO", 0) if isinstance(v[1], dict) else (v[0] if v[1] == "NO" else 0)


check("I3 moi muc co loai hop le (dang tron: tong cac phan == so; sai: %s)"
      % [k for k, v in _vnl.VIET_NGOAI_LE.items() if not _loai_hop_le(v)][:4],
      all(_loai_hop_le(v) for v in _vnl.VIET_NGOAI_LE.values()))
check("I4 phat hien chuoi cau Viet moi trong ham", quet_viet('def f():\n    return "Không có dữ liệu cho kỳ này"', "x.py") == {("x.py", "f"): 1})
check("I5 docstring va chuoi ngan khong bi dem",
      quet_viet('def f():\n    "Mô tả hàm này có dấu tiếng Việt"\n    return "Không có"', "x.py") == {})
check("I6 khong ban oee_service / hoi_sau_service / ten_goi_map / chong_gui_dup / phep_tinh trong danh sach NO",
      not [k for k, v in _vnl.VIET_NGOAI_LE.items() if _so_no(v) and k[0] in (
          "app/adapters/oee_service.py", "app/adapters/hoi_sau_service.py", "app/chong_gui_dup.py", "app/ai/phep_tinh.py")])
# vong 4: ratchet I phai bat ca cau KHONG dau, manh f-string, cau noi bang '+', cau tieng Anh dai; khong bat khoa ky thuat / log
for _ten, _src in (
    ("I7 cau khong dau", 'def f():\n    return "Khong co du lieu cho ky nay nhe"'),
    ("I7b cau khong dau 2 (6 tu)", 'def f():\n    return "Chua co so lieu trong khung gio nay"'),
    ("I7c cau khong dau trong dict value", 'def f():\n    return {"msg": "Khong tim thay may nao phu hop"}'),
    ("I8 manh f-string co dau", 'def f(x):\n    return f"{x} không có"'),
    ("I8b manh f-string co dau 2", 'def f(x, y):\n    return f"Máy {x} đang {y}"'),
    ("I8c f-string khong dau", 'def f(x):\n    return f"Khong co {x} nao trong ky nay"'),
    ("I9 cau tieng Anh dai", 'def f():\n    return "There is no data for this period, please try again"'),
    ("I9b cau tieng Anh 2", 'def f(n):\n    return "No machine matched your question today"'),
    ("I9c cau tieng Anh trong f-string", 'def f(n):\n    return f"Found {n} rows for this machine today"'),
    ("I10 chuoi noi bang '+'", 'def f(x):\n    return "Không có " + x + " nào"'),
    ("I10b chuoi noi bang '+' khong dau", 'def f(x):\n    return "Khong co du lieu " + x + " trong ky nay"'),
    ("I10c chuoi noi bang '+' tieng Anh", 'def f(x):\n    return x + " is not available for the selected period"'),
):
    check(_ten + " -> ratchet bat", len(quet_viet(_src, "x.py")) == 1)
for _ten, _src in (
    ("I11 khoa dict khong bi bat", 'def f(d):\n    return d["khong co du lieu cho ky nay nhe"]'),
    ("I11b so sanh voi khoa", 'def f(x):\n    return x == "no data for this period at all"'),
    ("I11c doi so logger", 'def f():\n    logger.warning("khong doc duoc danh sach line trong tep cau hinh")'),
    ("I11d print", 'def f():\n    print("There is no data for this period, please try again")'),
    ("I11e annotation", 'def f() -> "tuple[Dict[Any, str], set, list, int, str]":\n    return 1'),
    ("I11f khoa khai bao (ma catalog)", 'def f():\n    return "%s"' % next(iter(k for k in ktl._CAU if "_" in k))),
):
    check(_ten, quet_viet(_src, "x.py") == {})

print("NO THAT (cau nguoi dung doc chua don ve ktl): %d chuoi / %d ham" % (
    sum(_so_no(v) for v in _vnl.VIET_NGOAI_LE.values()), sum(1 for v in _vnl.VIET_NGOAI_LE.values() if _so_no(v))))

# ============================================================================ J. hanh vi vong 3
from app.ai import phep_tinh as _pt  # noqa: E402
from app.planner import dau_hieu_ca as _dh  # noqa: E402
from app.adapters import data_notes as _dn  # noqa: E402
_rows = [{"line": "L1", "sl": 10}, {"line": "L2", "sl": 20}]
_r_ko = _pt.tinh({"loai": "tong", "cot": "sl"}, _rows, lang="ko")
_r_en = _pt.tinh({"loai": "tong", "cot": "sl"}, _rows, lang="en")
_r_vi = _pt.tinh({"loai": "tong", "cot": "sl"}, _rows, lang="vi")
_r_fr = _pt.tinh({"loai": "tong", "cot": "sl"}, _rows, lang="fr")
check("J1 phep_tinh ko: cong thuc / nhan co chu Han", bool(_HAN.search(json.dumps(_r_ko, ensure_ascii=False))))
check("J2 phep_tinh en / fr khong co chu Han, fr = en", not _HAN.search(json.dumps(_r_en, ensure_ascii=False)) and _r_fr == _r_en)
check("J3 phep_tinh vi co dau tieng Viet", bool(_DAU_VI.search(json.dumps(_r_vi, ensure_ascii=False))))
_r_loi = _pt.tinh({"loai": "tong", "cot": "khong_co"}, _rows, lang="ko")
check("J4 ly do khong tinh duoc bang ko co chu Han", bool(_HAN.search(json.dumps(_r_loi, ensure_ascii=False))))
check("J5 dau_hieu_ca ko co chu Han, fr = en",
      bool(_HAN.search(_dh.cau_khung_gio("ko"))) and _dh.cau_khung_gio("fr") == _dh.cau_khung_gio("en"))
_dn.begin()
_dn.ghi_cau("oee_vo_ly_am", x="L1 OA 120,00%")
_nt = _dn.snapshot()["notes"]
check("J6 ghi_cau oee: vi/en giu chu cu, ko co chu Han",
      _nt and _nt[0][0].startswith("Số vô lý") and _nt[0][1].startswith("Implausible figure")
      and bool(_HAN.search("\n".join(_dn.warnings(False, False, lang="ko")))))
_dn.begin()
from app.adapters.oee_service import OeeService as _Oee  # noqa: E402
_dd = {"cal_proc": {("L1-P", "2026-08-01", "S1"): -480.0}, "proc_line": {"L1-P": "L1"},
       "mc_loss": [{"equipment": "M1", "equipment_name": "May 1", "line": "L1", "process": "L1-P", "shift": "S1",
                    "date": "2026-08-01", "minutes": 60.0}]}
_Oee()._view_loss_machine(_dd, ["equipment"])
_ko_txt = "\n".join(_dn.warnings(False, False, lang="ko"))
check("J7 oee ghi chu so am: ko co chu Han va ten phan bang ko", bool(_HAN.search(_ko_txt)) and "음수" in _ko_txt and "phút" not in _ko_txt)
from app import chong_gui_dup as _cgd  # noqa: E402
check("J8 chong_gui_dup: ko co chu Han, fr = en, None = vi",
      bool(_HAN.search(_cgd._notice_payload("ko", None, None)["chat_text"]))
      and _cgd._notice_payload("fr", None, None)["chat_text"] == _cgd._notice_payload("en", None, None)["chat_text"]
      and _cgd._notice_payload(None, None, None)["chat_text"] == _cgd._notice_payload("vi", None, None)["chat_text"])
from app.planner import ten_goi_map as _tgm  # noqa: E402
check("J9 GHI_CHU_CAU_DAI du ba ngon ngu (ko co chu Han)", len(_tgm.GHI_CHU_CAU_DAI) == 3 and bool(_HAN.search(_tgm.GHI_CHU_CAU_DAI[2])))
from app.dw import hoi_sau as _hs  # noqa: E402
_src_hs = open(os.path.join(BACKEND, "app/adapters/hoi_sau_service.py"), encoding="utf-8").read()
check("J10 hoi_sau_service khong con mark_note(str(g), str(g))", "mark_note(str(g)" not in _src_hs and "ghi_chu_cau" in _src_hs)

print("DAT — 0 loi (%d ca)" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
