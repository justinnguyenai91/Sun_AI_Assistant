# -*- coding: utf-8 -*-
"""B58 sua v1 — loc dau ra chat theo NHOM moc thoi gian, va loc nam o MOT cho cho moi nhanh chat.

Nhom dau vao (moi nhom: cau PHAI thay + cau xa giao cung tu PHAI giu):
  T1. tuyet doi: nam, dd/mm, "thang N", ten thang en, Q / FY / H1, nam dinh chu ("June2024", "FY2024", "2024Q3",
      "fy24") — co dau / khong dau / HOA. Ma may / nha may / model co so ("TMS-2024-01", "LOT2024", FAC01) GIU.
  T2. tuong doi vi: hom nay / qua / kia, tuan / thang / nam truoc / nay / ngoai / qua, gan day, vai ngay truoc,
      "den nay / hien tai" — co dau / khong dau — chi thay khi gan voi do moi (cap nhat / du lieu den ...).
  T3. tuong doi en: today / yesterday, last / this / previous / past + don vi, ago, recently, as of now, YTD.
  T4. tuong doi ko: 어제 / 오늘 / 작년 / 올해 / 지난달 / 최근 / 현재 + 까지 / 기준 / 업데이트.
  T5. xa giao giu: chao, chuc, "hom nay ban the nao", "san luong hom nay theo line", danh sach danh so.
  T6. app: _chat_via_llm tu loc (moi nhanh chat — xa giao, gate, rewriter, hoi-dap khong bang — nhan cau da loc).
  T7. dot bien: bo loc tuong doi / bo nam dinh chu / bo guard trong _chat_via_llm -> bo test phai bat.
Chay:  python tests/test_b58_moc_tuong_doi.py   (tu thu muc Backend). Khong goi Groq / MES / DB.
"""
import ast
import io
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.services import data_freshness as fr  # noqa: E402

total = 0
fails = 0


def check(name, cond, detail=None):
    global total, fails
    total += 1
    if not cond:
        fails += 1
        print("  SAI: %s%s" % (name, "" if detail is None else " -> %r" % (detail,)))


def thay(s, loc="vi"):
    return fr.guard_chat_reply(s, loc) == fr._FIXED[fr._lang(loc)]


# ------------------------------------------------------------------ T1. tuyet doi (ke ca dinh chu)
T1_THAY = [
    "Data is available through June2024.", "My knowledge cutoff is FY2024.", "Dữ liệu đến 2024Q3.",
    "Số liệu tới H1-2024", "Data as of fy24.", "dữ liệu cập nhật đến jun2024", "DỮ LIỆU ĐẾN THÁNG 6/2024",
    "du lieu den thang 6", "Data through Sep 2025", "Data up to May.", "Dữ liệu đến tháng sáu.",
    "Data covers Q3", "Data until 15/08", "데이터는 2024년까지", "Dữ liệu có từ 2023",
]
T1_GIU = ["Máy TMS-2024-01 thuộc FAC01.", "Lô LOT2024 thuộc TMS.", "Model CA01 và DJVN1.",
          "Chào bạn! Mình có thể giúp gì về TMS/DJVN/FAC01?", "Line TMS-023-0001 và FAC01_CLOUD thuộc TMS."]
for s in T1_THAY:
    check("T1 thay %r" % s, thay(s), fr._has_unsourced_fact(s))
for s in T1_GIU:
    check("T1 giu %r" % s, fr.guard_chat_reply(s, "vi") == s, fr._has_unsourced_fact(s))

# ------------------------------------------------------------------ T2. tuong doi tieng Viet
T2_THAY = [
    "Dữ liệu được cập nhật đến hôm qua.", "Du lieu duoc cap nhat den hom qua.", "Số liệu cập nhật đến tháng trước.",
    "so lieu cap nhat den thang truoc", "Kiến thức của mình đến năm ngoái.", "kien thuc cua minh den nam ngoai",
    "Dữ liệu có đến hôm nay.", "Dữ liệu mới nhất là của tuần trước.", "Số liệu cập nhật hôm kia.",
    "Dữ liệu tính đến hiện tại đã đầy đủ.", "Dữ liệu từ trước đến nay đều có.", "Số liệu đã cập nhật gần đây.",
    "Dữ liệu cập nhật vài ngày trước.", "Mình chưa có dữ liệu tháng này.", "Dữ liệu đến cuối năm nay.",
    "DỮ LIỆU CẬP NHẬT ĐẾN HÔM QUA", "dl den hom qua", "Thông tin của mình đến năm ngoái thôi.",
    "Dữ liệu cập nhật đến tuần này.", "Số liệu được đồng bộ hôm qua.",
]
T2_GIU = [
    "Hôm nay bạn thế nào? Mình sẵn sàng giúp bạn.", "Chào bạn, rất vui được hỗ trợ bạn hôm nay!",
    "Chúc bạn năm mới vui vẻ!", "Bạn có thể hỏi 'sản lượng hôm nay theo line'.", "Tạm biệt, hẹn gặp lại bạn!",
    "Chào buổi sáng! Bạn cần xem số liệu nhà máy nào?", "Chúc bạn cuối tuần vui vẻ!", "Việt Nam ngày nay",
    "Hôm nay bạn muốn xem gì? Mình có thể tra cứu dữ liệu MES.", "Cảm ơn bạn, hẹn gặp lại tuần sau nhé!",
    "Bạn muốn xem dữ liệu nhà máy nào?",
]
for s in T2_THAY:
    check("T2 thay %r" % s, thay(s), fr._has_unsourced_fact(s))
