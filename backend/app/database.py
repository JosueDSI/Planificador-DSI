import os
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker


def _leer_texto_env(ruta: Path) -> str:
    """Lee un archivo .env manejando UTF-8, UTF-8 con BOM y UTF-16 (PowerShell)."""
    crudo = ruta.read_bytes()
    if crudo.startswith((b"\xff\xfe", b"\xfe\xff")):
        return crudo.decode("utf-16")
    if crudo.startswith(b"\xef\xbb\xbf"):
        return crudo.decode("utf-8-sig")
    try:
        return crudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return crudo.decode("latin-1")


def _cargar_env() -> Path | None:
    """Carga variables desde .env sin sobrescribir variables ya definidas en el entorno/contenedor."""
    posibles_env = [
        Path.cwd() / ".env",
        Path(__file__).resolve().parent.parent.parent / ".env",
        Path(__file__).resolve().parent.parent / ".env",
    ]
    for ruta in posibles_env:
        if not ruta.is_file():
            continue
        try:
            contenido = _leer_texto_env(ruta)
            for linea in contenido.splitlines():
                linea = linea.lstrip("\ufeff").strip()
                if not linea or linea.startswith("#") or "=" not in linea:
                    continue
                if linea.startswith("export "):
                    linea = linea[7:].strip()
                clave, valor = linea.split("=", 1)
                clave = clave.lstrip("\ufeff").strip()
                valor = valor.strip()
                if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in ("'", '"'):
                    valor = valor[1:-1]
                if clave and clave not in os.environ:
                    os.environ[clave] = valor
            return ruta
        except Exception:
            continue
    return None


ENV_CARGADO = _cargar_env()


def _resolver_database_url() -> str:
    env_url = os.getenv("DATABASE_URL", "").lstrip("\ufeff").strip()
    if env_url:
        if env_url.startswith("postgres://"):
            return env_url.replace("postgres://", "postgresql+psycopg2://", 1)
        if env_url.startswith("postgresql://") and not env_url.startswith("postgresql+"):
            return env_url.replace("postgresql://", "postgresql+psycopg2://", 1)
        return env_url

    if os.getenv("ENFORCE_PROD_DB", "0").strip() == "1":
        raise RuntimeError(
            "ENFORCE_PROD_DB=1 está activo pero DATABASE_URL no está configurada. "
            "Defina DATABASE_URL en el entorno o en el archivo .env para conectar a PostgreSQL."
        )

    if os.getenv("VERCEL"):
        import logging

        logging.getLogger("uvicorn.error").critical(
            "CRÍTICO C5: Ejecutando en Vercel sin DATABASE_URL. "
            "SQLite en /tmp es efímero y se reiniciará en cada arranque en frío. "
            "Configure DATABASE_URL (PostgreSQL) en Vercel."
        )
        data_dir = Path("/tmp")
    else:
        data_dir = Path(__file__).resolve().parent.parent / "data"
        data_dir.mkdir(parents=True, exist_ok=True)

    return f"sqlite:///{(data_dir / 'planificador.db').as_posix()}"


DATABASE_URL = _resolver_database_url()
ES_SQLITE = DATABASE_URL.startswith("sqlite")

_engine_kwargs: dict = {
    "pool_pre_ping": True,
}
if ES_SQLITE:
    _engine_kwargs["connect_args"] = {"check_same_thread": False}
    _engine_kwargs["pool_recycle"] = -1
else:
    _engine_kwargs["pool_recycle"] = 300
    _engine_kwargs["pool_size"] = 5
    _engine_kwargs["max_overflow"] = 10

engine = create_engine(DATABASE_URL, **_engine_kwargs)

if ES_SQLITE:
    @event.listens_for(engine, "connect")
    def configurar_sqlite(dbapi_connection, _):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        try:
            cursor.execute("PRAGMA table_info(usuario)")
            cols = [col[1] for col in cursor.fetchall()]
            if cols:
                if "debe_cambiar_clave" not in cols:
                    cursor.execute("ALTER TABLE usuario ADD COLUMN debe_cambiar_clave BOOLEAN DEFAULT 0")
                if "intentos_fallidos" not in cols:
                    cursor.execute("ALTER TABLE usuario ADD COLUMN intentos_fallidos INTEGER DEFAULT 0")
                if "bloqueado_hasta" not in cols:
                    cursor.execute("ALTER TABLE usuario ADD COLUMN bloqueado_hasta DATETIME")
        except Exception:
            pass
        cursor.close()


class Base(DeclarativeBase):
    pass


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
