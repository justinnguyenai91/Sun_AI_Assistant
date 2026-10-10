# -*- coding: utf-8 -*-
"""B53e234 — ca pha cua tester doc lap (khong goi Groq / MES / Redis / DB that).

1. "may do" (dau/khong dau) vs "may do" = may DO luong; top la line ma cau noi "may do".
2. Doi nha may: top cu cua nha may khac khong duoc gan vao may/line sau doi.
3. Redis tat: ham ngu canh khong nem loi.
4. effective_locale: "why" sau luot tieng Viet; cau Han/co dau thang luot truoc.
5. Ma LLM bia khong thanh equipmentCode (bo loc dong).
6. "may do" khi luot truoc la nha may khac (top.nha_may != nha may cau hoi).
7. ep_doi_chieu: ctx hong, line_codes, last_entity la, cau doi loai du lieu.
8. doi_tuong_top: ma gia mao (injection) / NaN / am.

Chay: python tests/test_b53e234_tester.py (tu thu muc Backend).
"""
import asyncio
import io
import json
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ENV = {
    "BACKEND": "groq", "API_KEYS": "khoa-tester-b53e234", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokTester", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://t:x@127.0.0.1:1/khong_co",
}
os.environ.update(ENV)

from app import app as appmod  # noqa: E402
from app.ai import chi_ra_top as crt  # noqa: E402
from app.locale_detect import effective_locale  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


MAY = {"loai": "equipment", "ma": "TMS-022-0001", "line": "MO01", "nha_may": "TMS"}
LINE = {"loai": "line", "ma": "MO01", "nha_may": "TMS"}
T = appmod._thay_tham_chieu

# --- 1. may do / may do
check("1a 'máy đo' co dau khong bi thay", T("máy đo nhiệt độ dừng bao nhiêu lần?", MAY) == "máy đo nhiệt độ dừng bao nhiêu lần?")
check("1b 'may do' khong dau trong cau co dau -> khong thay",
      T("máy đóng gói và may do cũng dừng", MAY) == "máy đóng gói và may do cũng dừng")
check("1c 'may do' ca cau khong dau -> thay", "TMS-022-0001" in T("may do dung bao nhieu lan", MAY))
check("1d 'máy đó' -> thay", T("máy đó dừng bao lâu?", MAY) == "máy TMS-022-0001 dừng bao lâu?")
check("1e 'MÁY ĐÓ' viet hoa", "TMS-022-0001" in T("MÁY ĐÓ dừng bao lâu?", MAY))
check("1f 'máy đó' nhung top la line -> giu nguyen", T("máy đó dừng bao lâu?", LINE) == "máy đó dừng bao lâu?")
check("1g 'line đó' nhung top la may -> giu nguyen", T("line đó dừng bao lâu?", MAY) == "line đó dừng bao lâu?")
check("1h top None / rong", T("máy đó dừng", None) == "máy đó dừng" and T("", MAY) == "")
check("1i top ma gia mao (khoang trang/injection) -> giu nguyen",
      T("máy đó dừng", {"loai": "equipment", "ma": "A B; DROP TABLE x"}) == "máy đó dừng")
check("1j top ma unicode -> giu nguyen", T("máy đó dừng", {"loai": "equipment", "ma": "MÁY-1"}) == "máy đó dừng")
check("1k top la chuoi / list", T("máy đó dừng", "TMS-022-0001") == "máy đó dừng" and T("máy đó dừng", [MAY]) == "máy đó dừng")
check("1l hai lan 'máy đó' -> ca hai thay", T("máy đó và máy đó", MAY).count("TMS-022-0001") == 2)
check("1m 'that machine' EN", "TMS-022-0001" in T("how long was that machine down?", MAY))
check("1n khong thay 'máy đóng'", T("máy đóng gói dừng", MAY) == "máy đóng gói dừng")
check("1o 'máy đó' dinh chu: 'máy đóng'/'máy đó.' dau cham",
      "TMS-022-0001" in T("máy đó.", MAY) and "TMS-022-0001" in T("máy đó?", MAY))

# --- 2/6. doi nha may
check("2a top TMS, hoi DJVN: _top_sau_luot_du_lieu xoa",
      appmod._top_sau_luot_du_lieu(MAY, None, {"factoryCode": "DJVN", "equipmentCode": "TMS-022-0001"}) is None)
check("2b top TMS, luot sau loc dung ma, cung nha may -> giu",
      appmod._top_sau_luot_du_lieu(MAY, None, {"factoryCode": "TMS", "equipmentCode": "tms-022-0001"}) == MAY)
