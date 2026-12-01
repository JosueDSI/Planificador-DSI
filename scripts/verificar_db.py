"""Verificación de solo lectura de la conexión activa a la base de datos.

No imprime contraseñas ni modifica datos.
Uso:
    .\\venv\\Scripts\\python.exe scripts\\verificar_db.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import text

from backend.app.database import ENV_CARGADO, ES_SQLITE, engine


def main() -> None:
    print(f"Archivo .env detectado : {ENV_CARGADO or 'Ninguno (usando variables de entorno / defecto)'}")
    print(f"Motor activo           : {'SQLite' if ES_SQLITE else 'PostgreSQL'}")
    print(f"URL (sin contraseña)   : {engine.url.render_as_string(hide_password=True)}")

    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
        if not ES_SQLITE:
            bd_actual = conn.execute(text("SELECT current_database()")).scalar()
            print(f"Base de datos actual   : {bd_actual}")
        for tabla in ("area", "usuario", "actividad"):
            try:
                total = conn.execute(text(f"SELECT COUNT(*) FROM {tabla}")).scalar()
                print(f"Registros en {tabla:<10}: {total}")
            except Exception as exc:
                print(f"Registros en {tabla:<10}: no disponible ({exc})")

    print("Estado de conexión     : OK")


if __name__ == "__main__":
    main()
