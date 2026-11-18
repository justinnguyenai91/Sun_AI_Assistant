# -*- coding: utf-8 -*-
"""KHOAN-76 (7.6) — LOT EXPANSION on mes_core, data layer only (no chat wiring yet).

Pure like truy_vet_serial: it never opens a connection; it receives the caller's
`run(sql, params)` (parameters $1..$n, returns a list of tuple rows in SELECT order;
an empty string counts as NULL, as with psql -A). Every number / set in the result
comes from SQL; this module only re-checks the lot string through
truy_vet_serial._lot_seq (reused, not copied) and derives the sequence-gap flag by
comparing the real sequences SQL returned with the contiguous range 1..max.

Business rules (kho-du-lieu-MES section 1 Q2 + DO-4-1, GS E160/E200/E202/E203):
  * A serial's lot lives on its kg_tt_node (core_98_kg_tt, GS E203): the label's own
    lot_no first, the print batch's lot_no only when the label's is empty — that
    coalesce is the single source of the rule. The thin fact_serial_lot (core_98_lot,
    keyed by label_id = node_id) adds only lot_source + the parsed lot parts; it
    carries no serial / lot_no / model_code copies (GS E202).
  * A serial's model is read-time data: the model_code of the production order the
    serial's print batch was generated for, reached through the kg_tt_edge
    nhan_sp_thuoc_po edge (built from t_serial_label_detail, as in V1) into
    fact_production_order.
  * "Same lot" = same lot_no AND same model_code — a lot sequence is unique only
    within one model on one day — so serials_in_lot always filters on both.
  * A sequence jump (e.g. 1, 2, 9) is only FLAGGED (flag seq_jump, with the real
    sequence list attached): it usually is a special manual correction. It is never
    an error verdict and the skipped numbers are never claimed to be missing goods.
  * A malformed lot stays verbatim with the malformed flag; its date / seq
    stay None — a malformed lot is never parsed into a guessed date.
  * Per-serial defect (KHOAN-76 V3, GS E204, V2 model rule): has_defect is True
    when the serial's label has a row in the thin fact_serial_defect
    (core_98_serial_defect, keyed by (factory, label_id)); None when it has no
    row but its PO (o.po_id) has model-registered defects in fact_defect
    (level 'product', register_mode 'model', input_type 'MANUAL', factory =
    po_factory_code — the core_35_po_defect definition, so a DJVN serial whose
    defects are registered by model is never misread as defect-free); False
    only when neither applies. None ALSO for a DJVN serial whose PO line is
    outside the declared list DJVN_SUPPORTED_LINES in truy_vet_serial.yaml
    ([ASSB, ARMB], owner 12/11 Q3): those lines have only box labels at Final
    and no box <-> serial mapping, so no serial there can be checked. The
    last-station / last-scan-time part below IS attributable, from
    fact_scan_all_process (scan_time_vn is already Vietnam time in the warehouse).
"""
from app.dw import truy_vet as tv
from app.dw import truy_vet_serial as tvse

V = tvse.V  # merged two-factory view schema in sun_core; tests pass another schema

_txt = tv._txt
_int = tv._int
_date = tv._date
_dt = tvse._dt

FLAG_MALFORMED = "malformed"
FLAG_SEQ_JUMP = "seq_jump"
DEFAULT_LIMIT = 500
MAX_LIMIT = 5000
DEFECT_UNSUPPORTED_NOTE = ("line %s does not support serial defect yet: only box labels at Final, "
                           "no box <-> serial mapping")
MODEL_DEFECT_NOTE = ("PO %s has %d model-registered defects (qty %s), "
                     "not attributable to a serial")


class LotError(ValueError):
    pass


def _bool(v):
    if isinstance(v, str):
        return v.strip().lower() in ("t", "true", "yes", "1")
    return bool(v)


def _qty_text(v):
    """A defect qty for the model-defect note: '8' not '8.0', '8.5' stays '8.5'."""
    if v is None:
        return "0"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    return str(int(f)) if f == int(f) else str(v)


# ----------------------------------------------------------------------------- SQL
def sql_lot_of(v=V):
    """$1 factory, $2 serial -> (factory, serial, lot_no, lot_source, model_code,
    lot_date, lot_seq, well_formed): the serial is the code of an nhan_sp node in
    kg_tt_node (lot_no lives on the node); its thin fact_serial_lot row
    (label_id = node_id) carries lot_source + the parsed parts; model_code comes
    from the node's production order (edge nhan_sp_thuoc_po -> fact_production_order).
    No row = the serial has no product label node."""
    return ("SELECT n.factory, n.code, n.lot_no, f.lot_source, o.model_code, f.lot_date, "
            "f.lot_seq, f.well_formed FROM {v}.kg_tt_node n "
            "JOIN {v}.fact_serial_lot f ON f.factory = n.factory AND f.label_id = n.node_id "
            "LEFT JOIN {v}.kg_tt_edge e ON e.factory = n.factory AND e.rel = 'nhan_sp_thuoc_po' "
            "AND e.src_type = 'nhan_sp' AND e.src_id = n.node_id "
            "LEFT JOIN {v}.fact_production_order o ON o.factory = n.factory AND o.po_id = e.dst_id "
            "WHERE n.factory = $1::text AND n.node_type = 'nhan_sp' AND n.code = $2::text").format(v=v)


