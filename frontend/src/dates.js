export const toISO = (d) => {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
};

export const fromISO = (s) => {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d);
};

export const addDays = (d, n) => {
  const c = new Date(d);
  c.setDate(c.getDate() + n);
  return c;
};

/** Monday of the week that contains d. */
export const weekStart = (d) => addDays(d, -((d.getDay() + 6) % 7));

export const todayISO = () => toISO(new Date());

const fmt = new Intl.DateTimeFormat("es-MX", { day: "numeric", month: "short" });
const fmtDay = new Intl.DateTimeFormat("es-MX", { weekday: "short", day: "numeric", month: "short" });

export const rangeLabel = (start, end) => `${fmt.format(fromISO(start))} – ${fmt.format(fromISO(end))}`;
export const dayLabel = (iso) => fmtDay.format(fromISO(iso));

export const hours = (n) => Number(n).toFixed(2).replace(/\.00$/, "");
export const money = (n, cur) =>
  new Intl.NumberFormat("es-MX", { style: "currency", currency: cur }).format(Number(n));

/* ---- Periods: week (Mon–Sun), quincena (1–15 / 16–end), month ---- */
export const PERIODS = { week: "Semana", quincena: "Quincena", month: "Mes" };

export function periodRange(kind, anchorISO) {
  const d = fromISO(anchorISO);
  if (kind === "week") {
    const s = weekStart(d);
    return { start: toISO(s), end: toISO(addDays(s, 6)) };
  }
  const y = d.getFullYear(), m = d.getMonth();
  const last = new Date(y, m + 1, 0).getDate();
  if (kind === "quincena") {
    return d.getDate() <= 15
      ? { start: toISO(new Date(y, m, 1)), end: toISO(new Date(y, m, 15)) }
      : { start: toISO(new Date(y, m, 16)), end: toISO(new Date(y, m, last)) };
  }
  return { start: toISO(new Date(y, m, 1)), end: toISO(new Date(y, m, last)) };
}

/** Anchor date of the previous (dir = -1) or next (dir = 1) period. */
export function shiftPeriod(kind, anchorISO, dir) {
  const { start, end } = periodRange(kind, anchorISO);
  return dir < 0 ? toISO(addDays(fromISO(start), -1)) : toISO(addDays(fromISO(end), 1));
}

const fmtMonth = new Intl.DateTimeFormat("es-MX", { month: "long", year: "numeric" });
export function periodLabel(kind, anchorISO) {
  const { start, end } = periodRange(kind, anchorISO);
  if (kind === "month") {
    const s = fmtMonth.format(fromISO(start));
    return s.charAt(0).toUpperCase() + s.slice(1);
  }
  return rangeLabel(start, end);
}

/* ---- Range entry helpers (mirror the backend's split) ---- */
export const WEEKDAYS = ["Lu", "Ma", "Mi", "Ju", "Vi", "Sá", "Do"];

/** Dates in [start, end] whose weekday (0 = Monday) is selected. */
export function daysInRange(start, end, weekdays) {
  if (!start || !end || end < start) return [];
  const out = [];
  for (let d = fromISO(start); toISO(d) <= end; d = addDays(d, 1)) {
    if (weekdays.includes((d.getDay() + 6) % 7)) out.push(toISO(d));
    if (out.length > 62) break;
  }
  return out;
}

export function splitHours(total, n) {
  const t = Number(total);
  if (!(t > 0) || n < 1) return [];
  const quarter = Number.isInteger(Math.round(t * 400) / 100);
  const step = quarter ? 0.25 : 0.01;
  const units = Math.round(t / step);
  const base = Math.floor(units / n), rem = units % n;
  return Array.from({ length: n }, (_, i) => (base + (i < rem ? 1 : 0)) * step);
}

/** Group entries that came from the same range into one row. Keeps the original order. */
export function groupEntries(entries) {
  const out = [];
  const byBatch = new Map();
  for (const e of entries) {
    if (!e.batch_id) { out.push({ key: `e${e.id}`, single: e, entries: [e] }); continue; }
    let g = byBatch.get(e.batch_id);
    if (!g) { g = { key: `b${e.batch_id}`, batch_id: e.batch_id, entries: [] }; byBatch.set(e.batch_id, g); out.push(g); }
    g.entries.push(e);
  }
  for (const g of out) {
    if (g.single) continue;
    g.entries.sort((a, b) => (a.work_date < b.work_date ? -1 : 1));
    const f = g.entries[0];
    g.start = f.work_date;
    g.end = g.entries[g.entries.length - 1].work_date;
    g.hours = g.entries.reduce((s, e) => s + Number(e.hours), 0);
    g.project_name = f.project_name;
    g.user_name = f.user_name;
    g.description = f.description;
    const st = new Set(g.entries.map((e) => e.status));
    g.status = st.size === 1 ? f.status : "mixed";
    g.rejection_reason = g.entries.find((e) => e.rejection_reason)?.rejection_reason;
  }
  return out;
}
