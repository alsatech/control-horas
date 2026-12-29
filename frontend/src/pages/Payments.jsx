import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { ErrorBox, PeriodNav } from "../components";
import PasswordInput from "../PasswordInput";
import { dayLabel, hours, money, periodRange, todayISO } from "../dates";

/* The unlock token lives only in memory: reloading the page or waiting
   10 minutes locks Pagos again. It is never written to localStorage. */

function SetPin({ onDone }) {
  const [f, setF] = useState({ password: "", pin: "", pin2: "" });
  const [error, setError] = useState("");
  const submit = async (e) => {
    e.preventDefault();
    if (f.pin !== f.pin2) return setError("Los PIN no coinciden");
    try {
      await api("/payments/pin", { method: "POST", body: { password: f.password, pin: f.pin } });
      onDone();
    } catch (err) { setError(err.message); }
  };
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value.trim() });
  return (
    <form className="card lock" onSubmit={submit}>
      <h2>Crea tu PIN de pagos</h2>
      <p className="muted small">Se pedirá cada vez que abras Pagos. 6 a 8 dígitos. Para crearlo o cambiarlo necesitas tu contraseña.</p>
      <label>Contraseña de tu cuenta<PasswordInput value={f.password} onChange={set("password")} required /></label>
      <label>PIN<PasswordInput inputMode="numeric" pattern="\d{6,8}" value={f.pin} onChange={set("pin")} required /></label>
      <label>Confirma el PIN<PasswordInput inputMode="numeric" pattern="\d{6,8}" value={f.pin2} onChange={set("pin2")} required /></label>
      <ErrorBox error={error} />
      <button className="primary">Guardar PIN</button>
    </form>
  );
}

function Unlock({ onUnlocked }) {
  const [pin, setPin] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      const r = await api("/payments/unlock", { method: "POST", body: { pin } });
      onUnlocked(r.payments_token, r.expires_in);
    } catch (err) { setError(err.message); setPin(""); } finally { setBusy(false); }
  };
  return (
    <form className="card lock" onSubmit={submit}>
      <div className="lock-icon" aria-hidden>🔒</div>
      <h2>Pagos protegidos</h2>
      <p className="muted small">Ingresa tu PIN. Se vuelve a bloquear en 10 minutos.</p>
      <input className="pin" type="password" inputMode="numeric" autoComplete="off" pattern="\d{6,8}" maxLength={8}
        value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))} autoFocus required />
      <ErrorBox error={error} />
      <button className="primary" disabled={busy || pin.length < 6}>Desbloquear</button>
    </form>
  );
}

const percent = (rate) => `${+(Number(rate) * 100).toFixed(2)} %`;

function TaxRate({ call, onSaved }) {
  const [value, setValue] = useState("");
  const [saved, setSaved] = useState(null);
  const [error, setError] = useState("");
  const show = (r) => { setSaved(Number(r.tax_rate)); setValue(String(+(Number(r.tax_rate) * 100).toFixed(2))); };
  useEffect(() => { call("/payments/settings").then(show).catch((e) => setError(e.message)); }, [call]);
  const save = async (e) => {
    e.preventDefault();
    setError("");
    try {
      show(await call("/payments/settings", { method: "PATCH", body: { tax_rate: (Number(value) / 100).toFixed(4) } }));
      onSaved();
    } catch (err) { setError(err.message); }
  };
  return (
    <form className="actions" onSubmit={save}>
      <label className="fx">Impuestos <input type="number" step="0.01" min="0" max="100" value={value} onChange={(e) => setValue(e.target.value)} required /> %</label>
      <button className="small" disabled={saved == null || value === "" || Number(value) / 100 === saved}>Guardar</button>
      <ErrorBox error={error} />
    </form>
  );
}

