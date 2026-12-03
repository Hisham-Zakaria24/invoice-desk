import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";

const OK_TYPES = ["application/pdf", "image/png", "image/jpeg"];

export default function Upload() {
  const [items, setItems] = useState([]);
  const [over, setOver] = useState(false);
  const input = useRef();

  const patch = (idx, p) => setItems((cur) => cur.map((it, i) => (i === idx ? { ...it, ...p } : it)));

  const handle = async (fileList) => {
    const files = [...fileList];
    const start = items.length;
    setItems((cur) => [...cur, ...files.map((f) => ({ name: f.name, state: "waiting" }))]);
    for (let i = 0; i < files.length; i++) {
      const idx = start + i, file = files[i];
      if (!OK_TYPES.includes(file.type)) { patch(idx, { state: "error", message: "Only PDF, PNG or JPEG files" }); continue; }
      if (file.size > 10 * 1024 * 1024) { patch(idx, { state: "error", message: "File is larger than 10 MB" }); continue; }
      patch(idx, { state: "uploading" });
      try {
        const fd = new FormData();
        fd.append("file", file);
        const inv = await api.form("/invoices/upload", fd);
        patch(idx, { state: "done", id: inv.id });
      } catch (e) { patch(idx, { state: "error", message: e.message }); }
    }
  };

  return (
    <>
      <div className="page-head"><h1>Upload invoices</h1></div>
      <div className={`drop ${over ? "over" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); handle(e.dataTransfer.files); }}>
        <p style={{ marginTop: 0 }}><b>Drop PDF, PNG or JPEG files here</b></p>
        <p className="muted">Up to 10 MB each. Fields are read automatically and checked before approval.</p>
        <button className="primary" onClick={() => input.current.click()}>Choose files</button>
        <input ref={input} type="file" multiple accept=".pdf,.png,.jpg,.jpeg" hidden onChange={(e) => { handle(e.target.files); e.target.value = ""; }} />
      </div>
      <div className="upload-list">
        {items.map((it, i) => (
          <div className="upload-item" key={i}>
            <span>{it.name}</span>
            <span>
              {it.state === "uploading" && <span className="muted">Uploading...</span>}
              {it.state === "waiting" && <span className="muted">Waiting</span>}
              {it.state === "done" && <Link to={`/invoices/${it.id}`}>Uploaded, view invoice #{it.id}</Link>}
              {it.state === "error" && <span style={{ color: "#aa3a2c" }}>{it.message}</span>}
            </span>
          </div>
        ))}
      </div>
    </>
  );
}
