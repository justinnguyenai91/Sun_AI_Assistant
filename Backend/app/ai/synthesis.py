"""
LLM synthesis layer: turn planner data into an analytical narrative.

Runs AFTER the deterministic pipeline (intent -> planner -> MES data -> insights).
The LLM never decides which MES endpoint to call; it only reads the fetched
rows plus the BAN NHAN DINH (ai/nhan_dinh.py — tong, trang thai, xep hang do ma tinh) and puts
them into words in chat_text. B65-1: LLM khong con tu cham / tu tinh / tu khuyen nghi.
Fail-soft by design: any error returns None and the response ships without analysis.
"""
import os
import json
import logging
import math
import re

from app import columns
from app.ai import groq_keys
from app.ai import khung_tra_loi as _ktl_ngon  # BAI56: MOT cho quyet ngon ngu (ngon_ngu)
from app.dw import gio_vn  # B61: 'hom nay' la ngay VN, may 113 chay UTC
from app.planner import chi_so  # B65-1: moi phep chia ty le mot nguon
from app.ai import nhan_dinh as _nhan_dinh  # B65-1: danh gia do ma tinh, LLM chi dien dat

logger = logging.getLogger(__name__)

GROQ_URL = groq_keys.GROQ_URL
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
SYNTHESIS_ENABLED = os.getenv("SYNTHESIS_ENABLED", "true").strip().lower() in ("1", "true", "yes")
# Truoc day cat con 30 dong / 9000 ky tu de tiet kiem token: nhan xet chi
# noi duoc mot phan bang, nguoi dung thay "thieu chu". Gio dua du lieu DAY DU
# vao prompt; viec chan theo thoi gian/chi phi se lam o mot lop rieng.
SYNTHESIS_MAX_ROWS = int(os.getenv("SYNTHESIS_MAX_ROWS", "500"))
SYNTHESIS_MAX_DATA_CHARS = int(os.getenv("SYNTHESIS_MAX_DATA_CHARS", "60000"))
SYNTHESIS_TIMEOUT = float(os.getenv("SYNTHESIS_TIMEOUT", "60"))
# gpt-oss tieu ton token cho suy luan noi bo TRUOC khi viet cau tra loi;
# 1024 khong du -> cau bi cut giua chung (finish_reason=length).
SYNTHESIS_MAX_TOKENS = int(os.getenv("SYNTHESIS_MAX_TOKENS", "4096"))
# Groq tinh gioi han token/phut tren (prompt + max_tokens) cua MOT request.
# Free tier gpt-oss-120b: 8000. Vuot la 413, mat han phan nhan xet.
SYNTHESIS_TPM_LIMIT = int(os.getenv("SYNTHESIS_TPM_LIMIT", "8000"))
# Phan giu cho model suy luan + viet cau tra loi.
SYNTHESIS_OUTPUT_RESERVE = int(os.getenv("SYNTHESIS_OUTPUT_RESERVE", "2600"))
# JSON + tieng Viet: do thuc te ~2,6 ky tu / token (uoc luong than trong).
_CHARS_PER_TOKEN = 2.6

# B65-4d (tang 6, H1859): Sun tung goi y "cau truy van" dang SQL va goi cot bang ten ky thuat (defect_count,
# op_pct...). Mot luat chung cho moi prompt viet cho nguoi dung (phan tich, hoi dap bang cu, tro chuyen).
_LUAT_TANG_6_VI = (
    "- Người đọc là quản lý xưởng, không phải lập trình viên: KHÔNG viết câu lệnh SQL, mã lệnh hay khối ```; "
    "KHÔNG dùng tên cột kỹ thuật (dạng chữ_gạch_dưới hoặc camelCase) — gọi cột bằng tên hiển thị như trong dữ liệu.\n"
    "- Mã nhà máy (cột Nhà máy) là tên một nhà máy của công ty, không phải từ viết tắt: không giải nghĩa nó "
    "thành thuật ngữ khác.\n"
    # B65-4d luot 4 (H1860): LLM tung bao nguoi dung "cung cap du lieu" cho cau Sun chua co cong cu
    "- KHÔNG BAO GIỜ đề nghị người dùng cung cấp dữ liệu, gửi số liệu hay dán bảng: Sun tự đọc MES. Dữ liệu không "
    "trả lời đúng điều được hỏi thì nói rõ \"chưa hỗ trợ <điều được hỏi>\" và gợi ý điều xem được; không lấy số "
    "tổng khác thay vào.\n"
)
_LUAT_TANG_6_EN = (
    "- The reader is a shop-floor manager, not a programmer: NEVER write SQL, code or ``` blocks; NEVER use "
    "technical column names (snake_case or camelCase) — refer to columns by the display names used in the data.\n"
    "- A factory code (Factory column) is the name of one of the company's factories, not an acronym: never "
    "expand it into another term.\n"
    "- NEVER ask the user to provide data, send figures or paste tables: Sun reads the MES itself. If the data does "
    # B98 (b): truoc day ep chep nguyen van chuoi tieng Anh -> nguoi hoi tieng Viet nhan "not supported yet: dung
    # may tu sang toi gio". Cau "chua ho tro" phai viet bang ngon ngu nguoi hoi, khong chep mau / nhan noi bo.
    "not answer exactly what was asked, say clearly — in the SAME language the user wrote in (Vietnamese, English "
    "or Korean) — that Sun does not support what was asked yet, naming it in the user's own words (Vietnamese: "
    "\"Sun chưa hỗ trợ …\"; Korean: \"Sun은 아직 … 을(를) 지원하지 않습니다\"), and suggest what can be shown; never "
    "substitute another total. Never copy English template wording or internal labels into a Vietnamese or Korean "
    "answer.\n"
)

SYSTEM_PROMPT_VI = (
    "Bạn là chuyên gia phân tích sản xuất, hỗ trợ quản lý nhà máy qua hệ thống MES. "
    "Bạn nhận được câu hỏi của người dùng và dữ liệu thật đã truy xuất từ MES. "
    "Nhiệm vụ: viết nhận xét ngắn gọn, rõ ràng.\n"
    "Yêu cầu bắt buộc:\n"
    # B65-1 (H36–H42): ba gach cu (so voi muc tieu KPI, chi tot nhat / kem nhat, 2-3 khuyen nghi) bat LLM tu
    # cham va tu khuyen tren nguong chua ai duyet. Moi danh gia nay nam trong BAN NHAN DINH do ma tinh.
    "- Chỉ diễn đạt BẢN NHẬN ĐỊNH; không tự chấm, không tự tính, không tự gộp %; "
    "không đưa lời khuyên trừ khi người dùng hỏi.\n"
    "- CHỈ dùng số liệu được cung cấp, tuyệt đối không bịa thêm số.\n"
    "- Giao diện chat KHÔNG hiển thị được LaTeX: viết công thức bằng chữ thường "
    "(ví dụ OEE = OA x OP x OQ), không dùng \\[ \\], $$ hay \\text{}.\n"
    "- TUYỆT ĐỐI không để lại chỗ trống dạng [ngày dữ liệu], [tên line]: "
    "không biết thì bỏ hẳn cụm đó khỏi câu.\n"
    + _LUAT_TANG_6_VI +
    "- KHÔNG chép lại bảng dữ liệu: giao diện đã hiển thị bảng ngay bên dưới. "
    "Hãy dành toàn bộ câu chữ cho phần NHẬN XÉT.\n"
    "- Trả lời bằng tiếng Việt, dùng markdown gọn (in đậm số liệu quan trọng). "
    "Viết đủ ý và kết thúc trọn câu — thà ít ý mà viết trọn còn hơn nhiều ý bị cắt."
)

SYSTEM_PROMPT_EN = (
    "You are a production analytics expert assisting factory managers through an MES system. "
    "You receive the user's question and real data fetched from the MES. "
    "Task: write a concise, clear commentary.\n"
    "Requirements:\n"
    "- Only put the ASSESSMENT SHEET into words; do not score, do not compute, do not combine percentages "
    "yourself; give no advice unless the user asks for it.\n"
    "- ONLY use the provided figures; never invent numbers.\n"
    "- The chat UI cannot render LaTeX: write formulas as plain text "
    "(e.g. OEE = OA x OP x OQ), never use \\[ \\], $$ or \\text{}.\n"
    "- NEVER leave placeholders like [date] or [line name]: "
    "if you do not know a value, drop that phrase entirely.\n"
    + _LUAT_TANG_6_EN +
    "- Do NOT reprint the data table: the UI already renders it right below. "
    "Spend every word on the ASSESSMENT.\n"
    "- Answer in English, in tight markdown (bold the key figures). "
    "Finish every sentence — fewer points fully written beats many points cut short."
)


def _compact_rows(rows: list) -> str:
    """Serialize rows for the prompt within row/char budgets."""
    text, _note = _rows_for_prompt(rows, SYNTHESIS_MAX_DATA_CHARS, True)
    return text


def _est_tokens(text: str) -> int:
    return int(len(text or "") / _CHARS_PER_TOKEN) + 1


# Cot chi de hien thi/tra cuu, khong mang so lieu: bo khi phai tiet kiem token.
_PROMPT_NOISY_COLS = {
    "productionStatusLabels", "productionStatusCodes", "productionStatusCount",
    "processTypeLabels", "processTypes", "processTypeCount", "factoryCode",
    "factory_code", "version",
}


