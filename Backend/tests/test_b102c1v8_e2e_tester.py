# -*- coding: utf-8 -*-
"""B102c1v8-t1 (tester), B102c1-dong (co assert): dau-cuoi cau chat -> POST /analyze (qua goi_analyze trong con()) -> chat_text bao khong tim thay ma/ten.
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
    # bai54's fake cong_cu ticket (_ticket_cn) is a SCAN-COUNT ticket for bai54's own case:
    # chi_so [so_luot_quet] + a "Thang 8/2026" frame not copied from the question. B102 questions are
    # PRODUCTION questions: the real ticket carries chi_so actual_production_qty, chia_theo line and a
    # time frame copied verbatim from the question (_ticket rule: time words copied verbatim, never
    # invented). Keeping so_luot_quet routes the plan to dem_serial (tools.yaml: so_luot_quet is a
    # dem_serial metric) and dem_serial's time-window gate runs BEFORE the name lookup, swallowing the
    # unknown-name report. Wrap install to fix those three fields on bai54's ticket; all else unchanged.
    sys.path.insert(0, os.path.dirname(HERE))
    import _fake_selector as _fs
    import _ticket as _tk

    def _khung_tu_cau(q):
        for _w in ("hôm qua", "yesterday", "어제"):
            if _w in q:
                return _tk.yesterday(_w)
        for _w in ("last week", "지난주"):
            if _w in q:
                return _tk.calendar_period(_w, "tuan", "truoc")
        if "tháng 8" in q:
            return _tk.named_day("tháng 8", month="tháng 8")
        return _tk.time_frame()

    _install_goc = _fs.install

    def _install_sua_phieu(reply_for, has_keys=True):
        def _wrap(q):
            _t = reply_for(q)
            if _t is None:
                return None
            _t = dict(_t)
            _t["chi_so"] = ["actual_production_qty"]
            _t["chia_theo"] = ["line"]
            _t["thoi_gian"] = _khung_tu_cau(q)
            return _t
        return _install_goc(_wrap, has_keys)

    _fs.install = _install_sua_phieu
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
    ("en5", "production by line CA01 and line ab12 yesterday"),
    ("en6", "production by line CA01 and line ab12 yesterday output"),
    ("en7", "production by line CA01 and line zulu last week"),
    ("ko3", "라인 CA01 라인 가나다 지난주 생산량"),
    ("ko4", "라인 CA01 라인 QQ77 생산량"),
    ("vi5", "sản lượng line CA01 và line zulu từ tháng 8"),
    ("en8", "production by line CA01 and line ab1 yesterday"),
    ("en9", "production by line CA01 and line abc12 yesterday"),
    ("en10", "production by line CA01 and line q7 last week"),
    ("vi6", "sản lượng line CA01 và line xyz2 hôm qua"),
    ("vi7", "sản lượng line CA01 và line ab1"),
    ("vi8", "sản lượng line CA01 và line abc12 hôm qua"),
    ("ko5", "라인 CA01 라인 xyz2 어제 생산량"),
    ("ko6", "라인 CA01 라인 ab1 생산량"),
    ("ko7", "라인 CA01 라인 abc12 지난주 생산량"),
]

# B102c1-dong: ky vong (chuoi bat buoc co / bat buoc khong co trong chat_text). Ma dang-ma (ab12, QQ77) do
# thuc_the bao nhat quan moi ngon ngu; ten la (foo, zulu, ...) do ten_goi_map bao, `ten` khong dinh moc thoi gian.
# Moi ma duoc DUNG MOT tang bao: dang ma theo thuc_the (>=2 chu + >=2 so: ab12, abc12) do thuc_the;
# xyz2, ab1, q7 khong phai dang ma theo thuc_the -> la ung vien ten -> ten_goi_map bao. Dem so lan xuat hien.
EXPECT = {
    "en1": (["“foo”"], ["foo yesterday"]),
    "en2": (["“xyz2”"], ["xyz2 yesterday"]),
    "en3": (["“xyz2”"], ["xyz2 last"]),
    "en8": (["“ab1”"], ["ab1 yesterday"]),
    "en9": (["“abc12”"], ["abc12 yesterday"]),
    "en10": (["“q7”"], ["q7 last"]),
    "vi6": (["“xyz2”"], ["xyz2 hôm"]),
    "vi7": (["“ab1”"], []),
    "vi8": (["“abc12”"], ["abc12 hôm"]),
    "ko5": (["“xyz2”"], ["어제”"]),
    "ko6": (["“ab1”"], ["생산량”"]),
    "ko7": (["“abc12”"], ["지난주”"]),
    "en5": (["“ab12”"], ["ab12 yesterday"]),
    "en6": (["“ab12”"], ["ab12 yesterday"]),
    "en7": (["“zulu”"], ["zulu last", "last week”"]),
    "vi1": (["“ab12”"], ["hôm qua”"]),
    "vi2": (["“ab12”"], ["hôm qua”"]),
    "vi3": (["“foo”"], ["hôm qua”", "foo hôm"]),
    "vi4": (["“ab12”"], []),
    "vi5": (["“zulu”"], ["từ tháng", "zulu từ"]),
    "ko1": (["“QQ77”"], ["어제”", "qq77 어제"]),
    "ko2": (["“포바”"], ["어제”", "생산량”", "ca01 라인"]),
    "ko3": (["“가나다”"], ["지난주”", "생산량”", "ca01 라인"]),
    "ko4": (["“QQ77”"], ["생산량”"]),
}


def main():
    env = dict(os.environ, B102V8_CON="1", B102V8_CAU=json.dumps(CASES), PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, os.path.abspath(__file__)], env=env, capture_output=True, timeout=600)
    out = r.stdout.decode("utf-8", "replace")
    qs = [json.loads(l[2:]) for l in out.splitlines() if l.startswith("Q\t")]
    fs = [json.loads(l[2:]) for l in out.splitlines() if l.startswith("F\t")]
    loi = 0
    if "XONG" not in out or len(qs) != len(CASES) or len(fs) != len(CASES):
        print("KHONG XONG", len(qs), len(fs), r.stderr.decode("utf-8", "replace")[-300:])
        return 1
    for q, f in zip(qs, fs):
        chat = str(f["chat"])
        co, khong = EXPECT.get(q["nhan"], ([], []))
        sai = [x for x in co if x not in chat] + [x for x in khong if x in chat]
        # mot tang: moi ten (trong “...”) chi duoc bao dung mot lan, khong hai tang bao trung
        sai += [x for x in co if chat.count(x) > 1]
        if q["code"] != 200 or sai:
            loi += 1
            print("  SAI:", q["nhan"], q["code"], sai, repr(chat)[:250])
    print("E2E B102C1-DONG DAT %d LOI %d" % (len(qs) - loi, loi))
    print("DAT — 0 loi" if not loi else "HONG — %d loi" % loi)
    return 1 if loi else 0


if __name__ == "__main__":
    sys.exit(main())
