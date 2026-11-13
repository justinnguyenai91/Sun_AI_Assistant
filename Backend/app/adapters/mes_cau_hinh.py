"""BAI 54 v7: MOT nguon doc cau hinh dia chi MES (URL goc API + ban do URL theo nha may) cho adapter va chot mang.

Truoc day mes_api_adapter tu tach env (go dau nhay .env, doc MES_FACTORY_ROUTES) con auth_plan._host_mes tach lai bang
bo parser thu hai (json.loads thang, khong doc ROUTES) -> host adapter that su goi co the nam ngoai tap chot (review
v7 H2/H3). Nay ca hai doc o day. Chi stdlib, khong log gia tri.
"""
import json
from typing import Dict, FrozenSet, Mapping, Optional, Tuple
from urllib.parse import urlsplit

MES_TEST_URL_MAC_DINH = "http://mes-test:5000/report"

# One shared page-size convention for every MES read (work 7.2 slice C):
# the paging services (oee / supply / wh) and the screen read client all
# take the value from here instead of keeping their own copies.
# It lives in this config module, not in mes_gateway, so a gateway swapped
# for an older copy (BAI 53 D0 baseline) never breaks the services.
PAGE_SIZE = 500


def _bo_nhay(s: str) -> str:
    # .env cho phep boc gia tri bang dau nhay
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        s = s[1:-1].strip()
    return s


def ban_do_url_json(env: Mapping[str, str]) -> Dict[str, str]:
    """Chi phan JSON: MES_FACTORY_BASE_URLS (hoac MES_FACTORY_ROUTES) -> {MA HOA: url bo '/' cuoi}. JSON hong -> {}."""
    out: Dict[str, str] = {}
    raw = env.get("MES_FACTORY_BASE_URLS") or env.get("MES_FACTORY_ROUTES")
    if raw and isinstance(raw, str):
        try:
            parsed = json.loads(_bo_nhay(raw))
        except ValueError:
            parsed = None
        if isinstance(parsed, dict):
            for code, url in parsed.items():
                if not isinstance(code, str) or not isinstance(url, str):
                    continue
                c, u = code.strip().upper(), url.strip().rstrip("/")
                if c and u:
                    out[c] = u
    return out


def url_rieng(env: Mapping[str, str], ma: str) -> str:
    """Bien roi MES_FACTORY_BASE_URL_<ma> (bo khoang trang, '/' cuoi); vang -> ''."""
    return str(env.get("MES_FACTORY_BASE_URL_" + ma) or "").strip().rstrip("/")


def ban_do_url_nha_may(env: Mapping[str, str]) -> Dict[str, str]:
    """{MA NHA MAY (HOA): url goc (bo '/' cuoi)}: ban_do_url_json, roi MES_FACTORY_BASE_URL_<MA> de len (tuong thich
    cu). JSON hong -> bo qua, van doc bien rieng."""
    out = ban_do_url_json(env)
    for k, v in env.items():
        if not k.startswith("MES_FACTORY_BASE_URL_"):
            continue
        code = k.replace("MES_FACTORY_BASE_URL_", "").strip().upper()
        if code and v:
            out[code] = str(v).strip().rstrip("/")
    return out


def factory_base_url(env: Mapping[str, str], api_factory: str, api_code=None) -> str:
    """Base URL for one factory, by its API code.

    Lookup order, exactly as the catalogue adapter did it before this
    helper was shared: the per-factory map (ban_do_url_nha_may) keyed by
    the API code, then the same map scanned by converting each key with
    api_code (so a map keyed by a routing key such as TMS still matches
    FAC01), then EXTERNAL_API_BASE_URL. Returns '' when no base exists.
    api_code is passed in by the caller so this module stays stdlib-only.
    """
    bases = ban_do_url_nha_may(env)
    base = bases.get(api_factory) or ""
    if not base and api_code is not None:
        for key, url in bases.items():
            if url and api_code(key) == api_factory:
                base = url
                break
    return (base or env.get("EXTERNAL_API_BASE_URL") or "").rstrip("/")