def _num(v):
    """So thuc tu so hoac chuoi '82.24%'; khong doc duoc -> None.
    MUSE-C30: doc qua chi_so.so (mot nguon) cho moi kieu, khong tu float(v) nua:
    int qua lon / NaN / inf -> None, bool -> None, khong nem OverflowError.
    """
    return chi_so.so(v)


def _slim_row(r: dict) -> dict:
    out = {}
    has_code = any(k in r for k in ("lineCode", "line"))
    for k, v in r.items():
        if k in _PROMPT_NOISY_COLS or v is None:
            continue
        if k == "lineName" and has_code:
            continue
        if isinstance(v, float):
            v = round(v, 2)
        out[k] = v
    return out


def _summarize_by_line(rows: list) -> list | None:
    """Tom tat moi line: tong cot so luong; cot ty le: gop Σtu÷Σmau (neu co cot tu/mau) + min/max."""
    key = next((k for k in ("lineCode", "line") if any(k in r for r in rows)), None)
    if not key:
        return None
    period_col = next((k for k in ("date", "month", "week", "shift") if any(k in r for r in rows)), None)
    groups: dict = {}
    for r in rows:
        groups.setdefault(str(r.get(key) or "?"), []).append(r)
    out = []
    for g, items in groups.items():
        row = {key: g, "so_dong": len(items)}
        name = next((it.get("lineName") for it in items if it.get("lineName")), None)
        if name:
            row["lineName"] = name
        if period_col:
            vals = sorted(str(it.get(period_col)) for it in items if it.get(period_col) is not None)
            if vals:
                row[period_col + "_tu"] = vals[0]
                row[period_col + "_den"] = vals[-1]
        cols = []
        for it in items:
            for k in it.keys():
                if k not in cols and k not in (key, "lineName", period_col) and k not in _PROMPT_NOISY_COLS:
                    cols.append(k)
        for c in cols:
            nums = [_num(it.get(c)) for it in items]
            nums = [n for n in nums if n is not None]
            if not nums:
                continue
            # "_percent" (plan_attainment_percent...) truoc day roi vao nhanh (tong) -> cong cac % lai voi nhau
            is_rate = (("%" in c) or c.endswith("_pct") or c.endswith("_percent") or c.lower().startswith("avg")
                       or "Tact" in c)
            if is_rate:
                # H42 b: gop line = Σtu ÷ Σmau; khong gop duoc (thieu cot tu / mau) thi chi min/max, KHONG (TB)
                ten_cs = chi_so._TEN.get(c)
                if ten_cs:
                    g = chi_so.gop(items, ten_cs)
                    if g["gop"]:
                        row[columns.khoa_phai_sinh(c, "gop")] = g["gia_tri"]
                row[columns.khoa_phai_sinh(c, "min")] = round(min(nums), 2)
                row[columns.khoa_phai_sinh(c, "max")] = round(max(nums), 2)
            else:
                row[columns.khoa_phai_sinh(c, "tong")] = round(sum(nums), 2)
        out.append(row)
    return out


# B65-4d (tang 6): LLM chep nguyen khoa JSON ra cau tra loi ("defect_count", "op_pct"). Doi khoa sang ten hien thi
# CUA GIAO DIEN (response_blocks.column_label — mot nguon, khong bang nhan moi) ngay truoc json.dumps; moi buoc
# thu gon (_slim_row / _summarize_by_line) van chay tren khoa goc.
_TEN_KY_THUAT_RE = re.compile(r"_|[a-z][A-Z]")


def _nhan_hien_thi(key, lang) -> str:
    """`lang`: locale nguoi hoi (vi / en / ko) hoac co is_vi cu (True = vi, False = en)."""
    from app.response_blocks import column_label

    try:
        return column_label(str(key), lang)
    except Exception:  # noqa: BLE001 — nhan hong thi giu khoa
        return str(key)


def _doi_nhan(rows, lang):
    """Ban sao rows voi khoa = ten hien thi. Hai khoa cung mot nhan (oa_pct / availability_pct) -> khoa sau giu ten
    goc, khong mat cot. Phan tu khong phai dict giu nguyen."""
    out = []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict):
            out.append(r)
            continue
        moi = {}
        for k, v in r.items():
            nhan = _nhan_hien_thi(k, lang)
            if nhan != k and (nhan in moi or nhan in r):
                nhan = k
            moi[nhan] = v
        out.append(moi)
    return out


_MAU_NHAN_CACHE = None


def _doi_nhan_van_ban(text: str, is_vi, bo_khong_nhan: bool = False, lang=None) -> str:
    """Thay ten cot ky thuat (co '_' / camelCase, co nhan hien thi) trong chu giai bang ten hien thi.

    `bo_khong_nhan`: ten ky thuat KHONG co nhan (wip_qty, abc_def_ghi) -> "cột này" / "this column". Giao dien
    (column_label) khong co nhan du phong cho cot la, nen khong co ten nao tot hon de goi; chi bat khoa chu thuong
    snake_case / camelCase de khong dung ma line / model viet hoa ("FC_01"). `lang`: locale cho nhan (None -> is_vi)."""
    global _MAU_NHAN_CACHE
    try:
        mau = _MAU_NHAN_CACHE
        if mau is None:
            # Bang nhan la hang so module -> bien dich 1 lan (moi chu giai deu goi ham nay)
            khoa = sorted({k for k in columns.NHAN if _TEN_KY_THUAT_RE.search(k)}, key=len, reverse=True)
            mau = _MAU_NHAN_CACHE = re.compile(
                r"(?<![A-Za-z0-9_])(%s)(?![A-Za-z0-9_])" % "|".join(re.escape(k) for k in khoa))
        out = mau.sub(lambda m: _nhan_hien_thi(m.group(1), is_vi if lang is None else lang), str(text))
        if bo_khong_nhan:
            out = _KHONG_NHAN_RE.sub(_ktl_ngon.cau("pt_cot_nay", is_vi), out)
        return out
    except Exception:  # noqa: BLE001
        return str(text)


# Khoa ky thuat con sot sau khi doi nhan: chu thuong, co '_' hoac camelCase; nuot luon tu "cột"/"column" dung truoc
# de khong ra "cột cột này". Luong tu don tren lop ky tu, khong long nhau (ReDoS).
_KHONG_NHAN_RE = re.compile(
    r"(?:(?<![^\W_])(?:cột|column) )?(?<![A-Za-z0-9_])"
    r"[a-z][a-z0-9]*(?:_[A-Za-z0-9]+)+(?![A-Za-z0-9_])|"
    r"(?:(?<![^\W_])(?:cột|column) )?(?<![A-Za-z0-9_])[a-z]+[0-9]*[A-Z][A-Za-z0-9]*(?![A-Za-z0-9_])")


def _dumps_nhan(rows, lang) -> str:
    return json.dumps(_doi_nhan(rows, lang), ensure_ascii=False, default=str)


def _rows_for_prompt(rows: list, max_chars: int, is_vi: bool, lang=None) -> tuple:
    """Tra ve (chuoi du lieu cho prompt, ghi chu cach da thu gon hoac None). `lang`: locale cho nhan cot (None -> is_vi).

    BANG TREN GIAO DIEN KHONG BI ANH HUONG — day chi la ban gui vao LLM.
    """
    rows = [r for r in (rows or [])[:SYNTHESIS_MAX_ROWS] if isinstance(r, dict)]
    # O file (bien ban kiem tra) chi can ten file — duong dan tai khong co ich cho LLM.
    # O file (bien ban kiem tra): ten file dai va vo ich cho nhan xet -> bo khoi prompt.
    rows = [{k: v for k, v in r.items() if not (isinstance(v, dict) and "url" in v)} for r in rows]
    total = len(rows)
    nl = is_vi if lang is None else lang
    full = _dumps_nhan(rows, nl)
    if len(full) <= max_chars:
        return full, None

    slim = [_slim_row(r) for r in rows]
    t = _dumps_nhan(slim, nl)
    if len(t) <= max_chars:
        return t, (
            f"Đã bỏ các cột mô tả trùng lặp (nhãn trạng thái, tên line) để vừa giới hạn; số liệu giữ đủ {total} dòng."
            if is_vi else
            f"Descriptive duplicate columns were dropped to fit the limit; all {total} rows' figures are kept."
        )

    summary = _summarize_by_line(slim)
    if summary:
        t = _dumps_nhan(summary, nl)
        if len(t) <= max_chars:
            return t, (
                f"Bảng có {total} dòng, quá lớn để gửi nguyên văn, nên dữ liệu dưới đây là TÓM TẮT THEO LINE "
                "(tổng cột số lượng; cột tỷ lệ: Σtử÷Σmẫu nếu có cột tử/mẫu, kèm min/max; khoảng ngày). Bảng đầy đủ "
                "đã hiển thị cho người dùng ngay dưới câu trả lời. Số tổng toàn bảng lấy từ BẢN NHẬN ĐỊNH. Chỉ nêu "
                "số có trong tóm tắt, không tự suy ra số của từng ngày; "
                "nói rõ với người dùng rằng nhận xét dựa trên tóm tắt theo line."
                if is_vi else
                f"The table has {total} rows, too large to send verbatim, so the data below is a PER-LINE SUMMARY "
                "(sums of quantities; rates: Σnum÷Σden where those columns exist, plus min/max; period span). The full "
                "table is shown to the user below the answer. Whole-table totals come from the ASSESSMENT SHEET. "
                "Quote only figures in the summary and never invent per-day values; tell the "
                "user the assessment is based on a per-line summary."
            )

    kept = []
    size = 2
    for r in slim:
        piece = _dumps_nhan([r], nl)[1:-1]
        if size + len(piece) + 1 > max_chars:
            break
        kept.append(r)
        size += len(piece) + 1
    return _dumps_nhan(kept, nl), (
        f"Chỉ gửi được {len(kept)}/{total} dòng đầu vì giới hạn độ dài; bảng đầy đủ hiển thị cho người dùng. "
        "Không được kết luận về các dòng không có ở đây."
        if is_vi else
        f"Only the first {len(kept)}/{total} rows fit the length limit; the full table is shown to the user. "
        "Draw no conclusions about rows not included."
    )


