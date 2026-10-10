# -*- coding: utf-8 -*-
"""B10s2b2e — CHAY TAY (ton Groq): tool_selector.select() that tren ~8 cau x 2 trang thai co TRA_KHO_CHAT.

Muc dich: xac nhan desc moi trong app/config/tools.yaml dua cau "luot quet" ky da dong toi tra_kho khi co bat,
cau doi chung giu dung cong cu, va khi co tat khong cau nao ra tra_kho. Khong thuoc run_all (goi Groq).

  - Groq key: cach app tu doc (groq_keys: GROQ_API_KEY(S) env + app/config/groq_keys.txt). Worktree khong co file
    key (gitignore) -> tro GROQ_KEYS_FILE ve ban o checkout chinh neu chua dat. KHONG in key.
  - Tat cache redis (REDIS_ENABLED=false, TTL 0): khoa cache toolsel khong chua noi dung tools/co -> ket qua cu
    cua desc cu / co khac se bi tra lai (xem de-xuat-xu-ly-sau.md).
  - MES 0 luot: select() chi goi Groq.
  - Dem moi lan POST Groq (ke ca doi key khi 429); dung khi vuot --tran (mac dinh 16).

Chay: python tests/eval/kiem_b10s2b2e_select.py [--co bat|tat|ca_hai] [--tran 16]   (tu thu muc Backend)
Ma thoat 1 khi co cau sai ky vong CUNG; ky vong MEM (tra_kho cho ton cuoi ky / loi theo linh kien) chi in ra.
"""
import argparse
import asyncio
import io
import os
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

# Dat truoc khi import app: tool_selector doc ENABLED/CACHE_TTL luc import
os.environ["TOOL_SCHEMA_ENABLED"] = "true"
os.environ["TOOL_SCHEMA_CACHE_TTL"] = "0"
os.environ["REDIS_ENABLED"] = "false"
_KEY_CHINH = "/home/sun_agent/sun/Backend/app/config/groq_keys.txt"
if not os.getenv("GROQ_KEYS_FILE") and not os.path.isfile(os.path.join(BACKEND, "app", "config", "groq_keys.txt")) \
        and os.path.isfile(_KEY_CHINH):
    os.environ["GROQ_KEYS_FILE"] = _KEY_CHINH

import logging  # noqa: E402

# Cau ra None (loi Groq / JSON / _validate) can thay ly do -> in WARNING cua tool_selector, khong in httpx (URL)
logging.basicConfig(level=logging.WARNING, format="    log: %(message)s")
logging.getLogger("httpx").setLevel(logging.ERROR)

from app.ai import groq_keys  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

# (cau, ky vong khi co bat, cung?) — ky vong khi tat: KHONG tra_kho (va cau doi chung van dung tool)
CAU = [
    ("tháng 8/2026 mỗi ca quét bao nhiêu lượt ở TMS?", "tra_kho", True),
    ("số lượt quét tem theo từng tháng từ tháng 6 đến tháng 8/2026 ở TMS", "tra_kho", True),
    ("tồn kho cuối tháng 7/2026 ở TMS", "tra_kho", False),
    ("lỗi theo từng linh kiện tháng 8/2026 ở TMS", "tra_kho", False),
    ("sản lượng theo ca tháng 8/2026 TMS", "san_luong", True),
    ("tỷ lệ lỗi theo line tháng 8/2026 ở TMS", "loi", True),
    ("tồn kho hiện tại ở TMS", "ton_kho", True),
    ("thời gian dừng máy theo line tháng 8/2026 ở TMS", "dung_may", True),
]

_dem = {"groq": 0}
_tran = {"n": 16}
_goc_chat = groq_keys.chat_async


async def _chat_dem(payload, timeout):
    if _dem["groq"] >= _tran["n"]:
        raise RuntimeError("vuot tran %d luot Groq" % _tran["n"])
    _dem["groq"] += 1
    data = await _goc_chat(payload, timeout)
    # Giu noi dung LLM tra (chi JSON ke hoach, khong co key) de in khi select() ra None / sai
    _dem["raw"] = str((((data or {}).get("choices") or [{}])[0].get("message") or {}).get("content") or "")[:300]
    return data


groq_keys.chat_async = _chat_dem


async def chay(co_bat: bool):
    os.environ["TRA_KHO_CHAT"] = "1" if co_bat else "0"
    sai = 0
    for cau, kv_bat, cung in CAU:
        _dem["raw"] = ""
        plan = await ts.select(cau, {}, "vi")
        tool = (plan or {}).get("tool") or (plan or {}).get("kind") or "None"
        if co_bat:
            ok = tool == kv_bat
            kv = kv_bat
        else:
            ok = tool != "tra_kho" and (kv_bat == "tra_kho" or tool == kv_bat)
            kv = "!tra_kho" if kv_bat == "tra_kho" else kv_bat
        nhan = "DUNG" if ok else ("SAI " if cung else "MEM ")
        if not ok and (cung or not co_bat):
            sai += 1
        print("  co=%s  %-4s %-10s (ky vong %-9s) %s" % ("bat" if co_bat else "tat", nhan, tool, kv, cau))
        if not ok or plan is None:
            print("    llm: %s" % (_dem.get("raw") or "(khong co noi dung)"))
    return sai


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--co", choices=("bat", "tat", "ca_hai"), default="ca_hai")
    ap.add_argument("--tran", type=int, default=16)
    a = ap.parse_args()
    _tran["n"] = a.tran
    if not groq_keys.has_keys():
        print("KHONG co key Groq (app khong doc duoc) -> dung")
        return 2
    sai = 0
    for co in (("bat", "tat") if a.co == "ca_hai" else (a.co,)):
        sai += await chay(co == "bat")
    print("Groq: %d luot" % _dem["groq"])
    print("DAT — 0 loi" if not sai else "HONG — %d loi" % sai)
    return 1 if sai else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