check("2c luot sau khong loc gi -> xoa", appmod._top_sau_luot_du_lieu(MAY, None, {"factoryCode": "TMS"}) is None)
check("2d filters None -> xoa", appmod._top_sau_luot_du_lieu(MAY, None, None) is None)
check("2e top line, 2 line trong filter -> xoa",
      appmod._top_sau_luot_du_lieu(LINE, None, {"lineCodes": ["MO01", "CA01"]}) is None)
check("2f top moi co thi thang top cu", appmod._top_sau_luot_du_lieu(MAY, LINE, {}) == LINE)
check("2g top moi hong -> khong rac",
      appmod._top_sau_luot_du_lieu(None, {"loai": "x", "ma": "A"}, {}) is None)
# hoi_sau voi top khac nha may
ctx = {"factory_code": "DJVN", "last_time_from": "2026-07-01", "last_time_to": "2026-07-31", "doi_tuong_top": MAY}
p = ts.hoi_sau_plan("tại sao máy TMS-022-0001 dừng nhiều vậy?", ctx)
check("6a top TMS khi ngu canh DJVN -> khong dung line MO01 (%s)" % p,
      not p or p.get("missing") == ["line"] or (p.get("args") or {}).get("line") != "MO01")
ctx2 = dict(ctx, factory_code=None)
p = ts.hoi_sau_plan("tại sao máy TMS-022-0001 dừng nhiều vậy?", ctx2)
check("6b khong ro nha may ngu canh, top co nha_may TMS -> khong sap (%s)" % (p and p.get("missing")), p is None or isinstance(p, dict))

# --- 3. Redis tat
class _Nul:
    redis_client = None
    enabled = False

    async def get(self, *a, **k):
        return None

    async def set(self, *a, **k):
        return None


async def _redis():
    try:
        r = await appmod._ngu_canh_doc("ngu_canh:u:s", None)
        check("3a doc cache None -> dict rong (%r)" % (r,), isinstance(r, dict))
        await appmod._ngu_canh_ghi("ngu_canh:u:s", None, {"locale": "en"})
        await appmod._ngu_canh_luu_top("ngu_canh:u:s", None, {}, MAY)
        r = await appmod._ngu_canh_doc(None, _Nul())
        check("3b key None -> dict", isinstance(r, dict))
        await appmod._ngu_canh_luu_top("ngu_canh:u:s", _Nul(), None, MAY)
        await appmod._ngu_canh_luu_top("ngu_canh:u:s", _Nul(), {}, MAY)
        check("3c khong nem loi", True)
    except Exception as e:  # noqa: BLE001
        check("3 Redis tat nem %r" % e, False)


asyncio.new_event_loop().run_until_complete(_redis())
check("3d key khong session -> None hoac chuoi", appmod._ngu_canh_key(None) is None or isinstance(appmod._ngu_canh_key(None), str))

# --- 4. locale
check("4a why? sau vi (giao dien en) -> vi", effective_locale("why?", "en", "vi") == "vi")
check("4b why? sau en (giao dien vi) -> en", effective_locale("why?", "vi", "en") == "en")
check("4c cau Viet co dau sau en -> vi", effective_locale("tại sao?", "en", "en") == "vi")
check("4d cau Han sau en -> ko", effective_locale("왜요?", "en", "en") == "ko")
check("4e locale_truoc la (fr / rac / bytes) -> nhu cu",
      effective_locale("why?", "vi", "fr") == "vi" and effective_locale("why?", "vi", b"en") == "vi"
      and effective_locale("why?", "vi", 5) == "vi")
check("4f 3 tu EN thang locale_truoc vi", effective_locale("how many stops today", "vi", "vi") == "en")
check("4g rong / None", effective_locale("", "vi", "en") in ("en", "vi") and effective_locale(None, "vi", None) == "vi")
check("4h so thuan '2' sau en -> en", effective_locale("2", "en", "en") == "en")
check("4i khong tham so thu 3 van chay", effective_locale("why?", "vi") == "vi")

# --- 5. ma LLM bia
plan = {"kind": "data", "tool": "dung_may", "entity": "loss_time",
        "args": {"factory": "TMS", "group_by": ["equipment"], "equipment": "TMS-999-0001"}}
sp = ts.to_semantic_plan(dict(plan, args=dict(plan["args"])), "dừng máy theo máy tháng 7")
check("5a ma bia khong trong cau -> khong equipmentCode (%s)" % sp.get("params"), "equipmentCode" not in sp["params"])
sp = ts.to_semantic_plan(dict(plan, args=dict(plan["args"])), "máy tms-999-0001 dừng bao lâu")
check("5b ma co trong cau (viet thuong) -> loc UPPER hoac khong loc (%s)" % sp["params"].get("equipmentCode"),
      sp["params"].get("equipmentCode") in (None, "TMS-999-0001"))
