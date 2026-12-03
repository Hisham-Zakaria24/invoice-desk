import { STATUS_LABEL } from "../api";

export default function StatusBadge({ status }) {
  return <span className="badge" data-status={status}>{STATUS_LABEL[status] || status}</span>;
}
