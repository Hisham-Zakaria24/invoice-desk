import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, money, STATUS_LABEL } from "../api";
import SpendChart from "../components/SpendChart.jsx";

const SEGMENTS = [
  ["NEEDS_REVIEW", "#b97d00"], ["PENDING_MANAGER", "#d9a526"], ["PENDING_FINANCE", "#e8c36a"], ["PENDING_ADMIN", "#f0d899"],
  ["APPROVED", "#3b7a4b"], ["PAID", "#86b894"], ["REJECTED", "#aa3a2c"], ["FAILED", "#d98a80"],
  ["PROCESSING", "#0f5c5c"], ["UPLOADED", "#9aa7b3"],
];

export default function Dashboard() {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => { api.get("/dashboard/summary").then(setD).catch((e) => setErr(e.message)); }, []);

  if (err) return <div className="notice error">{err}</div>;
  if (!d) return <p className="muted">Loading overview...</p>;

  const total = Object.values(d.status_counts).reduce((a, b) => a + b, 0);
  const topMax = Math.max(1, ...d.top_vendors.map((v) => v.total));

  return (
    <>
      <div className="page-head">
        <div>
          <div className="lead">
            {d.awaiting_me === 0 ? "Nothing is waiting on you." :
              <>{d.awaiting_me} {d.awaiting_me === 1 ? "invoice is" : "invoices are"} waiting on you.</>}
          </div>
          {d.awaiting_me > 0 && <Link to="/invoices?inbox=1">Open my approval queue</Link>}
        </div>
        <Link className="btn primary" to="/upload">Upload invoice</Link>
      </div>

      <section className="panel">
        <h3>All invoices ({total})</h3>
        <div className="stack-bar" role="img" aria-label="Invoices by status">
          {SEGMENTS.map(([s, color]) => d.status_counts[s] ? <span key={s} style={{ width: `${(d.status_counts[s] / total) * 100}%`, background: color }} title={`${STATUS_LABEL[s]}: ${d.status_counts[s]}`} /> : null)}
        </div>
        <div className="legend">
          {SEGMENTS.filter(([s]) => d.status_counts[s]).map(([s, color]) => (
            <span key={s}><i style={{ background: color }} />{STATUS_LABEL[s]} <b className="num">{d.status_counts[s]}</b></span>
          ))}
        </div>
        <p className="muted" style={{ marginBottom: 0 }}>
          {d.overdue_count > 0 ? <b style={{ color: "#aa3a2c" }}>{d.overdue_count} waiting more than 48 hours. </b> : "No approvals are overdue. "}
          {d.avg_approval_hours != null && <>Average time to full approval: <b className="num">{d.avg_approval_hours} hours</b>.</>}
        </p>
      </section>

      <div className="grid-2">
        <section className="panel">
          <h3>Approved spend, last 12 months</h3>
          <SpendChart data={d.monthly_spend} currency={d.base_currency} />
        </section>
        <section className="panel">
          <h3>Top vendors</h3>
          {d.top_vendors.length === 0 && <p className="muted">Vendors appear here once invoices are approved.</p>}
          {d.top_vendors.map((v) => (
            <div className="vendor-line" key={v.name}>
              <span>{v.name}</span><span className="num">{money(v.total, d.base_currency)}</span>
              <span className="bar"><b style={{ width: `${(v.total / topMax) * 100}%` }} /></span>
            </div>
          ))}
        </section>
      </div>
    </>
  );
}
