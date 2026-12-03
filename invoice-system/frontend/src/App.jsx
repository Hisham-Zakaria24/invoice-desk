import { useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { api } from "./api";
import { useAuth } from "./auth.jsx";
import Admin from "./pages/Admin.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import InvoiceDetail from "./pages/InvoiceDetail.jsx";
import Invoices from "./pages/Invoices.jsx";
import Login from "./pages/Login.jsx";
import Upload from "./pages/Upload.jsx";

function AwayControl() {
  const { user, refresh } = useAuth();
  const [people, setPeople] = useState([]);
  const [err, setErr] = useState("");
  useEffect(() => { api.get("/auth/directory").then(setPeople).catch(() => {}); }, []);
  const save = async (patch) => {
    setErr("");
    try { await api.patch("/auth/me", patch); await refresh(); } catch (e) { setErr(e.message); }
  };
  return (
    <div style={{ marginTop: 10, fontSize: 13 }}>
      <label style={{ color: "#c3ced8" }}>Backup approver</label>
      <select value={user.delegate_id || ""} onChange={(e) => save({ delegate_id: e.target.value ? Number(e.target.value) : null })}>
        <option value="">None</option>
        {people.filter((p) => p.id !== user.id).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
      </select>
      <label style={{ display: "flex", gap: 6, marginTop: 6, color: "#c3ced8" }}>
        <input type="checkbox" style={{ width: "auto" }} checked={user.out_of_office} onChange={(e) => save({ out_of_office: e.target.checked })} />
        I am out of office
      </label>
      {err && <div style={{ color: "#f4b3aa" }}>{err}</div>}
    </div>
  );
}

function Shell({ children }) {
  const { user, logout } = useAuth();
  return (
    <div className="shell">
      <nav className="rail">
        <div className="brand">Invoice Desk</div>
        <NavLink to="/" end>Overview</NavLink>
        <NavLink to="/invoices">Invoices</NavLink>
        <NavLink to="/upload">Upload</NavLink>
        {user.role === "ADMIN" && <NavLink to="/admin">Admin</NavLink>}
        <div className="who">
          <div>{user.name}</div>
          <div style={{ color: "#8fa0b0" }}>{user.role.charAt(0) + user.role.slice(1).toLowerCase()}</div>
          {user.role === "MANAGER" && <AwayControl />}
          <button onClick={logout}>Sign out</button>
        </div>
      </nav>
      <main className="main">{children}</main>
    </div>
  );
}

export default function App() {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <div className="login muted">Loading...</div>;
  if (!user) return location.pathname === "/login" ? <Login /> : <Navigate to="/login" replace />;
  return (
    <Shell>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/invoices" element={<Invoices />} />
        <Route path="/invoices/:id" element={<InvoiceDetail />} />
        <Route path="/upload" element={<Upload />} />
        <Route path="/admin" element={user.role === "ADMIN" ? <Admin /> : <Navigate to="/" replace />} />
        <Route path="/login" element={<Navigate to="/" replace />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Shell>
  );
}
