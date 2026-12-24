import { CHART_COLORS } from "@/lib/moat/format";

// Daily request bars with the failed share stacked on top
export function UsageChart({ daily, ariaLabel }: { daily: { date: string; requests: number; errors: number }[]; ariaLabel: string }) {
  const width = 640;
  const height = 160;
  const padding = { top: 10, right: 8, bottom: 22, left: 32 };
  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;
  const peak = Math.max(1, ...daily.map((day) => day.requests));
  const max = peak <= 5 ? 5 : Math.ceil(peak / 5) * 5;
  const slot = plotWidth / Math.max(daily.length, 1);
  const barWidth = Math.max(Math.min(slot * 0.7, 18), 2);
  const labelEvery = Math.ceil(daily.length / 6);

  return (
    <figure className="w-full">
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={ariaLabel} className="h-auto w-full">
        {[0, 0.5, 1].map((tick) => {
          const y = padding.top + plotHeight - tick * plotHeight;
          return (
            <g key={tick}>
              <line x1={padding.left} x2={width - padding.right} y1={y} y2={y} stroke="rgba(148,163,184,0.15)" />
              <text x={padding.left - 6} y={y + 4} textAnchor="end" fontSize="10" fill="rgba(161,161,170,0.9)">
                {Math.round(max * tick)}
              </text>
            </g>
          );
        })}
        {daily.map((day, index) => {
          const x = padding.left + slot * index + (slot - barWidth) / 2;
          const okHeight = ((day.requests - day.errors) / max) * plotHeight;
          const errorHeight = (day.errors / max) * plotHeight;
          const base = padding.top + plotHeight;
          const label = new Date(`${day.date}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
          return (
            <g key={day.date}>
              <title>{`${label}: ${day.requests} requests, ${day.errors} failed`}</title>
              <rect x={x} y={base - okHeight} width={barWidth} height={okHeight} rx={2} fill={CHART_COLORS.indigo} />
              {day.errors > 0 && (
                <rect x={x} y={base - okHeight - errorHeight} width={barWidth} height={errorHeight} rx={2} fill={CHART_COLORS.rose} />
              )}
              {index % labelEvery === 0 && (
                <text x={x + barWidth / 2} y={height - 6} textAnchor="middle" fontSize="10" fill="rgba(161,161,170,0.9)">{label}</text>
              )}
            </g>
          );
        })}
      </svg>
      <figcaption className="mt-2 flex gap-4 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: CHART_COLORS.indigo }} />Successful</span>
        <span className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: CHART_COLORS.rose }} />Failed</span>
      </figcaption>
    </figure>
  );
}
