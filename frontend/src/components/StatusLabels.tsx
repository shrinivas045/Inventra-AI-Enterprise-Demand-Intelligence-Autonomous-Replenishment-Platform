type Props = {
  risk?: string;
};

export function RiskLabel({ risk }: Props) {
  const value = risk ?? "—";
  const tone =
    value === "Red"
      ? "text-alert"
      : value === "Yellow"
        ? "text-warn"
        : value === "Green"
          ? "text-sea"
          : "text-ink-soft";

  return <span className={`font-medium ${tone}`}>{value}</span>;
}

type UrgencyProps = {
  urgency?: string;
};

export function UrgencyLabel({ urgency }: UrgencyProps) {
  const value = urgency ?? "—";
  const tone =
    value === "Urgent" || value === "High"
      ? "text-alert"
      : value === "Medium"
        ? "text-warn"
        : "text-ink-soft";

  return <span className={`font-semibold ${tone}`}>{value}</span>;
}

export function StatusPill({ status }: { status?: string }) {
  const value = status ?? "N/A";
  const tone: Record<string, string> = {
    Excellent: "bg-sea/10 text-sea ring-sea/20",
    Good: "bg-sea/10 text-sea ring-sea/20",
    Average: "bg-mist text-ink ring-line",
    Busy: "bg-warn/10 text-warn ring-warn/20",
    Completed: "bg-sea/10 text-sea ring-sea/20",
    Available: "bg-sea/10 text-sea ring-sea/20",
    "Not available": "bg-mist text-ink-soft ring-line",
  };
  const cls = tone[value] ?? "bg-mist text-ink ring-line";
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ring-inset ${cls}`}
    >
      {value}
    </span>
  );
}
