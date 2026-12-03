import { dateTime } from "../api";

const ROLE = { MANAGER: "Manager", FINANCE: "Finance", ADMIN: "Admin" };

export default function ApprovalTrail({ invoice }) {
  const chain = invoice.approval_chain || [];
  if (!chain.length) return <p className="muted">The approval chain is set once the invoice has been checked.</p>;

  const cycle = invoice.approvals.filter((a) => a.cycle === invoice.cycle);
  const finished = ["APPROVED", "PAID"].includes(invoice.status);
  const rejection = invoice.status === "REJECTED" ? [...cycle].reverse().find((a) => a.decision === "REJECTED") : null;

  const steps = chain.map((role, i) => {
    const decision = cycle.find((a) => a.level === i && a.decision === "APPROVED");
    let state = "todo";
    if (decision || finished) state = "done";
    else if (invoice.status === `PENDING_${role}`) state = "current";
    else if (rejection && rejection.level === i) state = "rejected";
    const who = decision ? `${decision.approver_name}, ${dateTime(decision.decided_at)}` :
      state === "current" ? "Waiting for a decision" : state === "rejected" ? `${rejection.approver_name}: ${rejection.comment}` : "";
    return { role, state, who, comment: decision?.comment };
  });

  return (
    <ol className="trail">
      {steps.map((s, i) => (
        <li key={i} className={s.state}>
          <span className="node">{s.state === "done" ? "✓" : s.state === "rejected" ? "×" : ""}</span>
          <div className="title">{ROLE[s.role]} approval</div>
          {s.who && <div className="sub">{s.who}</div>}
          {s.comment && <div className="sub">"{s.comment}"</div>}
        </li>
      ))}
      <li className={invoice.status === "PAID" ? "done" : finished ? "current" : "todo"}>
        <span className="node">{invoice.status === "PAID" ? "✓" : ""}</span>
        <div className="title">Payment</div>
        <div className="sub">
          {invoice.status === "PAID" ? `Paid ${dateTime(invoice.paid_at)}${invoice.payment_reference ? `, ref ${invoice.payment_reference}` : ""}` :
            finished ? "Ready for Finance to pay" : ""}
        </div>
      </li>
    </ol>
  );
}
