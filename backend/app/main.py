import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from .config import get_settings
from .db import get_engine
from .routers import auth, entries, github, invoices, payments, projects, reports, users

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

app = FastAPI(title="Control de horas", docs_url="/api/docs", openapi_url="/api/openapi.json")

origins = [o.strip() for o in get_settings().CORS_ORIGINS.split(",") if o.strip()]
if origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type", "X-Payments-Token"],
    )

for r in (auth.router, users.router, projects.router, entries.router, reports.router, payments.router, invoices.router, github.router):
    app.include_router(r)


@app.get("/api/health")
def health():
    with get_engine().connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok"}
