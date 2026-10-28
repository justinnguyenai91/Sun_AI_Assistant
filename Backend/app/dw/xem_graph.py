# -*- coding: utf-8 -*-
"""B43 — trang xem graph: MOT file HTML tu chua (khong tham chieu ngoai) sinh tu core.kg_node / core.kg_edge cua
sun_core, CHI DOC.

  python -m app.dw.xem_graph [--ra <file>] [--log-dir <job_dem>] [--buoc-toi-da 4]

Ba phan:
  (a) so do loai nut / canh tung nha may: so nut theo loai, so canh theo rel x src_type -> dst_type;
  (b) tim thuc the theo nha may + ma / ten / id, lan 1..buoc_toi_da buoc HAI chieu trong CUNG nha may (id hai nha may
      trung nhau -> moi nha may mot do thi rieng). Nut loai hoi_sau.STOP_TYPES_MAC_DINH (to chuc / line / vat tu) la
      trung tam: hien ra nhung khong lan tiep — lan qua line hay vat tu la ca nha may. Nut dau luon lan;
  (c) chat luong graph B42: kg_quality cua lan chay moi nhat trong <log-dir>/*.jsonl, khong co -> "khong co so do".

Du lieu ca nhan: chi doc cot kg_node (factory, node_type, node_id, code, name) va kg_edge (factory, src_type, src_id,
rel, dst_type, dst_id, n_rows, first_date, last_date). Ten (name) chi xuat cho loai trong LOAI_CO_TEN (loai DA BIET
khong phai nguoi); loai la (sau nay them nhan vien / nguoi truc...) mac dinh coi la nguoi -> chi ma / id. Loc ngay
trong SQL de ten khong roi khoi DB, va loc lai o Python (du lieu gia trong test khong qua SQL).

Du lieu nhung trong <script type="application/json">, moi '<', '>', '&', '/' thoat thanh \\uXXXX / \\/ -> ten co
</script>, <!-- khong dong duoc the. JS chi dung textContent / createElement, khong innerHTML / eval.
"""
import argparse
import html
import json
import logging
import os
import sys
import tempfile
import time
import unicodedata

from app.dw import build_core as bc
from app.dw import hoi_sau
from app.dw import job_dem as jd

from app.planner.factory_registry import live_factories  # MUSE-BAI57: nguon duy nhat

log = logging.getLogger("xem_graph")

# MUSE-BAI57: doc tu factory_registry; noi dung ham dung live_factories() luc chay.
NHA_MAY = live_factories()
# Loai nut co ten KHONG phai nguoi (doi chieu KG_NODE_SOURCE 09/10): partner la ten cong ty / cua hang (i_national_name),
# po khong co ten. Them loai moi vao kho ma khong them vao day -> ten bi an, khong lo.
LOAI_CO_TEN = ("factory", "plant", "team", "group", "part", "line", "process", "work_station", "equipment",
               "material", "partner", "po", "symptom", "loss_cause",
               # MHM-P2b1 (dev lead P8: them TAY, khong sinh): ten kho / khu / o / hinh thuc lam viec, khong phai nguoi.
               # shift_info khong co cot ten (NULL) -> khong can (detail_time khong vao KG, chu SP chot Q3=b 24/10).
               "stock", "zone", "bin", "work_form")
BUOC_MAC_DINH = 4
BUOC_TRAN = 4  # dac ta: lan 1-4 buoc; hub da chan nhung 5 buoc qua po/partner van phu gan ca nha may
DEFAULT_RA = os.path.join(jd.REPO, "_data", "bao_cao", "xem-graph.html")
# Doc tren phien rieng cua bc._psql (dau cau da co statement_timeout cua --check). default_transaction_read_only
# KHONG ap cho transaction ngam dang chay cua chinh chuoi -c -> them transaction_read_only cho cau nay.
READ_ONLY = "SET default_transaction_read_only = on; SET transaction_read_only = on; "


class XemGraphError(Exception):
    pass


# ----------------------------------------------------------------------------- SQL (thuan)
def sql_nut(view: str = bc.SUN_CORE_VIEW) -> str:
    ten = ", ".join("'%s'" % t for t in LOAI_CO_TEN)
    return ("SELECT coalesce(json_agg(json_build_array(factory, node_type, node_id, code, "
            "CASE WHEN node_type IN (%s) THEN name END) ORDER BY factory, node_type, node_id, code), '[]') "
            "FROM %s.%s" % (ten, view, bc.KG_NODE_TABLE))


