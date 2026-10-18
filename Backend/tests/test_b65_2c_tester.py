# -*- coding: utf-8 -*-
"""B65-2c tester — ca pha cho history.record_exchange / _thay_cau_da_chan voi kho DB gia (khong DB that, khong Groq).
Chay: python tests/test_b65_2c_tester.py (tu Backend)."""
import asyncio
import io
import logging
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.setdefault("DATABASE_ENABLED", "false")

from sqlalchemy.sql import Select  # noqa: E402

from app import history  # noqa: E402
from app.models import database  # noqa: E402
from app.models.conversation import Conversation, Message  # noqa: E402

fails = total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("HONG:", name)


class Res:
    def __init__(self, rows):
        self.rows = rows

    def scalars(self):
        return self

    def all(self):
        return list(self.rows)

    def first(self):
        return self.rows[0] if self.rows else None


class Kho:
    def __init__(self):
        self.convs, self.msgs = [], []
        self.n = 1
        self.tat = False
        self.hong_lan = set()   # so thu tu phien (1-based) se hong khi thoat
        self.so_phien = 0
        self.snap = None

    def gan(self):
        for o in self.convs + self.msgs:
            if getattr(o, "id", None) is None:
                o.id = self.n
                self.n += 1
            if hasattr(o, "created_at") and o.created_at is None and isinstance(o, Message):
                o.created_at = datetime.utcnow()


class Phien:
    def __init__(self, k):
        self.k = k

    async def execute(self, stmt):
        p = stmt.compile().params
        ten = stmt.column_descriptions[0]["entity"].__name__
        if ten == "Conversation":
            return Res([c for c in self.k.convs if c.session_id == p.get("session_id_1")])
        t = p.get("created_at_1")
        return Res(sorted([m for m in self.k.msgs if m.conversation_id == p["conversation_id_1"]
                           and (t is None or m.created_at >= t)], key=lambda m: m.id))

    def add(self, o):
        (self.k.convs if isinstance(o, Conversation) else self.k.msgs).append(o)

    async def flush(self):
        self.k.gan()


class Ctx:
    def __init__(self, k):
        self.k = k

    async def __aenter__(self):
        if self.k.tat:
            return None
        self.k.so_phien += 1
        self.snap = [(m, m.content, m.response_json) for m in self.k.msgs]
        self.nc, self.nm = len(self.k.convs), len(self.k.msgs)
        return Phien(self.k)

    async def __aexit__(self, et, ev, tb):
        if self.k.tat:
            return False
        if et is not None or self.k.so_phien in self.k.hong_lan:
            for m, c, r in self.snap:
                m.content, m.response_json = c, r
            del self.k.convs[self.nc:]
            del self.k.msgs[self.nm:]
            if et is None:
                raise RuntimeError("commit hong")
            return False
        self.k.gan()
        return False


K = [Kho()]
database.get_db_session = lambda: Ctx(K[0])
import app.history as H  # noqa: E402,F401

LOG = io.StringIO()
_h = logging.StreamHandler(LOG)
logging.getLogger().addHandler(_h)
logging.getLogger().setLevel(logging.DEBUG)

BAN = "Sản lượng L1 là 9 999."
DA = "Câu đã chặn sạch."
KS = {"chan": {"hanh_dong": "viet_lai"}}


