import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { ErrorBox } from "../components";
import PasswordInput from "../PasswordInput";

const ROLES = { member: "Colaborador (captura horas)", viewer: "Solo reportes" };
const ROLE_LABEL = { superadmin: "Superadmin", ...ROLES };
const NEW_USER = { name: "", email: "", password: "", role: "member", weekly_target_hours: "30" };

function UserRow({ u, onSaved, setError }) {
  const [edit, setEdit] = useState(null);
  const save = async () => {
    const body = { name: edit.name, weekly_target_hours: edit.weekly_target_hours };
    if (u.role !== "superadmin") { body.role = edit.role; body.is_active = edit.is_active; }
    if (edit.password) body.password = edit.password;
    try { await api(`/users/${u.id}`, { method: "PATCH", body }); setEdit(null); onSaved(); } catch (e) { setError(e.message); }
  };
  const set = (k) => (e) => setEdit({ ...edit, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });

  if (!edit) {
    return (
      <tr className={u.is_active ? "" : "inactive"}>
        <td><b>{u.name}</b><div className="muted small">{u.email}</div></td>
        <td>{ROLE_LABEL[u.role]}{!u.is_active && <span className="chip rejected">Inactivo</span>}</td>
        <td className="num">{Number(u.weekly_target_hours)} h</td>
        <td className="row-actions"><button className="link" onClick={() => setEdit({ ...u, password: "" })}>Editar</button></td>
      </tr>
    );
  }
  const self = u.role === "superadmin";
  return (
    <tr className="editing">
      <td><input value={edit.name} onChange={set("name")} /><PasswordInput placeholder="Nueva contraseña (opcional)" value={edit.password} onChange={set("password")} autoComplete="new-password" /></td>
      <td>
        {self ? <span>Superadmin</span> : <>
          <select value={edit.role} onChange={set("role")}>{Object.entries(ROLES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
          <label className="check"><input type="checkbox" checked={edit.is_active} onChange={set("is_active")} /> Activo</label>
        </>}
      </td>
      <td><input type="number" step="0.5" value={edit.weekly_target_hours} onChange={set("weekly_target_hours")} /></td>
      <td className="row-actions"><button className="primary small" onClick={save}>Guardar</button><button className="link" onClick={() => setEdit(null)}>Cancelar</button></td>
    </tr>
  );
}

export default function Admin() {
    const [users, setUsers] = useState([]);
  const [projects, setProjects] = useState([]);
  const [newUser, setNewUser] = useState(NEW_USER);
  const [newProject, setNewProject] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [u, p] = await Promise.all([api("/users"), api("/projects", { params: { include_inactive: true } })]);
      setUsers(u); setProjects(p);
    } catch (e) { setError(e.message); }
  }, []);
  useEffect(() => { load(); }, [load]);

  const createUser = async (e) => {
    e.preventDefault(); setError("");
    try {
      await api("/users", { method: "POST", body: newUser });
      setNewUser(NEW_USER); load();
    } catch (err) { setError(err.message); }
  };
  const createProject = async (e) => {
    e.preventDefault(); setError("");
    try { await api("/projects", { method: "POST", body: { name: newProject } }); setNewProject(""); load(); } catch (err) { setError(err.message); }
  };
  const toggleProject = async (p) => {
    try { await api(`/projects/${p.id}`, { method: "PATCH", body: { is_active: !p.is_active } }); load(); } catch (e) { setError(e.message); }
  };
  const setNU = (k) => (e) => setNewUser({ ...newUser, [k]: e.target.value });

  return (
    <>
      <div className="page-head"><h1>Administración</h1></div>
      <ErrorBox error={error} />

      <div className="card">
        <h2>Usuarios</h2>
        <p className="muted small">Las tarifas y pagos se configuran en Pagos, protegidos con tu PIN.</p>
        <table>
          <thead><tr><th>Nombre</th><th>Rol</th><th className="num">Meta semanal</th><th /></tr></thead>
          <tbody>{users.map((u) => <UserRow key={u.id} u={u} onSaved={load} setError={setError} />)}</tbody>
        </table>

        <form className="subform" onSubmit={createUser}>
          <h3>Nuevo usuario</h3>
          <div className="grid4">
            <label>Nombre<input value={newUser.name} onChange={setNU("name")} required /></label>
            <label>Correo<input type="email" value={newUser.email} onChange={setNU("email")} required /></label>
            <label>Contraseña<PasswordInput minLength={10} value={newUser.password} onChange={setNU("password")} required placeholder="Mínimo 10 caracteres" autoComplete="new-password" /></label>
            <label>Rol<select value={newUser.role} onChange={setNU("role")}>{Object.entries(ROLES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
            <label>Meta semanal (h)<input type="number" step="0.5" value={newUser.weekly_target_hours} onChange={setNU("weekly_target_hours")} /></label>
          </div>
          <div className="actions"><button className="primary">Crear usuario</button></div>
        </form>
      </div>

      <div className="card">
        <h2>Proyectos</h2>
        <ul className="project-list">
          {projects.map((p) => (
            <li key={p.id} className={p.is_active ? "" : "inactive"}>
              <span>{p.name}</span>
              <button className="link" onClick={() => toggleProject(p)}>{p.is_active ? "Desactivar" : "Activar"}</button>
            </li>
          ))}
        </ul>
        <form className="inline-form" onSubmit={createProject}>
          <input placeholder="Nombre del proyecto" value={newProject} onChange={(e) => setNewProject(e.target.value)} required />
          <button className="primary">Agregar</button>
        </form>
      </div>
    </>
  );
}
