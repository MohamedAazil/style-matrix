const DATE_FORMAT = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", year: "numeric" });
export const formatDate = (iso: string | null | undefined) => (iso ? DATE_FORMAT.format(new Date(iso)) : "");
