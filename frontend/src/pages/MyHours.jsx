import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { CommitFields, CommitLink, ErrorBox, PeriodNav, ProgressCard, StatusChip } from "../components";
import {
  addDays, dayLabel, daysInRange, fromISO, groupEntries, hours, periodRange, rangeLabel,
  splitHours, toISO, todayISO, WEEKDAYS,
} from "../dates";

const EMPTY_DAY = { project_id: "", work_date: todayISO(), hours: "", description: "", repo: "", commit: "" };
const MON_SAT = [0, 1, 2, 3, 4, 5];

const minISO = (a, b) => (a < b ? a : b);

/** Quick ranges, never past today. */
function presets() {
  const t = todayISO();
  const yesterdayWeek = toISO(addDays(fromISO(periodRange("week", t).start), -1));
  const lastQ = toISO(addDays(fromISO(periodRange("quincena", t).start), -1));
  const mk = (r) => ({ start: r.start, end: minISO(r.end, t) });
  return [
    ["Esta semana", mk(periodRange("week", t))],
    ["Semana pasada", mk(periodRange("week", yesterdayWeek))],
    ["Esta quincena", mk(periodRange("quincena", t))],
    ["Quincena pasada", mk(periodRange("quincena", lastQ))],
  ];
}

function RangeForm({ projects, github, isAdmin, ownerId, onSaved, setError }) {
  const t = todayISO();
  const [f, setF] = useState({
    project_id: "", ...presets()[0][1], total_hours: "", weekdays: MON_SAT, description: "", repo: "", commit: "",
  });
  const [busy, setBusy] = useState(false);
  const days = useMemo(() => daysInRange(f.start, f.end, f.weekdays), [f.start, f.end, f.weekdays]);
  const parts = splitHours(f.total_hours, days.length);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const toggleDay = (i) => setF({
    ...f, weekdays: f.weekdays.includes(i) ? f.weekdays.filter((d) => d !== i) : [...f.weekdays, i].sort(),
  });

  let preview = <span className="muted">Escribe el total de horas y te digo cuánto queda por día.</span>;
  if (days.length === 0) preview = <span className="warn-text">No hay días seleccionados en ese rango.</span>;
  else if (parts.length) {
    const same = parts.every((p) => Math.abs(p - parts[0]) < 0.001);
    preview = (
      <span>
        <b>{hours(f.total_hours)} h</b> en <b>{days.length} {days.length === 1 ? "día" : "días"}</b> →{" "}
        {same ? <b>{hours(parts[0])} h por día</b> : <>entre <b>{hours(Math.min(...parts))}</b> y <b>{hours(Math.max(...parts))} h</b> por día</>}
        {parts[0] > 24 && <span className="warn-text"> · pasa de 24 h por día</span>}
      </span>
    );
  }

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      const rows = await api("/entries/batch", {
        method: "POST",
        body: { ...f, project_id: Number(f.project_id), total_hours: f.total_hours, user_id: ownerId },
      });
      setF({ ...f, total_hours: "", description: "", commit: "" });
      onSaved(f.start, rows.length);
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  };

  return (
    <form onSubmit={submit}>
      <div className="presets">
        {presets().map(([label, r]) => (
          <button type="button" key={label} className={f.start === r.start && f.end === r.end ? "on" : ""}
            onClick={() => setF({ ...f, ...r })}>{label}</button>
        ))}
      </div>
      <div className="grid-range">
        <label>Desde<input type="date" value={f.start} max={t} onChange={set("start")} required /></label>
        <label>Hasta<input type="date" value={f.end} min={f.start} max={t} onChange={set("end")} required /></label>
        <label>Proyecto
          <select value={f.project_id} onChange={set("project_id")} required>
            <option value="">Elige…</option>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
        <label>Total de horas<input type="number" step="0.25" min="0.25" max="744" value={f.total_hours} onChange={set("total_hours")} required placeholder="30" /></label>
      </div>
      <div className="weekday-row">
        <span className="muted small">Días que trabajaste:</span>
        {WEEKDAYS.map((d, i) => (
          <button type="button" key={d} className={`day ${f.weekdays.includes(i) ? "on" : ""}`} onClick={() => toggleDay(i)}>{d}</button>
        ))}
      </div>
      <label className="full">Descripción<input value={f.description} onChange={set("description")} maxLength={2000} placeholder="¿En qué trabajaste?" /></label>
      <CommitFields github={github} repo={f.repo} commit={f.commit} required={!isAdmin} onChange={(v) => setF({ ...f, ...v })} />
      <div className="range-preview">{preview}</div>
      {!isAdmin && <p className="muted small">Se crea un registro por día y todos quedan pendientes de aprobación.</p>}
      <div className="actions">
        <button className="primary" disabled={busy || !days.length || !parts.length || parts[0] > 24}>Registrar rango</button>
      </div>
    </form>
  );
}

