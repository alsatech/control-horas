# Control de horas

Registro de horas para Alfredo y Héctor, con aprobación, reportes para Carlos y cálculo de pagos privado.

**Stack:** FastAPI (Python 3.12) · PostgreSQL · React + Vite · Docker (local) · Vercel + Neon (producción)

## Roles

| Rol | Quién | Qué puede hacer |
|---|---|---|
| `superadmin` | Alfredo | Registra sus horas (quedan aprobadas al momento), aprueba o rechaza las de Héctor, ve reportes, administra usuarios y proyectos, y es el único que entra a **Pagos** (con PIN) |
| `member` | Héctor | Registra sus horas (quedan **pendientes**), edita o borra las suyas mientras no estén aprobadas, ve su avance y sus reportes |
| `viewer` | Carlos | Solo **Reportes**: horas aprobadas por persona y proyecto, avance semanal y descarga en CSV/PDF. No ve tarifas, pagos ni horas pendientes |

Reglas que aplica el backend (no solo la UI):
- Si Héctor edita una hora rechazada, vuelve a quedar pendiente; las aprobadas ya no las puede tocar.
- No se permiten fechas futuras, horas ≤ 0, ni más de 24 h en un día por persona.
- Los reportes solo incluyen horas **aprobadas**.
- Solo puede existir el superadmin que crea `app.seed`: la API no deja crear ni promover a nadie más a superadmin, ni desactivarlo.
- En **Invoices** puedes escribir cuántas horas facturar de cada persona: se toman las más antiguas y, si hace falta, el último día se parte en dos.
- Aprobar es idempotente: un doble clic no cambia nada.

## Registrar horas

- **A nombre de otra persona:** el superadmin elige **Persona** en Mis horas y captura, edita o borra sus horas sin entrar a su cuenta (quedan aprobadas al momento; el commit es opcional).
- **Un día:** fecha, proyecto, horas y descripción.
- **Rango de fechas:** desde/hasta (atajos: esta semana, semana pasada, esta quincena, quincena pasada), total de horas y los días que se trabajó (por defecto lunes a sábado). El total se reparte en partes iguales (en pasos de 15 min) y se crea un registro por día, así los reportes por semana/quincena/mes cuadran aunque el rango cruce periodos. Máximo 31 días; si algún día pasaría de 24 h no se guarda nada.
- Un rango se ve como una sola fila (se despliega para ver sus días), se aprueba o rechaza completo, y cada día se puede editar por separado.
- Mis horas, Reportes y Pagos se ven por **semana, quincena (1–15 / 16–fin) o mes**.

## Subir invoices en PDF

En **Invoices → Subir invoice en PDF** se suben los PDF de Remote. Se leen número, periodo de servicio, horas y tarifa; el archivo no se guarda.

- El reparto por persona empieza en partes iguales y después recuerda el último confirmado (en ese navegador).
- Primero se usan las horas aprobadas y sin facturar del periodo; las que faltan se generan de lunes a sábado, ya aprobadas, y aparecen en Reportes.
- Al borrar el invoice, las horas generadas se borran y las capturadas vuelven a “por facturar”.
- Pagos usa la tarifa impresa en ese invoice, no la de la persona.

## Pagos (solo superadmin + PIN)

Lo que cobras en la factura por las horas de cada persona, menos lo que le pagas, es tu ganancia. Solo cuentan las horas que están en un invoice **enviado** (amarillo) o **pagado** (verde), según el día trabajado; los borradores y las horas sin invoice no aparecen.

- **Tarifa TFA** (USD/h): lo que facturas por hora de esa persona (15 USD).
- **Pago mensual neto** (MXN): lo que le das libre al mes (Héctor: $16,000). Un mes completo cuenta exacto $16,000; una semana se prorratea con los días de ese mes.
- **Inicio de pago**: desde qué día cuenta su pago; el primer mes se paga proporcional.
- **Impuestos** (`tax_rate`, 12 % por defecto): se edita en Tarifas y pagos, detrás del PIN. Total facturado = horas en invoices enviados o pagados × tarifa × tipo de cambio; impuestos = total × tasa; **ganancia neta** = total − impuestos − pago prorrateado.
- **Mes típico**: 30 h × 52 ÷ 12 = 130 h → 130 × 15 USD = 1,950 USD → × tipo de cambio − $16,000 = tu ganancia mensual.

