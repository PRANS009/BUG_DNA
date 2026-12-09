import {
  AlertCircle,
  AlertTriangle,
  Info,
  ShieldAlert,
} from "lucide-react";
import type { Severity } from "@/types/bugdna";

const CONFIG: Record<
  Severity,
  { style: string; Icon: React.ComponentType<{ className?: string }> }
> = {
  critical: {
    style: "bg-[#EF4444]/15 text-red-800 border-[#EF4444]/40",
    Icon: ShieldAlert,
  },
  high: {
    style: "bg-[#F59E0B]/15 text-amber-800 border-[#F59E0B]/40",
    Icon: AlertTriangle,
  },
  medium: {
    style: "bg-[#22D3EE]/15 text-cyan-800 border-[#22D3EE]/40",
    Icon: AlertCircle,
  },
  low: {
    style: "bg-[#7C5CFC]/15 text-violet-ink border-[#7C5CFC]/40",
    Icon: Info,
  },
  informational: {
    style: "bg-slate-200/40 text-slate-700 border-slate-400",
    Icon: Info,
  },
};

export function SeverityBadge({ severity }: { severity: Severity }) {
  const { style, Icon } = CONFIG[severity] ?? CONFIG.informational;
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${style}`}
    >
      <Icon className="h-3 w-3" aria-hidden="true" />
      <span>{severity}</span>
    </span>
  );
}
