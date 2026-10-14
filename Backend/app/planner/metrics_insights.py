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
            
            diff_percent = ((second_half_avg - first_half_avg) / first_half_avg) * 100 if first_half_avg > 0 else 0
            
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
    def generate_insights(rows: List[dict], entity: str = "production", locale: str = "vi") -> Dict[str, Any]:
        """Generate comprehensive insights from data."""
        if not rows:
            return {"insights": [], "suggestions": []}
        
        is_vietnamese = locale.startswith("vi")
        insights = []
        suggestions = []
        
        # Xu huong chi co nghia khi bang co truc THOI GIAN; bang gom theo line
        # (thu tu tuy y) ma noi "dang cai thien" la bia.
        _tkey = next((k for k in ("date", "month", "week") if rows and isinstance(rows[0], dict) and k in rows[0]), None)
        trend = None
        if _tkey:
            _by_time = sorted((r for r in rows if isinstance(r, dict)), key=lambda r: str(r.get(_tkey) or ""))
            trend = InsightsGenerator.detect_trends(_by_time, "plan_attainment_percent")
        if trend:
            if trend == "improving":
                msg = "Tỷ lệ đạt kế hoạch đang cải thiện" if is_vietnamese else "Achievement rate is improving"
                insights.append({"type": "trend", "message": msg, "sentiment": "positive"})
            elif trend == "declining":
                msg = "Tỷ lệ đạt kế hoạch đang giảm" if is_vietnamese else "Achievement rate is declining"
                insights.append({"type": "trend", "message": msg, "sentiment": "negative"})
                suggestion = "Kiểm tra nguyên nhân và điều chỉnh kế hoạch" if is_vietnamese else "Investigate root cause and adjust plan"
                suggestions.append({"type": "action", "message": suggestion})
        
        # Detect anomalies
        anomalies = InsightsGenerator.detect_anomalies(rows, "plan_attainment_percent") if _tkey is None else []
        if anomalies:
            for anom in anomalies[:2]:  # Top 2 anomalies
                row = anom["row"]
                line_name = row.get("lineName") or row.get("lineCode") or row.get("lineId") or "?"
                if anom["deviation"] == "low":
                    msg = f"{line_name}: Hiệu suất thấp bất thường ({anom['value']:.1f}%)" if is_vietnamese else f"{line_name}: Unusually low performance ({anom['value']:.1f}%)"
                    insights.append({"type": "anomaly", "message": msg, "sentiment": "warning"})
                else:
                    msg = f"{line_name}: Hiệu suất cao xuất sắc ({anom['value']:.1f}%)" if is_vietnamese else f"{line_name}: Excellent performance ({anom['value']:.1f}%)"
                    insights.append({"type": "anomaly", "message": msg, "sentiment": "positive"})
        
        # Xep hang line chi khi bang co >= 2 line khac nhau va moi line mot dong
        _lines = [r.get("lineName") or r.get("lineCode") or r.get("lineId") for r in rows if isinstance(r, dict)]
        _rank_ok = len(set(_lines)) >= 2 and len(set(_lines)) == len(_lines) and None not in _lines

        # Top performers
        top_lines = InsightsGenerator.find_top_performers(rows, "plan_attainment_percent", 2) if _rank_ok else []
        if top_lines:
            line_names = [r.get("lineName") or r.get("lineCode") or r.get("lineId") for r in top_lines]
            line_names = [n for n in line_names if n]
            if line_names:
                msg = f"Top performers: {', '.join(line_names)}" if not is_vietnamese else f"Dây chuyền tốt nhất: {', '.join(line_names)}"
                insights.append({"type": "ranking", "message": msg, "sentiment": "positive"})
        
        # Bottom performers
        bottom_lines = InsightsGenerator.find_bottom_performers(rows, "plan_attainment_percent", 2) if _rank_ok else []
        if bottom_lines:
            line_names = [r.get("lineName") or r.get("lineCode") or r.get("lineId") for r in bottom_lines]
            line_names = [n for n in line_names if n]
            if line_names:
                msg = f"Cần cải thiện: {', '.join(line_names)}" if is_vietnamese else f"Need improvement: {', '.join(line_names)}"
                insights.append({"type": "ranking", "message": msg, "sentiment": "warning"})
                suggestion = f"Phân tích chi tiết {', '.join(line_names[:1])} để tìm giải pháp" if is_vietnamese else f"Analyze {', '.join(line_names[:1])} for improvement opportunities"
                suggestions.append({"type": "action", "message": suggestion})
        
        # Overall statistics
        try:
            achievement_values = [float(r.get("plan_attainment_percent")) for r in rows if r.get("plan_attainment_percent") is not None]
            if achievement_values:
                avg_achievement = statistics.mean(achievement_values)
                if avg_achievement < 80:
                    msg = f"Tỷ lệ đạt trung bình thấp ({avg_achievement:.1f}%)" if is_vietnamese else f"Low average achievement ({avg_achievement:.1f}%)"
                    insights.append({"type": "summary", "message": msg, "sentiment": "warning"})
                elif avg_achievement > 95:
                    msg = f"Tỷ lệ đạt xuất sắc ({avg_achievement:.1f}%)" if is_vietnamese else f"Excellent achievement ({avg_achievement:.1f}%)"
                    insights.append({"type": "summary", "message": msg, "sentiment": "positive"})
        except:
            pass
        
        return {
            "insights": insights,
            "suggestions": suggestions
        }


# Global instances
metrics_computer = MetricsComputer()
insights_generator = InsightsGenerator()
