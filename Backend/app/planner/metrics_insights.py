"""
Auto-computed metrics and proactive insights for MES data.
"""
import logging
from typing import List, Dict, Any, Optional
import statistics

from app.planner import chi_so

logger = logging.getLogger(__name__)


class MetricsComputer:
    """Compute derived metrics from base MES data."""
    
    # B65-1: phep chia nam o planner/chi_so (mot nguon cho moi duong). Giu "or" cu: cot tong hop = 0 / trong
    # thi roi sang cot tung lenh. Cot co mat ma khong doc duoc (va khong cot nao doc duoc khac 0) -> None, KHONG
    # thanh 0 (truoc day chuoi rac nem loi -> None; doc thanh 0 se ra "dat 0 %" gia).
    @staticmethod
    def _dau(row: dict, *cots: str) -> Optional[float]:
        hong = False
        for c in cots:
            raw = row.get(c)
            v = chi_so.so(raw)
            if v:
                return v
            if v is None and raw not in (None, ""):
                hong = True
        return None if hong else 0.0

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
    def detect_trends(rows: List[dict], metric: str = "plan_attainment_percent") -> Optional[str]:
        """Detect if metric is trending up or down."""
        if not rows or len(rows) < 3:
            return None
        
        try:
            values = []
            for row in rows:
                val = row.get(metric)
                if val is not None:
                    values.append(float(val))
            
            if len(values) < 3:
                return None
            
            # Simple trend: compare first half vs second half
            mid = len(values) // 2
            first_half_avg = statistics.mean(values[:mid])
            second_half_avg = statistics.mean(values[mid:])
            
            # B65-1: chia qua chi_so; nua dau <= 0 -> khong so duoc -> coi la "stable" nhu cu
            diff_percent = chi_so.ty_le(second_half_avg - first_half_avg, first_half_avg) or 0
            
            if abs(diff_percent) < 5:
                return "stable"
            elif diff_percent > 0:
                return "improving"
            else:
                return "declining"
        except:
            return None
    
    @staticmethod
    def detect_anomalies(rows: List[dict], metric: str = "plan_attainment_percent", threshold_sigma: float = 2.0) -> List[dict]:
        """Detect outliers using standard deviation."""
        if not rows or len(rows) < 5:
            return []
        
        try:
            values_with_index = []
            for idx, row in enumerate(rows):
                val = row.get(metric)
                if val is not None:
                    values_with_index.append((idx, float(val)))
            
            if len(values_with_index) < 5:
                return []
            
            values = [v[1] for v in values_with_index]
            mean_val = statistics.mean(values)
            stdev = statistics.stdev(values) if len(values) > 1 else 0
            
            if stdev == 0:
                return []
            
            anomalies = []
            for idx, val in values_with_index:
                z_score = abs((val - mean_val) / stdev)
                if z_score > threshold_sigma:
                    anomalies.append({
                        "index": idx,
                        "row": rows[idx],
                        "value": val,
                        "z_score": round(z_score, 2),
                        "deviation": "high" if val > mean_val else "low"
                    })
            
            return anomalies
        except:
            return []
    
    @staticmethod
    def find_top_performers(rows: List[dict], metric: str = "plan_attainment_percent", top_n: int = 3) -> List[dict]:
        """Find top N rows by metric."""
        if not rows:
            return []
        
        try:
            valid_rows = []
            for row in rows:
                val = row.get(metric)
                if val is not None:
                    valid_rows.append((row, float(val)))
            
            if not valid_rows:
                return []
            
            # Sort descending
            valid_rows.sort(key=lambda x: x[1], reverse=True)
            return [r[0] for r in valid_rows[:top_n]]
        except:
            return []
    
    @staticmethod
    def find_bottom_performers(rows: List[dict], metric: str = "plan_attainment_percent", bottom_n: int = 3) -> List[dict]:
        """Find bottom N rows by metric."""
        if not rows:
            return []
        
        try:
            valid_rows = []
            for row in rows:
                val = row.get(metric)
                if val is not None:
                    valid_rows.append((row, float(val)))
            
            if not valid_rows:
                return []
            
            # Sort ascending
            valid_rows.sort(key=lambda x: x[1])
            return [r[0] for r in valid_rows[:bottom_n]]
        except:
            return []
    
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
        """Doi ban nhan dinh sang dang {"insights": [...], "suggestions": []} cu (type trend/anomaly/ranking/summary)."""
        vi = str(locale or "vi").lower().startswith("vi")
        insights: List[Dict[str, Any]] = []
        if not isinstance(nd, dict):
            return {"insights": insights, "suggestions": []}

        def f(v: Any) -> str:
            x = chi_so.so(v)
            return "?" if x is None else ("%.1f" % x)

        ten = {"plan_attainment": ("Tỷ lệ đạt kế hoạch", "Plan attainment")}
        xh = nd.get("xu_huong")
        if isinstance(xh, dict) and xh.get("chi_so") == "plan_attainment":
            en = {"tăng": "up", "giảm": "down", "đi ngang": "flat"}.get(xh["huong"], xh["huong"])
            insights.append({"type": "trend", "sentiment": "neutral", "message": (
                "Tỷ lệ đạt kế hoạch %s: %s%% → %s%%" % (xh["huong"], f(xh["dau"]), f(xh["cuoi"])) if vi else
                "Plan attainment %s: %s%% → %s%%" % (en, f(xh["dau"]), f(xh["cuoi"])))})
        for l_ in (nd.get("lech") or [])[:2]:
            insights.append({"type": "anomaly", "sentiment": "warning", "message": (
                "%s: Tỷ lệ đạt lệch bất thường (z=%s, %s%%)" % (l_["ten"], l_["z"], f(l_["gia_tri"])) if vi else
                "%s: Plan attainment deviates unusually (z=%s, %s%%)" % (l_["ten"], l_["z"], f(l_["gia_tri"])))})
        for x in nd.get("xep_hang") or []:
            if x.get("chi_so") != "plan_attainment":
                continue
            cao = ", ".join(str(n) for n, _ in x["cao_nhat"][:2])
            thap = ", ".join(str(n) for n, _ in x["thap_nhat"][:2])
            insights.append({"type": "ranking", "sentiment": "neutral",
                             "message": ("Tỷ lệ đạt cao nhất: %s" % cao) if vi else ("Highest attainment: %s" % cao)})
            insights.append({"type": "ranking", "sentiment": "neutral",
                             "message": ("Tỷ lệ đạt thấp nhất: %s" % thap) if vi else ("Lowest attainment: %s" % thap)})
        g = (nd.get("tong") or {}).get("plan_attainment")
        if isinstance(g, dict) and g.get("gop"):
            nhan = ten["plan_attainment"][0 if vi else 1]
            insights.append({"type": "summary", "sentiment": "neutral", "message": (
                "%s toàn bảng (Σthực tế ÷ Σkế hoạch): %s%%" % (nhan, f(g["gia_tri"])) if vi else
                "%s, whole table (Σactual ÷ Σplan): %s%%" % (nhan, f(g["gia_tri"])))})
        return {"insights": insights, "suggestions": []}


# Global instances
metrics_computer = MetricsComputer()
insights_generator = InsightsGenerator()
