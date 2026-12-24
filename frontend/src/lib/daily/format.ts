import type { Condition } from "./types";

export const capitalize = (text: string) => (text ? text[0].toUpperCase() + text.slice(1) : text);

export const CONDITION_LABELS: Record<Condition, string> = {
  clear: "Clear",
  cloudy: "Cloudy",
  rain: "Rain",
  snow: "Snow",
};

export const formatTemp = (value: number | null | undefined) =>
  value === null || value === undefined ? "–" : `${Math.round(value)}°`;

// "YYYY-MM-DD" as a local calendar date (new Date("YYYY-MM-DD") would be UTC midnight)
export function parseDate(value: string): Date {
  const [year, month, day] = value.slice(0, 10).split("-").map(Number);
  return new Date(year, (month || 1) - 1, day || 1);
}

export function localDateKey(date: Date): string {
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${date.getFullYear()}-${month}-${day}`;
}

// All-day events keep their calendar date wherever the user is
export function eventDateKey(startsAt: string, allDay: boolean): string {
  return allDay ? startsAt.slice(0, 10) : localDateKey(new Date(startsAt));
}

export function dayLabel(key: string, today = new Date()): string {
  const date = parseDate(key);
  const todayKey = localDateKey(today);
  const tomorrow = new Date(today);
  tomorrow.setDate(today.getDate() + 1);
  if (key === todayKey) return "Today";
  if (key === localDateKey(tomorrow)) return "Tomorrow";
  return date.toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" });
}

export const shortDate = (value: string) =>
  parseDate(value).toLocaleDateString(undefined, { month: "short", day: "numeric" });

export const weekdayShort = (value: string) => parseDate(value).toLocaleDateString(undefined, { weekday: "short" });

export function dateRange(start: string, end: string): string {
  const startDate = parseDate(start);
  const endDate = parseDate(end);
  const sameYear = startDate.getFullYear() === endDate.getFullYear();
  const startText = startDate.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    ...(!sameYear && { year: "numeric" }),
  });
  const endText = endDate.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
  return start === end ? endText : `${startText} – ${endText}`;
}

export const timeOf = (iso: string) =>
  new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });

export function eventTime(startsAt: string, endsAt: string | null, allDay: boolean): string {
  if (allDay) return "All day";
  return endsAt ? `${timeOf(startsAt)} – ${timeOf(endsAt)}` : timeOf(startsAt);
}

export function relativeTime(iso: string, now = Date.now()): string {
  const seconds = Math.round((now - new Date(iso).getTime()) / 1000);
  if (seconds < 60) return "Just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.round(hours / 24);
  if (days < 7) return `${days} d ago`;
  return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export const plural = (count: number, one: string, many = `${one}s`) => `${count} ${count === 1 ? one : many}`;