def factory_url(env: Mapping[str, str], api_factory: str, path: str, api_code=None) -> str:
    """Full URL for one catalogue path: factory base + EXTERNAL_API_PREFIX + path.

    For paths relative to the API prefix (the catalogue adapter's yaml
    paths such as /operation/...). Returns '' when the factory has no base.
    """
    base = factory_base_url(env, api_factory, api_code)
    if not base:
        return ""
    return base + (env.get("EXTERNAL_API_PREFIX") or "").rstrip("/") + str(path or "")


def factory_absolute_url(env: Mapping[str, str], api_factory: str, path: str, api_code=None) -> str:
    """Full URL for an absolute server path: factory base + path, no prefix.

    Screen catalogue paths are observed request paths from the server
    root and do not share one root: /api/rest/v1/..., /api/rest/bom/...,
    /api/rest/authentication/..., /api/.... Adding EXTERNAL_API_PREFIX
    to any of them would break the path. Returns '' when no base exists.
    """
    base = factory_base_url(env, api_factory, api_code)
    if not base:
        return ""
    return base + str(path or "")


def url_bao_cao(env: Mapping[str, str]) -> str:
    """URL /report cua adapter khi khong truyen base_url: EXTERNAL_API_BASE_URL + EXTERNAL_API_PREFIX + /report, thieu
    thi MES_TEST_URL (mac dinh mes-test)."""
    base = env.get("EXTERNAL_API_BASE_URL")
    if base:
        return f"{base.rstrip('/')}{(env.get('EXTERNAL_API_PREFIX') or '').rstrip('/')}/report"
    return env.get("MES_TEST_URL", MES_TEST_URL_MAC_DINH)


_KHOA_DON = ("EXTERNAL_API_BASE_URL", "EXTERNAL_API_PREFIX", "MES_TEST_URL", "MES_FACTORY_BASE_URLS",
             "MES_FACTORY_ROUTES")


def chu_ky_env(env: Mapping[str, str]) -> Tuple[Tuple[str, Optional[str]], ...]:
    """Dau van tay GIA TRI cac bien cau hinh dich MES (khoa cache cua ben goi: doi env luc chay -> khoa moi)."""
    return tuple((k, env.get(k)) for k in _KHOA_DON) + tuple(
        sorted((k, v) for k, v in env.items() if k.startswith("MES_FACTORY_BASE_URL_")))


def chuan_host(host: object) -> str:
    """Ten host so sanh duoc: chu thuong, bo dau cham cuoi (FQDN 'localhost.' == 'localhost')."""
    return str(host or "").strip().lower().rstrip(".")


_CONG_MAC_DINH = {"http": 80, "https": 443}


def dich(url: object) -> Optional[Tuple[str, int]]:
    """(host chuan, cong) cua mot URL; cong vang -> cong mac dinh cua scheme. Khong tach duoc -> None."""
    try:
        p = urlsplit(_bo_nhay(str(url)))
        h, cong = p.hostname, p.port
    except ValueError:
        return None
    if not h:
        return None
    return chuan_host(h), (cong if cong is not None else _CONG_MAC_DINH.get((p.scheme or "http").lower(), 80))


def dich_mes(env: Mapping[str, str]) -> FrozenSet[Tuple[str, int]]:
    """Tap (host, cong) MES ma app co the goi: URL /report cua adapter + moi URL nha may (adapter, oee, supply,
    mes_gateway deu lay goc tu day hoac tu EXTERNAL_API_BASE_URL)."""
    urls = [url_bao_cao(env)] + list(ban_do_url_nha_may(env).values())
    if env.get("EXTERNAL_API_BASE_URL"):
        urls.append(env["EXTERNAL_API_BASE_URL"])
    return frozenset(d for d in (dich(u) for u in urls) if d)
