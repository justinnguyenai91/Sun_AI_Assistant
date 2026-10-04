# -*- coding: utf-8 -*-
"""B56b — Job ra soat hang ngay: loc cau tra loi "co van de" cua Sun bang LUAT, roi LLM chan doan toi da 30 cau/ngay.

  python -m app.ra_soat                       # 24h toi (luc chay - 30 phut), LLM chan doan toi da 30 cau
  python -m app.ra_soat --khong-llm           # chi luat, 0 luot Groq
  python -m app.ra_soat --tu 2026-10-02T17:00 --den 2026-10-03T17:00 --toi-da 10
  python -m app.ra_soat --out-dir <thu muc> --env-docker <.env.docker> --db-port 15432

Chay NGOAI container nhu job dem: doc sun_postgres qua 127.0.0.1:<--db-port> trong giao dich READ ONLY — DATABASE_URL
doc tu .env.docker (job_dem.read_env_file), doi host/port, KHONG bao gio in ra. Groq qua app.ai.groq_keys.chat_sync.

Cua so [--tu, --den) gio UTC (mac dinh den = luc chay - 30 phut, tu = den - 24h: cau trong 30 phut cuoi de lan chay
sau xet, khi da biet co cau ke hay chua). Cau eval (userId EVAL_USERS) bi loai, dem vao loai_eval. request_log la goc
(moi (request_id, user_id) lay dong moi nhat), noi cau tra loi (messages role assistant cua cuoc tro chuyen cung
user) va phieu (message_feedback) theo request_id + user_id (DB chua co bang message_feedback — ban dang chay chua
co B56a — thi van chay, 👎 = 0, ghi CANH BAO trong json / md). Nhom luat (mot cau co the dinh nhieu nhom), THU TU =
thu tu chan doan:
  down            phieu 👎 (vote = 'down')
  loi             status_code >= 500
  hoi_lai_cung_y  cau ke cung phien trong <= 3 phut, giong >= 0,6 (difflib sau NFC + thuong + bo dau cau), cau truoc
                  khong phai clarify -> nguoi dung phai hoi lai vi cau tra loi khong dung y
  cham            latency_ms > 15000
  rong            answer_kind = 'empty' (tru ban tu choi co dinh cua du lieu cu — do la ngoai_pham_vi)
  clarify_bo      Sun hoi lai (clarify) ma cung phien khong co cau ke trong 30 phut -> nguoi dung bo di
  ngoai_pham_vi   answer_kind 'abstain', hoac chat / du lieu cu ma noi dung la cau tu choi (response_blocks)
LLM chi chon MA nguyen nhan trong danh sach co dinh (ma la -> khong_ro) + giai thich <= 200 ky tu, khong tra so (chu so
bi thay) va khong quyet pham vi (pham_vi = null, B56c lam). 429 -> dung som; Groq hong tung cau -> ghi loi cau do, ket
qua "HONG một phần".

Du lieu ca nhan: user_id / user_name / session_id KHONG BAO GIO ra khoi ham doc — thay bang "phiên #n"; email / so dien
thoai / ten nguoi dung trong cau hoi, cau tra loi, ly do bi che TRUOC khi gui Groq va truoc khi ghi file.

Ra: <out-dir>/<ngay VN cua --den>.json + .md (tmp + os.replace). Khoa O_EXCL `ra_soat.lock` trong out-dir: lan chay khac
dang giu -> ma 3. Ma thoat: 0 DAT, 1 HONG (doc DB loi), 2 cau hinh sai / thu muc ra khong ghi duoc, 3 dang co lan
chay khac, 6 HONG mot phan.
Thu muc ra_soat/ nam DUOI log-dir cua job dem: don_dep chi fullmatch ten o cap dau log-dir nen khong dong toi.
"""
import argparse
import datetime as dt
import difflib
import json
import os
import re
import sys
import unicodedata
from urllib.parse import urlsplit, urlunsplit

from app import response_blocks as rb
from app.dw import gio_vn
from app.dw import job_dem

# Duong dan tuyet doi nhu job_dem.DEFAULT_MES_ENV: job chay tu worktree khac (sun_job) van ghi / doc dung cho
DEFAULT_OUT_DIR = "/home/sun_agent/sun/_data/job_dem/ra_soat"
DEFAULT_ENV = job_dem.DEFAULT_MES_ENV
DEFAULT_GROQ_KEYS = "/home/sun_agent/sun/Backend/app/config/groq_keys.txt"
DEFAULT_DB_PORT = 15432
LOCK_NAME = "ra_soat.lock"

TOI_DA = 30
CHAM_MS = 15000
CLARIFY_CHO = dt.timedelta(minutes=30)
HOI_LAI_TRONG = dt.timedelta(minutes=3)
GIONG = 0.6
CUA_SO = dt.timedelta(hours=24)
# userId co dinh tests/eval/run_eval.py gui len (B56e): luu luong eval khong phai nguoi dung that
EVAL_USERS = frozenset(("eval@dongjin.vn",))

