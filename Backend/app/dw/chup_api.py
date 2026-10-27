# -*- coding: utf-8 -*-
"""B05a — Chup snapshot API MES cho check_api (job dem). CHUA chay that: goi MES that can chu san pham duyet so luot.

  python -m app.dw.chup_api                       # chup vao $DW_API_SNAPSHOTS (hoac tests/eval/snapshots)
  python -m app.dw.chup_api --root <thu muc> --tran 10

Chi chup danh sach check_api.YEU_CAU_CHUP (hang so dung chung, test buoc phu moi cau/ky cua 23 cau). Bo cuc theo
docs/kho-du-lieu-MES.md muc 5 (B04e/B04f):
  * moi nha may ghi vao thu muc tam `<root>/<TMS|DJVN>/.<YYYY-MM-DD>.<ngau nhien>.tmp/` (mkdtemp: hai lan chay khong
    bao gio ghi chung mot thu muc), dinh dang ban ghi giong tests/eval/mes_recorder.py (ten file = cung ham bam);
  * lat trang TUAN TU page=0..totalPages-1 trong mot lan chay: check_api coi trang so lon chup som hon trang so nho la
    chay lai chet do;
  * du moi trang moi yeu cau cua nha may -> doi ten thanh `<YYYY-MM-DD>/` (da co -> `<YYYY-MM-DDTHHMM>`); hong giua
    chung -> KHONG doi ten, thu muc tam de nguyen (chup_api khong xoa gi; don_dep xoa thu muc tam > 7 ngay),
    check_api bo qua ten '.';
  * tran cung MAX_CALLS luot HTTP moi lan chay (--tran chi ha duoc, khong nang duoc).
Cau hinh lay tu env giong backend: MES_FACTORY_BASE_URLS (JSON; CHI khoa production: TMS/DJVN, roi FAC01_PROD/
DJVN1_PROD, roi bien MES_FACTORY_BASE_URL_TMS|DJVN / _FAC01_PROD|_DJVN1_PROD — khoa FAC01/DJVN1/_CLOUD/_TEST
va bien MES_FACTORY_BASE_URL_FAC01|DJVN1 la MES TEST, khong bao gio dung), MES_FACTORY_DEFAULT_PARAMS (factoryPks,
cung thu tu khoa), EXTERNAL_API_PREFIX, EXTERNAL_API_TOKEN / MES_API_TOKEN, EXTERNAL_API_FEATURE_CODE. Khong bao gio
in token; URL chi in scheme://host:port, URL co user@ / ? / # bi tu choi (ma 2).

Ma thoat: 0 = moi nha may chup du; 1 = co nha may hong (nha may du van doi ten); 2 = thieu cau hinh, khong goi MES.
Dong cuoi `KET QUA: ...` de job dem doc. Doc lap voi app.settings (giong load_raw / check_api).
"""
import argparse
import contextlib
import gzip
import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from urllib.parse import quote, quote_plus, urlsplit

import httpx

from app.adapters import mes_cau_hinh
from app.dw import check_api as ca
from app.dw import gio_vn
from app.planner.factory_registry import validate_factory_mapping  # MUSE-BAI57: kiem khoa anh xa

# 23 cau hien can ~18 luot (17 yeu cau, loi TMS 07..08 co 2 trang). Tran cung chan vong lat trang hong (totalPages
# khong ngung tang) hay danh sach yeu cau phinh ra lam cham MES that
MAX_CALLS = 25
PAGE_SIZE = 500
TIMEOUT = 120
PREFIX_DEFAULT = "/api/rest/v1"
# factoryPks khi MES_FACTORY_DEFAULT_PARAMS khong co (gia tri cua snapshot 18/09)
# Anh xa theo nha may: khoa phai == nha may song, kiem luc nap.
DEFAULT_PKS = {"FAC01": "FAC01-6", "DJVN1": "DJVN1-13"}
validate_factory_mapping(DEFAULT_PKS, "chup_api.DEFAULT_PKS")
# Tham so recorder bo khoi khoa ten file (giu dung ham bam cua mes_recorder._key)
_IGNORED_PARAMS = {"_t", "timestamp"}

EXIT_OK, EXIT_PART, EXIT_CONFIG = 0, 1, 2

