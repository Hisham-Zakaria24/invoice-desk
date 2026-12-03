import { useCallback, useEffect, useState } from "react";
import { api } from "../api";

const ROLES = ["UPLOADER", "MANAGER", "FINANCE", "ADMIN"];
const LEVELS = ["MANAGER", "FINANCE", "ADMIN"];

function Users() {
  const [users, setUsers] = useState([]);
  const [err, setErr] = useState("");
  const [form, setForm] = useState({ name: "", email: "", password: "", role: "UPLOADER", manager_id: "" });
  const load = useCallback(() => api.get("/users").then(setUsers).catch((e) => setErr(e.message)), []);
  useEffect(() => { load(); }, [load]);

  const update = async (u, patch) => {
    setErr("");
    try { await api.patch(`/users/${u.id}`, patch); await load(); } catch (e) { setErr(e.message); }
  };
  const create = async (e) => {
    e.preventDefault(); setErr("");
    try {
      await api.post("/users", { ...form, manager_id: form.manager_id ? Number(form.manager_id) : null });
      setForm({ name: "", email: "", password: "", role: "UPLOADER", manager_id: "" });
      await load();
    } catch (e2) { setErr(e2.message); }
  };
  const managers = users.filter((u) => u.role === "MANAGER" && u.is_active);

  return (
    <>
      {err && <div className="notice error">{err}</div>}
      <table>
        <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Manager</th><th>Active</th></tr></thead>
        <tbody>
          {users.map((u) => (
            <tr key={u.id}>
              <td>{u.name}{u.out_of_office && <span className="muted"> (out of office)</span>}</td>
              <td>{u.email}</td>
              <td><select value={u.role} onChange={(e) => update(u, { role: e.target.value })}>{ROLES.map((r) => <option key={r}>{r}</option>)}</select></td>
              <td><select value={u.manager_id || ""} onChange={(e) => update(u, { manager_id: e.target.value ? Number(e.target.value) : null })}>
                <option value="">None</option>{managers.filter((m) => m.id !== u.id).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></td>
              <td><input type="checkbox" style={{ width: "auto" }} checked={u.is_active} onChange={(e) => update(u, { is_active: e.target.checked })} aria-label={`${u.name} active`} /></td>
            </tr>
          ))}
        </tbody>
      </table>
      <form className="panel" onSubmit={create} style={{ marginTop: 16 }}>
        <h3 style={{ marginBottom: 12 }}>Add a user</h3>
        <div className="filters" style={{ gridTemplateColumns: "1fr 1fr 1fr 1fr 1fr" }}>
          <input placeholder="Full name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required aria-label="Name" />
          <input placeholder="Email" type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} required aria-label="Email" />
          <input placeholder="Password (8+ characters)" type="password" minLength={8} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required aria-label="Password" />
          <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })} aria-label="Role">{ROLES.map((r) => <option key={r}>{r}</option>)}</select>
          <select value={form.manager_id} onChange={(e) => setForm({ ...form, manager_id: e.target.value })} aria-label="Manager"><option value="">No manager</option>{managers.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select>
        </div>
        <button className="primary">Create user</button>
      </form>
    </>
  );
}

