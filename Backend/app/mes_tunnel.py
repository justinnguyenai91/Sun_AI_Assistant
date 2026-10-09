"""B52 — kiem tunnel MES production bang TCP connect, bang do tren /admin/usage khi tunnel chet.

Chi lay khoa production (factory_registry.is_production) trong MES_FACTORY_BASE_URLS: khoa test (FAC01/DJVN1...)
chay tren 113, khong qua tunnel -> bo. Moi host:port chi mo MOT lan moi vong (nhieu khoa cung dich: TMS + FAC01_PROD).
Chi TCP connect roi dong ngay — khong gui request HTTP nghiep vu nao toi MES.
Trang thai giu trong RAM (1 worker uvicorn). Chu ky MES_TUNNEL_CHECK_S (giay), mac dinh 300.
Log chi khi trang thai doi: gio VN + host:port — khong token, khong URL day du (URL co the mang user:pw / query).
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlsplit

from app.planner import factory_registry

logger = logging.getLogger(__name__)

# Khong import app.dw.gio_vn: goi dw keo theo ca cum kho vao luong khoi dong backend chi de lay mot mui gio
VN = timezone(timedelta(hours=7))
CHU_KY_MAC_DINH = 300.0
TIMEOUT_MO = 3.0
_CONG_MAC_DINH = {"http": 80, "https": 443}

# dich "host:port" -> {"song": bool, "tu_luc": datetime VN, "kiem_cuoi": datetime VN}
_trang_thai: Dict[str, dict] = {}
# Khoa production -> dich (None = URL hong); cap nhat moi vong de tom_tat khong phai doc lai env
_cau_hinh: Dict[str, Optional[str]] = {}
_task: Optional[asyncio.Task] = None


def chu_ky() -> float:
    raw = (os.getenv("MES_TUNNEL_CHECK_S") or "").strip()
    try:
        v = float(raw)
    except ValueError:
        return CHU_KY_MAC_DINH
    # nan/inf ("1e400") lot qua float(): nan > 0 la False nhung inf > 0 la True -> sleep(inf) = khong bao gio kiem lai
    if not math.isfinite(v) or v <= 0:
        return CHU_KY_MAC_DINH
    return v


def _chuoi_sach(s: str) -> bool:
    # Ky tu trang / Cc / Cf (ZWSP, RLO...) GIUA host: open_connection se DNS mot ten la -> bao "chet" sai nguyen nhan;
    # coi la URL hong de chu SP sua cau hinh
    return bool(s) and all(not ch.isspace() and unicodedata.category(ch)[0] not in ("C",) for ch in s)


def tach_dich(url) -> Optional[Tuple[str, int]]:
    """(host, port) tu base URL; None neu URL hong (rong, scheme la, khong host, port sai)."""
    if not isinstance(url, str):
        return None
    u = url.strip()
    if not u:
        return None
    try:
        p = urlsplit(u)
        port = p.port  # ValueError khi port khong phai so / > 65535
    except ValueError:
        return None
    scheme = (p.scheme or "").lower()
    if scheme not in _CONG_MAC_DINH:
        return None
    host = p.hostname or ""
    if not _chuoi_sach(host):
        return None
    if port is None:
        port = _CONG_MAC_DINH[scheme]
    if not 0 < port <= 65535:
        return None
    return host, port


def _ten_dich(host: str, port: int) -> str:
    return ("[%s]:%d" if ":" in host else "%s:%d") % (host, port)


def doc_cau_hinh() -> Dict[str, Optional[Tuple[str, int]]]:
    """Khoa production -> (host, port) hoac None (URL hong). Env thieu / JSON hong / khong phai object -> {}."""
    try:
        m = json.loads(os.getenv("MES_FACTORY_BASE_URLS") or "{}")
    except (ValueError, TypeError):
        return {}
    if not isinstance(m, dict):
        return {}
    out: Dict[str, Optional[Tuple[str, int]]] = {}
    for k, v in m.items():
        if not isinstance(k, str):
            continue
        key = k.strip().upper()
        if not factory_registry.is_production(key):
            continue
        out[key] = tach_dich(v)
    return out


def co_url_production() -> bool:
    return bool(doc_cau_hinh())


async def mo_thu(host: str, port: int, timeout: float = TIMEOUT_MO) -> bool:
    """True neu TCP connect duoc trong timeout. Dong ngay, khong gui byte nao."""
    try:
        _r, w = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
    except (OSError, asyncio.TimeoutError):  # tu choi / DNS loi (gaierror la OSError) / qua han
        return False
    except Exception:
        return False
    try:
        w.close()
        # wait_closed co the treo khi dau kia khong dap FIN — gioi han de vong kiem khong ket
        await asyncio.wait_for(w.wait_closed(), 1.0)
    except Exception:
        pass
    return True


async def kiem_mot_vong(timeout: float = TIMEOUT_MO) -> Dict[str, bool]:
    """Kiem moi dich production mot lan (song song). Tra {dich: song}."""
    global _cau_hinh
    cfg = doc_cau_hinh()
    _cau_hinh = {k: (_ten_dich(*d) if d else None) for k, d in cfg.items()}
    dich: Dict[str, Tuple[str, int]] = {}
    for d in cfg.values():
        if d:
            dich.setdefault(_ten_dich(*d), d)
    ten = list(dich)
    kq = await asyncio.gather(*(mo_thu(h, p, timeout) for h, p in dich.values())) if ten else []
    now = datetime.now(VN)
    out = {}
    for t, song in zip(ten, kq):
        cu = _trang_thai.get(t)
        if cu is None or cu["song"] != song:
            _trang_thai[t] = {"song": song, "tu_luc": now, "kiem_cuoi": now}
            gio = now.strftime("%Y-%m-%d %H:%M:%S")
            if song:
                logger.info("MES tunnel %s SONG (gio VN %s)", t, gio)
            else:
                logger.warning("MES tunnel %s CHET (gio VN %s)", t, gio)
        else:
            cu["kiem_cuoi"] = now
        out[t] = song
    # Dich da bo khoi cau hinh: khong de trang thai cu treo bang do mai
    for t in list(_trang_thai):
        if t not in dich:
            _trang_thai.pop(t, None)
    return out


async def _vong_lap() -> None:
    while True:
        try:
            await kiem_mot_vong()
        except asyncio.CancelledError:
            raise
        except Exception as e:  # mot vong loi khong duoc giet task nen
            logger.warning("MES tunnel: vong kiem loi %s", type(e).__name__)
        await asyncio.sleep(chu_ky())


def start_background() -> bool:
    """Bat task nen; khong co URL production thi khong bat (tra False)."""
    global _task
    if _task is not None and not _task.done():
        return True
    if not co_url_production():
        logger.info("MES tunnel: khong co URL production -> khong kiem")
        return False
    _task = asyncio.get_running_loop().create_task(_vong_lap())
    return True


async def stop_background() -> None:
    global _task
    t, _task = _task, None
    if t is None:
        return
    t.cancel()
    try:
        await asyncio.wait_for(t, 5.0)
    except (asyncio.CancelledError, asyncio.TimeoutError):
        pass
    except Exception:
        pass


def _ten_nha_may(keys: List[str]) -> str:
    ten: List[str] = []
    for k in sorted(keys):
        n = factory_registry.display_name(k)
        if n not in ten:
            ten.append(n)
    return ", ".join(ten)


def tom_tat() -> dict:
    """{"muc": xanh/do/vang, "dong"}. dong chi co ten nha may + gio — khong host, khong URL, khong token."""
    if not _cau_hinh:
        return {"muc": "vang", "dong": "Chưa kiểm tunnel MES production (không có cấu hình hoặc chưa tới lượt kiểm)."}
    chet: List[str] = []
    hong: List[str] = []
    chua: List[str] = []
    for key, t in _cau_hinh.items():
        if t is None:
            hong.append(key)
            continue
        st = _trang_thai.get(t)
        if st is None:
            chua.append(key)
        elif not st["song"]:
            chet.append((key, st["tu_luc"]))
    if chet:
        # Gom theo gio chet: TMS va FAC01_PROD cung dich -> mot cum "TMS chet tu HH:MM"
        theo_gio: Dict[str, List[str]] = {}
        for key, tu in chet:
            theo_gio.setdefault(tu.strftime("%H:%M %d/%m"), []).append(key)
        phan = ["%s chết từ %s" % (_ten_nha_may(ks), g) for g, ks in sorted(theo_gio.items())]
        return {"muc": "do", "dong": "Tunnel MES production mất kết nối: " + "; ".join(phan)}
    if hong:
        return {"muc": "vang", "dong": "URL MES production cấu hình hỏng: " + _ten_nha_may(hong)}
    if chua:
        return {"muc": "vang", "dong": "Chưa kiểm xong tunnel MES: " + _ten_nha_may(chua)}
    return {"muc": "xanh", "dong": "Tunnel MES production đang kết nối được."}
