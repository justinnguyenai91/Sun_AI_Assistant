"""
Auto-computed metrics and proactive insights for MES data.
"""
import logging
import unicodedata
from typing import List, Dict, Any, Optional

from app.planner import chi_so

logger = logging.getLogger(__name__)


def _sach_ten(v: Any) -> str:
    s = v if isinstance(v, str) else str(v)
    s = "".join(c for c in s if unicodedata.category(c) not in ("Cf", "Cs"))
    out: List[str] = []
    for c in s:
        o = ord(c)
        if c in ("\u2028", "\u2029") or o < 32 or o == 127 or o == 0x85 or c.isspace():
            out.append(" ")
        else:
            out.append(c)
    return " ".join("".join(out).split())


class MetricsComputer:
    """Compute derived metrics from base MES data."""
    
    # B65-1: phep chia nam o planner/chi_so (mot nguon cho moi duong). Giu "or" cu: cot tong hop = 0 / trong
    # thi roi sang cot tung lenh. _dau chi phan biet 2 trang thai: co so (ke ca 0 that) va thieu so.
    # Thieu so = cot vang / None / "" / khong doc duoc -> None, KHONG thanh 0 (truoc day cot vang
    # lai ra 0.0 -> "dat 0 %" / "loi 0 %" gia). MUSE-C36 (chu SP 24/10, vong 2): o rac (co gia tri
    # nhung chi_so.so = None) thang 0 that khi chua co so khac 0 nao — khong biet so that la bao
    # nhieu thi khong duoc noi 0; chi khi co 0 that VA khong cot nao rac thi 0.0.
    @staticmethod
    def _dau(row: dict, *cots: str) -> Optional[float]:
        co_0 = False
        hong = False
        for c in cots:
            raw = row.get(c)
            v = chi_so.so(raw)
            if v:
                return v
            if v == 0.0:
                co_0 = True
            elif v is None and raw not in (None, ""):
                hong = True
        return 0.0 if co_0 and not hong else None

    @staticmethod
    def compute_achievement_rate(row: dict) -> Optional[float]:
        """Ty le dat ke hoach: actual / plan x 100 (chi_so.ty_le_dat)."""
        if not isinstance(row, dict):
            return None
        return chi_so.ty_le_dat(MetricsComputer._dau(row, "totalActualQty", "actualQty"),
                                MetricsComputer._dau(row, "totalPlanQty", "planQty"))

    @staticmethod
    def compute_defect_rate(row: dict) -> Optional[float]:
        """Ty le loi: defect / actual x 100 (chi_so.ty_le_loi)."""
        if not isinstance(row, dict):
            return None
        return chi_so.ty_le_loi(MetricsComputer._dau(row, "totalDefectQty", "defectQty"),
                                MetricsComputer._dau(row, "totalActualQty", "actualQty"))

    @staticmethod
    def compute_yield_rate(row: dict) -> Optional[float]:
        """Ty le hang tot: (actual - defect) / actual x 100 (chi_so.yield_)."""
        if not isinstance(row, dict):
            return None
        return chi_so.yield_(MetricsComputer._dau(row, "totalActualQty", "actualQty"),
                             MetricsComputer._dau(row, "totalDefectQty", "defectQty"))

    # DA BO compute_efficiency va compute_oee.
    #   - "Hieu suat %" truoc day la BAN SAO y het "Ty le dat" (cung cong thuc
    #     actual/plan) -> hai ten goi cho mot con so, nguoi doc tuong hai chi so.
    #   - "OEE %" truoc day = Ty le dat x Chat luong voi Availability GIA DINH
    #     100%, tuc khong he tinh thoi gian dung may -> KHONG phai OEE.
    # OEE that (OA x OP x OQ) duoc ghep tu work-calendar + loss-time trong
    # Planner._attach_real_oee, chi khi nha may co du lieu lich lam viec.
    @staticmethod
    def enrich_rows(rows: List[dict], locale: str = "vi") -> List[dict]:
        """Them chi so tinh san. Ten cot CO DINH, gia tri SO (xem app/columns.py);
        nhan hien thi theo ngon ngu nam o response_blocks. `locale` giu lai cho
        tuong thich, khong con anh huong ten cot."""
        if not rows:
            return rows

        for row in rows:
            if not isinstance(row, dict):
                continue
            # Template da tinh san (provides: plan_attainment_percent) -> khong ghi de
            for key, fn in (("plan_attainment_percent", MetricsComputer.compute_achievement_rate),
                            ("defect_percent", MetricsComputer.compute_defect_rate),
                            ("yield_percent", MetricsComputer.compute_yield_rate)):
                if row.get(key) in (None, ""):
                    val = fn(row)
                    if val is not None:
                        row[key] = val

        return rows