# Ten thu muc chup theo ngay VN cho khop ten log job_dem (113 chay UTC: 01:30 VN Chu nhat = 18:30 UTC Thu bay)
VN = gio_vn.VN
MASK = "***"
# Feature code ngan hon muc nay khong che (xem config)
MIN_SECRET = 6
# requestId MES dai hon muc nay thi cat: chi de doi chieu log gateway, khong phai de chua du lieu
RID_MAX = 80


class ChupError(Exception):
    """Mot nha may khong chup du: khong doi ten thu muc tam."""


class OverBudget(ChupError):
    """Vuot tran luot: dung ca lan chay, khong goi them nha may nao."""


def _json_env(env, name: str) -> dict:
    raw = str(env.get(name) or "").strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "'\"":
        raw = raw[1:-1].strip()
    try:
        v = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    return v if isinstance(v, dict) else {}


def _header_safe(value: str) -> bool:
    """Chi ASCII in duoc (ca dau cach): ky tu khac lam httpx/h11 nem loi ngoai ChupError."""
    return all(" " <= ch <= "~" for ch in value)


def safe_url(url: str) -> str:
    """Chi scheme://host:port de in: duong dan / userinfo / query khong bao gio vao log."""
    try:
        p = urlsplit(url)
        host = p.hostname or "?"
        if ":" in host:
            host = "[%s]" % host  # IPv6: khong co ngoac thi cong lan vao dia chi
        return "%s://%s%s" % (p.scheme, host, ":%d" % p.port if p.port is not None else "")
    except ValueError:
        return "(URL hong)"


def config(env=None) -> dict:
    """{folder: {"base", "code", "pks"}}, headers, prefix. Thieu URL / token -> ChupError (khong kem gia tri token)."""
    env = os.environ if env is None else env
    # BAI 54 v7 (S2 11:43 muc 5): URL MES doc qua MOT nguon mes_cau_hinh (cung bo tach voi adapter / chot mang)
    urls = mes_cau_hinh.ban_do_url_json(env)
    dflt = {str(k).strip().upper(): v for k, v in _json_env(env, "MES_FACTORY_DEFAULT_PARAMS").items()
            if isinstance(v, dict)}
    facs, missing = {}, []
    for folder, code in ca.FOLDERS.items():
        # CHI khoa PRODUCTION (factory_registry): TMS/DJVN = FAC01_PROD/DJVN1_PROD (tunnel 172.17.0.1). Khoa FAC01/DJVN1
        # tren 113 la MES TEST (cung _CLOUD/_TEST) — snapshot va kho deu tu production, chup tu TEST la so sai lech
        # am tham -> KHONG BAO GIO lui ve cac khoa do; thieu production = thieu cau hinh (ma 2). Bien roi
        # MES_FACTORY_BASE_URL_<FAC01|DJVN1> cung khong: mes_api_adapter map no vao routing key FAC01/DJVN1 = MES TEST
        base = (urls.get(folder) or urls.get(code + "_PROD")
                or mes_cau_hinh.url_rieng(env, folder) or mes_cau_hinh.url_rieng(env, code + "_PROD"))
        if not base:
            missing.append("URL production %s (MES_FACTORY_BASE_URLS[%s] / [%s_PROD]; khoa %s = MES TEST, khong dung)"
                           % (folder, folder, code, code))
            continue
        try:
            parts = urlsplit(base)
            # urlsplit chi kiem cong khi doc .port: ':abc' / ':99999' lot qua roi httpx nem InvalidURL giua chung
            parts.port
            # Duong dan API noi sau base -> '?x=1' / '#y' trong base bien thanh query rac, khong phai URL MES
            ok = (parts.scheme in ("http", "https") and bool(parts.hostname) and "?" not in base and "#" not in base
                  # user:mat-khau@ / query / fragment co the chua bi mat -> tu choi, khong gui di
                  and "@" not in parts.netloc)
        except ValueError:
            ok = False
        if not ok:
            # 'mes.gia:9082' thieu scheme -> httpx nem UnsupportedProtocol ngoai ChupError (traceback). KHONG in URL:
            # KET QUA di vao log / jsonl / trang-thai / bao-cao, ma userinfo / query co the la mat khau / token
            missing.append("URL %s khong hop le (can http:// hoac https://, cong so, khong user@ / ? / #)" % folder)
            continue
        # Cung thu tu nhu URL: tham so cua khoa TEST khong duoc lan vao lan chup production
        pks = (dflt.get(folder) or dflt.get(code + "_PROD") or {}).get("factoryPks") or DEFAULT_PKS[code]
        facs[folder] = {"base": base.rstrip("/"), "code": code, "pks": str(pks)}
    token = str(env.get("EXTERNAL_API_TOKEN") or env.get("MES_API_TOKEN") or "").strip()
    feature = str(env.get("EXTERNAL_API_FEATURE_CODE") or "").strip()
    if not token:
        missing.append("token (EXTERNAL_API_TOKEN / MES_API_TOKEN)")
    elif not _header_safe(token):
        # httpx ma hoa header bang ASCII -> UnicodeEncodeError (traceback) o luot dau; khong in gia tri token
        missing.append("token (EXTERNAL_API_TOKEN / MES_API_TOKEN) co ky tu ngoai ASCII in duoc")
    if feature and not _header_safe(feature):
        missing.append("EXTERNAL_API_FEATURE_CODE co ky tu ngoai ASCII in duoc")
    if missing:
        raise ChupError("thieu cau hinh: " + ", ".join(missing))
    headers = {"Accept": "application/json",
               "Authorization": token if token.lower().startswith("bearer ") else "Bearer " + token}
    if feature:
        # Cung ba bien the header nhu mes_api_adapter: gateway MES moi noi doc mot ten
        headers.update({"Feature-Code": feature, "FeatureCode": feature, "X-Feature-Code": feature})
    prefix = str(env.get("EXTERNAL_API_PREFIX") or "").strip() or PREFIX_DEFAULT
    # Gia tri phai che khi in than loi MES (gateway co the doi lai header): token ca dang co 'Bearer ' lan dang tran
    raw_tok = token[7:].strip() if token.lower().startswith("bearer ") else token
    # Feature code ngan (vd "AB") che vao giua tu thuong ("ABC" -> "***C") lam than loi kho doc ma gan nhu khong phai
    # bi mat -> bo chuoi < MIN_SECRET; token thi LUON che du ngan (lot token la lo quyen goi MES)
    must = {s for s in (token, raw_tok, headers["Authorization"]) if s}
    secrets = sorted(must | ({feature} if len(feature) >= MIN_SECRET else set()), key=len, reverse=True)
    return {"facs": facs, "headers": headers, "prefix": "/" + prefix.strip("/") if prefix.strip("/") else "",
            "secrets": secrets}


