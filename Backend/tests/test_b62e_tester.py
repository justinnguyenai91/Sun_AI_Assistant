# -*- coding: utf-8 -*-
"""B62e tester (S1t): la_loi_cau_hinh == bieu thuc inline cu; _ma_http bien; subprocess hanh vi doc lap cwd, khong de file.
0 Groq, 0 MES. Chay: python tests/test_b62e_tester.py (tu Backend)."""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from app.adapters.errors import MesAuthError, _ma_http, la_loi_cau_hinh, la_loi_token  # noqa: E402

fails = total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


class _E:
    def __init__(self, detail):
        self.detail = detail


def _cu(e):
    d = str(getattr(e, "detail", "") or "").lower()
    return "feature_code" in d or "featurecode" in d


for d in (None, "", " ", b"feature_code", "FEATURE_CODE", "FeatureCode", "feature code", "feature-code", {"a": "featureCode"},
          ["feature_code"], 0, False, True, "x" * 10 + "featurecode", "Feature_Code", "ＦＥＡＴＵＲＥ", "İ"):
    check("cau_hinh == inline cu %r" % (d,), la_loi_cau_hinh(_E(d)) == _cu(_E(d)))
check("cau_hinh doi tuong khong detail", la_loi_cau_hinh(object()) is False)

for s, mong in ((" 401 ", 401), ("401.0", None), ("4o1", None), (True, None), (False, None), (401.0, None),
                (b"401", None), ("0x191", None), ("+401", 401), ("401_0", 4010), ("٤٠١", 401), ("", None),
                (None, None), (-401, -401), ("-1", -1), (10 ** 30, 10 ** 30), ("9" * 5000, None), (float("nan"), None),
                ([401], None), (601, 601), ("601", 601)):
    try:
        r = _ma_http(s)
    except Exception as ex:  # noqa: BLE001
        r = "VAN " + type(ex).__name__
    check("_ma_http %r -> %r (duoc %r)" % (s, mong, r), r == mong)
for s in ("9" * 5000, float("inf"), object()):
    try:
        la_loi_token(MesAuthError("/x", "d", status=s))
        ok = True
    except Exception:  # noqa: BLE001
        ok = False
    check("la_loi_token khong van status la", ok)

# subprocess hanh vi: chay tu cwd khac, khong de file moi trong tests/ va cwd
tmp = tempfile.mkdtemp()
truoc = set(os.listdir(HERE))
r = subprocess.run([sys.executable, os.path.join(HERE, "_b10f_mes_auth_hanh_vi.py")], cwd=tmp, capture_output=True,
                   text=True, timeout=900)
try:
    out = json.loads(r.stdout.strip().splitlines()[-1])
except Exception:  # noqa: BLE001
    out = {}
check("subprocess cwd la tra 14 ca (duoc %d)" % len(out), len(out) == 14)
check("subprocess khong de file o cwd", os.listdir(tmp) == [])
sau = set(os.listdir(HERE)) - {"__pycache__"}
check("subprocess khong de file trong tests/", sau <= truoc)
check("ca 601 token user (khong FeatureCode) -> no_permission", (out.get("tok601_user_vi") or {}).get("error") == "no_permission")
check("ca 401 user -> token_het_han", (out.get("tok401_user_vi") or {}).get("error_code") == ["no_permission:token_het_han"])
check("ca cfg_hoa -> cau hinh", (out.get("cfg_hoa_user_vi") or {}).get("error") == "mes_unauthorized")
os.rmdir(tmp)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
