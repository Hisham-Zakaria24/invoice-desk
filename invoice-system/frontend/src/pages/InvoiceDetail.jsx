import { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api, dateTime, money, shortDate } from "../api";
import ApprovalTrail from "../components/ApprovalTrail.jsx";
import StatusBadge from "../components/StatusBadge.jsx";

const FIELDS = [
  ["vendor_name", "Vendor", "text"], ["gstin", "GSTIN", "text"], ["invoice_number", "Invoice number", "text"],
  ["invoice_date", "Invoice date", "date"], ["subtotal", "Subtotal", "number"], ["tax_amount", "Tax", "number"],
  ["total_amount", "Total", "number"], ["currency", "Currency", "text"],
];
const ACTION_LABEL = {
  UPLOAD: "Uploaded", EXTRACTED: "Fields read", NEEDS_REVIEW: "Held for review", SUBMIT_FOR_APPROVAL: "Sent for approval",
  APPROVE: "Approved", REJECT: "Rejected", EDIT: "Edited", RESUBMIT: "Resubmitted", MARK_PAID: "Marked paid",
  EXTRACTION_FAILED: "Reading failed", RETRY_EXTRACTION: "Retry requested", REMINDER_SENT: "Reminder sent",
  STATUS_CHANGE: "Status changed", PROCESSING_STARTED: "Reading started",
};

function FilePreview({ id, mime }) {
  const [url, setUrl] = useState(null);
  useEffect(() => {
    let u;
    api.blob(`/invoices/${id}/file`).then((b) => { u = URL.createObjectURL(b); setUrl(u); }).catch(() => {});
    return () => u && URL.revokeObjectURL(u);
  }, [id]);
  if (!url) return <p className="muted">Loading file...</p>;
  return mime === "application/pdf" ? <iframe className="preview" src={url} title="Invoice file" /> : <img className="preview-img" src={url} alt="Invoice file" />;
}