class InsightsGenerator:
    """Generate proactive insights from MES data."""
    
    @staticmethod
    def generate_insights(rows: List[dict], entity: str = "production", locale: str = "vi",
                          nd: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Vo cu cho truong `insights` cua response: doc lai ban nhan dinh (ai/nhan_dinh.py), khong tu cham.

        B65-1 bo: suggestions viet cung ("Kiem tra nguyen nhan...", "Phan tich chi tiet..."), "Ty le dat trung
        binh" (TB cong %, H42 b) va nguong 80/95 chua ai duyet (H36 c). "tot nhat / can cai thien" -> "cao nhat /
        thap nhat"; "Hieu suat thap/cao" (hieu suat la OP, H40) -> "Ty le dat lech bat thuong (z=...)".
        """
        if not rows:
            return {"insights": [], "suggestions": []}
        from app.ai import nhan_dinh as _nd_mod  # tre: planner <- ai, tranh vong import luc nap module
        if not isinstance(nd, dict):
            nd = _nd_mod.nhan_dinh(rows, entity)
        return InsightsGenerator.tu_nhan_dinh(nd, locale)

    @staticmethod
    def tu_nhan_dinh(nd: Dict[str, Any], locale: str = "vi") -> Dict[str, Any]:
        """Doi ban nhan dinh sang dang {"insights": [...], "suggestions": []} cu (type trend/anomaly/ranking/summary).

        MUSE-C4: kiem kieu TUNG muc; muc hong bi bo rieng (khong vang, khong bia), cac muc khac van ra
        nhu cu. Khong chac muc co hop le khong -> bo muc do. `lech` chi xet 2 phan tu DAU danh sach:
        phan tu hong trong 2 cai do bi bo, KHONG keo phan tu thu 3 len thay.
        """
        vi = str(locale or "vi").lower().startswith("vi")
        insights: List[Dict[str, Any]] = []
        if not isinstance(nd, dict):
            return {"insights": insights, "suggestions": []}
        hong: Dict[str, int] = {}

        def dem(ten_muc: str) -> None:
            hong[ten_muc] = hong.get(ten_muc, 0) + 1

        def f(v: Any) -> str:
            x = chi_so.so(v)
            return "?" if x is None else ("%.1f" % x)

        ten = {"plan_attainment": ("Tỷ lệ đạt kế hoạch", "Plan attainment")}
        xh = nd.get("xu_huong")
        if isinstance(xh, dict):
            if xh.get("chi_so") == "plan_attainment":
                huong = xh.get("huong")
                if (not isinstance(huong, str) or "dau" not in xh or "cuoi" not in xh):
                    dem("xu_huong")
                else:
                    en = {"tăng": "up", "giảm": "down", "đi ngang": "flat"}.get(huong, huong)
                    insights.append({"type": "trend", "sentiment": "neutral", "message": (
                            "Tỷ lệ đạt kế hoạch %s: %s%% → %s%%" % (huong, f(xh["dau"]), f(xh["cuoi"])) if vi else
                            "Plan attainment %s: %s%% → %s%%" % (en, f(xh["dau"]), f(xh["cuoi"])))})
        elif xh is not None:
            dem("xu_huong")
        lech = nd.get("lech")
        if isinstance(lech, list):
            for l_ in lech[:2]:
                if (not isinstance(l_, dict) or "ten" not in l_ or "z" not in l_ or "gia_tri" not in l_
                        or l_.get("ten") is None):
                    dem("lech")
                    continue
                ten_sach = _sach_ten(l_["ten"])
                insights.append({"type": "anomaly", "sentiment": "warning", "message": (
                    "%s: Tỷ lệ đạt lệch bất thường (z=%s, %s%%)" % (ten_sach, l_["z"], f(l_["gia_tri"])) if vi else
                    "%s: Plan attainment deviates unusually (z=%s, %s%%)" % (ten_sach, l_["z"], f(l_["gia_tri"])))})
        elif lech is not None:
            dem("lech")
        xh_list = nd.get("xep_hang")
        if isinstance(xh_list, list):
            for x in xh_list:
                if not isinstance(x, dict):
                    dem("xep_hang")
                    continue
                if x.get("chi_so") != "plan_attainment":
                    continue
                cao_ds, thap_ds = x.get("cao_nhat"), x.get("thap_nhat")
                if (not isinstance(cao_ds, (list, tuple)) or not isinstance(thap_ds, (list, tuple))
                        or not all(isinstance(c, (list, tuple)) and len(c) == 2 for c in cao_ds[:2])
                        or not all(isinstance(c, (list, tuple)) and len(c) == 2 for c in thap_ds[:2])
                        or any(c[0] is None for c in list(cao_ds[:2]) + list(thap_ds[:2]))):
                    dem("xep_hang")
                    continue
                cao = ", ".join(_sach_ten(n) for n, _ in cao_ds[:2])
                thap = ", ".join(_sach_ten(n) for n, _ in thap_ds[:2])
                insights.append({"type": "ranking", "sentiment": "neutral",
                                 "message": ("Tỷ lệ đạt cao nhất: %s" % cao) if vi else ("Highest attainment: %s" % cao)})
                insights.append({"type": "ranking", "sentiment": "neutral",
                                 "message": ("Tỷ lệ đạt thấp nhất: %s" % thap) if vi else ("Lowest attainment: %s" % thap)})
        elif xh_list is not None:
            dem("xep_hang")
        tong = nd.get("tong")
        if isinstance(tong, dict):
            g = tong.get("plan_attainment")
            if isinstance(g, dict):
                if g.get("gop"):
                    if "gia_tri" in g:
                        nhan = ten["plan_attainment"][0 if vi else 1]
                        insights.append({"type": "summary", "sentiment": "neutral", "message": (
                            "%s toàn bảng (Σthực tế ÷ Σkế hoạch): %s%%" % (nhan, f(g["gia_tri"])) if vi else
                            "%s, whole table (Σactual ÷ Σplan): %s%%" % (nhan, f(g["gia_tri"])))})
                    else:
                        dem("tong")
            elif g is not None:
                dem("tong")
        elif tong is not None:
            dem("tong")
        if hong:
            thu_tu = ("xu_huong", "lech", "xep_hang", "tong")
            ten_muc = [k if hong[k] <= 1 else "%s×%d" % (k, hong[k])
                       for k in thu_tu if k in hong]
            logger.debug("tu_nhan_dinh: bo %d muc hong: %s"
                         % (sum(hong.values()), ", ".join(ten_muc)))
        return {"insights": insights, "suggestions": []}


# Global instances
metrics_computer = MetricsComputer()
insights_generator = InsightsGenerator()