function Rates({ call, onSaved }) {
  const [rows, setRows] = useState([]);
  const [edit, setEdit] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(() => call("/payments/rates").then(setRows).catch((e) => setError(e.message)), [call]);
  useEffect(() => { load(); }, [load]);
  const save = async () => {
    const n = (v) => (v === "" || v == null ? null : v);
    try {
      await call(`/payments/rates/${edit.user_id}`, { method: "PATCH", body: { bill_rate_usd: n(edit.bill_rate_usd), monthly_pay_mxn: n(edit.monthly_pay_mxn), pay_start_date: n(edit.pay_start_date) } });
      setEdit(null); load(); onSaved();
    } catch (e) { setError(e.message); }
  };
  return (
    <div className="card">
      <h2>Tarifas y pagos</h2>
      <p className="muted small">Tarifa TFA = lo que cobras en la factura por hora (USD). Pago mensual = lo que le das libre cada mes (MXN); déjalo vacío para ti. Inicio de pago = desde qué día cuenta su pago (el primer mes se paga proporcional).</p>
      <ErrorBox error={error} />
      <table>
        <thead><tr><th>Persona</th><th className="num">Tarifa TFA (USD/h)</th><th className="num">Pago mensual neto (MXN)</th><th>Inicio de pago</th><th /></tr></thead>
        <tbody>
          {rows.map((r) => edit?.user_id === r.user_id ? (
            <tr key={r.user_id} className="editing">
              <td>{r.name}</td>
              <td><input type="number" step="0.01" min="0" value={edit.bill_rate_usd ?? ""} onChange={(e) => setEdit({ ...edit, bill_rate_usd: e.target.value })} /></td>
              <td><input type="number" step="0.01" min="0" value={edit.monthly_pay_mxn ?? ""} onChange={(e) => setEdit({ ...edit, monthly_pay_mxn: e.target.value })} /></td>
              <td><input type="date" value={edit.pay_start_date ?? ""} onChange={(e) => setEdit({ ...edit, pay_start_date: e.target.value })} /></td>
              <td className="row-actions"><button className="primary small" onClick={save}>Guardar</button><button className="link" onClick={() => setEdit(null)}>Cancelar</button></td>
            </tr>
          ) : (
            <tr key={r.user_id} className={r.is_active ? "" : "inactive"}>
              <td>{r.name}</td>
              <td className="num">{r.bill_rate_usd == null ? "—" : money(r.bill_rate_usd, "USD")}</td>
              <td className="num">{r.monthly_pay_mxn == null ? "—" : money(r.monthly_pay_mxn, "MXN")}</td>
              <td>{r.pay_start_date ? dayLabel(r.pay_start_date) : <span className="muted">—</span>}</td>
              <td className="row-actions"><button className="link" onClick={() => setEdit({ ...r })}>Editar</button></td>
            </tr>
          ))}
        </tbody>
      </table>
      <TaxRate call={call} onSaved={onSaved} />
    </div>
  );
}

