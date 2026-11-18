# THOI GIAN GHEP — mot dong co duy nhat doc 'tu sang toi gio' va cac bien the.
#
# Moi cum o day -> mot khung: moc dau (dau_ca | gio cu the) + moc cuoi (bay_gio | gio cu the)
# + ngay tham chieu (mac dinh hom nay; 'hom qua' dung TRUOC cum trong vong 30 ky tu thi lay hom qua).
# Khong dat cung trong code: thoi_gian_ghep.py chi doc file nay. Gio mac dinh khi khong co lich
# MES cung lay tu day (gio_mac_dinh), khong phai so cung trong code moi.
# Regex viet trong nhay don '...' de dau \ giu nguyen. Nhom ten 'gio' (neu co) la gio cu the
# dang '8h', '8h30', '08:00', '8am'/'8pm'; code chuan hoa thanh HH:MM.
#
# Thu tu mau: moc cuoi gio cu the truoc, moc dau gio cu the sau, roi moi neo dau_ca toi gio,
# cuoi cung la dang rut gon 'sang gio'. Thu tu khong anh huong ket qua (cac mau loai tru nhau
# bang moc cuoi), nhung giu vay de doc de.

gio_mac_dinh: "06:00"

# Hau to gio: dang gio, khong phai ngon ngu cau; ap cho moi ngon ngu.
hau_to_gio:
  am: ['am']
  pm: ['pm']

# Dau buoi dung TRUOC so gio: cung nghia am/pm nhu hau_to_gio, chi khac vi tri
# (dau buoi tieng Han dung truoc gio). _parse_gio got dau nay truoc, roi moi got
# hau to; ca hai dung chung mot duong chuyen am/pm o duoi, khong nhanh rieng
# theo ngon ngu. thoi_gian_ghep.py khong doc khoa nay nen hau_to_gio giu nguyen.
dau_buoi_truoc_gio:
  am: ['am', '오전']
  pm: ['pm', '오후', '저녁']

# Hau to BUOI dung SAU so gio (tieng Viet: '6h sang', '8 gio toi'): nghia am/pm nhu
# hau_to_gio nhung la tu chi buoi, khong phai dang gio. Chi kieu_thoi_gian._parse_gio
# doc khoa nay; thoi_gian_ghep.py khong doc nen hau_to_gio giu nguyen.
hau_to_buoi:
  am: ['sáng', 'sang', 'in the morning']
  pm: ['chiều', 'chieu', 'tối', 'toi', 'in the afternoon', 'in the evening', '저녁', '오후']

# buoi_khong_doc (GS E192): day-part words next to an hour that the hour parser
# cannot turn into AM/PM with certainty ('10h dem' = 22:00 but '2h dem' = 02:00).
# An hour standing right before or after one of these words is not read at all:
# the turn asks back, the word is never dropped.
# Read by kieu_thoi_gian._gio_tai / _gio_khung only.
# GS E447: trua/noon moved to buoi_trua_12 (only hour 12 reads as 12:00);
# jeonyeok moved to the readable pm lists (dau_buoi_truoc_gio / hau_to_buoi).
buoi_khong_doc: ['đêm', 'dem', 'khuya', 'at night', 'night', 'midnight', '밤']

# buoi_trua_12 (GS E447 L2): noon words that read as 12:00 ONLY next to hour 12
# ('12 gio trua', '12 noon', '12si jeong-o'); next to any other hour the hour
# is not read at all (kieu_thoi_gian._parse_gio returns None, _gio_tai reports
# the unreadable day-part). Words come from here, never from a list in code.
buoi_trua_12: ['trưa', 'trua', 'noon', '정오']

