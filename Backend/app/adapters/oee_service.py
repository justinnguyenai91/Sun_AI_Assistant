"""
OEE / loss-time data service (adapter: "oee").

Combines four MES objects into loss-time and OEE views using the conventions
approved by the customer on 2026-08-21:
  - work-calendar/search        -> planned working minutes, grain process x date x shift
                                   (workTime already excludes rest time)
  - production/search-v2        -> LINE loss records (lossTime in SECONDS), grain workStation/process
  - loss-time/machine/search-v2 -> MACHINE loss records (lossTime in SECONDS), grain equipment
  - equipment-id/search-v2      -> machine master: equipment -> line / process
  - productionOrder/search      -> planQty theo planDate; tactTime (sec/unit) theo prodOrderNo
  - production-result/details/search (B08d, ScreenId PP01010101, displayType=actual,
                                   finalYn=Y, reflect=Y) -> tung luot quet o process cuoi:
                                   actualDate (= ngay san xuat, ca dem 00-06h VN thuoc ngay
                                   truoc), lineCode, prodOrderNo, serialQty, tactTime
  - process-defect/search-v2    -> defect qty (QC module) for Quality

Formulas (approved):
  OA  = (working - line_loss) / working
  OP  = sum(scan_qty * tactTime_PO / 60) / operating_minutes
  OQ  = (scan_qty - defect) / scan_qty
  OEE = OA * OP * OQ
B08d: san luong (actual_qty) = tong serialQty luot quet cuoi theo NGAY QUET (actualDate),
giong kho (fact_production_scan) — khong con dung actualQty cua lenh gan vao planDate
(lenh ke hoach 30/08 quet 02/09 truoc day bi don het vao 30/08 -> OP ngay lech). Tu 28/09
MES sua: displayType=actual loc from/to theo actualDate (displayType=plan loc theo planDate)
-> goi dung ky hoi, van loc lai actualDate phong thu (dong lech ngay chi dem vao log).
plan_qty van theo planDate; loi van theo defectDate.
Luot quet khong co tact -> OP cua nhom de trong (khong doan); du lieu quet / loi bi cat
-> OP/OQ de trong. OEE thang da dong so doc kho (B09), khong di duong nay.
Quyen MES can cho view oee: MD01010203, PP02030101, PP01010101, PP03020304.
Rules: machine loss is NOT added to line loss; working time is taken at process
grain (machine -> its process calendar; line -> per line x date x shift, deduped
across processes).

Views (fixed_params.view): loss_machine | loss_line | oee
Group dims supported: line, shift, equipment, process, month
"""
import math
import os
import re
import json
import time
import logging
import asyncio
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple


from . import auth_plan, data_notes, mes_gateway, mes_token, phan_trang
from .errors import MesAuthError, la_loi_cau_hinh, la_loi_token
from app.dw import gio_vn  # B61: 'hom nay' la ngay VN, may 113 chay UTC
from app.planner import chi_so  # B65-1: OA / OP / OQ / OEE mot nguon cho moi duong

logger = logging.getLogger(__name__)

# Token RIENG cua user do MES truyen sang (che do per-request). Dung ContextVar
# vi service la singleton dung chung cho moi request dang chay song song.
from contextvars import ContextVar
_REQ_TOKEN: ContextVar = ContextVar("mes_user_token", default=None)

CACHE_TTL = int(os.getenv("OEE_CACHE_TTL", "600"))
PAGE_SIZE = 500
SCREEN_IDS = {
    "/work-calendar/search": "MD01010203",
    "/loss-time/machine/search-v2": "PP04010201",
    "/production/search-v2": "PP02030101",
    "/equipment-id/search-v2": "MD01040102",
    "/productionOrder/search": "PP01010101",
    "/process-defect/search-v2": "PP03020304",
    "/production-result/details/search": "PP01010101",
}
SCAN_PATH = "/production-result/details/search"
# Tham do 27/09: endpoint tra data la LIST, khong co totalElements/totalPages; MES BO QUA page/size
# (size=5000 va size=1000 deu tra du 4.295 dong TMS 01..02/08) -> mot lan goi la du, khong bi cat.
# Tu 28/09 (MES sua theo de nghi chu SP) displayType=actual loc from/to theo actualDate: dieu phoi
# kiem TMS 03/08 -> 18.964 dong, actualDate toan 08-03, planDate 08-01/03/04/07.


# B09d3: nhom duoc tren kho. Ca (kho ghi ma, API ghi ten) va cong doan (lich theo cong doan chua doi chieu) -> API.
DW_LOSS_DIMS = frozenset(("line", "equipment", "month"))
# B09d4: bang gop OEE chi co line x ngay -> nhom ca (va moi chieu khac) di API.
DW_OEE_DIMS = frozenset(("line", "month", "date"))


class _Rows(list):
    """Danh sach ban ghi kem so trang bi cat (0 = du) de _load biet ma de trong OP/OQ."""
    truncated = 0


# B60: danh sach line san luong sat thuc te nam trong ontology.yaml (nghiep vu, chu SP doi thi sua yaml, khong sua ma).
_ONTOLOGY_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "ontology.yaml")
_LINE_TIN_CAY: Optional[Dict[str, frozenset]] = None


def _doc_line_tin_cay() -> Dict[str, frozenset]:
    """Doc khoa line_san_luong_sat_thuc_te MOT lan. Loi / sai kieu -> {} (moi line roi vao nhom 'lech gio' — ghi chu
    than trong hon, khong bao gio noi mot line la tin cay khi khong doc duoc danh sach)."""
    global _LINE_TIN_CAY
    if _LINE_TIN_CAY is None:
        out: Dict[str, frozenset] = {}
        try:
            import yaml
            with open(_ONTOLOGY_PATH, "r", encoding="utf-8") as f:
                doc = yaml.safe_load(f) or {}
            raw = doc.get("line_san_luong_sat_thuc_te") if isinstance(doc, dict) else None
            if not isinstance(raw, dict):
                raise ValueError("thieu khoa line_san_luong_sat_thuc_te")
            for fac, lines in raw.items():
                if not isinstance(fac, str) or not isinstance(lines, list):
                    continue
                out[fac.strip().upper()] = frozenset(
                    x.strip().upper() for x in lines if isinstance(x, str) and x.strip())
        except Exception as e:
            logger.warning("[OEE] khong doc duoc danh sach line san luong sat thuc te (%s) -> coi moi line la lech gio",
                           type(e).__name__)
            out = {}
        _LINE_TIN_CAY = out
    return _LINE_TIN_CAY


def _line_tin_cay(factory: Optional[str]) -> frozenset:
    """Line sat thuc te cua nha may. Chuan hoa qua factory_registry (TMS / FAC01_CLOUD -> FAC01) vi yaml khoa theo ma MES."""
    from app.planner.factory_registry import api_code

    return _doc_line_tin_cay().get(api_code(factory), frozenset())


def _op_vuot(v: Any) -> bool:
    # Chi so huu han that su > 100; bool / chuoi / NaN / inf khong phai so OP doc duoc -> khong ghi chu
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    return math.isfinite(v) and v > 100.0


def _ghi_chu_op_line(rows: List[Dict[str, Any]], factory: Optional[str]) -> None:
    """B60 — luat chu SP 07/10 (b)(c): OP > 100 % -> MOT ghi chu moi nhom line, khong doi so. Line sat thuc te: lech la
    hiem (co the su co he thong); line khac + moi line DJVN: lech gio do in tem / quet. Ghi chu khong neu so OP (so da
    co trong bang va trong ghi chu cu); nhieu dong cung line (theo ngay / thang) chi neu line mot lan."""
    tin = _line_tin_cay(factory)
    sat: List[str] = []
    khac: List[str] = []
    khac_khong_ro = False
    seen = set()
    for r in rows or []:
        if not isinstance(r, dict) or not _op_vuot(r.get("op_pct")):
            continue
        ln = r.get("line")
        code = ln.strip() if isinstance(ln, str) else ""
        if not code or code == "?":
            # Khong biet line -> khong the noi la line tin cay; van canh bao lech gio, khong bia ten line
            khac_khong_ro = True
            continue
        key = code.upper()
        if key in seen:
            continue
        seen.add(key)
        (sat if key in tin else khac).append(code)

    from app.planner.factory_registry import display_name

    fname = display_name(factory)

    def _ds(lines: List[str]) -> Tuple[str, str]:
        shown = ", ".join(lines[:5])
        more = len(lines) - 5
        return (shown + (" … (+%d line)" % more if more > 0 else ""),
                shown + (" … (+%d)" % more if more > 0 else ""))

    if sat:
        dv, dk = _ds(sat)
        data_notes.mark_note(
            "%s: line %s có OP vượt 100 %% — hiếm gặp ở line này, có thể do sự cố hệ thống khiến người dùng dồn quét "
            "kết quả vào một lúc. Số giữ nguyên." % (fname, dv),
            "%s: line %s has OP above 100 %% — rare on this line, possibly a system incident that made users scan "
            "results all at once. Figures kept as is." % (fname, dv),
            "%s: 라인 %s OP 100%% 초과 — 이 라인에서는 드문 경우로, 시스템 장애로 사용자가 실적을 한꺼번에 스캔했을 수 "
            "있습니다. 수치는 그대로 유지합니다." % (fname, dk),
            gop={"vai": "ly_do", "lines": list(sat),  # B98 (c): ly do gop vao dong "Số vô lý" cung line
                 "vi": "hiếm gặp ở line này, có thể do sự cố hệ thống khiến người dùng dồn quét kết quả vào một lúc",
                 "en": "rare on this line, possibly a system incident that made users scan results all at once",
                 "ko": "이 라인에서는 드문 경우로, 시스템 장애로 사용자가 실적을 한꺼번에 스캔했을 수 있습니다"})
    if khac or khac_khong_ro:
        if khac:
            dv, dk = _ds(khac)
            lv, le, lk = "line %s có OP" % dv, "line %s has OP" % dv, "라인 %s OP" % dk
        else:
            lv, le, lk = "có dòng OP", "some rows have OP", "일부 행 OP"
        data_notes.mark_note(
            "%s: %s vượt 100 %% — sản lượng có thể lệch giờ do in tem / quét kết quả trước hoặc sau giờ sản xuất "
            "thật. Số giữ nguyên." % (fname, lv),
            "%s: %s above 100 %% — output may be time-shifted because labels are printed / results scanned before "
            "or after the actual production time. Figures kept as is." % (fname, le),
            "%s: %s 100%% 초과 — 라벨 출력 / 실적 스캔을 실제 생산 시간 전후에 하여 생산량 시간이 어긋났을 수 "
            "있습니다. 수치는 그대로 유지합니다." % (fname, lk),
            gop={"vai": "ly_do", "lines": list(khac),  # rong (chi dong khong ro line) -> warnings() khong gop
                 "vi": "sản lượng có thể lệch giờ do in tem / quét kết quả trước hoặc sau giờ sản xuất thật",
                 "en": "output may be time-shifted because labels are printed / results scanned before or after the "
                       "actual production time",
                 "ko": "라벨 출력 / 실적 스캔을 실제 생산 시간 전후에 하여 생산량 시간이 어긋났을 수 있습니다"})


