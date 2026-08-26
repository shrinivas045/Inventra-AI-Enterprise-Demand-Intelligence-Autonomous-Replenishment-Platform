type SelectOption = { value: string; label: string };

type Props = {
  label: string;
  value: string;
  options: SelectOption[];
  onChange: (next: string) => void;
  placeholder?: string;
  className?: string;
};

export function SelectField({
  label,
  value,
  options,
  onChange,
  placeholder = "Select",
  className = "",
}: Props) {
  return (
    <label className={`flex flex-col gap-1 text-sm ${className}`}>
      <span className="font-medium text-ink-soft">{label}</span>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="rounded-md border border-line bg-fog px-3 py-2 text-sm font-medium text-ink shadow-sm transition focus:border-sea focus:outline-none focus:ring-2 focus:ring-sea/20"
      >
        <option value="" disabled>
          {placeholder}
        </option>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}

export type { SelectOption };
