import { useEffect, useState } from "react";
import { api } from "../api";
import { ErrorBox } from "../components";
import { hours, rangeLabel } from "../dates";

// Last confirmed split (share of the total per user id) and project.
const PREFS = "horas_invoice_split";
const readPrefs = () => {
  try { return JSON.parse(localStorage.getItem(PREFS)) || {}; } catch { return {}; }
};

/** Shares `total` by weight in 0.25 h steps; leftover steps go to the first people. */
function share(total, people) {
  const { shares = {} } = readPrefs();
  const known = people.filter((p) => shares[p.id] > 0);
  const chosen = known.length ? known : people;
  const weights = chosen.map((p) => (known.length ? shares[p.id] : 1));
  const sum = weights.reduce((a, b) => a + b, 0);
  const units = Math.round(total * 4);
  const parts = weights.map((w) => Math.floor((units * w) / sum + 1e-9));
  let left = units - parts.reduce((a, b) => a + b, 0);
  for (let i = 0; left > 0; i = (i + 1) % parts.length, left--) parts[i] += 1;
  return Object.fromEntries(chosen.map((p, i) => [p.id, String(parts[i] / 4)]));
}

function Draft({ item, people, projects, onChange, onRemove, onCreated }) {
  const { data, form, plan, done, error, busy } = item;
  if (!data) {
    return (
      <div className="invoice-form">
        <div><b>{item.file}</b> {!error && <span className="muted">leyendo…</span>}</div>
        <ErrorBox error={error} />
        {error && <div><button className="link" onClick={onRemove}>Quitar</button></div>}
      </div>
    );
  }
  // Any edit invalidates the preview.
  const set = (patch) => onChange({ form: { ...form, ...patch }, plan: null, error: "" });
  const sum = Object.values(form.split).reduce((s, v) => s + Number(v || 0), 0);
  const ok = Math.abs(sum - Number(data.hours)) < 0.001 && !data.duplicate;

  const send = async (dry_run) => {
    onChange({ busy: true, error: "" });
    try {
      const split = Object.fromEntries(Object.entries(form.split).filter(([, v]) => Number(v) > 0));
      const res = await api("/invoices/import", { method: "POST", body: {
        reference: data.reference, start: form.start, end: form.end, total_hours: data.hours, rate_usd: data.rate_usd,
        project_id: Number(form.project_id), status: form.status, notes: data.issuer ? `De: ${data.issuer}` : "",
        split, dry_run,
      } });
      onChange({ busy: false, plan: res.plan, done: res.created });
      if (res.created) {
        const shares = Object.fromEntries(Object.entries(split).map(([id, v]) => [id, Number(v)]));
        try { localStorage.setItem(PREFS, JSON.stringify({ shares, project_id: form.project_id })); } catch { /* ignore */ }
        onCreated();
      }
    } catch (e) { onChange({ busy: false, error: e.message }); }
  };

  if (done) return <div className="invoice-form"><div>✓ <b>{data.reference}</b> guardado con {hours(data.hours)} h.</div></div>;

  return (
    <div className="invoice-form">
      <div>
        <b>{data.reference}</b> <span className="muted">{data.issuer}</span>
        <div className="muted small">{hours(data.hours)} h{data.rate_usd != null && ` × USD ${data.rate_usd}`} · {rangeLabel(data.start, data.end)}</div>
      </div>
      {data.duplicate && <div className="warn">Ya existe un invoice con este número.</div>}
      {data.warnings.map((w) => <div className="warn" key={w}>{w}</div>)}
      <div className="toolbar">
        <label>Desde <input type="date" value={form.start} onChange={(e) => set({ start: e.target.value })} /></label>
        <label>Hasta <input type="date" value={form.end} onChange={(e) => set({ end: e.target.value })} /></label>
        <label>Proyecto{" "}
          <select value={form.project_id} onChange={(e) => set({ project_id: e.target.value })}>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
        <label>Estado{" "}
          <select value={form.status} onChange={(e) => set({ status: e.target.value })}>
            <option value="draft">Borrador</option>
            <option value="sent">Enviado</option>
          </select>
        </label>
      </div>
      <div className="toolbar">
        {people.map((p) => (
          <label key={p.id}>{p.name}{" "}
            <input type="number" step="0.25" min="0" value={form.split[p.id] || ""} placeholder="0"
              onChange={(e) => set({ split: { ...form.split, [p.id]: e.target.value } })} />
          </label>
        ))}
        <span className={ok ? "muted" : "warn-text"}>{hours(sum)} de {hours(data.hours)} h</span>
      </div>
      {plan && (
        <table>
          <thead><tr><th>Persona</th><th className="num">En este invoice</th><th className="num">Ya capturadas</th><th className="num">Se generan</th></tr></thead>
          <tbody>
            {plan.map((p) => (
              <tr key={p.user_id}>
                <td>{p.name}{Number(p.unapproved) > 0 && <div className="warn-text small">Tiene {hours(p.unapproved)} h sin aprobar en este periodo</div>}</td>
                <td className="num">{hours(p.hours)}</td>
                <td className="num">{hours(p.logged)}</td>
                <td className="num">{hours(p.generated)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <ErrorBox error={error} />
      <div className="toolbar">
        {plan
          ? <button className="primary" disabled={busy || !ok} onClick={() => send(false)}>Confirmar</button>
          : <button className="primary" disabled={busy || !ok || !form.project_id} onClick={() => send(true)}>Ver reparto</button>}
        <button className="link" onClick={onRemove}>Quitar</button>
      </div>
    </div>
  );
}

export default function ImportPdf({ onCreated }) {
  const [people, setPeople] = useState([]);
  const [projects, setProjects] = useState([]);
  const [items, setItems] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([api("/users"), api("/projects")])
      .then(([u, p]) => {
        setPeople(u.filter((x) => x.is_active && x.role !== "viewer"));
        setProjects(p.filter((x) => x.is_active));
      })
      .catch((e) => setError(e.message));
  }, []);

  const patch = (key, change) => setItems((all) => all.map((i) => (i.key === key ? { ...i, ...change } : i)));

  const add = async (files) => {
    for (const file of files) {
      const key = `${file.name}-${Date.now()}`;
      setItems((all) => [...all, { key, file: file.name }]);
      try {
        const data = await api("/invoices/pdf", { method: "POST", body: file });
        const prefs = readPrefs();
        const project = projects.find((p) => String(p.id) === String(prefs.project_id)) || projects[0];
        patch(key, { data, form: {
          start: data.start, end: data.end, project_id: project ? String(project.id) : "", status: "draft",
          split: share(Number(data.hours), people),
        } });
      } catch (e) { patch(key, { error: e.message }); }
    }
  };

  // A saved invoice changes what is left for the others: drop their previews.
  const created = () => {
    setItems((all) => all.map((i) => (i.done ? i : { ...i, plan: null })));
    onCreated();
  };

  return (
    <div className="card">
      <h2>Subir invoice en PDF</h2>
      <p className="muted small">Sube los PDF de Remote. Se leen número, periodo, horas y tarifa, y las horas se reparten entre las personas. El archivo no se guarda.</p>
      <input type="file" accept="application/pdf" multiple disabled={!people.length || !projects.length}
        onChange={(e) => { add([...e.target.files]); e.target.value = ""; }} />
      <ErrorBox error={error} />
      {items.map((item) => (
        <Draft key={item.key} item={item} people={people} projects={projects} onCreated={created}
          onChange={(c) => patch(item.key, c)} onRemove={() => setItems((all) => all.filter((i) => i.key !== item.key))} />
      ))}
    </div>
  );
}