# 3.2-R v4: cac cum tu dung cho CHUAN HOA TAT DINH khung LLM that o
# kieu_thoi_gian.doi_moc (LLM dao dong giua cac nhanh; doi_moc chuan ve mot ket qua).
# buoi_sang: cum chi buoi sang (moc dau dau_ca theo CHO-Q2). tu_bay_gio / tu_hom_nay:
# cac tu con lai duoc phep trong mot cum buoi sang (de nhan dien cum chi gom buoi
# sang + hom nay + bay gio, khong con noi dung thoi gian khac).
buoi_sang: ['sáng sớm', 'sang som', 'sáng', 'sang', 'morning', '오전', '새벽', '아침']
tu_bay_gio: ['bây giờ', 'bay gio', 'hiện tại', 'hien tai', 'tới nay', 'toi nay', 'đến nay', 'den nay', 'giờ', 'gio', 'until now', 'so far', 'now', '지금까지', '지금']
tu_hom_nay: ['hôm nay', 'hom nay', 'nay', 'today', 'this', 'the', '오늘', '금일']
# dau_ky: cum 'dau ky' theo don vi — moc cua tu_moc_den_nay / ky_lich phai la ky NAY
# (vi_tri nay) du LLM ghi vi_tri truoc.
dau_ky:
  tuan: ['đầu tuần', 'dau tuan', 'start of the week', 'beginning of the week', '주 초', '주초']
  thang: ['đầu tháng', 'dau thang', 'start of the month', 'beginning of the month', '월 초', '월초']
  quy: ['đầu quý', 'dau quy', 'start of the quarter', 'beginning of the quarter', '분기 초', '분기초']
  nam: ['đầu năm', 'dau nam', 'start of the year', 'beginning of the year', '연 초', '연초']
# ten_thu: ten ngay trong tuan -> weekday() (0 = thu Hai). Moc 'since Monday' la
# ngay thu do gan nhat, khong phai 'hom qua'.
ten_thu:
  0: ['monday', 'thứ hai', 'thu hai', '월요일']
  1: ['tuesday', 'thứ ba', 'thu ba', '화요일']
  2: ['wednesday', 'thứ tư', 'thu tu', '수요일']
  3: ['thursday', 'thứ năm', 'thu nam', '목요일']
  4: ['friday', 'thứ sáu', 'thu sau', '금요일']
  5: ['saturday', 'thứ bảy', 'thu bay', '토요일']
  6: ['sunday', 'chủ nhật', 'chu nhat', '일요일']
# dau_truoc_nua: cum chi 'ky truoc nua' (the month before last, hom kia) — LLM hay
# rut thanh vi_tri truoc.
dau_truoc_nua: ['before last', 'hôm kia', 'hom kia', '그저께', '엊그제']
# don_vi_dem: don vi dem duoc trong khung gan_day (so + don vi), gom dang so nhieu Anh.
don_vi_dem:
  gio: ['giờ', 'gio', '시', 'hours', 'hour']
  ngay: ['ngày', 'ngay', '일', 'days', 'day']
  tuan: ['tuần', 'tuan', '주', 'weeks', 'week']
  thang: ['tháng', 'thang', '월', 'months', 'month']

# 3.2-R v4 vong 2: bang tu dung chung cho chuan hoa tat dinh khung LLM that
# (kieu_thoi_gian doc; hieu_cau.kiem_khung_thoi_gian doi chieu CAU GOC qua day).
# ngay_tuong_doi: tu chi ngay tuong doi -> vi_tri cua ky_lich don_vi=ngay. Tu trong
# cau/nguyen_van QUYET vi_tri, khong tin vi_tri LLM ghi (lop 7). Gom dang co dau
# va khong dau; 'day before yesterday' phai thang 'yesterday' (khop dai nhat).
ngay_tuong_doi:
  nay: ['hôm nay', 'hom nay', 'bữa nay', 'bua nay', 'today', '오늘', '금일']
  truoc: ['hôm qua', 'hom qua', 'hqua', 'yesterday', '어제']
  truoc_nua: ['hôm kia', 'hom kia', 'day before yesterday', '그저께', '그제', '엊그제']
