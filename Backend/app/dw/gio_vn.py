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


# ----------------------------------------------------------------------------- B64-8: ky mo / ky mac dinh
# Mot cho duy nhat cho luat "thang da qua / thang da dong / ky con chay / ky mac dinh": truoc day moi dich vu tu
# tinh (replace(day=1), monthrange, utcnow()+7h, so chuoi "%Y-%m") nen lech nhau o ranh thang va mui gio.

def _ngay_1_thang_sau(month):
    """'YYYY-MM' -> ngay 1 thang sau; thang hong / 9999-12 (tran date) -> None."""
    # Khong dung `re`: module nay chi import datetime (drive_fetch chay rieng voi stdlib toi thieu, test_drive_fetch 7l).
    # isdecimal() == \d cua re (Unicode Nd) nen cung tap dau vao voi ham cu trong dw_reader.
    s = str(month or "").strip()
    if len(s) != 7 or s[4] != "-" or not (s[:4].isdecimal() and s[5:].isdecimal()):
        return None
    y, m = int(s[:4]), int(s[5:])
    if not 1 <= m <= 12:
        return None
    try:
        return dt.date(y + 1, 1, 1) if m == 12 else dt.date(y, m + 1, 1)
    except ValueError:
        return None


def _ngay_vn(now):
    """now: None -> hom nay VN; date tran -> chinh no (nguoi goi da tinh ngay VN); datetime -> doi sang ngay VN."""
    if now is None:
        # Goi qua ten module (khong luu tham chieu): test gia hom_nay thi ham nay cung theo
        return hom_nay()
    if isinstance(now, dt.datetime):
        return (now.astimezone(VN) if now.tzinfo is not None else now).date()
    return now


def ky_mac_dinh(now=None):
    """Ky mac dinh khi nguoi goi khong gui ky (H27 b): (ngay 1 thang VN, hom nay VN).
    Den hom nay chu khong den cuoi thang: cuoi thang la ngay chua xay ra, ky mo nao cung di MES API."""
    d = _ngay_vn(now)  # nhan ca date tran (nguoi goi da co ngay VN) nhu thang_da_qua
    return d.replace(day=1), d


def thang_da_qua(month, now=None) -> bool:
    """Gio VN da qua het thang `month` ('YYYY-MM') chua (>= ngay 1 thang sau). Thang hong -> False (coi la mo)."""
    nxt = _ngay_1_thang_sau(month)
    return nxt is not None and _ngay_vn(now) >= nxt


def thang_dong(month, now_vn, snap) -> bool:
    """Luat chu SP 01/10: thang lich M da dong <=> gio VN da qua het M VA ban sao kho co ngay >= ngay 1 thang M+1.
    Dieu kien hai: ban sao chup trong thang M (vd 30/09) chua co nhung dong MES ghi cuoi ngay cuoi thang.
    Thieu ngay ban sao (comment hong) -> coi la MO: khong chung minh duoc kho da du thang thi di API."""
    nxt = _ngay_1_thang_sau(month)
    if nxt is None or snap is None or not isinstance(now_vn, dt.datetime):
        return False
    return thang_da_qua(month, now_vn) and snap >= nxt


def ky_con_chay(to, today=None) -> bool:
    """Ky ket thuc `to` (date hoac chuoi ISO) con chay: to >= hom nay VN (ky bao gom hom nay la ky chua xong)."""
    if to is None or to == "":
        return False
    t = today or hom_nay()
    if isinstance(to, dt.datetime):
        to = to.date()
    if isinstance(to, dt.date):
        return to >= t
    # Chuoi: so chuoi ISO nhu cac cho cu (nguoi goi tu cat [:10] neu can)
    return str(to) >= t.isoformat()
