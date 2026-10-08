# -*- coding: utf-8 -*-
"""Lenh quan tri khao sat (B47) — chay tay, API khong bao gio goi.

  python -m Khaosat.quan_tri tao-schema          tao schema khaosat (IF NOT EXISTS, chay lai bao nhieu lan cung duoc).
                                                 B50: DB v1 da co du lieu -> them cot respondent.product
                                                 (ADD COLUMN IF NOT EXISTS, bai cu = 'chat_ai'); PHAI chay truoc khi
                                                 len image v2 (API doc/ghi cot nay)
  python -m Khaosat.quan_tri mo-vong <ten>       mo vong; da co vong DANG MO cung ten -> in lai link_key cu.
                                                 In link tron (vao vong mo sau cung) + link ?k= rieng cua vong
  python -m Khaosat.quan_tri ds-vong             liet ke vong (id, ten, mo luc, dong luc, so nguoi, link_key)
  python -m Khaosat.quan_tri dong-vong <id>      dong vong (link cu tra 403 ngay)

DSN lay tu KHAOSAT_DATABASE_URL (giong API). Trong container:
  docker exec sun_khaosat python -m Khaosat.quan_tri mo-vong vong-1
"""
import argparse
import sys

import psycopg2

from Khaosat import db


def tao_schema(conn):
    db.tao_schema(conn)


def vong_dang_mo_theo_ten(conn, ten):
    return db._mot(conn, "SELECT id, link_key FROM khaosat.round WHERE name = %s AND opened_at <= now() "
                         "AND (closed_at IS NULL OR closed_at > now()) ORDER BY id LIMIT 1", (ten,))


def mo_vong(conn, ten):
    """(round_id, link_key, moi). Go lai lenh (mat terminal, quen key) khong sinh vong thu hai cung ten: hai link
    cung ten vong thi bai tach doi, B48 dem thieu."""
    cu = vong_dang_mo_theo_ten(conn, ten)
    if cu:
        return cu["id"], cu["link_key"], False
    rid, key = db.mo_vong(ten, conn)
    return rid, key, True


def ds_vong(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT v.id, v.name, v.opened_at, v.closed_at, count(r.id), v.link_key FROM khaosat.round v "
                    "LEFT JOIN khaosat.respondent r ON r.round_id = v.id GROUP BY v.id ORDER BY v.id")
        return cur.fetchall()


def dong_vong(conn, rid):
    return db.dong_vong(rid, conn)


def main(argv=None, conn=None):
    p = argparse.ArgumentParser(prog="python -m Khaosat.quan_tri", description="Quan tri khao sat Sun")
    sub = p.add_subparsers(dest="lenh", required=True)
    sub.add_parser("tao-schema", help="tao schema khaosat (idempotent)")
    m = sub.add_parser("mo-vong", help="mo vong moi / in lai key vong dang mo cung ten")
    m.add_argument("ten")
    sub.add_parser("ds-vong", help="liet ke vong")
    d = sub.add_parser("dong-vong", help="dong vong theo id")
    d.add_argument("id", type=int)
    a = p.parse_args(argv)
    if a.lenh == "mo-vong":
        a.ten = a.ten.strip()
        # ten rong -> vong khong ten, ds-vong / file xuat khong phan biet duoc; chan truoc khi noi DB
        if not a.ten:
            print("LOI: ten vong rong", file=sys.stderr)
            return 2

    rieng = conn is None
    if rieng:
        try:
            conn = db.connect()
        except db.ChuaCauHinh as e:
            print("LOI: %s" % e, file=sys.stderr)
            return 2
        except psycopg2.Error as e:
            # Khong in traceback / chuoi loi psycopg2 nguyen van: co ban libpq lap lai DSN (ca mat khau) trong loi
            print("LOI: khong noi duoc DB khao sat (%s) — kiem %s va sun_postgres"
                  % (type(e).__name__, db.ENV_DSN), file=sys.stderr)
            return 1
    try:
        if a.lenh == "tao-schema":
            tao_schema(conn)
            print("schema khaosat: OK")
        elif a.lenh == "mo-vong":
            rid, key, moi = mo_vong(conn, a.ten)
            print("%s vong id=%s ten=%s" % ("Mo" if moi else "Da co (dang mo)", rid, a.ten))
            print("link_key=%s" % key)
            # B49b: link tron vao vong mo sau cung; link ?k= giu cho truong hop mo nhieu vong cung luc
            print("link: http://<may>:18082/")
            print("link rieng vong nay: http://<may>:18082/?k=%s" % key)
        elif a.lenh == "ds-vong":
            for rid, ten, mo, dong, so, key in ds_vong(conn):
                print("%s\t%s\tmo=%s\tdong=%s\tnguoi=%s\tk=%s" % (rid, ten, mo, dong or "-", so, key))
        elif a.lenh == "dong-vong":
            n = dong_vong(conn, a.id)
            print("dong vong %s: %s" % (a.id, "OK" if n else "khong co vong dang mo voi id nay"))
            return 0 if n else 1
        return 0
    except psycopg2.Error as e:
        # vd chua tao-schema -> relation khong co; loi truy van cua server khong chua DSN
        print("LOI: %s: %s" % (type(e).__name__, (e.pgerror or str(e)).strip().splitlines()[0]), file=sys.stderr)
        return 1
    finally:
        if rieng:
            conn.close()


if __name__ == "__main__":
    sys.exit(main())