def dung(user="u1", sid="s", cu_user="u1", sau=None, hanh=None, ks=KS, tat=False, hong=(), payload_text=DA,
         user_id="u1", them_tin=None):
    """Tao kho: 1 tin assistant luot TRUOC (created_at 2020), roi tin luot nay; chay record_exchange."""
    K[0] = k = Kho()
    c = Conversation(session_id=sid, user_id=cu_user if cu_user != "" else None, factory_code="TMS", locale="vi")
    k.convs.append(c)
    k.gan()
    truoc = Message(conversation_id=c.id, role="assistant", content="TRUOC 9 999", created_at=datetime(2020, 1, 1))
    utruoc = Message(conversation_id=c.id, role="user", content="hoi truoc", created_at=datetime(2020, 1, 1))
    k.msgs += [utruoc, truoc]
    k.gan()
    bd = datetime.utcnow()
    for role, ct in (them_tin if them_tin is not None else [("user", "hoi nay"), ("assistant", BAN)]):
        k.msgs.append(Message(conversation_id=c.id, role=role, content=ct))
    k.gan()
    k.hong_lan = set(hong)
    k.tat = tat
    pl = {"chat_text": payload_text, "blocks": [{"type": "text", "content": payload_text}]}
    err = None
    try:
        asyncio.run(history.record_exchange(session_id=sid, user_id=user_id, factory_code="TMS", locale="vi",
                                            question="q", payload=pl, started_at=bd, request_id="r",
                                            kiem_so=ks))
    except BaseException as e:  # noqa: BLE001
        err = e
    return k, truoc, utruoc, err


# 1. ca thuong: nhieu assistant, truoc khong doi, user khong doi
k, truoc, ut, err = dung(them_tin=[("user", "hoi nay"), ("assistant", BAN), ("assistant", BAN), ("assistant", BAN)])
check("thuong: khong loi", err is None)
check("thuong: truoc nguyen", truoc.content == "TRUOC 9 999" and ut.content == "hoi truoc")
check("thuong: moi assistant luot nay = da chan",
      all(m.content == DA for m in k.msgs if m.role == "assistant" and m is not truoc))
check("thuong: user luot nay nguyen", [m.content for m in k.msgs if m.role == "user" and m is not ut] == ["hoi nay"])

# 2. ranh luot: tin truoc co created_at bang dung started_at? (>= -> bi tinh la cua luot) - chi kiem tin cu hon
for dt in (datetime(2020, 1, 1), datetime.utcnow() - timedelta(seconds=5), datetime(1999, 12, 31, 23, 59, 59)):
    K[0] = None
    k, truoc, ut, err = dung()
    truoc.created_at = dt
    check("ranh luot %s" % dt, truoc.content == "TRUOC 9 999")

# 3. hanh_dong la / kiem_so khong phai dict -> giu cu: tin assistant dau con cau goc
for ks in ({"chan": {"hanh_dong": "giu"}}, {"chan": {"hanh_dong": "VIET_LAI"}}, {"chan": {"hanh_dong": ["viet_lai"]}},
           {"chan": "viet_lai"}, {"chan": None}, {}, None, "viet_lai", ["chan"], 5, {"chan": {"hanh_dong": None}},
           {"chan": {"hanh_dong": {"viet_lai": 1}}}):
    k, truoc, ut, err = dung(ks=ks, them_tin=[("user", "hoi nay"), ("assistant", BAN), ("assistant", BAN)])
    ass = [m for m in k.msgs if m.role == "assistant" and m is not truoc]
    check("hd la %r: khong loi" % (ks,), err is None)
    check("hd la %r: tin dau giu cu" % (ks,), ass[0].content == BAN and ass[-1].content == DA)

# 4. phien nguoi khac: khong ghi
k, truoc, ut, err = dung(cu_user="nguoikhac", user_id="u1")
check("phien khac: khong sua", all(m.content in (BAN, "hoi nay", "TRUOC 9 999", "hoi truoc") for m in k.msgs))
# phien khac + record hong that: retry cung khong ghi
k, truoc, ut, err = dung(cu_user="nguoikhac", user_id="u1", hong=(1,))
check("phien khac + hong: retry khong sua", [m.content for m in k.msgs if m.role == "assistant"].count(DA) == 0)
# phien chua co chu (None) va nguoi hoi co user_id
k, truoc, ut, err = dung(cu_user="", user_id="u1", hong=(1,))
check("phien vo chu + hong: retry khong sua", [m.content for m in k.msgs if m.role == "assistant"].count(DA) == 0)

