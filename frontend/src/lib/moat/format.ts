const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function formatMoney(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined) return "—";
  return value.toLocaleString(undefined, { style: "currency", currency: "USD", minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function formatNumber(value: number, digits = 0): string {
  return value.toLocaleString(undefined, { maximumFractionDigits: digits, minimumFractionDigits: 0 });
}

export function formatPercent(rate: number, digits = 0): string {
  return `${(rate * 100).toFixed(digits)}%`;
}

export function formatLitres(litres: number): string {
  if (litres >= 10000) return `${formatNumber(litres / 1000, 1)}k L`;
  return `${formatNumber(litres)} L`;
}

// "2026-03" -> "Mar"; with year -> "Mar 2026"
export function monthLabel(key: string, withYear = false): string {
  const [year, month] = key.split("-");
  const name = MONTHS[Number(month) - 1] ?? key;
  return withYear ? `${name} ${year}` : name;
}

export function shortDate(iso: string | null | undefined): string {
  if (!iso) return "Never";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

export function relativeTime(iso: string | null | undefined): string {
  if (!iso) return "Never";
  const date = new Date(iso);
  const seconds = Math.round((Date.now() - date.getTime()) / 1000);
  if (Number.isNaN(seconds)) return "—";
  if (seconds < 60) return "Just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.round(hours / 24);
  if (days < 30) return `${days} d ago`;
  return shortDate(iso);
}

// Common clothing colour names to something a swatch can show
const COLORS: Record<string, string> = {
  black: "#111111", white: "#f5f5f4", "off white": "#f4f1ea", ivory: "#fffff0", cream: "#f3ead3", beige: "#d9c7a7",
  stone: "#bfb6a5", sand: "#d6c4a0", khaki: "#b6a77a", camel: "#c19a6b", tan: "#d2b48c", brown: "#7b4a2b",
  chocolate: "#4e2a1e", grey: "#8b8b8b", gray: "#8b8b8b", charcoal: "#36454f", silver: "#c0c0c0",
  navy: "#1f2a52", blue: "#2f6fd6", "light blue": "#9cc3ea", "sky blue": "#87ceeb", indigo: "#3b3f8f", denim: "#4f6d9a",
  teal: "#127a7a", turquoise: "#30c5c0", green: "#2e8b57", olive: "#6b7036", "dark green": "#1f4d2b", mint: "#a8e6cf",
  sage: "#9caf88", red: "#c62828", burgundy: "#7a1f2b", maroon: "#6d1a26", wine: "#6b1f33", pink: "#f2a7c3",
  "hot pink": "#ff4fa3", blush: "#e8b4b8", rose: "#d77a8f", coral: "#f27a5e", orange: "#f08a24", rust: "#b7410e",
  mustard: "#d4a017", yellow: "#f4d03f", gold: "#d4af37", purple: "#7b3fa0", lilac: "#c8a2c8", lavender: "#b7a6e0",
  multicolor: "conic-gradient(#f87171, #fbbf24, #34d399, #60a5fa, #a78bfa, #f87171)",
};

export function swatchColor(name: string): string | null {
  const key = name.trim().toLowerCase();
  if (COLORS[key]) return COLORS[key];
  const word = Object.keys(COLORS).find((known) => key.includes(known));
  return word ? COLORS[word] : null;
}

export const CHART_COLORS = { indigo: "#818cf8", emerald: "#34d399", rose: "#fb7185", amber: "#fbbf24" };
