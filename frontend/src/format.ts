export const locale = "en-US";
const date = new Intl.DateTimeFormat(locale, { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
const month = new Intl.DateTimeFormat(locale, { month: "short", timeZone: "UTC" });

export const dash = "–";
export const scaleLabels = { "1": "Units", "1000": "K", "1000000": "M", "1000000000": "B" } as const;

export function numberFormatter(options?: Intl.NumberFormatOptions) {
  return new Intl.NumberFormat(locale, options);
}

export function formatNumber(value: number, options?: Intl.NumberFormatOptions) {
  return numberFormatter(options).format(value);
}

export function formatCompact(value: number, digits = 2) {
  return formatNumber(value, { notation: "compact", maximumFractionDigits: digits });
}

export function formatPercent(points: number, digits = 2) {
  return formatNumber(points / 100, { style: "percent", maximumFractionDigits: digits });
}

export function formatDate(value: string | number | undefined | null) {
  if (value == null || value === "") return "";
  const day = new Date(value);
  return Number.isNaN(day.getTime()) ? String(value) : date.format(day);
}

export function formatPeriod(value: string) {
  return /^\d{4}-\d{2}-\d{2}$/.test(value) ? formatDate(value) : value;
}

export function formatMonthYear(value: string) {
  return `${month.format(new Date(value))} '${value.slice(2, 4)}`;
}
