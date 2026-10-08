# -*- coding: utf-8 -*-
"""Luu tru khao sat (B45) — schema `khaosat` trong sun_postgres, psycopg2 thuan.

  connect(dsn=None)                 -> ket noi; dsn mac dinh tu env KHAOSAT_DATABASE_URL (thieu -> ChuaCauHinh)
  tao_schema(conn)                  -> chay schema.sql (IF NOT EXISTS). Chi goi ro tay / trong test, API khong goi
  mo_vong(name, conn=None)          -> (round_id, link_key); link_key = secrets.token_urlsafe
  dong_vong(round_id, conn=None)    -> dat closed_at = now()
  vong_mo(conn, link_key)           -> dict vong dang mo hoac None
  vong_mo_moi_nhat(conn)            -> vong dang mo mo sau cung (link tron khong ?k=, B49b) hoac None
  vong_theo_id_mo(conn, round_id)   -> dict vong neu con mo, khong thi None
  them_nguoi(conn, round_id, ..., product) -> token (chuoi uuid); factory nhan list -> luu "TMS,DJVN"
  nguoi_theo_token(conn, token)     -> dict hoac None (co product, submitted_at)
  nop(conn, respondent_id)          -> submitted_at (B50b; goi lai giu thoi diem nop dau)
  giao_dich(conn, respondent_id)    -> context manager: BEGIN + khoa dong respondent, yield {id, submitted_at};
                                       loi -> ROLLBACK
  luu(conn, respondent_id, question_id, item, value_num, value_text) -> answered_at (upsert)
  xoa(conn, respondent_id, question_ids, giu_item=None) -> xoa o cua cac cau (giu_item: chi xoa o co item ngoai)
  doc_list(value_text)              -> list tu o danh sach (JSON v2, hoac "a,b" cua v1)
  bai_cua(conn, respondent_id)      -> cac cau tra loi cua mot nguoi
  xuat(conn, round_id=None)         -> dong xuat (khong co token)
  che(text)                         -> che email / so dien thoai truoc khi luu

Tao schema / mo / dong vong (B47): python -m Khaosat.quan_tri --help   (xem docs/khao-sat.md)
"""
import contextlib
import json
import os
import re
import secrets
import uuid

import psycopg2
import psycopg2.extras

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA_PATH = os.path.join(HERE, "schema.sql")
ENV_DSN = "KHAOSAT_DATABASE_URL"

# Chu SP chot khong luu email/SDT; nguoi tra loi van co the go vao o chu -> che ngay khi luu, khong de toi B48.
# Ban don gian hon mes_core.clean_text (khong co ngoai le ma lo/URL): o khao sat khong co ma lo, che thua con hon lot.
_EMAIL_RX = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# Ba nhanh: +84/84/+82/82 (co the trong ngoac, co (0)) + 8-10 chu so; so ban co ma vung trong ngoac "(028) 3823 4567";
# 0 + 8-10 chu so (VN di dong, Han 010). Nhom tach bang \s (gom ca khoang trang khong ngat U+00A0 khi dan tu Excel/
# Zalo), '.', '-'. Chi bat dau o dau cum so: truoc khong duoc la chu so, '+', '.', ',' (khong cat giua 1.200.000)
# va khong duoc la chu cai ASCII (B45d: ma lo/ma nha may "FAC01-2025-0012" dinh chu -> khong phai SDT).
# Nhanh cuoi: dinh nhan chu ("SDT0912345678", "Zalo0912 345 678", "Kakao010 1234 5678", "tel.0912.345.678") van
# che — nhung chi dung khuon SDT 3 cum (dau 2-3 so, roi 3-4, 3-4) de ma lo "FAC01-2025-0012", "WO-20251231-0001",
# "lot20251231123", "PO0001-0001" khong khop (cum dau sau chu cua ma lo qua ngan hoac day so qua dai).
_PHONE_RX = re.compile(
    r"(?<![\dA-Za-z+.,])(?:\(\+?(?:84|82)\)|\+?(?:84|82))[\s.\-]?(?:\(0\)[\s.\-]?)?(?:\d[\s.\-]?){7,9}\d(?!\d)"
    r"|(?<![\dA-Za-z+.,(])\(0\d{1,3}\)[\s.\-]?(?:\d[\s.\-]?){6,8}\d(?!\d)"
    r"|(?<![\dA-Za-z+.,])0(?:\d[\s.\-]?){7,9}\d(?!\d)"
    r"|(?:(?<=[A-Za-z])|(?<=[A-Za-z]\.))(?:\+?(?:84|82)|0)\d{2,3}[\s.\-]?\d{3,4}[\s.\-]?\d{3,4}(?!\d)")