def sql_serials_in_lot(v=V):
    """$1 factory, $2 lot_no, $3 model_code, $4 limit -> (serial, last workstation_code,
    last scan_time_vn, has_defect, line_code, po_no, model_defect_count,
    model_defect_qty) for the serials of ONE lot of ONE model (both conditions:
    a lot sequence is unique only within a model). The last station comes from
    fact_scan_all_process, latest scan_time_vn (already Vietnam time) per serial;
    has_defect is membership in the defective set, read once per query from
    the thin fact_serial_defect (factory, label_id) for the picked lot rows;
    line_code is the PO line, the DJVN support gate (truy_vet_serial.DJVN_SUPPORTED_LINES);
    model_defect_count / model_defect_qty are the PO's model-registered defects
    in fact_defect (level 'product', register_mode 'model', input_type 'MANUAL',
    factory = po_factory_code — the core_35_po_defect definition), counted per PO
    so the reader can tell 'no serial defect row, but the PO has model defects'
    (None) from 'no defect at all' (False).

    Lot-first (KHOAN-TRACE-LOT-SQL-V1): lot_nodes filters factory + node_type +
    lot_no (index (node_type, lot_no)) before any sort; picked joins the PO,
    filters the model and applies ORDER BY code / LIMIT on the lot rows only;
    the defective set and both LATERALs then run only for the picked (<= LIMIT) rows.
    The old flat form let the planner serve ORDER BY n.code LIMIT from the
    (node_type, code) index, scanning every nhan_sp node and filtering lot_no
    per row (S2: 6.48 s cold, 101k nodes, 129k buffers). The factory in the
    defective CTE / laterals is the $1 constant, not the node column, so both columns
    of the (factory, label_id) index are bound; f.po_factory_code = $1 is the
    same set as f.po_factory_code = f.factory given f.factory = $1 (core_35).

    Lot-edges first (KHOAN-TRACE-LOT-SQL-V2): the V1 picked let the planner
    reorder the joins and serve the PO first — on the real copy (lot 2611131,
    1822 nodes, one model with 184 POs) it hash-joined the 184 POs with the
    1822 lot nodes on factory alone (335,248 rows) and only then probed
    kg_tt_edge 335,248 times (2.38M buffers at LIMIT 50 vs 129k before).
    So a second MATERIALIZED CTE, lot_edges, joins lot_nodes to kg_tt_edge
    on (src_type, src_id) + rel FIRST and materializes it; picked then only
    joins lot_edges to fact_production_order on po_id = dst_id and filters
    the model. A MATERIALIZED CTE is an optimization fence: the planner can
    no longer join the PO to the nodes before the edge exists. One node
    keeps at most the edges V1 already produced (one nhan_sp_thuoc_po edge
    per serial in real data), so columns / order / semantics are unchanged.

    Defect set once (KHOAN-TRACE-LOT-SQL-V3): the V2 EXISTS on
    fact_serial_defect ran once per picked row, and on the real copy each
    probe was an Index Only Scan (factory, label_id) whose Index Cond
    carried only label_id — factory is a per-branch constant of the
    two-branch view, so it became a One-Time Filter and every probe
    scanned a whole label branch (~654 pages x 500 rows = 327k buffers,
    1.46 s; S2 EXPLAIN, E298). A fourth MATERIALIZED CTE, defective,
    reads the defect labels of THIS lot once, as a set INTERSECT of
    this factory's defect labels with the picked node ids, and
    has_defect is a LEFT JOIN against that set (df.label_id IS NOT
    NULL), so the defect table is touched once per query, not once
    per row. INTERSECT (not IN) matters: measured on the fixture, an
    IN (SELECT node_id FROM picked) — in the SELECT list or in the
    CTE — is planned as a nested loop over picked, because the
    generic plan estimates picked as 1 row and the per-id scan then
    looks cheap (Seq Scan on fact_serial_defect loops = LIMIT, 64k
    buffers for defective alone, total identical to V2). INTERSECT
    is implemented by hashing both sides, so the defect table is
    scanned once however picked is estimated. Same columns,
    order and semantics: True exactly when a fact_serial_defect row
    exists for this factory and this label."""
    return ("WITH lot_nodes AS MATERIALIZED (SELECT n.node_id, n.code, n.factory "
            "FROM {v}.kg_tt_node n WHERE n.factory = $1::text AND n.node_type = 'nhan_sp' "
            "AND n.lot_no = $2::text), "
            "lot_edges AS MATERIALIZED (SELECT n.node_id, n.code, n.factory, e.dst_id AS po_id "
            "FROM lot_nodes n "
            "JOIN {v}.kg_tt_edge e ON e.factory = n.factory AND e.rel = 'nhan_sp_thuoc_po' "
            "AND e.src_type = 'nhan_sp' AND e.src_id = n.node_id), "
            "picked AS MATERIALIZED (SELECT n.node_id, n.code, n.factory, o.po_id, o.line_code, o.po_no "
            "FROM lot_edges n "
            "JOIN {v}.fact_production_order o ON o.factory = n.factory AND o.po_id = n.po_id "
            "WHERE o.model_code = $3::text ORDER BY n.code LIMIT $4::int), "
            "defective AS MATERIALIZED (SELECT d.label_id "
            "FROM {v}.fact_serial_defect d WHERE d.factory = $1::text "
            "INTERSECT SELECT node_id FROM picked) "
            "SELECT p.code, s.workstation_code, s.scan_time_vn, "
            "(df.label_id IS NOT NULL) AS has_defect, p.line_code, p.po_no, "
            "m.model_defect_count, m.model_defect_qty FROM picked p "
            "LEFT JOIN defective df ON df.label_id = p.node_id "
            "LEFT JOIN LATERAL (SELECT count(*) AS model_defect_count, "
            "coalesce(sum(f.qty), 0) AS model_defect_qty FROM {v}.fact_defect f "
            "WHERE f.factory = $1::text AND f.po_factory_code = $1::text "
            "AND f.po_id = p.po_id AND f.level = 'product' AND f.register_mode = 'model' "
            "AND f.input_type = 'MANUAL') m ON true "
            "LEFT JOIN LATERAL (SELECT a.workstation_code, a.scan_time_vn "
            "FROM {v}.fact_scan_all_process a WHERE a.factory = $1::text AND a.serial_no = p.code "
            "ORDER BY a.scan_time_vn DESC, a.scan_id DESC LIMIT 1) s ON true "
            "ORDER BY p.code").format(v=v)


