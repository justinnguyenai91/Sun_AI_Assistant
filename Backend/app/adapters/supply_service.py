"""Can doi vat tu: "voi luong hang con lai, co du hay khong?"

Ghep 4 nguon MES de tra loi mot cau duy nhat:
    NHU CAU  /demand/detail/search-v2   (ban ke hoach da duyet, version moi nhat)
    DANG VE  /inbound-delivery/search   (IN_TRANSIT + ETA)
             /gr/purchase|production/search (da ve, cho nhap kho)
             /shipping/search-v2        (cam ket giao cho khach)
    DINH MUC /bom/flatting-bom/search   (BOM da trai phang, toi 7 cap)
    TON      /stock-closing-report/search   (trong kho)
             /line-stock-report/search      (dang o line)
             /supplier-stock-report/search  (dang o nha cung cap)

Cach tinh:
    1. Nhu cau thang -> gom theo THANH PHAM (bom.parentCode.code).
    2. Nhan voi BOM: standQty trong bang "flatting BOM" DA duoc quy ve Top
       Model, nen chi nhan MOT LAN voi nhu cau cua thanh pham; mot vat tu nam
       duoi nhieu cha thi cong cac dong lai.
    3. Kha dung = ton kho + ton tren line. Ton o NCC de rieng: hang van nam tai
       kho nha cung cap nen khong duoc tinh la dang co.
    4. Sap ve = hang IN_TRANSIT co ETA trong ky (inbound-delivery)
       + phan con lai (planQty - actualQty) cua phieu nhap CHUA dong.
       Hang IN_TRANSIT co ETA sau ky -> cot rieng "Ve sau ky", KHONG tinh la du.
    5. Thieu = can dung - kha dung; Thieu sau khi hang ve = tru them phan sap ve.

Chua dua vao cong thuc:
    - loss / testQty cua BOM (hien 0 tren toan bo du lieu)
    - ton ban thanh pham chua duoc tru khoi nhu cau linh kien cua chinh no
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import time
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

from app.adapters import auth_plan, data_notes, mes_cau_hinh, mes_gateway, mes_token, phan_trang
from app.adapters.errors import MesAuthError
from app.planner import chi_so as _cs  # B71b: doc so cung luat voi views_service
from app.ai import khung_tra_loi as ktl
from app.dw import gio_vn  # B61: 'hom nay' la ngay VN, may 113 chay UTC

logger = logging.getLogger(__name__)

# PR-SCOPE: frame scope carried by the planner, same carrier order as wh_service
# (filters, then params, then the plan itself). Every scope value is an API code
# from ontology khung.pham_vi gia_tri; the key name is resolved from the ontology,
# never hardcoded here.
def _scope_from_plan(plan: Any) -> Dict[str, Any]:
    """_scope dict from a plan, or {} when the frame carries no scope."""
    if not isinstance(plan, dict):
        return {}
    for src in (plan.get("filters"), plan.get("params") if isinstance(plan.get("params"), dict) else {}, plan):
        if isinstance(src, dict) and isinstance(src.get("_scope"), dict):
            return src["_scope"]
    return {}


_ONTOLOGY_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "ontology.yaml")
_PHAM_VI_GIA_TRI: Optional[Dict[str, Any]] = None


def _pham_vi_gia_tri() -> Dict[str, Any]:
    """Ontology khung.pham_vi tables, read once (key -> {gia_tri: {name: API code}})."""
    global _PHAM_VI_GIA_TRI
    if _PHAM_VI_GIA_TRI is None:
        try:
            from app.yaml_chat import nap_chat
            with open(_ONTOLOGY_PATH, encoding="utf-8") as handle:
                doc = nap_chat(handle) or {}
            _PHAM_VI_GIA_TRI = (doc.get("khung") or {}).get("pham_vi") or {}
        except Exception:
            _PHAM_VI_GIA_TRI = {}
    return _PHAM_VI_GIA_TRI


def _scope_key(scope_key: str, api_code: Any) -> Optional[str]:
    """Key name of an ontology gia_tri API code, or None when unknown."""
    if api_code is None:
        return None
    values = (_pham_vi_gia_tri().get(scope_key) or {}).get("gia_tri") or {}
    for name, code in values.items():
        if code is not None and str(code) == str(api_code):
            return str(name)
    return None


def _scope_keys(scope_key: str, api_code: Any) -> set:
    """Key names of an ontology gia_tri API code, or the set of them when the scope carries a set."""
    if api_code is None:
        return set()
    if isinstance(api_code, (list, tuple, set)):
        names = set()
        for item in api_code:
            name = _scope_key(scope_key, item)
            if name is not None:
                names.add(name)
        return names
    name = _scope_key(scope_key, api_code)
    return {name} if name is not None else set()


# BAI 54 v4: token nguoi hoi KHONG con chep vao ContextVar rieng cua service (_REQ_TOKEN): ai dang hoi chi lay tu
# auth_plan (khai bao cua yeu cau), header Authorization dung o auth_plan.authorization.

PAGE_SIZE = mes_cau_hinh.PAGE_SIZE  # one shared constant (mes_cau_hinh)

# B10b2: kho khong biet quyen MES -> truoc khi doc kho phai de MES xac nhan token nguoi hoi xem duoc ton cua DUNG nha
# may. Chi nho ket qua "hop le" (khong nho tu choi / loi) theo sha256(token): token tho khong bao gio nam trong RAM
# lau hon request, cache co tran de token rac khong lam phinh bo nho.
TOKEN_CHECK_PATH = "/stock-closing-report/search"
TOKEN_CHECK_S = 600
# Do that 01/10 (FAC01, 2026-08): endpoint nay KHONG phan trang (size=1 van tra du 8 dong), mat ~7 s -> tran 5 s cu
# lam moi lan kiem qua gio. Lan kiem chay SONG SONG voi doc kho nen tran 15 s khong cong them vao thoi gian tra loi.
TOKEN_CHECK_TIMEOUT_S = 15
TOKEN_CACHE_MAX = 256
_token_cache: Dict[Tuple[str, str], float] = {}
# So lan kiem token qua gio tu khi tien trinh chay: tang deu -> MES cham hon tran, kho khong bao gio duoc doc
token_check_timeouts = 0

SCREEN_IDS = {
    "/demand/detail/search-v2": ("PP01020101", "user.get"),
    "/shipping/search-v2": ("PP01010104", "user.create"),
    "/bom/flatting-bom/search": ("MD01020104", "user.create"),
    "/stock-closing-report/search": ("PP05010103", "user.create"),
    "/line-stock-report/search": ("PP05010102", "user.create"),
    "/supplier-stock-report/search": ("PP05010106", "user.get"),
    "/gr/purchase/search": ("PP01020103", "user.get"),
    "/gr/production/search": ("PP01020103", "user.get"),
    "/inbound-delivery/search": ("MM01010601", "user.get"),
}

# Phieu nhap da COMPLETED thi khong con gi de ve nua (dong thieu thi coi
# nhu chot thieu). Chi tinh phieu con dang cho.
GR_STATUSES = ["D019001", "D019002", "D019003", "D019004", "D019005", "D019007"]
GR_OPEN_STATUS_WORDS = ("PLANNED", "IN-PROCESSING", "IN PROCESSING", "PROCESSING")


def _code(obj: Any) -> str:
    return str((obj or {}).get("code") or "") if isinstance(obj, dict) else ""


def _name(obj: Any) -> str:
    return str((obj or {}).get("name") or "") if isinstance(obj, dict) else ""


def _drop(task: "asyncio.Future") -> None:
    """Huy task doc kho khong con can; doc loi cua no (neu da xong) de asyncio khong canh bao loi bi bo quen."""
    task.cancel()
    task.add_done_callback(lambda t: t.cancelled() or t.exception())


def _has_rows(resp: Any) -> bool:
    """Body MES co it nhat mot dong (dict) khong. Doc cung khoa voi _fetch: `data` (hoac ca body) la list, hoac
    dict co `content` la list. Dict khong co content (_fetch coi la mot ban ghi) KHONG tinh: co the la thong bao
    loi boc trong 200, khong chung minh duoc quyen."""
    try:
        d = resp.json()
    except Exception:  # noqa: BLE001 — body khong phai JSON
        return False
    data = d.get("data", d) if isinstance(d, dict) else d
    if isinstance(data, dict):
        data = data.get("content")
    return isinstance(data, list) and any(isinstance(r, dict) and r for r in data)


def _f(v: Any) -> Optional[float]:
    """B71b: o THIEU (None / rong) = 0; o CO ma rac / NaN / inf -> None (khong bia 0). Chuoi VN/EN doc qua
    chi_so.so (cung luat MUSE-C22). Cho cong don phai bo qua None, khong cong nhu 0."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return 0.0
    return _cs.so(v)


