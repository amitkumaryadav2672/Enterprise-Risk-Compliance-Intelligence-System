export const RISK_CATEGORIES_FILTER = [
  "All",
  "Operational",
  "Financial",
  "Compliance",
  "Data Security",
  "Technology",
  "AI and Model",
  "Third-Party",
];

export const RISK_DOMAIN_OPTIONS = RISK_CATEGORIES_FILTER.filter((c) => c !== "All");

export const RISK_SEVERITIES_FILTER = ["All", "Critical", "High", "Medium", "Low"];

export const REVIEW_STATUSES_FILTER = [
  "All",
  "draft",
  "pending_review",
  "changes_requested",
  "modified",
  "approved",
  "rejected",
];

export const TREATMENT_STATUS_OPTIONS = [
  { value: "not_started", label: "Not Started" },
  { value: "in_progress", label: "In Progress" },
  { value: "mitigated", label: "Mitigated" },
  { value: "accepted", label: "Risk Accepted" },
];

export const CONTROL_EFFECTIVENESS_OPTIONS = [
  { value: "not_evaluated", label: "Not Evaluated" },
  { value: "ineffective", label: "Ineffective (Controls Missing/Failing)" },
  { value: "partially_effective", label: "Partially Effective" },
  { value: "effective", label: "Effective (Controls Verified)" },
];