# buoi_khac: tu chi buoi khong phai sang (buoi sang dung buoi_sang o tren). Cau goc
# co tu buoi ma khung chi la ky_lich ca ngay -> khong tra ca ngay lang le (lop 8).
buoi_khac: ['chiều', 'chieu', 'afternoon', '오후', 'tối', 'evening', '저녁']
# dau_moc_keo_dai: tu mo dau mot khoang keo dai toi bay gio (since/from/tu...),
# dung de nhan cum doc chac cho du phong tat dinh cua khung khong_ro (lop 5).
dau_moc_keo_dai: ['since', 'from', 'từ', 'tu', '부터']
# dau_khoang_gio: dau phan cach hai moc gio trong mot khoang gio (lop 5b vong 3:
# du phong tat dinh cho khung khong_co/khong_ro co khoang gio). '-' va cac dau
# gach xu ly rieng trong code (khong phai tu).
dau_khoang_gio: ['đến', 'den', 'tới', 'toi', 'to', 'until', 'till', '까지']
# dau_ca_cum: cum chi moc dau ca (kem dau_moc_keo_dai / tu_bay_gio thi doc chac
# thanh trong_ngay dau_ca -> bay_gio).
dau_ca_cum: ['đầu ca', 'dau ca', 'start of the shift', 'start of shift', '교대 시작']

# B58 future markers in Korean (regex fragments). Shared source for
# services/data_freshness.py: that module reads this key and holds no
# Hangul literal for these markers (BÀI 59 ratchet). Single quotes keep
# backslashes literal. The first fragment ends with '|' on purpose.
b58_future_ko:
  - '내일|모레|내년|명년|향후|조만간|추후|곧|이번\s*주말|'
  - '다음\s*(?:주|달|월|해|분기)(?=에|부터|까지|중|초|말|쯤|경|께|\s|$|[.,!?)])'


# 3.2 G1: don vi so + ten thang cho kieu_thoi_gian (chi tach chu so + don vi trong chuoi *_nguyen_van,
# khong mau theo cau). File nay duoc mien ratchet bai59 nen don vi tieng Han nam o day, khong o .py.
don_vi_gio:
  gio: ['h', 'giờ', 'gio', '시']
  phut: ['phút', 'phut', '분']
don_vi_ngay:
  ngay: ['ngày', 'ngay', '일']
  thang: ['tháng', 'thang', '월']
  nam: ['năm', 'nam', '년', 'year']
# English year-unit words, read only by the relative-year helper in
# kieu_thoi_gian (the counted form 'N years ago'). The vi/ko units stay in
# don_vi_ngay.nam above; the fixed relative forms stay in layer 1.
don_vi_nam_en: ['years', 'year']
# Past markers closing a past-year phrase, per unit language ('nam truoc',
# 'years ago', 'year before', ko 'before'), read only by the relative-year
# helper in kieu_thoi_gian. No marker word is written in code.
dau_quay_lui_nam:
  vi: ['trước', 'truoc']
  en: ['ago', 'before']
  ko: ['전']
# Number words that can count a past-year phrase ('hai nam truoc', 'two
# years ago'), per language, read only by the same helper. Only a word
# from this list makes a word-counted phrase ask back; any other word
# before the year unit (a preposition, a demonstrative, 'cung ky', 'the')
# is not a count and the phrase falls through to the fixed layer-1 forms.
tu_dem_nam:
  vi: ['một', 'mot', 'hai', 'ba', 'bốn', 'bon', 'năm', 'nam', 'sáu', 'sau', 'bảy', 'bay', 'tám', 'tam', 'chín', 'chin', 'mười', 'muoi']
  en: ['one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten']
  ko: ['한', '두', '세', '네', '다섯', '여섯', '일곱', '여덟', '아홉', '열']
thang_ten: {jan: 1, january: 1, feb: 2, february: 2, mar: 3, march: 3, apr: 4, april: 4, may: 5,
  jun: 6, june: 6, jul: 7, july: 7, aug: 8, august: 8, sep: 9, sept: 9, september: 9,
  oct: 10, october: 10, nov: 11, november: 11, dec: 12, december: 12}

# Bo nhan cau bang cum tu (mau/ngay_hom_qua ben duoi) la DU PHONG khi LLM loi (luat 2 KE-HOACH-VIEC):
# mac dinh TAT. Tat -> parse() khong duoc goi o time_expressions.find/hieu_thoi_gian va dem_serial_service.chay.
bo_nhan_cau_yaml: false