def _open_period_note(source: dict | None, is_vi: bool) -> str | None:
    """Ky bao gom hom nay (ca chua het) -> chi noi tien do; trang thai "ky dang mo" nam trong ban nhan dinh."""
    if not isinstance(source, dict):
        return None
    d_to = str(source.get("to") or "")[:10]
    d_from = str(source.get("from") or "")[:10]
    if not d_to:
        return None
    now = gio_vn.bay_gio()
    today = now.date().isoformat()
    # Cung luat voi nhan_dinh (ky_mo): ngay SX 06:00, khong phai ngay lich — 02:00 hoi "hom qua" ky van dang chay
    from app.ai import lich_ca as _lich_ca  # import cuc bo: lich_ca chi can gio_vn, nhung giu synthesis nhe luc nap
    if not _lich_ca.ky_con_chay_sx(d_to, now):
        return None                      # ky da dong
    same_day = d_from == d_to == today
    hhmm = now.strftime("%H:%M")
    # "tinh den HH:MM ngay X" phai la ngay hom nay: truoc day lay d_to (cuoi ky) nen ky thang 10 ra
    # "04:19 ngay 31-10" — mot moc chua xay ra, LLM chep lai thanh ngay bia (B61/T04)
    if is_vi:
        return (
            "KY NAY CHUA KET THUC — so lieu moi tinh den %s ngay %s. "
            "Ke hoach trong bang la ke hoach CA %s, con san luong thuc te moi la phan lam duoc den gio. "
            # B65-1 (H38 a): bo "uoc tinh kha nang hoan thanh" — du bao la LLM tu tinh, khong co trong du lieu
            # B78: giu CA HAI y — cum cam noi ro "dat / khong dat KPI" (mat tu e90e86a) + "khong cham"
            "VI VAY: TUYET DOI khong ket luan 'dat / khong dat KPI'; khong cham, khong goi ty le dat thap la 'kem', "
            "khong noi OEE thap (OEE dang chia cho "
            "thoi gian lam viec ca ngay theo lich), khong du bao. Hay noi ro day la TIEN DO den %s, "
            "va neu can thi nhac nguoi dung hoi lai sau khi %s ket thuc."
            % (hhmm, today, "ngay" if same_day else "ky", hhmm, "ca" if same_day else "ky")
        )
    return (
        "THIS PERIOD IS STILL RUNNING - figures are only up to %s on %s. The plan column covers the whole %s "
        "while actual output is only what has been produced so far. Therefore: NEVER conclude KPI 'met / not met' "
        "(pass/fail); do not score, never "
        "call the attainment 'poor', do not call OEE low (its denominator is the full scheduled day), and do not "
        "forecast. Describe PROGRESS so far instead."
        % (hhmm, today, "day" if same_day else "period")
    )


def nhan_ky(d_from, d_to, is_vi: bool, period: str | None = None, today=None) -> str | None:
    """B98 (a): nhan ky tinh tu from/to DA CHAY (mot nguon: khung_tra_loi.nhan_ky — cung nhan voi dong khung o dau cau
    tra loi). from/to hong -> None (ben goi giu dong "Kỳ" cu tu `period`). `period` giu trong chu ky cho ben goi cu."""
    from app.ai import khung_tra_loi
    return khung_tra_loi.nhan_ky(d_from, d_to, "vi" if is_vi else "en", today)


def _dong_nhan_ky(nhan: str, is_vi: bool) -> str:
    # B98 + B101: dong khung ky (chi so · nha may · ky) do MA gan o dau cau tra loi -> LLM khong viet lai / danh gia ky
    # va khong mo dau bang canh bao (ghi chu co dinh dat SAU cau tra loi chinh).
    if is_vi:
        return ("Kỳ dữ liệu đang xem (hệ thống đã tính sẵn từ dữ liệu): " + nhan
                + "\nHệ thống đã gắn sẵn dòng khung (chỉ số · nhà máy · kỳ) ở ĐẦU câu trả lời: KHÔNG viết lại dòng kỳ, "
                  "KHÔNG tự đánh giá hay bình luận kỳ (không viết 'không phải hôm qua', 'dữ liệu chỉ có ngày…'), không "
                  "tự so ngày với hôm nay, không đề nghị người dùng cung cấp dữ liệu ngày khác. Cần nhắc kỳ thì dùng "
                  "ĐÚNG nhãn trên. Mở đầu bằng con số chính trả lời câu hỏi, KHÔNG mở đầu bằng cảnh báo.")
    return ("Period of this data (computed by the system from the data): " + nhan
            + "\nThe system already puts a header line (metric · factory · period) at the TOP of the answer: do NOT "
              "rewrite the period line, do NOT judge or comment on the period (never write 'not yesterday', 'only "
              "data for …'), do not compare the date with today, never ask the user to provide data for another day. "
              "If you mention the period, use EXACTLY this label. Start with the main figure that answers the "
              "question, NEVER start with a warning.")


def _khoi_ghi_chu_da_hien(is_vi: bool, locale: str | None) -> str | None:
    """B98 (c): ghi chu co dinh (data_notes, gan SAU cau tra loi chinh — B101, khong qua LLM) dua vao prompt kem loi dan
    KHONG lap lai — LLM tung viet them muc "Các chỉ số bất thường cần kiểm tra" lap canh bao OP > 100%."""
    try:
        from app.adapters import data_notes
        ds = data_notes.warnings(is_vi, False, lang=locale)
    except Exception:  # noqa: BLE001 — khong doc duoc ghi chu thi bo khoi nay, khong lam hong phan tich
        return None
    if not ds:
        return None
    if is_vi:
        return ("GHI CHÚ ĐÃ HIỂN THỊ cho người dùng ngay SAU câu trả lời chính (hệ thống gắn cố định): "
                "KHÔNG lặp lại các cảnh báo này, KHÔNG lập mục riêng kiểu 'chỉ số bất thường cần kiểm tra' cho cùng "
                "line / chỉ số; cần thì chỉ nói ngắn 'xem ghi chú bên dưới'.\n" + "\n".join(ds))
    return ("NOTES ALREADY SHOWN to the user right AFTER the main answer (fixed by the system): do NOT repeat these "
            "warnings and do NOT add a separate 'anomalies to check' section for the same lines / metrics; if needed "
            "just say briefly 'see the notes below'.\n" + "\n".join(ds))


def _reply_language_rule(locale: str | None) -> str:
    """Nguoi hoi bang tieng Han -> dung loi nhac tieng Anh nhung tra loi tieng Han."""
    if _ktl_ngon.ngon_ngu(locale) == 2:
        return ("\n- The user writes in KOREAN: write the whole answer in natural Korean "
                "(keep line/model codes and numbers as-is).")
    return ""


def resolved_ticket_summary(tool_plan, execution_plan, previous_question, is_vi: bool) -> str:
    """Ticket summary for the analysis prompt (R4): only already-resolved values.

    tool (internal name, never shown to the user) / factory (display name) /
    period / group_by come from the ticket and the executed plan; nothing is
    re-read from the raw question and nothing is guessed. The previous question
    is added only when the ticket is a follow-up (khung.tham_chieu_cau_truoc),
    verbatim. Empty when there is nothing to show.
    """
    from app.planner.factory_registry import user_facing_factories as _uff
    _ticket = tool_plan if isinstance(tool_plan, dict) else {}
    _plan = execution_plan if isinstance(execution_plan, dict) else {}
    _filters = _plan.get("filters") if isinstance(_plan.get("filters"), dict) else {}
    _bits = []
    if _ticket.get("tool"):
        _bits.append(("công cụ (tên nội bộ, không in cho người dùng) " if is_vi else "tool (internal name, do not show to the user) ") + str(_ticket["tool"]))
    _factories = _uff([_filters.get("factoryCode")])
    if _factories:
        _bits.append(("nhà máy " if is_vi else "factory ") + _factories[0])
    _from_date, _to_date = str(_filters.get("from") or "").strip(), str(_filters.get("to") or "").strip()
    if _from_date or _to_date:
        _bits.append(("kỳ " if is_vi else "period ") + (_from_date + " .. " + _to_date if _from_date and _to_date else _from_date or _to_date))
    _group_by = _plan.get("group_by")
    _group_by = _group_by if isinstance(_group_by, list) else ([_group_by] if _group_by else [])
    if _group_by:
        _bits.append(("nhóm theo " if is_vi else "group by ") + ", ".join(str(x) for x in _group_by))
    if not _bits:
        return ""
    _block = (("TÓM TẮT PHIẾU ĐÃ GIẢI (chỉ dùng các giá trị này, không suy thêm): " if is_vi else
              "RESOLVED TICKET SUMMARY (use only these values, do not infer more): ")
             + "; ".join(_bits) + ".")
    _frame = _ticket.get("khung") if isinstance(_ticket.get("khung"), dict) else {}
    _prev_question = str(previous_question or "").strip()
    if _frame.get("tham_chieu_cau_truoc") is True and _prev_question:
        _block += (("\nCâu hỏi trước đó (câu nối tiếp, chỉ dùng nguyên văn): " if is_vi else
                    "\nPrevious question (follow-up, use verbatim): ") + _prev_question)
    return _block


