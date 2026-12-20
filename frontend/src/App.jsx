import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import Login from "./pages/Login";
import MyHours from "./pages/MyHours";
import Approvals from "./pages/Approvals";
import Reports from "./pages/Reports";
import Payments from "./pages/Payments";
import Invoices from "./pages/Invoices";
import Admin from "./pages/Admin";

const NAV = {
  superadmin: [
    ["/horas", "Mis horas"],
    ["/aprobaciones", "Aprobaciones"],
    ["/reportes", "Reportes"],
    ["/invoices", "Invoices"],
    ["/pagos", "Pagos"],
    ["/admin", "Administración"],
  ],
  member: [["/horas", "Mis horas"], ["/reportes", "Reportes"]],
  viewer: [["/reportes", "Reportes"]],
};

const ROLE_LABEL = { superadmin: "Superadmin", member: "Colaborador", viewer: "Solo reportes" };

export default function App() {
  const { user, ready, logout } = useAuth();
  if (!ready) return <div className="center muted">Cargando…</div>;
  if (!user) return <Login />;

  const nav = NAV[user.role];
  const home = nav[0][0];
  const is = (r) => user.role === r;

  return (
    <div className="shell">
      <header className="topbar">
        <div className="brand">Control de horas</div>
        <nav>
          {nav.map(([to, label]) => (
            <NavLink key={to} to={to} className={({ isActive }) => (isActive ? "active" : "")}>{label}</NavLink>
          ))}
        </nav>
        <div className="who">
          <span>{user.name}</span>
          <span className="role">{ROLE_LABEL[user.role]}</span>
          <button className="link" onClick={logout}>Salir</button>
        </div>
      </header>
      <main>
        <Routes>
          {!is("viewer") && <Route path="/horas" element={<MyHours />} />}
          {is("superadmin") && <Route path="/aprobaciones" element={<Approvals />} />}
          <Route path="/reportes" element={<Reports />} />
          {is("superadmin") && <Route path="/invoices" element={<Invoices />} />}
          {is("superadmin") && <Route path="/pagos" element={<Payments />} />}
          {is("superadmin") && <Route path="/admin" element={<Admin />} />}
          <Route path="*" element={<Navigate to={home} replace />} />
        </Routes>
      </main>
    </div>
  );
}
