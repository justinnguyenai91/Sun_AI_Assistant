# -*- coding: utf-8 -*-
"""B65-7b phan noi (P1): cau neu >= 2 line -> tung line mot (san_luong / loi / oee).

Phan thuan (tim line, anh xa PK, chia bang) nam o nhieu_line.py; file nay chi noi no vao app / planner:
  - nap_danh_muc_line_pk: doc core.dim_org tu kho (cache), loi -> [] (khong doan PK);
  - chuan_bi: cau -> {"hoi": cau hoi} | {"lines", "pk"} | {} (khong phai cau nhieu line);
  - ap_vao_ket_qua: chia dong MES theo tung line (dong goc, khong sua, khong cong) + ghi chu.
Luat: PK khong tim duoc thi KHONG doan — chay khong linePks va loc theo cot lineCode cua dong MES (quyet S2)."""
from __future__ import annotations

import asyncio
import logging
import time
import unicodedata
from typing import Any, Dict, List, Tuple

from app.ai import khung_tra_loi as ktl  # cau nguoi dung chi dung o khung_tra_loi (BAI56)
from . import nhieu_line as nl
from . import ten_goi_map
from . import thuc_the as tt
from .factory_registry import api_code
from app.adapters import auth_plan as _ap_kb  # BAI 54 v5b (R4): LOI_KHAI_BAO noi len

logger = logging.getLogger(__name__)

# NEN-N3v2: khong con allowlist tay o day; app.py chi xet 'line' trong group_by cua tools.yaml.

_PK_CACHE: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}


async def nap_danh_muc_line_pk(factory: Any) -> List[Dict[str, Any]]:
    """Danh muc (line_code, line_id, line_state) cua mot nha may tu kho, cache theo nha may. Loi -> [] + cache ngan."""
    from app.adapters import dw_reader

    fac = api_code(str(factory or "").strip())
    if not fac:
        return []
    cfg = tt._cfg_load()
    now = time.monotonic()
    hit = _PK_CACHE.get(fac)
    if hit and hit[0] > now:
        return [dict(r) for r in hit[1]]   # ban sao: nguoi goi sua list khong lam hong cache (B65-7c)
    try:
        async with dw_reader._ket_noi() as conn:
            rec = await asyncio.wait_for(conn.fetch(nl.SQL_DANH_MUC_LINE_PK, fac), dw_reader.COMMAND_TIMEOUT_S + 1)
        rows = [dict(r) for r in rec or []]
        _PK_CACHE[fac] = (now + cfg["cache_ttl_s"], rows)
        return [dict(r) for r in rows]
    except asyncio.CancelledError:
        raise
    except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
        raise
    except Exception as e:  # noqa: BLE001 — kho tat / mat ket noi: khong co PK, khong vo cau hoi
        logger.warning("nhieu_line_noi: khong nap duoc danh muc line %s: %s", fac, type(e).__name__)
        _PK_CACHE[fac] = (now + cfg["cache_loi_s"], [])
        return []


def _cau_hoi(hoi_lai: List[Dict[str, Any]], nm: str, loc: Any) -> str:
    """loc: locale (hoac bool is_vi cua nguoi goi cu); moi chuan hoa di qua ktl.ngon_ngu."""
    dong: List[str] = []
    seen = set()
    for h in (hoi_lai if isinstance(hoi_lai, (list, tuple)) else []):
        if not isinstance(h, dict):
            continue
        ma_go = h.get("ma_go")
        ma = str((ma_go if ma_go else h.get("ma")) or "")[:40]
        ly = h.get("ly_do")
        try:
            hash(ly)
            key = (ma, ly)
        except TypeError:
            key = (ma, repr(ly))
        if key in seen:
            continue
        seen.add(key)
        if ly == "ghep_gach":
            dong.append(ktl.cau("nlc_ghep_gach", loc, ma=ma))
        elif ly == "nhieu_pk":
            ids_raw = h.get("ids")
            ids_list = list(ids_raw) if isinstance(ids_raw, (list, tuple)) else ([] if ids_raw is None else [ids_raw])
            flat = []
            for x in ids_list:
                if isinstance(x, (list, tuple)):
                    flat.extend(x)
                else:
                    flat.append(x)
            seen_ids = set()
            ids = []
            for i in flat:
                if i is None:
                    continue
                s = str(i).strip()
                if not s or s in seen_ids:
                    continue
                seen_ids.add(s)
                ids.append(s)
            if len(ids) > 8:
                m = len(ids) - 8
                tail = ktl.cau("nlc_id_khac", loc, n=m)
                ids_str = ", ".join(ids[:8] + [tail])
            else:
                ids_str = ", ".join(ids)
            dong.append(ktl.cau("nlc_nhieu_pk", loc, ma=ma, nm=nm, ids=ids_str))
        else:
            dong.append(ktl.cau("nlc_khong_thay", loc, ma=ma, nm=nm))
    return ten_goi_map.rut_gon_dong(dong, ("vi", "en", "ko")[ktl.ngon_ngu(loc)])


