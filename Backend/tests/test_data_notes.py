# -*- coding: utf-8 -*-
"""Kiem thu canh bao du lieu (G3.4 cham tran trang, G3.5 du lieu cu).

Chay:  python tests/test_data_notes.py      (tu thu muc Backend). Khong goi LLM / MES.
"""
import asyncio
import io
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, mes_gateway  # noqa: E402

fails = 0


def check(name, cond):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name)


# 1. Khong co gi -> khong canh bao
data_notes.begin()
check("rong", data_notes.warnings(True, True) == [])

# 2. Cham tran trang -> canh bao "chua day du"
data_notes.begin()
data_notes.mark_truncated("/production/search", 40, 57)
w = data_notes.warnings(True, False)
check("cat trang vi", len(w) == 1 and "chưa đầy đủ" in w[0] and "40 / 57" in w[0])
check("cat trang en", "Incomplete data" in data_notes.warnings(False, False)[0])

# 3. Du lieu cu: ky dang chay + lay tu 10 phut truoc -> bao gio lay
data_notes.begin()
now = time.time()
data_notes.mark_fetch(now - 600)
data_notes.mark_fetch(now - 30)
w = data_notes.warnings(True, True, now=now)
check("du lieu cu", len(w) == 1 and "lấy lúc" in w[0])
check("ky da dong -> khong bao", data_notes.warnings(True, False, now=now) == [])

# 4. Du lieu tuoi (30 giay) -> khong bao
data_notes.begin()
data_notes.mark_fetch(now - 30)
check("du lieu tuoi", data_notes.warnings(True, True, now=now) == [])

# 5. Ngoai request (chua begin) -> ghi khong loi, khong anh huong
data_notes._state.set(None)
data_notes.mark_truncated("/x", 40)
data_notes.mark_fetch(now)
check("ngoai request", data_notes.snapshot()["truncated"] == [])


# 6. Gateway: cache luu kem gio lay, doc ra dung noi dung + ghi gio vao data_notes
async def gateway_roundtrip():
    data_notes.begin()
    key = "mes:test-%d" % int(now)
    await mes_gateway._cache_set(key, '{"data": 1}', 60)
    data_notes.begin()
    body = await mes_gateway._cache_get(key)
    return body, data_notes.snapshot()["oldest_fetch"]

body, fetched = asyncio.run(gateway_roundtrip())
check("cache giu nguyen noi dung", body == '{"data": 1}')
check("cache tra gio lay", fetched is not None and abs(fetched - now) < 5)
check("ban ghi cu chua co gio", mes_gateway._unstamp('{"a": 1}') == '{"a": 1}')


# 7. Task con (asyncio.gather) ghi vao van ve toi request
async def child_tasks():
    data_notes.begin()

    async def adapter(path):
        data_notes.mark_truncated(path, 40, 99)

    # B10f vong 3: cung path thi gop thanh mot muc -> hai task con ghi hai path khac nhau
    await asyncio.gather(adapter("/wh"), adapter("/gr"))
    return len(data_notes.snapshot()["truncated"])

check("task con", asyncio.run(child_tasks()) == 2)


# 8. B10f vong 3: cung path danh dau hai lan -> mot muc, so trang nho hon, ly do cua lan dut
def same_path():
    data_notes.begin()
    data_notes.mark_truncated("/x", 5, 100)
    data_notes.mark_truncated("/x", 2, 100, data_notes.REASON_ERROR)
    data_notes.mark_truncated("/x", 4, 100)  # lan sau lon hon, ly do cap -> khong de len
    return data_notes.snapshot()["truncated"]

_t = same_path()
check("cung path gop mot muc (%s)" % _t, len(_t) == 1 and _t[0]["pages"] == 2 and _t[0]["reason"] == "error")

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
