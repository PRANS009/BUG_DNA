import type { Severity } from "@/types/bugdna";

const STYLES: Record<Severity, string> = {
  critical: "bg-[#EF4444]/15 text-[#EF4444] border-[#EF4444]/40",
  high: "bg-[#F59E0B]/15 text-[#F59E0B] border-[#F59E0B]/40",
  medium: "bg-[#22D3EE]/15 text-[#22D3EE] border-[#22D3EE]/40",
  low: "bg-[#7C5CFC]/15 text-[#7C5CFC] border-[#7C5CFC]/40",
  informational: "bg-slate-700/40 text-slate-300 border-slate-600",
};

export function SeverityBadge({ severity }: { severity: Severity }) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${STYLES[severity]}`}
    >
      {severity}
    </span>
  );
}
