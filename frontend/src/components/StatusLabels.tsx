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