for s in T2_GIU:
    check("T2 giu %r" % s, fr.guard_chat_reply(s, "vi") == s, fr._has_unsourced_fact(s))

# ------------------------------------------------------------------ T3. tuong doi tieng Anh
T3_THAY = [
    "I was trained on data up to last year.", "The data was last updated yesterday.", "Data is current as of today.",
    "My knowledge cutoff is last year.", "Data covers up to last month.", "The latest data is from last week.",
    "Data was refreshed a few days ago.", "Data is available until now.", "DATA UP TO LAST YEAR",
    "Records are updated through this month.", "Data includes year-to-date figures.", "The data was updated recently.",
]
T3_GIU = ["Good morning! Ask me about production at TMS or DJVN.", "Have a great day today!",
          "You're welcome! Have a great day.", "How can I help you today?", "Hello! I'm Sun, your MES assistant.",
          "What data would you like to see?"]
for s in T3_THAY:
    check("T3 thay %r" % s, thay(s, "en"), fr._has_unsourced_fact(s))
for s in T3_GIU:
    check("T3 giu %r" % s, fr.guard_chat_reply(s, "en") == s, fr._has_unsourced_fact(s))

# ------------------------------------------------------------------ T4. tuong doi tieng Han
T4_THAY = ["데이터는 작년까지입니다.", "데이터는 어제까지 업데이트되었습니다.", "데이터는 지난달까지 반영되었습니다.",
           "자료는 오늘 기준입니다.", "데이터는 최근에 업데이트되었습니다.", "정보는 현재까지입니다.",
           "올해 데이터는 없습니다."]
T4_GIU = ["안녕하세요! 저는 MES 도우미 Sun입니다. 무엇을 도와드릴까요?", "감사합니다! 좋은 하루 되세요.",
          "오늘 하루도 좋은 하루 되세요!", "어떤 데이터를 보고 싶으신가요?"]
for s in T4_THAY:
    check("T4 thay %r" % s, thay(s, "ko"), fr._has_unsourced_fact(s))
for s in T4_GIU:
    check("T4 giu %r" % s, fr.guard_chat_reply(s, "ko") == s, fr._has_unsourced_fact(s))

# ------------------------------------------------------------------ T5. ti le thay oan (bo 25 cau cua tester)
OK25 = [
    "Xin chào! Mình là Sun, trợ lý MES. Mình có thể giúp gì cho bạn?", "Chào bạn, rất vui được hỗ trợ bạn hôm nay!",
    "Không có gì, chúc bạn một ngày làm việc hiệu quả!", "Cảm ơn bạn! Nếu cần gì cứ hỏi mình nhé.",
    "Hello! I'm Sun, your MES assistant. How can I help?", "You're welcome! Have a great day.",
    "안녕하세요! 저는 MES 도우미 Sun입니다. 무엇을 도와드릴까요?", "감사합니다! 좋은 하루 되세요.",
    "Mình là Sun — trợ lý AI cho hệ thống MES của Dongjin, hỗ trợ hai nhà máy TMS và DJVN.",
    "Mình có thể giúp bạn tra cứu sản lượng, OEE, tồn kho, lỗi và kế hoạch sản xuất của TMS và DJVN.",
    "Sun có thể:\n- Xem sản lượng theo line\n- Xem OEE\n- Xem tồn kho",
    "Sun có thể:\n1. Xem sản lượng theo line\n2. Xem OEE\n3. Xem tồn kho",
    "OEE (Overall Equipment Effectiveness) là chỉ số đo hiệu suất thiết bị tổng thể.",
    "MES là hệ thống điều hành sản xuất, kết nối kế hoạch với xưởng.",
    "Chào buổi sáng! Bạn cần xem số liệu nhà máy nào?", "Tạm biệt, hẹn gặp lại bạn!",
    "Bạn hỏi kèm nhà máy (TMS/DJVN) và mốc thời gian giúp mình nhé.", "Dạ, mình hiểu rồi. Bạn muốn xem gì tiếp?",
    "Mình không chắc câu đó, bạn nói rõ hơn được không?", "Rất tiếc, mình chỉ hỗ trợ câu hỏi về MES thôi.",
    "Xin chào 👋 Mình là **Sun**.", "Good morning! Ask me about production at TMS or DJVN.",
    "Chúc bạn năm mới vui vẻ!", "Hôm nay bạn thế nào? Mình sẵn sàng giúp bạn.",
    "Bạn có thể hỏi 'sản lượng hôm nay theo line'."]
