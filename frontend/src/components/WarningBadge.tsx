import type { ExtractionWarning } from "../lib/api";

interface WarningBadgeProps {
  warning: ExtractionWarning;
}

const SEVERITY_STYLES: Record<string, string> = {
  error: "bg-red-50 border-red-200 text-red-800",
  warning: "bg-amber-50 border-amber-200 text-amber-800",
  info: "bg-blue-50 border-blue-200 text-blue-700",
};

const SEVERITY_LABEL: Record<string, string> = {
  error: "Error",
  warning: "Warning",
  info: "Info",
};

export function WarningBadge({ warning }: WarningBadgeProps) {
  const style = SEVERITY_STYLES[warning.severity] ?? SEVERITY_STYLES.info;
  const label = SEVERITY_LABEL[warning.severity] ?? warning.severity;
  return (
    <div className={`rounded border px-3 py-2 text-sm ${style}`}>
      <span className="font-semibold">{label}: </span>
      {warning.message}
    </div>
  );
}