export default function InvoiceDetail() {
  const { id } = useParams();
  const [inv, setInv] = useState(null);
  const [audit, setAudit] = useState([]);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({});
  const [rejecting, setRejecting] = useState(false);
  const [comment, setComment] = useState("");
  const [payRef, setPayRef] = useState("");

  const load = useCallback(async () => {
    try {
      const [i, a] = await Promise.all([api.get(`/invoices/${id}`), api.get(`/invoices/${id}/audit`)]);
      setInv(i); setAudit(a);
    } catch (e) { setErr(e.message); }
  }, [id]);

  useEffect(() => { load(); }, [load]);
  // while the file is still being read, check back every few seconds
  useEffect(() => {
    if (!inv || !["UPLOADED", "PROCESSING"].includes(inv.status)) return;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [inv, load]);

  const run = async (fn) => {
    setBusy(true); setErr("");
    try { setInv(await fn()); setAudit(await api.get(`/invoices/${id}/audit`)); setEditing(false); setRejecting(false); setComment(""); }
    catch (e) { setErr(e.message); }
    finally { setBusy(false); }
  };

  if (!inv) return err ? <div className="notice error">{err}</div> : <p className="muted">Loading invoice...</p>;
  const can = (a) => inv.available_actions.includes(a);
  const startEdit = () => { setForm(Object.fromEntries(FIELDS.map(([k]) => [k, inv[k] ?? ""]))); setEditing(true); };
  const saveEdit = () => {
    const body = {};
    FIELDS.forEach(([k, , type]) => {
      const v = form[k];
      if (String(v) === String(inv[k] ?? "")) return;
      body[k] = v === "" ? null : type === "number" ? Number(v) : v;
    });
    return run(() => api.patch(`/invoices/${id}`, body));
  };

  return (
    <>
      <div className="page-head">
        <div>
          <div className="row"><h1>{inv.vendor_name || `Invoice #${inv.id}`}</h1><StatusBadge status={inv.status} /></div>
          <div className="muted">{inv.original_filename}, uploaded by {inv.uploader_name} on {dateTime(inv.created_at)}</div>
        </div>
        <div className="big-amount num">{money(inv.total_amount, inv.currency)}</div>
      </div>
      {err && <div className="notice error" role="alert">{err}</div>}
      {inv.status === "PROCESSING" && <div className="notice ok">Reading the file. This page updates by itself.</div>}
      {inv.status === "FAILED" && <div className="notice error">The file could not be read automatically. Retry, or edit the fields by hand.</div>}

      <div className="detail">
        <div>
          <section className="panel">
            {inv.validation_errors.length > 0 && (
              <div style={{ marginBottom: 12 }}>
                <h3>Check before sending on</h3>
                {inv.validation_errors.map((v, i) => <div key={i} className={`issue ${v.severity}`}>{v.message}</div>)}
                {inv.duplicate_of_id && <div className="issue error">Duplicate of invoice <a href={`/invoices/${inv.duplicate_of_id}`}>#{inv.duplicate_of_id}</a></div>}
              </div>
            )}
            {inv.confidence != null && <p className="muted" style={{ marginTop: 0 }}>Extraction confidence <b className="num">{Math.round(inv.confidence * 100)}%</b> ({inv.extraction_provider})</p>}

            {editing ? (
              <>
                <div className="facts">
                  {FIELDS.map(([k, label, type]) => (
                    <div className="field" key={k}>
                      <label htmlFor={k}>{label}</label>
                      <input id={k} type={type} step={type === "number" ? "0.01" : undefined} value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
                    </div>
                  ))}
                </div>
                <div className="actions">
                  <button className="primary" disabled={busy} onClick={saveEdit}>Save changes</button>
                  <button disabled={busy} onClick={() => setEditing(false)}>Cancel</button>
                </div>
              </>
            ) : (
              <dl className="facts">
                <div><dt>Invoice number</dt><dd>{inv.invoice_number || "-"}</dd></div>
                <div><dt>Invoice date</dt><dd>{shortDate(inv.invoice_date)}</dd></div>
                <div><dt>GSTIN</dt><dd className="num">{inv.gstin || "-"}</dd></div>
                <div><dt>Type</dt><dd>{inv.doc_type === "CREDIT_NOTE" ? "Credit note" : "Invoice"}</dd></div>
                <div><dt>Subtotal</dt><dd className="num">{money(inv.subtotal, inv.currency)}</dd></div>
                <div><dt>Tax</dt><dd className="num">{money(inv.tax_amount, inv.currency)}</dd></div>
                {inv.currency !== "INR" && <div><dt>In INR</dt><dd className="num">{money(inv.amount_base, "INR")}</dd></div>}
              </dl>
            )}

            {!editing && (
              <div className="actions">
                {can("edit") && <button onClick={startEdit}>Edit fields</button>}
                {can("submit") && <button className="primary" disabled={busy} onClick={() => run(() => api.post(`/invoices/${id}/submit`))}>Looks right, send for approval</button>}
                {can("resubmit") && <button className="primary" disabled={busy} onClick={() => run(() => api.post(`/invoices/${id}/resubmit`))}>Resubmit for approval</button>}
                {can("approve") && <button className="primary" disabled={busy} onClick={() => run(() => api.post(`/invoices/${id}/approve`, { comment: comment || null }))}>Approve</button>}
                {can("reject") && !rejecting && <button className="danger" onClick={() => setRejecting(true)}>Reject</button>}
                {can("retry") && <button className="primary" disabled={busy} onClick={() => run(() => api.post(`/invoices/${id}/retry`))}>Retry reading</button>}
                {can("mark_paid") && (
                  <>
                    <input style={{ width: 200 }} placeholder="Payment reference (optional)" value={payRef} onChange={(e) => setPayRef(e.target.value)} />
                    <button className="primary" disabled={busy} onClick={() => run(() => api.post(`/invoices/${id}/mark-paid`, { payment_reference: payRef || null }))}>Mark as paid</button>
                  </>
                )}
              </div>
            )}
            {rejecting && (
              <div style={{ marginTop: 14 }}>
                <label htmlFor="why">Reason for rejecting (the uploader will see this)</label>
                <textarea id="why" rows="3" value={comment} onChange={(e) => setComment(e.target.value)} />
                <div className="actions">
                  <button className="danger solid" disabled={busy || !comment.trim()} onClick={() => run(() => api.post(`/invoices/${id}/reject`, { comment }))}>Reject invoice</button>
                  <button onClick={() => { setRejecting(false); setComment(""); }}>Cancel</button>
                </div>
              </div>
            )}
          </section>
          <section className="panel"><h3 style={{ marginBottom: 10 }}>Original file</h3><FilePreview id={id} mime={inv.mime_type} /></section>
        </div>

        <aside>
          <section className="panel">
            <h3>Approval path</h3>
            <ApprovalTrail invoice={inv} />
          </section>
          <section className="panel">
            <h3>Activity</h3>
            <ul className="activity">
              {[...audit].reverse().map((a) => (
                <li key={a.id}>
                  <b>{ACTION_LABEL[a.action] || a.action}</b> by {a.user_name}
                  <div className="muted">{dateTime(a.timestamp)}{a.new_value?.comment ? `, "${a.new_value.comment}"` : ""}</div>
                </li>
              ))}
            </ul>
          </section>
        </aside>
      </div>
    </>
  );
}
