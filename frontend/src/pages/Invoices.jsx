import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { ErrorBox } from "../components";
import { dayLabel, groupEntries, hours, rangeLabel } from "../dates";
import ImportPdf from "./ImportPdf";

const STATUS_LABEL = { draft: "Borrador", sent: "Enviado", paid: "Pagado" };
const InvoiceChip = ({ status }) => <span className={`chip inv-${status}`}>{STATUS_LABEL[status]}</span>;
const dateOnly = (iso) => new Date(iso).toLocaleDateString("es-MX", { day: "numeric", month: "short", year: "numeric" });

/* ---------- Hours still to bill ---------- */

function ToBill({ onCreated }) {
  const [amounts, setAmounts] = useState({});
  const [entries, setEntries] = useState([]);
  const [picked, setPicked] = useState(new Set());
  const [open, setOpen] = useState({});
  const [reference, setReference] = useState("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);

  const load = useCallback(async () => {
    try {
      const rows = await api("/invoices/pending");
      setEntries(rows);
      // Drop selections that are no longer available.
      setPicked((p) => new Set([...p].filter((id) => rows.some((e) => e.id === id))));
    } catch (e) { setError(e.message); } finally { setLoaded(true); }
  }, []);
  useEffect(() => { load(); }, [load]);

  const groups = useMemo(() => groupEntries(entries), [entries]);
  const total = entries.filter((e) => picked.has(e.id)).reduce((s, e) => s + Number(e.hours), 0);
  const allIds = entries.map((e) => e.id);
  const people = Object.values(entries.reduce((acc, e) => {
    acc[e.user_id] ||= { id: e.user_id, name: e.user_name, available: 0 };
    acc[e.user_id].available += Number(e.hours);
    return acc;
  }, {})).sort((a, b) => a.name.localeCompare(b.name));
  const wanted = Object.entries(amounts).filter(([, v]) => Number(v) > 0);
  const byAmount = wanted.length > 0;
  const amountTotal = wanted.reduce((s, [, v]) => s + Number(v), 0);
  const tooMany = people.some((p) => Number(amounts[p.id] || 0) > p.available);

  const toggle = (ids, on) => {
    setAmounts({});
    setPicked((p) => {
      const n = new Set(p);
      ids.forEach((id) => (on ? n.add(id) : n.delete(id)));
      return n;
    });
  };
  const state = (g) => {
    const n = g.entries.filter((e) => picked.has(e.id)).length;
    return n === 0 ? "none" : n === g.entries.length ? "all" : "some";
  };
  const Check = ({ g }) => (
    <input type="checkbox" checked={state(g) === "all"} ref={(el) => { if (el) el.indeterminate = state(g) === "some"; }}
      onChange={(e) => toggle(g.entries.map((x) => x.id), e.target.checked)} aria-label="Seleccionar" />
  );

  const create = async (status) => {
    setBusy(true); setError("");
    try {
      await api("/invoices", { method: "POST", body: { reference, notes, status, ...(byAmount ? { hours: Object.fromEntries(wanted) } : { entry_ids: [...picked] }) } });
      setReference(""); setNotes(""); setAmounts({}); setPicked(new Set());
      await load();
      onCreated();
    } catch (e) { setError(e.message); await load(); } finally { setBusy(false); }
  };

  return (
    <div className="card">
      <div className="card-head">
        <h2>Horas por facturar</h2>
        {entries.length > 0 && (
          <button className="link" onClick={() => toggle(allIds, picked.size !== allIds.length)}>
            {picked.size === allIds.length ? "Quitar selección" : "Seleccionar todo"}
          </button>
        )}
      </div>
      <p className="muted small">Horas aprobadas que todavía no están en ningún invoice. Escribe cuántas horas facturar de cada persona (se toman las más antiguas) o selecciona los registros abajo.</p>
      {people.length > 0 && (
        <table>
          <thead><tr><th>Persona</th><th className="num">Por facturar</th><th>A facturar</th><th className="num">Le quedan</th></tr></thead>
          <tbody>
            {people.map((p) => {
              const n = Number(amounts[p.id] || 0);
              return (
                <tr key={p.id}>
                  <td>{p.name}</td>
                  <td className="num"><b>{hours(p.available)}</b></td>
                  <td>
                    <input type="number" step="0.25" min="0" max={p.available} value={amounts[p.id] || ""} placeholder="0"
                      aria-label={`Horas a facturar de ${p.name}`}
                      onChange={(e) => { setAmounts({ ...amounts, [p.id]: e.target.value }); setPicked(new Set()); }} />
                  </td>
                  <td className="num">{n > p.available ? <span className="warn-text">No tiene tantas</span> : hours(p.available - n)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {loaded && entries.length === 0 ? <p className="muted">No hay horas pendientes de facturar.</p> : (
        <table>
          <thead><tr><th /><th>Persona</th><th>Día</th><th>Proyecto</th><th className="num">Horas</th><th>Descripción</th></tr></thead>
          <tbody>
            {groups.map((g) => g.single ? (
              <tr key={g.key}>
                <td><Check g={g} /></td>
                <td>{g.single.user_name}</td>
                <td className="nowrap">{dayLabel(g.single.work_date)}</td>
                <td>{g.single.project_name}</td>
                <td className="num">{hours(g.single.hours)}</td>
                <td>{g.single.description || <span className="muted">—</span>}</td>
              </tr>
            ) : (
              <Fragment key={g.key}>
                <tr className="batch-row">
                  <td><Check g={g} /></td>
                  <td>{g.user_name}</td>
                  <td className="nowrap">
                    <button className="link expander" onClick={() => setOpen({ ...open, [g.key]: !open[g.key] })}>{open[g.key] ? "▾" : "▸"}</button>
                    {rangeLabel(g.start, g.end)}
                    <div className="muted small">{new Set(g.entries.map((e) => e.work_date)).size} días</div>
                  </td>
                  <td>{g.project_name}</td>
                  <td className="num"><b>{hours(g.hours)}</b></td>
                  <td>{g.description || <span className="muted">—</span>}</td>
                </tr>
                {open[g.key] && g.entries.map((en) => (
                  <tr key={en.id} className="nested">
                    <td><input type="checkbox" checked={picked.has(en.id)} onChange={(e) => toggle([en.id], e.target.checked)} aria-label="Seleccionar día" /></td>
                    <td />
                    <td className="nowrap"><span className="muted">↳ </span>{dayLabel(en.work_date)}</td>
                    <td className="muted">{en.project_name}</td>
                    <td className="num">{hours(en.hours)}</td>
                    <td />
                  </tr>
                ))}
              </Fragment>
            ))}
          </tbody>
        </table>
      )}

      {(picked.size > 0 || byAmount) && (
        <div className="invoice-form">
          {byAmount
            ? <div><b>{hours(amountTotal)} h</b> <span className="muted">en este invoice</span></div>
            : <div><b>{hours(total)} h</b> <span className="muted">seleccionadas ({picked.size} {picked.size === 1 ? "registro" : "registros"})</span></div>}
          <div className="toolbar">
            <input placeholder="Número o referencia (ej. INV-012)" value={reference} onChange={(e) => setReference(e.target.value)} maxLength={80} />
            <input placeholder="Notas (opcional)" value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={2000} />
          </div>
          <div className="toolbar">
            <button className="primary" disabled={busy || !reference.trim() || (byAmount && tooMany)} onClick={() => create("sent")}>Crear y marcar como enviado</button>
            <button disabled={busy || !reference.trim() || (byAmount && tooMany)} onClick={() => create("draft")}>Guardar como borrador</button>
          </div>
        </div>
      )}
      <ErrorBox error={error} />
    </div>
  );
}

/* ---------- Invoices already created ---------- */

function InvoiceList({ refreshKey, onChanged }) {
  const [rows, setRows] = useState([]);
  const [open, setOpen] = useState({});
  const [detail, setDetail] = useState({});
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);

  const load = useCallback(async () => {
    try { setRows(await api("/invoices")); } catch (e) { setError(e.message); } finally { setLoaded(true); }
  }, []);
  useEffect(() => { load(); }, [load, refreshKey]);

  const toggle = async (id) => {
    const on = !open[id];
    setOpen({ ...open, [id]: on });
    if (on && !detail[id]) {
      try { const d = await api(`/invoices/${id}`); setDetail((x) => ({ ...x, [id]: d.entries })); }
      catch (e) { setError(e.message); }
    }
  };
  const setStatus = async (inv, status) => {
    setError("");
    try { await api(`/invoices/${inv.id}`, { method: "PATCH", body: { status } }); await load(); }
    catch (e) { setError(e.message); }
  };
  const remove = async (inv) => {
    if (!window.confirm(`¿Borrar el invoice ${inv.reference}? Las horas capturadas vuelven a "por facturar" y las generadas desde el PDF se borran.`)) return;
    setError("");
    try { await api(`/invoices/${inv.id}`, { method: "DELETE" }); setDetail((d) => ({ ...d, [inv.id]: undefined })); await load(); onChanged(); }
    catch (e) { setError(e.message); }
  };

  const sentHours = rows.filter((r) => r.status !== "draft").reduce((s, r) => s + Number(r.hours), 0);
  const paidHours = rows.filter((r) => r.status === "paid").reduce((s, r) => s + Number(r.hours), 0);

  return (
    <div className="card">
      <h2>Invoices</h2>
      {rows.length > 0 && (
        <p className="muted small">{hours(sentHours)} h enviadas a Remote · {hours(paidHours)} h pagadas · {hours(sentHours - paidHours)} h esperando pago</p>
      )}
      <ErrorBox error={error} />
      {loaded && rows.length === 0 ? <p className="muted">Todavía no has creado invoices.</p> : (
        <table>
          <thead><tr><th>Invoice</th><th>Periodo</th><th>Personas</th><th className="num">Horas</th><th>Estado</th><th /></tr></thead>
          <tbody>
            {rows.map((inv) => (
              <Fragment key={inv.id}>
                <tr>
                  <td>
                    <button className="link expander" onClick={() => toggle(inv.id)}>{open[inv.id] ? "▾" : "▸"}</button>
                    <b>{inv.reference}</b>
                    {inv.notes && <div className="muted small">{inv.notes}</div>}
                  </td>
                  <td className="nowrap">{inv.start ? rangeLabel(inv.start, inv.end) : "—"}<div className="muted small">{inv.projects.join(", ")}</div></td>
                  <td>{inv.by_person.map((p) => <div key={p.name}>{p.name} <span className="muted">{hours(p.hours)} h</span></div>)}</td>
                  <td className="num"><b>{hours(inv.hours)}</b></td>
                  <td>
                    <InvoiceChip status={inv.status} />
                    {inv.paid_at ? <div className="muted small">Pagado {dateOnly(inv.paid_at)}</div>
                      : inv.sent_at ? <div className="muted small">Enviado {dateOnly(inv.sent_at)}</div> : null}
                  </td>
                  <td className="row-actions">
                    {inv.status === "draft" && <button className="primary small" onClick={() => setStatus(inv, "sent")}>Marcar enviado</button>}
                    {inv.status === "sent" && <button className="primary small" onClick={() => setStatus(inv, "paid")}>Marcar pagado</button>}
                    {inv.status === "sent" && <button className="link" onClick={() => setStatus(inv, "draft")}>A borrador</button>}
                    {inv.status === "paid" && <button className="link" onClick={() => setStatus(inv, "sent")}>Regresar a enviado</button>}
                    {inv.status !== "paid" && <button className="link danger" onClick={() => remove(inv)}>Borrar</button>}
                  </td>
                </tr>
                {open[inv.id] && (detail[inv.id] || []).map((en) => (
                  <tr key={en.id} className="nested">
                    <td className="muted">↳ {en.user_name}</td>
                    <td className="nowrap">{dayLabel(en.work_date)}</td>
                    <td className="muted">{en.project_name}</td>
                    <td className="num">{hours(en.hours)}</td>
                    <td colSpan={2}>{en.description || <span className="muted">—</span>}</td>
                  </tr>
                ))}
              </Fragment>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

export default function Invoices() {
  const [refreshKey, setRefreshKey] = useState(0);
  const bump = () => setRefreshKey((k) => k + 1);
  // Deleting an invoice frees hours → ToBill must reload; remount it via key.
  return (
    <>
      <div className="page-head"><h1>Invoices <span className="badge-private">Remote</span></h1></div>
      <ImportPdf onCreated={bump} />
      <ToBill key={refreshKey} onCreated={bump} />
      <InvoiceList refreshKey={refreshKey} onChanged={bump} />
    </>
  );
}