def _build_user_message(user_input: str, rows: list, entity: str, locale: str,
                        insights: dict | None, period: str | None = None,
                        data_text: str | None = None, data_note: str | None = None,
                        source: dict | None = None, nd: dict | None = None, phep_tinh: dict | None = None,
                        tool_plan: dict | None = None, execution_plan: dict | None = None,
                        previous_question: str | None = None) -> str:
    is_vi = _ktl_ngon.ngon_ngu(locale) == 0
    total = len(rows)
    parts = []
    parts.append(("Câu hỏi của người dùng: " if is_vi else "User question: ") + str(user_input))
    _summary = resolved_ticket_summary(tool_plan, execution_plan, previous_question, is_vi)
    if _summary:
        parts.append(_summary)
    parts.append(("Loại dữ liệu: " if is_vi else "Data entity: ") + str(entity))
    if data_text is None:
        data_text, data_note = _rows_for_prompt(rows, SYNTHESIS_MAX_DATA_CHARS, is_vi, locale)
    parts.append(
        (f"Dữ liệu MES ({total} dòng):\n" if is_vi else f"MES data ({total} rows):\n")
        + data_text
    )
    if data_note:
        parts.append(("Lưu ý về dữ liệu gửi kèm: " if is_vi else "Note on the attached data: ") + data_note)
    _src = _source_note(source, is_vi)
    if _src:
        parts.append(_src.strip())
    _open = _open_period_note(source, is_vi)
    if _open:
        parts.append(_open)
    if isinstance(source, dict) and source.get("incomplete"):
        parts.append(
            "DỮ LIỆU CHƯA ĐẦY ĐỦ: MES trả quá nhiều trang nên bảng bị cắt. KHÔNG khẳng định tổng số là "
            "đầy đủ; nói rõ số liệu có thể thấp hơn thực tế." if is_vi else
            "INCOMPLETE DATA: the MES returned too many pages and the table was cut. Do NOT present totals "
            "as complete; say figures may be understated.")
    # Bang gom theo line khong co cot ngay -> khong noi ro thi LLM de lai cho
    # trong kieu "[ngay du lieu]" ngay tren dau cau tra loi.
    # B98 (a): nhan ky tinh SAN tu from/to cua ke hoach da chay (vd "hôm qua (20/10/2026)") — LLM tung tu so ngay
    # voi hom nay roi viet "20/10/2026 (không phải hôm qua)" khi hom nay la 21/10.
    _nk = nhan_ky((source or {}).get("from") if isinstance(source, dict) else None,
                  (source or {}).get("to") if isinstance(source, dict) else None, is_vi, period)
    if _nk:
        parts.append(_dong_nhan_ky(_nk, is_vi))
    elif period:
        parts.append(("Kỳ dữ liệu đang xem: " if is_vi else "Period of this data: ") + str(period))
    # "Nha may chay may line": tung nhan ve ca bai danh gia KPI ma khong co con so.
    import re as _re
    if _re.search(r"(m[aấ]y|bao\s*nhi[eê]u|nh[uữ]ng|c[aá]c)\s*(line|d[aâ]y\s*chuy[eề]n)\b|how\s+many\s+lines",
                  str(user_input or ""), _re.IGNORECASE):
        _lines = []
        for _r in rows or []:
            if isinstance(_r, dict):
                _c = _r.get("lineCode") or _r.get("line")
                if _c and _c not in _lines:
                    _lines.append(_c)
        parts.append(
            (f"Người dùng hỏi SỐ LINE. Câu đầu tiên PHẢI trả lời thẳng: có {len(_lines)} line có hoạt động sản xuất "
             f"trong kỳ ({', '.join(map(str, _lines))}), kèm tên line. Nói rõ đây là các line có lệnh sản xuất trong kỳ, "
             "line không chạy sẽ không có trong danh sách. Sau đó chỉ nhận xét NGẮN (2-3 ý).")
            if is_vi else
            (f"The user asks HOW MANY LINES. First sentence: {len(_lines)} lines had production in the period "
             f"({', '.join(map(str, _lines))}), with names. Then at most 2-3 short remarks.")
        )
    parts.extend(_column_notes(rows, is_vi, locale))
    _gc = _khoi_ghi_chu_da_hien(is_vi, locale)
    if _gc:
        parts.append(_gc)
    # B65-1: thay "Muc tieu KPI" + "Phat hien tu he thong" (insights) bang MOT ban nhan dinh do ma tinh.
    # `insights` giu trong chu ky ham cho ben goi cu, khong con dua vao prompt.
    _vb = _nhan_dinh.van_ban(nd if isinstance(nd, dict) else _nhan_dinh.nhan_dinh(rows, entity, nguon=source), is_vi,
                             locale)
    if _vb:
        parts.append(_vb)
    _pt = khoi_phep_tinh(phep_tinh, is_vi)
    if _pt:
        parts.append((_LUAT_PHEP_TINH_VI if is_vi else _LUAT_PHEP_TINH_EN).strip() + "\n" + _pt)
    return "\n\n".join(parts)


# BAI 56 v5 diem 4: ten cot trong chu giai viet la «khoa» -> thay bang nhan columns.NHAN cua ngon ngu nguoi hoi
# (cung nhan bang du lieu gui kem va giao dien); khoa khong co nhan -> giu khoa.
_KHOA_TRONG_CHU_RE = re.compile(r"«([A-Za-z][A-Za-z0-9_]*)»")


def _dien_nhan(text: str, lang) -> str:
    return _KHOA_TRONG_CHU_RE.sub(lambda m: _nhan_hien_thi(m.group(1), lang), str(text))


