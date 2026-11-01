// Frontend/src/components/MessageBubble.jsx
import React, { useMemo, useState } from "react";
import { t } from "../utils/i18n.js";
import { canShowFeedback, clampLyDo, countChars, LY_DO_MAX } from "../utils/feedback.js";
import TopLinesChart from "./TopLinesChart.jsx";
import ExportButton from "./ExportButton.jsx";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import CollapsibleTable from "./CollapsibleTable.jsx";
import { DEFAULT_COLUMN_ORDER, getColumnTitle } from "../utils/columnI18n.js";
import { dimTitle } from "../utils/columnTitle.js";
import { getMetricColorClass, detectMetricType } from "../utils/tableHelpers.js";
import { IconTrash } from "./Icons.jsx";

function isRecord(value) {
  return value && typeof value === "object" && !Array.isArray(value);
}

// B109: columnLabels = planner_result.column_labels cua luot (nhan backend, columns.nhan) — MOI tieu de cot trong bang /
// canh bao / file CSV di qua titleOf, khong goi thang bang nhan FE.
function TableMessage({ rows, locale, hiddenColumns, visibleColumns, groupBy, columnLabels }) {
  const titleOf = (k) => getColumnTitle(k, locale, columnLabels);
  const columns = useMemo(() => {
    const keys = new Set();
    (rows || []).forEach((r) => Object.keys(r || {}).forEach((k) => keys.add(k)));
    const hide = new Set((hiddenColumns || []).map(String));
    // If backend provides both, prefer showing lineCode (not PK-like lineId)
    if (keys.has("lineCode") && keys.has("lineId") && !(Array.isArray(visibleColumns) && visibleColumns.includes("lineId"))) {
      hide.add("lineId");
    }

    const metricKeys = new Set([
      "totalPlanQty",
      "totalActualQty",
      "totalDefectQty",
      "plan_qty",
      "actual_production_qty",
      "defect_count",
      "defect_ppm",
      "avgTactTime",
      "yield",
      "defectRate",
      "orderCount",
    ]);

    const normalizeGroupBy = (gb) => {
      if (!gb) return [];
      if (Array.isArray(gb)) return gb.map((x) => String(x).trim()).filter(Boolean);
      if (typeof gb === "string") {
        const s = gb.trim();
        if (!s) return [];
        return s.includes(",") ? s.split(",").map((x) => x.trim()).filter(Boolean) : [s];
      }
      return [];
    };

    const groupColsFromDims = (dims) => {
      const out = [];
      const add = (...cols) => cols.forEach((c) => out.push(c));
      dims.forEach((d) => {
        const dim = String(d || "").toLowerCase();
        if (dim === "factory" || dim === "factorycode") add("factoryCode");
        if (dim === "date") add("date");
        else if (dim === "shift") add("shift");
        else if (dim === "week") add("week");
        else if (dim === "quarter") add("quarter");
        else if (dim === "year") add("year");
        else if (dim === "month") add("month");
        else if (dim === "line") add("lineCode", "lineName", "lineId");
        else if (dim === "model") add("modelCode", "modelName");
        else if (dim === "prodstatus" || dim === "status") add("productionStatusLabel", "productionStatusCode", "productionStatusLabels", "productionStatusCodes");
        else if (dim === "processtype" || dim === "process") add("processTypeLabel", "processTypeCode");
      });
      return out;
    };

    const dims = normalizeGroupBy(groupBy);

    // We allow hiding group-by keys after user confirmation (handled in App.jsx).

    const groupPreferred = dims.length
      ? groupColsFromDims(dims)
      : [
          "factoryCode",
          "shift",
          "month",
          "lineCode",
          "lineName",
          "lineId",
          "modelCode",
          "modelName",
          "productionStatusLabel",
          "productionStatusCode",
          "productionStatusLabels",
          "productionStatusCodes",
        ];

    // Always prefer factory/shift/date on the far left if present.
    ["factoryCode", "shift", "date"].forEach((k) => {
      if (keys.has(k) && !hide.has(k) && !groupPreferred.includes(k)) groupPreferred.unshift(k);
    });

    if (Array.isArray(visibleColumns) && visibleColumns.length > 0) {
      const vis = visibleColumns.map(String);
      return vis.filter((k) => keys.has(k) && !hide.has(k));
    }

    const all = Array.from(keys).filter((k) => !hide.has(k));

    const ordered = [];

    // 1) Group-by-ish columns on the left
    groupPreferred.forEach((k) => {
      if (keys.has(k) && !hide.has(k) && !ordered.includes(k)) ordered.push(k);
    });

    // 2) Non-metric middle columns
    all
      .filter((k) => !ordered.includes(k) && !metricKeys.has(k))
      .sort((a, b) => String(a).localeCompare(String(b)))
      .forEach((k) => ordered.push(k));

    // 3) Metrics on the right (stable order)
    DEFAULT_COLUMN_ORDER.forEach((k) => {
      if (keys.has(k) && !hide.has(k) && !ordered.includes(k) && metricKeys.has(k)) ordered.push(k);
    });
    all
      .filter((k) => !ordered.includes(k) && metricKeys.has(k))
      .sort((a, b) => String(a).localeCompare(String(b)))
      .forEach((k) => ordered.push(k));

    return ordered;
  }, [rows, hiddenColumns, visibleColumns, groupBy]);

  const groupHideWarning = useMemo(() => {
    const normalizeGroupBy = (gb) => {
      if (!gb) return [];
      if (Array.isArray(gb)) return gb.map((x) => String(x).trim()).filter(Boolean);
      if (typeof gb === "string") {
        const s = gb.trim();
        if (!s) return [];
        return s.includes(",") ? s.split(",").map((x) => x.trim()).filter(Boolean) : [s];
      }
      return [];
    };

    const dims = normalizeGroupBy(groupBy);
    if (!dims.length) return null;

    const requested = new Set((hiddenColumns || []).map(String));
    if (!requested.size) return null;

    const protectedCols = new Set();
    dims.forEach((d) => {
      const dim = String(d || "").toLowerCase();
      if (dim === "date") protectedCols.add("date");
      else if (dim === "week") protectedCols.add("week");
      else if (dim === "quarter") protectedCols.add("quarter");
      else if (dim === "year") protectedCols.add("year");
      else if (dim === "month") protectedCols.add("month");
      else if (dim === "line") {
        protectedCols.add("lineCode");
        protectedCols.add("lineName");
      } else if (dim === "model") {
        protectedCols.add("modelCode");
        protectedCols.add("modelName");
      } else if (dim === "prodstatus" || dim === "status") {
        protectedCols.add("productionStatusLabel");
        protectedCols.add("productionStatusCode");
      } else if (dim === "processtype" || dim === "process") {
        protectedCols.add("processTypeLabel");
        protectedCols.add("processTypeCode");
      }
    });

    const blocked = Array.from(requested).filter((c) => protectedCols.has(c));
    if (!blocked.length) return null;

    const titles = blocked.map((k) => getColumnTitle(k, locale, columnLabels)).join(", ");
    // B109C: frame from the shared ui bundle (vi/en/ko); titles are backend labels.
    return t("ui.groupHideWarning", locale, { titles });
  }, [hiddenColumns, groupBy, locale, columnLabels]);

  if (!Array.isArray(rows) || rows.length === 0) {
    return <div className="muted">No data</div>;
  }

  const formatShiftValue = (value) => {
    if (value === null || value === undefined) return value;
    const s = String(value).trim();
    if (!s) return value;
    // Common MES shift codes: D001001, D001002 ... => take trailing digits as shift number
    const m = s.match(/(\d{1,3})$/);
    if (!m) return value;
    const n = parseInt(m[1], 10);
    if (!Number.isFinite(n) || n <= 0) return value;
    const isVi = String(locale || "en").toLowerCase().startsWith("vi");
    return isVi ? `Ca ${n}` : `Shift ${n}`;
  };

  const fmt = (v) => {
    if (v === null || v === undefined) return "-";
    if (typeof v === "number") return v.toLocaleString();

    // Keep arrays readable but avoid flooding the table when items are objects.
    if (Array.isArray(v)) {
      const allPrimitive = v.every((x) => x === null || ["string", "number", "boolean"].includes(typeof x));
      if (allPrimitive) return v.join(", ");
      const json = JSON.stringify(v, null, 2) || "";
      const clipped = json.length > 2000 ? `${json.slice(0, 2000)}\n…` : json;
      return <pre className="cell-pre">{clipped}</pre>;
    }

    if (isRecord(v)) {
      const json = JSON.stringify(v, null, 2) || "";
      const clipped = json.length > 2500 ? `${json.slice(0, 2500)}\n…` : json;
      return <pre className="cell-pre">{clipped}</pre>;
    }

    const s = String(v);
    if (s.length > 500) return <pre className="cell-pre">{`${s.slice(0, 500)}…`}</pre>;
    return s;
  };

  const fmtCell = (col, v) => {
    if (String(col) === "shift") return fmt(formatShiftValue(v));
    
    // Check if this is a metric column and apply color coding
    const metricColumns = [
      'oee', 'quality', 'performance', 'availability',
      'totalActualQty', 'totalPlanQty', 'totalDefectQty',
      'defectRate', 'yield', 'defect_ppm', 'avgTactTime'
    ];
    
    const isMetric = metricColumns.some(m => 
      String(col).toLowerCase().includes(m.toLowerCase())
    );
    
    if (isMetric && typeof v === 'number') {
      const metricType = detectMetricType(String(col));
      const colorClass = getMetricColorClass(v, metricType);
      const formattedValue = v.toLocaleString();
      
      return (
        <span className={colorClass}>
          {formattedValue}
          {String(col).toLowerCase().includes('rate') && '%'}
        </span>
      );
    }
    
    return fmt(v);
  };

  const getTableTitle = () => {
    if (groupBy && Array.isArray(groupBy) && groupBy.length > 0) {
      // B109C: dimension names are backend labels (dimTitle); the frame
      // comes from the shared ui bundle, so ko no longer falls back to en.
      const dims = groupBy.map((d) => dimTitle(d, columnLabels, (x) => titleOf(x))).join(', ');
      return t("ui.dataBy", locale, { dims });
    }
    return t("ui.dataTable", locale);
  };

  return (
    <div className="message-table">
      {groupHideWarning && <div className="muted" style={{ marginBottom: 8 }}>{groupHideWarning}</div>}
      
      {/* Export buttons */}
      <ExportButton data={rows} filename="mes_data" locale={locale} titleOf={titleOf} />

      <CollapsibleTable title={getTableTitle()} rows={rows} columns={columns}>
        <table className="result-table">
          <thead>
            <tr>
              {columns.map((c) => (
                <th key={c}>{titleOf(c)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r, idx) => (
            <tr key={idx}>
              {columns.map((c) => (
                <td key={c}>{fmtCell(c, r?.[c])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      </CollapsibleTable>
    </div>
  );
}

function ChartMessage({ rows, decision, locale, chartSpec, columnLabels }) {
  const viz = String(decision?.viz || "").toLowerCase();
  const canUseTopLines = Array.isArray(rows) && rows.length > 0;

  const normalizedRows = React.useMemo(() => {
    if (!Array.isArray(rows) || rows.length === 0) return [];
    const group = chartSpec?.group;
    if (!group || group === "line") return rows;

    const toKey = (r) => {
      if (group === "month") return r?.month;
      if (group === "status") return r?.productionStatusLabel || r?.productionStatusCode;
      if (group === "model") return r?.modelCode || r?.modelName;
      return null;
    };

    // TopLinesChart aggregates by lineName/lineId.
    // We map the selected grouping value into a synthetic lineName.
    return rows
      .map((r) => {
        const key = toKey(r);
        if (!key) return r;
        return { ...r, lineName: String(key) };
      })
      .filter((r) => r?.lineName || r?.lineId);
  }, [rows, chartSpec]);

  // If the message type is already "chart", render chart whenever we can.
  // Don't depend on decision.viz because render-commands may not carry it.
  const hasNumeric = normalizedRows.some(
    (r) => r?.totalPlanQty !== undefined || r?.totalActualQty !== undefined || r?.planQty !== undefined || r?.actualQty !== undefined
  );

  if (canUseTopLines && hasNumeric) {
    return (
      <div className="message-chart">
        <TopLinesChart rows={normalizedRows} locale={locale} columnLabels={columnLabels} />
      </div>
    );
  }

  // Fallback to table when chart cannot be rendered
  if (Array.isArray(rows) && rows.length > 0) {
    return (
      <TableMessage
        rows={rows}
        locale={locale}
        hiddenColumns={[]}
        visibleColumns={null}
        groupBy={decision?.group_by || null}
        columnLabels={columnLabels}
      />
    );
  }

  const msg = String(locale || "en").toLowerCase().startsWith("vi")
    ? "Không có dữ liệu để hiển thị."
    : "No data to display.";

  return <div className="muted">{msg}</div>;
}

// B59: nhom 👍/👎 duoi cau tra loi. 👍 gui ngay; 👎 mo o ly do (khong bat buoc) roi moi gui.
// Trang thai "da chon" lay tu message.feedback (App chi ghi khi server 200) -> loi thi nut tu ve nhu cu.
function FeedbackBar({ message, locale, onFeedback }) {
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState("");
  const [note, setNote] = useState(null); // "saved" | "error" | null
  const current = message?.feedback?.vote || null;
  const rid = message?.requestId;

  const send = async (vote, lyDo) => {
    if (busy) return; // khoa khi dang gui: bam don dap khong sinh nhieu request
    setBusy(true);
    setNote(null);
    let res;
    try {
      res = await onFeedback(rid, vote, lyDo);
    } catch {
      res = { status: "error" };
    }
    setBusy(false);
    if (res?.status === "ok") {
      setOpen(false);
      setNote("saved");
    } else if (res?.status === "error") {
      // Giu ban nhap de bam Gui lai bang tay; KHONG tu gui lai
      setNote("error");
    }
  };

  const openDown = () => {
    if (busy) return;
    setDraft(current === "down" ? clampLyDo(message?.feedback?.lyDo || "") : "");
    setNote(null);
    setOpen(true);
  };

  return (
    <div className="feedback-block">
      <div className="feedback-buttons">
        <button
          className={`message-action-btn feedback-btn${current === "up" ? " active" : ""}`}
          type="button"
          disabled={busy}
          aria-pressed={current === "up"}
          title={t("ui.feedbackUp", locale)}
          aria-label={t("ui.feedbackUp", locale)}
          onClick={() => send("up", null)}
        >
          👍
        </button>
        <button
          className={`message-action-btn feedback-btn${current === "down" ? " active" : ""}`}
          type="button"
          disabled={busy}
          aria-pressed={current === "down"}
          title={t("ui.feedbackDown", locale)}
          aria-label={t("ui.feedbackDown", locale)}
          onClick={openDown}
        >
          👎
        </button>
        {note === "saved" && !open && <span className="feedback-note">{t("ui.feedbackSaved", locale)}</span>}
        {note === "error" && !open && <span className="feedback-note error">{t("ui.feedbackError", locale)}</span>}
      </div>
      {open && (
        <div className="feedback-reason">
          <textarea
            className="feedback-textarea"
            rows={3}
            value={draft}
            disabled={busy}
            placeholder={t("ui.feedbackReasonPlaceholder", locale)}
            onChange={(e) => setDraft(clampLyDo(e.target.value))}
          />
          <div className="feedback-reason-row">
            <span className="feedback-count">{countChars(draft)}/{LY_DO_MAX}</span>
            {note === "error" && <span className="feedback-note error">{t("ui.feedbackError", locale)}</span>}
            <button className="feedback-text-btn" type="button" disabled={busy} onClick={() => setOpen(false)}>
              {t("ui.feedbackCancel", locale)}
            </button>
            <button className="feedback-text-btn primary" type="button" disabled={busy} onClick={() => send("down", draft)}>
              {t("ui.feedbackSend", locale)}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export default function MessageBubble({ message, onDelete, onFeedback }) {
  const sender = message?.sender || "ai";
  const type = message?.type || "text";
  const senderLc = String(sender || "").toLowerCase();
  const isUser = senderLc === "user" || senderLc === "human" || senderLc === "me";
  const locale = message?.locale || "en";

  const wide = !isUser && (type === "chart" || type === "table");

  return (
    <div className={`message-row ${isUser ? "right" : "left"}`}>
      {/* Avatar cho AI */}
      {!isUser && (
        <div className="message-avatar">
          <svg width="32" height="32" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
            <rect width="24" height="24" rx="6" fill="url(#avatar-gradient)"/>
            <path d="M12 2C6.48 2 2 6.48 2 12C2 17.52 6.48 22 12 22C17.52 22 22 17.52 22 12C22 6.48 17.52 2 12 2ZM12 5C13.66 5 15 6.34 15 8C15 9.66 13.66 11 12 11C10.34 11 9 9.66 9 8C9 6.34 10.34 5 12 5ZM12 19.2C9.5 19.2 7.29 17.92 6 15.98C6.03 13.99 10 12.9 12 12.9C13.99 12.9 17.97 13.99 18 15.98C16.71 17.92 14.5 19.2 12 19.2Z" fill="white"/>
            <defs>
              <linearGradient id="avatar-gradient" x1="0" y1="0" x2="24" y2="24" gradientUnits="userSpaceOnUse">
                <stop stopColor="#6366f1"/>
                <stop offset="1" stopColor="#8b5cf6"/>
              </linearGradient>
            </defs>
          </svg>
        </div>
      )}
      
      <div className="message-content">
        <div className={`message-bubble ${isUser ? "user" : "ai"}${wide ? " wide" : ""}`}>
          {type === "table" ? (
            <TableMessage
              rows={message?.rows || []}
              locale={locale}
              hiddenColumns={message?.hiddenColumns || []}
              visibleColumns={message?.visibleColumns || null}
              groupBy={message?.groupBy || message?.decision?.group_by || null}
              columnLabels={message?.columnLabels || null}
            />
          ) : type === "chart" ? (
            <ChartMessage rows={message?.rows || []} decision={message?.decision || {}} locale={locale} chartSpec={message?.chartSpec || null} columnLabels={message?.columnLabels || null} />
          ) : (
            isUser ? (
              <div className="message-text">{message?.text || message?.content || ""}</div>
            ) : (
              <div className="message-text md">
                <ReactMarkdown remarkPlugins={[remarkGfm]}>{message?.text || message?.content || ""}</ReactMarkdown>
              </div>
            )
          )}
        </div>

        {!isUser && typeof onFeedback === "function" && canShowFeedback(message) && (
          <FeedbackBar message={message} locale={locale} onFeedback={onFeedback} />
        )}

        {typeof onDelete === "function" && (
          <div className="message-actions">
            <button
              className="message-action-btn"
              type="button"
              onClick={onDelete}
              title={String(locale || "en").toLowerCase().startsWith("vi") ? "Xóa tin nhắn" : "Delete message"}
              aria-label={String(locale || "en").toLowerCase().startsWith("vi") ? "Xóa tin nhắn" : "Delete message"}
            >
              <IconTrash size={16} />
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