class SupplyService:
    def __init__(self) -> None:
        # BAI 54 v7: URL MES doc o MOT noi (mes_cau_hinh, chung voi adapter + chot mang)
        from app.adapters import mes_cau_hinh
        self._base_urls = mes_cau_hinh.ban_do_url_nha_may(os.environ)
        self._prefix = os.getenv("EXTERNAL_API_PREFIX", "/api/rest/v1")
        self._token = mes_token.dich_vu_token("supply", os.getenv("OEE_API_TOKEN") or os.getenv("EXTERNAL_API_TOKEN") or "")

    def _headers(self, path: str, token: Optional[str] = None) -> Dict[str, str]:
        screen, feature = SCREEN_IDS.get(path, ("PP01010101", "user.get"))
        return {
            # mes_token.bearer: "Bearer xyz" tu client khong thanh "Bearer Bearer xyz"; rong thi xuong ung vien sau
            "Authorization": auth_plan.authorization(self._token, token),  # BAI 54 v4: MOT ham dung header
            "FeatureCode": feature,
            "ScreenId": screen,
            "Accept": "application/json, text/plain, */*",
            "User-Agent": "Mozilla/5.0 (sun-mes-assistant)",
        }

    def _url(self, factory: str, path: str) -> str:
        base = (self._base_urls.get(factory.upper()) or os.getenv("EXTERNAL_API_BASE_URL") or "").rstrip("/")
        return f"{base}{self._prefix}{path}"

    @staticmethod
    def _common(factory: str) -> Dict[str, str]:
        """factoryCode / factoryPks gui MES — dung chung cho duong API va lan kiem token (phai cung tham so)."""
        try:
            fdef = (json.loads(os.getenv("MES_FACTORY_DEFAULT_PARAMS") or "{}") or {}).get(factory.upper()) or {}
        except Exception:
            fdef = {}
        from app.planner.factory_registry import api_code

        mes_code = api_code(factory)
        fpk = fdef.get("factoryPks") or f"{mes_code}-6"
        return {"factoryCode": mes_code, "factoryPks": fpk}

    async def _token_ok(self, factory: str, token: str, month: str) -> bool:
        """B10b2: MES co cho token nay xem ton cua nha may nay khong? True = hop le (doc kho duoc).

        401/403/601 -> MesAuthError nhu duong API (nguoi hoi bi tu choi thi kho cung tu choi). Loi mang / 5xx /
        qua gio / ma khac -> False: khong chung minh duoc quyen thi khong doc kho, de duong API tu xu ly.

        B10d: `factory` la ROUTING KEY (TMS / FAC01_PROD / ...), khong phai ma goc: routing key quyet dinh base URL
        (_url -> tunnel production) con _common tu doi sang ma goc cho factoryCode/factoryPks. Kho la ban sao MES
        PRODUCTION nen chi kiem voi MES production; ma test/cloud/la tra False ngay, khong goi MES.
        Cache khoa theo (sha256, routing key viet hoa): routing key gan voi dung mot base URL, nen token da dat o
        MES test (FAC01) khong bao gio trung khoa cua prod (TMS / FAC01_PROD)."""
        from app.planner.factory_registry import is_production

        if not is_production(factory):
            return False
        factory = factory.strip().upper()
        # B10d vong 2: thieu base rieng cho routing key prod thi _url lui ve EXTERNAL_API_BASE_URL — tren prod do la
        # MES TEST (9082) -> token duoc MES test xac nhan lai mo so kho production. Khong co base prod = khong kiem.
        base = self._base_urls.get(factory) if isinstance(self._base_urls, dict) else None
        if not (isinstance(base, str) and base.strip()):
            logger.warning("[DW] kiem token MES %s khong co base production trong MES_FACTORY_BASE_URLS -> duong API",
                           factory)
            return False
        # BAI 54 v4: dung header TRUOC cache va try (nhu _fetch_all BAI 41): chua khai / token tham so khac khai bao /
        # hong noi len; khong tra "hop le" tu cache cho luot chua khai, khong bi `except Exception` doi thanh "chua
        # chung minh duoc quyen".
        hdr = self._headers(TOKEN_CHECK_PATH, token)
        # BAI 54 v5: khoa cache theo NGUOI DA KHAI, khong theo tham so. Tham so chi la kenh kiem (rong -> authorization
        # bo qua): khoa sha256(tham so "   ") cho khai A roi khai B dung chung mot o -> B nhan "hop le" cua A ma khong
        # goi MES. Khai khong token / dich_vu -> khong co token nguoi hoi de chung minh quyen doc kho -> False, 0 luot.
        nguoi = auth_plan.token_nguoi_hoi()
        if not nguoi:
            return False
        key = (hashlib.sha256(nguoi.encode("utf-8")).hexdigest(), factory)
        hit = _token_cache.get(key)
        now = time.monotonic()
        if hit is not None and now - hit < TOKEN_CHECK_S:
            return True
        q = {**self._common(factory), "month": month, "page": 0, "size": 1}
        try:
            # retries=1: thu lai se vuot tran; cacheable=False: cache gateway khoa theo header -> nho token
            resp = await asyncio.wait_for(
                mes_gateway.request("GET", self._url(factory, TOKEN_CHECK_PATH), params=q,
                                    headers=hdr, timeout=TOKEN_CHECK_TIMEOUT_S,
                                    retries=1, cacheable=False),
                TOKEN_CHECK_TIMEOUT_S)
        except (asyncio.TimeoutError, TimeoutError):
            global token_check_timeouts
            token_check_timeouts += 1
            logger.warning("[DW] kiem token MES %s qua gio %ss (lan thu %d) -> duong API", factory,
                           TOKEN_CHECK_TIMEOUT_S, token_check_timeouts)
            return False
        except auth_plan.LOI_KHAI_BAO:
            # BAI 54 v7: chot khai bao o mes_gateway nem o day -> noi len; nuot thanh False thi nguoi goi ghi
            # "khong quyen" vao cache am (thuc_the._QUYEN_AM) cho token cua luot sau (tac dung phu song qua luot).
            raise
        except Exception as e:  # noqa: BLE001 — loi mang nao cung la "chua chung minh duoc quyen"
            logger.warning("[DW] kiem token MES %s loi %s -> duong API", factory, type(e).__name__)
            return False
        if resp.status_code in (401, 403, 601):
            raise MesAuthError(TOKEN_CHECK_PATH, str(resp.status_code), status=resp.status_code)
        if resp.status_code != 200:
            logger.warning("[DW] kiem token MES %s ma %s -> duong API", factory, resp.status_code)
            return False
        # B10b3: chua kiem chung MES tra 403/601 cho token khong co quyen nha may; neu MES tra 200 kem danh sach
        # rong thi chi "200" se mo so kho cho nguoi khong co quyen. Chi tin khi body co it nhat mot dong ton.
        # Thang that su khong co dong nao cung ve API — an toan, chap nhan.
        if not _has_rows(resp):
            logger.warning("[DW] kiem token MES %s: 200 nhung khong co dong ton -> duong API", factory)
            return False
        _token_cache.pop(key, None)
        while len(_token_cache) >= TOKEN_CACHE_MAX:
            _token_cache.pop(next(iter(_token_cache)))  # dict giu thu tu chen -> khoa dau la khoa cu nhat
        _token_cache[key] = now
        return True

    async def _fetch(self, factory: str, path: str, params: Dict[str, Any], token: Optional[str] = None) -> List[dict]:
        url = self._url(factory, path)
        items: List[dict] = []
        max_pages = phan_trang.doc_tran_trang(os.getenv("MES_MAX_PAGES"))
        page = 0
        tong = None  # B72b: totalPages lon nhat da doc o cac trang truoc
        while True:
            q = {**params, "page": page, "size": PAGE_SIZE}
            resp = await mes_gateway.request("GET", url, params=q, headers=self._headers(path, token), timeout=120)
            if resp.status_code in (401, 403, 601):
                raise mes_gateway.loi_quyen(resp, path)  # B93d: khong mang than MES vao thong diep loi
            resp.raise_for_status()
            d = resp.json()
            if isinstance(d, dict) and "data" not in d and "content" not in d:
                # B72b: body vo ngoai cung o trang giua ma cac trang truoc da bao con trang sau -> cat + ghi chu
                tong = phan_trang.doc_tong_nho(tong, d)
                if page > 0 and phan_trang.cat_giua(page, d, tong):
                    logger.warning("[SUPPLY] %s factory=%s: trang %d body vo, tong trang da biet %d -> cat", path, factory, page, tong)
                    data_notes.mark_truncated(path, page + 1, tong, data_notes.REASON_UNREADABLE)
                    break
                logger.warning("[SUPPLY] %s factory=%s: body khong co data/content (khoa: %s) -> 0 dong",
                               path, factory, sorted(d)[:8])
                break
            data = d.get("data", d) if isinstance(d, dict) else d
            if data is None or isinstance(data, (str, int, float, bool)):
                if phan_trang.cat_giua(page, data, tong):
                    logger.warning("[SUPPLY] %s factory=%s: trang %d la vo, tong trang da biet %d -> cat", path, factory, page, tong)
                    data_notes.mark_truncated(path, page + 1, tong, data_notes.REASON_UNREADABLE)
                break
            if isinstance(data, list):
                items.extend(x for x in data if isinstance(x, dict))
                if not data and phan_trang.cat_giua(page, data, tong):
                    logger.warning("[SUPPLY] %s factory=%s: trang %d rong, tong trang da biet %d -> cat", path, factory, page, tong)
                    data_notes.mark_truncated(path, page + 1, tong, data_notes.REASON_UNREADABLE)
                break
            content = data.get("content") if isinstance(data, dict) else None
            if not isinstance(content, list):
                if phan_trang.la_vo_trang(data):
                    tong = phan_trang.doc_tong_nho(tong, data)  # vo mang tp lon hon thi lay so do
                    if phan_trang.cat_giua(page, data, tong):
                        logger.warning("[SUPPLY] %s factory=%s: trang %d la vo, totalPages cho biet con trang sau -> cat",
                                       path, factory, page)
                        data_notes.mark_truncated(path, page + 1, tong, data_notes.REASON_UNREADABLE)
                        break
                    break
                items.append(data)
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
                logger.warning("[SUPPLY] %s: cham tran %d trang, ket qua bi cat", path, max_pages)
                data_notes.mark_truncated(path, max_pages, tp)
                break
            logger.warning("[SUPPLY] %s factory=%s: khong doc duoc totalPages, trang day (%d dong) -> cat",
                           path, factory, so)
            data_notes.mark_truncated(path, page + 1, tp, data_notes.REASON_UNREADABLE)
            break
        logger.info("[SUPPLY] %s factory=%s -> %d ban ghi", path, factory, len(items))
        return items

    # ------------------------------------------------------------- chuan hoa
    @staticmethod
    def _demand_by_fg(rows: List[dict], approved_only: bool = True) -> Tuple[Dict[str, float], int]:
        """Gom nhu cau theo thanh pham. Tra ve (map, so dong bi bo qua)."""
        out: Dict[str, float] = defaultdict(float)
        skipped = 0
        for r in rows:
            if approved_only:
                st = _name((r or {}).get("aprStatus")).upper()
                if st and st != "APPROVED":
                    skipped += 1
                    continue
            fg = _code(((r or {}).get("bom") or {}).get("parentCode"))
            if not fg:
                skipped += 1
                continue
            q = _f(r.get("qty"))
            if q is not None:  # B71b: o rac -> bo qua, khong cong nhu 0
                out[fg] += q
        return dict(out), skipped

    @staticmethod
    def _stock_by_material(rows: List[dict]) -> Dict[str, float]:
        out: Dict[str, float] = defaultdict(float)
        for r in rows:
            mc = _code((r or {}).get("material"))
            if mc:
                q = _f(r.get("currentQty"))
                if q is not None:
                    out[mc] += q
        return dict(out)

    @staticmethod
    def _in_transit(rows: List[dict], month_end: str) -> Dict[str, Dict[str, Any]]:
        """Hang dang tren duong, tach theo ETA co kip trong ky hay khong.

        CANH BAO (nguoi dung nhac, da kiem chung tren TMS): tham so from/to cua
        API loc theo inboundDate - NGAY TAO, khong phai ngay ve. Co chung tu tao
        19/08 ma ETA 04/11. Nen phai quet rong roi loc bang ETA, khong duoc loc
        bang khoang ngay cua API.
        """
        out: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"soon": 0.0, "late": 0.0, "eta": None})
        for r in rows:
            if _name((r or {}).get("inboundStatus")).upper() != "IN_TRANSIT":
                continue  # ARRIVED -> da chuyen thanh ke hoach nhap kho, tinh o do
            mat = (r or {}).get("material") or {}
            if not mat.get("code"):
                mat = ((r.get("purchaseOrderDetail") or {}).get("material") or {})
            code = str(mat.get("code") or "")
            if not code:
                continue
            qty = _f(r.get("deliveryQty"))
            if qty is None or qty <= 0:
                continue
            eta = str(r.get("etaDate") or r.get("poEtaDate") or "")[:10]
            rec = out[code]
            # Khong co ETA thi KHONG dam bao kip -> xep vao "ve sau ky".
            if eta and eta <= month_end:
                rec["soon"] += qty
                if rec["eta"] is None or eta < rec["eta"]:
                    rec["eta"] = eta
            else:
                rec["late"] += qty
        return dict(out)

    @staticmethod
    def _incoming_by_material(rows: List[dict]) -> Dict[str, float]:
        """Hang con phai ve = planQty - actualQty cua cac phieu nhap CHUA dong."""
        out: Dict[str, float] = defaultdict(float)
        for r in rows:
            status = _name((r or {}).get("grStatus")).upper()
            if status and not any(w in status for w in GR_OPEN_STATUS_WORDS):
                continue
            mc = _code((r or {}).get("material"))
            if not mc:
                continue
            pq, aq = _f(r.get("planQty")), _f(r.get("actualQty"))
            if pq is None or aq is None:
                continue  # B71b: mot o rac -> khong tinh phan con phai ve cua phieu nay
            remain = pq - aq
            if remain > 0:
                out[mc] += remain
        return dict(out)

    @staticmethod
    def _material_names(*row_sets: List[dict]) -> Dict[str, str]:
        names: Dict[str, str] = {}
        for rows in row_sets:
            for r in rows or []:
                m = (r or {}).get("material")
                if isinstance(m, dict) and m.get("code") and m.get("name"):
                    names.setdefault(str(m["code"]), str(m["name"]))
        return names

    # --------------------------------------------------------------- no BOM
    @staticmethod
    def _explode(bom_rows: List[dict], fg_demand: Dict[str, float]) -> Tuple[Dict[str, float], Dict[str, str], Dict[str, str], List[str]]:
        """Nhu cau vat tu = nhu cau thanh pham x standQty.

        BOM "flatting" da quy san standQty VE TOP MODEL, khong phai ty le rieng
        giua cha va con. Vi du A -> B ty le 2, B -> C ty le 3 thi bang co:
            top=A parent=A child=B standQty=2
            top=A parent=B child=C standQty=6   <- da nhan san 2x3
            top=B parent=B child=C standQty=3
        Kiem chung tren du lieu TMS: duoi top T695201, PKPB16 ghi 0.11575
        (= 0.00463 x 25) trong khi cay rieng cua T695201-PK0 ghi 25.
        => CHI nhan mot lan voi nhu cau cua top; di dan theo cay la nhan doi.

        Mot vat tu co the xuat hien duoi nhieu cha trong cung mot top -> cong lai.
        """
        need: Dict[str, float] = defaultdict(float)
        names: Dict[str, str] = {}
        kinds: Dict[str, str] = {}
        tops_seen: set = set()

        for r in bom_rows:
            top, ch = _code(r.get("topCode")), _code(r.get("childCode"))
            if not (top and ch):
                continue
            child = r.get("childCode") or {}
            if child.get("name"):
                names.setdefault(ch, str(child["name"]))
            mt = _name(child.get("materialType"))
            if mt:
                kinds.setdefault(ch, mt)
            qty_top = fg_demand.get(top)
            if qty_top is None:
                continue
            tops_seen.add(top)
            sq = _f(r.get("standQty"))
            if sq is not None:  # B71b: o rac -> bo qua dong
                need[ch] += qty_top * sq

        missing = [fg for fg in fg_demand if fg not in tops_seen]
        return dict(need), names, kinds, missing

    # ---------------------------------------------------------------- views
    def _view_coverage(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        need, bom_names, kinds, missing = self._explode(data["bom"], data["fg_demand"])
        wh, line, sup = data["wh"], data["line"], data["supplier"]
        names = {**bom_names, **data["names"]}

        rows: List[Dict[str, Any]] = []
        for mat, required in need.items():
            required = round(required, 2)
            s_wh = round(wh.get(mat, 0.0), 2)
            s_line = round(line.get(mat, 0.0), 2)
            s_sup = round(sup.get(mat, 0.0), 2)
            available = round(s_wh + s_line, 2)
            waiting_gr = round(data["incoming"].get(mat, 0.0), 2)
            _tr = data["transit"].get(mat) or {}
            on_the_way = round(_tr.get("soon", 0.0), 2)
            after_period = round(_tr.get("late", 0.0), 2)
            incoming = round(on_the_way + waiting_gr, 2)
            shortage = round(max(0.0, required - available), 2)
            # Thieu ngay bay gio va thieu sau khi hang dang cho ve la HAI viec khac
            # nhau: mot cai la "phai mua them", cai kia chi la "phai giuc giao dung hen".
            after = round(max(0.0, required - available - incoming), 2)
            if shortage <= 0:
                verdict = "Đủ"
            elif after <= 0:
                verdict = "Đủ nếu hàng về đúng hẹn"
            else:
                verdict = "Thiếu"
            rows.append({
                "material_code": mat,
                "material_name": names.get(mat, ""),
                "material_type": kinds.get(mat, ""),
                "required_qty": required,
                "stock_qty": s_wh,
                "line_stock_qty": s_line,
                "available_qty": available,
                "in_transit_qty": on_the_way,
                "pending_receipt_qty": waiting_gr,
                "incoming_qty": incoming,
                "eta": _tr.get("eta") or "",
                "shortage_qty": shortage,
                "shortage_after_inbound_qty": after,
                "after_period_qty": after_period,
                "conclusion": verdict,
                "supplier_stock_qty": s_sup,
            })
        # Thieu nhieu nhat len dau: do la thu nguoi dung phai xu ly truoc.
        rows.sort(key=lambda r: (-(r["shortage_after_inbound_qty"] or 0), -(r["shortage_qty"] or 0), -(r["required_qty"] or 0)))
        if missing:
            logger.warning("[SUPPLY] khong co BOM cho thanh pham: %s", ", ".join(missing))
        return rows

    def _view_stock(self, wh_rows: List[dict], line_rows: List[dict], sup_rows: List[dict],
                    factory: str, raw: str = "", scope: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """Ton theo vat tu: trong kho / tren line / o nha cung cap.

        The source comes from the frame scope only (ontology nguon_ton).
        A scope set keeps the union of the asked sources' columns
        (nxt -> stock_qty, tren_line -> line_stock_qty, ncc ->
        supplier_stock_qty) and keeps a row when at least one asked source
        is non-zero; it never carries factory_stock_qty. One source, or no
        source stated, keeps the current behaviour byte for byte (a single
        tren_line still keeps stock_qty beside line_stock_qty). Rows sort by
        the asked columns in ontology order: line, supplier, warehouse.
        raw is kept for callers that pass the question along, it never
        decides the source.
        """
        wh = self._stock_by_material(wh_rows)
        line = self._stock_by_material(line_rows)
        sup = self._stock_by_material(sup_rows)
        names = self._material_names(wh_rows, line_rows, sup_rows)
        sources = _scope_keys("nguon_ton", (scope or {}).get("nguon_ton")) if isinstance(scope, dict) else set()
        only_line = "tren_line" in sources
        only_sup = "ncc" in sources
        only_wh = "nxt" in sources
        mats = set(wh) | set(line) | set(sup)
        rows = []
        for m in mats:
            w, l, s = round(wh.get(m, 0.0), 2), round(line.get(m, 0.0), 2), round(sup.get(m, 0.0), 2)
            if not self._stock_keep(only_line, only_sup, l, s, only_wh, w):
                continue
            row = {"material_code": m, "material_name": names.get(m, "")}
            if not sources:
                # No source asked: every column, including the factory total.
                row["stock_qty"] = w
                row["line_stock_qty"] = l
                row["supplier_stock_qty"] = s
                # Factory total (warehouse + line); supplier stock stays separate.
                row["factory_stock_qty"] = round(w + l, 2)
            else:
                # Asked sources only, union of their columns; never factory_stock_qty.
                if only_wh or (only_line and not only_sup):
                    row["stock_qty"] = w
                if only_line:
                    row["line_stock_qty"] = l
                if only_sup:
                    row["supplier_stock_qty"] = s
            row["factoryCode"] = factory
            rows.append(row)
        if not sources:
            keys: Tuple[str, ...] = ("factory_stock_qty",)
        else:
            keys = self._stock_sort_keys(only_line, only_sup, only_wh)
        rows.sort(key=lambda r: tuple(-(r.get(k) or 0) for k in keys))
        logger.info("[SUPPLY] ton kho %s: %d ma vat tu", factory, len(rows))
        return rows

    @staticmethod
    def _stock_keep(only_line: bool, only_sup: bool, line_qty: float, sup_qty: float,
                    only_wh: bool = False, wh_qty: float = 0.0) -> bool:
        """Keep a row when at least one asked source is non-zero; no source asked keeps every row."""
        if not (only_line or only_sup or only_wh):
            return True
        return bool((line_qty if only_line else 0.0) or (sup_qty if only_sup else 0.0)
                    or (wh_qty if only_wh else 0.0))

    @staticmethod
    def _stock_sort_keys(only_line: bool, only_sup: bool, only_wh: bool = False) -> Tuple[str, ...]:
        """Sort keys in ontology order of the asked sources: line, supplier, warehouse."""
        keys = []
        if only_line:
            keys.append("line_stock_qty")
        if only_sup:
            keys.append("supplier_stock_qty")
        if only_wh:
            keys.append("stock_qty")
        return tuple(keys) if keys else ("supplier_stock_qty",)

    def _view_stock_dw(self, dw_rows: List[Dict[str, Any]], factory: str, raw: str = "",
                       scope: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """Ton chot ky tu kho: mot dong = vat tu x don vi, moi scope mot cot.

        KHONG co cot "factory_stock_qty" (Ton tai nha may): do la cong kho + line (khac scope), luat kho cam (kho-du-lieu-MES.md).
        Vat tu ghi hai don vi -> hai dong, khong cong kg voi cai. The source comes
        from the frame scope only (ontology nguon_ton); raw never decides it.
        """
        col = {"warehouse": "stock_qty", "line": "line_stock_qty", "supplier": "supplier_stock_qty"}
        sources = _scope_keys("nguon_ton", (scope or {}).get("nguon_ton")) if isinstance(scope, dict) else set()
        only_line = "tren_line" in sources
        only_sup = "ncc" in sources
        only_wh = "nxt" in sources
        grouped: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for r in dw_rows:
            c = col.get(r["scope"])
            if not c or not r["material_code"]:
                continue
            key = (r["material_code"], r["unit"])
            row = grouped.get(key)
            if row is None:
                row = grouped[key] = {"material_code": key[0], "material_name": r["material_name"], "unit": key[1],
                                      "stock_qty": 0.0, "line_stock_qty": 0.0, "supplier_stock_qty": 0.0}
            if not row["material_name"] and r["material_name"]:
                row["material_name"] = r["material_name"]
            # (vat tu, scope, don vi) la khoa cua cau SQL -> moi o chi nhan mot dong; cong phong khi kho tra trung
            row[c] = round(row[c] + r["closing_qty"], 2)
        rows = []
        for row in grouped.values():
            if not self._stock_keep(only_line, only_sup, row["line_stock_qty"],
                                    row["supplier_stock_qty"], only_wh, row["stock_qty"]):
                continue
            if sources:
                # Asked sources only, union of their columns (a single line
                # keeps the warehouse column as before; no factory_stock_qty here).
                if not (only_wh or (only_line and not only_sup)):
                    row.pop("stock_qty")
                if not only_line:
                    row.pop("line_stock_qty")
                if not only_sup:
                    row.pop("supplier_stock_qty")
            row["factoryCode"] = factory
            rows.append(row)
        if sources:
            keys: Tuple[str, ...] = self._stock_sort_keys(only_line, only_sup, only_wh)
        else:
            keys = ("stock_qty", "line_stock_qty")
        rows.sort(key=lambda r: tuple(-(r.get(k) or 0) for k in keys) + (r["material_code"], r["unit"]))
        return rows

    @staticmethod
    async def _read_dw(factory: str, month: str, read: Any = None,
                       period: Any = None) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
        """(ky da dong, du lieu ky) tu kho; None = ky mo / thieu gio / kho loi -> duong API.

        `read` = ham doc kho (factory, month) sau khi biet ky da dong; mac dinh ton chot ky (stock_month). B09c2b1
        truyen dw_reader.stock_period: cung luat ky dong / fallback, chi khac bang doc.
        `period` = ham (factory, month) -> ky da dong {start_vn, end_vn, ...} hoac None; mac dinh ky INVENTORY
        (closed_period). B09d1 truyen thang lich da dong (calendar_range_closed) — cung luat fallback."""
        from app.adapters import dw_reader

        try:
            period = await (period or dw_reader.closed_period)(factory, month)
            if period is None:
                return None  # ky mo / chua co trong kho: so dang chay phai lay tu API
            if period.get("start_vn") is None or period.get("end_vn") is None:
                # Ky thieu gio mo/dong: khong ghi duoc "tu .. den .." -> khong coi la da dong
                logger.warning("[DW] fallback ky %s %s thieu gio mo/dong", factory, month)
                return None
            got = await (read or dw_reader.stock_month)(factory, month)
        except dw_reader.DwUnavailable as e:
            # Thong diep DwUnavailable da che (loi noi/cau hinh kho chi con ten loai, B54s2); van qua _scrub lan nua
            logger.warning("[DW] fallback %s", dw_reader._scrub(str(e)))
            return None
        except Exception as e:  # noqa: BLE001 — loi la (sai kieu dong, bug) khong duoc lam vo cau hoi
            # Chi ghi ten loi: noi dung co the chua tham so/khoa. CancelledError la BaseException -> van ne tiep.
            logger.warning("[DW] fallback loi khong luong truoc %s", type(e).__name__)
            return None
        return period, got

    async def _dw_checked(self, plan: Dict[str, Any], factory: str, month: str, read: Any = None,
                          period: Any = None) -> Optional[Tuple[str, Dict[str, Any], Dict[str, Any]]]:
        """Cong vao kho chung cho moi cau hoi ton (B10a ton chot ky, B09c2b1 nhap/xuat/ton) va B09d1 (loi theo thang
        lich): (ma goc, ky, du lieu) hoac None = khong du dieu kien / loi -> goi API. `read`, `period` nhu _read_dw;
        `month` con la thang gui kem lan kiem token /stock-closing-report.

        Chi khi request co token MES cua nguoi dung (chu SP 30/09): token la bang chung nguoi hoi co quyen xem
        MES; request khong token (eval, goi noi bo) giu duong API nhu cu.
        B10b2: token khac rong chua du — MES phai xac nhan token do xem duoc ton cua DUNG nha may (_token_ok), neu
        khong bat DW_READ_ENABLED la mo loi di vong qua quyen MES.
        B10d: `factory` la routing key. Kho sun_core la ban sao MES PRODUCTION -> chi routing key production (TMS,
        FAC01_PROD, DJVN, DJVN1_PROD) duoc doc kho. FAC01/DJVN1/*_CLOUD/*_TEST la MES TEST tren 113: tra so prod cho
        nguoi dung test la sai nguon, va token test khong chung minh duoc quyen tren prod -> di API, khong kiem token.
        Truoc B10d dieu kien la `factory in (FAC01, DJVN1)` — nguoc hoan toan."""
        from app.adapters import dw_reader
        from app.planner.factory_registry import api_code, is_production

        # B10f: cung ham lam sach voi header -> token kiem quyen la token gui MES ("Bearer x" -> "x", rong -> khong)
        # BAI 54 v5: token_nguoi_hoi (khong phai token_tu_plan): token hong -> TokenHong noi len o day, khong bi doi
        # thanh "khong token" roi lui ve duong API im lang. None (khai khong token / dich_vu) -> duong API nhu cu.
        token = auth_plan.token_nguoi_hoi() or ""
        if not dw_reader.enabled() or not token or not is_production(factory):
            return None
        # Kho luu factory theo ma goc (FAC01/DJVN1), khong theo routing key
        code = api_code(factory)
        # Kiem token (~7 s khi cache nguoi) va doc kho chay SONG SONG: tong thoi gian ~ max(hai viec), khong cong
        # don. So kho chi duoc tra khi lan kiem xong va dat; kiem bi tu choi / loi -> bo ket qua kho du da doc xong.
        chk = asyncio.ensure_future(self._token_ok(factory, token, month))
        # B09d1a: mot loi goi duy nhat (None = mac dinh cua _read_dw) -> mot cho de kiem/dot bien ma goc vs routing key
        rd = asyncio.ensure_future(self._read_dw(code, month, read, period))
        try:
            ok = await chk
        except BaseException:
            _drop(rd)
            raise
        if not ok:
            _drop(rd)
            return None
        res = await rd
        if res is None:
            return None
        period, got = res
        return code, period, got

    async def _stock_from_dw(self, plan: Dict[str, Any], factory: str, month: str,
                             raw: str) -> Optional[List[Dict[str, Any]]]:
        """B10a: ton cua ky INVENTORY DA DONG doc tu kho (closing_qty). None = khong du dieu kien / loi -> goi API.
        Dieu kien doc kho: _dw_checked."""
        from app.adapters import dw_reader

        res = await self._dw_checked(plan, factory, month)
        if res is None:
            return None
        code, period, got = res
        # Loc TRUOC roi moi kiem rong: kho co dong nhung toan ma rong / scope la thi bang ra rong
        scope = _scope_from_plan(plan)
        rows = self._view_stock_dw(got["rows"], factory, raw, scope)
        if not rows and not _scope_keys("nguon_ton", scope.get("nguon_ton")):
            logger.warning("[DW] fallback kho khong co dong ton %s %s", code, month)
            return None
        start, end = dw_reader.fmt_vn(period["start_vn"]), dw_reader.fmt_vn(period["end_vn"])
        snap = got["snapshot"]
        data_notes.mark_origin(data_notes.ORIGIN_KHO, snap)
        data_notes.ghi_cau("sup_ton_chot", m=month, s=start, e=end, code=code,
                           snap=lambda lg: snap or ktl.cau("mes_ngay_khong_ro", lg))
        logger.info("[DW] ton chot ky %s (%s) %s: %d dong (ban sao %s)", code, factory, month, len(rows), snap or "?")
        return rows

    # ------------------------------------------------- nhap / xuat / ton theo ky (B09c2b1)
    @staticmethod
    def _stock_inout(raw: str) -> bool:
        """Cau hoi bien dong ton ("nhap xuat ton", "xuat nhap ton", "bien dong ton") thay vi ton tai mot thoi diem.
        Phai co ca nhap lan xuat (hoac "bien dong"): "nhap kho thang 8" / "xuat kho" la cau khac, giu bang ton cu.
        B09c2b3: "NXT" (viet tat quen tay) va "nhap xuat kho" (khong chu "ton") cung la bao cao nay — nhap va xuat
        phai lien nhau: "nhap kho, xuat kho" la hai cau hoi rieng, khong nhan."""
        import re as _re

        if _re.search(r"(nh[ậa]p\W{0,3}xu[ấa]t|xu[ấa]t\W{0,3}nh[ậa]p)\W{0,3}(t[ồo]n|kho)"
                      r"|bi[ếe]n\s*[đd][ộo]ng\s*(c[ủu]a\s*)?t[ồo]n", raw, _re.IGNORECASE):
            return True
        # B09c2b5 (a): "nxt" chi la viet tat khi dung rieng. Ma = dinh chu/so/`_` o hai
        # phia, hoac theo sau la gach + so ("NXT-01", ke ca cach quanh gach — cung luat
        # B09c2b5a cua thuc_the._la_ma_gach_so). Gach + chu cai KHONG phai ma: "NXT-T8"
        # la bao cao NXT ky T8 (test_b09c2b3_pha bat phai nhan) nen van nhan; khoang trang
        # tach roi ("NXT 01") cung khong phai ma dinh.
        # Chi dich toan-chieu-rong sang ASCII cho nhanh nxt ("ＮＸＴ" -> "nxt",
        # "１" -> "1", khoang rong U+3000 -> khoang trang): KHONG dung NFKC toan cuc,
        # vi NFKC ghep ca chu tach dau (NFD) thanh dang ghep va pha test_b09c2b1_pha (U)
        # — test do khang dinh chuoi NFD phai truot regex hien tai.
        _fw = str.maketrans({chr(0xFF01 + i): chr(0x21 + i) for i in range(94)})
        _fw[0x3000] = " "
        t = raw.translate(_fw)
        for m in _re.finditer(r"nxt", t, _re.IGNORECASE):
            truoc = t[m.start() - 1] if m.start() > 0 else ""
            sau = t[m.end():]
            if truoc and (truoc.isalnum() or truoc == "_"):
                continue
            if sau and (sau[0].isalnum() or sau[0] == "_"):
                continue
            if _re.match(r" ?- ?\d", sau):
                continue
            return True
        return False

    @staticmethod
    def _inout_cols() -> List[Tuple[str, str, str]]:
        """(cot API, cot kho, khoa cot cua bang) theo thu tu bang. Cot API/kho lay tu check_api.STOCK_PERIOD_COLS —
        cung danh sach K21 da doi chieu kho = API — de hai duong khong lech ten cot. currentQty khong hien (tru ky mo).
        BAI 56 v5: khoa cot cua bang = chinh khoa API (nhan vi/en/ko o columns.NHAN), khong phai chu tieng Viet."""
        from app.dw.check_api import STOCK_PERIOD_COLS

        hien = ("monthStartQty", "grToWH", "exceptGR", "adjustIncrease", "giToLine", "exceptGI", "adjustDecrease",
                "closingQty", "gap")
        return [(a, k, a) for a, k in STOCK_PERIOD_COLS.items() if a in hien]

    def _inout_table(self, recs: List[Tuple[str, str, Dict[str, float]]], factory: str,
                     current_as_closing: bool = False) -> Tuple[List[Dict[str, Any]], bool]:
        """recs = (ma, ten, {cot API: so}) -> (dong bang, co hien cot Chenh lech). Chu SP 02/10: Ton cuoi ky =
        closingQty (ton chot), Chenh lech (gap = closingQty - currentQty) chi hien khi co o khac 0.
        current_as_closing: ky chua chot, closingQty rong -> Ton cuoi ky = currentQty, khong co gap."""
        cols = self._inout_cols()
        rows: List[Dict[str, Any]] = []
        for code, name, v in recs:
            row: Dict[str, Any] = {"material_code": code, "material_name": name}
            for api, _kho, khoa in cols:
                src = "currentQty" if (api == "closingQty" and current_as_closing) else api
                # So am (vd RETURN am, chu SP 02/10) giu nguyen so MES, khong cat ve 0.
                # "+ 0.0": round(-0.0004, 3) = -0.0, bang se hien "-0.0" — cong 0.0 bien -0.0 thanh 0.0
                x = v.get(src, 0.0)
                row[khoa] = None if x is None else round(x, 3) + 0.0  # B71b: o rac -> trong
            rows.append(row)
        show_gap = not current_as_closing and any(r["gap"] is not None and abs(r["gap"]) > 1e-9 for r in rows)
        for r in rows:
            if not show_gap:
                r.pop("gap", None)
            r["factoryCode"] = factory
        rows.sort(key=lambda r: (-(r["closingQty"] or 0), r["material_code"]))
        return rows, show_gap

    def _view_inout_dw(self, dw_rows: List[Dict[str, Any]],
                       factory: str) -> Tuple[List[Dict[str, Any]], bool, int, int]:
        """Dong fact_stock_period -> (bang, co cot Chenh lech, so vat tu khong co ton dau ky trong kho,
        so vat tu bi trung dong)."""
        cols = self._inout_cols()
        recs: Dict[str, Tuple[str, Dict[str, float]]] = {}
        unknown_codes = set()
        dup_codes = set()
        for r in dw_rows:
            mc = r.get("material_code")
            if not mc:
                continue
            vals = {api: _f(r.get(kho)) for api, kho, _l in cols}
            if mc in recs:
                # SQL chi lay ky co end_utc muon nhat, nhung hai ky cung end_utc van ra hai dong cung ma. Bang
                # khong duoc co hai dong mot vat tu -> cong don va bao (B09c2b3), khong lang le bo mot ky.
                dup_codes.add(mc)
                acc = recs[mc][1]
                for k, x in vals.items():
                    if x is None:
                        continue  # B71b: o rac khong cong nhu 0
                    acc[k] = x if acc[k] is None else acc[k] + x
            else:
                recs[mc] = (r.get("material_name") or "", vals)
            if not r.get("start_known"):
                unknown_codes.add(mc)
        if dup_codes:
            logger.warning("[DW] fact_stock_period %s: %d vat tu trung dong (hai ky cung end_utc?), da cong don: %s",
                           factory, len(dup_codes), sorted(dup_codes)[:10])
        rows, show_gap = self._inout_table([(mc, nm, v) for mc, (nm, v) in recs.items()], factory)
        return rows, show_gap, len(unknown_codes), len(dup_codes)

    async def _inout_from_dw(self, plan: Dict[str, Any], factory: str, month: str) -> Optional[List[Dict[str, Any]]]:
        """Nhap/xuat/ton ky INVENTORY da dong tu kho (fact_stock_period). Cung cong _dw_checked voi ton chot ky."""
        from app.adapters import dw_reader

        res = await self._dw_checked(plan, factory, month, dw_reader.stock_period)
        if res is None:
            return None
        code, period, got = res
        rows, show_gap, unknown, dups = self._view_inout_dw(got["rows"], factory)
        if not rows:
            logger.warning("[DW] fallback kho khong co dong nhap/xuat/ton %s %s", code, month)
            return None
        start, end = dw_reader.fmt_vn(period["start_vn"]), dw_reader.fmt_vn(period["end_vn"])
        snap = got["snapshot"]
        data_notes.mark_origin(data_notes.ORIGIN_KHO, snap)
        gap = (lambda lg: ktl.cau("sup_gap", lg)) if show_gap else ""
        data_notes.ghi_cau("sup_nxt_kho", m=month, s=start, e=end, gap=gap, code=code,
                           snap=lambda lg: snap or ktl.cau("mes_ngay_khong_ro", lg))
        if unknown:
            # Ky dau cua kho: khong co ton chot thang truoc -> Ton dau ky = 0 o kho, tren MES co the khac (muc 5b)
            data_notes.ghi_cau("sup_nxt_ton_dau0", m=month, n=unknown)
        if dups:
            data_notes.ghi_cau("sup_nxt_ky_trung", n=dups)
        logger.info("[DW] nhap/xuat/ton %s (%s) %s: %d vat tu (ban sao %s)", code, factory, month, len(rows),
                    snap or "?")
        return rows

    def _view_inout_api(self, api_rows: List[dict], factory: str, month: str) -> List[Dict[str, Any]]:
        """/stock-closing-report tra theo NHAN -> gop theo material.code (nhu K21). Ky chua chot: MES de closingQty
        rong/0 thi Ton cuoi ky = currentQty (ton hien tai) va ghi ro; con co so thi dung closingQty."""
        keys = [a for a, _k, _l in self._inout_cols()] + ["currentQty"]
        agg: Dict[str, Dict[str, Optional[float]]] = {}
        names = self._material_names(api_rows)
        for r in api_rows:
            mc = _code((r or {}).get("material"))
            if not mc:
                continue
            acc = agg.setdefault(mc, {k: None for k in keys})
            for k in keys:
                x = _f(r.get(k))
                if x is not None:  # B71b2: o rac bo qua; acc khoi None de cot toan rac ra None, khong bia 0
                    acc[k] = x if acc[k] is None else acc[k] + x
        no_closing = bool(agg) and all(abs(v["closingQty"] or 0.0) < 1e-9 for v in agg.values()) \
            and any(abs(v["currentQty"] or 0.0) > 1e-9 for v in agg.values())
        # Thang VN hien tai tro di chac chan chua dong ky; thang cu ma closingQty rong cung coi la chua chot
        # (B64-8: luat "thang da qua" o gio_vn, cung dong ho bi gia trong test nhu cac cho khac)
        is_open = not gio_vn.thang_da_qua(month) or no_closing
        rows, show_gap = self._inout_table([(mc, names.get(mc, ""), v) for mc, v in agg.items()], factory,
                                           current_as_closing=no_closing)
        # Ky mo, MES moi chot mot phan vat tu: dong chua chot co closingQty 0 du con hang. Khong doi so (so MES),
        # chi noi ro de nguoi doc khong hieu la het hang (B09c2b3)
        part_open = 0 if no_closing else sum(1 for v in agg.values()
                                             if abs(v["closingQty"] or 0.0) < 1e-9 and abs(v["currentQty"] or 0.0) > 1e-9)
        if no_closing:
            data_notes.ghi_cau("sup_nxt_api_hien_tai", m=month)
        elif is_open:
            data_notes.ghi_cau("sup_nxt_api_chua_chot", m=month)
            if part_open:
                data_notes.ghi_cau("sup_nxt_api_mot_phan", m=month, n=part_open)
        else:
            # Cung cau giai thich cot Chenh lech nhu duong kho: cot nay chi hien khi co o khac 0
            gap = (lambda lg: ktl.cau("sup_gap", lg)) if show_gap else ""
            data_notes.ghi_cau("sup_nxt_api", m=month, gap=gap)
        logger.info("[SUPPLY] nhap/xuat/ton %s %s qua API: %d vat tu (ky %s)", factory, month, len(rows),
                    "mo" if is_open else "dong")
        return rows

    def _view_demand(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Nhu cau theo thanh pham, kem ton thanh pham dang co."""
        wh, line = data["wh"], data["line"]
        names = data["names"]
        rows = []
        for fg, qty in sorted(data["fg_demand"].items(), key=lambda kv: -kv[1]):
            s_wh = round(wh.get(fg, 0.0), 2)
            s_line = round(line.get(fg, 0.0), 2)
            avail = round(s_wh + s_line, 2)
            rows.append({
                "product_code": fg,
                "product_name": names.get(fg, ""),
                "demand_qty": round(qty, 2),
                "stock_qty": s_wh,
                "line_stock_qty": s_line,
                "remaining_qty": round(max(0.0, qty - avail), 2),
            })
        return rows

    # ----------------------------------------------------------------- entry
    async def execute(self, plan: Dict[str, Any]) -> List[Dict[str, Any]]:
        # BAI 54 v4: plan khong con la nguon token; header moi luot MES dung o auth_plan.authorization (bao dam). Doc
        # khai bao o DAU cua chi de bao som: chua khai / hong noi TRUOC loi tham so (ThieuNhaMay...), khong chep di dau.
        auth_plan.token_nguoi_hoi()
        filters = plan.get("filters") or {}
        # B10g: thieu nha may -> ThieuNhaMay (app hoi lai), khong lui ve FAC01 = MES TEST
        from app.planner.factory_registry import routing_key_bat_buoc
        factory = routing_key_bat_buoc(filters.get("factoryCode"))
        date_from = str(filters.get("from") or "")
        if not date_from:
            date_from = gio_vn.ky_mac_dinh()[0].isoformat()
            logger.info("[SUPPLY] thieu moc thoi gian -> lay thang hien tai %s", date_from)
        month = date_from[:7]

        common = self._common(factory)

        raw = str(plan.get("raw_query") or "").lower()

        # "Ton kho thang 9": CHI can 3 bao cao ton, khong keo nhu cau / BOM / hang ve.
        # Truoc day cau nay khong khop loai du lieu nao va bi mac dinh thanh SAN
        # LUONG -> nguoi hoi ton kho nhan ve bang san xuat.
        if str((plan.get("fixed_params") or {}).get("view") or "") == "stock":
            if self._stock_inout(raw):
                # B09c2b1: bien dong ton cua ky — kho neu ky da dong + token hop le, con lai mot bao cao API
                dw_rows = await self._inout_from_dw(plan, factory, month)
                if dw_rows is not None:
                    return dw_rows
                api_rows = await self._fetch(factory, "/stock-closing-report/search", {**common, "month": month})
                return self._view_inout_api(api_rows, factory, month)
            dw_rows = await self._stock_from_dw(plan, factory, month, raw)
            if dw_rows is not None:
                return dw_rows
            wh_rows, line_rows, sup_rows = await asyncio.gather(
                self._fetch(factory, "/stock-closing-report/search", {**common, "month": month}),
                self._fetch(factory, "/line-stock-report/search", {**common, "month": month, "searchType": "line"}),
                self._fetch(factory, "/supplier-stock-report/search", {**common, "month": month, "searchType": ""}),
            )
            return self._view_stock(wh_rows, line_rows, sup_rows, factory, raw, _scope_from_plan(plan))

        # PR-SCOPE: the demand source comes from the frame scope (ontology
        # nguon_nhu_cau -> giao_hang / shipping), never from wording regex.
        _scope = _scope_from_plan(plan)
        use_shipping = _scope_key("nguon_nhu_cau", _scope.get("nguon_nhu_cau")) == "giao_hang"

        need_src = (
            self._fetch(factory, "/shipping/search-v2", {**common, "from": month, "to": month})
            if use_shipping else
            self._fetch(factory, "/demand/detail/search-v2",
                        {**common, "month": month, "oldDemandVersion": "false", "state": "RUNNING"})
        )
        month_start = month + "-01"
        from calendar import monthrange as _mr
        _y, _m = int(month[:4]), int(month[5:7])
        month_end = "%s-%02d" % (month, _mr(_y, _m)[1])
        gr_rng = {"from": month_start, "to": month_end, "grStatuses": GR_STATUSES}

        demand_rows, bom_rows, wh_rows, line_rows, sup_rows, gr_buy, gr_make, inbound_rows = await asyncio.gather(
            need_src,
            self._fetch(factory, "/bom/flatting-bom/search",
                        {**common, "searchBy": "flatting-bom", "from": "2022-01-01", "to": "2099-12-31",
                         "bomStatus": "APPROVED", "state": "RUNNING"}),
            self._fetch(factory, "/stock-closing-report/search", {**common, "month": month}),
            self._fetch(factory, "/line-stock-report/search", {**common, "month": month, "searchType": "line"}),
            self._fetch(factory, "/supplier-stock-report/search", {**common, "month": month, "searchType": ""}),
            self._fetch(factory, "/gr/purchase/search", {**common, **gr_rng}),
            self._fetch(factory, "/gr/production/search", {**common, **gr_rng}),
            # Quet RONG: from/to cua API la ngay TAO chung tu, khong phai ngay ve.
            self._fetch(factory, "/inbound-delivery/search",
                        {**common, "from": "2022-01-01", "to": "2099-12-31"}),
        )

        fg_demand, skipped = self._demand_by_fg(demand_rows, approved_only=not use_shipping)
        if skipped:
            logger.info("[SUPPLY] bo qua %d dong nhu cau (chua duyet hoac thieu ma thanh pham)", skipped)
        source = "Kế hoạch giao hàng" if use_shipping else "Nhu cầu đã duyệt"

        # Nha may khong lap ban nhu cau (DJVN) nhung co cam ket giao hang ->
        # dung ban giao hang thay vi tra bang rong. Ghi ro nguon o cot "Nguồn".
        if not fg_demand and not use_shipping and not demand_rows:
            ship_rows = await self._fetch(factory, "/shipping/search-v2",
                                          {**common, "from": month, "to": month})
            fg_demand, _ = self._demand_by_fg(ship_rows, approved_only=False)
            if fg_demand:
                source = "Kế hoạch giao hàng"
                logger.info("[SUPPLY] %s khong co ban nhu cau thang %s -> dung ke hoach giao hang",
                            factory, month)

        if not fg_demand:
            # Rong vi LY DO CU THE -> noi that, dung de nguoi dung tuong he thong hong.
            # BAI 56 v5: ma + tham so tho; cau vi/en/ko o khung_tra_loi (app._empty_result_core dung theo ngon ngu)
            if demand_rows and skipped == len(demand_rows) and not use_shipping:
                plan["_empty_note"] = {"ma": "sp_nc_chua_duyet", "m": month, "n": len(demand_rows)}
            else:
                plan["_empty_note"] = {"ma": "sp_nc_trong", "m": month}
            logger.info("[SUPPLY] %s", plan["_empty_note"])
            return []

        data = {
            "fg_demand": fg_demand,
            "bom": bom_rows,
            "wh": self._stock_by_material(wh_rows),
            "line": self._stock_by_material(line_rows),
            "supplier": self._stock_by_material(sup_rows),
            "names": self._material_names(wh_rows, line_rows, sup_rows, gr_buy, gr_make),
            "transit": self._in_transit(inbound_rows, month_end),
            "incoming": {
                k: v for k, v in (
                    lambda a, b: {m: a.get(m, 0.0) + b.get(m, 0.0) for m in set(a) | set(b)}
                )(self._incoming_by_material(gr_buy), self._incoming_by_material(gr_make)).items()
            },
        }

        view = str((plan.get("fixed_params") or {}).get("view") or "coverage")
        rows = self._view_demand(data) if view == "demand" else self._view_coverage(data)
        logger.info("[SUPPLY] %s thang %s: %d thanh pham (nguon: %s) -> %d dong ket qua",
                    factory, month, len(fg_demand), source, len(rows))
        for r in rows:
            # Nguoi dung phai thay nhu cau lay tu dau moi tin duoc ket luan du/thieu.
            r["demand_source"] = source
            r.setdefault("factoryCode", factory)
        return rows


_service: Optional[SupplyService] = None


def get_supply_service() -> SupplyService:
    global _service
    if _service is None:
        _service = SupplyService()
    return _service