# Tien / so luong nhom nghin bang dau cham deu 3 so ("84.000.000.000 dong") trung dang so +84 -> khong che.
# So co 0 dau ("0912.345.678") khong phai cach viet tien nen van che.
_NGHIN_RX = re.compile(r"[1-9]\d{0,2}(?:\.\d{3})+")
# Ky tu dao chieu hien thi: "‮EVIL" hien nguoc trong Excel/bang xuat, gia mao ten / noi dung
_DAO_CHIEU = dict.fromkeys(map(ord, "‭‮"))
# "０９１２..." / "＋８４..." go tu IME toan chieu: \d cua re da khop nhung '0' va '+' trong regex la ASCII -> lot
_TOAN_CHIEU = {0xFF10 + i: 0x30 + i for i in range(10)}
_TOAN_CHIEU[0xFF0B] = ord("+")
# Dau tach / ngoac / @ toan chieu: regex chi nhan '-', '.', '(', ')', '@' ASCII -> "０１０－１２３４－５６７８" lot
_TOAN_CHIEU.update({0xFF0D: ord("-"), 0xFF0E: ord("."), 0xFF08: ord("("), 0xFF09: ord(")"), 0xFF20: ord("@")})
# Ca lop gach Unicode (category Pd: U+2010..2015, U+2E3A...) + dau tru U+2212 (Sm) + cham giua U+30FB/U+00B7 (Po):
# Word/Zalo/IME tu doi '-' thanh cac ky tu nay -> "0912‑345‑678" lot.
# B45d: viet san danh sach Pd (Unicode 15, + U+10D6E Garay cua Unicode 16) thay vi quet 1,1 trieu codepoint luc
# import (0,33 s moi lan khoi dong). test_khaosat_trien_khai quet category bang Python dang chay va doi chieu:
# Python moi them gach Pd -> test do, bo sung vao day.
_PD = (0x002D, 0x058A, 0x05BE, 0x1400, 0x1806, 0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2015, 0x2E17, 0x2E1A,
       0x2E3A, 0x2E3B, 0x2E40, 0x2E5D, 0x301C, 0x3030, 0x30A0, 0xFE31, 0xFE32, 0xFE58, 0xFE63, 0xFF0D, 0x10D6E,
       0x10EAD)
_GACH = dict.fromkeys(_PD, ord("-"))
_GACH.update({0x2212: ord("-"), 0x30FB: ord("-"), 0x00B7: ord("-")})
_TOAN_CHIEU.update(_GACH)


def _che_so(m):
    s = m.group(0)
    return s if _NGHIN_RX.fullmatch(s) else "[so-dien-thoai]"


class ChuaCauHinh(RuntimeError):
    """Thieu KHAOSAT_DATABASE_URL: API tra 503 thay vi 500 de B47 thay ngay la thieu cau hinh."""


def che(text):
    """Che email / SDT. Chu so toan chieu (IME Han/Nhat) doi rieng sang ASCII truoc khi so; khong NFKC ca chuoi vi
    se lam doi chu khac nguoi tra loi go (ligature, chu Han toan chieu...).
    Chu so A Rap-An (U+0660..) de nguyen: nguoi tra loi la cong nhan VN/Han, khong go loai so nay.
    Van ban luu se co gach ASCII '-' thay cho moi gach Unicode (Pd, U+2212) va cham giua (U+30FB, U+00B7) — chap
    nhan: mat dang gach dai "a — b" thanh "a - b" re hon lot SDT.
    Danh doi co y: "84.912.345.678" KHONG bi che — trung dang tien nhom nghin bang dau cham (xem _NGHIN_RX)."""
    if not text:
        return text
    text = text.translate(_DAO_CHIEU).translate(_TOAN_CHIEU)
    return _PHONE_RX.sub(_che_so, _EMAIL_RX.sub("[email]", text))


def connect(dsn=None):
    dsn = dsn or os.environ.get(ENV_DSN, "").strip()
    if not dsn:
        raise ChuaCauHinh("thieu %s" % ENV_DSN)
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    return conn


def tao_schema(conn):
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        sql = f.read()
    with conn.cursor() as cur:
        cur.execute(sql)


def _voi(conn, fn):
    # Goi le tu dong lenh (mo_vong/dong_vong) thi tu mo va dong ket noi theo env
    if conn is not None:
        return fn(conn)
    c = connect()
    try:
        return fn(c)
    finally:
        c.close()


def mo_vong(name, conn=None):
    key = secrets.token_urlsafe(24)

    def _f(c):
        with c.cursor() as cur:
            cur.execute("INSERT INTO khaosat.round (name, link_key) VALUES (%s, %s) RETURNING id", (name, key))
            return cur.fetchone()[0], key
    return _voi(conn, _f)