# Thu tu = thu tu uu tien chan doan (chu san pham / planner B56b)
NHOM = ("down", "loi", "hoi_lai_cung_y", "cham", "rong", "clarify_bo", "ngoai_pham_vi")
NHAN = {"down": "👎 bị chê", "loi": "Lỗi (5xx)", "hoi_lai_cung_y": "Hỏi lại cùng ý", "cham": "Chậm (> 15 s)",
        "rong": "Rỗng", "clarify_bo": "Hỏi lại bị bỏ", "ngoai_pham_vi": "Ngoài phạm vi"}
MA_NGUYEN_NHAN = ("tu_dong_nghia", "y_dinh_sai", "hoi_lai_chua_ro", "thong_diep_kho_hieu", "loi_ma", "cham",
                  "hien_thi", "thieu_du_lieu", "luat_nghiep_vu", "ngoai_pham_vi", "khac")
KHONG_RO = "khong_ro"
GIAI_THICH_MAX = 200

EXIT_OK, EXIT_HONG, EXIT_CONFIG, EXIT_KHOA = 0, 1, 2, 3
EXIT_MOT_PHAN = job_dem.EXIT_MOT_PHAN
DAT, MOT_PHAN = "DAT", "HONG một phần"

# Do dai dua vao prompt / file: du de hieu cau, khong day file bang bang so lieu dai
CAU_HOI_MAX = 500
TRA_LOI_PROMPT_MAX = 1500
TRA_LOI_FILE_MAX = 800
LY_DO_MAX = 500  # = history._LY_DO_MAX


# ----------------------------------------------------------------------------- che du lieu ca nhan
# Lap co tran ({1,64} / {1,63}) va lookbehind: chuoi dai khong dau cach truoc '@' khong lam regex chay bac 2 (tester
# B56b: 16k ky tu mat 1,4 s). %40 = '@' ma hoa trong URL (?mail=abc%40gmail.com).
EMAIL_RX = re.compile(r"(?<![\w.+-])[\w.+-]{1,64}(?:@|%40)[\w-]{1,63}(?:\.[\w-]{1,63}){1,8}")
# Ten dang nhap / mat khau trong URL https://user:pw@host — che ca hai, giu host (khong phai du lieu ca nhan)
URL_USER_RX = re.compile(r"(?<=://)[^\s/?#@]{1,256}@")
# So dien thoai VN: 0 / +84 / 84 + 8-10 chu so, cho phep cach / cham / gach giua nhom. [0-9] chu khong \d (chu so
# Unicode — da NFKC truoc nen chu so toan goc thanh ASCII). Thua con hon sot: ma lenh bat dau bang 0 dai 9-11 so cung
# bi che — chap nhan.
PHONE_RX = re.compile(r"(?<![\w])(?:\+?84|0)(?:[ .\-]?[0-9]){8,10}(?![\w])")
# Dang co ngoac: (+84) 912345678, +84 (0) 912 345 678, (0912) 345 678 — bat ung vien bat dau bang '+' / '(' roi kiem
# chu so trong do (_sdt_ngoac); ung vien khong ra so dien thoai thi giu nguyen
PHONE_NGOAC_RX = re.compile(r"(?<![\w])[+(][0-9 .\-()+]{7,24}[0-9](?![\w])")


def _sdt_ngoac(m) -> str:
    d = re.sub(r"[^0-9]", "", m.group(0))
    la_sdt = (d.startswith("84") and 10 <= len(d) <= 12) or (d.startswith("0") and 9 <= len(d) <= 11)
    return "[sđt]" if la_sdt else m.group(0)


def _mau_ten(s: str):
    """Regex cho mot ten / ma nguoi dung: NFKC, khoang trang bat ky (hai dau cach, xuong dong) van khop."""
    parts = unicodedata.normalize("NFKC", s).split()
    joined = " ".join(parts)
    if len(joined) < 4 or joined.isdigit():
        return None
    return re.compile(r"\s+".join(re.escape(p) for p in parts), re.IGNORECASE)


def che(text, ten=()) -> str:
    """Che email (ca %40), ten dang nhap trong URL, so dien thoai, va cac chuoi ten / ma nguoi dung `ten` (khong phan
    biet hoa thuong, NFC / NFD, khoang trang). Ten ngan hon 4 ky tu hoac toan chu so bo qua: che chung lam nat cau hoi
    (so lieu, ma line) ma khong lo ai. Van ban duoc NFKC truoc khi do: ten NFD va chu so toan goc khong lot.
    Nguoi goi nen cat chuoi truoc (_che_cat): regex chay tren do dai dau vao."""
    t = unicodedata.normalize("NFKC", str(text or ""))
    for s in sorted({str(x).strip() for x in ten if x}, key=len, reverse=True):
        rx = _mau_ten(s)
        if rx is not None:
            t = rx.sub("[người dùng]", t)
    t = URL_USER_RX.sub("[đăng nhập]@", t)
    t = EMAIL_RX.sub("[email]", t)
    t = PHONE_RX.sub("[sđt]", t)
    return PHONE_NGOAC_RX.sub(_sdt_ngoac, t)


