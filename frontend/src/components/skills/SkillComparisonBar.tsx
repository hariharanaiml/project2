interface SkillComparisonBarProps {
  label: string;
  current: number | null;
  target: number;
  currentLabel: string;
  targetLabel: string;
  status?: "met" | "gap" | "unknown";
}

function toPercent(value: number) {
  return Math.max(0, Math.min(100, (value / 5) * 100));
}

export function SkillComparisonBar({ label, current, target, currentLabel, targetLabel, status }: SkillComparisonBarProps) {
  const progress = current === null ? 0 : toPercent(current);
  const targetPosition = toPercent(target);
  const fillTone = status === "met" ? "bg-emerald-500" : "bg-primary";
  const accessibleSummary = current === null
    ? `${label}: no current proficiency evidence. Target ${targetLabel}, level ${target} of 5.`
    : `${label}: current proficiency ${currentLabel}, level ${current.toFixed(1)} of 5. Target ${targetLabel}, level ${target} of 5.`;

  return (
    <div>
      <div role="img" aria-label={accessibleSummary} className="relative h-2.5 rounded-full bg-secondary">
        {current !== null && <div className={`h-full rounded-full transition-[width] duration-300 ${fillTone}`} style={{ width: `${progress}%` }} />}
        <span aria-hidden="true" className="absolute -top-1 -bottom-1 w-0.5 rounded-full bg-amber-500" style={{ left: `calc(${targetPosition}% - 1px)` }} />
      </div>
      <div className="mt-1.5 flex items-center justify-between gap-3 text-[10px] text-muted-foreground">
        <span>{current === null ? "Current: no evidence" : `Current: ${currentLabel}`}</span>
        <span className="shrink-0">Target: {targetLabel}</span>
      </div>
    </div>
  );
}