def sql_canh(view: str = bc.SUN_CORE_VIEW) -> str:
    # Canh muc ngay la mot dong moi ngay / ca -> khu trung (factory, src, rel, dst) TRONG Postgres: file nho, do thi
    # trong trinh duyet chi can biet "co noi".
    return ("SELECT coalesce(json_agg(json_build_array(factory, src_type, src_id, rel, dst_type, dst_id, n, f, l) "
            "ORDER BY factory, src_type, src_id, rel, dst_type, dst_id), '[]') FROM (SELECT factory, src_type, src_id, "
            "rel, dst_type, dst_id, sum(n_rows) AS n, min(first_date) AS f, max(last_date) AS l FROM %s.%s "
            "GROUP BY factory, src_type, src_id, rel, dst_type, dst_id) x" % (view, bc.KG_EDGE_TABLE))


def _doc_json(rows) -> list:
    # json_agg chen xuong dong giua phan tu; xuong dong TRONG chuoi da la \n -> noi lai bang "\n" la dung nguyen van
    txt = "\n".join(rows).strip()
    if not txt:
        return []
    v = json.loads(txt)
    if not isinstance(v, list):
        raise XemGraphError("ket qua SQL khong phai mang JSON")
    return v


def doc_db(run=None) -> tuple:
    """(nut, canh) tho tu sun_core. `run(sql) -> list dong` (mac dinh bc._psql tren sun_core, chi doc)."""
    run = run or (lambda s: bc._psql(READ_ONLY + s, bc.SUN_CORE_DB))
    try:
        return _doc_json(run(sql_nut())), _doc_json(run(sql_canh()))
    except (bc.CoreError, ValueError) as e:
        raise XemGraphError("doc graph that bai: %s" % str(e)[-300:])


# ----------------------------------------------------------------------------- du lieu nhung (thuan)
def dung_du_lieu(nut_tho, canh_tho) -> dict:
    """Gom hang tho thanh {loai, rel, nm: {nha may: {n: [[loai_i, id, ma, ten]], e: [[nut_i, rel_i, nut_i, n, dau,
    cuoi]]}}}. Nut chi co trong canh (mo coi phia kg_node) them vao voi ma / ten rong. Nha may la -> loi."""
    loai, rel, idx_loai, idx_rel = [], [], {}, {}

    def li(t):
        if t not in idx_loai:
            idx_loai[t] = len(loai)
            loai.append(t)
        return idx_loai[t]

    def ri(r):
        if r not in idx_rel:
            idx_rel[r] = len(rel)
            rel.append(r)
        return idx_rel[r]

    nm, khoa = {}, {}

    def fac(f):
        if f not in live_factories():
            raise XemGraphError("nha may la trong graph: %r" % (f,))
        if f not in nm:
            nm[f] = {"n": [], "e": []}
            khoa[f] = {}
        return nm[f]

    def nut(f, t, i, code=None, name=None):
        k = (t, i)
        if k not in khoa[f]:
            khoa[f][k] = len(nm[f]["n"])
            nm[f]["n"].append([li(t), i, code, name if t in LOAI_CO_TEN else None])
        return khoa[f][k]

    for r in nut_tho:
        if not isinstance(r, (list, tuple)) or len(r) < 5 or r[1] is None or r[2] is None:
            continue
        fac(r[0])
        nut(r[0], r[1], r[2], r[3], r[4])  # nut trung (loai, id): giu ban dau theo ORDER BY, giong min(code) cua B42
    gop = {}
    for r in canh_tho:
        if not isinstance(r, (list, tuple)) or len(r) < 9 or None in (r[1], r[2], r[3], r[4], r[5]):
            continue
        d = fac(r[0])
        k = (r[0], r[1], r[2], r[3], r[4], r[5])
        if k in gop:  # SQL da khu trung; du lieu gia / view doi thi van gop dung
            e = gop[k]
            e[3] = (e[3] or 0) + (r[6] or 0)
            dau = [x for x in (e[4], r[7]) if x is not None]
            cuoi = [x for x in (e[5], r[8]) if x is not None]
            e[4] = min(dau) if dau else None
            e[5] = max(cuoi) if cuoi else None
            continue
        e = [nut(r[0], r[1], r[2]), ri(r[3]), nut(r[0], r[4], r[5]), r[6], r[7], r[8]]
        gop[k] = e
        d["e"].append(e)
    return {"loai": loai, "rel": rel, "nm": nm}