def _cat(text: str, n: int) -> str:
    return text if len(text) <= n else text[:n - 1] + "…"


def _che_cat(text, n: int, ten=()) -> str:
    """Cat TRUOC khi che (che chay tren chuoi ngan), du 100 ky tu de email / sdt nam vat qua moc n van che tron roi
    moi cat lan cuoi — khong de lai mau "abc@dong" do cat ngang."""
    return _cat(che(str(text or "")[:n + 100], ten), n)


# ----------------------------------------------------------------------------- luat (ham thuan)
def chuan_hoa(s) -> str:
    """NFC + thuong + bo dau cau (giu chu co dau tieng Viet: \\w Unicode), gop khoang trang."""
    s = unicodedata.normalize("NFC", str(s or "")).lower()
    return " ".join(re.sub(r"[^\w\s]", " ", s).split())


def giong(a, b) -> float:
    a, b = chuan_hoa(a), chuan_hoa(b)
    if not a or not b:
        return 0.0  # hai cau rong ratio = 1.0 -> khong duoc coi la hoi lai
    return difflib.SequenceMatcher(None, a, b).ratio()


def _int(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def luat_don(r: dict) -> set:
    """Nhom luat chi can mot dong."""
    g = set()
    kind = str(r.get("answer_kind") or "")
    ans = r.get("tra_loi")
    if r.get("vote") == "down":
        g.add("down")
    sc = _int(r.get("status_code"))
    if sc is not None and sc >= 500:
        g.add("loi")
    lat = _int(r.get("latency_ms"))
    if lat is not None and lat > CHAM_MS:
        g.add("cham")
    # Du lieu cu: nhanh tu choi ghi answer_kind 'empty' -> nhan lai qua cau duoi co dinh, KHONG dem la rong
    co_dinh = kind == "empty" and rb.tu_choi_co_dinh(ans)
    if kind == "empty" and not co_dinh:
        g.add("rong")
    if kind == "abstain" or co_dinh or (kind == "chat" and rb.noi_dung_ngoai_pham_vi(ans)):
        g.add("ngoai_pham_vi")
    return g


def _phien_key(r: dict):
    return (r.get("user_id"), r.get("session_id"))


def luat_ngu_canh(rows: list, het_han: dt.datetime) -> dict:
    """{chi so dong: nhom} cho hai luat can cau KE cung phien. `rows` da xep theo (created_at, id); `het_han` = moc du
    lieu da co (min(luc chay, den + 30 phut)): clarify chua du 30 phut toi moc nay thi chua the noi la bi bo."""
    out = {}
    phien = {}
    for i, r in enumerate(rows):
        if r.get("session_id"):
            # Khong co session_id: khong biet cau nao noi tiep cau nao -> khong xet hai luat nay
            phien.setdefault(_phien_key(r), []).append(i)
    for idx in phien.values():
        for k, i in enumerate(idx):
            a = rows[i]
            b = rows[idx[k + 1]] if k + 1 < len(idx) else None
            gap = (b["created_at"] - a["created_at"]) if b is not None else None
            if str(a.get("answer_kind") or "") == "clarify":
                if (gap is None or gap > CLARIFY_CHO) and a["created_at"] + CLARIFY_CHO <= het_han:
                    out.setdefault(i, set()).add("clarify_bo")
                continue
            if gap is not None and gap <= HOI_LAI_TRONG and giong(a.get("question"), b.get("question")) >= GIONG:
                out.setdefault(i, set()).add("hoi_lai_cung_y")
    return out


def phan_loai(rows: list, tu: dt.datetime, den: dt.datetime, het_han: dt.datetime):
    """([(dong, [nhom theo thu tu NHOM], cau ke)], dem moi nhom ke ca 0, tong cau trong cua so). Chi dong trong
    [tu, den) duoc dem; dong sau `den` (doc them de nhin cau ke) chi lam ngu canh."""
    ctx = luat_ngu_canh(rows, het_han)
    nxt = {}
    last = {}
    for i, r in enumerate(rows):
        if r.get("session_id"):
            k = _phien_key(r)
            if k in last:
                nxt[last[k]] = r
            last[k] = i
    dem = {g: 0 for g in NHOM}
    flagged, tong = [], 0
    for i, r in enumerate(rows):
        if not (tu <= r["created_at"] < den):
            continue
        tong += 1
        g = luat_don(r) | ctx.get(i, set())
        if not g:
            continue
        for x in g:
            dem[x] += 1
        ke = nxt.get(i) if "hoi_lai_cung_y" in g else None
        flagged.append((r, [x for x in NHOM if x in g], ke))
    return flagged, dem, tong


def xep_uu_tien(flagged: list) -> list:
    """Nhom uu tien cao nhat truoc (👎 dau tien), cung nhom thi cau som hon truoc."""
    return sorted(flagged, key=lambda f: (NHOM.index(f[1][0]), f[0]["created_at"], _int(f[0].get("id")) or 0))


# ----------------------------------------------------------------------------- an danh
def _luc(t) -> str:
    return t.isoformat(timespec="seconds") + "Z" if isinstance(t, dt.datetime) else str(t or "")


def an_danh(flagged: list, rows: list) -> list:
    """Ban ghi CHI gom truong cho phep (danh sach trang) — user_id / user_name / session_id khong bao gio vao day.
    Phien danh so theo lan dau xuat hien trong `rows` (on dinh trong mot lan chay)."""
    so = {}
    for r in rows:
        so.setdefault(_phien_key(r), len(so) + 1)
    ten = {x for r in rows for x in (r.get("user_id"), r.get("user_name")) if x}
    out = []
    for r, nhom, ke in flagged:
        rec = {
            "request_id": r.get("request_id"),
            "luc": _luc(r.get("created_at")),
            "phien": "phiên #%d" % so[_phien_key(r)],
            "nha_may": r.get("factory_code"),
            "kenh": r.get("channel"),
            "nhom": nhom,
            "answer_kind": r.get("answer_kind"),
            "entity": r.get("entity"),
            "result_rows": _int(r.get("result_rows")),
            "status_code": _int(r.get("status_code")),
            "error_code": r.get("error_code"),
            "latency_ms": _int(r.get("latency_ms")),
            "vote": r.get("vote"),
            "ly_do": _che_cat(r.get("ly_do"), LY_DO_MAX, ten) if r.get("ly_do") else None,
            "cau_hoi": _che_cat(r.get("question"), CAU_HOI_MAX, ten),
            "tra_loi": _che_cat(r.get("tra_loi"), TRA_LOI_PROMPT_MAX, ten),
            "cau_ke": _che_cat(ke.get("question"), CAU_HOI_MAX, ten) if ke else None,
            "chan_doan": None,
        }
        out.append(rec)
    return out


# ----------------------------------------------------------------------------- LLM
SYSTEM = (
    "Bạn rà soát chất lượng câu trả lời của Sun — chatbot đọc dữ liệu MES của nhà máy. Mỗi lượt bạn nhận MỘT câu "
    "hỏi đã bị luật lọc đánh dấu (kèm nhóm luật) cùng câu trả lời của Sun. Chẩn đoán nguyên nhân có khả năng nhất.\n"
    "Chỉ trả về MỘT đối tượng JSON, không thêm chữ nào khác:\n"
    '{"nguyen_nhan": "<một mã>", "giai_thich": "<tiếng Việt, tối đa 200 ký tự>"}\n'
    "Mã hợp lệ:\n"
    "- tu_dong_nghia: Sun không hiểu từ / tên gọi riêng / từ đồng nghĩa người dùng dùng\n"
    "- y_dinh_sai: hiểu sai ý định, chọn sai loại dữ liệu\n"
    "- hoi_lai_chua_ro: Sun hỏi lại nhưng câu hỏi lại khó hiểu hoặc thừa\n"
    "- thong_diep_kho_hieu: câu trả lời / thông báo khó hiểu với người dùng\n"
    "- loi_ma: lỗi hệ thống, lỗi mã\n"
    "- cham: trả lời quá chậm\n"
    "- hien_thi: dữ liệu đúng nhưng trình bày sai hoặc khó đọc\n"
    "- thieu_du_lieu: nguồn không có dữ liệu cho câu này\n"
    "- luat_nghiep_vu: áp sai quy tắc nghiệp vụ (cách tính, cách lọc)\n"
    "- ngoai_pham_vi: câu hỏi nằm ngoài những gì Sun làm\n"
    "- khac: không thuộc mã nào\n"
    "Quy tắc: KHÔNG viết con số nào trong giai_thich (số liệu chỉ lấy từ dữ liệu, không từ bạn). KHÔNG đề xuất mở "
    "rộng hay thu hẹp phạm vi của Sun. Không nhắc tới dữ liệu cá nhân."
)


def _tin_nhan(rec: dict) -> str:
    facts = {
        "nhom_luat": rec["nhom"],
        "cau_hoi": rec["cau_hoi"],
        "tra_loi_cua_sun": _cat(rec.get("tra_loi") or "", TRA_LOI_PROMPT_MAX),
        "answer_kind": rec.get("answer_kind"),
        "entity": rec.get("entity"),
        "status_code": rec.get("status_code"),
        "error_code": rec.get("error_code"),
        "latency_ms": rec.get("latency_ms"),
        "ly_do_nguoi_dung_che": rec.get("ly_do"),
        "cau_hoi_lai_ke_tiep": rec.get("cau_ke"),
    }
    return json.dumps({k: v for k, v in facts.items() if v not in (None, "", [])}, ensure_ascii=False)


def payload_cho(rec: dict) -> dict:
    return {
        "model": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": _tin_nhan(rec)}],
        "temperature": 0,
        # gpt-oss tinh ca phan suy luan vao max_tokens: 1024 de JSON ngan khong bi cat giua chung
        "max_tokens": 1024,
    }


SO_RX = re.compile(r"[0-9]+(?:[.,][0-9]+)*")


def doc_tra_loi(data) -> dict:
    """{nguyen_nhan, giai_thich, pham_vi: None, loi} tu phan hoi Groq. JSON hong / ma la -> khong_ro (ghi `loi`)."""
    out = {"nguyen_nhan": KHONG_RO, "giai_thich": "", "pham_vi": None, "loi": None}
    try:
        text = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        out["loi"] = "phan_hoi_hong"
        return out
    m = re.search(r"\{.*\}", str(text or ""), re.S)
    try:
        obj = json.loads(m.group(0)) if m else None
    except ValueError:
        obj = None
    if not isinstance(obj, dict):
        out["loi"] = "json_hong"
        return out
    ma = obj.get("nguyen_nhan")
    if isinstance(ma, str) and ma.strip() in MA_NGUYEN_NHAN:
        out["nguyen_nhan"] = ma.strip()
    else:
        out["loi"] = "ma_la"
    gt = obj.get("giai_thich")
    # LLM khong duoc dua so: chu so nao lot vao deu thay — so chi lay tu du lieu (quy tac 5)
    gt = SO_RX.sub("…", _che_cat(gt if isinstance(gt, str) else "", 4 * GIAI_THICH_MAX))
    out["giai_thich"] = _cat(" ".join(gt.split()), GIAI_THICH_MAX)
    return out


HTTP_429_RX = re.compile(r"\b(?:http|status|code)[\s:=]*429\b", re.IGNORECASE)


def _la_429(e: Exception) -> bool:
    """Chi ma HTTP 429 / 'rate limit' (chat_sync: moi key 429 -> "rate limit" / "dang bi gioi han"). KHONG khop chuoi
    con "429": loi 413 "Requested 14290 tokens" ma coi la 429 thi dung som ca bao cao (tester B56b)."""
    s = str(e).lower()
    return "rate limit" in s or "bi gioi han" in s or bool(HTTP_429_RX.search(s))


def chan_doan(recs: list, llm, toi_da: int, out=print) -> dict:
    """Goi `llm(payload) -> dict` cho toi da `toi_da` ban ghi dau (da xep uu tien). Tra thong ke."""
    st = {"toi_da": toi_da, "so_luot": 0, "loi_groq": 0, "khong_ro": 0, "dung_som": None}
    for rec in recs[:max(0, int(toi_da))]:
        st["so_luot"] += 1
        try:
            data = llm(payload_cho(rec))
        except Exception as e:  # noqa: BLE001 — Groq hong mot cau khong duoc lam mat ca bao cao
            if _la_429(e):
                st["dung_som"] = "429"
                rec["chan_doan"] = {"nguyen_nhan": None, "giai_thich": None, "pham_vi": None,
                                    "loi": "429 — dừng sớm"}
                st["loi_groq"] += 1
                out("Groq 429 — dung som sau %d luot" % st["so_luot"])
                break
            st["loi_groq"] += 1
            rec["chan_doan"] = {"nguyen_nhan": None, "giai_thich": None, "pham_vi": None,
                                "loi": _che_cat("%s: %s" % (type(e).__name__, e), 160)}
            continue
        cd = doc_tra_loi(data)
        if cd["nguyen_nhan"] == KHONG_RO:
            st["khong_ro"] += 1
        rec["chan_doan"] = cd
    return st


def groq_llm():
    """chat_sync voi key cua Sun. GROQ_KEYS_FILE phai dat TRUOC khi import groq_keys (doc luc import)."""
    os.environ.setdefault("GROQ_KEYS_FILE", DEFAULT_GROQ_KEYS)
    from app.ai import groq_keys

    return lambda payload: groq_keys.chat_sync(payload, timeout=60)


# ----------------------------------------------------------------------------- doc DB (READ ONLY)
SQL = """
SELECT rl.id, rl.created_at, rl.request_id, rl.session_id, rl.user_id, rl.user_name, rl.factory_code, rl.channel,
       rl.question, rl.answer_kind, rl.entity, rl.result_rows, rl.status_code, rl.error_code, rl.latency_ms,
       (SELECT m.content FROM messages m JOIN conversations c ON c.id = m.conversation_id
         WHERE m.request_id = rl.request_id AND m.role = 'assistant' AND c.user_id IS NOT DISTINCT FROM rl.user_id
         ORDER BY m.id DESC LIMIT 1) AS tra_loi,
       {phieu}
FROM (SELECT DISTINCT ON (request_id, user_id) * FROM request_log
      WHERE created_at >= %s AND created_at < %s
      ORDER BY request_id, user_id, id DESC) rl
{noi_phieu}
ORDER BY rl.created_at, rl.id
"""
SQL_PHIEU = ("f.vote, f.ly_do",
             "LEFT JOIN message_feedback f ON f.request_id = rl.request_id AND f.user_id = rl.user_id")
# Ban dang chay chua co B56a (bang message_feedback tao luc init_db cua ban moi): van ra soat cac nhom con lai
SQL_KHONG_PHIEU = ("NULL::varchar AS vote, NULL::text AS ly_do", "")
CANH_BAO_KHONG_PHIEU = "DB chưa có bảng message_feedback (bản đang chạy chưa có B56a) — nhóm 👎 luôn 0"


def dsn_tu_env(env_file: str, port: int, host: str = "127.0.0.1") -> str:
    """DATABASE_URL cua container (postgres:5432) doi sang cong host. Loi -> ValueError KHONG chua gia tri."""
    url = job_dem.read_env_file(env_file).get("DATABASE_URL") or ""
    s = urlsplit(url.replace("+asyncpg", "", 1))
    if s.scheme not in ("postgresql", "postgres") or not s.hostname:
        raise ValueError("DATABASE_URL trong %s khong phai URL postgresql" % env_file)
    auth = s.netloc.rsplit("@", 1)[0] + "@" if "@" in s.netloc else ""
    return urlunsplit((s.scheme, "%s%s:%d" % (auth, host, int(port)), s.path, s.query, ""))


def mo_ket_noi(dsn: str):
    """Ket noi psycopg2 o che do READ ONLY: moi giao dich (ke ca lenh ghi lo tay) bi Postgres tu choi."""
    import psycopg2

    conn = psycopg2.connect(dsn, connect_timeout=15, application_name="sun_ra_soat")
    conn.set_session(readonly=True, autocommit=False)
    return conn


def doc_du_lieu(dsn: str, tu: dt.datetime, den: dt.datetime) -> tuple:
    """(dong, canh bao)."""
    conn = mo_ket_noi(dsn)
    canh_bao = []
    try:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '120s'")
            cur.execute("SELECT to_regclass('public.message_feedback') IS NOT NULL")
            co_phieu = bool(cur.fetchone()[0])
            if not co_phieu:
                canh_bao.append(CANH_BAO_KHONG_PHIEU)
            phieu, noi = SQL_PHIEU if co_phieu else SQL_KHONG_PHIEU
            cur.execute(SQL.format(phieu=phieu, noi_phieu=noi), (tu, den))
            cols = [d[0] for d in cur.description]
            rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        conn.rollback()
    finally:
        conn.close()
    return rows, canh_bao


def _loi_an(e: Exception, dsn: str) -> str:
    """Thong diep loi KHONG chua mat khau (psycopg2 co the chep lai mot phan DSN)."""
    s = "%s: %s" % (type(e).__name__, str(e).strip().splitlines()[0] if str(e).strip() else "")
    pw = urlsplit(dsn).password if dsn else None
    return s.replace(pw, "***") if pw else s


# ----------------------------------------------------------------------------- bao cao
def _md(rep: dict) -> str:
    dong1 = rep["ket_qua"] + ((" — " + rep["ly_do"]) if rep.get("ly_do") else "")
    L = [dong1, "", "# Rà soát Sun — %s" % rep["ngay"], "",
         "Cửa sổ %s → %s (UTC) · %d câu · %s" % (rep["tu"], rep["den"], rep["tong_cau"],
                                                 "không LLM" if rep["che_do"] == "khong_llm" else
                                                 "LLM %d/%d lượt" % (rep["llm"]["so_luot"], rep["llm"]["toi_da"])),
         # Khong in chinh userId eval: dau ra khong duoc co chuoi email nao (ke ca tai khoan thu)
         "", "Đã loại %d câu eval (userId cố định của tests/eval/run_eval.py) trước khi xét luật."
         % (rep.get("loai_eval") or 0), ""]
    L += ["CẢNH BÁO: %s" % c for c in rep.get("canh_bao") or []]
    L += ["", "| Nhóm | Số câu |", "|---|---:|"] if rep.get("canh_bao") else ["| Nhóm | Số câu |", "|---|---:|"]
    for g in NHOM:
        L.append("| %s (`%s`) | %d |" % (NHAN[g], g, rep["dem"][g]))
    L += ["", "Câu dính ít nhất một nhóm: %d" % rep["so_cau_dinh"], ""]
    if rep["che_do"] != "khong_llm":
        L += ["## Chẩn đoán", ""]
        for c in rep["cau"]:
            cd = c.get("chan_doan")
            if cd is None:
                continue
            L.append("- **%s** · %s · %s · `%s`" % (cd.get("nguyen_nhan") or "LỖI", ", ".join(c["nhom"]), c["phien"],
                                                   c["request_id"]))
            L.append("  - Hỏi: %s" % " ".join(str(c["cau_hoi"]).split()))
            if cd.get("loi") and not cd.get("nguyen_nhan"):
                L.append("  - Lỗi: %s" % cd["loi"])
            elif cd.get("giai_thich"):
                L.append("  - %s" % cd["giai_thich"])
        L.append("")
    L += ["## Câu theo nhóm (tối đa 20 / nhóm)", ""]
    for g in NHOM:
        cs = [c for c in rep["cau"] if g in c["nhom"]]
        if not cs:
            continue
        L.append("### %s — %d" % (NHAN[g], len(cs)))
        for c in cs[:20]:
            L.append("- %s · %s · %s · `%s`" % (c["luc"], c["phien"], c.get("answer_kind") or "—", c["request_id"]))
            L.append("  - Hỏi: %s" % " ".join(str(c["cau_hoi"]).split()))
        L.append("")
    return "\n".join(L) + "\n"


def ghi_bao_cao(out_dir: str, rep: dict) -> tuple:
    base = os.path.join(out_dir, rep["ngay"])
    job_dem._write_atomic(base + ".json", json.dumps(rep, ensure_ascii=False, indent=2, default=str) + "\n")
    job_dem._write_atomic(base + ".md", _md(rep))
    return base + ".json", base + ".md"


# ----------------------------------------------------------------------------- chay
def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


def cua_so(now: dt.datetime, tu=None, den=None) -> tuple:
    """(tu, den, het_han). Mac dinh den = luc chay - 30 phut: clarify / hoi lai trong 30 phut cuoi chua the ket luan,
    nen de no o cua so cua lan chay SAU (hai lan chay hang ngay noi lien, khong mat cau nao); het_han = min(luc chay,
    den + 30 phut) = moc du lieu doc them de xet "cau ke"."""
    den = den or now - CLARIFY_CHO
    tu = tu or den - CUA_SO
    return tu, den, min(now, den + CLARIFY_CHO)


def tach_eval(rows: list, tu: dt.datetime, den: dt.datetime) -> tuple:
    """(dong khong phai eval, so cau eval trong [tu, den)). Eval (tests/eval/run_eval.py) hoi bang userId co dinh: loai
    TRUOC khi xet luat, ke ca lam ngu canh — cau eval khong duoc keo so 👎 / loi / hoi lai cua nguoi dung that."""
    giu, loai = [], 0
    for r in rows:
        if str(r.get("user_id") or "").strip().lower() in EVAL_USERS:
            if tu <= r["created_at"] < den:
                loai += 1
            continue
        giu.append(r)
    return giu, loai


def run(out_dir: str = DEFAULT_OUT_DIR, tu=None, den=None, toi_da: int = TOI_DA, khong_llm: bool = False,
        env_docker: str = DEFAULT_ENV, db_port: int = DEFAULT_DB_PORT, dsn=None, llm=None, now=None,
        out=print) -> int:
    """`tu` / `den` / `now`: datetime UTC khong mui gio. `dsn` (test) bo qua env_docker; `llm` (test) thay Groq."""
    now = now or _utcnow()
    tu, den, het_han = cua_so(now, tu, den)
    if tu >= den:
        out("LOI: --tu phai truoc --den")
        return EXIT_CONFIG
    toi_da = max(0, int(toi_da))
    lock = os.path.join(out_dir, LOCK_NAME)
    try:
        os.makedirs(out_dir, exist_ok=True)
        token = job_dem.acquire_lock(lock, out)
    except OSError as e:
        # Thu muc ra chi doc / o dia day: bao ro, khong traceback (cron chi doc dong cuoi)
        out("LOI: khong ghi duoc thu muc ra %s: %s" % (out_dir, type(e).__name__))
        return EXIT_CONFIG
    if not token:
        out("DANG CO lan ra soat khac giu %s — thoat" % lock)
        return EXIT_KHOA
    try:
        if dsn is None:
            try:
                dsn = dsn_tu_env(env_docker, db_port)
            except (OSError, ValueError) as e:
                out("LOI cau hinh: %s" % (e if isinstance(e, ValueError) else type(e).__name__ + " " + env_docker))
                return EXIT_CONFIG
        ngay = gio_vn.hom_nay(den.replace(tzinfo=dt.timezone.utc)).isoformat()
        rep = {"ngay": ngay, "tu": _luc(tu), "den": _luc(den), "luc_chay": _luc(now),
               "che_do": "khong_llm" if khong_llm else "llm", "ket_qua": DAT, "ly_do": None,
               "commit": job_dem.commit_of(job_dem.BACKEND), "tong_cau": 0, "loai_eval": 0,
               "dem": {g: 0 for g in NHOM}, "canh_bao": [], "so_cau_dinh": 0,
               "llm": {"toi_da": 0 if khong_llm else toi_da, "so_luot": 0, "loi_groq": 0, "khong_ro": 0,
                       "dung_som": None}, "cau": []}
        try:
            try:
                rows, rep["canh_bao"] = doc_du_lieu(dsn, tu, max(het_han, den))
            except Exception as e:  # noqa: BLE001
                rep["ket_qua"], rep["ly_do"] = "HONG", "doc DB: " + _loi_an(e, dsn)
                ghi_bao_cao(out_dir, rep)
                out("HONG — doc DB: %s" % _loi_an(e, dsn))
                return EXIT_HONG
            rows, rep["loai_eval"] = tach_eval(rows, tu, den)
            flagged, dem, tong = phan_loai(rows, tu, den, het_han)
            recs = an_danh(xep_uu_tien(flagged), rows)
            del rows  # tu day khong con user_id / session_id trong bo nho cua bao cao
            rep.update(tong_cau=tong, dem=dem, so_cau_dinh=len(recs))
            if not khong_llm and toi_da > 0 and recs:
                st = chan_doan(recs, llm or groq_llm(), toi_da, out)
                rep["llm"] = st
                if st["loi_groq"]:
                    rep["ket_qua"] = MOT_PHAN
                    rep["ly_do"] = "%d câu lỗi Groq%s" % (st["loi_groq"],
                                                          ", dừng sớm vì 429" if st["dung_som"] else "")
            for r in recs:
                r["tra_loi"] = _cat(r.get("tra_loi") or "", TRA_LOI_FILE_MAX)
            rep["cau"] = recs
            pj, pm = ghi_bao_cao(out_dir, rep)
        except OSError as e:
            out("LOI: khong ghi duoc bao cao vao %s: %s" % (out_dir, type(e).__name__))
            return EXIT_CONFIG
        out("%s — %d cau (loai %d cau eval), %d dinh nhom: %s; LLM %d luot -> %s" % (
            rep["ket_qua"], tong, rep["loai_eval"], len(recs), ", ".join("%s=%d" % (g, dem[g]) for g in NHOM),
            rep["llm"]["so_luot"], pj))
        return EXIT_OK if rep["ket_qua"] == DAT else EXIT_MOT_PHAN
    finally:
        job_dem.release_lock(lock, token)


def _moc(s: str) -> dt.datetime:
    """YYYY-MM-DD hoac ISO gio (khong mui gio = UTC; co mui gio -> doi sang UTC)."""
    t = dt.datetime.fromisoformat(s.strip())
    if t.tzinfo is not None:
        t = t.astimezone(dt.timezone.utc).replace(tzinfo=None)
    return t


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Ra soat cau tra loi cua Sun 24h qua: luat loc + LLM chan doan")
    ap.add_argument("--tu", default=None, help="moc dau (UTC, ISO), mac dinh --den - 24h")
    ap.add_argument("--den", default=None, help="moc cuoi (UTC, ISO), mac dinh luc chay - 30 phut")
    ap.add_argument("--toi-da", type=int, default=TOI_DA, help="so luot Groq toi da (mac dinh %d)" % TOI_DA)
    ap.add_argument("--khong-llm", action="store_true", help="chi chay luat, khong goi Groq")
    ap.add_argument("--out-dir", default=DEFAULT_OUT_DIR)
    ap.add_argument("--env-docker", default=DEFAULT_ENV, help="file .env.docker co DATABASE_URL")
    ap.add_argument("--db-port", type=int, default=DEFAULT_DB_PORT, help="cong Postgres tren host")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        tu = _moc(a.tu) if a.tu else None
        den = _moc(a.den) if a.den else None
    except ValueError as e:
        print("LOI: moc thoi gian: %s" % e)
        return EXIT_CONFIG
    if tu is not None and den is None:
        den = tu + CUA_SO
    return run(a.out_dir, tu, den, a.toi_da, a.khong_llm, a.env_docker, a.db_port,
               out=lambda s: print(s, flush=True))


if __name__ == "__main__":
    sys.exit(main())