def dong_vong(round_id, conn=None):
    def _f(c):
        with c.cursor() as cur:
            cur.execute("UPDATE khaosat.round SET closed_at = now() WHERE id = %s AND closed_at IS NULL", (round_id,))
            return cur.rowcount
    return _voi(conn, _f)


def _mot(conn, sql, args):
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(sql, args)
        r = cur.fetchone()
        return dict(r) if r else None


def _chuoi_pg_duoc(s):
    # Postgres text khong nhan NUL va surrogate le (khong ma hoa UTF-8 duoc) -> truoc day thanh 500
    if not isinstance(s, str) or "\x00" in s:
        return False
    try:
        s.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


_DANG_MO = "opened_at <= now() AND (closed_at IS NULL OR closed_at > now())"
# Nhieu nha may trong mot o factory (B49b, khong doi schema): "TMS,DJVN"
FACTORY_SEP = ","
# Nhieu lua chon trong mot o value_text cua bai v1 ("a,b"). v2 luu JSON (list_text) — doc_list doc ca hai.
# Dinh nghia MOT cho o day vi api va bao_cao cung can; bao_cao khong import api duoc (import api la dung app)
LIST_SEP = ","


def vong_mo(conn, link_key):
    if not link_key or not _chuoi_pg_duoc(link_key):
        return None
    return _mot(conn, "SELECT id, name, opened_at, closed_at FROM khaosat.round WHERE link_key = %s AND " + _DANG_MO,
                (link_key,))


def vong_mo_moi_nhat(conn):
    """Link tron (khong ?k=) vao vong mo sau cung. Hai vong cung mo (quen dong vong cu) -> bai moi vao vong moi;
    id DESC pha hoa khi opened_at trung."""
    return _mot(conn, "SELECT id, name, opened_at, closed_at FROM khaosat.round WHERE " + _DANG_MO +
                " ORDER BY opened_at DESC, id DESC LIMIT 1", ())


def vong_theo_id_mo(conn, round_id):
    # Lam tiep bai theo token: vong lay tu bai, khong tu k -> mo vong 2 khong cat bai dang do cua vong 1
    return _mot(conn, "SELECT id, name, opened_at, closed_at FROM khaosat.round WHERE id = %s AND " + _DANG_MO,
                (round_id,))


