# -*- coding: utf-8 -*-
"""API khao sat (B45) — FastAPI rieng, khong gan vao sun_backend.

Chay (B47):  uvicorn Khaosat.api:app --host 0.0.0.0 --port 18082   (tu thu muc goc repo)
Env:
  KHAOSAT_DATABASE_URL  postgresql://user:pass@sun_postgres:5432/<db>  (thieu -> cac duong can DB tra 503)
  KHAOSAT_ADMIN_TOKEN   token quan tri cho /xuat.csv, /xuat.json (thieu -> 503, khong bao gio mo tu do)
  KHAOSAT_RATE_LIMIT    so request / phut / IP cho moi duong tru /health (mac dinh 300).
  KHAOSAT_DIST          thu muc ban build giao dien (mac dinh <goc repo>/Frontend/dist-khaosat); khong co thu muc
                        -> chi phuc vu API (chay dev bang vite proxy van duoc)
  FORWARDED_ALLOW_IPS   (cua uvicorn, khong phai cua app) IP reverse proxy duoc tin X-Forwarded-For.
IP cho gioi han tan suat (B45d): giu get_remote_address = request.client. uvicorn (--proxy-headers bat mac dinh) chi
thay request.client bang X-Forwarded-For khi ket noi den tu IP trong FORWARDED_ALLOW_IPS (mac dinh 127.0.0.1). Truy
cap thang cong 18082 -> IP that cua nguoi goi. Sau nginx-reverse-proxy ma KHONG dat FORWARDED_ALLOW_IPS = IP proxy
-> moi nguoi chung IP proxy, KHAOSAT_RATE_LIMIT thanh tran tong. KHONG dat "*": cong 18082 mo thang ra ngoai, ai cung
tu go X-Forwarded-For duoc de ne gioi han.
Log truy cap uvicorn bo query string (B46b): GET /tra-loi?k=...&token=... khong de token / link_key nam trong log.
cau-hoi.yaml nap MOT lan luc import + validate; YAML loi -> RuntimeError, uvicorn khong len (khong phuc vu bo cau hoi
hong nua voi).

Vong (B49b): link tron (khong k) -> vong DANG MO mo sau cung (db.vong_mo_moi_nhat); k co gia tri -> dung vong cua k
(link cu van chay). /tra-loi (GET + POST) lay vong tu token, bo qua k: mo vong 2 khong cat bai dang do cua vong 1.
Nhung giao dien khoa phien theo round_id cua /danh-muc: nguoi bat dau bang link tron o vong 1, khi vong 2 mo thi mo
lai link tron se vao vong 2 va lam bai MOI; bai vong 1 van con tren server (va trong file xuat vong 1).
Ma loi chung: khong k va khong co vong mo -> 403 detail "chua mo vong"; k sai / vong cua k da dong -> 403; token khong
co -> 404; vong cua token da dong -> 403; POST /tra-loi vao bai da nop -> 409 detail "da nop" (B50b);
gia tri sai (vai tro la, lua chon la, cau khong thuoc vai tro, san pham khong mo, chuoi co NUL / surrogate le...)
-> 422; body > 64 KB -> 413; vuot tan suat -> 429; DB chua cau hinh -> 503.
Ten va chu tu go: bo ky tu dao chieu U+202D/U+202E, che email/SDT khi luu.
B50 (v2): moi lan luu la MOT giao dich (db.giao_dich, khoa bai): doc cau nguon -> kiem -> luu -> xoa day chuyen:
  luu lai pick_list P -> cau rank lay muc tu P ma co muc khong con trong P thi bi xoa, kem moi o repeat_for cua no;
  luu lai rank R -> o repeat_for cua R co item khong con trong R bi xoa. Loi o bat ky buoc nao -> khong doi gi.
B50b: POST /nop khoa bai (respondent.submitted_at). Giao dich luu kiem lai submitted_at SAU khi khoa dong respondent
  -> /nop chen giua khong lot mot cau luu vao bai da nop.
B50c (bo cau v3, §12): lua chon exclusive phai dung mot minh; rank.min; cau show_if dang an -> 422; luu lai cau nguon
  show_if lam dieu kien sai -> xoa cau an (va cau an theo no) trong cung giao dich; /nop bo cau dang an khoi "thieu";
  "{phut}" trong intro / gioi_thieu cua /danh-muc thay bang ch.so_phut (to hop vai tro x cap dai nhat, lam tron len).

--- Mau cho giao dien (hop dong §9 + §10.2 docs/khao-sat-v2.md) -------------------------------------------------
GET /health -> {"ok": true, "version": 2}

GET /danh-muc[?k=<link_key>]   (man 1 — can vong mo nhu moi duong khac, co gioi han tan suat)
  -> {"round_id": 5, "round": "chat-v2",             (B49b: giao dien khoa localStorage theo round_id)
      "langs": ["vi", "en", "ko"],
      "products": [{"id": "chat_ai", "vi": "Trợ lý AI Sun", "en": "...", "ko": "...", "active": true}],
                                                      (chi san pham dang mo)
      "product_default": "chat_ai",                   (None khi >= 2 san pham mo -> giao dien hien man chon)
      "intro": {"vi": "## Sun là gì<LF>Sun là ...<LF><LF>## ...", "en": "...", "ko": "..."},
                      (§10.1: dong "## " = tieu de nho, "- " = gach dau dong, dong trong = ngat doan, **...** = dam;
                       moi ban du 4 tieu de; giu cho giao dien cu)
      "gioi_thieu": {"vi": {"nhan": "GIỚI THIỆU", "tieu_de": "Khảo sát về Sun", "phu_de": "...",
                            "thoi_gian_nhan": "...", "thoi_gian": "khoảng **6 phút**", "so_phan": "...",
                            "cau_mau": "...",
                            "the": [{"so": "01", "tieu_de": "Sun là gì?", "doan": "...", "tinh_nang_tieu_de": "...",
                                     "tinh_nang": [{"icon": "tim", "chu": "Tra cứu thông tin"}, ...5],
                                     "ghi_chu_dam": "...", "ghi_chu": "..."},
                                    {"so": "02", ..., "chu_de": [{"icon", "tieu_de", "chu"} x4], "ket_qua": "..."},
                                    {"so": "03", ..., "buoc": ["Hiện trạng", ...4 = nhan meta.blocks],
                                     "tong_thoi_gian": "...", "cach_lam_tieu_de": "...", "cach_lam": ["..." x4]},
                                    {"so": "04", "tieu_de": "Lưu ý", "muc": [{"icon", "tieu_de", "chu"} x4]}],
                            "cta_tieu_de": "...", "cta_chu": "...", "cta_nut": "Bắt đầu khảo sát"},
                     "en": {...}, "ko": {...}}
                      (§11.2: khong co ko_draft; YAML khong co meta.gioi_thieu -> null, giao dien ve "intro")
                      (B50c: "{phut}" trong YAML da duoc thay bang so phut, vd "khoảng **7 phút**" — ca intro)
      "job_titles": [{"id": "Line Leader", "vi": "Tổ trưởng chuyền", "en": "...", "ko": "..."}, ...],
      "levels": [...], "factories": [...]}            (cung dang, du ca 3 ngon ngu: doi ngon ngu khong goi lai)

GET /cau-hoi?[k=<link_key>&]job_title=Line%20Leader&level=Staff&lang=vi[&product=chat_ai]   (thieu product ->
  product_default; san pham khong mo -> 422)
  -> {"product": "chat_ai", "lang": "vi", "so_cau": 25, "so_giay": 394,
      "blocks": [{"id": "A", "label": "Hiện trạng"}, {"id": "B", ...}, {"id": "C", ...}, {"id": "D", ...}],
      "questions": [   moi cau DU khoa: id, block, type, text, hint, options, items, unit, min, max, step,
                       min_label, max_label, options_from, repeat_for, required, cap, show_if
                       (khoa khong dung = null / [])
        B50c: "cap": ["06", "08"] (ma capability ROADMAP 7.10, co the []);
              "show_if": null | {"question": "C8-CANH-BAO", "in": ["rat_can", "can"]} (an khi cau nguon chua tra loi
              hoac lua chon ngoai "in");
              moi option co "exclusive": true/false; rank co "min" (null = 1; hop le khi so muc da chon
              >= min(min, so lua chon dang co)). so_cau / so_giay tinh cau show_if nhu luon hien (xau nhat).
        {"id": "A1-PHUT-NGAY", "block": "A", "type": "number", "text": "... **mỗi ngày làm việc** ...",
         "unit": "phút", "min": 0, "max": 480, "step": 5, "required": true, ...},
        {"id": "A3-THOI-GIAN-1-CAU", "type": "choice",
         "options": [{"id": "lt1", "label": "Dưới 1 phút", "value": 0.5, "note": null}, ...], ...},
        {"id": "B1-CAU-CAN", "type": "pick_list", "items": [{"id": "SX-01", "label": "..."}, ...],
         "required": false, ...},                      (items: nhom cua vai tro + GD neu cap Director)
        {"id": "B2-TOP3", "type": "rank", "options_from": "B1-CAU-CAN", "min": 3, "max": 3, "options": [], ...},
        {"id": "B6-TRA-LOI", "type": "multi", "text": "“{item}” — ...", "repeat_for": "B2-TOP3",
         "cap": ["06", "08", "10"], ...},
        {"id": "C5-HINH-THUC-NGUON", "type": "multi", "options": [..., {"id": "khong_can", "label": "Không cần",
         "value": null, "note": null, "exclusive": true}], ...},
        {"id": "C9-LOAI-CANH-BAO", "type": "multi", "show_if": {"question": "C8-CANH-BAO", "in": ["rat_can", "can"]},
         ...}, ...]}
  Thu tu = thu tu hien thi (khoi theo meta.blocks, trong khoi theo YAML). so_cau / so_giay dem cau repeat_for
  `max` lan cua cau rank nguon (dung cho "con ~N phut"). "max" cua rank = so muc duoc xep; cua number/scale = gia
  tri lon nhat.

POST /nguoi-tra-loi  {"k": "<tuy chon>", "name": "Nguyen Van A", "job_title": "Line Leader", "level": "Staff",
                      "factories": ["TMS", "DJVN"], "lang": "vi", "product": "chat_ai"}
  product: thieu / "" -> product_default (khong co -> 422); san pham khong mo -> 422.
  factories: 1-2 id trong meta.factories, khong trung; luu mot o "TMS,DJVN" theo thu tu YAML (gui nguoc van ra
  "TMS,DJVN"). Ban build cu gui "factory": "TMS" (chuoi) van nhan; co factories thi bo qua factory.
  -> {"token": "3f1c...-uuid", "round": "vong-1", "product": "chat_ai"}

POST /tra-loi  {"token": "...", "question_id": "<id>", "item": "", "value": <gia tri>}   (k gui kem thi bo qua)
  value theo type (luu: value_num / value_text):
    number     so huu han trong [min, max]                      -> value_num
    choice     "<option id>"                                     -> value_text = id, value_num = option.value
    multi      ["<option id>", ...]  (>= 1, khong trung)         -> value_text JSON
    scale      so nguyen trong [min, max]                        -> value_num
    pick_list  ["SX-01", ...] (0..n muc trong items cua nguoi do) -> value_text JSON
    rank       1..max id khong trung, thuoc options (fixed) hoac thuoc cau tra loi DA LUU cua cau options_from
    text       chuoi <= 2000 ky tu ("" duoc neu required: false); email / SDT bi che khi luu
    B50c: multi co lua chon exclusive -> lua chon do phai la phan tu duy nhat; rank thieu so voi min -> 422;
          cau show_if dang an -> 422; luu lai cau nguon lam dieu kien sai -> xoa cau an cung giao dich.
  item: "" voi moi cau, TRU cau repeat_for: item = mot muc trong cau tra loi DA LUU cua cau rank nguon.
  Gui lai cung (token, question_id, item) = ghi de, van mot dong (autosave).
  -> {"ok": true, "question_id": "...", "item": "", "answered_at": "2026-09-28T05:00:00+00:00"}
  Bai da nop -> 409 {"detail": "da nop"} (khong sua duoc bai da nop).

POST /nop  {"token": "..."}   (B50b; k gui kem thi bo qua)
  -> {"ok": true, "submitted_at": "2026-09-30T05:00:00+00:00", "thieu": ["A1-PHUT-NGAY", ...]}
  Goi lai khi da nop -> 200, submitted_at CU (khong doi). Token la -> 404; vong da dong -> 403.
  Thieu cau bat buoc van nop duoc; "thieu" = id cau bat buoc chua co dap an theo thu tu hien thi ([] khi du):
  khong tinh required: false, rank lay muc tu pick_list khi nguon rong, repeat_for khi rank nguon rong;
  repeat_for co trong "thieu" khi CO MOT muc da xep chua tra loi. B50c: khong tinh cau show_if dang an.

GET /tra-loi?token=...  (chi bai cua chinh token do; k gui kem thi bo qua)
  -> {"name": "...", "job_title": "...", "level": "...", "factories": ["TMS", "DJVN"], "factory": "TMS,DJVN",
      "lang": "vi", "product": "chat_ai",             (factory: chuoi nguyen o DB cho ban build cu)
      "submitted_at": null | "2026-09-30T05:00:00+00:00",   (B50b: khac null -> giao dien hien man Cam on)
      "answers": [{"question_id": "A1-PHUT-NGAY", "item": "", "value": 30, "answered_at": "..."}, ...]}
  value tra ve dung dang da gui (so voi number/scale, id voi choice, list voi multi/pick_list/rank).

GET /xuat.csv?round_id=<tuy chon>   Authorization: Bearer <KHAOSAT_ADMIN_TOKEN>
  -> text/csv UTF-8 co BOM (Excel mo dung tieng Viet/Han); khong co token nguoi tra loi; o bat dau = + - @ co ' dau
     Cot: db.XUAT_COT (co product, submitted_at, value_num) + block, type.
GET /xuat.json?round_id=<tuy chon>  cung token -> {"so_dong": n, "rows": [...]}
  Khong co header -> 401; token sai -> 403; KHAOSAT_ADMIN_TOKEN chua dat -> 503.

--- Chuyen giao cho B47 (giao dien B46: Frontend/src/khaosat, build ra Frontend/dist-khaosat) -----------------
  * Build: `npm ci && npm run build:khaosat` trong Frontend/ (vite.khaosat.config.js). Dockerfile cua container khao
    sat can mot stage node chay dung lenh nay roi COPY Frontend/dist-khaosat vao image; KHONG dung chung
    `npm run build` / dist cua sun_frontend.
  * Phuc vu (B47, tao_app): mount StaticFiles(directory=".../dist-khaosat", html=True) SAU khi dang ky moi route API
    (app.mount("/", ...) dat truoc se nuot /cau-hoi, /tra-loi ...). Giao dien goi API bang duong dan TUONG DOI
    ("cau-hoi?..."), tai san cung tuong doi (base './') -> chay duoc ca o goc lan sau reverse proxy /khaosat/.
  * Link gui nguoi tra loi (B49b): <goc>/ (vong mo sau cung); <goc>/?k=<link_key> van chay. Token chi nam trong
    localStorage cua may do, khong nam tren URL.
"""
import csv
import hmac
import io
import logging
import math
import os
import unicodedata
from typing import Any, Optional