def _variants(s: str) -> set:
    """Cac dang token co the xuat hien trong than loi: gateway doi lai URL (query da urlencode, '/' giu hoac khong,
    dau cach thanh '+') hay nhung header vao JSON ('"' -> '\\"', '/' -> '\\/')."""
    js = json.dumps(s)[1:-1]
    return {s, quote(s), quote(s, safe=""), quote_plus(s), js, js.replace("/", "\\/")}


def mask(text: str, secrets) -> str:
    """Che MOI lan xuat hien cua token / feature code o moi dang (_variants); gop het bien the roi thay chuoi dai
    truoc: 'Bearer%20<tok>' phai het truoc khi '<tok>' bi thay, khong thi con lai 'Bearer%20***' — va nguoc lai
    thay '<tok>' truoc se lam vo dang dai hon khong con khop."""
    pats = set()
    for s in secrets or ():
        if s:
            pats |= _variants(s)
    for p in sorted((p for p in pats if p), key=len, reverse=True):
        text = text.replace(p, MASK)
    return text


def _request_id(body: str, secrets) -> str:
    """requestId cua MES trong than loi JSON (goc, data, error) — de doi chieu log gateway khi luot hong. `body` da
    che; che lai gia tri sau khi giai ma JSON (dang '\\u..' khong khop luc che than). Khong phai JSON / khong co /
    khong phai chuoi-so -> ''."""
    try:
        doc = json.loads(body)
    except (ValueError, RecursionError):
        return ""
    if not isinstance(doc, dict):
        return ""
    for node in (doc, doc.get("data"), doc.get("error")):
        if not isinstance(node, dict):
            continue
        v = node.get("requestId")
        # bool la int trong Python; dict / list khong phai ma yeu cau -> bo qua
        if isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip():
            return mask(str(v), secrets).replace("\n", " ").replace("\r", " ")[:RID_MAX]
    return ""