def _column_notes(rows: list, is_vi: bool, lang=None) -> list:
    """Chu giai cot dung CHUNG cho ca phan tich lan hoi-dap ve bang da xem. `lang`: locale cho nhan (None -> is_vi).

    Truoc day chi phan tich moi co chu giai; luong hoi lai ve bang khong co gi ->
    LLM tu suy dien y nghia cot va noi sai cong thuc voi nguoi dung.
    """
    notes = []
    # HOP cot cua moi dong, khong chi dong dau: dong dau thieu cot OA/OP (line
    # chua chay) thi truoc day he thong bao "bang khong co OEE" sai.
    cols = []
    for _r in rows if isinstance(rows, list) else []:
        if isinstance(_r, dict):
            for _k in _r.keys():
                if _k not in cols:
                    cols.append(_k)

    has_line = any(c in cols for c in ("line", "lineCode", "lineName"))
    dim = (
        "factoryCode/factory_code là MÃ NHÀ MÁY (TMS, DJVN, FAC01_CLOUD, DJVN1_CLOUD), KHÔNG phải line. "
        + ("Bảng này KHÔNG có cột line: mỗi dòng là tổng của TOÀN NHÀ MÁY theo "
           + (", ".join(c for c in cols if c in ("date", "month", "shift", "model", "process")) or "kỳ báo cáo")
           + " — tuyệt đối không nhận xét 'line tốt nhất/kém nhất' hay 'chỉ có một line'. "
             "Muốn so sánh line thì phải hỏi lại 'theo line'."
           if not has_line else "Cột line/lineCode là dây chuyền sản xuất.")
        if is_vi else
        "factoryCode/factory_code is the FACTORY code (TMS, DJVN, FAC01_CLOUD, DJVN1_CLOUD), never a line. "
        + ("This table has NO line column: each row is a FACTORY-WIDE total — never claim a best/worst line "
           "or that there is 'only one line'."
           if not has_line else "line/lineCode is the production line.")
    )
    notes.append(("Chú giải chiều dữ liệu: " if is_vi else "Dimension guide: ") + dim)

    # OEE that su (module OEE: lich lam viec + loss time)
    if any(k in cols for k in ("oa_pct", "availability_pct", "loss_minutes")):
        notes.append(
            "Chú giải cột: work_minutes = thời gian làm việc theo lịch (đã trừ nghỉ), loss_minutes = thời gian dừng, "
            "availability_pct/oa_pct = OA, op_pct = OP (sản lượng×tact/thời gian vận hành), oq_pct = OQ, oee_pct = OA×OP×OQ."
            if is_vi else
            "Column guide: work_minutes = scheduled working time (rest excluded), loss_minutes = downtime, "
            "availability_pct/oa_pct = OA, op_pct = OP (output×tact/operating time), oq_pct = OQ, oee_pct = OA×OP×OQ."
        )

    # OP/OEE > 100%: PHAI neu con so ra roi nhan xet, khong duoc lo di.
    # Copilot cap so thuc te va danh gia so do; nguoi dung tu quyet dung/sai.
    _over = []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict):
            continue
        name = r.get("line") or r.get("lineCode") or r.get("lineName") or r.get("factoryCode") or "?"
        for c in ("op_pct", "OP %", "oee_pct", "OEE %"):
            # B53c2(1): so tren so da lam tron 2 nhu oee_service / nhan_dinh (100,004 hien 100 -> khong la bat thuong)
            v = chi_so.so(r.get(c))
            if v is not None and round(v, 2) > 100:
                _over.append(f"{name}: {c}={r.get(c)}")
    if _over:
        notes.append(
            "BAT THUONG can noi ro trong cau tra loi: " + "; ".join(_over[:12]) + ". "
            "Bat buoc: (1) NEU DUNG con so nay ra, khong duoc bo qua hay lam tron ve 100%; "
            "(2) noi day la muc cao bat thuong; (3) neu nguyen nhan hay gap nhat la LICH LAM VIEC "
            "(work calendar) khai bao thieu ngay so voi san luong da ghi nhan, nen thoi gian van hanh "
            "nho hon thuc te; (4) noi ro van con kha nang khac la cai tien san xuat chay nhanh hon tact "
            "chuan, nen KHONG khang dinh chac chan la sai; (5) moi nguoi dung bo sung/kiem tra lich lam "
            "viec cua line do roi hoi lai de tinh lai chinh xac; (6) trong BAN NHAN DINH gia tri nay co trang "
            "thai 'bat thuong': ghi la 'chua danh gia duoc - can kiem tra du lieu'."
            if is_vi else
            "ANOMALY that must be stated in the answer: " + "; ".join(_over[:12]) + ". "
            "You must: (1) REPORT the figure as-is, never omit or clamp it to 100%; (2) say it is "
            "abnormally high; (3) give the most common cause \u2014 the work calendar is missing days "
            "relative to recorded output, so operating time is understated; (4) note it may also be a "
            "genuine process improvement running faster than standard tact, so do NOT assert it is "
            "definitely wrong; (5) invite the user to check/complete that line's work calendar and ask "
            "again for a recalculation; (6) the ASSESSMENT SHEET marks it 'anomaly': record it as "
            "'cannot be assessed - data needs checking'."
        )

    # Bang can doi vat tu (adapter supply)
    if "required_qty" in cols and "shortage_qty" in cols:
        # Ban du lieu gui cho LLM co the bi thu gon; bang lai sap xep thieu-nhieu
        # len dau -> LLM nhin phan dau roi ket luan "tat ca deu thieu". Dua so
        # tong da dem tren TOAN BO bang vao day.
        _tot = [r for r in rows if isinstance(r, dict)]
        _short = [r for r in _tot if (r.get("shortage_qty") or 0) > 0]
        _real = [r for r in _tot if (r.get("shortage_after_inbound_qty") or 0) > 0]
        _saved = len(_short) - len(_real)
        notes.append(
            ("SỐ TỔNG ĐÃ ĐẾM TRÊN TOÀN BỘ BẢNG (dùng ĐÚNG các số này, không tự đếm lại từ phần dữ liệu được gửi): "
             "tổng %d mã vật tư; %d mã thiếu so với tồn hiện có; trong số đó %d mã sẽ đủ nếu hàng "
             "đang chờ về đúng hẹn, còn %d mã VẪN THIẾU (phải mua thêm). "
             "Nếu %d = 0 thì kết luận là ĐỦ (với điều kiện hàng về đúng hẹn).")
            % (len(_tot), len(_short), _saved, len(_real), len(_real))
            if is_vi else
            ("EXACT TOTALS over the WHOLE table (use these, do not recount): %d materials, "
             "%d SHORT, %d OK.") % (len(_tot), len(_short), len(_tot) - len(_short))
        )
        _neg = [r for r in _tot if (r.get("available_qty") or 0) < 0]
        if _neg:
            # Ton am = backflush nhieu hon luong cap xuong line -> loi so lieu,
            # khong phai "no vat tu". Phai noi ro keo nguoi dung hieu nham.
            notes.append(
                ("%d mã có '«available_qty»' ÂM (ví dụ %s). Đây là dấu hiệu SAI Dữ LIỆU tồn "
                 "(backflush trừ nhiều hơn lượng thực cấp xuống line), không phải nợ vật tư. "
                 "Nêu ra như một việc cần kiểm tra số liệu, và ĐừNG diễn giải 'Đủ %%' âm như một tỷ lệ thật.")
                % (len(_neg), ", ".join(str(r.get("material_code")) for r in _neg[:5]))
                if is_vi else
                ("%d materials have NEGATIVE available stock (e.g. %s) — a stock-data error "
                 "(backflush exceeded issues), not a real debt. Flag it for data checking.")
                % (len(_neg), ", ".join(str(r.get("material_code")) for r in _neg[:5]))
            )
        notes.append(
            "Chú giải bảng cân đối vật tư: '«required_qty»' = nhu cầu thành phẩm × định mức BOM (đã nhân dồn qua mọi cấp); "
            "'«available_qty»' = «stock_qty» + «line_stock_qty»; '«shortage_qty»' = «required_qty» − «available_qty» (chỉ phần dương). "
            "'«supplier_stock_qty»' = hàng ĐANG NẰM TẠI KHO NHÀ CUNG CẤP, KHÔNG tính vào «available_qty». "
            "ĐừNG nói nó 'đang trên đường về' hay 'sắp về' — dữ liệu không cho biết điều đó; chỉ nói là "
            "hàng còn ở NCC, muốn dùng thì phải kéo về. "
            "'«in_transit_qty»' = hàng IN_TRANSIT có ETA RƠI VÀO KỲ này; '«pending_receipt_qty»' = hàng đã về, "
            "phiếu nhập chưa đóng; '«incoming_qty»' = tổng hai cái đó. Cột '«eta»' là ngày về sớm nhất — nêu ra khi "
            "nói một mã 'đủ nếu hàng về đúng hẹn'. "
            "'«after_period_qty»' = hàng đang trên đường nhưng ETA sau kỳ (hoặc chưa có ETA) — KHÔNG được tính là đủ, "
            "nhưng hãy nói rõ nếu nó làm thay đổi bức tranh. "
            "'«shortage_after_inbound_qty»' = «required_qty» − «available_qty» − «incoming_qty». PHẢI tách bạch hai nhóm: "
            "mã 'Đủ nếu hàng về đúng hẹn' chỉ cần giục giao đúng hẹn, còn mã 'Thiếu' là phải mua thêm. "
            "Chưa trừ hao hụt (loss/scrap) — nêu rõ giới hạn này. "
            "Bảng liệt kê cả bán thành phẩm và linh kiện của nó; tồn bán thành phẩm CHƯA được trừ khỏi nhu cầu linh kiện, "
            "nên một số mã có thể được tính hơi dư — nói rõ khi kết luận. "
            "'Đủ %' là mức đáp ứng vật tư, KHÔNG liên quan tới các mục tiêu KPI sản xuất — tuyệt đối không so nó với 95%% hay bất kỳ ngưỡng KPI nào. "
            "Cột '«demand_source»' cho biết nhu cầu lấy từ đâu — phải nói rõ trong câu trả lời. "
            "Hãy trả lời TRỰC TIẾP 'đủ hay không', nêu số mã thiếu và 3-5 mã thiếu nặng nhất kèm số lượng."
            if is_vi else
            "Coverage table: '«required_qty»' = finished-good demand x BOM rate (multiplied down every level); "
            "'«available_qty»' = warehouse + line stock; '«shortage_qty»' = shortage. Supplier stock is NOT counted as available. "
            "Loss/scrap and in-transit purchases are not included — state both limits. Answer 'enough or not' directly."
        )

    if "planned_start" in cols and "po_no" in cols:
        notes.append(
            "Bảng LỊCH SẢN XUẤT: mỗi dòng là một lệnh sản xuất. Giờ đã đổi sang giờ nhà máy (+07:00). "
            "'«po_progress_percent»' = «po_actual_qty» ÷ «po_plan_qty» của lệnh. 'Trễ so với kế hoạch' = đã quá '«planned_end»' mà chưa đủ số lượng. "
            "'«actual_start»' trống = lệnh chưa chạy. Người dùng đang xem biểu đồ Gantt theo line ngay dưới câu trả lời. "
            "Hãy nêu: số lệnh theo tình trạng, các lệnh trễ (lệnh, line, tiến độ), line nào đang bận nhất."
            if is_vi else
            "PRODUCTION SCHEDULE table: one row per production order; times are factory local time (+07:00). "
            "'«po_progress_percent»' = actual ÷ plan. 'Trễ so với kế hoạch' = past planned end but not complete. "
            "Summarise order counts by status, list late orders, and the busiest lines."
        )
    if "po_eta" in cols:
        notes.append(
            "Bảng HÀNG ĐANG VỀ (inbound delivery): 'Đang trên đường' = chưa về, ETA chưa tới; "
            "'Quá ETA chưa về' = đã quá ngày ETA mà vẫn chưa về — cần giục nhà cung cấp; "
            "'Đã về' = đã về trong kỳ đang xem. '«delay_vs_po_days»' = ETA hiện tại − ETA cam kết trên PO "
            "(dương là chậm). Hàng đang trên đường luôn được liệt kê dù ETA ngoài kỳ. "
            "Hãy nêu: bao nhiêu lô đang về, lô nào quá ETA, lô nào chậm so với PO nhiều nhất."
            if is_vi else
            "INBOUND DELIVERY table: 'Đang trên đường' = in transit; 'Quá ETA chưa về' = past ETA, not arrived; "
            "'Đã về' = arrived in the period. '«delay_vs_po_days»' = current ETA − PO ETA (positive = late)."
        )
    if "planned_date" in cols and "pm_no" in cols:
        notes.append(
            "Bảng LỊCH BẢO TRÌ: 'Đúng hạn' = làm trước/đúng ngày kế hoạch; 'Trễ hạn' = đã làm nhưng sau ngày kế hoạch; "
            "'Quá hạn chưa làm' = đã qua ngày kế hoạch mà chưa làm; 'Chưa làm' = chưa tới ngày. "
            "Hãy nêu các máy quá hạn chưa làm trước tiên."
            if is_vi else
            "MAINTENANCE SCHEDULE table: on time / late / overdue not done / not yet due. List overdue machines first."
        )
    if "report_file" in cols:
        notes.append(
            "Bảng BIÊN BẢN KIỂM TRA: mỗi dòng là một file biên bản đính kèm phiếu kiểm tra; người dùng bấm vào "
            "cột '«report_file»' để mở file PDF. Đừng nói rằng bạn đã đọc nội dung file — bạn chỉ thấy tên file và kết quả phiếu. "
            "'«result»' PENDING = phiếu chưa có kết luận."
            if is_vi else
            "INSPECTION REPORTS table: one row per attached report file; the user opens the PDF from the '«report_file»' column. "
            "Do not claim to have read the file contents."
        )
    if any(k in cols for k in ("planned_start", "po_eta", "pm_no", "report_file")):
        # So dem CHINH XAC tinh san: LLM tu dem bang dai hay sai (64 dong -> noi 49).
        _st_key = "status" if "status" in cols else ("result" if "result" in cols else None)
        _cnt = {}
        for _r in rows:
            if isinstance(_r, dict) and _st_key:
                _v = str(_r.get(_st_key) or "")
                _cnt[_v] = _cnt.get(_v, 0) + 1
        _parts = [f"tổng {len(rows)} dòng" if is_vi else f"{len(rows)} rows in total"]
        if _cnt:
            # BAI 56 v5: "theo" la chu Viet lot vao ban en (truoc v5 da vay)
            _parts.append((f"theo '«{_st_key}»': " if is_vi else f"by '«{_st_key}»': ") + ", ".join(f"{k}: {v}" for k, v in sorted(_cnt.items(), key=lambda x: -x[1])))
        if "receipt_no" in cols:
            _n_gr = len({str(_r.get("receipt_no")) for _r in rows if isinstance(_r, dict)})
            _parts.append((f"{len(rows)} dòng = {len(rows)} file biên bản, thuộc {_n_gr} phiếu nhập khác nhau") if is_vi
                          else f"{len(rows)} report files across {_n_gr} distinct receipts")
        if "ng_percent" in cols:
            # MUSE-C23: tu va mau phai tren CUNG tap dong du (ca SL lo va NG doc duoc,
            # huu han, >= 0). B65-1: chia qua chi_so.ty_le; SL lo = 0 thi noi "chua tinh duoc", khong in 0% (so bia)
            _lot = 0.0
            _ng = 0.0
            _n_ok = 0
            _n_skip = 0
            for _r in rows if isinstance(rows, list) else []:
                if not isinstance(_r, dict):
                    continue
                _v_lot = _num(_r.get("lot_qty"))
                _v_ng = _num(_r.get("ng_qty"))
                if (_v_lot is None or _v_ng is None or _v_lot < 0 or _v_ng < 0):
                    _n_skip += 1
                    continue
                _n_ok += 1
                _lot += _v_lot
                _ng += _v_ng
            if not math.isfinite(_lot) or not math.isfinite(_ng):
                _overflow = True
            else:
                _overflow = False
            _tl = chi_so.ty_le(_ng, _lot) if (not _overflow and _lot > 0) else None
            if _overflow:
                _rate_vi = "chưa tính được (tổng vượt giới hạn số)"
                _rate_en = "cannot compute (sum overflow)"
            elif _tl is not None:
                _rate_vi = f"{_tl:.3f}%"
                _rate_en = f"{_tl:.3f}%"
            elif _n_ok == 0:
                _rate_vi = "chưa tính được (không dòng nào đủ SL lô và NG)"
                _rate_en = "not computable (no row has both lot qty and NG)"
            else:
                _rate_vi = "chưa tính được (tổng SL lô = 0)"
                _rate_en = "not computable (total lot qty = 0)"
            _skip_vi = f" (bỏ {_n_skip} dòng thiếu/không đọc được SL lô hoặc NG)" if _n_skip > 0 else ""
            _skip_en = f" ({_n_skip} rows skipped: lot qty or NG missing/unreadable)" if _n_skip > 0 else ""
            if _overflow:
                _parts.append((f"tỷ lệ NG chung {_rate_vi}" + _skip_vi)
                              if is_vi else
                              (f"overall NG rate {_rate_en}" + _skip_en))
            else:
                _parts.append((f"tổng SL lô {_lot:,.0f}, tổng NG {_ng:,.0f}, tỷ lệ NG chung {_rate_vi}" + _skip_vi)
                              if is_vi else
                              (f"total lot qty {_lot:,.0f}, total NG {_ng:,.0f}, overall NG rate {_rate_en}" + _skip_en))
        notes.append(("SỐ ĐẾM CHÍNH XÁC (dùng đúng các số này, không tự đếm lại): " if is_vi
                      else "EXACT COUNTS (use these, do not recount): ") + "; ".join(_parts) + ".")
        if "report_file" in cols:
            notes.append(
                "'«lot_qty»' = số lượng của lô hàng được kiểm, '«sample_qty»' = số mẫu lấy ra kiểm, '«ng_qty»' = tổng số lỗi phát hiện "
                "(kể cả khi phân loại/sort cả lô — xem cột '«action»'), nên «ng_qty» CÓ THỂ lớn hơn «sample_qty». "
                "'«ng_percent»' = «ng_qty» ÷ «lot_qty», đã tính sẵn — dùng đúng cột này, KHÔNG tự chia «ng_qty» cho «sample_qty». "
                "'«receipt_date»' = ngày nhập hàng (kỳ đang hỏi lọc theo ngày này); '«production_date»' = ngày sản xuất của nhà cung cấp, "
                "có thể cũ hơn nhiều — KHÔNG coi đó là phiếu ngoài kỳ. "
                "'«result»' là kết luận của QC; lô PASS mà có NG thường là đã sort loại lỗi rồi nhận."
                if is_vi else
                "'«lot_qty»' = lot qty, '«sample_qty»' = sample size, '«ng_qty»' = all defects found (including lot sorting), so NG may exceed the sample. "
                "'«ng_percent»' = NG ÷ lot qty, precomputed — use it, never divide by sample. "
                "'«receipt_date»' = receipt date (period filter); '«production_date»' = supplier production date, may be much older."
            )
        # B65-1 bo loi dan (18) "khong co muc tieu KPI...": nay khong bang nao co nguong tren prompt, va system
        # prompt da cam tu cham cho moi bang.

    # KPI tu tinh tu bang san luong
    # Ten cot chuan (app/columns.py): khoa ky thuat, gia tri la SO phan tram.
    if any(k in cols for k in ("plan_attainment_percent", "yield_percent", "defect_percent")):
        notes.append(
            "Chú giải cột KPI (bảng sản lượng) — dùng đúng, không suy diễn; giá trị là số phần trăm: "
            "'plan_attainment_percent' (gọi là Tỷ lệ đạt) = sản lượng thực tế ÷ kế hoạch, tính theo SỐ LƯỢNG, "
            "không liên quan thời gian máy chạy; 'defect_percent' (Tỷ lệ lỗi) = lỗi ÷ thực tế; "
            "'yield_percent' (Chất lượng) = (thực tế − lỗi) ÷ thực tế. Khi viết, dùng tên tiếng Việt trong ngoặc."
            if is_vi else
            "KPI column guide (production table) — use exactly, do not infer; values are percentages: "
            "'plan_attainment_percent' (Achievement) = actual ÷ planned QUANTITY, unrelated to machine running time; "
            "'defect_percent' (Defect rate) = defects ÷ actual; 'yield_percent' (Yield) = (actual − defects) ÷ actual. "
            "Use the names in brackets when writing."
        )

    # OEE that ghep vao bang san luong (Planner._attach_real_oee) hoac bang OEE rieng
    if "oa_pct" in cols or "oee_pct" in cols:
        notes.append(
            "Cột OEE trong bảng là OEE THẬT, lấy từ lịch làm việc và thời gian dừng máy: "
            "'oa_pct' (OA %) = (thời gian làm việc theo lịch − thời gian dừng) ÷ thời gian làm việc; "
            "'op_pct' (OP %) = sản lượng × tact ÷ thời gian vận hành; 'oq_pct' (OQ %) = (thực tế − lỗi) ÷ thực tế; "
            "'oee_pct' (OEE %) = OA × OP × OQ. Không được mô tả OA là 'tỷ lệ đạt kế hoạch'."
            if is_vi else
            "The OEE columns are REAL OEE from work calendar and downtime: "
            "'oa_pct' (OA %) = (scheduled work time − downtime) ÷ scheduled work time; "
            "'op_pct' (OP %) = output × tact ÷ operating time; 'oq_pct' (OQ %) = (actual − defects) ÷ actual; "
            "'oee_pct' (OEE %) = OA × OP × OQ. Never describe OA as plan attainment."
        )
    elif "plan_attainment_percent" in cols:
        notes.append(
            "Bảng này KHÔNG có cột OEE vì nhà máy chưa có dữ liệu lịch làm việc/thời gian dừng máy. "
            "Tuyệt đối không tự tính hay ước lượng OEE từ Tỷ lệ đạt — hãy nói rõ là chưa có dữ liệu để tính OEE."
            if is_vi else
            "This table has NO OEE column because the factory lacks work-calendar/downtime data. "
            "Never derive or estimate OEE from achievement — say the data needed for OEE is not available."
        )

    # B65-4d: du lieu gui LLM da mang ten hien thi (_rows_for_prompt) -> chu giai phai goi cot cung ten do
    nl = is_vi if lang is None else lang
    return [_doi_nhan_van_ban(_dien_nhan(n, nl), is_vi, lang=nl) for n in notes]