import psycopg2
import yaml
from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, field_validator
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from Khaosat import cau_hoi as ch
from Khaosat import db

ENV_ADMIN = "KHAOSAT_ADMIN_TOKEN"
ENV_RATE = "KHAOSAT_RATE_LIMIT"
ENV_DIST = "KHAOSAT_DIST"
DIST_MAC_DINH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Frontend", "dist-khaosat")
RATE_MAC_DINH = 300
MAX_TEXT = 2000
MAX_NAME = 200
# Excel/LibreOffice coi o bat dau bang cac ky tu nay la cong thuc -> "=HYPERLINK(...)" go vao o chu thanh link doc
_CONG_THUC = ("=", "+", "-", "@", "\t", "\r")
_DAO_CHIEU = dict.fromkeys(map(ord, "‭‮"))
# Chu Hangul filler / Braille blank la Lo/So (khong phai Cf) nhung hien thi trong — Kakao/Zalo dung de dat "ten trong"
_TRONG_KHONG_CF = frozenset("ㅤᅟᅠﾠ⠀")
# Body lon nhat: cau dai nhat la text 2000 ky tu (<= ~24 KB sau khi JSON escape emoji) -> 64 KB du rong;
# chan som thay vi de pydantic parse list 100k phan tu / chuoi 1 MB
MAX_BODY = 64 * 1024