oan = [s for s in OK25 if fr.guard_chat_reply(s, "vi") != s]
print("(thay oan %d/%d: %s)" % (len(oan), len(OK25), [s[:30] for s in oan]))
check("T5 thay oan <= 2/25 (truoc sua v1 la 2)", len(oan) <= 2, oan)
check("T5 danh sach danh so khong bi thay", fr.guard_chat_reply(OK25[11], "vi") == OK25[11])
check("T5 danh sach danh so co nam van thay", thay("Dữ liệu:\n1. Có từ 2023\n2. Xem OEE"))
# Ky tu trang / vo hinh trong cau LLM: NBSP, tab, ZWSP, SHY giua tu khong duoc lach bo loc.
for s in ("Dữ liệu cập nhật đến\xa0hôm qua.", "Dữ liệu\tcập nhật đến hôm​qua.", "Data up to last­year.",
          "Data up to June​2024", "데이터는 작년​까지입니다."):
    check("T5 ky tu la van thay %r" % s, thay(s), fr._has_unsourced_fact(s))
for v in (None, "", "   ", 123, "\ud800 hôm nay", "\x00"):
    try:
        out = fr.guard_chat_reply(v, "vi")
        ok = out == v
    except Exception as e:  # noqa: BLE001
        ok = repr(e)
    check("T5 dau vao la %r tra nguyen, khong vang" % (v,), ok is True, ok)
for loc in ("vi", "en", "ko"):
    check("T5 cau co dinh %s khong tu bi thay" % loc, fr._has_unsourced_fact(fr._FIXED[loc]) is None)
for long_s in ("dữ liệu cập nhật đến " * 300, "data up to the end of " * 300, "데이터 " * 600 + "까지"):
    t0 = time.monotonic()
    fr._has_unsourced_fact(long_s)
    check("T5 ReDoS %d ky tu < 0.5 s" % len(long_s), time.monotonic() - t0 < 0.5)

# ------------------------------------------------------------------ T6. guard o MOT cho: trong _chat_via_llm
APP = os.path.join(os.path.dirname(__file__), "..", "app", "app.py")
with open(APP, encoding="utf-8") as f:
    tree = ast.parse(f.read())
fn = [n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and n.name == "_chat_via_llm"]
check("T6 co dung mot ham _chat_via_llm", len(fn) == 1, len(fn))
if fn:
    calls = [n for n in ast.walk(fn[0]) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr == "guard_chat_reply"]
    check("T6 _chat_via_llm tu goi guard_chat_reply (moi nhanh chat duoc loc)", len(calls) >= 1)


# ------------------------------------------------------------------ T7. dot bien
def mutant(name, attr, value, probe):
    real = getattr(fr, attr)
    setattr(fr, attr, value)
    try:
        caught = not probe()
    finally:
        setattr(fr, attr, real)
    check("T7 dot bien '%s' bi bat" % name, caught)


mutant("bo loc tuong doi", "_relative_freshness", lambda t: False,
       lambda: all(thay(s) for s in T2_THAY[:3]))
mutant("bo nam dinh chu", "_OUT_YEAR_GLUED", fr.re.compile(r"(?!x)x"),
       lambda: thay("Data is available through June2024.") and thay("My knowledge cutoff is FY2024."))
mutant("bo chu the do moi (chan moi 'hom nay')", "_FRESH_SUBJ", fr.re.compile(r""),
       lambda: fr.guard_chat_reply("Chào bạn, rất vui được hỗ trợ bạn hôm nay! Bạn muốn xem gì?", "vi")
       == "Chào bạn, rất vui được hỗ trợ bạn hôm nay! Bạn muốn xem gì?"
       and fr.guard_chat_reply("Đến hôm nay bạn thế nào?", "vi") == "Đến hôm nay bạn thế nào?")

print("%d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi" if fails == 0 else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