def rec_key(folder: str, path: str, params, method: str = "GET") -> str:
    """Ten file giong mes_recorder._key (GET, khong body): cung mot request -> cung ten o moi bo snapshot."""
    items = sorted((k, str(v)) for k, v in params if k not in _IGNORED_PARAMS)
    raw = "%s|%s|%s|%s|%s" % (method, folder, path, "&".join("%s=%s" % kv for kv in items), "")
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


def _save(d: str, key: str, rec: dict) -> None:
    with gzip.open(os.path.join(d, key + ".json.gz"), "wt", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False)


class Budget:
    def __init__(self, limit: int):
        self.limit, self.used = limit, 0

    def take(self) -> None:
        if self.used >= self.limit:
            raise OverBudget("vuot tran %d luot MES — dung" % self.limit)
        self.used += 1


def _utcnow() -> str:
    # Cung dang recorder (UTC, hau to Z); utcnow() bi danh dau bo o Python 3.12
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + "Z"


def chup_one(client, cfg: dict, yc, d: str, budget: Budget, clock=_utcnow) -> int:
    """Chup mot yeu cau vao thu muc `d`, lat trang tuan tu. Tra so trang. Hong -> ChupError."""
    fac = cfg["facs"][yc.folder]
    path = cfg["prefix"] + yc.path
    base_params = [("factoryCode", fac["code"]), ("factoryPks", fac["pks"])] + [
        (k, fac["pks"] if v == ca.PKS else v) for k, v in yc.params]
    page, total = 0, None
    while True:
        budget.take()
        params = base_params + [("page", str(page)), ("size", str(PAGE_SIZE))]
        where = "%s %s trang %d" % (yc.folder, yc.path, page)
        try:
            r = client.get(fac["base"] + path, params=params, headers=cfg["headers"], timeout=TIMEOUT)
        except (httpx.HTTPError, httpx.InvalidURL) as e:  # InvalidURL khong ke thua HTTPError
            raise ChupError("%s: %s: %s" % (where, type(e).__name__, e))
        if r.status_code != 200:
            # Than loi co the dai; 401 = token het han (rui ro da biet cua B05). Che TRUOC khi cat 160 ky tu: cat
            # truoc thi token nam vat ngang moc cat khong con khop nguyen chuoi -> nua dau lot vao log
            body = mask(r.text or "", cfg.get("secrets"))
            # requestId hay nam cuoi than (sau message dai) -> lay rieng, khong phu thuoc moc cat
            rid = _request_id(body, cfg.get("secrets"))
            raise ChupError("%s: HTTP %d %s%s" % (where, r.status_code, body[:160].replace("\n", " "),
                                                  " requestId=" + rid if rid else ""))
        try:
            body = json.loads(r.text)
        except ValueError as e:
            raise ChupError("%s: than khong phai JSON (%s)" % (where, e))
        data = body.get("data") if isinstance(body, dict) else None
        if isinstance(data, dict) and isinstance(data.get("content"), list):
            number, tp = data.get("number"), data.get("totalPages")
            if not isinstance(tp, int) or isinstance(tp, bool) or tp < 0 or number != page:
                raise ChupError("%s: phan trang la (number=%r, totalPages=%r)" % (where, number, tp))
            if total is None:
                total = tp
            elif tp != total:
                # Du lieu doi giua hai trang: dong co the bi day qua ranh trang -> khong phai mot lan chup tron ven
                raise ChupError("%s: totalPages doi %d -> %d giua hai trang" % (where, total, tp))
        elif not isinstance(data, list):
            raise ChupError("%s: data khong phai danh sach / trang (%s)" % (where, type(data).__name__))
        rec = {"status": r.status_code, "body": r.text, "path": path, "method": "GET",
               "params": [list(p) for p in params], "recorded_at": clock()}
        _save(d, rec_key(yc.folder, path, params), rec)
        page += 1
        if total is None or page >= max(total, 1):
            return page