class BoQueryLog(logging.Filter):
    """uvicorn.access ghi '%s - "%s %s HTTP/%s" %d' voi args[2] = duong dan KEM query -> token nguoi tra loi
    (GET /tra-loi?token=) va link_key nam trong log, ai doc duoc `docker logs` la lam tiep / sua bai nguoi khac.
    Cat query o args, giu nguyen duong dan + ma trang thai de van doc log duoc."""

    def filter(self, record):
        a = record.args
        if isinstance(a, tuple) and len(a) >= 3 and isinstance(a[2], str) and "?" in a[2]:
            record.args = a[:2] + (a[2].split("?", 1)[0],) + a[3:]
        return True


def gan_loc_log():
    """Gan BoQueryLog vao logger uvicorn.access (mot lan). Filter gan tren logger nen dictConfig cua uvicorn (chi
    thay handler) khong go mat."""
    lg = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, BoQueryLog) for f in lg.filters):
        lg.addFilter(BoQueryLog())
    return lg


class GioiHanBody:
    """ASGI middleware: Content-Length > MAX_BODY -> 413 ngay; khong co Content-Length (chunked) thi dem byte khi doc."""

    def __init__(self, app, max_bytes=MAX_BODY):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        cl = dict(scope.get("headers") or []).get(b"content-length")
        if cl is not None:
            try:
                qua = int(cl) > self.max_bytes
            except ValueError:
                qua = True
            if qua:
                return await JSONResponse({"detail": "body qua %d byte" % self.max_bytes}, 413)(scope, receive, send)
        tong = 0

        async def rx():
            nonlocal tong
            m = await receive()
            if m.get("type") == "http.request":
                tong += len(m.get("body") or b"")
                if tong > self.max_bytes:
                    # FastAPI de HTTPException tu request.body() di qua nguyen ven -> 413
                    raise HTTPException(413, "body qua %d byte" % self.max_bytes)
            return m
        return await self.app(scope, rx, send)