def sql_lot_seqs(v=V):
    """$1 factory, $2 model_code, $3 lot_date -> the real lot_seq values present that day
    for that model (well-formed lots only), ascending."""
    return ("SELECT DISTINCT f.lot_seq FROM {v}.fact_serial_lot f "
            "JOIN {v}.kg_tt_node n ON n.factory = f.factory AND n.node_type = 'nhan_sp' "
            "AND n.node_id = f.label_id "
            "JOIN {v}.kg_tt_edge e ON e.factory = n.factory AND e.rel = 'nhan_sp_thuoc_po' "
            "AND e.src_type = 'nhan_sp' AND e.src_id = n.node_id "
            "JOIN {v}.fact_production_order o ON o.factory = n.factory AND o.po_id = e.dst_id "
            "WHERE f.factory = $1::text AND o.model_code = $2::text AND f.lot_date = $3::date "
            "AND f.well_formed AND f.lot_seq IS NOT NULL ORDER BY f.lot_seq").format(v=v)


# ----------------------------------------------------------------------------- readers
def _lot_record(r):
    lot = _txt(r[2])
    wf = _bool(r[7])
    day, seq = _date(r[5]), _int(r[6])
    parsed_day, parsed_seq = tvse._lot_seq(lot)
    if wf:
        # The warehouse columns are the truth; the shared parser only fills a gap.
        day = day if day is not None else parsed_day
        seq = seq if seq is not None else parsed_seq
    else:
        # A malformed lot is never parsed into a date / sequence, whatever the row says.
        day, seq = None, None
    return {"factory": _txt(r[0]), "serial": _txt(r[1]), "lot_no": lot,
            "lot_source": _txt(r[3]), "model_code": _txt(r[4]), "lot_date": day,
            "lot_seq": seq, "well_formed": wf,
            "flags": [] if wf else [FLAG_MALFORMED]}


def lot_of(factory, run, serial, v=V):
    """One serial -> its lot record (the fact_serial_lot row as a dict), or None when
    the serial has no label in the warehouse (not an error)."""
    factory, serial, _tran = tv.kiem(factory, serial, "serial_no")
    rows = run(sql_lot_of(v), [factory, serial])
    if not rows:
        return None
    return _lot_record(rows[0])


