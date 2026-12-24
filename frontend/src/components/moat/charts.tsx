// Small dependency-free SVG charts for the Impact, Taste and Developers pages
import { CHART_COLORS } from "@/lib/moat/format";
import { cn } from "@/lib/utils";

const { indigo: INDIGO, emerald: EMERALD, rose: ROSE } = CHART_COLORS;
const GRID = "rgba(148, 163, 184, 0.15)";
const AXIS_TEXT = "rgba(161, 161, 170, 0.9)";

function niceMax(value: number): number {
  if (value <= 0) return 1;
  const magnitude = 10 ** Math.floor(Math.log10(value));
  const steps = [1, 2, 2.5, 5, 10];
  const step = steps.find((candidate) => candidate * magnitude >= value) ?? 10;
  return step * magnitude;
}

export interface TrendPoint {
  label: string;
  fullLabel?: string;
  bars: number[];
  line?: number;
}

// Grouped bars (e.g. wears and rewears) with an optional line on its own scale (e.g. CO2e)
export function TrendChart({
  points,
  barLabels,
  barColors = [INDIGO, EMERALD],
  lineLabel,
  lineUnit = "",
  height = 220,
  ariaLabel,
}: {
  points: TrendPoint[];
  barLabels: string[];
  barColors?: string[];
  lineLabel?: string;
  lineUnit?: string;
  height?: number;
  ariaLabel: string;
}) {
  const width = 640;
  const padding = { top: 16, right: lineLabel ? 44 : 12, bottom: 28, left: 36 };
  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;
  const barMax = niceMax(Math.max(0, ...points.flatMap((point) => point.bars)));
  const lineMax = niceMax(Math.max(0, ...points.map((point) => point.line ?? 0)));
  const slot = plotWidth / Math.max(points.length, 1);
  const groupWidth = Math.min(slot * 0.7, 40);
  const barWidth = groupWidth / Math.max(barLabels.length, 1);
  const ticks = [0, 0.25, 0.5, 0.75, 1];
  const labelEvery = points.length > 12 ? Math.ceil(points.length / 12) : 1;

  const linePath = lineLabel
    ? points
        .map((point, index) => {
          const x = padding.left + slot * index + slot / 2;
          const y = padding.top + plotHeight - ((point.line ?? 0) / lineMax) * plotHeight;
          return `${index === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
        })
        .join(" ")
    : "";

  return (
    <figure className="w-full">
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={ariaLabel} className="w-full h-auto">
        {ticks.map((tick) => {
          const y = padding.top + plotHeight - tick * plotHeight;
          return (
            <g key={tick}>
              <line x1={padding.left} x2={width - padding.right} y1={y} y2={y} stroke={GRID} />
              <text x={padding.left - 6} y={y + 4} textAnchor="end" fontSize="10" fill={AXIS_TEXT}>
                {Math.round(barMax * tick)}
              </text>
              {lineLabel && (
                <text x={width - padding.right + 6} y={y + 4} fontSize="10" fill={ROSE}>
                  {+(lineMax * tick).toFixed(1)}
                </text>
              )}
            </g>
          );
        })}
        {points.map((point, index) => {
          const groupX = padding.left + slot * index + (slot - groupWidth) / 2;
          return (
            <g key={point.label + index}>
              {point.bars.map((value, barIndex) => {
                const barHeight = (value / barMax) * plotHeight;
                return (
                  <rect
                    key={barIndex}
                    x={groupX + barIndex * barWidth + 1}
                    y={padding.top + plotHeight - barHeight}
                    width={Math.max(barWidth - 2, 1)}
                    height={Math.max(barHeight, value > 0 ? 1.5 : 0)}
                    rx={2}
                    fill={barColors[barIndex % barColors.length]}
                  >
                    <title>{`${point.fullLabel ?? point.label}: ${value} ${barLabels[barIndex]?.toLowerCase() ?? ""}`}</title>
                  </rect>
                );
              })}
              {index % labelEvery === 0 && (
                <text
                  x={padding.left + slot * index + slot / 2}
                  y={height - 8}
                  textAnchor="middle"
                  fontSize="10"
                  fill={AXIS_TEXT}
                >
                  {point.label}
                </text>
              )}
            </g>
          );
        })}
        {lineLabel && (
          <>
            <path d={linePath} fill="none" stroke={ROSE} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
            {points.map((point, index) => (
              <circle
                key={index}
                cx={padding.left + slot * index + slot / 2}
                cy={padding.top + plotHeight - ((point.line ?? 0) / lineMax) * plotHeight}
                r={3}
                fill={ROSE}
              >
                <title>{`${point.fullLabel ?? point.label}: ${point.line ?? 0}${lineUnit} ${lineLabel.toLowerCase()}`}</title>
              </circle>
            ))}
          </>
        )}
      </svg>
      <figcaption className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
        {barLabels.map((label, index) => (
          <span key={label} className="inline-flex items-center gap-1.5">
            <span className="size-2.5 rounded-sm" style={{ background: barColors[index % barColors.length] }} />
            {label}
          </span>
        ))}
        {lineLabel && (
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-3 rounded" style={{ background: ROSE }} />
            {lineLabel} (right axis)
          </span>
        )}
      </figcaption>
    </figure>
  );
}

// Thin line with a soft fill, for small cards
export function Sparkline({ values, ariaLabel, color = EMERALD, className }: {
  values: number[];
  ariaLabel: string;
  color?: string;
  className?: string;
}) {
  const width = 200;
  const height = 48;
  const max = Math.max(...values, 0) || 1;
  const step = width / Math.max(values.length - 1, 1);
  const coords = values.map((value, index) => [index * step, height - 4 - (value / max) * (height - 8)]);
  const line = coords.map(([x, y], index) => `${index === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const area = coords.length ? `${line} L${width},${height} L0,${height} Z` : "";
  const gradientId = `spark-${color.replace("#", "")}`;
  return (
    <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" role="img" aria-label={ariaLabel} className={cn("w-full h-12", className)}>
      <defs>
        <linearGradient id={gradientId} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity="0.35" />
          <stop offset="100%" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      {area && <path d={area} fill={`url(#${gradientId})`} />}
      {line && <path d={line} fill="none" stroke={color} strokeWidth={2} vectorEffect="non-scaling-stroke" />}
    </svg>
  );
}

// Ring meter for a 0-1 value
export function RingMeter({ value, label, sublabel, color = EMERALD, size = 120 }: {
  value: number;
  label: string;
  sublabel?: string;
  color?: string;
  size?: number;
}) {
  const clamped = Math.max(0, Math.min(value, 1));
  const radius = 42;
  const circumference = 2 * Math.PI * radius;
  return (
    <div className="relative inline-grid place-items-center" style={{ width: size, height: size }}>
      <svg viewBox="0 0 100 100" role="img" aria-label={`${label}: ${Math.round(clamped * 100)}%`} className="size-full -rotate-90">
        <circle cx="50" cy="50" r={radius} fill="none" stroke={GRID} strokeWidth="10" />
        <circle
          cx="50"
          cy="50"
          r={radius}
          fill="none"
          stroke={color}
          strokeWidth="10"
          strokeLinecap="round"
          strokeDasharray={`${clamped * circumference} ${circumference}`}
          className="transition-[stroke-dasharray] duration-700"
        />
      </svg>
      <div className="absolute inset-0 grid place-items-center text-center">
        <div>
          <div className="text-2xl font-bold tabular-nums">{Math.round(clamped * 100)}%</div>
          {sublabel && <div className="text-[10px] uppercase tracking-wide text-muted-foreground">{sublabel}</div>}
        </div>
      </div>
    </div>
  );
}

// One row of a diverging bar chart, value in [-1, 1]
export function DivergingBar({ label, value, hint }: { label: string; value: number; hint?: string }) {
  const clamped = Math.max(-1, Math.min(value, 1));
  const share = Math.abs(clamped) * 50;
  const positive = clamped >= 0;
  return (
    <div className="grid grid-cols-[minmax(0,7rem)_1fr_3rem] items-center gap-3 text-sm">
      <span className="truncate" title={hint ?? label}>{label}</span>
      <div
        className="relative h-2.5 rounded-full bg-muted"
        role="meter"
        aria-label={`${label} affinity`}
        aria-valuemin={-100}
        aria-valuemax={100}
        aria-valuenow={Math.round(clamped * 100)}
      >
        <span className="absolute left-1/2 top-[-3px] h-4 w-px bg-border" />
        <span
          className={cn("absolute top-0 h-full rounded-full", positive ? "bg-emerald-400" : "bg-rose-400")}
          style={positive ? { left: "50%", width: `${share}%` } : { right: "50%", width: `${share}%` }}
        />
      </div>
      <span className={cn("text-right text-xs tabular-nums", positive ? "text-success" : "text-highlight")}>
        {positive ? "+" : ""}{Math.round(clamped * 100)}
      </span>
    </div>
  );
}

// Horizontal proportion bar, e.g. a slot's share of all rewears
export function ShareBar({ value, max, color = INDIGO, label }: { value: number; max: number; color?: string; label: string }) {
  const width = max > 0 ? (value / max) * 100 : 0;
  return (
    <div className="h-2 w-full rounded-full bg-muted" role="img" aria-label={label}>
      <div className="h-full rounded-full transition-[width] duration-500" style={{ width: `${width}%`, background: color }} />
    </div>
  );
}

