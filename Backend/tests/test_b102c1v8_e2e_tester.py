# -*- coding: utf-8 -*-
"""B102c1v8-t1 (tester): dau-cuoi cau chat -> POST /analyze (qua goi_analyze trong con()) -> chat_text bao khong tim thay ma/ten.
Tai dung ha tang con() cua test_bai54_v7_chap_nhan (MES gia, LLM gia, danh muc gia FAC01: line CA01).
Chay: cd Backend && ../.venv/bin/python tests/test_b102c1v8_e2e_tester.py"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if os.environ.get("B102V8_CON") == "1":
    sys.path.insert(0, HERE)
    os.environ["BAI54V7_CAY"] = os.path.dirname(HERE)
    import test_bai54_v7_chap_nhan as m
    CAU = json.loads(os.environ["B102V8_CAU"])
    m.CAU[:] = [(n, c, "vi" if n.startswith("vi") else "en", "FAC01", True, {"gia": 1, "ts": True, "cong_cu": "san_luong"}) for n, c in CAU]
    from fastapi.testclient import TestClient
    _post = TestClient.post

    def _post2(self, *a, **k):
        r = _post(self, *a, **k)
        try:
            b = r.json()
            print("F\t" + json.dumps({"chat": b.get("chat_text"), "intent": (b.get("intent") or {}).get("source"),
                                      "needs_name": b.get("needs_name")}, ensure_ascii=False), flush=True)
        except Exception:
            pass
        return r
    TestClient.post = _post2
    m.con()
    sys.exit(0)

CASES = [
    ("en1", "production by line CA01 and line foo yesterday"),
    ("en2", "production by line CA01 and line xyz2 yesterday"),
    ("en3", "production by line CA01 and line xyz2 last week"),
    ("en4", "production by line CA01 and line xyz2"),
    ("vi1", "sản lượng line CA01 và line ab12 hôm qua"),
    ("vi2", "sản lượng line CA01 và line ab12 sản lượng hôm qua"),
    ("vi3", "sản lượng line CA01 và line foo hôm qua"),
    ("vi4", "sản lượng line CA01 và line ab12"),
    ("ko1", "라인 CA01 라인 QQ77 어제 생산량"),
    ("ko2", "라인 CA01 라인 포바 어제 생산량"),
]


def main():
    env = dict(os.environ, B102V8_CON="1", B102V8_CAU=json.dumps(CASES), PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, os.path.abspath(__file__)], env=env, capture_output=True, timeout=600)
    out = r.stdout.decode("utf-8", "replace")
    qs = [json.loads(l[2:]) for l in out.splitlines() if l.startswith("Q\t")]
    fs = [json.loads(l[2:]) for l in out.splitlines() if l.startswith("F\t")]
    for q, f in zip(qs, fs):
        print(q["nhan"], q["code"], f["intent"], f["needs_name"], repr(str(f["chat"]))[:330])
    print("XONG" if "XONG" in out else "KHONG XONG " + r.stderr.decode("utf-8", "replace")[-300:])
    return 0


if __name__ == "__main__":
    sys.exit(main())
