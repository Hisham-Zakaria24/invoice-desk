import { useCallback, useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api, download, money, shortDate, STATUS_LABEL } from "../api";
import { useAuth } from "../auth.jsx";
import StatusBadge from "../components/StatusBadge.jsx";

export default function Invoices() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const inbox = params.get("inbox") === "1";
  const [f, setF] = useState({ q: "", status: "", date_from: "", date_to: "" });
  const [page, setPage] = useState(1);
  const [data, setData] = useState({ items: [], total: 0, page_size: 25 });
  const [err, setErr] = useState("");

  const qs = useCallback(() => {
    const p = new URLSearchParams();
    Object.entries(f).forEach(([k, v]) => v && p.set(k, v));
    return p;
  }, [f]);

  useEffect(() => {
    const t = setTimeout(async () => {
      try {
        setErr("");
        if (inbox) {
          const items = await api.get("/invoices/inbox");
          setData({ items, total: items.length, page_size: items.length || 1 });
        } else {
          const p = qs();
          p.set("page", page);
          setData(await api.get(`/invoices?${p}`));
        }
      } catch (e) { setErr(e.message); }
    }, 250); // debounce typing in the search box
    return () => clearTimeout(t);
  }, [f, page, inbox, qs]);

  const set = (k) => (e) => { setPage(1); setF({ ...f, [k]: e.target.value }); };
  const pages = Math.max(1, Math.ceil(data.total / data.page_size));
  const canExport = ["FINANCE", "ADMIN"].includes(user.role);
  const exportAs = (format) => { const p = qs(); p.set("format", format); download(`/reports/export?${p}`, `invoices.${format}`).catch((e) => setErr(e.message)); };

  return (
    <>
      <div className="page-head">
        <h1>{inbox ? "Waiting on you" : "Invoices"}</h1>
        <div className="row">
          {inbox && <button onClick={() => setParams({})}>Show all invoices</button>}
          {canExport && !inbox && <><button onClick={() => exportAs("csv")}>Export CSV</button><button onClick={() => exportAs("xlsx")}>Export Excel</button></>}
        </div>
      </div>
      {err && <div className="notice error">{err}</div>}
      {!inbox && (
        <div className="filters">
          <input placeholder="Search vendor, invoice number or file" value={f.q} onChange={set("q")} aria-label="Search" />
          <select value={f.status} onChange={set("status")} aria-label="Status">
            <option value="">All statuses</option>
            {Object.entries(STATUS_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <input type="date" value={f.date_from} onChange={set("date_from")} aria-label="From date" />
          <input type="date" value={f.date_to} onChange={set("date_to")} aria-label="To date" />
        </div>
      )}
      <table>
        <thead><tr><th /><th>Invoice</th><th>Vendor</th><th>Date</th><th className="right">Amount</th><th>Status</th><th>Uploaded by</th></tr></thead>
        <tbody>
          {data.items.map((i) => (
            <tr key={i.id} className="click" data-status={i.status} onClick={() => navigate(`/invoices/${i.id}`)}>
              <td className="rail-cell" />
              <td><b>{i.invoice_number || `#${i.id}`}</b>{i.doc_type === "CREDIT_NOTE" && <span className="muted"> (credit note)</span>}</td>
              <td>{i.vendor_name || <span className="muted">Not read yet</span>}</td>
              <td>{shortDate(i.invoice_date)}</td>
              <td className="right num">{money(i.total_amount, i.currency)}</td>
              <td><StatusBadge status={i.status} /></td>
              <td>{i.uploader_name}</td>
            </tr>
          ))}
          {data.items.length === 0 && <tr><td colSpan="7" className="muted" style={{ padding: 28 }}>{inbox ? "Your queue is empty." : "No invoices match. Upload one to get started."}</td></tr>}
        </tbody>
      </table>
      {!inbox && pages > 1 && (
        <div className="row" style={{ justifyContent: "center", marginTop: 14 }}>
          <button disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
          <span className="muted">Page {page} of {pages}</span>
          <button disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button>
        </div>
      )}
    </>
  );
}
