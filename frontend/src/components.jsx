import { useEffect, useId, useState } from "react";
import { api } from "./api";
import { addDays, fromISO, rangeLabel, toISO, weekStart, hours, PERIODS, periodLabel, periodRange, shiftPeriod, todayISO } from "./dates";

export function WeekNav({ start, onChange }) {
  const s = fromISO(start);
  const end = toISO(addDays(s, 6));
  const thisWeek = toISO(weekStart(new Date()));
  return (
    <div className="weeknav">
      <button onClick={() => onChange(toISO(addDays(s, -7)))} aria-label="Semana anterior">‹</button>
      <span>{rangeLabel(start, end)}</span>
      <button onClick={() => onChange(toISO(addDays(s, 7)))} aria-label="Semana siguiente">›</button>
      {start !== thisWeek && <button className="link" onClick={() => onChange(thisWeek)}>Esta semana</button>}
    </div>
  );
}

/** Segmented Semana/Quincena/Mes + prev/next. `extra` adds more segments (e.g. a custom range). */
export function PeriodNav({ kind, onKind, anchor, onAnchor, kinds = ["week", "quincena", "month"], extra }) {
  const today = todayISO();
  const { start, end } = kind in PERIODS ? periodRange(kind, anchor) : {};
  const isCurrent = start && today >= start && today <= end;
  return (
    <div className="toolbar">
      <div className="segmented">
        {kinds.map((k) => <button key={k} type="button" className={kind === k ? "on" : ""} onClick={() => onKind(k)}>{PERIODS[k]}</button>)}
        {extra && Object.entries(extra).map(([k, label]) => <button key={k} type="button" className={kind === k ? "on" : ""} onClick={() => onKind(k)}>{label}</button>)}
      </div>
      {kind in PERIODS && (
        <div className="weeknav">
          <button type="button" onClick={() => onAnchor(shiftPeriod(kind, anchor, -1))} aria-label="Anterior">‹</button>
          <span>{periodLabel(kind, anchor)}</span>
          <button type="button" onClick={() => onAnchor(shiftPeriod(kind, anchor, 1))} aria-label="Siguiente">›</button>
          {!isCurrent && <button type="button" className="link" onClick={() => onAnchor(today)}>Hoy</button>}
        </div>
      )}
    </div>
  );
}

const STATUS = { pending: "Pendiente", approved: "Aprobada", rejected: "Rechazada", mixed: "Mixto" };
export const StatusChip = ({ status }) => <span className={`chip ${status}`}>{STATUS[status]}</span>;

export function ProgressCard({ p }) {
  const target = Number(p.target_hours) || 1;
  const a = Math.min(100, (Number(p.approved_hours) / target) * 100);
  const pend = Math.min(100 - a, (Number(p.pending_hours) / target) * 100);
  const done = Number(p.approved_hours) + Number(p.pending_hours);
  return (
    <div className="card progress">
      <div className="progress-head">
        <strong>{p.name}</strong>
        <span><b>{hours(done)}</b> / {hours(p.target_hours)} h</span>
      </div>
      <div className="bar">
        <div className="bar-approved" style={{ width: `${a}%` }} />
        <div className="bar-pending" style={{ width: `${pend}%` }} />
      </div>
      <div className="progress-legend muted">
        <span><i className="dot approved" /> {hours(p.approved_hours)} aprobadas</span>
        {Number(p.pending_hours) > 0 && <span><i className="dot pending" /> {hours(p.pending_hours)} pendientes</span>}
        <span>Faltan {hours(p.remaining_hours)} h</span>
      </div>
    </div>
  );
}

export const CommitLink = ({ repo, sha }) => (sha ? (
  <div className="small">
    <a href={`https://github.com/${repo}/commit/${sha}`} target="_blank" rel="noreferrer">{repo.split("/")[1]}@{sha.slice(0, 7)}</a>
  </div>
) : null);

/** Repo select + commit input with recent commits as suggestions. Renders nothing if GitHub is off. */
export function CommitFields({ github, repo, commit, onChange, required }) {
  const [commits, setCommits] = useState([]);
  const [error, setError] = useState("");
  const listId = useId();

  useEffect(() => {
    setCommits([]); setError("");
    if (!repo) return undefined;
    let stale = false;
    api("/github/commits", { params: { repo } })
      .then((c) => { if (!stale) setCommits(c); })
      .catch((e) => { if (!stale) setError(e.message); });
    return () => { stale = true; };
  }, [repo]);

  if (!github.enabled) return null;
  return (
    <div className="commit-row">
      <label>Repo de git
        <select value={repo} onChange={(e) => onChange({ repo: e.target.value, commit: "" })} required={required}>
          <option value="">Elige…</option>
          {github.repos.map((r) => <option key={r} value={r}>{r.split("/")[1]}</option>)}
        </select>
      </label>
      <label>Commit
        <input list={listId} value={commit} onChange={(e) => onChange({ repo, commit: e.target.value })}
          required={required || !!repo} maxLength={300} placeholder="Elige uno reciente o pega el hash / URL" />
        <datalist id={listId}>
          {commits.map((c) => <option key={c.sha} value={c.sha}>{`${c.date.slice(0, 10)} · ${c.message}`}</option>)}
        </datalist>
      </label>
      {error && <div className="warn-text small">{error}</div>}
    </div>
  );
}

export const ErrorBox = ({ error }) => (error ? <div className="error">{error}</div> : null);
