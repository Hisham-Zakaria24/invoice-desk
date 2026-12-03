import { money } from "../api";

export default function SpendChart({ data, currency }) {
  const max = Math.max(1, ...data.map((d) => d.total));
  const W = 560, H = 190, pad = 24, bw = (W - pad * 2) / data.length;
  return (
    <svg viewBox={`0 0 ${W} ${H + 24}`} width="100%" role="img" aria-label="Approved spend by month">
      {data.map((d, i) => {
        const h = (d.total / max) * H;
        const label = new Date(d.month).toLocaleDateString("en-IN", { month: "short" });
        return (
          <g key={d.month}>
            <rect x={pad + i * bw + 4} y={H - h} width={bw - 8} height={Math.max(h, d.total ? 2 : 0)} rx="2" fill="#0f5c5c">
              <title>{`${label}: ${money(d.total, currency)}`}</title>
            </rect>
            <text x={pad + i * bw + bw / 2} y={H + 16} textAnchor="middle" fontSize="11" fill="#566472">{label}</text>
          </g>
        );
      })}
      <line x1={pad} x2={W - pad} y1={H} y2={H} stroke="#dde3e8" />
    </svg>
  );
}