def _utf8_duoc(v):
    """JSON cho phep "\\ud800" (surrogate le) nhung Postgres UTF-8 tu choi -> 500. Chan ngay o body: 422."""
    if isinstance(v, str):
        try:
            v.encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("chuoi khong ma hoa UTF-8 duoc (surrogate le)")
    elif isinstance(v, list):
        for x in v:
            _utf8_duoc(x)
    elif isinstance(v, dict):
        for k, x in v.items():
            _utf8_duoc(k)
            _utf8_duoc(x)
    return v


class _Vao(BaseModel):
    @field_validator("*")
    @classmethod
    def _kiem_utf8(cls, v):
        return _utf8_duoc(v)


class NguoiVao(_Vao):
    k: str = ""
    name: str = ""
    job_title: str = ""
    level: str = ""
    # B49b: chon mot hoac ca hai nha may. None = ban build cu chi gui factory (chuoi) -> van nhan
    factories: Optional[list[str]] = None
    factory: str = ""
    lang: str = ""
    # B50: "" = product_default (mot san pham dang mo -> giao dien khong gui)
    product: str = ""


class TraLoiVao(_Vao):
    k: str = ""
    token: str = ""
    question_id: str = ""
    item: str = ""
    value: Any = None


class NopVao(_Vao):
    k: str = ""
    token: str = ""


def ten_hop_le(name):
    """Ten sau khi bo khoang trang dau/cuoi va ky tu dao chieu; None neu rong / chi ky tu vo hinh / qua dai / co NUL.
    Ky tu Cf (zero-width, BOM, ...) va ky tu "trong" khong phai Cf (Hangul filler, Braille blank) chi bo khi xet rong:
    "Kim‍Min", emoji ghep van giu nguyen khi luu."""
    name = name.translate(_DAO_CHIEU).strip()
    thay = "".join(c for c in name if unicodedata.category(c) != "Cf" and c not in _TRONG_KHONG_CF).strip()
    if not thay or len(name) > MAX_NAME or "\x00" in name:
        return None
    return name


def _nap_yaml():
    with open(ch.YAML_PATH, encoding="utf-8") as f:
        raw = f.read()
    loi = ch.check_raw(raw)
    if loi:
        raise RuntimeError("cau-hoi.yaml loi: %s" % "; ".join(loi[:10]))
    return yaml.safe_load(raw)


def _rate(rate_limit):
    if rate_limit is None:
        s = os.environ.get(ENV_RATE, "").strip()
        rate_limit = int(s) if s else RATE_MAC_DINH  # go sai -> ValueError luc khoi dong, khong lang im ve mac dinh
    if isinstance(rate_limit, bool) or not isinstance(rate_limit, int) or rate_limit < 1:
        raise RuntimeError("%s phai la so nguyen >= 1 (%r)" % (ENV_RATE, rate_limit))
    return "%d/minute" % rate_limit


def _ids(items):
    return [x["id"] for x in items or []]


def o_csv(v):
    """Mot o CSV: None -> rong; chuoi bat dau bang ky tu cong thuc -> them ' dau de Excel hien nguyen van."""
    if v is None:
        return ""
    s = v.isoformat() if hasattr(v, "isoformat") else str(v)
    return "'" + s if s.startswith(_CONG_THUC) else s