# Dau hieu ngay hom qua (chi xet trong cum + 30 ky tu dung truoc cum).
ngay_hom_qua:
  vi:
    - 'h[oô]m\s*qua'
    - '\bhqua\b'
  en:
    - '\byesterday\b'
  ko:
    - '어제'

mau:
  # --- neo dau_ca, moc cuoi gio cu the: 'tu sang den 10h', 'tu dau ca den 10h30', 'from this morning to 10am'
  - id: dau_ca_den_gio
    neo_dau: dau_ca
    moc_cuoi: gio
    patterns:
      vi:
        - '(?:t[uừ]\s*)?(?:[dđ][aầ]u\s*ca|s[aáâ]ng(?:\s*nay)?)\s*(?:[dđ][eế]n|t[oớ]i)\s*(?P<gio>\d{1,2}(?:\s*(?:h|g|gi[oờ])(?:\s*\d{1,2})?|:\d{2}))(?![\d:])'
      en:
        - '\b(?:from\s+this\s+morning|this\s+morning)\s+(?:to|until|till)\s+(?P<gio>\d{1,2}(?::\d{2})?\s*(?:am|pm)?)\b'
      ko:
        - '(?:오늘\s*)?아침부터\s*(?P<gio>\d{1,2})\s*시(?:\s*\d{1,2}\s*분)?\s*까지'
  # --- moc dau gio cu the, moc cuoi bay_gio: 'tu 8h toi gio', 'from 8:00 to now'
  - id: gio_toi_gio
    neo_dau: gio
    moc_cuoi: bay_gio
    patterns:
      vi:
        - 't[uừ]\s*(?P<gio>\d{1,2}(?:\s*(?:h|g|gi[oờ])(?:\s*\d{1,2})?|:\d{2}))\s*(?:[dđ][eế]n|t[oớ]i)\s*(?:gi[oờ]|nay|b[aâ]y\s*gi[oờ]|hi[eệ]n\s*t[aạ]i)'
      en:
        - '\bfrom\s+(?P<gio>\d{1,2}(?::\d{2})?\s*(?:am|pm)?)\s+(?:to|until|till)\s+now\b'
      ko:
        - '(?P<gio>\d{1,2})\s*시(?:\s*\d{1,2}\s*분)?부터\s*지금까지'
  # --- neo dau_ca toi gio / den nay: 'tu sang toi gio', 'tu dau ca den nay', 'sang nay toi gio', 'since this morning'
  - id: dau_ca_toi_gio
    neo_dau: dau_ca
    moc_cuoi: bay_gio
    patterns:
      vi:
        - '(?:t[uừ]\s*)?(?:[dđ][aầ]u\s*ca|s[aáâ]ng(?:\s*nay)?)\s*(?:[dđ][eế]n|t[oớ]i)\s*(?:gi[oờ]|nay|b[aâ]y\s*gi[oờ]|hi[eệ]n\s*t[aạ]i)'
        - 's[aáâ]ng\s*nay\s*(?:[dđ][eế]n|t[oớ]i)\s*(?:gi[oờ]|nay)'
      en:
        - '\bsince\s+this\s+morning\b'
        - '\bfrom\s+this\s+morning\s+(?:to|until|till)\s+now\b'
        - '\bthis\s+morning\s+(?:to|until|till)\s+now\b'
        - '\bsince\s+(?:the\s+)?start\s+of\s+(?:the\s+)?shift\b'
        - '\bfrom\s+(?:the\s+)?start\s+of\s+(?:the\s+)?shift\s+(?:to|until|till)\s+now\b'
      ko:
        - '오늘\s*아침부터\s*(?:지금까지)?'
        - '아침부터\s*지금까지'
        - '교대\s*시작부터\s*(?:지금까지)?'
  # --- dang rut gon: 'sang gio' (sang = moc dau, gio = moc cuoi)
  - id: sang_gio
    neo_dau: dau_ca
    moc_cuoi: bay_gio
    patterns:
      vi:
        - 's[aáâ]ng\s+gi[oờ](?![^\W\d_])'
      en:
        - '\bthis\s+morning\s+so\s+far\b'
      ko:
        - '오늘\s*아침\s*지금'