Seguridad:
- `/api/payments/*` exige ser superadmin **y** un token de desbloqueo que se obtiene con el PIN (`X-Payments-Token`, dura 10 min). Un token de sesión no sirve como token de pagos y viceversa.
- El PIN (6–8 dígitos) se guarda con bcrypt. Crearlo o cambiarlo pide tu contraseña. 5 intentos fallidos lo bloquean 15 minutos.
- El token de pagos vive solo en memoria del navegador: recargar la página o esperar 10 min vuelve a bloquear.
- Las tarifas y pagos no salen en ningún otro endpoint (`/api/users` ya no los incluye). Las respuestas llevan `Cache-Control: no-store` y cada acceso queda en el log (`payments_*`).
- Si olvidas el PIN: entra y usa "Cambiar PIN" (pide tu contraseña). Si estás bloqueado, espera 15 min.

## Repo y commit (GitHub)

Con `GITHUB_TOKEN` definido, el registro de horas pide el repo y el commit. Es obligatorio para los colaboradores y opcional para el superadmin. El backend verifica que el commit exista en ese repo. Sin token, define `GITHUB_REPOS` (dueño/nombre o URL, separados por coma): los campos aparecen con esa lista y del commit solo se revisa el formato. Sin token ni lista, los campos no aparecen.

El token lo crea el dueño de los repos (`GITHUB_REPO_OWNER`): GitHub → Settings → Developer settings → Fine-grained tokens → elegir los repos → permiso **Contents: Read-only**. Los colaboradores verán en la app los nombres de esos repos y sus commits recientes. El token vence, así que hay que renovarlo.

## Correr en local con Docker

```bash
cp .env.example .env            # cambia JWT_SECRET y los datos SEED_*
docker compose up --build       # db + api (:8000) + web (:5173)

# en otra terminal, crea tu superadmin y los proyectos iniciales
docker compose exec api python -m app.seed
```

Abre http://localhost:5173 y entra con `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD`.
En **Administración** crea a Héctor (rol Colaborador) y a Carlos (rol Solo reportes).
Luego en **Pagos** crea tu PIN y pon la tarifa TFA (15 USD) tuya y de Héctor, su pago mensual ($16,000) y su fecha de inicio.

Docs de la API: http://localhost:8000/api/docs

### Tests

```bash
docker compose exec db createdb -U horas horas_test
docker compose exec -e TEST_DATABASE_URL=postgresql://horas:horas@db:5432/horas_test api pytest -q
```

Los tests borran y recrean las tablas, por eso solo corren contra una base cuyo nombre contenga `test`.

## Desplegar en Vercel + Neon

Vercel no ejecuta contenedores: el frontend se sirve como estático y `api/index.py` corre FastAPI como función serverless de Python. Docker queda para desarrollo local.

1. **Neon:** crea un proyecto y copia la cadena de conexión **pooled** (el host lleva `-pooler`).
2. **Migraciones y seed** desde tu máquina (WSL), apuntando a Neon:
   ```bash
   cd backend
   export DATABASE_URL="postgresql://USER:PASS@ep-xxx-pooler.REGION.aws.neon.tech/neondb?sslmode=require"
   export JWT_SECRET=dummy-para-migrar-0123456789abcdefghijkl
   alembic upgrade head
   SEED_ADMIN_EMAIL=... SEED_ADMIN_PASSWORD=... SEED_ADMIN_NAME=Alfredo python -m app.seed
   ```
3. **Vercel:** importa el repo (Root Directory = raíz del repo). `vercel.json` ya define build, salida y rewrites.
   Variables de entorno en Project Settings:
   - `DATABASE_URL` → cadena pooled de Neon
   - `JWT_SECRET` → `python -c "import secrets; print(secrets.token_urlsafe(48))"`
   - `APP_TZ` → `America/Denver` (opcional)
4. Deploy. Verifica `https://TU-APP.vercel.app/api/health` → `{"status":"ok"}`.

Cada cambio de esquema: nueva migración con `alembic revision --autogenerate -m "..."`, revísala y corre `alembic upgrade head` contra Neon **antes** de desplegar el código que la usa.

## Estructura

```
api/index.py            entrada serverless para Vercel
backend/app/            FastAPI: models, routers (auth, users, projects, entries, reports), pdf, seed
backend/alembic/        migraciones
backend/tests/          tests de permisos, validaciones y cálculo de pagos
frontend/src/pages/     Login, MyHours, Approvals, Reports, Payments, Admin
docker-compose.yml      Postgres + API + Vite para local
vercel.json             build del frontend + función Python + rewrites
```

## Pendientes conocidos

- No hay límite de intentos de login; si la app va a estar expuesta mucho tiempo, agrega rate limiting (p. ej. Vercel Firewall).
- El token vive en `localStorage` y dura 12 h (`JWT_EXPIRE_HOURS`).
- El tipo de cambio se captura a mano en Pagos; no se consulta en línea.
- El PIN no sustituye la contraseña: si alguien tiene tu sesión abierta, sigue necesitando el PIN para Pagos, pero usa una contraseña fuerte.