function Report({ call, refreshKey }) {
  const [mode, setMode] = useState("month");
  const [anchor, setAnchor] = useState(todayISO());
  const [fx, setFx] = useState("17.50");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [invoices, setInvoices] = useState([]);
  const [invoiceId, setInvoiceId] = useState("");
  const [status, setStatus] = useState("");

  const range = periodRange(mode, anchor);
  // Only invoices that already left (sent / paid), narrowed by the status filter.
  const shown = invoices.filter((i) => i.status !== "draft" && (!status || i.status === status));
  const onStatus = (v) => {
    setStatus(v);
    const cur = invoices.find((i) => String(i.id) === invoiceId);
    if (cur && v && cur.status !== v) setInvoiceId("");
  };
  useEffect(() => { api("/invoices").then(setInvoices).catch(() => {}); }, [refreshKey]);

  useEffect(() => {
    if (!(Number(fx) > 0)) return;
    setError("");
    call("/payments/report", { params: invoiceId ? { invoice_id: invoiceId, fx } : { ...range, fx, ...(status && { status }) } }).then(setData).catch((e) => setError(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [range.start, range.end, fx, invoiceId, status, refreshKey, call]);

  const t = data?.totals;
  const team = data?.lines.filter((l) => l.projection) || [];
  const paidNames = team.map((l) => l.name).join(", ") || "tu equipo";

  return (
    <>
      <div className="toolbar">
        {!invoiceId && <PeriodNav kind={mode} onKind={setMode} anchor={anchor} onAnchor={setAnchor} kinds={["month", "quincena", "week"]} />}
        <label className="fx">Estado
          <select value={status} onChange={(e) => onStatus(e.target.value)}>
            <option value="">Todos</option>
            <option value="sent">Enviado</option>
            <option value="paid">Pagado</option>
          </select>
        </label>
        <label className="fx">Invoice
          <select value={invoiceId} onChange={(e) => setInvoiceId(e.target.value)}>
            <option value="">Todos (por fecha)</option>
            {shown.map((i) => <option key={i.id} value={i.id}>{i.reference} · {i.status === "paid" ? "Pagado" : i.status === "sent" ? "Enviado" : "Borrador"}</option>)}
          </select>
        </label>
        <label className="fx">Dólar <input type="number" step="0.01" min="1" value={fx} onChange={(e) => setFx(e.target.value)} /> MXN</label>
      </div>
      <ErrorBox error={error} />

      {!invoiceId && data?.in_progress && (
        <div className="warn">Este periodo aún no termina: el pago ya cuenta completo, pero solo cuentan las horas ya enviadas en un invoice. La ganancia sube conforme envíes invoices.</div>
      )}

      {data?.missing_bill_rates?.length > 0 && (
        <div className="warn">Falta la tarifa TFA de: {data.missing_bill_rates.join(", ")}. Agrégala abajo en Tarifas y pagos.</div>
      )}

      {t && (
        <div className="stats four">
          <div className="card stat"><span className="muted">Total facturado</span><b>{money(t.incoming_mxn, "MXN")}</b><span className="muted">{money(t.incoming_usd, "USD")}</span>
            <span><span className="chip inv-paid">Pagado {money(t.paid_mxn, "MXN")}</span><span className="chip inv-sent">En espera {money(t.pending_mxn, "MXN")}</span></span></div>
          <div className="card stat"><span className="muted">Impuestos ({percent(data.tax_rate)})</span><b>{money(t.taxes_mxn, "MXN")}</b><span className="muted">sobre el total facturado</span></div>
          <div className="card stat"><span className="muted">Pago a {paidNames}</span><b>{money(t.payout_mxn, "MXN")}</b><span className="muted">{invoiceId ? "proporcional a los días del invoice" : mode === "month" ? "pago fijo del mes" : `proporcional a la ${mode === "week" ? "semana" : "quincena"}`}</span></div>
          <div className="card stat accent"><span className="muted">Ganancia neta</span><b>{money(t.net_profit_mxn, "MXN")}</b><span className="muted">facturado − impuestos − pago</span></div>
        </div>
      )}

      {data && (
        <div className="card">
          <h2>{invoiceId ? "Detalle del invoice" : "Detalle del periodo"}</h2>
          <p className="muted small">Solo horas de invoices enviados (amarillo) o pagados (verde). La ganancia por persona es antes de impuestos; no descuenta comisiones de Remote/banco.{mode !== "month" && " En semana o quincena, el pago mensual se reparte según los días de ese mes."}</p>
          {data.lines.length === 0 ? <p className="muted">Sin movimientos en este periodo.</p> : (
            <table>
              <thead><tr>
                <th>Persona</th><th className="num">Horas</th><th className="num">Tarifa</th><th className="num">Facturado</th>
                <th className="num">Facturado MXN</th><th className="num">Su pago</th><th className="num">Ganancia</th>
              </tr></thead>
              <tbody>
                {data.lines.map((l) => (
                  <tr key={l.user_id}>
                    <td>{l.name}{l.is_self && <span className="muted small"> (tú)</span>}</td>
                    <td className="num">
                      {hours(l.hours)}
                      {l.invoices.map((i) => (
                        <div key={i.reference}><span className={`chip inv-${i.status}`}>{i.reference} · {hours(i.hours)} h · {i.status === "paid" ? "Pagado" : i.status === "draft" ? "Borrador" : "Enviado"}</span></div>
                      ))}
                    </td>
                    <td className="num">{l.effective_rate_usd == null ? "—" : money(l.effective_rate_usd, "USD")}</td>
                    <td className="num">{money(l.billed_usd, "USD")}</td>
                    <td className="num">{money(l.billed_mxn, "MXN")}</td>
                    <td className="num">{l.projection ? money(l.payout_mxn, "MXN") : "—"}</td>
                    <td className="num"><b>{money(l.profit_mxn, "MXN")}</b></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {team.map((l) => (
        <div className="card projection" key={`p-${l.user_id}`}>
          <h2>Mes típico de {l.name}</h2>
          <div className="calc">
            <span>{hours(l.projection.hours_per_month)} h al mes</span><span className="muted">30 h × 52 semanas ÷ 12</span>
            <span>× {money(l.bill_rate_usd ?? 0, "USD")} = {money(l.projection.billed_usd, "USD")}</span><span className="muted">lo que facturas</span>
            <span>= {money(l.projection.billed_mxn, "MXN")}</span><span className="muted">al tipo de cambio de arriba</span>
            <span>− {money(l.monthly_pay_mxn, "MXN")}</span><span className="muted">su pago libre</span>
            <b>= {money(l.projection.profit_mxn, "MXN")}</b><span className="muted">tu ganancia al mes, antes de impuestos</span>
          </div>
          <p className="muted small">Un mes tiene unas 4.33 semanas. Los meses con 4 semanas facturas menos horas, pero su pago sigue siendo el mismo.</p>
        </div>
      ))}
    </>
  );
}

export default function Payments() {
  const [status, setStatus] = useState(null);
  const [token, setToken] = useState(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [showChangePin, setShowChangePin] = useState(false);
  const timer = useRef(null);

  const lock = useCallback(() => { setToken(null); clearTimeout(timer.current); }, []);
  const loadStatus = useCallback(() => api("/payments/status").then(setStatus), []);
  useEffect(() => { loadStatus(); return () => clearTimeout(timer.current); }, [loadStatus]);

  const onUnlocked = (t, seconds) => {
    setToken(t);
    clearTimeout(timer.current);
    timer.current = setTimeout(lock, seconds * 1000);
  };

  // Every money call carries the short-lived token; a 403 means it expired → lock.
  const call = useCallback(async (path, opts = {}) => {
    try {
      return await api(path, { ...opts, headers: { "X-Payments-Token": token } });
    } catch (e) {
      if (/PIN/.test(e.message)) lock();
      throw e;
    }
  }, [token, lock]);

  return (
    <>
      <div className="page-head">
        <h1>Pagos <span className="badge-private">Solo tú</span></h1>
        {token && <div className="actions" style={{ marginTop: 0 }}>
          <button className="link" onClick={() => setShowChangePin(!showChangePin)}>Cambiar PIN</button>
          <button onClick={lock}>🔒 Bloquear</button>
        </div>}
      </div>
      {!status ? <p className="muted">Cargando…</p>
        : !status.pin_set ? <SetPin onDone={loadStatus} />
        : !token ? <Unlock onUnlocked={onUnlocked} />
        : (
          <>
            {showChangePin && <SetPin onDone={() => { setShowChangePin(false); lock(); }} />}
            <Report call={call} refreshKey={refreshKey} />
            <Rates call={call} onSaved={() => setRefreshKey((k) => k + 1)} />
          </>
        )}
    </>
  );
}