async def chuan_bi(text: Any, fc: Any, cm: Any, khac: Any, vi: Any) -> Dict[str, Any]:
    """{} = khong phai cau nhieu line (duong cu); {"hoi": cau} = phai hoi lai, KHONG goi MES;
    {"lines": [...], "pk": {ma: "FAC-id"}} = tach tung line (pk co the thieu: khong doan). `vi`: locale (hoac bool cu)."""
    if not isinstance(text, str) or not text:
        return {}
    # Cat 500 ky tu sau NFKC: cung gioi han voi tra ten goi, cau dai 30k khoang trang khong lam cham / khong quet tran
    try:
        s = unicodedata.normalize("NFKC", text)
    except Exception:
        return {}
    s = s[:ten_goi_map.MAX_KY_TU]
    r = nl.tim_cac_line(s, fc, cm, khac)
    lines = r.get("lines") or []
    hoi_lai = r.get("hoi_lai") or []
    nm = tt.ten_hien_thi(api_code(str(fc or "")))
    # Chi hoi khi cau THAT su nhac line (co it nhat 1 line hop le) hoac ghep gach; "ZZ99" tro troi giu duong cu
    if hoi_lai and (lines or any(h.get("ly_do") == "ghep_gach" for h in hoi_lai)):
        return {"hoi": _cau_hoi(hoi_lai, nm, vi)}
    if len(lines) < 2:
        return {}
    dm = await nap_danh_muc_line_pk(fc)
    ax = nl.anh_xa_pk(lines, fc, dm)
    nhieu = [h for h in ax.get("hoi_lai") or [] if h.get("ly_do") == "nhieu_pk"]
    if nhieu:
        return {"hoi": _cau_hoi(nhieu, nm, vi)}
    # danh_muc: ma line cua nha may (tu chi muc cau dang dung) de ap_vao_ket_qua phan biet "ngoai danh muc" voi
    # "line co that nhung khong duoc hoi"; chi muc rong -> [] (khong biet thi khong ghi chu)
    return {"lines": list(lines), "pk": dict(ax.get("pk") or {}), "danh_muc": _ma_line_danh_muc(cm)}


def _vi_tri_dau_tien(s: str, ma: str, ten_cua_ma: Any) -> Any:
    """Vi tri xuat hien dau tien cua ma hoac bat ky ten goi nao cua ma trong cau da chuan."""
    best = None
    for cand in [ten_goi_map.chuan(ma)] + sorted(ten_cua_ma or []):
        if not cand:
            continue
        for a, _b in ten_goi_map._tim_ten(s, cand):
            if best is None or a < best:
                best = a
    return best


