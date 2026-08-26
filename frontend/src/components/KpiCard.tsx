type Props = {
  label: string;
  value: string | number | null | undefined;
  hint?: string;
  tone?: "default" | "success" | "warn" | "alert";
};

function toneClasses(tone: NonNullable<Props["tone"]>) {
  switch (tone) {
    case "success":
      return "ring-sea/15";
    case "warn":
      return "ring-warn/15";
    case "alert":
      return "ring-alert/15";
    default:
      return "ring-line";
  }
}

export function KpiCard({ label, value, hint, tone = "default" }: Props) {
  const display = value === undefined || value === null || value === "" ? "N/A" : String(value);
  return (
    <div
      className={`rounded-lg border border-line bg-fog/80 p-4 shadow-sm ring-1 ring-inset ${toneClasses(tone)}`}
    >
      <p className="text-xs font-medium uppercase tracking-[0.14em] text-ink-soft/80">
        {label}
      </p>
      <p className="mt-2 font-display text-2xl font-bold text-ink md:text-3xl">
        {display}
      </p>
      {hint ? <p className="mt-1 text-xs text-ink-soft">{hint}</p> : null}
    </div>
  );
}