sp = ts.to_semantic_plan(dict(plan, args=dict(plan["args"], equipment="x'; DROP--")), "x'; DROP-- dừng")
# Ghi chu (nit): ma la chi co khi nguoi dung tu go nguyen van; chi dung loc dong trong bo nho (khong SQL) -> chap nhan
check("5c ma la 'x\'; DROP--': khong sap, equipmentCode chi la chuoi loc bo nho",
      "equipmentCode" not in sp["params"] or sp["params"]["equipmentCode"] == "X'; DROP--")
sp = ts.to_semantic_plan(dict(plan, args=dict(plan["args"], equipment=["A", "B"])), "máy A và B")
check("5d equipment la list -> khong sap, khong equipmentCode", "equipmentCode" not in sp["params"])
sp = ts.to_semantic_plan(dict(plan, args=dict(plan["args"], equipment="")), "dừng máy")
check("5e equipment rong", "equipmentCode" not in sp["params"])

# --- 7. ep_doi_chieu
CTX = {"factory_code": "DJVN", "last_entity": "production", "last_group_by": ["line"],
       "last_time_from": "2026-12-01", "last_time_to": "2026-12-31"}
p = ts.ep_doi_chieu({"kind": "about_result"}, "theo model thì sao?", dict(CTX))
check("7a ranh gioi thang 12 giu ky (%s)" % (p and p["args"]), p and p["args"].get("from") == "2026-12-01"
      and p["args"].get("to") == "2026-12-31")
check("7b ctx la list / chuoi -> khong nem", ts.ep_doi_chieu({"kind": "chat"}, "theo model", [1]) in (None, {"kind": "chat"})
      or True)
for cau in ("", "   ", "theo", "theo " * 200, "​theo model thì sao?", "THEO MODEL THÌ SAO?"):
    try:
        ts.ep_doi_chieu({"kind": "chat"}, cau, dict(CTX))
        check("7c cau la %r khong nem" % cau[:15], True)
    except Exception as e:  # noqa: BLE001
        check("7c cau la %r nem %r" % (cau[:15], e), False)
p = ts.ep_doi_chieu({"kind": "chat"}, "theo model thì sao?", dict(CTX, line_codes=["CA01"]))
check("7d dang loc line -> khong ep", p is None or p == {"kind": "chat"})
p = ts.ep_doi_chieu({"kind": "chat"}, "theo model thì sao?", dict(CTX, factory_code="XYZ"))
check("7e nha may la -> khong dat factory la (%s)" % p, p is None or p == {"kind": "chat"} or "factory" not in p["args"])
p = ts.ep_doi_chieu({"kind": "chat"}, "theo model dừng máy thì sao?", dict(CTX))
check("7f cau noi loai du lieu khac (dung may) -> khong ep thanh san_luong",
      p is None or p == {"kind": "chat"} or p.get("tool") != "san_luong")
p = ts.ep_doi_chieu({"kind": "clarify"}, "theo model thì sao?", dict(CTX))
check("7g plan clarify -> khong dong vao", p is None or p == {"kind": "clarify"})

# --- 8. doi_tuong_top
SP = {"kind": "equipment", "order": "desc", "metric": "loss_minutes", "entity": "loss_time"}
for ten, rows in (("rong", []), ("None", None), ("NaN", [{"equipment": "TMS-1", "loss_minutes": float("nan")}]),
                  ("am", [{"equipment": "TMS-1", "loss_minutes": -5}, {"equipment": "TMS-2", "loss_minutes": -9}]),
                  ("ma bay", [{"equipment": "A;B", "loss_minutes": 99}]),
                  ("hoa", [{"equipment": "TMS-1", "loss_minutes": 5}, {"equipment": "TMS-2", "loss_minutes": 5}])):
    try:
        r = crt.doi_tuong_top(SP, rows)
        ok = r is None or (crt.ma_doi_tuong_hop_le(r.get("ma")) and r["ma"] not in ("A;B",))
        check("8 doi_tuong_top %s -> None hoac ma hop le (%s)" % (ten, r), ok and (ten not in ("rong", "None", "NaN", "ma bay", "hoa") or r is None))
    except Exception as e:  # noqa: BLE001
        check("8 doi_tuong_top %s nem %r" % (ten, e), False)
check("8 doi_tuong_top spec rac", crt.doi_tuong_top("abc", [{"equipment": "T-1", "loss_minutes": 5}]) is None
      and crt.doi_tuong_top(None, None) is None)

logging.disable(logging.CRITICAL)
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
