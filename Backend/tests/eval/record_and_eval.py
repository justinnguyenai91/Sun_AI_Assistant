# -*- coding: utf-8 -*-
"""Ghi du lieu MES that + cham eval trong mot lan chay.

  python record_and_eval.py --cases cases_a.yaml
Can: tunnel toi MES dang song, Sun chay o che do eval (docker-compose.eval.yml).
"""
import argparse, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mes_recorder

ap = argparse.ArgumentParser()
ap.add_argument("--cases", default="cases_a.yaml")
ap.add_argument("--mode", choices=["record", "replay"], default="record")
ap.add_argument("--extra", nargs="*", default=[])
# Tham so khac (--base-url, --delay, --api-key...) chuyen thang cho run_eval.py
a, _rest = ap.parse_known_args()
a.extra = list(a.extra) + _rest

if a.mode == "record":
    # Tren chinh 113 (hoac SUN_MES_HOST tro toi MES) cong MES voi toi truc tiep ->
    # khong SSH vao lai chinh minh, khong can mat khau (B53a3).
    if mes_recorder.chon_upstream():
        print("MES voi toi truc tiep: " + ", ".join(u for _, u in mes_recorder.FACTORIES.values()))
    else:
        import ssh_forward  # chi may dev can paramiko (requirements-dev.txt)
        if not ssh_forward.start():
            sys.exit("khong mo duoc duong toi MES")
        time.sleep(1)
for port, (factory, upstream) in mes_recorder.FACTORIES.items():
    mes_recorder.serve(port, factory, upstream, a.mode)
    print("cong %d -> %s (%s)" % (port, factory, a.mode))
print("truoc khi chay: " + mes_recorder.stats())

rc = subprocess.call([sys.executable, "run_eval.py", "--cases", a.cases] + a.extra,
                     cwd=os.path.dirname(os.path.abspath(__file__)))
print("sau khi chay:  " + mes_recorder.stats())
sys.exit(rc)