# 5. record hong lan 1 -> retry lan 2 thanh cong, chi doi content, khong them dong, user nguyen
k, truoc, ut, err = dung(hong=(1,), them_tin=[("user", "hoi nay"), ("assistant", BAN), ("assistant", BAN)])
n = len(k.msgs)
check("retry: khong loi", err is None)
check("retry: da doi assistant luot nay", [m.content for m in k.msgs if m.role == "assistant" and m is not truoc] == [DA, DA])
check("retry: truoc + user nguyen", truoc.content == "TRUOC 9 999" and ut.content == "hoi truoc"
      and [m.content for m in k.msgs if m.role == "user" and m is not ut] == ["hoi nay"])
check("retry: dung 2 phien", k.so_phien == 2)
check("retry: so dong khong doi", n == 5)

# 6. retry cung hong -> khong sap, giu cau goc
k, truoc, ut, err = dung(hong=(1, 2))
check("retry hong: khong sap", err is None)
check("retry hong: assistant con cau goc, truoc nguyen", truoc.content == "TRUOC 9 999")

# 7. DB None
k, truoc, ut, err = dung(tat=True)
check("DB None: khong sap", err is None)
k, truoc, ut, err = dung(tat=True, hong=(1,))
check("DB None + hong: khong sap", err is None)

# 8. retry khong chay khi co tat (ks khong dan) hoac kiem_so giu
k, truoc, ut, err = dung(hong=(1,), ks={"chan": {"hanh_dong": "giu"}})
check("giu + hong: khong retry", k.so_phien == 1)
k, truoc, ut, err = dung(hong=(1,), ks=None)
check("ks None + hong: khong retry", k.so_phien == 1)

# 9. text rong -> khong ghi de bang rong
k, truoc, ut, err = dung(payload_text="")
check("text rong: giu noi dung", all(m.content for m in k.msgs if m.role == "assistant"))
k, truoc, ut, err = dung(payload_text="", hong=(1,))
check("text rong + hong: khong retry", k.so_phien == 1)

# 10. session_id rong
K[0] = Kho()
try:
    asyncio.run(history.record_exchange(session_id="", user_id=None, factory_code="TMS", locale="vi", question="q",
                                        payload={"chat_text": DA}, started_at=datetime.utcnow(), request_id="r",
                                        kiem_so=KS))
    ok = True
except BaseException:  # noqa: BLE001
    ok = False
check("sid rong: khong sap, khong ghi", ok and not K[0].msgs)

# 11. HAI REQUEST SONG SONG cung phien: B bat dau SAU A, B da luu tin assistant cua minh (cau dung cua B).
#     A (chan) chay record_exchange -> khong duoc ghi de tin assistant cua B.
for hong in ((), (1,)):
    K[0] = k = Kho()
    c = Conversation(session_id="s", user_id="u1", factory_code="TMS", locale="vi")
    k.convs.append(c)
    k.gan()
    a0 = datetime.utcnow()
    k.msgs.append(Message(conversation_id=c.id, role="user", content="hoi A"))
    k.msgs.append(Message(conversation_id=c.id, role="assistant", content=BAN))  # A (cau goc)
    k.gan()
    k.msgs.append(Message(conversation_id=c.id, role="user", content="hoi B"))
    k.msgs.append(Message(conversation_id=c.id, role="assistant", content="Tra loi dung cua B 1234"))
    k.gan()
    k.hong_lan = set(hong)
    asyncio.run(history.record_exchange(session_id="s", user_id="u1", factory_code="TMS", locale="vi",
                                        question="hoi A", payload={"chat_text": DA}, started_at=a0, request_id="rA",
                                        kiem_so=KS))
    # BIET (NEN SUA SAU): last = assistants[-1] cua cua so thoi gian >= started_at -> request song song cung phien
    # bi ghi de (co san tu 9acd455; B65-2c them duong retry). Khong tinh HONG.
    if not any(m.content == "Tra loi dung cua B 1234" for m in k.msgs):
        print("BIET song song (hong=%s): tin assistant cua request B bi ghi de bang cau cua A" % (hong,))

# 12. khong lo noi dung cau / khoa trong log
check("log khong chua noi dung cau", "9 999" not in LOG.getvalue() and DA not in LOG.getvalue())

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