def _final_dir(parent: str, now: datetime) -> str:
    for name in (now.strftime("%Y-%m-%d"), now.strftime("%Y-%m-%dT%H%M"), now.strftime("%Y-%m-%dT%H%M%S")):
        p = os.path.join(parent, name)
        # os.rename de len thu muc RONG khong bao loi tren POSIX -> phai tu kiem
        if not os.path.exists(p):
            return p
    raise ChupError("da co ca %s, %s, %s trong %s" % (
        now.strftime("%Y-%m-%d"), now.strftime("%Y-%m-%dT%H%M"), now.strftime("%Y-%m-%dT%H%M%S"), parent))


def run(root: str, client=None, env=None, now=None, max_calls: int = MAX_CALLS, out=print, clock=_utcnow) -> int:
    try:
        cfg = config(env)
    except ChupError as e:
        out("KET QUA: KHONG CHUP — %s" % e)
        return EXIT_CONFIG
    now = now or datetime.now(VN)
    if now.tzinfo is not None:
        now = now.astimezone(VN)
    budget = Budget(min(int(max_calls), MAX_CALLS))
    # BAI 54 v7: job goi MES THANG bang token dich vu (khong qua mes_gateway) -> chi o tien trinh job, khong bao gio
    # trong tien trinh phuc vu yeu cau (auth_plan.khoa_dich_vu luc app khoi dong). Chi khi TU mo client that: client
    # truyen vao (test / ben goi) khong ra mang qua duong nay; client httpx that truyen vao van qua chot tang mang.
    own = client is None
    # B111: dich_vu la context manager -> khai bang with (ExitStack: chi khai khi job tu mo client that)
    with contextlib.ExitStack() as _dv:
        if own:
            from app.adapters import auth_plan as _ap
            _ap.chi_ngoai_tien_trinh_phuc_vu("chup_api")
            # B111 (luat B1): job dung token dich vu -> KHAI bang dich_vu voi ly do trong danh sach co dinh
            # auth_plan.LY_DO_DICH_VU (ly do la -> ValueError; tien trinh phuc vu -> TronNguoiHoi).
            _dv.enter_context(_ap.dich_vu("chup_api"))
        client = client or httpx.Client()
        done, errors, left = {}, [], []
        try:
            for folder in ca.FOLDERS:
                reqs = [y for y in ca.YEU_CAU_CHUP if y.folder == folder]
                if not reqs:
                    continue
                parent = os.path.join(root, folder)
                os.makedirs(parent, exist_ok=True)
                tmp = tempfile.mkdtemp(prefix="." + now.strftime("%Y-%m-%d") + ".", suffix=".tmp", dir=parent)
                out("%s: %d yeu cau -> %s (%s)" % (folder, len(reqs), tmp, safe_url(cfg["facs"][folder]["base"])))
                try:
                    pages = sum(chup_one(client, cfg, y, tmp, budget, clock) for y in reqs)
                    final = _final_dir(parent, now)
                    os.rename(tmp, final)
                    done[folder] = final
                    out("%s: DU %d yeu cau / %d trang -> %s" % (folder, len(reqs), pages, final))
                except ChupError as e:
                    errors.append("%s: %s" % (folder, e))
                    left.append(tmp)
                    out("%s: HONG — %s (giu nguyen %s, check_api bo qua)" % (folder, e, tmp))
                    if isinstance(e, OverBudget):
                        break
        finally:
            if own:
                client.close()
    parts = ["%d/%d luot" % (budget.used, budget.limit)] + ["%s=%s" % (f, os.path.basename(p)) for f, p in done.items()]
    if errors:
        out("KET QUA: CO LOI %s — %s | thu muc tam de lai: %s" % (", ".join(parts), "; ".join(errors), ", ".join(left)))
        return EXIT_PART
    out("KET QUA: DU %s" % ", ".join(parts))
    return EXIT_OK


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Chup snapshot API MES cho check_api (job dem B05)")
    ap.add_argument("--root", default=None, help="thu muc snapshot (mac dinh $%s hoac tests/eval/snapshots)" % ca.SNAP_ENV)
    ap.add_argument("--tran", type=int, default=MAX_CALLS, help="tran luot HTTP (<= %d)" % MAX_CALLS)
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    root = a.root or ca.snap_root()
    return run(root, max_calls=a.tran)


if __name__ == "__main__":
    sys.exit(main())