def serials_in_lot(factory, run, lot_no, model_code, limit=DEFAULT_LIMIT, v=V):
    """The serials of one lot of one model, each with its last scanned station and
    last scan time (Vietnam time, as stored). Returns {factory, lot_no, model_code,
    count, limit, serials: [{serial, last_workstation_code, last_scan_time_vn,
    has_defect}], notes}. has_defect is True when the serial has a
    fact_serial_defect row, None when it has none but its PO has model-registered
    defects (with a per-PO note carrying the counted n and qty), False when
    neither applies; None also for a DJVN serial on a line outside
    DJVN_SUPPORTED_LINES — see the module docstring."""
    factory, lot_no, limit = tv.kiem(factory, lot_no, "lot_no", limit)
    tv._kiem_ma(model_code, "model_code")
    rows = run(sql_serials_in_lot(v), [factory, lot_no, model_code, limit])
    serials = []
    notes = []
    for r in rows:
        line_code = _txt(r[4])
        if factory == tvse.DJVN_FACTORY and str(line_code or "") not in tvse.DJVN_SUPPORTED_LINES:
            serials.append({"serial": _txt(r[0]), "last_workstation_code": _txt(r[1]),
                            "last_scan_time_vn": _dt(r[2]), "has_defect": None})
            note = DEFECT_UNSUPPORTED_NOTE % (line_code or "?")
            if note not in notes:
                notes.append(note)
        elif _bool(r[3]):
            serials.append({"serial": _txt(r[0]), "last_workstation_code": _txt(r[1]),
                            "last_scan_time_vn": _dt(r[2]), "has_defect": True})
        elif (_int(r[6]) or 0) > 0:
            serials.append({"serial": _txt(r[0]), "last_workstation_code": _txt(r[1]),
                            "last_scan_time_vn": _dt(r[2]), "has_defect": None})
            note = MODEL_DEFECT_NOTE % (_txt(r[5]) or "?", _int(r[6]), _qty_text(r[7]))
            if note not in notes:
                notes.append(note)
        else:
            serials.append({"serial": _txt(r[0]), "last_workstation_code": _txt(r[1]),
                            "last_scan_time_vn": _dt(r[2]), "has_defect": False})
    return {"factory": factory, "lot_no": lot_no, "model_code": model_code,
            "count": len(serials), "limit": limit, "serials": serials,
            "notes": notes}


def sql_count_serials_in_lot(v=V):
    """$1 factory, $2 lot_no, $3 model_code -> the REAL total of serials of one
    lot of one model (same joins / WHERE as sql_serials_in_lot, no LIMIT, no
    lateral joins): serials_in_lot only returns up to its limit, so the chat
    'shown k/N' line must use this count for N, never the cut row count."""
    return ("SELECT count(*) FROM {v}.kg_tt_node n "
            "JOIN {v}.kg_tt_edge e ON e.factory = n.factory AND e.rel = 'nhan_sp_thuoc_po' "
            "AND e.src_type = 'nhan_sp' AND e.src_id = n.node_id "
            "JOIN {v}.fact_production_order o ON o.factory = n.factory AND o.po_id = e.dst_id "
            "WHERE n.factory = $1::text AND n.node_type = 'nhan_sp' AND n.lot_no = $2::text "
            "AND o.model_code = $3::text").format(v=v)


def count_serials_in_lot(factory, run, lot_no, model_code, v=V):
    """The real total of serials of one lot of one model (see sql_count_serials_in_lot)."""
    factory, lot_no, _tran = tv.kiem(factory, lot_no, "lot_no")
    tv._kiem_ma(model_code, "model_code")
    rows = run(sql_count_serials_in_lot(v), [factory, lot_no, model_code])
    return _int(rows[0][0]) or 0 if rows else 0


def seq_gaps(factory, run, model_code, lot_date, v=V):
    """The real lot sequences of one model on one lot day, plus the jump flag.
    Returns {factory, model_code, lot_date, seqs, has_gap, flags}: has_gap is True
    when the real sequences are not exactly 1..max; the flag is a warning only —
    the skipped numbers are NOT claimed to be missing goods."""
    factory, model_code, _tran = tv.kiem(factory, model_code, "model_code")
    day = _date(lot_date)
    if day is None:
        raise LotError("lot_date must be a valid date: %r" % (lot_date,))
    rows = run(sql_lot_seqs(v), [factory, model_code, day])
    seqs = sorted({s for s in (_int(r[0]) for r in rows) if s is not None})
    has_gap = bool(seqs) and seqs != list(range(1, seqs[-1] + 1))
    return {"factory": factory, "model_code": model_code, "lot_date": day,
            "seqs": seqs, "has_gap": has_gap,
            "flags": [FLAG_SEQ_JUMP] if has_gap else []}