function Rules() {
  const [rules, setRules] = useState([]);
  const [msg, setMsg] = useState(null);
  useEffect(() => { api.get("/rules").then(setRules).catch((e) => setMsg({ error: e.message })); }, []);

  const setMax = (i, v) => setRules((rs) => rs.map((r, j) => {
    if (j === i) return { ...r, max_amount: v === "" ? null : Number(v) };
    if (j === i + 1) return { ...r, min_amount: v === "" ? r.min_amount : Number(v) }; // bands stay contiguous
    return r;
  }));
  const toggle = (i, role) => setRules((rs) => rs.map((r, j) => {
    if (j !== i) return r;
    const chain = LEVELS.filter((l) => (l === role ? !r.chain.includes(l) : r.chain.includes(l)));
    return { ...r, chain };
  }));
  const addBand = () => setRules((rs) => {
    const last = rs[rs.length - 1];
    const split = (last.min_amount || 0) + 100000;
    return [...rs.slice(0, -1), { ...last, max_amount: split }, { min_amount: split, max_amount: null, chain: ["MANAGER", "FINANCE", "ADMIN"] }];
  });
  const removeBand = (i) => setRules((rs) => {
    const next = rs.filter((_, j) => j !== i);
    if (next.length) { next[0] = { ...next[0], min_amount: 0 }; next[next.length - 1] = { ...next[next.length - 1], max_amount: null }; }
    return next.map((r, j) => (j > 0 ? { ...r, min_amount: next[j - 1].max_amount ?? r.min_amount } : r));
  });
  const save = async () => {
    setMsg(null);
    try { setRules(await api.put("/rules", rules)); setMsg({ ok: "Rules saved. They apply to invoices submitted from now on." }); }
    catch (e) { setMsg({ error: e.message }); }
  };

  return (
    <section className="panel">
      <h3>Who must approve, by invoice amount (in INR)</h3>
      <p className="muted">Approvals always go in the order Manager, Finance, Admin. Nobody can approve an invoice they uploaded, or approve the same invoice twice.</p>
      {msg?.error && <div className="notice error">{msg.error}</div>}
      {msg?.ok && <div className="notice ok">{msg.ok}</div>}
      {rules.map((r, i) => (
        <div className="row" key={i} style={{ marginBottom: 10 }}>
          <span className="num" style={{ width: 150 }}>Above {r.min_amount.toLocaleString("en-IN")}</span>
          <span>up to</span>
          {i < rules.length - 1 ? <input style={{ width: 130 }} type="number" min="1" value={r.max_amount ?? ""} onChange={(e) => setMax(i, e.target.value)} aria-label="Upper limit" /> : <span className="muted" style={{ width: 130 }}>no limit</span>}
          {LEVELS.map((l) => <label key={l} style={{ display: "flex", gap: 4, margin: 0 }}><input type="checkbox" style={{ width: "auto" }} checked={r.chain.includes(l)} onChange={() => toggle(i, l)} />{l.charAt(0) + l.slice(1).toLowerCase()}</label>)}
          {rules.length > 1 && <button className="link" onClick={() => removeBand(i)}>Remove</button>}
        </div>
      ))}
      <div className="row"><button onClick={addBand}>Add a band</button><button className="primary" onClick={save}>Save rules</button></div>
    </section>
  );
}

function Integrity() {
  const [res, setRes] = useState(null);
  const [err, setErr] = useState("");
  const run = () => api.get("/audit-logs/verify").then(setRes).catch((e) => setErr(e.message));
  return (
    <section className="panel">
      <h3>Audit log integrity</h3>
      <p className="muted">Every audit entry is chained to the one before it. This check recomputes the chain and reports the first entry that was changed, if any.</p>
      {err && <div className="notice error">{err}</div>}
      {res && (res.ok ? <div className="notice ok">All {res.entries_checked} entries are intact.</div> : <div className="notice error">Entry #{res.first_broken_id} does not match its recorded hash. The log was modified outside the application.</div>)}
      <button onClick={run}>Verify audit log</button>
    </section>
  );
}

export default function Admin() {
  const [tab, setTab] = useState("users");
  return (
    <>
      <div className="page-head">
        <h1>Admin</h1>
        <div className="row">
          {[["users", "Users"], ["rules", "Approval rules"], ["audit", "Audit log"]].map(([k, l]) => (
            <button key={k} className={tab === k ? "primary" : ""} onClick={() => setTab(k)}>{l}</button>
          ))}
        </div>
      </div>
      {tab === "users" && <Users />}
      {tab === "rules" && <Rules />}
      {tab === "audit" && <Integrity />}
    </>
  );
}
