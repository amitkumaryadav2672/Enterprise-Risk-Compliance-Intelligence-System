export default function RiskBadge({ level }) {
  const normalized = (level || "Medium").toLowerCase();
  const className =
    normalized === "critical"
      ? "badge badge-critical"
      : normalized === "high"
      ? "badge badge-high"
      : normalized === "low"
      ? "badge badge-low"
      : "badge badge-medium";

  return <span className={className}>{level}</span>;
}
