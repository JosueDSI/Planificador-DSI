import logging
import os
from contextlib import asynccontextmanager
from threading import Lock

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from .database import Base, SessionLocal, engine
from .routes import router
from .seed import cargar_demo

_init_lock = Lock()
_inicializado = False
_logger = logging.getLogger("uvicorn.error")


def inicializar_bd() -> None:
    global _inicializado
    if _inicializado:
        return
    with _init_lock:
        if _inicializado:
            return
        motor = "PostgreSQL" if "postgresql" in engine.url.drivername else "SQLite"
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        _logger.info(
            "BASE DE DATOS CONECTADA: %s (%s)",
            motor,
            engine.url.render_as_string(hide_password=True),
        )
        Base.metadata.create_all(engine)
        if "postgresql" in engine.url.drivername:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE usuario ADD COLUMN IF NOT EXISTS debe_cambiar_clave BOOLEAN NOT NULL DEFAULT FALSE"))
                conn.execute(text("ALTER TABLE usuario ADD COLUMN IF NOT EXISTS intentos_fallidos INTEGER NOT NULL DEFAULT 0"))
                conn.execute(text("ALTER TABLE usuario ADD COLUMN IF NOT EXISTS bloqueado_hasta TIMESTAMP WITHOUT TIME ZONE NULL"))
        db = SessionLocal()
        try:
            cargar_demo(db)
        finally:
            db.close()
        _inicializado = True


@asynccontextmanager
async def vida(_app: FastAPI):
    inicializar_bd()
    yield


def _origenes_cors() -> list[str]:
    crudo = os.getenv("CORS_ORIGINS", "").strip()
    if crudo:
        return [origen.strip() for origen in crudo.split(",") if origen.strip()]
    return ["http://localhost:5173", "http://127.0.0.1:5173"]


app = FastAPI(title="Planificador DSI", lifespan=vida)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origenes_cors(),
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def asegurar_bd(request, call_next):
    inicializar_bd()
    return await call_next(request)


from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

app.include_router(router)

# Servir archivos estáticos (logo institucional, favicons, etc.)
_dir_estatica = os.path.join(os.path.dirname(__file__), "static")
if not os.path.exists(_dir_estatica):
    os.makedirs(_dir_estatica, exist_ok=True)
app.mount("/static", StaticFiles(directory=_dir_estatica), name="static")

_dir_frontend_dist = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "dist"))
_dir_assets = os.path.join(_dir_frontend_dist, "assets")
if os.path.exists(_dir_assets):
    app.mount("/assets", StaticFiles(directory=_dir_assets), name="assets")

_index_html = os.path.join(_dir_frontend_dist, "index.html")


@app.get("/{full_path:path}")
async def servir_frontend_spa(full_path: str):
    if os.path.exists(_index_html):
        return FileResponse(_index_html)
    return {"status": "ok", "message": "Planificador DSI API activo"}