def _shift_norm(name: Optional[str]) -> str:
    """Treat 'SHIFT 1 ( 12h)' and 'SHIFT 1' as the same shift for reporting."""
    return (name or "?").split("(")[0].strip().upper()


def _month(d: Optional[str]) -> str:
    return str(d or "")[:7]


def _fmt_min(m: float, dec: str) -> str:
    """Phut lich cho ghi chu: 450.0 -> '450', 450.5 -> '450,5' (vi) / '450.5' (en)."""
    s = "%.1f" % m
    s = s[:-2] if s.endswith(".0") else s
    return s.replace(".", dec)


def _tron2(v: Optional[float]) -> Optional[float]:
    return round(v, 2) if v is not None else None


def _am_vi_en(g: str, chi: str, v: Optional[float], phan: List[Tuple[str, str, float]],
              ds: List[Tuple[str, str]]) -> None:
    """B65-1 vong sua (luat 5): OA / OQ tinh tu lich / phut dung / san luong / loi AM van hien so; them mot cau
    neu dung phan am de ghi chu. phan = [(ten vi, ten en, gia tri)]; chi cac phan < 0 duoc neu."""
    am = [(tv, te, x) for tv, te, x in phan if x < 0]
    if v is None or not am:
        return
    s = ("%.2f" % v)
    ds.append(("%s %s %s%% — %s" % (g, chi, s.replace(".", ","), ", ".join(
                  "%s âm (%s)" % (tv, _fmt_min(x, ",")) for tv, _, x in am)),
               "%s %s %s%% — %s" % (g, chi, s, ", ".join(
                  "negative %s (%s)" % (te, _fmt_min(x, ".")) for _, te, x in am))))


def _ghi_chu_am(ds: List[Tuple[str, str]]) -> None:
    """Gop cac nhom co OA / OQ tinh tu so am thanh MOT ghi chu "Số vô lý", toi da 5 nhom nhu over_groups."""
    if not ds:
        return
    more = len(ds) - 5
    tv = "; ".join(v for v, _ in ds[:5]) + (" … (+%d nhóm)" % more if more > 0 else "")
    te = "; ".join(e for _, e in ds[:5]) + (" … (+%d groups)" % more if more > 0 else "")
    data_notes.mark_note("Số vô lý: %s; số giữ nguyên, kiểm tra lịch làm việc / dữ liệu dừng, sản lượng." % tv,
                         "Implausible figure: %s; figures kept as is, check the work calendar / stop and "
                         "output data." % te)


def _num(v: Any) -> Optional[float]:
    """So duong hoac None: tact 0 / rong / chuoi rac khong duoc coi la tact that."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f > 0 else None


# Luat chu SP 20/09 (kho-du-lieu-MES.md): doan dung am hoac dai hon 24 gio la loi he thong MES -> loai khoi bao cao.
# Cung nguong voi kho (core_40_loss.sql is_valid): dung 0 va dung 86400 giay VAN hop le.
_LOSS_MAX_SEC = 86400.0


def _loss_sec_ok(v: Any) -> Optional[float]:
    """lossTime (giay) hop le -> float; am, > 24 gio, rong, rac, bool, NaN/inf -> None.
    Truoc day None/rong bi tinh 0 phut va van +1 loss_count; kho coi NULL la khong hop le -> giong kho."""
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v.strip() if isinstance(v, str) else v)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(f) or f < 0 or f > _LOSS_MAX_SEC:
        return None
    return f


def _loss_raw(v: Any) -> Optional[float]:
    """So doc duoc cua mot doan bi loai (de cong phut vao ghi chu); rong / rac / NaN / inf -> None (khong cong)."""
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v.strip() if isinstance(v, str) else v)
    except (TypeError, ValueError, OverflowError):
        return None
    return f if math.isfinite(f) else None


def _ghi_chu_loss_bad(data: Dict[str, Any], scope: str, factory: str) -> None:
    """Ghi chu so doan dung bi loai cua DUNG scope dang hoi (dung may / dung line khong cong chung, luat chu SP).
    Goi o execute sau moi lan _load nen van con khi _fetch_all tra tu cache."""
    n, mins = (data.get("loss_bad") or {}).get(scope, (0, 0.0))
    if not n:
        return
    from app.planner.factory_registry import display_name
    fname = display_name(factory)
    kind_vi, kind_en = (("dừng máy", "machine stops") if scope == "machine"
                        else ("dừng line (sản xuất)", "line (production) stops"))
    data_notes.mark_note(
        "%s: %s — Đã loại %d đoạn dừng không hợp lệ (âm hoặc dài hơn 24 giờ, %s phút)."
        % (fname, kind_vi, n, _fmt_min(mins, ",")),
        "%s: %s — Excluded %d invalid stop segment(s) (negative or longer than 24 hours, %s min)."
        % (fname, kind_en, n, _fmt_min(mins, ".")))


# Chuoi so luong chi nhan dang thap phan ASCII tron: float() cua Python con doc '1e3', '1_000',
# chu so Unicode ('٥') -> doan so, trai luat "khong doan"
_QTY_RE = re.compile(r"[+-]?[0-9]+(\.[0-9]+)?")


def _qty(v: Any) -> Optional[float]:
    """So luong luot quet: so / chuoi so ('5', ' 5 ', '5.0') -> float; bool, rong, rac, NaN/inf, qua lon -> None."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, str):
        v = v.strip()
        if not _QTY_RE.fullmatch(v):
            return None
    elif not isinstance(v, (int, float)):
        return None
    try:
        f = float(v)
    except (OverflowError, ValueError):
        return None  # vd so nguyen 10**400
    return f if math.isfinite(f) else None


