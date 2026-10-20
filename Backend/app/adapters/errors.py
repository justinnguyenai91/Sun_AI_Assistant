class MesAuthError(Exception):
    """MES rejected our credentials (401/601 unauthorized_invalid_token)."""

    def __init__(self, endpoint: str, detail: str = "", status=None):
        self.endpoint = endpoint
        # B62c: ma HTTP that (401/403/601) de app phan biet token het han voi khong du quyen
        self.status = status
        self.detail = detail or "unauthorized"
        super().__init__(f"{endpoint}: {self.detail}")


def la_loi_cau_hinh(e) -> bool:
    """601 thieu/sai FeatureCode = loi CAU HINH cua Sun (khong phai token, khong phai quyen nguoi dung)."""
    d = str(getattr(e, "detail", "") or "").lower()
    return "feature_code" in d or "featurecode" in d


def la_loi_token(e) -> bool:
    """Token bi MES tu choi that (het han / hong): TokenHong hoac HTTP 401/601. 403 (thieu quyen that) va status
    None thi KHONG. Loi cau hinh FeatureCode cung la 601 nhung van tinh la token o day: noi goi vua nem lai
    (app.py tach nhan bang la_loi_cau_hinh). Import lazy: mes_token import errors (tranh vong lap)."""
    from app.adapters.mes_token import TokenHong
    return isinstance(e, TokenHong) or _ma_http(getattr(e, "status", None)) in (401, 601)


def _ma_http(s):
    """B62e: status co the la so hoac chuoi ("401", " 601 ") tuy cho nem; bool / None / chuoi la -> None (giu "quyen")."""
    if isinstance(s, bool):
        return None
    if isinstance(s, int):
        return s
    try:
        return int(str(s).strip())
    except (TypeError, ValueError):
        return None


class ThieuNhaMay(Exception):
    """Ke hoach khong co ma nha may: phai HOI LAI nguoi dung (luat cung 6).

    Truoc B10g cac dich vu lui ve "FAC01" -> cau cua nguoi o nha may production bi tra bang du lieu
    MES TEST ma khong ai biet. Lop rieng de app.py bat dung loi nay, khong nham voi loi MES.
    """

    def __init__(self, noi: str = ""):
        self.noi = noi
        super().__init__(f"thieu ma nha may ({noi})" if noi else "thieu ma nha may")
