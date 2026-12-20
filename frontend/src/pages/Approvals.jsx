import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { CommitLink, ErrorBox } from "../components";
import { dayLabel, groupEntries, hours, rangeLabel } from "../dates";

export default function Approvals() {
  const [entries, setEntries] = useState([]);
  const [rejecting, setRejecting] = useState(null);
  const [reason, setReason] = useState("");
  const [open, setOpen] = useState({});
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);

  const load = useCallback(async () => {
    try { setEntries(await api("/entries", { params: { status: "pending" } })); }
    catch (e) { setError(e.message); }
    finally { setLoaded(true); }
  }, []);
  useEffect(() => { load(); }, [load]);

  const groups = useMemo(() => groupEntries(entries), [entries]);
  const act = async (fn) => { setError(""); try { await fn(); await load(); } catch (e) { setError(e.message); } };

  const ids = (g) => g.entries.map((e) => e.id);
  const approve = (g) => act(() => api("/entries/approve-bulk", { method: "POST", body: { ids: ids(g) } }));
  const approveAll = () => act(() => api("/entries/approve-bulk", { method: "POST", body: { ids: entries.map((e) => e.id) } }));
  const reject = (g) => act(async () => {
    await api("/entries/reject-bulk", { method: "POST", body: { ids: ids(g), reason } });
    setRejecting(null);
    setReason("");
  });

  const total = entries.reduce((s, e) => s + Number(e.hours), 0);

  const actions = (g) => rejecting === g.key ? (
    <span className="inline-reject">
      <input autoFocus placeholder="Motivo" value={reason} onChange={(e) => setReason(e.target.value)} />
      <button className="danger" disabled={!reason.trim()} onClick={() => reject(g)}>Rechazar</button>
      <button className="link" onClick={() => setRejecting(null)}>Cancelar</button>
    </span>
  ) : (
    <>
      <button className="primary small" onClick={() => approve(g)}>{g.single ? "Aprobar" : "Aprobar rango"}</button>
      <button className="link danger" onClick={() => { setRejecting(g.key); setReason(""); }}>Rechazar</button>
    </>
  );

  return (
    <>
      <div className="page-head">
        <h1>Aprobaciones</h1>
        {entries.length > 0 && <button className="primary" onClick={approveAll}>Aprobar todo ({hours(total)} h)</button>}
      </div>
      <ErrorBox error={error} />
      <div className="card">
        {loaded && entries.length === 0 ? <p className="muted">No hay horas pendientes de aprobar.</p> : (
          <table>
            <thead><tr><th>Persona</th><th>Día</th><th>Proyecto</th><th className="num">Horas</th><th>Descripción</th><th /></tr></thead>
            <tbody>
              {groups.map((g) => {
                if (g.single) {
                  const en = g.single;
                  return (
                    <tr key={g.key}>
                      <td>{en.user_name}</td>
                      <td className="nowrap">{dayLabel(en.work_date)}</td>
                      <td>{en.project_name}</td>
                      <td className="num">{hours(en.hours)}</td>
                      <td>{en.description || <span className="muted">—</span>}<CommitLink repo={en.repo} sha={en.commit_sha} /></td>
                      <td className="row-actions">{actions(g)}</td>
                    </tr>
                  );
                }
                return (
                  <Fragment key={g.key}>
                    <tr className="batch-row">
                      <td>{g.user_name}</td>
                      <td className="nowrap">
                        <button className="link expander" onClick={() => setOpen({ ...open, [g.key]: !open[g.key] })}>{open[g.key] ? "▾" : "▸"}</button>
                        {rangeLabel(g.start, g.end)}
                        <div className="muted small">{g.entries.length} días</div>
                      </td>
                      <td>{g.project_name}</td>
                      <td className="num"><b>{hours(g.hours)}</b></td>
                      <td>{g.description || <span className="muted">—</span>}</td>
                      <td className="row-actions">{actions(g)}</td>
                    </tr>
                    {open[g.key] && g.entries.map((en) => (
                      <tr key={en.id} className="nested">
                        <td />
                        <td className="nowrap"><span className="muted">↳ </span>{dayLabel(en.work_date)}</td>
                        <td className="muted">{en.project_name}</td>
                        <td className="num">{hours(en.hours)}</td>
                        <td><CommitLink repo={en.repo} sha={en.commit_sha} /></td>
                        <td className="row-actions">{actions({ key: `e${en.id}`, single: en, entries: [en] })}</td>
                      </tr>
                    ))}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}
