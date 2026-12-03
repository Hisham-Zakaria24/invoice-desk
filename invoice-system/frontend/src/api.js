const BASE = import.meta.env.VITE_API_URL || "/api";
let token = localStorage.getItem("token");

export const setToken = (t) => {
  token = t;
  t ? localStorage.setItem("token", t) : localStorage.removeItem("token");
};
export const hasToken = () => !!token;

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function request(path, { method = "GET", body, form, blob } = {}) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  let payload;
  if (form) payload = form; // FormData or URLSearchParams: the browser sets the content type
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  const res = await fetch(BASE + path, { method, headers, body: payload });
  if (res.status === 401 && !path.startsWith("/auth/login")) {
    setToken(null);
    window.dispatchEvent(new Event("auth:expired"));
  }
  if (!res.ok) {
    let msg = res.statusText || "Something went wrong";
    try {
      const j = await res.json();
      if (typeof j.detail === "string") msg = j.detail;
      else if (Array.isArray(j.detail)) msg = j.detail.map((d) => d.msg).join(", ");
    } catch { /* keep default message */ }
    throw new ApiError(msg, res.status);
  }
  if (blob) return res.blob();
  return res.status === 204 ? null : res.json();
}

export const api = {
  get: (p) => request(p),
  post: (p, body) => request(p, { method: "POST", body }),
  patch: (p, body) => request(p, { method: "PATCH", body }),
  put: (p, body) => request(p, { method: "PUT", body }),
  form: (p, form) => request(p, { method: "POST", form }),
  blob: (p) => request(p, { blob: true }),
};

export async function login(email, password) {
  const data = await request("/auth/login", { method: "POST", form: new URLSearchParams({ username: email, password }) });
  setToken(data.access_token);
}

export async function download(path, filename) {
  const blob = await api.blob(path);
  const url = URL.createObjectURL(blob);
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  a.click();
  URL.revokeObjectURL(url);
}

export const money = (n, currency = "INR") =>
  n == null ? "-" : new Intl.NumberFormat("en-IN", { style: "currency", currency, maximumFractionDigits: 2 }).format(n);
export const shortDate = (d) => (d ? new Date(d).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "-");
export const dateTime = (d) => new Date(d).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export const STATUS_LABEL = {
  UPLOADED: "Uploaded", PROCESSING: "Reading file", EXTRACTED: "Extracted", NEEDS_REVIEW: "Needs review",
  PENDING_MANAGER: "With manager", PENDING_FINANCE: "With finance", PENDING_ADMIN: "With admin",
  APPROVED: "Approved", PAID: "Paid", REJECTED: "Rejected", RESUBMITTED: "Resubmitted", FAILED: "Could not read",
};