def lan(nodes, edges, start, n, stop) -> dict:
    """Ban tham chieu cua thuat toan JS: BFS hai chieu tu nut `start` toi `n` buoc. {nut: buoc}. Nut co loai trong
    `stop` duoc ghi nhan nhung khong lan tiep, tru nut dau. nodes[i][0] la loai (cung kieu voi phan tu cua stop),
    edges[j] = [nut_i, rel, nut_i, ...]."""
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= BUOC_TRAN:
        raise ValueError("so buoc phai la so nguyen 1..%d" % BUOC_TRAN)
    if isinstance(start, bool) or not isinstance(start, int) or not 0 <= start < len(nodes):
        raise ValueError("nut dau khong co")
    ke = [[] for _ in nodes]
    for e in edges:
        ke[e[0]].append(e[2])
        ke[e[2]].append(e[0])
    dist = {start: 0}
    hang = [start]
    for b in range(1, n + 1):
        moi = []
        for u in hang:
            if u != start and nodes[u][0] in stop:
                continue
            for v in ke[u]:
                if v not in dist:
                    dist[v] = b
                    moi.append(v)
        hang = moi
    return dist


def ma_hoa_json(du_lieu) -> str:
    # ensure_ascii: surrogate le / NUL / emoji thanh \uXXXX (file luon UTF-8 hop le). Thoat < > & / -> khong chuoi
    # nao dong duoc </script>, mo <!--, hay de lai "http://" trong file
    s = json.dumps(du_lieu, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    return (s.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e").replace("/", "\\/"))


# ----------------------------------------------------------------------------- chat luong B42
def doc_chat_luong(log_dir: str):
    """(run, kg_quality) cua ban ghi moi nhat theo run trong <log_dir>/*.jsonl co so do dung dang; None neu khong."""
    best = None
    try:
        names = sorted(x for x in os.listdir(log_dir) if x.endswith(".jsonl"))
    except OSError:
        return None
    for name in names:
        try:
            recs = jd._read_jsonl(os.path.join(log_dir, name))
        except OSError:
            continue
        for r in recs:
            q = r.get("kg_quality")
            if not jd._kg_shape_ok(q):
                continue
            rid = str(r.get("run") or "")
            if best is None or rid >= best[0]:
                best = (rid, q)
    return best


# ----------------------------------------------------------------------------- HTML (thuan)
def esc(x) -> str:
    s = "" if x is None else str(x)
    # Ky tu dieu khien (NUL...) khong hop le trong HTML; "/" thanh &#47; de file khong co "http://" tu du lieu
    s = "".join(c if c in "\t\n" or unicodedata.category(c) not in ("Cc", "Cs") else "\ufffd" for c in s)
    return html.escape(s, quote=True).replace("/", "&#47;")


def _bang(tieu_de, cot, dong) -> str:
    out = ["<table><caption>%s</caption><thead><tr>" % esc(tieu_de)]
    out += ["<th>%s</th>" % esc(c) for c in cot]
    out.append("</tr></thead><tbody>")
    for d in dong:
        out.append("<tr>" + "".join("<td>%s</td>" % esc(v) for v in d) + "</tr>")
    out.append("</tbody></table>")
    return "".join(out)


def _so(v) -> str:
    return "" if v is None else ("{:,}".format(v).replace(",", ".") if isinstance(v, int) else str(v))


def _pct(v) -> str:
    return "—" if v is None else "%.1f%%" % v


def html_so_do(du_lieu) -> str:
    if not du_lieu["nm"]:
        return "<p>Graph rỗng: kg_node / kg_edge không có dòng nào.</p>"
    loai, rel = du_lieu["loai"], du_lieu["rel"]
    out = []
    for f in live_factories():
        d = du_lieu["nm"].get(f)
        if d is None:
            out.append("<h3>%s</h3><p>Không có nút nào.</p>" % esc(f))
            continue
        dem = {}
        for x in d["n"]:
            dem[loai[x[0]]] = dem.get(loai[x[0]], 0) + 1
        nhom = {}
        for e in d["e"]:
            k = (rel[e[1]], loai[d["n"][e[0]][0]], loai[d["n"][e[2]][0]])
            c = nhom.setdefault(k, [0, 0])
            c[0] += 1
            c[1] += e[3] or 0
        out.append("<h3>%s — %s nút, %s cạnh</h3>" % (esc(f), _so(len(d["n"])), _so(len(d["e"]))))
        out.append(_bang("Số nút theo loại", ("loại", "số nút"), [(t, _so(c)) for t, c in sorted(dem.items())]))
        out.append(_bang("Số cạnh theo quan hệ", ("rel", "src_type → dst_type", "số cạnh (khử trùng)", "tổng n_rows"),
                         [(k[0], "%s → %s" % (k[1], k[2]), _so(c[0]), _so(c[1])) for k, c in sorted(nhom.items())]))
    return "".join(out)


def html_chat_luong(cl) -> str:
    if cl is None:
        return "<p>Không có số đo (chưa có kg_quality hợp lệ trong log job đêm).</p>"
    run, q = cl
    out = ["<p>Lần chạy: %s</p>" % esc(run or "(không rõ)")]
    tot = jd._kg_tot(q)
    out.append(_bang("Tổng theo nhà máy", ("nhà máy", "nút", "cạnh (dòng)", "% nút mồ côi", "% cạnh có ngày",
                                          "% vật tư trong bom_con"),
                     [(f, _so(t[0]), _so(t[1]), _pct(t[2]), _pct(t[3]), _pct(t[4])) for f, t in sorted(tot.items())]))
    mc = q.get("mo_coi") or {}
    out.append(_bang("Nút theo loại", ("nhà máy", "loại", "số nút", "mồ côi"),
                     [(f, t, _so(v), _so((mc.get(f, {}).get(t) or [None, None])[1]))
                      for f, per in sorted((q.get("nut") or {}).items()) for t, v in sorted(per.items())]))
    out.append(_bang("Cạnh theo quan hệ", ("nhà máy", "rel", "số dòng", "có ngày"),
                     [(f, r, _so(v[0]), _so(v[1])) for f, per in sorted((q.get("canh") or {}).items())
                      for r, v in sorted(per.items())]))
    out.append(_bang("Nút trung tâm (nhiều dòng cạnh nhất)", ("nhà máy", "loại", "id", "bậc", "mã"),
                     [list(r[:5]) + [""] * (5 - len(r[:5])) for r in (q.get("trung_tam") or [])]))
    return "".join(out)


CSS = """
body{font-family:system-ui,sans-serif;margin:1em;color:#222}
table{border-collapse:collapse;margin:.5em 0 1em}
caption{text-align:left;font-weight:bold;padding:.2em 0}
td,th{border:1px solid #bbb;padding:2px 6px;font-size:13px;white-space:pre-wrap;vertical-align:top}
th{background:#eee}
.loi{color:#b00}
.hub{background:#fff3cd}
button.chon{font-size:12px}
"""

# JS thuan: Set + hang doi, chi textContent / createElement. Cung thuat toan voi lan() (test doi chieu bang Python).
JS = r"""
'use strict';
(function () {
  var D = JSON.parse(document.getElementById('du-lieu').textContent);
  var STOP = new Set(D.stop);
  var KE = {};
  function $(id) { return document.getElementById(id); }
  function el(tag, text) { var x = document.createElement(tag); if (text !== undefined) x.textContent = text; return x; }
  function xoa(x) { while (x.firstChild) x.removeChild(x.firstChild); }
  function bao(msg) { var b = $('bao'); b.textContent = msg; }
  function ke(f) {
    if (KE[f]) return KE[f];
    var d = D.nm[f], k = [], i;
    for (i = 0; i < d.n.length; i++) k.push([]);
    for (i = 0; i < d.e.length; i++) {
      var e = d.e[i];
      k[e[0]].push([e[2], e[1], 1]);
      k[e[2]].push([e[0], e[1], -1]);
    }
    KE[f] = k;
    return k;
  }
  function soBuoc() {
    var s = String($('buoc').value).trim();
    if (!/^[0-9]+$/.test(s)) return null;
    var n = Number(s);
    if (!Number.isInteger(n) || n < 1 || n > D.buoc_toi_da) return null;
    return n;
  }
  function dongNut(tr, d, i) {
    var x = d.n[i];
    tr.appendChild(el('td', D.loai[x[0]]));
    tr.appendChild(el('td', String(x[1])));
    tr.appendChild(el('td', x[2] === null ? '' : String(x[2])));
    tr.appendChild(el('td', x[3] === null ? '' : String(x[3])));
  }
  function lan(f, start, n) {
    var d = D.nm[f], k = ke(f);
    var dist = new Map(), cha = new Map();
    dist.set(start, 0);
    var hang = [start];
    for (var b = 1; b <= n; b++) {
      var moi = [];
      for (var j = 0; j < hang.length; j++) {
        var u = hang[j];
        if (u !== start && STOP.has(D.loai[d.n[u][0]])) continue;
        var ds = k[u];
        for (var t = 0; t < ds.length; t++) {
          var v = ds[t][0];
          if (!dist.has(v)) { dist.set(v, b); cha.set(v, [u, ds[t][1], ds[t][2]]); moi.push(v); }
        }
      }
      hang = moi;
    }
    return [dist, cha];
  }
  function chay(f, start) {
    var n = soBuoc();
    var out = $('ket-qua');
    xoa(out);
    if (n === null) { bao('Số bước phải là số nguyên 1–' + D.buoc_toi_da + '.'); return; }
    var d = D.nm[f];
    if (!d || start < 0 || start >= d.n.length) { bao('Không có nút này.'); return; }
    var r = lan(f, start, n), dist = r[0], cha = r[1];
    var ds = Array.from(dist.keys()).sort(function (a, b) { return dist.get(a) - dist.get(b) || a - b; });
    bao('Lan ' + n + ' bước từ ' + D.loai[d.n[start][0]] + ' ' + d.n[start][1] + ': ' + ds.length + ' nút' +
        (ds.length > D.hien_toi_da ? ' (hiện ' + D.hien_toi_da + ' nút đầu)' : '') + '.');
    var tb = el('table'), h = el('tr');
    ['bước', 'loại', 'id', 'mã', 'tên', 'tới từ', 'rel', 'chiều'].forEach(function (c) { h.appendChild(el('th', c)); });
    tb.appendChild(h);
    ds.slice(0, D.hien_toi_da).forEach(function (i) {
      var tr = el('tr');
      if (i !== start && STOP.has(D.loai[d.n[i][0]])) tr.className = 'hub';
      tr.appendChild(el('td', String(dist.get(i))));
      dongNut(tr, d, i);
      var c = cha.get(i);
      if (c) {
        var p = d.n[c[0]];
        tr.appendChild(el('td', D.loai[p[0]] + ' ' + p[1]));
        tr.appendChild(el('td', D.rel[c[1]]));
        tr.appendChild(el('td', c[2] > 0 ? 'ra' : 'vào'));
      } else { tr.appendChild(el('td', '')); tr.appendChild(el('td', '')); tr.appendChild(el('td', '')); }
      tb.appendChild(tr);
    });
    out.appendChild(tb);
  }
  function tim() {
    var f = $('nha-may').value, q = String($('tu-khoa').value).trim().toLowerCase();
    var out = $('ds-tim');
    xoa(out); xoa($('ket-qua'));
    var d = D.nm[f];
    if (!d) { bao('Nhà máy ' + f + ' không có trong graph.'); return; }
    if (!q) { bao('Nhập mã, tên hoặc id.'); return; }
    var hit = [];
    for (var i = 0; i < d.n.length; i++) {
      var x = d.n[i];
      if (String(x[1]) === q || (x[2] !== null && String(x[2]).toLowerCase().indexOf(q) >= 0) ||
          (x[3] !== null && String(x[3]).toLowerCase().indexOf(q) >= 0)) hit.push(i);
    }
    bao(hit.length + ' nút khớp' + (hit.length > D.tim_toi_da ? ' (hiện ' + D.tim_toi_da + ')' : '') + '.');
    if (!hit.length) return;
    var tb = el('table'), h = el('tr');
    ['', 'loại', 'id', 'mã', 'tên'].forEach(function (c) { h.appendChild(el('th', c)); });
    tb.appendChild(h);
    hit.slice(0, D.tim_toi_da).forEach(function (i) {
      var tr = el('tr'), td = el('td'), b = el('button', 'lan');
      b.className = 'chon';
      b.addEventListener('click', function () { chay(f, i); });
      td.appendChild(b);
      tr.appendChild(td);
      dongNut(tr, d, i);
      tb.appendChild(tr);
    });
    out.appendChild(tb);
  }
  var sel = $('nha-may');
  Object.keys(D.nm).sort().forEach(function (f) { var o = el('option', f); o.value = f; sel.appendChild(o); });
  if (!sel.options.length) bao('Graph rỗng.');
  $('buoc').max = String(D.buoc_toi_da);
  $('nut-tim').addEventListener('click', tim);
  $('tu-khoa').addEventListener('keydown', function (ev) { if (ev.key === 'Enter') tim(); });
})();
"""

TIM_TOI_DA = 100
HIEN_TOI_DA = 3000


def dung_html(du_lieu, chat_luong, buoc_toi_da=BUOC_MAC_DINH, sinh_luc="") -> str:
    if isinstance(buoc_toi_da, bool) or not isinstance(buoc_toi_da, int) or not 1 <= buoc_toi_da <= BUOC_TRAN:
        raise XemGraphError("buoc toi da phai la so nguyen 1..%d" % BUOC_TRAN)
    nhung = dict(du_lieu)
    nhung.update({"stop": list(hoi_sau.STOP_TYPES_MAC_DINH), "buoc_toi_da": buoc_toi_da, "tim_toi_da": TIM_TOI_DA,
                  "hien_toi_da": HIEN_TOI_DA})
    mac_dinh = min(2, buoc_toi_da)
    return "".join([
        "<!DOCTYPE html><html lang=\"vi\"><head><meta charset=\"utf-8\"><title>Sun — xem graph</title>",
        "<style>", CSS, "</style></head><body>",
        "<h1>Sun — xem graph danh mục</h1><p>Sinh lúc %s từ sun_core (chỉ đọc). Loại nút trung tâm "
        "(hiện nhưng không lan tiếp): %s.</p>" % (esc(sinh_luc), esc(", ".join(hoi_sau.STOP_TYPES_MAC_DINH))),
        "<h2>(a) Sơ đồ loại nút / cạnh</h2>", html_so_do(du_lieu),
        "<h2>(b) Tìm thực thể và lan</h2><p>Nhà máy <select id=\"nha-may\"></select> mã / tên / id "
        "<input id=\"tu-khoa\" size=\"30\"> số bước <input id=\"buoc\" type=\"number\" min=\"1\" max=\"%d\" "
        "value=\"%d\"> <button id=\"nut-tim\">tìm</button></p><p id=\"bao\" class=\"loi\"></p><div id=\"ds-tim\">"
        "</div><div id=\"ket-qua\"></div>" % (buoc_toi_da, mac_dinh),
        "<h2>(c) Chất lượng graph (B42)</h2>", html_chat_luong(chat_luong),
        "<script type=\"application/json\" id=\"du-lieu\">", ma_hoa_json(nhung), "</script>",
        "<script>", JS, "</script></body></html>\n"])


def ghi(path: str, noi_dung: str) -> int:
    """Ghi tep tam cung thu muc roi os.replace: trang cu con nguyen neu ghi hong giua chung."""
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".xem-graph-", suffix=".tmp", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", errors="replace") as f:
            f.write(noi_dung)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return os.path.getsize(path)


def _buoc_arg(s: str) -> int:
    try:
        n = int(s)
    except ValueError:
        raise argparse.ArgumentTypeError("phai la so nguyen")
    if not 1 <= n <= BUOC_TRAN:
        raise argparse.ArgumentTypeError("phai trong 1..%d" % BUOC_TRAN)
    return n


def main(argv=None, run=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.dw.xem_graph", description=__doc__.split("\n")[0])
    ap.add_argument("--ra", default=DEFAULT_RA, help="file HTML ra (mac dinh %(default)s)")
    ap.add_argument("--log-dir", default=jd.DEFAULT_LOG_DIR, help="thu muc log job dem (doc kg_quality)")
    ap.add_argument("--buoc-toi-da", type=_buoc_arg, default=BUOC_MAC_DINH, help="1..%d" % BUOC_TRAN)
    a = ap.parse_args(argv)
    t0 = time.time()
    try:
        nut_tho, canh_tho = doc_db(run)
        du_lieu = dung_du_lieu(nut_tho, canh_tho)
        cl = doc_chat_luong(a.log_dir)
        size = ghi(a.ra, dung_html(du_lieu, cl, a.buoc_toi_da, jd._now_vn()))
    except (XemGraphError, OSError, ValueError) as e:
        print("KET QUA: HONG — %s" % e)
        return 1
    nn = sum(len(d["n"]) for d in du_lieu["nm"].values())
    ne = sum(len(d["e"]) for d in du_lieu["nm"].values())
    print("KET QUA: ghi %s (%d byte, %d nut, %d canh, %s, %.1f s)"
          % (a.ra, size, nn, ne, "co so do B42" if cl else "khong co so do", time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