async def generate_analysis(
    user_input: str,
    rows: list,
    entity: str = "production",
    locale: str = "vi",
    insights: dict | None = None,
    period: str | None = None,
    source: dict | None = None,
    nhan_dinh: dict | None = None,
    phep_tinh: dict | None = None,
    tool_plan: dict | None = None,
    execution_plan: dict | None = None,
    previous_question: str | None = None,
) -> str | None:
    """Return an analytical narrative for the fetched data, or None (non-fatal) on any failure.

    nhan_dinh = ban nhan dinh app.py da tinh (ai/nhan_dinh.py); None -> tinh tai cho tu rows + source.
    phep_tinh = ket qua phep_tinh.tinh (B65-3, vd du bao cuoi ca) — LLM chi chep.
    """
    if not SYNTHESIS_ENABLED:
        return None
    if not groq_keys.has_keys():
        logger.info("Synthesis skipped: chua cau hinh key Groq nao")
        return None
    if not isinstance(rows, list) or not rows:
        return None

    is_vi = _ktl_ngon.ngon_ngu(locale) == 0
    system = SYSTEM_PROMPT_VI if is_vi else SYSTEM_PROMPT_EN + _reply_language_rule(locale)
    # Tinh MOT lan (build() goi lai nhieu lan khi co gang vua ngan sach token)
    nd = nhan_dinh if isinstance(nhan_dinh, dict) else _nhan_dinh.nhan_dinh(rows, entity, nguon=source)
    da_gui: dict = {}

    def build(max_chars):
        text, note = _rows_for_prompt(rows, max_chars, is_vi, locale)
        da_gui["note"] = note
        return _build_user_message(user_input, rows, entity, locale, insights, period,
                                   data_text=text, data_note=note, source=source, nd=nd, phep_tinh=phep_tinh,
                                   tool_plan=tool_plan, execution_plan=execution_plan,
                                   previous_question=previous_question)

    kq = await _fit_and_call(system, build, "phan tich")
    _ghi_nguon_prompt(nd, da_gui.get("note"), is_vi)
    return kq