class OeeService:
    def __init__(self) -> None:
        self._cache: Dict[Tuple, Tuple[float, Any]] = {}
        try:
            self._base_urls = json.loads(os.getenv("MES_FACTORY_BASE_URLS") or "{}")
        except Exception:
            self._base_urls = {}
        try:
            self._defaults = json.loads(os.getenv("MES_FACTORY_DEFAULT_PARAMS") or "{}")
        except Exception:
            self._defaults = {}
        self._prefix = os.getenv("EXTERNAL_API_PREFIX", "/api/rest/v1")
        self._token = mes_token.dich_vu_token("oee", os.getenv("OEE_API_TOKEN") or os.getenv("EXTERNAL_API_TOKEN") or "")
        self._feature_code = os.getenv("OEE_FEATURE_CODE", "user.get")

    # ------------------------------------------------------------------ HTTP
    def _headers(self, path: str, token: Optional[str] = None) -> Dict[str, str]:
        return {
            "Authorization": mes_token.bearer(token, _REQ_TOKEN.get(), self._token),  # B10f: khong "Bearer Bearer"
            "FeatureCode": self._feature_code,
            "Feature-Code": self._feature_code,
            "ScreenId": SCREEN_IDS.get(path, "PP01010101"),
            "Accept": "application/json",
            "Referer": "http://113.161.32.179:9080/",
            "User-Agent": "Mozilla/5.0 (sun-mes-assistant)",
        }

    async def _fetch_all(self, factory: str, path: str, params: Dict[str, Any], token: Optional[str] = None) -> List[dict]:
        # Token khac nhau = pham vi quyen khac nhau -> khong duoc dung chung cache.
        # BAI 41 SUA: dung header TRUOC khi tra cache — token nguoi hoi co gui ma hong -> TokenHong, KHONG bao gio doc /
        # ghi cache khoa "-" (khoa "-" chi cua token dich vu khi nguoi hoi khong gui token). Khoa tinh tu token DA chuan
        # hoa ma header dung ("Bearer\tTOK-A" -> khoa cua TOK-A), cung thu tu ung vien voi mes_token.bearer.
        headers = self._headers(path, token)
        _eff = token if not mes_token.rong(token) else _REQ_TOKEN.get()
        _eff = mes_token.clean(_eff) if isinstance(_eff, str) else None  # hong da nem TokenHong o _headers
        _tok = auth_plan.khoa_token(_eff)  # B62x: token so / dict / surrogate le -> "-", khong van
        key = (factory, path, json.dumps(params, sort_keys=True), _tok)
        now = time.time()
        hit = self._cache.get(key)
        if hit and now - hit[0] < CACHE_TTL:
            data_notes.mark_fetch(hit[0])
            data_notes.mark_origin(data_notes.ORIGIN_API)
            if len(hit) > 2 and hit[2]:
                data_notes.mark_truncated(path, max(1, int(hit[2])), None,
                                          hit[3] if len(hit) > 3 else data_notes.REASON_CAP)
            return hit[1]
        base = (self._base_urls.get(factory.upper()) or os.getenv("EXTERNAL_API_BASE_URL") or "").rstrip("/")
        url = f"{base}{self._prefix}{path}"
        items: List[dict] = _Rows()
        max_pages = phan_trang.doc_tran_trang(os.getenv("MES_MAX_PAGES"))
        page = 0
        truncated = 0
        reason = data_notes.REASON_CAP
        tong = None  # B72b: totalPages lon nhat da doc o cac trang truoc
        while True:
            q = {**params, "page": page, "size": PAGE_SIZE}
            resp = await mes_gateway.request("GET", url, params=q, headers=headers, timeout=120)
            if resp.status_code in (401, 403, 601):
                raise mes_gateway.loi_quyen(resp, path)  # B93d: khong mang than MES vao thong diep loi
            if not 200 <= resp.status_code < 300:
                # B93b: MES/may B tra 404/5xx/599 -> HTTPStatusError co ma + URL (bo query) -> app.py tra cau B93
                # "MES chua tra duoc du lieu (loi N)" (truoc day 5xx thanh ConnectError -> cau "khong ket noi duoc",
                # giu cau do cho loi mang / timeout that). Trang sau loi cung nem: khong tra nua bang.
                logger.warning("[OEE] %s factory=%s trang %d: MES tra %d", path, factory, page, resp.status_code)
                raise mes_gateway.loi_http(resp.status_code, url, "GET", "MES %s tra ma %d" % (path, resp.status_code))
            d = resp.json()
            if isinstance(d, dict) and "data" not in d and "content" not in d:
                # B72b: body vo ngoai cung o trang giua ma cac trang truoc da bao con trang sau -> cat + ghi chu
                tong = phan_trang.doc_tong_nho(tong, d)
                if page > 0 and phan_trang.cat_giua(page, d, tong):
                    logger.warning("[OEE] %s factory=%s: trang %d body vo, tong trang da biet %d -> cat", path, factory, page, tong)
                    truncated = page + 1
                    reason = data_notes.REASON_UNREADABLE
                    data_notes.mark_truncated(path, page + 1, tong, data_notes.REASON_UNREADABLE)
                    break
                # Body la (vd {"status": ..., "message": ...}) khong phai ban ghi: truoc day bi nhet vao
                # danh sach nhu mot dong -> _load doc ra rong / sai am tham
                logger.warning("[OEE] %s factory=%s: body khong co data/content (khoa: %s) -> 0 dong",
                               path, factory, sorted(d)[:8])
                break
            data = d.get("data", d) if isinstance(d, dict) else d
            if data is None or (isinstance(data, list) and not data):
                # {"data": null} / []: MES khong co du lieu, khong phai mot ban ghi None. B72b: nhung neu cac
                # trang truoc da bao con trang sau thi day la trang hong giua chung -> cat + ghi chu
                if phan_trang.cat_giua(page, data, tong):
                    logger.warning("[OEE] %s factory=%s: trang %d rong, tong trang da biet %d -> cat",
                                   path, factory, page, tong)
                    truncated = page + 1
                    reason = data_notes.REASON_UNREADABLE
                    data_notes.mark_truncated(path, page + 1, tong, data_notes.REASON_UNREADABLE)
                break
            if isinstance(data, list):
                # Phan tu khong phai dict lam _load vang AttributeError o .get()
                items.extend(x for x in data if isinstance(x, dict))
                break
            content = data.get("content") if isinstance(data, dict) else None
            if not isinstance(content, list):
                tong = phan_trang.doc_tong_nho(tong, data)  # vo mang tp lon hon thi lay so do
                if phan_trang.cat_giua(page, data, tong):
                    # B72: vo trang giua chung (totalPages cho biet con trang sau) -> cat, khong tra nhu du
                    logger.warning("[OEE] %s factory=%s: trang %d la vo, totalPages cho biet con trang sau -> cat",
                                   path, factory, page)
                    truncated = page + 1
                    reason = data_notes.REASON_UNREADABLE
                    data_notes.mark_truncated(path, page + 1, tong, data_notes.REASON_UNREADABLE)
                    break
                # Bo han nhanh "ban ghi don trong data" (B08e1 vong 3): ca 7 endpoint OEE deu tra list hoac
                # trang co content; con vo trang ({}, {"totalPages": 0}, {"content": null}...) thi khong
                # phan biet duoc voi ban ghi -> nhet vao la scan_rows = 1, OP 0% gia + ghi chu "bo 1/1" sai
                logger.warning("[OEE] %s factory=%s: data khong co content dang list (%s) -> 0 dong",
                               path, factory, sorted(data)[:8] if isinstance(data, dict) else type(data).__name__)
                break
            items.extend(x for x in content if isinstance(x, dict))
            tp = phan_trang.doc_tong_trang(data.get("totalPages"))
            so = sum(1 for x in content if isinstance(x, dict))
            # B72b: trang rong khong mang totalPages thi dung tong da nho o trang truoc (trang co dong: giu luat cu)
            tong = phan_trang.doc_tong_nho(tong, data)
            if so == 0:
                tp = tong
            b = phan_trang.buoc_tiep(page, tp, so, max_pages, PAGE_SIZE)
            if b == "het":
                break
            if b == "tiep":
                page += 1
                continue
            if b == "tran":
                logger.warning("[OEE] %s: page cap %d hit, result truncated", path, max_pages)
                truncated = max_pages
                reason = data_notes.REASON_CAP
                data_notes.mark_truncated(path, max_pages, tp)
                break
            logger.warning("[OEE] %s factory=%s: khong doc duoc totalPages, trang day (%d dong) -> cat",
                           path, factory, so)
            truncated = page + 1
            reason = data_notes.REASON_UNREADABLE
            data_notes.mark_truncated(path, page + 1, tp, data_notes.REASON_UNREADABLE)
            break
        items.truncated = truncated
        self._cache[key] = (now, items, truncated, reason)
        logger.info(f"[OEE] {path} factory={factory} -> {len(items)} records")
        return items

    async def lich_hom_nay(self, factory: str, ngay_sx: Any, token: Optional[str] = None,
                       bao_loi: bool = False) -> Optional[Dict[str, Any]]:
        """B65-3: lich ca cua MOT ngay SX (lich_ca.doan_tu_api) cho du bao cuoi ca. Mot luot /work-calendar/search
        (from = to = ngay SX); cache cua _fetch_all khoa theo tham so nen ngay khac la khoa khac.
        Loi MES / thieu quyen MD01010203 / ngay rac -> None (nguoi goi noi ly do, khong du bao).
        bao_loi=True (B75, chi _nhip_cho_bang): MES loi -> {"_loi": "mes"}, MesAuthError -> {"_loi": "quyen"}
        thay cho None, de moc nhip ghi dung ly do; mac dinh False giu nguyen hanh vi cu."""
        from app.ai import lich_ca
        from app.planner.factory_registry import api_code

        d = lich_ca.doc_ngay(ngay_sx)
        if d is None or not factory:
            return None
        fdef = self._defaults.get(str(factory).upper()) or {}
        mes_code = api_code(factory)
        common = {"factoryCode": mes_code, "factoryPks": fdef.get("factoryPks") or f"{mes_code}-6"}
        try:
            items = await self._fetch_all(factory, "/work-calendar/search",
                                          {**common, "from": d.isoformat(), "to": d.isoformat()}, token=token)
        except MesAuthError as e:
            # B62d: luong phu nen khong nem lai, chi ghi nhan token hay quyen de van hanh phan biet
            # B77: token het han / hong (la_loi_token: TokenHong, 401/601) != thieu quyen (403) -> ghi chu dung ly do
            # B82: 601 do FeatureCode / cau hinh Sun (la_loi_cau_hinh) KHONG phai token het han -> "mes" (loi he thong)
            _ld = "mes" if la_loi_cau_hinh(e) else ("token" if la_loi_token(e) else "quyen")
            logger.info("[LichCa] %s: MES tu choi (%s)", factory, _ld)
            return {"_loi": _ld} if bao_loi else None
        except Exception as e:  # noqa: BLE001 — du bao la phan phu, MES loi thi bo
            logger.warning("[LichCa] %s: khong lay duoc lich ca (%s)", factory, type(e).__name__)
            return {"_loi": "mes"} if bao_loi else None
        return lich_ca.doan_tu_api(list(items or []), d)

    # ------------------------------------------------------------------ loading
    async def _load(self, factory: str, date_from: str, date_to: str, need_scan: bool = True) -> Dict[str, Any]:
        fdef = self._defaults.get(factory.upper()) or {}
        # factory = routing key (TMS/FAC01_PROD/...); MES chỉ hiểu mã gốc FAC01/DJVN1.
        from app.planner.factory_registry import api_code
        mes_code = api_code(factory)
        fpks = fdef.get("factoryPks") or f"{mes_code}-6"
        common = {"factoryCode": mes_code, "factoryPks": fpks}
        rng = {"from": date_from, "to": date_to}
        d_from, d_to = str(date_from)[:10], str(date_to)[:10]

        async def _no_scan():
            return _Rows()

        # Luot quet nang (~1,5 KB/dong, khong phan trang) -> chi tai khi view oee can san luong
        scan_call = (self._fetch_all(factory, SCAN_PATH,
                                     {**common, "from": d_from, "to": d_to, "displayType": "actual",
                                      "finalYn": "Y", "reflect": "Y", "state": "RUNNING"})
                     if need_scan else _no_scan())
        cal, loss_line, loss_mc, equip, po, pdef, scan = await asyncio.gather(
            self._fetch_all(factory, "/work-calendar/search", {**common, **rng}),
            self._fetch_all(factory, "/production/search-v2", {**common, **rng}),
            self._fetch_all(factory, "/loss-time/machine/search-v2", {**common, **rng}),
            self._fetch_all(factory, "/equipment-id/search-v2", {**common, "state": "RUNNING"}),
            # factoryCode phai la MA MES (FAC01/DJVN1) nhu cac loi goi khac.
            # Dung khoa dinh tuyen (TMS/FAC01_CLOUD) o day khien MES tra ve 0 lenh
            # san xuat -> OP/OQ/OEE deu rong trong khi OA van co, rat kho phat hien.
            self._fetch_all(factory, "/productionOrder/search",
                            {**common, "factoryPk": fpks, "state": "RUNNING", **rng}),
            self._fetch_all(factory, "/process-defect/search-v2", {**common, **rng}),
            scan_call,
        )

        proc_line: Dict[str, str] = {}
        # calendar segments -> (process, date, shift) minutes (segments within a shift add up)
        cal_proc: Dict[Tuple[str, str, str], float] = defaultdict(float)
        cal_thieu = 0
        cal_tong = 0
        for it in cal:
            for s in it.get("workCalendarSummaryItem") or []:
                p = s.get("process") or {}
                pc = p.get("code")
                ln = (p.get("line") or {}).get("code")
                if pc and ln:
                    proc_line[pc] = ln
                if pc:
                    sh = _shift_norm((s.get("shift") or {}).get("name"))
                    m = chi_so.so(s.get("workTime"))
                    cal_tong += 1
                    if m is None:
                        cal_thieu += 1
                    else:
                        cal_proc[(pc, s.get("workDate") or "", sh)] += m

        eq_info: Dict[str, Tuple[Any, Any, Any]] = {}
        for e in equip:
            eq_info[e.get("code")] = (
                e.get("name"),
                (e.get("equipmentLine") or {}).get("code"),
                (e.get("equipmentProcess") or {}).get("code"),
            )

        # Doan dung khong hop le dem theo scope (production = dung line, machine = dung may): bo truoc moi buoc khac
        # (ke ca proc_line) de nhom chi co doan sai khong hien thanh dong 0 phut gia, giong kho (bad_* tach rieng)
        loss_bad = {"production": [0, 0.0], "machine": [0, 0.0]}

        def _bad(scope: str, raw: Any) -> None:
            loss_bad[scope][0] += 1
            f = _loss_raw(raw)
            if f is not None:
                loss_bad[scope][1] += f / 60.0

        line_loss = []
        for it in loss_line:
            sec = _loss_sec_ok(it.get("lossTime"))
            if sec is None:
                _bad("production", it.get("lossTime"))
                continue
            p = ((it.get("workStation") or {}).get("process") or {})
            pc = p.get("code")
            ln = (p.get("line") or {}).get("code") or proc_line.get(pc) or "?"
            if pc and ln != "?":
                proc_line.setdefault(pc, ln)
            lc = it.get("lossCause") or {}
            lm = lc.get("lossMaster") or {}
            line_loss.append({
                "line": ln, "process": pc, "date": it.get("lossDate") or "",
                "shift": _shift_norm((it.get("shift") or {}).get("name")),
                "minutes": sec / 60.0,
                "productive": (lc.get("productivity") == "Y"),
                "classification": (lm.get("classification") or {}).get("name"),
                "loss_cls": (lm.get("lossCls") or {}).get("name"),
                "reason": it.get("reason"),
            })

        mc_loss = []
        for it in loss_mc:
            sec = _loss_sec_ok(it.get("lossTime"))
            if sec is None:
                _bad("machine", it.get("lossTime"))
                continue
            e = it.get("equipmentID") or {}
            code = e.get("code")
            name, ln, pc = eq_info.get(code, (e.get("name"), None, None))
            if not pc:
                pc = ((e.get("equipmentWorkStation") or {}).get("process") or {}).get("code")
            if not ln:
                ln = proc_line.get(pc)
            mc_loss.append({
                "equipment": code, "equipment_name": name or e.get("name"), "line": ln or "?", "process": pc,
                "date": it.get("lossDate") or "", "shift": _shift_norm((it.get("shift") or {}).get("name")),
                "minutes": sec / 60.0,
            })
        for scope, (n, m) in loss_bad.items():
            if n:
                logger.warning("[OEE] %s %s..%s: loai %d doan dung %s khong hop le (am / > 24h / khong doc duoc,"
                               " %.1f phut)", factory, d_from, d_to, n, scope, m)

        # Lenh chi con cho ke hoach (theo planDate) va tact theo so lenh
        po_rows = []
        po_thieu = 0
        po_tong = 0
        po_tact: Dict[str, float] = {}
        for r in po:
            p = chi_so.so(r.get("planQty"))
            po_tong += 1
            if p is None:
                po_thieu += 1
            po_rows.append({
                "line": (r.get("line") or {}).get("code") or "?", "date": r.get("planDate") or "",
                "plan": p,
            })
            t = _num(r.get("tactTime"))
            if r.get("prodOrderNo") and t:
                po_tact[str(r.get("prodOrderNo"))] = t

        # San luong theo ngay quet. MES da loc actualDate (28/09); van loc lai phong thu: neu MES quay
        # ve loc planDate thi so ngay se lech am tham -> dem dong lech vao log, khong tinh
        scans = []
        off_range = 0
        bad_qty = 0
        valid = 0  # mau so ghi chu: chi dong da qua loc finalYn / huy, khong phai moi dong MES tra
        for r in scan:
            if str(r.get("finalYn") or "Y").upper() != "Y":
                continue  # MES da loc finalYn=Y; giu de khong dem tram giua neu tham so bi bo qua
            if r.get("cancelReason") or r.get("cancelDetail"):
                continue  # kho bo luot huy (i_cancel_time) -> bo theo cung luat
            valid += 1
            d = str(r.get("actualDate") or "")[:10]
            if not d or not (d_from <= d <= d_to):
                off_range += 1
                continue
            # Cong nguyen so MES nhu kho (sum qty), khong loc am / 0; so khong doc duoc thi dem ra
            # ghi chu chu khong lang le tinh 0
            q = _qty(r.get("serialQty"))
            if q is None:
                bad_qty += 1
                continue
            po_no = str(r.get("prodOrderNo") or "")
            # Tact cua DUNG lenh: uu tien productionOrder; lenh ngoai khoang ke hoach thi MES da
            # tra san tactTime cua lenh trong chinh dong quet (khong can goi them)
            t = po_tact.get(po_no) or _num(r.get("tactTime"))
            scans.append({"line": r.get("lineCode") or "?", "date": d, "po": po_no, "qty": q,
                          "ideal_minutes": q * t / 60.0 if t else 0.0, "no_tact_qty": 0.0 if t else q})
        # Neu ten nha may: hoi hai nha may trong mot cau thi nguoi doc phai biet ghi chu cua ben nao
        from app.planner.factory_registry import display_name
        fname = display_name(factory)
        if off_range:
            logger.warning("[OEE] %s %s..%s: %d/%d luot quet actualDate ngoai ky (MES khong loc theo ngay quet?)"
                           " -> bo", factory, d_from, d_to, off_range, valid)
            data_notes.mark_note(
                "%s: Đã bỏ %d/%d lượt quét có ngày quét ngoài kỳ hỏi (MES có thể không lọc theo ngày quét)."
                % (fname, off_range, valid),
                "%s: Dropped %d/%d scans dated outside the requested period (the MES may not be filtering by "
                "scan date)." % (fname, off_range, valid))
        if bad_qty:
            logger.warning("[OEE] %s %s..%s: %d luot quet serialQty khong doc duoc -> bo",
                           factory, d_from, d_to, bad_qty)
            data_notes.mark_note("%s: %d lượt quét có số lượng không đọc được, không tính." % (fname, bad_qty),
                                 "%s: %d scans have an unreadable quantity and were not counted." % (fname, bad_qty))

        if cal_thieu:
            logger.warning("[OEE] %s %s..%s: %d/%d doan lich khong co thoi luong doc duoc -> bo",
                           factory, d_from, d_to, cal_thieu, cal_tong)
            data_notes.mark_note("%s: %d/%d đoạn lịch làm việc không có thời lượng đọc được, không tính." % (fname, cal_thieu, cal_tong),
                                 "%s: %d/%d work calendar segments have no readable duration and were not counted." % (fname, cal_thieu, cal_tong))
        if po_thieu:
            logger.warning("[OEE] %s %s..%s: %d/%d lenh san xuat thieu so ke hoach -> bo",
                           factory, d_from, d_to, po_thieu, po_tong)
            data_notes.mark_note("%s: %d/%d lệnh sản xuất thiếu số kế hoạch, không tính." % (fname, po_thieu, po_tong),
                                 "%s: %d/%d production orders lack a readable plan quantity and were not counted." % (fname, po_thieu, po_tong))

        defects = []
        for rec in pdef:
            x = rec.get("processDefect") or {}
            ln = (((x.get("workStation") or {}).get("process") or {}).get("line") or {}).get("code") or "?"
            q = x.get("defectQty")
            defects.append({"line": ln, "date": x.get("defectDate") or "",
                            "qty": float(q) if isinstance(q, (int, float)) else 1.0})

        return {"cal_proc": cal_proc, "proc_line": proc_line, "line_loss": line_loss, "mc_loss": mc_loss,
                "cal_thieu": (cal_thieu, cal_tong),
                "po_thieu": (po_thieu, po_tong),
                "po": po_rows, "defects": defects, "scans": scans, "scan_off_range": off_range,
                "scan_rows": len(scan),
                "loss_bad": {k: (v[0], v[1]) for k, v in loss_bad.items()},
                "scan_truncated": bool(getattr(scan, "truncated", 0)),
                "defect_truncated": bool(getattr(pdef, "truncated", 0))}

    # ------------------------------------------------------------------ B09d3: kho
    async def _load_dw(self, plan: Dict[str, Any], factory: str, date_from: str, date_to: str, view: str,
                       dims: List[str]) -> Optional[Dict[str, Any]]:
        """Dung may / dung line tu kho (facts_daily_loss + fact_work_calendar) khi [from, to] nam tron trong thang
        lich da dong. Tra dung dict cua _load (cal_proc, proc_line, line_loss, mc_loss) de _view_loss_* chay nhu voi
        API; None = khong du dieu kien / kho loi / kho thieu thang -> _load (API).

        Cong chung voi lenh SX / loi (B09d1, B09d2): DW_READ_ENABLED, thang da dong, supply_service._dw_checked
        (token dung nha may, routing production). Moi lan mot scope: loss_machine -> 'machine', loss_line ->
        'production'; khong bao gio cong hai scope. Nhom theo ca / cong doan -> API: ca cua kho la ma, API la ten,
        va lich theo cong doan cua kho chua doi chieu voi API."""
        from datetime import date as _date, datetime as _dt

        if not set(dims) <= DW_LOSS_DIMS:
            return None
        routing = (plan.get("filters") or {}).get("factoryCode")
        if not isinstance(routing, str) or not routing.strip():
            return None
        try:
            d_from = _date.fromisoformat(str(date_from or "")[:10])
            d_to = _date.fromisoformat(str(date_to or "")[:10])
        except ValueError:
            return None
        if d_from > d_to:
            return None
        from . import dw_reader

        if not dw_reader.enabled():
            return None
        # Loc som theo dong ho: thang chua qua het thi chac chan mo -> API, khoi kiem token
        now = gio_vn.bay_gio()
        if not all(gio_vn.thang_da_qua(m, now) for m in dw_reader.months_between(d_from, d_to)):
            return None
        scope = "machine" if view == "loss_machine" else "production"

        async def period(code: str, _month: str):
            return await dw_reader.calendar_range_closed(code, d_from, d_to)

        async def read(code: str, _month: str):
            return await dw_reader.loss_range(code, scope, d_from, d_to)

        from .mes_api_adapter import _dw_months_missing
        from .supply_service import get_supply_service

        try:
            res = await get_supply_service()._dw_checked(plan, routing, d_to.strftime("%Y-%m"), read, period)
        except MesAuthError as e:
            # B62d2: kiem token cho DUONG KHO ma MES tu choi (401/601/TokenHong/403) -> bo ket qua kho, lui ve API (luat B09d);
            # API se bao dung nhan token_het_han neu token that su hong. Chi them nhan vao log.
            nhan = "token" if la_loi_token(e) else "quyen"
            logger.info("[DW] dung %s: MES tu choi (%s) khi kiem -> duong API", scope, nhan)
            return None
        if res is None:
            return None
        code, rng, got = res
        rows, cal = got.get("rows") or [], got.get("cal") or []
        if not rows:
            # Kho rong (vd DJVN chua co dung line) khong phai "khong dung": tra 0 la noi doi -> API
            logger.warning("[DW] dung %s %s %s..%s: kho khong co dong -> duong API", scope, code, d_from, d_to)
            return None
        miss = _dw_months_missing(d_from, d_to, (r["date"] for r in rows))
        miss_cal = _dw_months_missing(d_from, d_to, (r["date"] for r in cal))
        if miss or miss_cal:
            logger.warning("[DW] dung %s %s %s..%s: kho thieu thang dung %s / lich %s -> duong API", scope, code,
                           d_from, d_to, miss, miss_cal)
            return None

        proc_line: Dict[str, str] = {}
        cal_proc: Dict[Tuple[str, str, str], float] = defaultdict(float)
        for c in cal:
            pc, ln = c["process_code"], c["line_code"]
            if pc and ln:
                proc_line[pc] = ln
            if pc:
                cal_proc[(pc, c["date"], _shift_norm(c["shift"]))] += c["minutes"]
        line_loss, mc_loss = [], []
        for r in rows:
            pc = r["process_code"] or None
            ln = r["line_code"] or proc_line.get(pc) or "?"
            if scope == "production":
                if pc and ln != "?":
                    proc_line.setdefault(pc, ln)
                line_loss.append({"line": ln, "process": pc, "date": r["date"], "shift": "?",
                                  "minutes": r["minutes"], "productive": r["productive"], "classification": None,
                                  "loss_cls": None, "reason": None, "count": r["count"]})
            else:
                mc_loss.append({"equipment": r["equipment_code"] or None,
                                "equipment_name": r["equipment_name"] or None, "line": ln, "process": pc,
                                "date": r["date"], "shift": "?", "minutes": r["minutes"], "count": r["count"]})

        plan["dw_source"] = "sun_core"
        from app.planner.factory_registry import display_name
        fname = display_name(routing)
        snap = got.get("snapshot") or rng.get("snapshot") or ""
        # B54s (sau B54a1): block source phai noi "kho, ban sao ngay ..." nhu cac duong kho khac
        data_notes.mark_origin(data_notes.ORIGIN_KHO, snap)
        frm_s, to_s = d_from.strftime("%d/%m/%Y"), d_to.strftime("%d/%m/%Y")
        kind_vi, kind_en = (("dừng máy", "machine stops") if scope == "machine"
                            else ("dừng line (sản xuất)", "line (production) stops"))
        bad, bad_min, cal_bad = int(got.get("bad_rows") or 0), float(got.get("bad_minutes") or 0.0), \
            int(got.get("cal_bad") or 0)
        data_notes.mark_note(
            "%s: %s từ %s đến %s (ngày lịch, các tháng đã đóng). Nguồn: kho bản sao %s (%s, MES production); "
            "không cộng dừng máy với dừng line. Đã loại %d đoạn dừng không hợp lệ (âm hoặc dài hơn 24 giờ, %s phút) "
            "và %d đoạn lịch làm việc không hợp lệ."
            % (fname, kind_vi, frm_s, to_s, snap or "không rõ ngày", code, bad, _fmt_min(bad_min, ","), cal_bad),
            "%s: %s from %s to %s (calendar days, closed months). Source: data warehouse copy of %s (%s, MES "
            "production); machine and line stops are never added together. Excluded %d invalid stop segment(s) "
            "(negative or longer than 24 hours, %s min) and %d invalid work-calendar segment(s)."
            % (fname, kind_en, frm_s, to_s, snap or "unknown date", code, bad, _fmt_min(bad_min, "."), cal_bad))
        logger.info("[DW] dung %s %s (%s) %s..%s: %d nhom, loai %d doan (ban sao %s)", scope, code, routing,
                    d_from, d_to, len(rows), bad, snap or "?")
        return {"cal_proc": cal_proc, "proc_line": proc_line, "line_loss": line_loss, "mc_loss": mc_loss,
                "po": [], "defects": [], "scans": [], "scan_off_range": 0, "scan_rows": 0,
                "scan_truncated": False, "defect_truncated": False}

    async def _load_dw_oee(self, plan: Dict[str, Any], factory: str, date_from: str, date_to: str,
                           dims: List[str]) -> Optional[Dict[str, Any]]:
        """B09d4: OEE tu kho (facts_daily_line_oee) khi [from, to] nam tron trong thang lich da dong. Dung dung dict
        cua _load de _view_oee chay KHONG DOI (cong tu / mau theo nhom roi moi chia, OP > 100 % giu so, thieu tact ->
        OP trong); None = khong du dieu kien / kho loi / kho thieu cot B08b / thieu thang -> _load (API).

        Cong chung B09d1..B09d3: DW_READ_ENABLED, thang da dong, supply_service._dw_checked (token dung nha may,
        routing production). Kho chi co line x ngay -> nhom ca di API. Khoa lich (line, ngay, '?'): process gia = ma
        line, nen _line_work lay max mot khoa = dung work_minutes cua kho (lich process cuoi)."""
        from datetime import date as _date, datetime as _dt

        if not set(dims) <= DW_OEE_DIMS:
            return None
        routing = (plan.get("filters") or {}).get("factoryCode")
        if not isinstance(routing, str) or not routing.strip():
            return None
        try:
            d_from = _date.fromisoformat(str(date_from or "")[:10])
            d_to = _date.fromisoformat(str(date_to or "")[:10])
        except ValueError:
            return None
        if d_from > d_to:
            return None
        from . import dw_reader

        if not dw_reader.enabled():
            return None
        now = gio_vn.bay_gio()
        if not all(gio_vn.thang_da_qua(m, now) for m in dw_reader.months_between(d_from, d_to)):
            return None

        async def period(code: str, _month: str):
            return await dw_reader.calendar_range_closed(code, d_from, d_to)

        async def read(code: str, _month: str):
            return await dw_reader.oee_range(code, d_from, d_to)

        from .mes_api_adapter import _dw_months_missing
        from .supply_service import get_supply_service

        try:
            res = await get_supply_service()._dw_checked(plan, routing, d_to.strftime("%Y-%m"), read, period)
        except MesAuthError as e:
            # B62d2: kiem token cho DUONG KHO ma MES tu choi (401/601/TokenHong/403) -> bo ket qua kho, lui ve API (luat B09d);
            # API se bao dung nhan token_het_han neu token that su hong. Chi them nhan vao log.
            nhan = "token" if la_loi_token(e) else "quyen"
            logger.info("[DW] OEE: MES tu choi (%s) khi kiem -> duong API", nhan)
            return None
        if res is None:
            return None
        code, rng, got = res
        rows = got.get("rows") or []
        if not rows:
            logger.warning("[DW] OEE %s %s..%s: kho khong co dong -> duong API", code, d_from, d_to)
            return None
        miss = _dw_months_missing(d_from, d_to, (r["date"] for r in rows))
        if miss:
            # vd DJVN truoc go-live 06/2026: kho cat dong truoc moc, API van co -> tra 0 la noi doi
            logger.warning("[DW] OEE %s %s..%s: kho thieu thang %s -> duong API", code, d_from, d_to, miss)
            return None
        # B65-3d L3b: doi ten cot kho -> ten chuan cua chi_so (cung bang anh xa voi gop) truoc khi dung
        rows = chi_so.chuan_kho(rows)
        scan_rows = sum(1 for r in rows if r["actual_qty"] > 0)
        if not scan_rows:
            # Ca khoang khong co san luong: _view_oee se ghi "co the thieu quyen PP01010101" — sai voi kho -> API
            logger.warning("[DW] OEE %s %s..%s: kho khong co san luong -> duong API", code, d_from, d_to)
            return None

        cal_proc: Dict[Tuple[str, str, str], float] = defaultdict(float)
        proc_line: Dict[str, str] = {}
        line_loss, scans, defects = [], [], []
        no_tact_total = 0.0
        for r in rows:
            ln = r["line_code"] or "?"
            d = r["date"]
            if r["work_minutes"] is not None:
                # Khong lich giu ngoai cal_proc (khong phai 0 phut): nhom chi co ngay khong lich -> OA trong
                proc_line[ln] = ln
                cal_proc[(ln, d, "?")] += r["work_minutes"]
            if r["loss_minutes"]:
                line_loss.append({"line": ln, "process": None, "date": d, "shift": "?",
                                  "minutes": r["loss_minutes"], "productive": True, "classification": None,
                                  "loss_cls": None, "reason": None})
            if r["actual_qty"] or r["ideal_minutes"] or r["no_tact_qty"]:
                scans.append({"line": ln, "date": d, "po": "", "qty": r["actual_qty"],
                              "ideal_minutes": r["ideal_minutes"], "no_tact_qty": r["no_tact_qty"]})
                no_tact_total += r["no_tact_qty"]
            if r["defect_qty"]:
                defects.append({"line": ln, "date": d, "qty": r["defect_qty"]})

        plan["dw_source"] = "sun_core"
        from app.planner.factory_registry import display_name
        fname = display_name(routing)
        snap = got.get("snapshot") or rng.get("snapshot") or ""
        # B09e1: duong OEE kho thieu origin -> block source khong noi "kho, ban sao ngay ..." nhu 5 duong kho khac
        data_notes.mark_origin(data_notes.ORIGIN_KHO, snap)
        frm_s, to_s = d_from.strftime("%d/%m/%Y"), d_to.strftime("%d/%m/%Y")
        data_notes.mark_note(
            "%s: OEE từ %s đến %s (ngày lịch, các tháng đã đóng). Nguồn: kho bản sao %s (%s, MES production). "
            "OP theo tact time của lệnh sản xuất (giây/sản phẩm) trong bản sao; lịch làm việc theo process cuối của "
            "line, dừng line chỉ tính dừng hợp lệ có tính năng suất — có thể lệch nhẹ với MES trực tiếp (MES sửa tact "
            "sau, lịch nhiều process). Kế hoạch (plan) không đọc từ kho."
            % (fname, frm_s, to_s, snap or "không rõ ngày", code),
            "%s: OEE from %s to %s (calendar days, closed months). Source: data warehouse copy of %s (%s, MES "
            "production). OP uses the production order's tact time (seconds/unit) in the copy; work calendar of the "
            "line's last process, line stops only valid productive stops — may differ slightly from live MES (tact "
            "edited later, multi-process calendars). Plan quantity is not read from the warehouse."
            % (fname, frm_s, to_s, snap or "unknown date", code))
        if no_tact_total > 0:
            nv = ("%.3f" % no_tact_total).rstrip("0").rstrip(".")
            data_notes.mark_note(
                "%s: %s sp không có tact time (lệnh thiếu tact hoặc không nối được lệnh) — OP để trống ở nhóm có "
                "sản phẩm này, không đoán tact." % (fname, nv.replace(".", ",")),
                "%s: %s units have no tact time (order without tact or not linked to an order) — OP left blank for "
                "the groups containing them; tact is not guessed." % (fname, nv))
        logger.info("[DW] OEE %s (%s) %s..%s: %d dong line x ngay, %s sp khong tact (ban sao %s)", code, routing,
                    d_from, d_to, len(rows), no_tact_total, snap or "?")
        return {"cal_proc": cal_proc, "proc_line": proc_line, "line_loss": line_loss, "mc_loss": [],
                "po": [], "defects": defects, "scans": scans, "scan_off_range": 0, "scan_rows": scan_rows,
                "scan_truncated": False, "defect_truncated": False, "dw_oee": True}

    @staticmethod
    def _dw_oee_after(rows: List[Dict[str, Any]], fname: str) -> None:
        """Sau _view_oee tren so kho: plan_qty khong co trong bang gop -> None (0 la noi doi); OP > 100 % giu so
        (luat H13: tact luon la giay, khong doi don vi) + ghi chu bat thuong theo so lieu."""
        over = []
        for r in rows:
            r["plan_qty"] = None
            op = r.get("op_pct")
            if op is not None and op > 100.0:
                g = " / ".join(str(r.get(d)) for d in ("line", "month", "date") if d in r)
                over.append((g, op))
        if over:
            shown = over[:5]
            more = len(over) - len(shown)
            tv = "; ".join("%s OP %s%%" % (g, ("%.2f" % v).replace(".", ",")) for g, v in shown)
            te = "; ".join("%s OP %.2f%%" % (g, v) for g, v in shown)
            # B98 (c): cung co che gop voi "Số vô lý" / B60 — ly do theo line (so da nam trong dong "Số vô lý" cung
            # line; khong co dong do thi ghi chu nay hien nguyen van nhu cu, kem so)
            lines_dw: List[str] = []
            for r in rows:
                op = r.get("op_pct")
                ln = str(r.get("line") or "").strip()
                if op is not None and op > 100.0 and ln and ln not in lines_dw:
                    lines_dw.append(ln)
            data_notes.mark_note(
                "%s: %s%s — số giữ nguyên, bất thường theo số liệu (tact × sản lượng > thời gian vận hành); tact "
                "time MES tính bằng giây, không tự đổi đơn vị." % (fname, tv, " … (+%d nhóm)" % more if more else ""),
                "%s: %s%s — figure kept as is, abnormal per the data (tact × output > operating time); MES tact "
                "time is in seconds, units are not changed." % (fname, te, " … (+%d groups)" % more if more else ""),
                gop={"vai": "ly_do", "lines": lines_dw,
                     "vi": "bất thường theo số liệu: tact × sản lượng > thời gian vận hành; tact time MES tính bằng "
                           "giây, không tự đổi đơn vị",
                     "en": "abnormal per the data: tact × output > operating time; MES tact time is in seconds, "
                           "units are not changed"})

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _key(rec: Dict[str, Any], dims: List[str]) -> Tuple:
        out = []
        for d in dims:
            if d == "month":
                out.append(_month(rec.get("date")))
            elif d == "date":
                # Lich lam viec, loss time va lenh SX co the ghi ngay khac dinh dang
                # (co/khong co gio) -> chuan hoa de ghep dung ngay.
                out.append(str(rec.get("date") or "")[:10])
            else:
                out.append(rec.get(d))
        return tuple(out)

    def _line_work(self, data: Dict[str, Any], dims: List[str]):
        """Working minutes per group at LINE grain: dedupe across processes per (line, date, shift)."""
        per: Dict[Tuple, float] = {}
        for (pc, d, sh), m in data["cal_proc"].items():
            ln = data["proc_line"].get(pc)
            if not ln:
                continue
            k = (ln, d, sh)
            per[k] = max(per.get(k, 0.0), m)
        work: Dict[Tuple, float] = defaultdict(float)
        days: Dict[Tuple, set] = defaultdict(set)
        for (ln, d, sh), m in per.items():
            k = self._key({"line": ln, "date": d, "shift": sh}, dims)
            work[k] += m
            days[k].add(d)
        return work, days

    def _proc_work(self, data: Dict[str, Any], dims: List[str]):
        work: Dict[Tuple, float] = defaultdict(float)
        days: Dict[Tuple, set] = defaultdict(set)
        for (pc, d, sh), m in data["cal_proc"].items():
            k = self._key({"process": pc, "line": data["proc_line"].get(pc), "date": d, "shift": sh}, dims)
            work[k] += m
            days[k].add(d)
        return work, days

    # ------------------------------------------------------------------ views
    def _view_loss_line(self, data, dims):
        dims = [d for d in dims if d in ("line", "shift", "month", "process")] or ["line"]
        work, days = self._proc_work(data, dims) if "process" in dims else self._line_work(data, dims)
        loss = defaultdict(float)
        lossp = defaultdict(float)
        cnt = defaultdict(int)
        for r in data["line_loss"]:
            k = self._key(r, dims)
            loss[k] += r["minutes"]
            # B09d3: ban ghi kho la nhom da gop (count = so doan that); ban ghi API la mot doan
            cnt[k] += r.get("count", 1)
            if r["productive"]:
                lossp[k] += r["minutes"]
        rows = []
        am: List[Tuple[str, str]] = []
        for k in sorted(set(work) | set(loss), key=lambda x: tuple(str(v) for v in x)):
            w = work.get(k, 0.0)
            l = loss.get(k, 0.0)
            row = dict(zip(dims, k))
            av = _tron2(chi_so.oa(w, l))
            row.update({
                "loss_count": cnt.get(k, 0),
                "loss_minutes": round(l, 1),
                "loss_productive_minutes": round(lossp.get(k, 0.0), 1),
                "work_minutes": round(w, 1),
                "work_days": len(days.get(k, ())),
                "availability_pct": av,
            })
            rows.append(row)
            _am_vi_en(" / ".join(str(v) for v in k), "OA", av,
                      [("phút lịch", "calendar minutes", w), ("tổng phút dừng", "total stop minutes", l)], am)
        _ghi_chu_am(am)
        return rows

    def _view_loss_machine(self, data, dims):
        dims = [d for d in dims if d in ("equipment", "line", "shift", "month", "process")] or ["equipment"]
        if "equipment" not in dims:
            dims = ["equipment"] + dims
        loss = defaultdict(float)
        cnt = defaultdict(int)
        meta: Dict[Tuple, Dict[str, Any]] = {}
        for r in data["mc_loss"]:
            k = self._key(r, dims)
            loss[k] += r["minutes"]
            cnt[k] += r.get("count", 1)
            meta[k] = r
        rows = []
        am: List[Tuple[str, str]] = []
        for k, l in sorted(loss.items(), key=lambda x: -x[1]):
            r = meta[k]
            # working minutes = the machine's process calendar, restricted to the group's shift/month
            w = 0.0
            for (pc, d, sh), m in data["cal_proc"].items():
                if pc != r["process"]:
                    continue
                if "shift" in dims and sh != r["shift"]:
                    continue
                if "month" in dims and _month(d) != _month(r["date"]):
                    continue
                w += m
            row = dict(zip(dims, k))
            row.update({
                "equipment_name": r["equipment_name"], "line": r["line"], "process": r["process"],
                "loss_count": cnt[k], "loss_minutes": round(l, 1), "work_minutes": round(w, 1),
                "availability_pct": _tron2(chi_so.oa(w, l)),
            })
            rows.append(row)
            _am_vi_en(" / ".join(str(v) for v in k), "OA", row["availability_pct"],
                      [("phút lịch", "calendar minutes", w), ("tổng phút dừng", "total stop minutes", l)], am)
        _ghi_chu_am(am)
        return rows

    def _view_oee(self, data, dims):
        dims = [d for d in dims if d in ("line", "shift", "month", "date")] or ["line"]
        if "line" not in dims:
            dims = ["line"] + dims
        work, days = self._line_work(data, dims)
        loss = defaultdict(float)
        for r in data["line_loss"]:
            loss[self._key(r, dims)] += r["minutes"]
        # PO and defects have no shift -> OP/OQ only when shift is not requested
        po_dims = [d for d in dims if d != "shift"]
        actual = defaultdict(float)
        ideal = defaultdict(float)
        no_tact = defaultdict(float)
        plan = defaultdict(float)
        dq = defaultdict(float)
        # B53a4: so ngay co luot quet cung khoa san luong -> ghi chu OP > 100% so duoc voi so ngay lich
        scan_days: Dict[Tuple, set] = defaultdict(set)
        for r in data["scans"]:
            k = self._key(r, po_dims)
            scan_days[k].add(str(r.get("date") or "")[:10])
            actual[k] += r["qty"]
            ideal[k] += r["ideal_minutes"]
            no_tact[k] += r["no_tact_qty"]
        for r in data["po"]:
            if r["plan"] is None:
                continue
            plan[self._key(r, po_dims)] += r["plan"]
        for r in data["defects"]:
            dq[self._key(r, po_dims)] += r["qty"]
        scan_cut, defect_cut = data.get("scan_truncated"), data.get("defect_truncated")
        by_shift = "shift" in dims
        # 0 dong quet ma lich co gio lam: MES tra rong khi token thieu quyen PP01010101 HOAC that su chua
        # quet -> khong phan biet duoc, nen OP de trong thay vi 0% gia va chi noi "co the"
        no_scan = (not data.get("scan_rows", len(data["scans"])) and not scan_cut
                   and sum(work.values()) > 0)
        no_tact_groups: List[str] = []
        over_groups: List[Tuple[str, str]] = []  # (vi, en) moi nhom OP/OEE > 100%
        over_lines: List[Any] = []  # B98: line cua tung muc over_groups (cung thu tu)
        am: List[Tuple[str, str]] = []  # (vi, en) nhom co OA / OQ tinh tu so am
        if scan_cut:
            data_notes.mark_note("OP/OQ để trống vì dữ liệu lượt quét từ MES bị cắt.",
                                 "OP/OQ left blank because the MES scan data was cut off.")
        elif defect_cut:
            data_notes.mark_note("OQ để trống vì dữ liệu lỗi từ MES bị cắt.",
                                 "OQ left blank because the MES defect data was cut off.")
        if no_scan:
            data_notes.mark_note(
                "OP/OEE để trống: không đọc được sản lượng (có thể thiếu quyền PP01010101 hoặc chưa có lượt quét).",
                "OP/OEE left blank: could not read output (possibly missing permission PP01010101 or no scans yet).")
        if by_shift and work:
            data_notes.mark_note("Sản lượng/kế hoạch/lỗi MES không tách theo ca: dòng theo ca chỉ có OA.",
                                 "MES output/plan/defects are not split by shift: shift rows only show OA.")
        rows = []
        # Theo ca: khoa san luong khong co ca -> khong duoc them dong "line khong ca" lac vao bang
        keys = set(work) if by_shift else set(work) | set(actual)
        for k in sorted(keys, key=lambda x: tuple(str(v) for v in x)):
            w = work.get(k, 0.0)
            l = loss.get(k, 0.0)
            oper = w - l
            pk = tuple(v for d, v in zip(dims, k) if d != "shift")
            a = actual.get(pk, 0.0)
            im = ideal.get(pk, 0.0)
            d_ = dq.get(pk, 0.0)
            oa = chi_so.oa(w, l)
            op = chi_so.op(im, oper) if "shift" not in dims else None
            # Mot phan san luong khong co tact -> ideal thieu -> OP thap gia: de trong, khong doan tact
            if no_tact.get(pk, 0.0) > 0 and op is not None:
                op = None
                g = " / ".join(str(v) for v in pk)
                if g not in no_tact_groups:
                    no_tact_groups.append(g)
            if scan_cut or no_scan:
                op = None
            if op is None and "shift" not in dims and oper > 0 and not math.isfinite(im):
                # ideal tran float (tact x so luong qua lon): chi_so.op da tra None (khong doan so), chi con ghi log
                logger.warning("[OEE] OP khong huu han cho %s (ideal=%r, oper=%r) -> de trong", k, im, oper)
            # OP > 100%: thoi gian chay ly thuyet vuot ca thoi gian van hanh theo
            # lich. Thuong la lich lam viec thieu ngay, NHUNG cung co the la cai
            # tien san xuat chay nhanh hon tact chuan — khong tu ket luan duoc.
            # Van TRA RA con so that; phan nhan xet se noi ro day la bat thuong
            # va moi nguoi dung bo sung lich lam viec de tinh lai. Giau so di thi
            # khong ai biet dung sai, cung khong so sanh duoc truoc/sau khi sua.
            if op is not None and op > 100.0:
                logger.info(
                    "OP=%.1f%% cho %s: lich lam viec %.0f phut < %.0f phut can de "
                    "lam ra san luong da ghi nhan -> tra ra kem canh bao du lieu",
                    op, k, oper, im)
            oq = chi_so.oq(a, d_) if (not scan_cut and not defect_cut and not by_shift) else None
            oee = chi_so.oee(oa, op, oq)
            # B53a4: giu nguyen so (quy tac 5) nhung ghi chu co dinh moi luot — loi binh cua LLM khong chac
            # xuat hien. So trong ghi chu = so tren dong (cung lam tron), so ngay/phut lay tu lich va luot quet
            # OEE = OA x OP x OQ: OP vuot thi OEE vuot theo -> chi neu OP; OEE chi neu rieng khi OP <= 100
            # (OA > 100 do loss am)
            # B53c2(1): so sanh tren so DA lam tron 2 nhu tren dong — OP 100,004 hien "100,00" thi khong goi la vuot
            over = [(n, round(v, 2)) for n, v in (("OP", op), ("OEE", oee))
                    if v is not None and round(v, 2) > 100.0][:1]
            if over:
                g = " / ".join(str(v) for v in pk)
                # B98 (c): line cua nhom (moi nhanh duoi them dung MOT muc over_groups) de warnings() gop ly do B60
                over_lines.append(pk[po_dims.index("line")] if "line" in po_dims else None)
                nd, ns = len(days.get(k, ())), len(scan_days.get(pk, ()))
                mv = ", ".join("%s %s%%" % (n, ("%.2f" % v).replace(".", ",")) for n, v in over)
                me = ", ".join("%s %.2f%%" % (n, v) for n, v in over)
                wv, we = _fmt_min(w, ","), _fmt_min(w, ".")
                lien_vi, lien_en = (" nhưng", " but") if ns > nd else (",", ",")
                oa2, oq2 = _tron2(oa), _tron2(oq)
                if over[0][0] == "OEE" and oa2 is not None and oa2 > 100.0:
                    # B53c2(2): OP <= 100 ma OEE vuot -> OA > 100 vi tong phut dung am, khong phai do lich thieu
                    over_groups.append((
                        "%s %s > 100%% — OA %s%% > 100%% vì tổng phút dừng âm (%s phút)"
                        % (g, mv, ("%.2f" % oa2).replace(".", ","), _fmt_min(l, ",")),
                        "%s %s > 100%% — OA %.2f%% > 100%% because total stop minutes are negative (%s min)"
                        % (g, me, oa2, _fmt_min(l, ".")), "loss"))
                elif over[0][0] == "OEE" and oq2 is not None and oq2 > 100.0:
                    # Tuong tu: OQ > 100 chi khi so loi am
                    over_groups.append((
                        "%s %s > 100%% — OQ %s%% > 100%% vì số lỗi âm (%s)"
                        % (g, mv, ("%.2f" % oq2).replace(".", ","), _fmt_min(d_, ",")),
                        "%s %s > 100%% — OQ %.2f%% > 100%% because the defect count is negative (%s)"
                        % (g, me, oq2, _fmt_min(d_, ".")), "loi"))
                else:
                    over_groups.append((
                        "%s %s > 100%% — lịch làm việc MES có %d ngày (%s phút)%s lượt quét có ở %d ngày"
                        % (g, mv, nd, wv, lien_vi, ns),
                        "%s %s > 100%% — MES work calendar has %d day(s) (%s min)%s scans on %d day(s)"
                        % (g, me, nd, we, lien_en, ns), "lich"))
            # B65-1 vong sua: OA / OQ tinh tu phan am van hien (luat 5) — ghi chu neu nhom chua duoc over_groups neu
            # dung nguyen nhan do (OEE > 100 vi loss / loi am)
            da_neu = over_groups[-1][2] if over else None
            gk = " / ".join(str(v) for v in k)
            if da_neu != "loss":
                _am_vi_en(gk, "OA", _tron2(oa), [("phút lịch", "calendar minutes", w),
                                                  ("tổng phút dừng", "total stop minutes", l)], am)
            if da_neu != "loi" and oq is not None:
                _am_vi_en(gk, "OQ", _tron2(oq), [("sản lượng", "output", a), ("số lỗi", "defect count", d_)], am)
            row = dict(zip(dims, k))
            # Dong theo ca: so cua ca line lap lai o moi ca trong nhu so cua ca -> de trong
            row.update({
                "work_minutes": round(w, 1), "loss_minutes": round(l, 1), "operating_minutes": round(oper, 1),
                "work_days": len(days.get(k, ())),
                "oa_pct": round(oa, 2) if oa is not None else None,
                "actual_qty": None if by_shift else a,
                "plan_qty": None if by_shift else plan.get(pk),
                "ideal_minutes": None if by_shift else round(im, 1),
                "op_pct": round(op, 2) if op is not None else None,
                "defect_count": None if by_shift else d_,
                "oq_pct": round(oq, 2) if oq is not None else None,
                "oee_pct": round(oee, 2) if oee is not None else None,
            })
            rows.append(row)
        if no_tact_groups:
            # Gop mot dong: bang theo ngay co the co hang chuc nhom thieu tact
            shown = ", ".join(no_tact_groups[:5]) + (" …" if len(no_tact_groups) > 5 else "")
            data_notes.mark_note("OP để trống ở %d nhóm (%s): có sản phẩm quét của lệnh không có tact time."
                                 % (len(no_tact_groups), shown),
                                 "OP left blank for %d groups (%s): some scanned units have no tact time."
                                 % (len(no_tact_groups), shown))
        if over_groups:
            # Gop mot dong, toi da 5 nhom: bang theo ngay co the co hang chuc nhom vuot 100%
            more = len(over_groups) - 5
            tv = "; ".join(v for v, _, _ in over_groups[:5]) + (" … (+%d nhóm)" % more if more > 0 else "")
            te = "; ".join(e for _, e, _ in over_groups[:5]) + (" … (+%d groups)" % more if more > 0 else "")
            # B53c2(2): loi dan theo dung nguyen nhan cua cac nhom co mat (ca nhom bi cat sau 5 van tinh)
            nn = {c for _, _, c in over_groups}
            kv = [t for c, t in (("lich", "lịch làm việc"), ("loss", "dữ liệu dừng máy"), ("loi", "dữ liệu lỗi"))
                  if c in nn]
            ke = [t for c, t in (("lich", "the work calendar"), ("loss", "the stop-time data"),
                                 ("loi", "the defect data")) if c in nn]
            data_notes.mark_note("Số vô lý: %s; kiểm tra %s." % (tv, " và ".join(kv)),
                                 "Implausible figure: %s; check %s." % (te, " and ".join(ke)),
                                 gop={"vai": "so",
                                      "muc": [(ln, v, e) for ln, (v, e, _c) in zip(over_lines, over_groups[:5])],
                                      "them": (" … (+%d nhóm)" % more if more > 0 else "",
                                               " … (+%d groups)" % more if more > 0 else ""),
                                      "dau": ("Số vô lý: ", "Implausible figure: "),
                                      "duoi": ("kiểm tra %s." % " và ".join(kv), "check %s." % " and ".join(ke))})
        _ghi_chu_am(am)
        return rows

    # ------------------------------------------------------------------ entry
    async def execute(self, plan: Dict[str, Any]) -> List[Dict[str, Any]]:
        # B62x: auth / token kieu la -> None, khong van. Gui token ma hong -> tu choi nhu cu (B62), khong xuong token
        # dich vu
        tok, hong = auth_plan.token_va_hong(plan)
        if hong:
            raise mes_token.TokenHong()
        _REQ_TOKEN.set(tok)
        filters = plan.get("filters") or {}
        # B10g: thieu nha may -> ThieuNhaMay (app hoi lai), khong lui ve FAC01 = MES TEST
        from app.planner.factory_registry import routing_key_bat_buoc
        factory = routing_key_bat_buoc(filters.get("factoryCode"), plan.get("factoryCode"))
        date_from = str(filters.get("from") or "")
        date_to = str(filters.get("to") or "")
        if not date_from or not date_to:
            # Unparseable/missing range: default to the current month instead of failing.
            dau, today = gio_vn.ky_mac_dinh()
            date_from = date_from or dau.isoformat()
            date_to = date_to or today.isoformat()
            logger.info("[OEE] missing time range, defaulting to current month %s..%s", date_from, date_to)
        view = str((plan.get("fixed_params") or {}).get("view") or "oee")
        gb = plan.get("group_by")
        dims = [gb] if isinstance(gb, str) else [str(x) for x in (gb or [])]
        dims = ["process" if d == "processType" else d for d in dims]
        # Machine vs line view: group-by parsing only sees text after the first
        # "theo", so also look at the original wording ("loss time máy ...").
        raw = str(plan.get("raw_query") or "").lower()
        raw_wo_factory = re.sub(r"nh[àa]\s*m[áa]y", " ", raw)  # drop "nhà máy" (= factory)
        mentions_machine = bool(re.search(r"(m[áa]y|machine|equipment|thi[ếe]t\s*b[ịi])", raw_wo_factory))
        if view in ("loss_line", "loss_machine"):
            if mentions_machine or "equipment" in dims:
                view = "loss_machine"
            else:
                view = "loss_line"
                if "line" not in dims and "process" not in dims:
                    dims = ["line"] + dims
        data = None
        if view in ("loss_line", "loss_machine") and filters.get("from") and filters.get("to"):
            # B09d3: thang lich da dong -> kho (0 luot MES lay du lieu); khong du dieu kien -> API nhu cu.
            # from/to rong da bi doi thanh thang hien tai o tren (thang mo) -> khong bao gio vao kho.
            data = await self._load_dw(plan, factory, date_from, date_to, view, dims)
        elif view == "oee" and filters.get("from") and filters.get("to"):
            # B09d4: OEE thang lich da dong -> kho (cung cong voi dung may / dung line); khong du dieu kien -> API.
            data = await self._load_dw_oee(plan, factory, date_from, date_to, dims)
        if data is None:
            data = await self._load(factory, date_from, date_to, need_scan=view not in ("loss_line", "loss_machine"))
            # B09d3b: dung may chi ghi chu cho cau dung may; OA (view oee) va dung line dung doan dung line
            _ghi_chu_loss_bad(data, "machine" if view == "loss_machine" else "production", factory)
        if view == "loss_machine":
            rows = self._view_loss_machine(data, dims)
        elif view == "loss_line":
            rows = self._view_loss_line(data, dims)
        else:
            rows = self._view_oee(data, dims)
            if data.get("dw_oee"):
                from app.planner.factory_registry import display_name
                self._dw_oee_after(rows, display_name(factory))
            if view == "oee":
                _ghi_chu_op_line(rows, factory)
        for r in rows:
            r.setdefault("factoryCode", factory)
        return rows


_service: Optional[OeeService] = None


def get_oee_service() -> OeeService:
    global _service
    if _service is None:
        _service = OeeService()
    return _service
