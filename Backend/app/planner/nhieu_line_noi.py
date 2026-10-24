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

from . import nhieu_line as nl
from . import ten_goi_map
from . import thuc_the as tt
from .factory_registry import api_code
from app.adapters import auth_plan as _ap_kb  # BAI 54 v5b (R4): LOI_KHAI_BAO noi len

logger = logging.getLogger(__name__)

# Chi cac cong cu da co chieu "line" trong tools.yaml va linePks trong templates.yaml; cong cu khac giu ghi chu cu.
TOOL_HO_TRO = ("san_luong", "loi", "oee")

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


def _cau_hoi(hoi_lai: List[Dict[str, Any]], nm: str, vi: bool) -> str:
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
            dong.append(("“%s” trông như hai line viết liền bằng dấu gạch — bạn ghi từng line, cách nhau bằng “và” giúp mình."
                         % ma) if vi else
                        ("“%s” looks like two lines joined by a dash — please write each line, separated by “and”." % ma))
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
                tail = ("và %d id khác" % m) if vi else ("and %d more" % m)
                ids_str = ", ".join(ids[:8] + [tail])
            else:
                ids_str = ", ".join(ids)
            dong.append(("Line “%s” ứng với nhiều mã nội bộ ở nhà máy %s (id %s) — bạn muốn id nào?" % (ma, nm, ids_str)) if vi else
                        ("Line “%s” has several internal ids at factory %s (id %s) — which one do you mean?" % (ma, nm, ids_str)))
        else:
            dong.append(("Mình không tìm thấy line “%s” trong danh mục line của nhà máy %s — bạn kiểm lại mã giúp mình."
                         % (ma, nm)) if vi else
                        ("I could not find line “%s” in the line list of factory %s — please check the code." % (ma, nm)))
    return ten_goi_map.rut_gon_dong(dong, "vi" if vi else "en")


async def chuan_bi(text: Any, fc: Any, cm: Any, khac: Any, vi: bool) -> Dict[str, Any]:
    """{} = khong phai cau nhieu line (duong cu); {"hoi": cau} = phai hoi lai, KHONG goi MES;
    {"lines": [...], "pk": {ma: "FAC-id"}} = tach tung line (pk co the thieu: khong doan)."""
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
    return ("Có %d dòng trong kết quả không ghi rõ line nên không xếp vào line nào (không đưa vào số từng line)." % n,
            "%d rows in the result do not state a line, so they are not assigned to any line (left out of the per-line figures)." % n,
            "결과의 %d개 행에는 라인 정보가 없어 어느 라인에도 넣지 않았습니다 (라인별 수치에서 제외)." % n)


def _ghi_chu_ngoai_danh_muc(n: int) -> Tuple[str, str, str]:
    # N dem tu du lieu; cac dong nay khong cong vao line nao (MES tra ma line khac danh muc, vd "CA01-A")
    return ("Có %d dòng mã line không có trong danh mục, chưa tính." % n,
            "%d rows have a line code that is not in the line list, so they are not counted." % n,
            "라인 코드가 목록에 없는 행이 %d개 있어 집계에 포함하지 않았습니다." % n)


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