def _ten_tu_du_loai_bi_may(s: str, fac: str) -> List[str]:
    """NEN-N3v2, L1 (chi o tang nay, khong sua ten_goi_map): ten line TU DU LOAI vi chinh ten da bat
    dau bang 'line ' (vd 'line rotor a'), nhung ten_goi_map._loai_truoc doc cua so truoc ten thanh 'may'
    (cum dong tu 'dung may' dung ngay truoc ten) nen bo lang ma khong ghi sai_loai (nhanh rieng cho
    'may' o ten_goi_map). Chi khoi phuc dung truong hop do: ten bat dau 'line ', ung vien line duy
    nhat, va _loai_truoc(cua so truoc ten) == 'may'. Loai truoc khac (model...) van giu nguyen
    de duong thuong hoi sai_loai; ten mo_ho (nhieu ma) khong doan."""
    out: List[str] = []
    for k, muc in (ten_goi_map._load().get(fac) or []):
        if not k.startswith("line "):
            continue
        codes = sorted({m["ma"] for m in muc if m.get("loai") == "line" and m.get("ma")})
        if len(codes) != 1:
            continue
        for a, _b in ten_goi_map._tim_ten(s, k):
            if ten_goi_map._loai_truoc(s[max(0, a - ten_goi_map._CUA_SO_TU_LOAI):a]) == "máy":
                if codes[0] not in out:
                    out.append(codes[0])
    return out


async def chuan_bi_gop(text: Any, fc: Any, cm: Any, khac: Any, chon: Any, vi: Any) -> Dict[str, Any]:
    """NEN-N3v2, L2: gop ma go thang + ten goi trong cung cau thanh mot nhieu_line duy nhat.
    Nhanh ma cu chi lay ma, nhanh ten cu chi chay khi nhanh ma chua ra nhieu_line nen ten thu 3
    (hoac ten duy nhat ghep voi 1 ma) mat lang. Ham nay lay ca hai nguon, cong them ten tu du
    loai bi 'may' (xem _ten_tu_du_loai_bi_may), roi sap theo thu tu xuat hien trong cau.
    < 2 line -> {} (duong cu); mo_ho ten goi ma phai nho ten moi du 2 line thi tra {} de duong
    thuong hoi lai, khong tu chon. PK / hoi_lai / danh_muc nhu chuan_bi."""
    if not isinstance(text, str) or not text:
        return {}
    try:
        s = unicodedata.normalize("NFKC", text)
    except Exception:
        return {}
    s = s[:ten_goi_map.MAX_KY_TU]
    r = nl.tim_cac_line(s, fc, cm, khac)
    code_lines = [x for x in (r.get("lines") or []) if isinstance(x, str) and x.strip()]
    hoi_lai = r.get("hoi_lai") or []
    try:
        tg = ten_goi_map.tim_ten_goi(text, fc, chon=chon) or {}
    except Exception:
        tg = {}
    name_codes: List[str] = []
    for c in (((tg.get("bo") or {}).get("lineCode") or [])):
        if isinstance(c, str) and c.strip() and c not in name_codes:
            name_codes.append(c)
    f = (tg.get("filters") or {}).get("lineCode")
    if isinstance(f, str) and f.strip() and f not in name_codes:
        name_codes.append(f)
    if tg.get("mo_ho") and len(code_lines) < 2:
        return {}
    fac = api_code(str(fc or ""))
    s_chuan = ten_goi_map.chuan(text)[:ten_goi_map.MAX_KY_TU]
    scan = _ten_tu_du_loai_bi_may(s_chuan, fac)
    merged: List[str] = []
    for c in code_lines + name_codes + scan:
        if c not in merged:
            merged.append(c)
    nm = tt.ten_hien_thi(api_code(str(fc or "")))
    if hoi_lai and (merged or any(h.get("ly_do") == "ghep_gach" for h in hoi_lai)):
        return {"hoi": _cau_hoi(hoi_lai, nm, vi)}
    if len(merged) < 2:
        return {}
    ten_cua_ma: Dict[str, Any] = {}
    for k, muc in (ten_goi_map._load().get(fac) or []):
        for m in muc:
            if m.get("loai") == "line" and m.get("ma"):
                ten_cua_ma.setdefault(m["ma"], set()).add(k)
    merged.sort(key=lambda c: (_vi_tri_dau_tien(s_chuan, c, ten_cua_ma.get(c, set())) if _vi_tri_dau_tien(s_chuan, c, ten_cua_ma.get(c, set())) is not None else 10 ** 9, c))
    dm = await nap_danh_muc_line_pk(fc)
    ax = nl.anh_xa_pk(merged, fc, dm)
    nhieu = [h for h in ax.get("hoi_lai") or [] if h.get("ly_do") == "nhieu_pk"]
    if nhieu:
        return {"hoi": _cau_hoi(nhieu, nm, vi)}
    danh_muc = _ma_line_danh_muc(cm)
    if not danh_muc:
        try:
            danh_muc = _ma_line_danh_muc(await tt.nap_danh_muc_ma(fc))
        except asyncio.CancelledError:
            raise
        except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
            raise
        except Exception as e:  # noqa: BLE001 — kho/mang loi: giu danh_muc rong nhu cu, nhung de lai ghi chu
            logger.warning("nhieu_line_noi: khong nap duoc danh muc ma %s: %s", fac, type(e).__name__)
            danh_muc = []
            from app.adapters import data_notes

            data_notes.ghi_cau("nlc_khong_nap_dm")
    return {"lines": list(merged), "pk": dict(ax.get("pk") or {}), "danh_muc": danh_muc}