def them_nguoi(conn, round_id, name, job_title, level, factory, lang, product="chat_ai"):
    """factory: chuoi (ban cu) hoac list da sap theo thu tu YAML (api lo) -> mot o "TMS,DJVN".
    product: api da kiem la san pham dang mo (B50)."""
    if isinstance(factory, (list, tuple)):
        factory = FACTORY_SEP.join(factory)
    token = str(uuid.uuid4())
    with conn.cursor() as cur:
        cur.execute("INSERT INTO khaosat.respondent (token, round_id, name, job_title, level, factory, lang, product) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    (token, round_id, che(name), job_title, level, factory, lang, product))
    return token


def nguoi_theo_token(conn, token):
    # Chuoi khong phai uuid: Postgres nem loi kieu -> coi nhu khong co (404), khong lo ra la sai dinh dang
    try:
        token = str(uuid.UUID(str(token)))
    except (ValueError, TypeError, AttributeError):
        return None
    return _mot(conn, "SELECT id, round_id, name, job_title, level, factory, lang, product, submitted_at "
                      "FROM khaosat.respondent WHERE token = %s", (token,))


def nop(conn, respondent_id):
    """Danh dau bai da nop (B50b, POST /nop) -> submitted_at. Goi lai giu thoi diem nop DAU (COALESCE): giao dien
    bam Gui hai lan / mang chap chon gui lai khong lam doi luc nop. UPDATE khoa dong respondent nhu giao_dich ->
    /tra-loi dang chay xong truoc roi moi nop; /tra-loi den sau thay submitted_at va bi tu choi."""
    with conn.cursor() as cur:
        cur.execute("UPDATE khaosat.respondent SET submitted_at = COALESCE(submitted_at, now()) WHERE id = %s "
                    "RETURNING submitted_at", (respondent_id,))
        r = cur.fetchone()
        return r[0] if r else None


@contextlib.contextmanager
def giao_dich(conn, respondent_id):
    """Mot giao dich cho moi lan luu cau tra loi (B50): doc cau nguon (pick_list / rank) -> kiem -> luu -> xoa day
    chuyen cau phu thuoc. Khoa dong respondent (FOR UPDATE) nen hai request song song cua CUNG mot nguoi chay lan
    luot: khong co cua so "rank vua kiem theo B1 cu thi B1 doi" lam lot muc ngoai danh sach. Nguoi khac khong bi
    cho. Ket noi dang autocommit -> BEGIN / COMMIT tay; bat ky loi nao (ke ca HTTPException 422) -> ROLLBACK.
    Yield {"id", "submitted_at"} doc SAU khi khoa (B50b): submitted_at doc truoc khoa co the da cu neu /nop chay
    chen giua -> api kiem lai o day de khong luu vao bai da nop."""
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("BEGIN")
        try:
            cur.execute("SELECT id, submitted_at FROM khaosat.respondent WHERE id = %s FOR UPDATE", (respondent_id,))
            r = cur.fetchone()
            yield dict(r) if r else {"id": respondent_id, "submitted_at": None}
        except BaseException:
            try:
                cur.execute("ROLLBACK")
            except psycopg2.Error:
                # mat ket noi: giao dich da huy phia server; nem loi goc, khong che bang loi rollback
                pass
            raise
        cur.execute("COMMIT")


def luu(conn, respondent_id, question_id, item, value_num, value_text):
    """Upsert mot o. ON CONFLICT nguyen tu trong Postgres -> hai request song song cung (nguoi, cau, muc) van mot
    dong, request sau thang."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO khaosat.answer (respondent_id, question_id, item, value_num, value_text) "
            "VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (respondent_id, question_id, item) DO UPDATE SET value_num = EXCLUDED.value_num, "
            "value_text = EXCLUDED.value_text, answered_at = now() RETURNING answered_at",
            (respondent_id, question_id, item, value_num, che(value_text)))
        return cur.fetchone()[0]


def xoa(conn, respondent_id, question_ids, giu_item=None):
    """Xoa o cua cac cau `question_ids` cua mot nguoi (goi trong giao_dich). giu_item=None: xoa het; list: chi xoa
    o co item KHONG nam trong list (doi B2-TOP3 thi o B3/B4 cua muc van con trong top giu nguyen)."""
    if not question_ids:
        return 0
    sql = "DELETE FROM khaosat.answer WHERE respondent_id = %s AND question_id = ANY(%s)"
    args = [respondent_id, list(question_ids)]
    if giu_item is not None:
        sql += " AND NOT (item = ANY(%s))"
        args.append(list(giu_item))
    with conn.cursor() as cur:
        cur.execute(sql, args)
        return cur.rowcount


def doc_list(value_text):
    """O danh sach -> list chuoi. v2 luu JSON; bai v1 luu "a,b" (LIST_SEP) -> van doc duoc, khong nem."""
    if not value_text:
        return []
    try:
        v = json.loads(value_text)
    except (TypeError, ValueError):
        return [x for x in str(value_text).split(LIST_SEP) if x]
    if isinstance(v, list):
        return [x for x in v if isinstance(x, str)]
    return [str(v)]


def list_text(values):
    # ensure_ascii=False: file xuat doc duoc bang mat; id da kiem nen khong co ky tu la
    return json.dumps(list(values), ensure_ascii=False, separators=(",", ":"))


def lay(conn, respondent_id, question_id, item=""):
    r = _mot(conn, "SELECT value_num, value_text FROM khaosat.answer WHERE respondent_id = %s AND question_id = %s "
                   "AND item = %s", (respondent_id, question_id, item))
    return r


def bai_cua(conn, respondent_id):
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("SELECT question_id, item, value_num, value_text, answered_at FROM khaosat.answer "
                    "WHERE respondent_id = %s ORDER BY answered_at, question_id, item", (respondent_id,))
        return [dict(r) for r in cur.fetchall()]


# Khong chon r.token: token la khoa lam tiep bai, lo ra file xuat thi ai cam file cung sua duoc bai nguoi khac
XUAT_COT = ("round_id", "round_name", "respondent_id", "name", "job_title", "level", "factory", "lang", "product",
            "created_at", "submitted_at", "question_id", "item", "value_num", "value_text", "answered_at")


def xuat(conn, round_id=None):
    """Moi cau tra loi mot dong; nguoi da vao ma chua tra loi cau nao van co mot dong (cot cau trong) de dem
    duoc so nguoi bo giua chung."""
    sql = ("SELECT v.id AS round_id, v.name AS round_name, r.id AS respondent_id, r.name, r.job_title, r.level, "
           "r.factory, r.lang, r.product, r.created_at, r.submitted_at, a.question_id, a.item, a.value_num, a.value_text, "
           "a.answered_at "
           "FROM khaosat.respondent r JOIN khaosat.round v ON v.id = r.round_id "
           "LEFT JOIN khaosat.answer a ON a.respondent_id = r.id")
    args = ()
    if round_id is not None:
        sql += " WHERE v.id = %s"
        args = (round_id,)
    sql += " ORDER BY v.id, r.id, a.answered_at, a.question_id, a.item"
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(sql, args)
        return [dict(r) for r in cur.fetchall()]
