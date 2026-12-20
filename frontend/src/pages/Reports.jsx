import { useEffect, useState } from "react";
import { api, download } from "../api";
import { CommitLink, ErrorBox, PeriodNav, ProgressCard } from "../components";
import { dayLabel, hours, periodRange, toISO, todayISO } from "../dates";

export default function Reports() {
  const [mode, setMode] = useState("week");
  const [anchor, setAnchor] = useState(todayISO());
  const [custom, setCustom] = useState({ start: toISO(new Date(new Date().getFullYear(), new Date().getMonth(), 1)), end: toISO(new Date()) });
  const [report, setReport] = useState(null);
  const [progress, setProgress] = useState([]);
  const [people, setPeople] = useState([]);
  const [personId, setPersonId] = useState("");
  const [showDetail, setShowDetail] = useState(false);
  const [error, setError] = useState("");

  const range = mode === "custom" ? custom : periodRange(mode, anchor);
  const params = { ...range, user_id: personId };

  useEffect(() => {
    api("/reports/people").then(setPeople).catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    setError("");
    api("/reports/hours", { params }).then(setReport).catch((e) => setError(e.message));
    if (mode === "week") {
      api("/reports/progress", { params: { week_of: range.start } })
        .then((r) => setProgress(r.people)).catch((e) => setError(e.message));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, range.start, range.end, personId]);

  const personName = (people.find((p) => String(p.id) === personId)?.name || "").replace(/\s+/g, "_");

  const dl = (ext) => download(`/reports/hours.${ext}`, params, `horas_${range.start}_${range.end}${personId ? "_" + personName : ""}.${ext}`)
    .catch((e) => setError(e.message));

  return (
    <>
      <div className="page-head">
        <h1>Reportes</h1>
        <div className="toolbar">
          <PeriodNav kind={mode} onKind={setMode} anchor={anchor} onAnchor={setAnchor} extra={{ custom: "Rango" }} />
          <select value={personId} onChange={(e) => setPersonId(e.target.value)} aria-label="Persona">
            <option value="">Todos</option>
            {people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          {mode === "custom" && (
            <div className="range">
              <input type="date" value={custom.start} onChange={(e) => setCustom({ ...custom, start: e.target.value })} />
              <span>a</span>
              <input type="date" value={custom.end} onChange={(e) => setCustom({ ...custom, end: e.target.value })} />
            </div>
          )}
        </div>
      </div>

      <ErrorBox error={error} />

      {mode === "week" && progress.length > 0 && (
        <div className="progress-grid">{progress.filter((p) => !personId || String(p.user_id) === personId).map((p) => <ProgressCard key={p.user_id} p={p} />)}</div>
      )}

      <div className="card">
        <div className="card-head">
          <h2>Horas aprobadas por persona y proyecto</h2>
          <div className="actions">
            <button onClick={() => dl("csv")}>Descargar CSV</button>
            <button onClick={() => dl("pdf")}>Descargar PDF</button>
          </div>
        </div>
        {!report ? <p className="muted">Cargando…</p> : report.users.length === 0 ? (
          <p className="muted">No hay horas aprobadas en este periodo.</p>
        ) : (
          <table>
            <thead><tr><th>Persona</th><th>Proyecto</th><th className="num">Horas</th></tr></thead>
            <tbody>
              {report.users.map((u) => [
                ...u.projects.map((p, i) => (
                  <tr key={`${u.user_id}-${p.project_id}`}>
                    <td>{i === 0 ? u.name : ""}</td><td>{p.name}</td><td className="num">{hours(p.hours)}</td>
                  </tr>
                )),
                <tr key={`${u.user_id}-t`} className="subtotal">
                  <td /><td>Total {u.name}</td><td className="num">{hours(u.total_hours)}</td>
                </tr>,
              ])}
              <tr className="total"><td>Total</td><td /><td className="num">{hours(report.total_hours)}</td></tr>
            </tbody>
          </table>
        )}
      </div>

      {report && report.entries.length > 0 && (
        <div className="card">
          <div className="card-head">
            <h2>Detalle</h2>
            <button className="link" onClick={() => setShowDetail(!showDetail)}>{showDetail ? "Ocultar" : `Ver ${report.entries.length} registros`}</button>
          </div>
          {showDetail && (
            <table>
              <thead><tr><th>Día</th><th>Persona</th><th>Proyecto</th><th className="num">Horas</th><th>Descripción</th></tr></thead>
              <tbody>
                {report.entries.map((e) => (
                  <tr key={e.id}>
                    <td className="nowrap">{dayLabel(e.work_date)}</td><td>{e.user_name}</td><td>{e.project_name}</td>
                    <td className="num">{hours(e.hours)}</td><td>{e.description || <span className="muted">—</span>}<CommitLink repo={e.repo} sha={e.commit_sha} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </>
  );
}