def tao_csv(rows, cot):
    """Bytes CSV co BOM UTF-8. csv.writer tu dat ngoac kep o co xuong dong -> mot cau tra loi van la mot ban ghi."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(cot)
    for r in rows:
        w.writerow([o_csv(r.get(c)) for c in cot])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def chuan_bi(q):
    """Ban sao cau YAML kem "_opts" = {id lua chon: value} (choice / multi / rank fixed) va "_excl" = id lua chon
    exclusive (B50c) de kiem nhanh."""
    q2 = dict(q)
    q2["_opts"] = {o["id"]: o.get("value") for o in q.get("options") or [] if isinstance(o, dict) and "id" in o}
    q2["_excl"] = {o["id"] for o in q.get("options") or [] if isinstance(o, dict) and "id" in o
                   and o.get("exclusive") is True}
    return q2


def _so(v):
    # bool la con cua int; nan/inf qua duoc JSON cua Python (NaN, Infinity) nhung lam hong so sanh / Postgres numeric.
    # int rat lon (vd 10**400) lam math.isfinite nem OverflowError -> coi la khong hop le (422), khong de thanh 500.
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return False
    try:
        return math.isfinite(v)
    except OverflowError:
        return False


def _ds_id(value, ten, toi_da=None, toi_thieu=1):
    """List id chuoi khong trung; sai -> ValueError. Kiem kieu phan tu truoc khi dung set(): [{"a": 1}] khong
    duoc thanh TypeError (500)."""
    if not isinstance(value, list):
        raise ValueError("%s can danh sach" % ten)
    if not all(isinstance(v, str) for v in value):
        raise ValueError("%s: phan tu phai la chuoi id" % ten)
    if len(value) < toi_thieu or (toi_da is not None and len(value) > toi_da):
        raise ValueError("%s can %d-%s phan tu" % (ten, toi_thieu, toi_da if toi_da is not None else "n"))
    if len(set(value)) != len(value):
        raise ValueError("%s trung phan tu" % ten)
    return value


def _doc_quyen(q, value):
    """B50c: lua chon exclusive ("Khong can", "Khong lo ngai gi") phai dung mot minh — cung luc "Khong lo ngai gi" va
    "Sai so" la cau tra loi mau thuan, bao cao khong dem duoc."""
    ex = [v for v in value if v in (q.get("_excl") or ())]
    if ex and len(value) > 1:
        raise ValueError("lua chon %s chi duoc chon mot minh" % ex[0])


def kiem_gia_tri(q, value, cho_phep=frozenset()):
    """(value_num, value_text) de luu, hoac ValueError -> 422. q: tu chuan_bi(). cho_phep: id duoc chon cua pick_list
    (muc cua vai tro) hoac cua rank lay muc tu pick_list (cau tra loi da luu cua cau nguon)."""
    t = q.get("type")
    opts = q.get("_opts") or {}
    if t == "number":
        if not _so(value) or not q["min"] <= value <= q["max"]:
            raise ValueError("number can so trong [%s, %s]" % (q.get("min"), q.get("max")))
        return value, None
    if t == "scale":
        if isinstance(value, bool) or not isinstance(value, int) or not q["min"] <= value <= q["max"]:
            raise ValueError("scale can so nguyen %s..%s" % (q.get("min"), q.get("max")))
        return value, None
    if t == "choice":
        if not isinstance(value, str) or value not in opts:
            raise ValueError("lua chon la: %r" % (value,))
        return opts[value], value
    if t == "multi":
        _ds_id(value, "multi")
        la = [v for v in value if v not in opts]
        if la:
            raise ValueError("lua chon la: %s" % la)
        _doc_quyen(q, value)
        return None, db.list_text(value)
    if t == "pick_list":
        # duoc bo trong: nguoi do khong phai tra loi cau nao trong danh sach
        _ds_id(value, "pick_list", toi_thieu=0)
        la = [v for v in value if v not in cho_phep]
        if la:
            raise ValueError("pick_list co muc khong thuoc vai tro nay: %s" % la)
        _doc_quyen(q, value)
        return None, db.list_text(value)
    if t == "rank":
        _ds_id(value, "rank", toi_da=q.get("max"))
        hop = opts if q.get("options_from") == "fixed" else cho_phep
        la = [v for v in value if v not in hop]
        if la:
            raise ValueError("rank co muc khong duoc chon: %s" % la)
        # B50c rank.min: B1 giu 2 cau thi chi bat xep 2 (min(min, so lua chon dang co)) — khong bat nguoi do chon them
        mn = q.get("min")
        if isinstance(mn, int) and not isinstance(mn, bool) and len(value) < min(mn, len(hop)):
            raise ValueError("rank can xep it nhat %d muc" % min(mn, len(hop)))
        return None, db.list_text(value)
    if t == "text":
        if not isinstance(value, str):
            raise ValueError("text can chuoi")
        if len(value) > MAX_TEXT:
            raise ValueError("text dai qua %d ky tu" % MAX_TEXT)
        # Postgres text khong nhan NUL -> se thanh 500
        if "\x00" in value:
            raise ValueError("text co ky tu NUL")
        if not value.strip() and q.get("required", True) is not False:
            raise ValueError("cau bat buoc, text rong")
        return None, value
    raise ValueError("kieu cau la %r" % (t,))


def _so_ra(v):
    """numeric cua Postgres ra Decimal: tra so nguyen neu tron (30 chu khong phai 30.0), khong thi float."""
    if v is None:
        return None
    f = float(v)
    return int(f) if f.is_integer() else f


def doc_gia_tri(q, value_num, value_text):
    """Nguoc cua kiem_gia_tri: tra lai dung dang giao dien da gui."""
    if q is None:
        return value_text if value_num is None else _so_ra(value_num)
    t = q.get("type")
    if t == "scale":
        return None if value_num is None else int(value_num)
    if t == "number":
        return _so_ra(value_num)
    if t in ("multi", "pick_list", "rank"):
        return db.doc_list(value_text)
    return value_text


def tao_app(data=None, dsn=None, rate_limit=None, dist=None):
    """data/dsn/rate_limit/dist chi truyen trong test; khi chay that lay tu cau-hoi.yaml / env."""
    gan_loc_log()
    if data is None:
        data = _nap_yaml()
    # Khong doi chieu docs/cau-hoi-theo-vai-tro.md o day: container B47 khong co docs/, test_khaosat_yaml da doi chieu
    loi = ch.validate(data)
    if loi:
        raise RuntimeError("cau-hoi.yaml khong hop le (%d loi): %s" % (len(loi), "; ".join(loi[:10])))
    meta = data["meta"]
    titles, levels = _ids(meta["job_titles"]), _ids(meta["levels"])
    factories = _ids(meta["factories"])
    # Chi san pham dang mo moi nhan bai / hoi cau; san pham tat (mes) chua co cau
    products = ch.active_products(data)
    pdef = ch.product_default(data)
    qmap = {q["id"]: chuan_bi(q) for q in data["questions"]}
    # Cau phu thuoc cua moi cau (xoa day chuyen): rank lay muc tu pick_list, repeat_for lap theo rank
    phu_thuoc = {}
    for q in data["questions"]:
        for k in ("options_from", "repeat_for"):
            if q.get(k) in qmap:
                phu_thuoc.setdefault(q[k], []).append(q["id"])
    # B50c: cau an theo dieu kien cua moi cau nguon (show_if.question -> [id cau an])
    an_theo = {}
    for q in data["questions"]:
        if isinstance(q.get("show_if"), dict):
            an_theo.setdefault(q["show_if"]["question"], []).append(q["id"])
    blocks = [b for b in meta["blocks"]]
    # {phut} o man gioi thieu: so phut cua to hop dai nhat (validate da chan bo cau > 600 s)
    phut = ch.so_phut(data)
    rl = _rate(rate_limit)

    app = FastAPI(title="Sun khao sat", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(GioiHanBody, max_bytes=MAX_BODY)

    @app.exception_handler(RequestValidationError)
    async def _loi_422(request, exc):
        # Handler mac dinh tra lai ca "input": input co surrogate le thi chinh luc render JSON nem -> 500.
        # Khong lap lai input (cung tranh doi lai 64 KB rac cho nguoi goi)
        def _sach(x):
            return str(x).encode("utf-8", "replace").decode("utf-8")
        return JSONResponse({"detail": [{"loc": [_sach(p) for p in e.get("loc", ())], "msg": _sach(e.get("msg")),
                                         "type": _sach(e.get("type"))} for e in exc.errors()]}, 422)
    # Limiter rieng (khong dung chung limiter cua sun_backend): bo dem trong bo nho cua chinh app nay
    lim = Limiter(key_func=get_remote_address)
    app.state.limiter = lim
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    def _conn():
        try:
            return db.connect(dsn)
        except db.ChuaCauHinh:
            raise HTTPException(503, "chua cau hinh %s" % db.ENV_DSN)
        except psycopg2.OperationalError:
            raise HTTPException(503, "khong noi duoc DB khao sat")

    def _vong(conn, k):
        if not k:
            # Link tron: vong mo sau cung. Detail rieng de giao dien bao "chua mo khao sat", khong bao "link sai"
            v = db.vong_mo_moi_nhat(conn)
            if v is None:
                raise HTTPException(403, "chua mo vong")
            return v
        v = db.vong_mo(conn, k)
        if v is None:
            raise HTTPException(403, "link khao sat sai hoac vong da dong")
        return v

    def _nguoi(conn, token):
        """Bai + vong cua bai. Vong lay theo token (khong theo k): nguoi dang lam do vong 1 van lam tiep sau khi mo
        vong 2; vong cua bai da dong thi 403 nhu truoc."""
        p = db.nguoi_theo_token(conn, token)
        if p is None:
            raise HTTPException(404, "khong co bai nay")
        if db.vong_theo_id_mo(conn, p["round_id"]) is None:
            raise HTTPException(403, "vong cua bai da dong")
        return p

    def _nha_may(body):
        """List nha may da kiem, sap theo thu tu YAML. Co factories thi dung factories (ca [] -> 422, khong lui ve
        factory); khong co thi ban build cu gui factory chuoi."""
        if body.factories is None:
            _can(body.factory in factories, "factory la")
            return [body.factory]
        ds = body.factories
        _can(1 <= len(ds) <= len(factories), "factories can 1-%d nha may" % len(factories))
        _can(len(set(ds)) == len(ds), "factories trung")
        _can(all(f in factories for f in ds), "factories la")
        return [f for f in factories if f in ds]

    def _can(ok, msg):
        if not ok:
            raise HTTPException(422, msg)

    def _chua_nop(p):
        if p.get("submitted_at") is not None:
            raise HTTPException(409, "da nop")

    def _san_pham(product):
        """"" -> san pham mac dinh; khong mo / khong co mac dinh (>= 2 dang mo, giao dien chua chon) -> 422."""
        product = product or pdef
        _can(product in products, "product la hoac chua mo")
        return product

    def _day_chuyen(conn, rid, q, moi):
        """Sau khi luu cau q (pick_list / rank) voi danh sach moi `moi`: xoa cau tra loi phu thuoc khong con hop le.
        rank lay muc tu q: co muc ngoai `moi` -> xoa ca rank (thu tu xep khong con dung nghia) va lan tiep xuong.
        repeat_for theo q: chi xoa o co item ngoai `moi` (muc van trong top giu nguyen cau tra loi)."""
        for did in phu_thuoc.get(q["id"], []):
            d = qmap[did]
            if d.get("repeat_for") == q["id"]:
                db.xoa(conn, rid, [did], giu_item=moi)
            elif d.get("options_from") == q["id"]:
                cu = db.lay(conn, rid, did)
                if cu is not None and not set(db.doc_list(cu.get("value_text"))) <= set(moi):
                    db.xoa(conn, rid, [did])
                    _day_chuyen(conn, rid, d, [])

    def _chon(q, value_text):
        """List id lua chon DA LUU cua cau nguon show_if (choice: [id]; multi: list; chua tra loi: [])."""
        if not value_text:
            return []
        return db.doc_list(value_text) if q.get("type") == "multi" else [value_text]

    def _day_chuyen_an(conn, rid, qid, value_text):
        """B50c: sau khi luu cau nguon qid (value_text moi; None = cau nguon vua bi xoa): cau show_if theo qid ma dieu
        kien thanh sai -> xoa, va lan tiep cac cau an theo chinh no (chuoi C8 -> C9 -> ...). Cung giao dich voi luu."""
        for did in an_theo.get(qid, []):
            if not ch.show_if_dung(qmap[did], _chon(qmap[qid], value_text)):
                db.xoa(conn, rid, [did])
                _day_chuyen_an(conn, rid, did, None)

    def _thieu(conn, p):
        """Id cau BAT BUOC chua co dap an cua bai p, theo thu tu hien thi (man xac nhan gui liet ke / nhay toi).
        Khong tinh la thieu (bo qua hop le, giao dien cung khong hoi):
          rank lay muc tu pick_list ma nguon chua luu / luu rong (khong co gi de xep);
          repeat_for ma cau rank nguon chua co muc nao; con co muc thi thieu khi CO MOT muc chua tra loi;
          cau show_if dang an (cau nguon chua tra loi hoac lua chon ngoai show_if.in — B50c).
        required: false khong tinh."""
        ans = db.bai_cua(conn, p["id"])
        co = {(a["question_id"], a["item"]) for a in ans}
        gia = {(a["question_id"], a["item"]): a.get("value_text") for a in ans}

        def muc_nguon(qid):
            return db.doc_list(gia.get((qid, "")))
        out = []
        for q in ch.danh_sach(data, p["job_title"], p["level"], p["product"], "vi"):
            if not q["required"]:
                continue
            si = q.get("show_if")
            if si and not ch.show_if_dung(q, _chon(qmap.get(si["question"]) or {}, gia.get((si["question"], "")))):
                continue
            rf = q.get("repeat_for")
            if rf:
                ms = muc_nguon(rf)
                if ms and any((q["id"], m) not in co for m in ms):
                    out.append(q["id"])
                continue
            if q["type"] == "rank" and q.get("options_from") not in (None, ch.FIXED) and not muc_nguon(
                    q["options_from"]):
                continue
            if (q["id"], "") not in co:
                out.append(q["id"])
        return out

    def _admin(request):
        tok = os.environ.get(ENV_ADMIN, "").strip()
        if not tok:
            raise HTTPException(503, "chua dat %s" % ENV_ADMIN)
        h = request.headers.get("authorization", "")
        if not h.lower().startswith("bearer ") or not h[7:].strip():
            raise HTTPException(401, "can Authorization: Bearer", headers={"WWW-Authenticate": "Bearer"})
        # compare_digest: so chuoi thuong dung o ky tu sai dau tien -> do thoi gian doan dan duoc token
        if not hmac.compare_digest(h[7:].strip().encode("utf-8"), tok.encode("utf-8")):
            raise HTTPException(403, "token quan tri sai")

    def _rows(round_id):
        conn = _conn()
        try:
            rows = db.xuat(conn, round_id)
        finally:
            conn.close()
        for r in rows:
            q = qmap.get(r.get("question_id"))
            r["block"] = q.get("block") if q else None
            r["type"] = q.get("type") if q else None
        return rows

    @app.get("/health")
    def health():
        return {"ok": True, "version": meta.get("version")}

    def _nhan3(items):
        return [{"id": x["id"], **{lang: x.get(lang) for lang in ch.LANGS}} for x in items]

    # Man 1 cua giao dien doi ngon ngu tai cho (chua co token) -> tra du ca 3 nhan mot lan
    danh_muc_body = {"langs": list(ch.LANGS), "job_titles": _nhan3(meta["job_titles"]),
                     "levels": _nhan3(meta["levels"]), "factories": _nhan3(meta["factories"]),
                     "products": [dict(x, active=True) for x in _nhan3(p for p in meta["products"]
                                                                        if p["id"] in products)],
                     "product_default": pdef,
                     # B50c: "{phut}" thay ngay o day — giao dien nhan chu da co so, khong phai tinh lai
                     "intro": ch.thay_phut({lang: meta["intro"].get(lang) for lang in ch.LANGS}, phut),
                     "gioi_thieu": ch.thay_phut(ch.gioi_thieu(data), phut)}

    @app.get("/danh-muc")
    @lim.limit(rl)
    def danh_muc(request: Request, k: str = ""):
        # van doi vong mo (B49b: link tron nen danh sach chuc vu khong con duoc che khi co vong mo — chu SP chon)
        conn = _conn()
        try:
            v = _vong(conn, k)
        finally:
            conn.close()
        # round_id: giao dien khoa localStorage theo vong (link tron khong co k de lam khoa)
        return {**danh_muc_body, "round_id": v["id"], "round": v["name"]}

    @app.get("/cau-hoi")
    @lim.limit(rl)
    def cau_hoi(request: Request, k: str = "", job_title: str = "", level: str = "", lang: str = "vi",
                product: str = ""):
        conn = _conn()
        try:
            _vong(conn, k)
        finally:
            conn.close()
        _can(job_title in titles, "job_title la")
        _can(level in levels, "level la")
        _can(lang in ch.LANGS, "lang la")
        product = _san_pham(product)
        n, giay = ch.count_for(job_title, level, product, data)
        return {"product": product, "lang": lang, "so_cau": n, "so_giay": giay,
                "blocks": [{"id": b["id"], "label": b.get(lang)} for b in blocks],
                "questions": ch.danh_sach(data, job_title, level, product, lang)}

    @app.post("/nguoi-tra-loi")
    @lim.limit(rl)
    def nguoi_tra_loi(request: Request, body: NguoiVao = Body(...)):
        conn = _conn()
        try:
            v = _vong(conn, body.k)
            name = ten_hop_le(body.name)
            _can(name is not None, "name rong, chi ky tu vo hinh, co NUL hoac dai qua %d" % MAX_NAME)
            _can(body.job_title in titles, "job_title la")
            _can(body.level in levels, "level la")
            nm = _nha_may(body)
            _can(body.lang in ch.LANGS, "lang la")
            product = _san_pham(body.product)
            token = db.them_nguoi(conn, v["id"], name, body.job_title, body.level, nm, body.lang, product)
            return {"token": token, "round": v["name"], "product": product}
        finally:
            conn.close()

    @app.post("/tra-loi")
    @lim.limit(rl)
    def tra_loi(request: Request, body: TraLoiVao = Body(...)):
        conn = _conn()
        try:
            p = _nguoi(conn, body.token)
            # B50b: bai da nop khong sua duoc -> 409 truoc khi xet cau (giao dien biet ngay la bai da khoa)
            _chua_nop(p)
            q = qmap.get(body.question_id)
            # cau cua san pham khac (bai chat_ai gui cau mes) cung la "khong thuoc" nguoi nay
            _can(q is not None and q.get("product") == p.get("product") and ch.visible(q, p["job_title"], p["level"]),
                 "cau khong thuoc vai tro nay")
            t = q.get("type")
            with db.giao_dich(conn, p["id"]) as khoa:
                # kiem lai SAU khi khoa: /nop chay chen giua lan doc p o tren va luc khoa
                _chua_nop(khoa)
                rf = q.get("repeat_for")
                if rf:
                    nguon = db.lay(conn, p["id"], rf)
                    _can(body.item and body.item in db.doc_list((nguon or {}).get("value_text")),
                         "item khong nam trong cac muc da xep o %s" % rf)
                else:
                    _can(body.item == "", "cau nay khong co item")
                si = q.get("show_if")
                if si:
                    # B50c: cau dang an (nguon chua tra loi / lua chon ngoai `in`) khong nhan dap an — doc nguon SAU
                    # khi khoa: hai request doi C8 va luu C9 song song khong lot C9 vao bai co C8 = Khong can
                    nguon = db.lay(conn, p["id"], si["question"])
                    _can(ch.show_if_dung(q, _chon(qmap[si["question"]], (nguon or {}).get("value_text"))),
                         "cau dang an (show_if %s)" % si["question"])
                cho_phep = set()
                if t == "pick_list":
                    cho_phep = {x["id"] for x in ch.items_for(data, p["job_title"], p["level"])}
                elif t == "rank" and q.get("options_from") != ch.FIXED:
                    # xep trong cac muc DA LUU cua cau nguon (chua luu B1 -> khong co gi de xep -> 422)
                    nguon = db.lay(conn, p["id"], q["options_from"])
                    cho_phep = set(db.doc_list((nguon or {}).get("value_text")))
                try:
                    num, text = kiem_gia_tri(q, body.value, cho_phep)
                except ValueError as e:
                    raise HTTPException(422, str(e))
                at = db.luu(conn, p["id"], q["id"], body.item, num, text)
                if t in ("pick_list", "rank"):
                    _day_chuyen(conn, p["id"], q, body.value)
                if q["id"] in an_theo:
                    _day_chuyen_an(conn, p["id"], q["id"], text)
            return {"ok": True, "question_id": q["id"], "item": body.item, "answered_at": at.isoformat()}
        finally:
            conn.close()

    @app.get("/tra-loi")
    @lim.limit(rl)
    def bai(request: Request, k: str = "", token: str = ""):
        # k van nhan trong query (ban build cu gui) nhung bo qua: vong lay theo token
        conn = _conn()
        try:
            p = _nguoi(conn, token)
            ans = db.bai_cua(conn, p["id"])
        finally:
            conn.close()
        # Hang cu chi mot nha may ("TMS") -> ["TMS"]; giu factory chuoi cho ban build cu
        return {"name": p["name"], "job_title": p["job_title"], "level": p["level"],
                "factories": [f for f in p["factory"].split(db.FACTORY_SEP) if f], "factory": p["factory"],
                "lang": p["lang"], "product": p["product"],
                "submitted_at": p["submitted_at"].isoformat() if p.get("submitted_at") else None,
                "answers": [{"question_id": a["question_id"], "item": a["item"],
                             "value": doc_gia_tri(qmap.get(a["question_id"]), a["value_num"], a["value_text"]),
                             "answered_at": a["answered_at"].isoformat()} for a in ans]}

    @app.post("/nop")
    @lim.limit(rl)
    def nop(request: Request, body: NopVao = Body(...)):
        # Thieu cau bat buoc van cho nop (giao dien da canh bao o man xac nhan); tra "thieu" de ghi nhan / hien lai.
        # Nop truoc roi moi tinh thieu: UPDATE cho /tra-loi dang khoa bai chay xong -> "thieu" khop dung bai da nop
        conn = _conn()
        try:
            p = _nguoi(conn, body.token)
            at = db.nop(conn, p["id"])
            thieu = _thieu(conn, p)
        finally:
            conn.close()
        return {"ok": True, "submitted_at": at.isoformat(), "thieu": thieu}

    @app.get("/xuat.csv")
    @lim.limit(rl)
    def xuat_csv(request: Request, round_id: int = None):
        _admin(request)
        cot = list(db.XUAT_COT) + ["block", "type"]
        return Response(tao_csv(_rows(round_id), cot), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="khaosat.csv"'})

    @app.get("/xuat.json")
    @lim.limit(rl)
    def xuat_json(request: Request, round_id: int = None):
        _admin(request)
        rows = _rows(round_id)
        return {"so_dong": len(rows), "rows": jsonable_encoder(rows)}

    # Mount SAU moi route: mount "/" khop moi duong, dat truoc thi nuot /cau-hoi, /tra-loi... thanh 404 file tinh.
    # Duong khong co file -> 404 (html=True chi tra index.html cho "/" va thu muc, khong gia lam SPA fallback).
    dist = dist or os.environ.get(ENV_DIST, "").strip() or DIST_MAC_DINH
    if os.path.isdir(dist):
        app.mount("/", StaticFiles(directory=dist, html=True), name="giao-dien")
    return app


app = tao_app()
