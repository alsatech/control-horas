const TOKEN_KEY = "horas_token";

export const getToken = () => {
  try { return localStorage.getItem(TOKEN_KEY); } catch { return null; }
};
export const setToken = (t) => {
  try { t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY); } catch { /* ignore */ }
};

let onUnauthorized = () => {};
export const setUnauthorizedHandler = (fn) => { onUnauthorized = fn; };

function qs(params) {
  const clean = Object.entries(params || {}).filter(([, v]) => v !== undefined && v !== null && v !== "");
  return clean.length ? "?" + new URLSearchParams(clean).toString() : "";
}

const SERVER_DOWN = "No se pudo conectar con el servidor. Intenta de nuevo en un momento.";

async function errorMessage(res) {
  if (res.status >= 500) return SERVER_DOWN;
  try {
    const body = await res.json();
    if (typeof body.detail === "string") return body.detail;
    if (Array.isArray(body.detail)) return body.detail.map((d) => d.msg).join(". ");
  } catch { /* not json */ }
  return "Ocurrió un error. Intenta de nuevo.";
}

export async function api(path, { method = "GET", body, params, headers: extra } = {}) {
  const file = body instanceof Blob;
  const headers = { "Content-Type": file ? "application/pdf" : "application/json", ...(extra || {}) };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  let res;
  try {
    res = await fetch(`/api${path}${qs(params)}`, {
      method, headers, body: file || body === undefined ? body : JSON.stringify(body),
    });
  } catch {
    throw new Error(SERVER_DOWN);  // network down / server unreachable
  }
  if (res.status === 401 && path !== "/auth/login") onUnauthorized();
  if (!res.ok) throw new Error(await errorMessage(res));
  return res.status === 204 ? null : res.json();
}

export async function download(path, params, filename) {
  const res = await fetch(`/api${path}${qs(params)}`, {
    headers: { Authorization: `Bearer ${getToken()}` },
  });
  if (!res.ok) throw new Error(await errorMessage(res));
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