def _ghi_nguon_prompt(nd, note, is_vi: bool) -> None:
    """B65-2b: so LLM duoc thay trong prompt nhung khong nam trong rows -> ghi nguon cho tang 7 (kiem_so).

    - nd: ban nhan dinh synthesis tu tinh khi ben goi khong truyen (answer_about_result luon tu tinh) — z, tong
      toan bang... (eval 9869 cau 112 "z = 2,30").
    - note: ghi chu "Chi gui duoc N/M dong" cua lan build CUOI (lan thuc su gui) — LLM chep "N mat hang"
      (cau 11/13/46). build() goi nhieu lan voi ngan sach khac nhau -> chi lay lan cuoi, khong ghi moi N da thu.
    Loi -> bo qua (tang log khong lam hong cau tra loi)."""
    try:
        from app.ai import kiem_so
        vb = [note] if note else []
        if isinstance(nd, dict):
            vb.append(_nhan_dinh.van_ban(nd, is_vi))
        # "5/10 dong" trong ghi chu bi bo tach so che thanh ngay 5/10 -> them N, M dang so nguyen
        so_note = [int(x) for x in re.findall(r"\d{1,6}", str(note or ""))]
        kiem_so.ghi_nguon(nhan_dinh=[nd if isinstance(nd, dict) else None, so_note], van_ban=vb)
    except Exception as e:  # noqa: BLE001
        logger.warning("[KiemSo] ghi nguon synthesis loi: %s", type(e).__name__)


# B65-3 (tang 5b): phep tinh nguoi dung xin (tong, trung binh, ty trong, con thieu, can moi ngay, du bao...) do MA
# tinh (app/ai/phep_tinh.py) va dua vao khoi KET QUA PHEP TINH; LLM chi chep lai.
_LUAT_PHEP_TINH_VI = (
    "- Phép tính (tổng, trung bình, tỷ trọng, còn thiếu, cần mỗi ngày, dự báo...) CHỈ lấy số từ khối "
    "KẾT QUẢ PHÉP TÍNH; chép đúng số, giữ nguyên chữ 'dự báo' và cách tính kèm theo. Không có khối đó, hoặc khối "
    "ghi 'chưa tính được', thì nói chưa tính được (kèm lý do trong khối nếu có) — không tự tính.\n"
)
_LUAT_PHEP_TINH_EN = (
    "- Calculations (total, average, share, remaining, needed per day, forecast...) take numbers ONLY from the "
    "CALCULATION RESULT block; copy them exactly, keep the word 'forecast' and the stated method. If that block is "
    "missing or says 'not computed', say it is not computed yet (with the block's reason if any) — never compute.\n"
)


def khoi_phep_tinh(kq: dict | None, locale) -> str:
    """Khoi KET QUA PHEP TINH cho prompt / tra loi du phong. Ten cot ky thuat -> ten hien thi (B65-4d tang 6).
    BAI 56: `locale` la chuoi ngon ngu (vi/en/ko) hoac co is_vi cu (True = vi); bon dong khung theo khung_tra_loi
    (ko co that), nhan tung dong ket qua do tang phep_tinh chi co vi/en -> ko dung nhan en."""
    if not isinstance(kq, dict):
        return ""
    from app.ai import khung_tra_loi as _ktl
    from app.ai import phep_tinh as _pt

    return _doi_nhan_van_ban(_pt.khoi_van_ban(kq, _ktl.MA_NGON_NGU[_ktl.ngon_ngu(locale)], _ktl.khoi_phep_tinh_nhan(locale)),
                             locale, bo_khong_nhan=True)


QA_SYSTEM_PROMPT_VI = (
    "Bạn là chuyên gia phân tích sản xuất của hệ thống MES. Người dùng vừa nhận một bảng dữ liệu "
    "và đang hỏi thêm về nó (tại sao, có đúng không, chỉ có vậy thôi à, giả định ngưỡng khác thì sao, nên làm gì...).\n"
    # B65-1: bo "tinh toan khi can" (so tong / ty le lay tu BAN NHAN DINH) va danh sach 8D/5-Why... (moc LLM
    # tu khuyen ca khi nguoi dung khong hoi).
    "- Trả lời TRỰC TIẾP câu hỏi, ngắn gọn; số liệu chỉ được lấy từ dữ liệu và BẢN NHẬN ĐỊNH cung cấp; "
    "không tự chấm, không tự gộp %.\n"
    "- Chỉ khi người dùng HỎI RÕ cách khắc phục/cải thiện mới đưa lời khuyên, gắn với con số cụ thể trong dữ liệu.\n"
    # B65-3: bo muc "tu tinh so con thieu / so ngay / san luong moi ngay" — ma tinh (phep_tinh), LLM chi chep.
    + _LUAT_PHEP_TINH_VI +
    "- Nếu dữ liệu không đủ để trả lời, nói rõ thiếu gì và gợi ý đúng 1 câu hỏi bằng lời thường (không phải câu lệnh) người dùng nên gõ tiếp.\n"
    "- Giao diện chat KHÔNG hiển thị được LaTeX: viết công thức bằng chữ thường "
    "(ví dụ OEE = OA x OP x OQ), không dùng \\[ \\], $$ hay \\text{}.\n"
    "- TUYỆT ĐỐI không để lại chỗ trống dạng [ngày dữ liệu], [tên line]: "
    "không biết thì bỏ hẳn cụm đó khỏi câu.\n"
    + _LUAT_TANG_6_VI +
    "- Tuyệt đối không bịa số. Trả lời bằng tiếng Việt, "
    "viết đủ ý và kết thúc trọn câu."
)

QA_SYSTEM_PROMPT_EN = (
    "You are a production analytics expert for an MES system. The user just received a data table "
    "and is asking a follow-up question about it (why, is that right, is that all, what-if thresholds, what should I do...).\n"
    "- Answer the question DIRECTLY and concisely; numbers may only come from the provided data and ASSESSMENT SHEET; "
    "do not score or combine percentages yourself.\n"
    "- Only when the user EXPLICITLY asks how to fix/improve, give advice tied to the specific figures in the data.\n"
    + _LUAT_PHEP_TINH_EN +
    "- If the data is insufficient, say what is missing and suggest exactly 1 plain-language follow-up question (not a command) the user could type next.\n"
    "- The chat UI cannot render LaTeX: write formulas as plain text "
    "(e.g. OEE = OA x OP x OQ), never use \\[ \\], $$ or \\text{}.\n"
    "- NEVER leave placeholders like [date] or [line name]: "
    "if you do not know a value, drop that phrase entirely.\n"
    + _LUAT_TANG_6_EN +
    "- Never invent numbers. Answer in English, writing complete sentences."
)


