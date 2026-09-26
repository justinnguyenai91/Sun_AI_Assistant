# -*- coding: utf-8 -*-
"""B05g — Gio Viet Nam dung chung cho job dem (job_dem, don_dep, chup_api, check_api).

113 chay UTC: 01:30 VN = 18:30 UTC hom truoc, nen moi thu dat ten / tinh theo ngay (log job, thu muc chup, moc xoay
vong) phai lay ngay VN o MOT cho — truoc day chup_api dung ZoneInfo, job_dem / check_api +07 viet tay, don_dep chay
tay lai lay date.today() cua may (UTC).

+07 co dinh chu khong ZoneInfo("Asia/Ho_Chi_Minh"): VN khong co gio mua he nen hai cach cho cung ket qua, ma image
python-slim co the thieu tzdata (ZoneInfo nem loi luc import).
"""
import datetime as dt

VN = dt.timezone(dt.timedelta(hours=7))


def bay_gio(now=None) -> dt.datetime:
    """Gio VN hien tai; `now` co mui gio (test) duoc doi sang VN, `now` khong mui gio coi nhu da la gio VN."""
    if now is None:
        return dt.datetime.now(VN)
    return now.astimezone(VN) if now.tzinfo is not None else now.replace(tzinfo=VN)


def hom_nay(now=None) -> dt.date:
    """Ngay VN (khong phai ngay cua may)."""
    return bay_gio(now).date()
