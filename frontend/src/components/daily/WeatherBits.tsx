import { CONDITION_LABELS, formatTemp, weekdayShort, shortDate } from "@/lib/daily/format";
import type { DailyWeather, DailyWeatherNow } from "@/lib/daily/types";
import { cn } from "@/lib/utils";
import { Cloud, CloudRain, Droplets, Snowflake, Sun } from "lucide-react";

function ConditionIcon({ condition, className }: { condition: string; className?: string }) {
  if (condition === "clear") return <Sun className={className} aria-hidden="true" />;
  if (condition === "rain") return <CloudRain className={className} aria-hidden="true" />;
  if (condition === "snow") return <Snowflake className={className} aria-hidden="true" />;
  return <Cloud className={className} aria-hidden="true" />;
}

export function WeatherChip({ weather, className }: { weather: DailyWeatherNow; className?: string }) {
  return (
    <span
      className={cn("inline-flex items-center gap-1.5 rounded-full border bg-card/70 px-3 py-1 text-sm", className)}
      aria-label={`Weather: ${formatTemp(weather.temperature)} ${CONDITION_LABELS[weather.condition] ?? weather.condition}`}
    >
      <ConditionIcon condition={weather.condition} className="size-4 text-warning" />
      <span className="font-semibold tabular-nums">{formatTemp(weather.temperature)}C</span>
      <span className="text-muted-foreground">{CONDITION_LABELS[weather.condition] ?? weather.condition}</span>
      {weather.location_name && <span className="hidden sm:inline text-muted-foreground">· {weather.location_name}</span>}
    </span>
  );
}

export function DayWeather({ weather, compact = false }: { weather: DailyWeather; compact?: boolean }) {
  return (
    <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
      <ConditionIcon condition={weather.condition} className="size-3.5 text-warning" />
      <span className="tabular-nums">{formatTemp(weather.temp_max)} / {formatTemp(weather.temp_min)}</span>
      {!compact && weather.precipitation_probability !== null && weather.precipitation_probability >= 30 && (
        <span className="inline-flex items-center gap-0.5 text-info">
          <Droplets className="size-3" />{weather.precipitation_probability}%
        </span>
      )}
    </span>
  );
}

// Horizontally scrolling forecast cards
export function ForecastStrip({ forecast }: { forecast: DailyWeather[] }) {
  return (
    <ol className="flex gap-2 overflow-x-auto pb-2 -mx-1 px-1 snap-x" aria-label="Forecast">
      {forecast.map((day) => {
        return (
          <li
            key={day.date}
            className="snap-start shrink-0 w-20 rounded-xl border bg-card px-2 py-3 text-center"
            aria-label={`${shortDate(day.date)}: ${CONDITION_LABELS[day.condition] ?? day.condition}, high ${formatTemp(day.temp_max)}, low ${formatTemp(day.temp_min)}`}
          >
            <p className="text-xs font-medium">{weekdayShort(day.date)}</p>
            <p className="text-[11px] text-muted-foreground">{shortDate(day.date)}</p>
            <ConditionIcon condition={day.condition} className="mx-auto my-2 size-6 text-warning" />
            <p className="text-sm font-semibold tabular-nums">{formatTemp(day.temp_max)}</p>
            <p className="text-xs text-muted-foreground tabular-nums">{formatTemp(day.temp_min)}</p>
            {day.precipitation_probability !== null && day.precipitation_probability >= 30 && (
              <p className="mt-1 inline-flex items-center gap-0.5 text-[11px] text-info">
                <Droplets className="size-3" />{day.precipitation_probability}%
              </p>
            )}
          </li>
        );
      })}
    </ol>
  );
}