export default function MyHours() {
  const { user } = useAuth();
  const isAdmin = user.role === "superadmin";
  const [kind, setKind] = useState("week");
  const [anchor, setAnchor] = useState(todayISO());
  const [projects, setProjects] = useState([]);
  const [github, setGithub] = useState({ enabled: false, repos: [] });
  const [entries, setEntries] = useState([]);
  const [progress, setProgress] = useState(null);
  const [mode, setMode] = useState("day");
  const [form, setForm] = useState(EMPTY_DAY);
  const [editingId, setEditingId] = useState(null);
  const [open, setOpen] = useState({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  // Superadmin can log hours on behalf of someone else; everyone else is always themselves.
  const [ownerId, setOwnerId] = useState(user.id);
  const [people, setPeople] = useState([]);
  const other = ownerId === user.id ? null : people.find((p) => p.id === ownerId);

  const { start, end } = periodRange(kind, anchor);
  // Drops slow responses for a person or period that is no longer on screen.
  const viewKey = `${ownerId}|${kind}|${start}`;
  const currentView = useRef(viewKey);
  currentView.current = viewKey;

  const load = useCallback(async () => {
    try {
      const [list, prog] = await Promise.all([
        api("/entries", { params: { start, end, user_id: ownerId } }),
        kind === "week" ? api("/reports/progress", { params: { week_of: start } }) : Promise.resolve(null),
      ]);
      if (currentView.current !== viewKey) return;
      setEntries(list);
      setProgress(prog ? prog.people.find((p) => p.user_id === ownerId) || null : null);
    } catch (e) { setError(e.message); }
  }, [start, end, kind, ownerId, viewKey]);

  useEffect(() => { api("/projects").then(setProjects).catch((e) => setError(e.message)); }, []);
  useEffect(() => { api("/github/repos").then(setGithub).catch((e) => setError(e.message)); }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!isAdmin) return;
    api("/users")
      .then((list) => setPeople(list.filter((u) => u.is_active && u.role !== "viewer")))
      .catch((e) => setError(e.message));
  }, [isAdmin]);

  const changeOwner = (id) => {
    setOwnerId(id);
    setEntries([]); setProgress(null); setOpen({});
    setEditingId(null); setForm(EMPTY_DAY);
    setError(""); setNotice("");
  };

  const groups = useMemo(() => groupEntries(entries), [entries]);
  const totals = useMemo(() => entries.reduce((acc, e) => {
    if (e.status !== "rejected") acc[e.status] += Number(e.hours);
    return acc;
  }, { approved: 0, pending: 0 }), [entries]);

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  const submitDay = async (e) => {
    e.preventDefault();
    setBusy(true); setError(""); setNotice("");
    const body = { ...form, project_id: Number(form.project_id) };
    try {
      if (editingId) await api(`/entries/${editingId}`, { method: "PATCH", body });
      else await api("/entries", { method: "POST", body: { ...body, user_id: ownerId } });
      setForm({ ...EMPTY_DAY, project_id: form.project_id, work_date: form.work_date, repo: form.repo });
      setEditingId(null);
      setAnchor(form.work_date);
      await load();
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  };

  const onRangeSaved = async (rangeStart, n) => {
    setNotice(`Listo: se registraron ${n} días.`);
    setAnchor(rangeStart);
    await load();
  };

  const edit = (en) => {
    setMode("day");
    setEditingId(en.id);
    setForm({ project_id: String(en.project_id), work_date: en.work_date, hours: String(Number(en.hours)), description: en.description, repo: en.repo || "", commit: en.commit_sha || "" });
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const remove = async (en) => {
    if (!window.confirm(`¿Borrar ${hours(en.hours)} h del ${dayLabel(en.work_date)}?`)) return;
    try { await api(`/entries/${en.id}`, { method: "DELETE" }); await load(); } catch (e) { setError(e.message); }
  };

  const removeBatch = async (g) => {
    if (!window.confirm("¿Borrar todo el rango? Se borran todos sus días, incluso los que caen fuera de este periodo.")) return;
    try { await api(`/entries/batch/${g.batch_id}`, { method: "DELETE" }); await load(); } catch (e) { setError(e.message); }
  };

  const canChange = (en) => isAdmin || en.status !== "approved";
  const periodName = { week: "la semana", quincena: "la quincena", month: "el mes" }[kind];

  const DayRow = ({ en, nested }) => (
    <tr className={nested ? "nested" : ""}>
      <td className="nowrap">{nested && <span className="muted">↳ </span>}{dayLabel(en.work_date)}</td>
      <td>{nested ? <span className="muted">{en.project_name}</span> : en.project_name}</td>
      <td className="num">{hours(en.hours)}</td>
      <td>
        {nested ? null : (en.description || <span className="muted">—</span>)}
        <CommitLink repo={en.repo} sha={en.commit_sha} />
        {en.status === "rejected" && en.rejection_reason && <div className="reject-reason">Motivo: {en.rejection_reason}</div>}
      </td>
      <td><StatusChip status={en.status} /></td>
      <td className="row-actions">
        {canChange(en) && <>
          <button className="link" onClick={() => edit(en)}>Editar</button>
          <button className="link danger" onClick={() => remove(en)}>Borrar</button>
        </>}
      </td>
    </tr>
  );

  return (
    <>
      <div className="page-head">
        <h1>{other ? `Horas de ${other.name}` : "Mis horas"}</h1>
        {isAdmin && people.length > 1 && (
          <label>Persona
            <select value={ownerId} onChange={(e) => changeOwner(Number(e.target.value))} disabled={busy}>
              {people.map((p) => <option key={p.id} value={p.id}>{p.id === user.id ? `${p.name} (yo)` : p.name}</option>)}
            </select>
          </label>
        )}
        <PeriodNav kind={kind} onKind={setKind} anchor={anchor} onAnchor={setAnchor} />
      </div>

      {progress ? <ProgressCard p={progress} /> : (
        <div className="card progress">
          <div className="progress-head">
            <strong>Total de {periodName}</strong>
            <span><b>{hours(totals.approved + totals.pending)}</b> h</span>
          </div>
          <div className="progress-legend muted">
            <span><i className="dot approved" /> {hours(totals.approved)} aprobadas</span>
            {totals.pending > 0 && <span><i className="dot pending" /> {hours(totals.pending)} pendientes</span>}
          </div>
        </div>
      )}

      <div className="card entry-form">
        <div className="card-head">
          <h2>{editingId ? "Editar registro" : "Registrar horas"}{other && ` de ${other.name}`}</h2>
          {!editingId && (
            <div className="segmented">
              <button type="button" className={mode === "day" ? "on" : ""} onClick={() => setMode("day")}>Un día</button>
              <button type="button" className={mode === "range" ? "on" : ""} onClick={() => setMode("range")}>Rango de fechas</button>
            </div>
          )}
        </div>
        {other && !editingId && <p className="muted small">Se guardan a nombre de {other.name} y quedan aprobadas al momento.</p>}
        {mode === "day" ? (
          <form onSubmit={submitDay}>
            {!isAdmin && !editingId && <p className="muted small">Tus horas quedan pendientes hasta que se aprueben.</p>}
            {!isAdmin && editingId && <p className="muted small">Al guardar, el registro vuelve a quedar pendiente de aprobación.</p>}
            <div className="grid4">
              <label>Fecha<input type="date" value={form.work_date} max={todayISO()} onChange={set("work_date")} required /></label>
              <label>Proyecto
                <select value={form.project_id} onChange={set("project_id")} required>
                  <option value="">Elige…</option>
                  {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </label>
              <label>Horas<input type="number" step="0.25" min="0.25" max="24" value={form.hours} onChange={set("hours")} required /></label>
              <label className="span2">Descripción<input value={form.description} onChange={set("description")} maxLength={2000} placeholder="¿Qué hiciste?" /></label>
            </div>
            <CommitFields github={github} repo={form.repo} commit={form.commit} required={!isAdmin} onChange={(v) => setForm({ ...form, ...v })} />
            <div className="actions">
              {editingId && <button type="button" onClick={() => { setEditingId(null); setForm(EMPTY_DAY); }}>Cancelar</button>}
              <button className="primary" disabled={busy}>{editingId ? "Guardar cambios" : "Agregar"}</button>
            </div>
          </form>
        ) : (
          <RangeForm key={ownerId} projects={projects} github={github} isAdmin={isAdmin} ownerId={ownerId} onSaved={onRangeSaved} setError={setError} />
        )}
        <ErrorBox error={error} />
        {notice && <div className="ok">{notice}</div>}
      </div>

      <div className="card">
        <h2>Registros de {periodName}</h2>
        {groups.length === 0 ? <p className="muted">Sin registros en este periodo.</p> : (
          <table>
            <thead><tr><th>Día</th><th>Proyecto</th><th className="num">Horas</th><th>Descripción</th><th>Estado</th><th /></tr></thead>
            <tbody>
              {groups.map((g) => g.single ? <DayRow key={g.key} en={g.single} /> : (
                <Fragment key={g.key}>
                  <tr className="batch-row">
                    <td className="nowrap">
                      <button className="link expander" onClick={() => setOpen({ ...open, [g.key]: !open[g.key] })}>{open[g.key] ? "▾" : "▸"}</button>
                      {g.start === g.end ? dayLabel(g.start) : rangeLabel(g.start, g.end)}
                      <div className="muted small">{new Set(g.entries.map((e) => e.work_date)).size} días</div>
                    </td>
                    <td>{g.project_name}</td>
                    <td className="num"><b>{hours(g.hours)}</b></td>
                    <td>
                      {g.description || <span className="muted">—</span>}
                      {g.rejection_reason && g.status !== "approved" && <div className="reject-reason">Motivo: {g.rejection_reason}</div>}
                    </td>
                    <td><StatusChip status={g.status} /></td>
                    <td className="row-actions">
                      {(isAdmin || g.entries.every((e) => e.status !== "approved")) && (
                        <button className="link danger" onClick={() => removeBatch(g)}>Borrar rango</button>
                      )}
                    </td>
                  </tr>
                  {open[g.key] && g.entries.map((en) => <DayRow key={en.id} en={en} nested />)}
                </Fragment>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}
