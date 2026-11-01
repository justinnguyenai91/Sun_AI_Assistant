# Ma `error` cua payload /analyze khi MES KHONG tra duoc du lieu (khong phai loi token / quyen / cau hinh). MOT cho khai:
# app.py tra bang cac hang nay, bo cham tests/eval/run_eval.py (MES_LOI) lay chinh tap nay de loai luot loi moi truong.
MES_HTTP_ERROR = "mes_http_error"          # MES tra ma HTTP loi
MES_UNREACHABLE = "mes_unreachable"        # khong ket noi duoc MES
MES_DU_LIEU_HONG = "mes_du_lieu_hong"      # B93c: MES tra 200 nhung du lieu khong doc duoc
MA_MES_KHONG_TRA_DU_LIEU = frozenset({MES_HTTP_ERROR, MES_UNREACHABLE, MES_DU_LIEU_HONG})
# BAI 56: cac ma `error` con lai cua payload /analyze / notice, cung MOT cho khai. Cau tra loi theo ma nam o
# khung_tra_loi.CAU_THEO_MA (khoa bang cac hang nay, khong bang chuoi tran).
NO_PERMISSION = "no_permission"            # MES tu choi token RIENG cua nguoi hoi (quyen)
INTERNAL_ERROR = "internal_error"
LLM_UNAVAILABLE = "llm_unavailable"
UPSTREAM_TIMEOUT = "upstream_timeout"
# Ma `error` mes_* KHONG phai loi moi truong: eval VAN cham luot do (thieu sot cua Sun / token tich hop), khong loai.
# Moi ma mes_* app.py tra phai nam o DUNG MOT trong hai tap (test_b104_tester T1.0).
MES_CHUA_CO_API = "mes_chua_co_api"        # BAI 55: Sun chua co API MES cho ke hoach nay (MES khong loi, Sun khong goi)
MES_UNAUTHORIZED = "mes_unauthorized"      # token tich hop cua Sun bi MES tu choi / loi cau hinh FeatureCode
MES_MISSING_ACCESS_TOKEN = "mes_missing_access_token"  # thieu token tich hop sau lan UNAUTHORIZED
# B111 (luat B1): luot hoi khong co token MES cua nguoi hoi -> khong goi MES, nguoi dung can dang nhap MES. Eval luon
# gui mesToken nen ma nay o eval la loi cua Sun / bo cham, khong phai loi moi truong.
MES_CAN_DANG_NHAP = "mes_login_required"
MA_MES_KHONG_PHAI_LOI_MOI_TRUONG = frozenset({MES_CHUA_CO_API, MES_UNAUTHORIZED, MES_MISSING_ACCESS_TOKEN,
                                              MES_CAN_DANG_NHAP})
# CT3: noi PHAT ma, khai cung MOT cho voi hai tap tren. Sau B111 luot hoi khong bao gio chay quyen dich vu (khoa_dich_vu)
# va khong token nguoi hoi -> MES_CAN_DANG_NHAP, nen MES_MISSING_ACCESS_TOKEN chi con phat o job dich_vu
# (mes_api_adapter._execute_api, tien trinh rieng) - payload /analyze khong bao gio mang ma nay. Tap nay chi doi noi
# phat, KHONG doi phan loai (ma van "khong phai loi moi truong"). Payload /analyze = moi ma hai tap tru tap nay
# (test_b104_tester T1.0 doi chieu hai chieu voi app.py).
MA_MES_CHI_JOB_DICH_VU = frozenset({MES_MISSING_ACCESS_TOKEN})
MA_MES_PAYLOAD_ANALYZE = (MA_MES_KHONG_TRA_DU_LIEU | MA_MES_KHONG_PHAI_LOI_MOI_TRUONG) - MA_MES_CHI_JOB_DICH_VU


class MesAuthError(Exception):
    """MES rejected our credentials (401/601 unauthorized_invalid_token)."""

    def __init__(self, endpoint: str, detail: str = "", status=None, cau_hinh=None):
        self.endpoint = endpoint
        # B62c: ma HTTP that (401/403/601) de app phan biet token het han voi khong du quyen
        self.status = status
        # B93d: detail di vao log / chat_text / tin luu -> chi ma co cau truc (statusCode MES) hoac ma HTTP. Loi dung tu
        # tra loi MES phai qua mes_gateway.loi_quyen (khong bao gio than tra loi tho).
        self.detail = detail or "unauthorized"
        # B93d: phan loai loi cau hinh FeatureCode da tinh SAN o mes_gateway.loi_quyen (tu than MES, than khong giu lai);
        # None = chua tinh -> la_loi_cau_hinh tinh tu detail nhu cu
        self.cau_hinh = cau_hinh
        super().__init__(f"{endpoint}: {self.detail}")


def la_ma_cau_hinh(s) -> bool:
    """MOT luat nhan "thieu/sai FeatureCode" tren mot chuoi ma loi MES (dung cho detail va cho than MES o gateway)."""
    d = str(s or "").lower()
    return "feature_code" in d or "featurecode" in d


def la_loi_cau_hinh(e) -> bool:
    """601 thieu/sai FeatureCode = loi CAU HINH cua Sun (khong phai token, khong phai quyen nguoi dung)."""
    c = getattr(e, "cau_hinh", None)
    if c is not None:
        return bool(c)
    return la_ma_cau_hinh(getattr(e, "detail", "") or "")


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


class MesChuaCoApi(Exception):
    """BAI 55: ke hoach khong khop template API MES nao (khong endpoint) -> KHONG goi MES. Truoc day roi ve POST
    `/report` voi nguyen plan lam body: MES khong co /report (prod 3/3 404, eval 49x 404 + 23x 599, chua bao gio 200)
    -> nguoi hoi nhan "MES loi 404" (sai: MES khong loi, Sun chua co API cho cau nay) va plan di ra ngoai.
    app.py tra cau CAU_THEO_MA["mes_chua_co_api"]; entity / metrics chi de ghi log."""

    def __init__(self, entity=None, metrics=None, mismatch=None, dimensions=None, action=None):
        self.entity = entity
        self.metrics = metrics
        # B105: the mismatch kind recorded by the layer that knows it
        # (QueryBuilder.diagnose -> execution_plan["mismatch"]), carried with the
        # error to the single answer builder; never re-derived from text or group_by.
        _kinds = mismatch if isinstance(mismatch, (list, tuple)) else []
        self.mismatch = [k for k in ("action", "metric", "dimension") if k in _kinds]
        if isinstance(dimensions, str):
            dimensions = [c.strip() for c in dimensions.split(",") if c.strip()]
        self.dimensions = [str(c) for c in (dimensions or []) if str(c).strip()]
        self.action = str(action) if action else None
        super().__init__("chua co API MES cho ke hoach nay (entity=%s)" % (entity,))

    def to_dict(self) -> dict:
        return {"entity": self.entity, "metrics": list(self.metrics) if isinstance(self.metrics, list) else self.metrics,
                "mismatch": list(self.mismatch), "dimensions": list(self.dimensions), "action": self.action}


class ThieuNhaMay(Exception):
    """Ke hoach khong co ma nha may: phai HOI LAI nguoi dung (luat cung 6).

    Truoc B10g cac dich vu lui ve "FAC01" -> cau cua nguoi o nha may production bi tra bang du lieu
    MES TEST ma khong ai biet. Lop rieng de app.py bat dung loi nay, khong nham voi loi MES.
    """

    def __init__(self, noi: str = ""):
        self.noi = noi
        super().__init__(f"thieu ma nha may ({noi})" if noi else "thieu ma nha may")