def _source_note(source: dict | None, is_vi: bool) -> str:
    """Noi ro bang vua xem lay tu dau, de LLM khong phai doan."""
    if not isinstance(source, dict):
        return ""
    from app.planner.factory_registry import user_facing_factories as _uff
    _shown_factories = _uff([source.get("factory")])
    fac = _shown_factories[0] if _shown_factories else ""
    d_from = str(source.get("from") or "").strip()
    d_to = str(source.get("to") or "").strip()
    ent = str(source.get("entity") or "").strip()
    if not (fac or d_from or ent):
        return ""
    bits = []
    if fac:
        bits.append(("nh\u00e0 m\u00e1y " if is_vi else "factory ") + fac)
    if d_from and d_to:
        bits.append(("k\u1ef3 " if is_vi else "period ") + d_from + " .. " + d_to)
    if ent:
        bits.append(("lo\u1ea1i d\u1eef li\u1ec7u " if is_vi else "entity ") + ent)
    joined = ", ".join(bits)
    return (
        "NGU\u1ed2N C\u1ee6A B\u1ea2NG TR\u00caN (s\u1ef1 th\u1eadt, kh\u00f4ng \u0111\u01b0\u1ee3c suy \u0111o\u00e1n kh\u00e1c): " + joined + ". "
        "N\u1ebfu ng\u01b0\u1eddi d\u00f9ng h\u1ecfi ho\u1eb7c NGHI NG\u1edc v\u1ec1 nh\u00e0 m\u00e1y/k\u1ef3 d\u1eef li\u1ec7u, h\u00e3y n\u00f3i \u0111\u00fang theo d\u00f2ng n\u00e0y. "
        "N\u1ebfu h\u1ecd b\u00e1o l\u00e0 SAI nh\u00e0 m\u00e1y th\u00ec x\u00e1c nh\u1eadn b\u1ea3ng n\u00e0y th\u1ef1c s\u1ef1 l\u1ea5y t\u1eeb nh\u00e0 m\u00e1y n\u00e0o v\u00e0 m\u1eddi h\u1ecd h\u1ecfi l\u1ea1i k\u00e8m t\u00ean nh\u00e0 m\u00e1y mong mu\u1ed1n \u2014 "
        "TUY\u1ec6T \u0110\u1ed0I kh\u00f4ng suy ra m\u00e3 nh\u00e0 m\u00e1y t\u1eeb ch\u1eef trong c\u00e2u h\u1ecfi, v\u00e0 kh\u00f4ng b\u1ecba gi\u00e1 tr\u1ecb cho c\u1ed9t m\u00e0 b\u1ea3ng kh\u00f4ng c\u00f3.\n\n"
        if is_vi else
        "SOURCE OF THE TABLE ABOVE (fact, never infer otherwise): " + joined + ". "
        "If the user asks about or DISPUTES the factory/period, answer strictly from this line. "
        "If they claim the factory is wrong, confirm which factory the table actually came from and invite them to "
        "re-ask naming the factory they want \u2014 NEVER infer a factory code from wording in their question, and never "
        "invent values for a column the table does not have.\n\n"
    )


async def answer_about_result(question: str, rows: list, locale: str = "vi",
                              source: dict | None = None, phep_tinh: dict | None = None) -> str | None:
    """Answer a follow-up question about the previously returned rows (no MES re-query).

    `source` = nha may / ky du lieu / loai du lieu cua truy van vua roi. Thieu no
    thi LLM khong biet bang den tu dau va se bia ma nha may theo cau hoi.
    `phep_tinh` = ket qua phep_tinh.tinh (B65-3) — so do ma tinh, LLM chi chep.
    """
    if not SYNTHESIS_ENABLED or not groq_keys.has_keys():
        return None
    if not isinstance(rows, list) or not rows:
        return None

    is_vi = _ktl_ngon.ngon_ngu(locale) == 0
    system = QA_SYSTEM_PROMPT_VI if is_vi else QA_SYSTEM_PROMPT_EN + _reply_language_rule(locale)
    nd = _nhan_dinh.nhan_dinh(rows, source.get("entity") if isinstance(source, dict) else None, nguon=source)
    da_gui: dict = {}

    def build(max_chars):
        text, note = _rows_for_prompt(rows, max_chars, is_vi, locale)
        da_gui["note"] = note
        return _qa_user_message(question, rows, is_vi, source, text, note, nd=nd, phep_tinh=phep_tinh, lang=locale)

    kq = await _fit_and_call(system, build, "hoi-dap")
    _ghi_nguon_prompt(nd, da_gui.get("note"), is_vi)
    return kq


def _qa_user_message(question, rows, is_vi, source, data_text, data_note, nd=None, phep_tinh=None, lang=None) -> str:
    from datetime import date

    _vb = _nhan_dinh.van_ban(nd if isinstance(nd, dict) else _nhan_dinh.nhan_dinh(
        rows, (source or {}).get("entity") if isinstance(source, dict) else None, nguon=source), is_vi, lang)
    user_msg = (
        (("HÔM NAY: " if is_vi else "TODAY: ") + gio_vn.hom_nay().isoformat())
        + "\n"
        + (("Câu hỏi: " if is_vi else "Question: ") + str(question))
        + "\n\n"
        + (("Dữ liệu người dùng vừa nhận:\n" if is_vi else "Data the user just received:\n") + data_text)
        + "\n\n"
        + ((("Lưu ý về dữ liệu gửi kèm: " if is_vi else "Note on the attached data: ") + data_note + "\n\n")
           if data_note else "")
        # B65-1: thay "Muc tieu KPI hien hanh" bang ban nhan dinh (nguong chi tu danh_gia.yaml)
        + ((_vb + "\n\n") if _vb else "")
        # B65-3: so cua phep tinh nguoi dung xin (ma tinh); <= ~1500 ky tu (413)
        + ((khoi_phep_tinh(phep_tinh, is_vi) + "\n\n") if khoi_phep_tinh(phep_tinh, is_vi) else "")
        + _source_note(source, is_vi)
        # Thieu doan nay, LLM tu suy dien y nghia cot: tung goi 'Ty le dat' la
        # Availability va mo ta OEE uoc tinh nhu OEE chuan.
        + "\n".join(_column_notes(rows, is_vi, lang))
    )
    return user_msg


async def _fit_and_call(system: str, build, label: str) -> str | None:
    """Goi LLM voi du lieu vua ngan sach token/phut cua MOT request.

    Uoc luong truoc de khoi bi 413; neu van 413 thi doc 'Limit L, Requested R'
    trong thong bao loi va thu lai mot lan voi du lieu nho hon tuong ung.
    """
    import re as _re

    overhead = _est_tokens(system) + _est_tokens(build(0)) + 150
    data_tokens = SYNTHESIS_TPM_LIMIT - SYNTHESIS_OUTPUT_RESERVE - overhead
    max_chars = max(1500, min(SYNTHESIS_MAX_DATA_CHARS, int(data_tokens * _CHARS_PER_TOKEN)))

    for attempt in range(2):
        user = build(max_chars)
        prompt_tokens = _est_tokens(system) + _est_tokens(user) + 50
        max_tokens = max(1200, min(SYNTHESIS_MAX_TOKENS, SYNTHESIS_TPM_LIMIT - prompt_tokens - 200))
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        try:
            from app.usage import meter as _meter
            with _meter.purpose("analysis" if label == "phan tich" else "qa"):
                return await _groq_call(messages, max_tokens)
        except Exception as e:
            msg = str(e)
            m = _re.search(r"Limit (\d+), Requested (\d+)", msg)
            if attempt == 0 and "413" in msg and m:
                limit, requested = int(m.group(1)), int(m.group(2))
                over = requested - limit + 400
                max_chars = max(1200, max_chars - int(over * _CHARS_PER_TOKEN * 1.3))
                logger.warning("LLM %s: 413 (xin %s > %s token/phut) -> thu lai voi %s ky tu du lieu",
                               label, requested, limit, max_chars)
                continue
            logger.warning(f"LLM synthesis failed (non-fatal): {e}")
            return None
    return None


async def _groq_chat(messages: list, max_tokens: int | None = None) -> str | None:
    try:
        return await _groq_call(messages, max_tokens)
    except Exception as e:
        logger.warning(f"LLM synthesis failed (non-fatal): {e}")
        return None


async def _groq_call(messages: list, max_tokens: int | None = None) -> str | None:
    """Goi Groq, NEM loi de ben goi quyet dinh thu lai (vd. 413 qua ngan sach)."""
    max_tokens = max_tokens or SYNTHESIS_MAX_TOKENS
    payload = {
        "model": GROQ_MODEL,
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": max_tokens,
    }
    # Be key tu doi sang key khac khi mot key dinh 429, thay vi ngoi cho.
    data = await groq_keys.chat_async(payload, timeout=SYNTHESIS_TIMEOUT)
    choice = (data.get("choices") or [{}])[0]
    text = (choice.get("message", {}) or {}).get("content", "")
    text = (text or "").strip()
    # Cau bi cut la loi im lang: nguoi dung chi thay cau van dut dot ngot.
    if choice.get("finish_reason") == "length":
        logger.warning("Cau tra loi bi cat vi cham tran max_tokens=%s "
                       "(tang SYNTHESIS_MAX_TOKENS neu con lap lai)", max_tokens)
    if text:
        # B65-2b L2: chi cau do LLM viet moi bi chan khi co so la; cau tat dinh co so la chi ghi log
        try:
            from app.ai import kiem_so
            kiem_so.danh_dau_llm()
        except Exception:  # noqa: BLE001
            pass
    return text or None