def _ma_line_danh_muc(cm: Any) -> List[str]:
    out: List[str] = []
    theo = cm.get("theo_khoa") if isinstance(cm, dict) else None
    for loai_ma in (theo.values() if isinstance(theo, dict) else []):
        if isinstance(loai_ma, dict):
            out.extend(m for m in loai_ma.get("line") or [] if isinstance(m, str))
    return sorted(set(out))


def _dem_ngoai_danh_muc(rows: List[Any], lines: List[Any], danh_muc: Any) -> int:
    """So dong co ma line KHONG nam trong danh muc nha may va khong phai line duoc hoi. Danh muc rong / thieu -> 0."""
    if not isinstance(danh_muc, (list, tuple)) or not danh_muc:
        return 0
    biet = {nl._khoa(x) for x in list(danh_muc) + list(lines) if isinstance(x, str)}
    n = 0
    for r in rows:
        ma = nl._ma_row(r)
        if ma is not None and nl._khoa(ma) and nl._khoa(ma) not in biet:
            n += 1
    return n


def _ghi_chu_khong_ma(n: int) -> Tuple[str, str, str]:
    return tuple(ktl.cau("nlc_khong_ma", lg, n=n) for lg in ("vi", "en", "ko"))  # type: ignore[return-value]


def _ghi_chu_ngoai_danh_muc(n: int) -> Tuple[str, str, str]:
    # N dem tu du lieu; cac dong nay khong cong vao line nao (MES tra ma line khac danh muc, vd "CA01-A")
    return tuple(ktl.cau("nlc_ngoai_dm", lg, n=n) for lg in ("vi", "en", "ko"))  # type: ignore[return-value]


def ap_vao_ket_qua(rows: Any, nhieu_line: Any) -> Any:
    """Chia dong MES theo tung line, giu thu tu cau. Dong la dong GOC (khong copy, khong sua, khong cong). Line 0 dong /
    dong khong ro line -> ghi chu. Khong phai danh sach hoac khong co nhieu_line -> tra nguyen."""
    if not isinstance(rows, list) or not isinstance(nhieu_line, dict):
        return rows
    lines = nhieu_line.get("lines")
    if not isinstance(lines, list) or len(lines) < 2:
        return rows
    from app.adapters import data_notes

    pk = nhieu_line.get("pk") if isinstance(nhieu_line.get("pk"), dict) else {}
    b = nl.bang_tung_line(rows, lines, pk)
    out: List[Any] = []
    for t in b["theo_line"]:
        out.extend(t["dong"])
    if b["khong_dong"]:
        data_notes.mark_note(*(nl.ghi_chu_khong_dong(b["khong_dong"], loc) for loc in ("vi", "en", "ko")))
    if b["khong_ma"] > 0:
        data_notes.mark_note(*_ghi_chu_khong_ma(b["khong_ma"]))
    n_ngoai = _dem_ngoai_danh_muc(rows, lines, nhieu_line.get("danh_muc"))
    if n_ngoai > 0:
        data_notes.mark_note(*_ghi_chu_ngoai_danh_muc(n_ngoai))
    return out
