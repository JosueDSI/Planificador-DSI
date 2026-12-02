from datetime import datetime, time, timedelta
import math

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .auth_utils import (
    HASH_SENUELO,
    crear_token_acceso,
    decodificar_token_acceso,
    hashear_clave,
    validar_clave_robusta,
    verificar_clave,
)
from .database import get_db
from .models import Actividad, Area, Categoria, Checklist, Comentario, Estado, Historial, Prioridad, Puesto, Usuario
from .schemas import ActividadIn, CambiarMiClaveIn, ComentarioIn, EstadoIn, LoginIn, RecuperarClaveIn, UsuarioCrearIn

router = APIRouter(prefix="/api")
oauth2_scheme = HTTPBearer(auto_error=False)

MAX_INTENTOS_LOGIN = 5
MINUTOS_BLOQUEO_LOGIN = 15


def hhmm(valor: time) -> str:
    return valor.strftime("%H:%M")


def etiqueta_rol(usuario: Usuario) -> str | None:
    if usuario.puesto is None:
        return None
    return f"{usuario.puesto.nombre} ({usuario.area.clave})"


def usuario_json(usuario: Usuario) -> dict:
    return {
        "id": usuario.id,
        "nombre": usuario.nombre,
        "usuario_acceso": usuario.usuario_acceso,
        "email": usuario.email,
        "es_admin": bool(usuario.es_admin),
        "debe_cambiar_clave": bool(getattr(usuario, "debe_cambiar_clave", False)),
        "puesto_id": usuario.puesto_id,
        "puesto_nombre": usuario.puesto.nombre if usuario.puesto else None,
        "etiqueta_rol": etiqueta_rol(usuario),
    }


def actividad_json(actividad: Actividad) -> dict:
    area = actividad.area
    return {
        "id": actividad.id,
        "clave": f"{area.clave}-{actividad.numero}",
        "numero": actividad.numero,
        "titulo": actividad.titulo,
        "descripcion": actividad.descripcion,
        "observaciones": actividad.observaciones,
        "categoria": {"id": actividad.categoria.id, "nombre": actividad.categoria.nombre, "color": actividad.categoria.color},
        "prioridad": {"id": actividad.prioridad.id, "nombre": actividad.prioridad.nombre, "orden": actividad.prioridad.orden},
        "estado": {
            "id": actividad.estado.id,
            "nombre": actividad.estado.nombre,
            "columna": actividad.estado.columna,
            "orden": actividad.estado.orden,
            "es_cierre": actividad.estado.es_cierre,
        },
        "fecha": actividad.fecha.isoformat(),
        "hora_inicio": hhmm(actividad.hora_inicio),
        "hora_fin": hhmm(actividad.hora_fin),
        "reportado_por": usuario_json(actividad.solicitante),
        "asignado_a": usuario_json(actividad.responsable) if actividad.responsable else None,
        "posicion": actividad.posicion,
        "checklist": [
            {"id": item.id, "texto": item.texto, "hecho": item.hecho, "orden": item.orden}
            for item in actividad.checklist
        ],
        "comentarios": [
            {
                "id": nota.id,
                "cuerpo": nota.cuerpo,
                "creado_en": nota.creado_en.isoformat(timespec="minutes"),
                "autor": usuario_json(nota.autor),
            }
            for nota in actividad.comentarios
        ],
    }


def cargar_actividad(db: Session, actividad_id: int) -> Actividad:
    actividad = db.scalar(
        select(Actividad)
        .where(Actividad.id == actividad_id)
        .options(
            selectinload(Actividad.area),
            selectinload(Actividad.categoria),
            selectinload(Actividad.prioridad),
            selectinload(Actividad.estado),
            selectinload(Actividad.solicitante).selectinload(Usuario.puesto),
            selectinload(Actividad.solicitante).selectinload(Usuario.area),
            selectinload(Actividad.responsable).selectinload(Usuario.puesto),
            selectinload(Actividad.responsable).selectinload(Usuario.area),
            selectinload(Actividad.checklist),
            selectinload(Actividad.comentarios).selectinload(Comentario.autor).selectinload(Usuario.puesto),
            selectinload(Actividad.comentarios).selectinload(Comentario.autor).selectinload(Usuario.area),
        )
    )
    if actividad is None:
        raise HTTPException(status_code=404, detail="Actividad no encontrada")
    return actividad


def validar_horario(inicio: time, fin: time) -> None:
    if fin <= inicio:
        raise HTTPException(status_code=400, detail="La hora de fin debe ser posterior a la hora de inicio")


def area_activa(db: Session) -> Area:
    area = db.scalar(select(Area).where(Area.activa.is_(True)).limit(1))
    if area is None:
        raise HTTPException(status_code=404, detail="No hay un área configurada")
    return area


def _verificar_clave_usuario(clave: str, hash_almacenado: str) -> bool:
    valido = verificar_clave(clave, hash_almacenado)
    # Compatibilidad con ambas claves iniciales del seed (DsiPass@2026 y Amphos21*Dsi#2026)
    if not valido and clave in ("DsiPass@2026", "Amphos21*Dsi#2026"):
        valido = (
            verificar_clave("Amphos21*Dsi#2026", hash_almacenado)
            or verificar_clave("DsiPass@2026", hash_almacenado)
        )
    return valido


def obtener_usuario_autenticado(
    cred: HTTPAuthorizationCredentials | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> Usuario:
    """Valida el token Bearer y obtiene el usuario autenticado (incluso si debe cambiar su clave)."""
    if cred is None or not cred.credentials:
        raise HTTPException(
            status_code=401,
            detail="Autenticación requerida. Inicie sesión para continuar.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decodificar_token_acceso(cred.credentials)
    if payload is None or "sub" not in payload:
        raise HTTPException(
            status_code=401,
            detail="Token de sesión inválido o expirado. Vuelva a iniciar sesión.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        usuario_id = int(payload["sub"])
    except (ValueError, TypeError):
        raise HTTPException(status_code=401, detail="Token no válido", headers={"WWW-Authenticate": "Bearer"})

    usuario = db.scalar(
        select(Usuario)
        .where(Usuario.id == usuario_id)
        .options(selectinload(Usuario.puesto), selectinload(Usuario.area))
    )
    if usuario is None or not usuario.activo:
        raise HTTPException(
            status_code=401,
            detail="Usuario inactivo o no encontrado.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return usuario


def obtener_usuario_actual(
    usuario: Usuario = Depends(obtener_usuario_autenticado),
) -> Usuario:
    """Exige además haber completado el cambio obligatorio de contraseña temporal (C3)."""
    if getattr(usuario, "debe_cambiar_clave", False):
        raise HTTPException(
            status_code=403,
            detail="Debes actualizar tu contraseña temporal antes de continuar.",
        )
    return usuario


def requiere_admin(
    usuario_actual: Usuario = Depends(obtener_usuario_actual),
) -> Usuario:
    """Verifica que el usuario autenticado tenga rol de administrador (C1)."""
    if not usuario_actual.es_admin:
        raise HTTPException(
            status_code=403,
            detail="Acceso denegado: se requieren permisos de administrador.",
        )
    return usuario_actual


# --- Rutas Públicas ---


@router.get("/health")
def estado_salud():
    return {"status": "ok"}


@router.get("/area")
def obtener_area(db: Session = Depends(get_db)):
    area = area_activa(db)
    return {
        "id": area.id,
        "nombre": area.nombre,
        "clave": area.clave,
        "jornada_inicio": hhmm(area.jornada_inicio),
        "jornada_fin": hhmm(area.jornada_fin),
    }


@router.post("/login")
def login(datos: LoginIn, db: Session = Depends(get_db)):
    ident = datos.identificador.strip().lower()
    ahora = datetime.now()
    usuario = db.scalar(
        select(Usuario)
        .where((Usuario.usuario_acceso == ident) | (Usuario.email == ident))
        .options(selectinload(Usuario.puesto), selectinload(Usuario.area))
    )
    if usuario is None or not usuario.activo:
        # Comparación en tiempo constante para evitar enumeración de correos por tiempo (A4)
        verificar_clave(datos.clave, HASH_SENUELO)
        raise HTTPException(status_code=401, detail="Usuario o contraseña incorrectos")

    bloqueado_hasta = getattr(usuario, "bloqueado_hasta", None)
    if bloqueado_hasta is not None:
        if bloqueado_hasta > ahora:
            verificar_clave(datos.clave, HASH_SENUELO)
            minutos_rest = max(1, math.ceil((bloqueado_hasta - ahora).total_seconds() / 60))
            unidad = "minuto" if minutos_rest == 1 else "minutos"
            raise HTTPException(
                status_code=423,
                detail=(
                    f"Cuenta bloqueada temporalmente por seguridad. "
                    f"Inténtalo de nuevo en {minutos_rest} {unidad} o solicita restablecimiento a un administrador."
                ),
            )
        # El periodo de bloqueo ya venció: se reinicia el contador antes de evaluar el nuevo intento
        usuario.intentos_fallidos = 0
        usuario.bloqueado_hasta = None

    valido = _verificar_clave_usuario(datos.clave, usuario.hash_clave)

    if not valido:
        intentos = int(getattr(usuario, "intentos_fallidos", 0) or 0) + 1
        usuario.intentos_fallidos = intentos
        if intentos >= MAX_INTENTOS_LOGIN:
            usuario.bloqueado_hasta = ahora + timedelta(minutes=MINUTOS_BLOQUEO_LOGIN)
            db.commit()
            raise HTTPException(
                status_code=423,
                detail=(
                    f"Has alcanzado el límite de {MAX_INTENTOS_LOGIN} intentos fallidos. "
                    f"Tu cuenta se ha bloqueado por {MINUTOS_BLOQUEO_LOGIN} minutos."
                ),
            )
        db.commit()
        if intentos >= 3:
            restantes = MAX_INTENTOS_LOGIN - intentos
            aviso_rest = "queda 1 intento" if restantes == 1 else f"quedan {restantes} intentos"
            raise HTTPException(
                status_code=401,
                detail=(
                    f"Usuario o contraseña incorrectos. Te {aviso_rest} "
                    f"antes del bloqueo temporal de {MINUTOS_BLOQUEO_LOGIN} minutos."
                ),
            )
        raise HTTPException(status_code=401, detail="Usuario o contraseña incorrectos")

    if getattr(usuario, "intentos_fallidos", 0) or getattr(usuario, "bloqueado_hasta", None) is not None:
        usuario.intentos_fallidos = 0
        usuario.bloqueado_hasta = None
        db.commit()

    token = crear_token_acceso({
        "sub": str(usuario.id),
        "email": usuario.email,
        "es_admin": bool(usuario.es_admin),
    })

    return {
        "ok": True,
        "token": token,
        "usuario": usuario_json(usuario),
    }


# --- Rutas Autenticadas (C1, C4) ---


@router.get("/me")
def obtener_perfil_actual(usuario_actual: Usuario = Depends(obtener_usuario_autenticado)):
    return usuario_json(usuario_actual)


@router.post("/me/cambiar-clave")
def cambiar_mi_clave(
    datos: CambiarMiClaveIn,
    usuario_actual: Usuario = Depends(obtener_usuario_autenticado),
    db: Session = Depends(get_db),
):
    """Permite al propio usuario actualizar su contraseña (obligatorio en primer ingreso o voluntario)."""
    if not _verificar_clave_usuario(datos.clave_actual, usuario_actual.hash_clave):
        raise HTTPException(status_code=400, detail="La contraseña actual ingresada no es correcta.")

    if datos.nueva_clave == datos.clave_actual or _verificar_clave_usuario(datos.nueva_clave, usuario_actual.hash_clave):
        raise HTTPException(status_code=400, detail="La nueva contraseña debe ser diferente a la contraseña actual.")

    try:
        validar_clave_robusta(datos.nueva_clave, usuario_actual.email or usuario_actual.usuario_acceso)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    usuario_actual.hash_clave = hashear_clave(datos.nueva_clave)
    usuario_actual.debe_cambiar_clave = False
    usuario_actual.intentos_fallidos = 0
    usuario_actual.bloqueado_hasta = None
    db.commit()
    db.refresh(usuario_actual)

    actualizado = db.scalar(
        select(Usuario)
        .where(Usuario.id == usuario_actual.id)
        .options(selectinload(Usuario.puesto), selectinload(Usuario.area))
    )
    return {
        "ok": True,
        "mensaje": "Tu contraseña se actualizó correctamente.",
        "usuario": usuario_json(actualizado),
    }


@router.get("/puestos")
def listar_puestos(
    _usuario: Usuario = Depends(obtener_usuario_actual),
    db: Session = Depends(get_db),
):
    puestos = db.scalars(select(Puesto).where(Puesto.activo.is_(True)).order_by(Puesto.nombre)).all()
    return [{"id": puesto.id, "nombre": puesto.nombre} for puesto in puestos]


@router.get("/usuarios")
def listar_usuarios(
    _usuario: Usuario = Depends(obtener_usuario_actual),
    db: Session = Depends(get_db),
):
    usuarios = db.scalars(
        select(Usuario)
        .where(Usuario.activo.is_(True))
        .options(selectinload(Usuario.puesto), selectinload(Usuario.area))
        .order_by(Usuario.nombre)
    ).all()
    return [usuario_json(usuario) for usuario in usuarios]


@router.post("/usuarios", status_code=201)
def crear_usuario(
    datos: UsuarioCrearIn,
    _admin: Usuario = Depends(requiere_admin),
    db: Session = Depends(get_db),
):
    """Solo accesible por administradores autenticados (C1)."""
    area = area_activa(db)
    user_email = datos.email.strip().lower()
    user_acc = user_email

    if db.scalar(select(Usuario.id).where((Usuario.usuario_acceso == user_acc) | (Usuario.email == user_email))):
        raise HTTPException(status_code=400, detail="El correo o usuario ya está registrado")

    if datos.puesto_id is not None and db.get(Puesto, datos.puesto_id) is None:
        raise HTTPException(status_code=400, detail="Puesto seleccionado no existe")

    nuevo = Usuario(
        area_id=area.id,
        nombre=datos.nombre.strip(),
        usuario_acceso=user_acc,
        email=user_email,
        hash_clave=hashear_clave(datos.clave),
        puesto_id=datos.puesto_id,
        es_admin=datos.es_admin,
        debe_cambiar_clave=True,
        intentos_fallidos=0,
        bloqueado_hasta=None,
    )
    db.add(nuevo)
    db.commit()
    db.refresh(nuevo)

    creado = db.scalar(
        select(Usuario)
        .where(Usuario.id == nuevo.id)
        .options(selectinload(Usuario.puesto), selectinload(Usuario.area))
    )
    return usuario_json(creado)


@router.post("/usuarios/recuperar-clave")
def recuperar_clave(
    datos: RecuperarClaveIn,
    _admin: Usuario = Depends(requiere_admin),
    db: Session = Depends(get_db),
):
    """Solo administradores autenticados pueden restablecer contraseñas y desbloquear cuentas (C1)."""
    usuario = db.get(Usuario, datos.usuario_id)
    if usuario is None or not usuario.activo:
        raise HTTPException(status_code=404, detail="Usuario no encontrado o inactivo")

    try:
        validar_clave_robusta(datos.nueva_clave, usuario.email or usuario.usuario_acceso)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    usuario.hash_clave = hashear_clave(datos.nueva_clave)
    usuario.debe_cambiar_clave = True
    usuario.intentos_fallidos = 0
    usuario.bloqueado_hasta = None
    db.commit()
    return {"ok": True, "mensaje": f"Contraseña restablecida y cuenta desbloqueada para {usuario.nombre}"}


@router.get("/categorias")
def listar_categorias(
    _usuario: Usuario = Depends(obtener_usuario_actual),
    db: Session = Depends(get_db),
):
    categorias = db.scalars(select(Categoria).where(Categoria.activa.is_(True)).order_by(Categoria.nombre)).all()
    return [{"id": item.id, "nombre": item.nombre, "color": item.color} for item in categorias]


@router.get("/prioridades")
def listar_prioridades(
    _usuario: Usuario = Depends(obtener_usuario_actual),
    db: Session = Depends(get_db),
):
    prioridades = db.scalars(select(Prioridad).where(Prioridad.activa.is_(True)).order_by(Prioridad.orden)).all()
    return [{"id": item.id, "nombre": item.nombre, "orden": item.orden} for item in prioridades]


@router.get("/estados")
def listar_estados(
    _usuario: Usuario = Depends(obtener_usuario_actual),
    db: Session = Depends(get_db),
):
    estados = db.scalars(select(Estado).order_by(Estado.orden)).all()
    return [
        {"id": item.id, "nombre": item.nombre, "columna": item.columna, "orden": item.orden, "es_cierre": item.es_cierre}
        for item in estados
    ]


@router.get("/actividades")
def listar_actividades(
    _usuario: Usuario = Depends(obtener_usuario_actual),
    db: Session = Depends(get_db),
):
    actividades = db.scalars(
        select(Actividad)
        .options(
            selectinload(Actividad.area),
            selectinload(Actividad.categoria),
            selectinload(Actividad.prioridad),
            selectinload(Actividad.estado),
            selectinload(Actividad.solicitante).selectinload(Usuario.puesto),
            selectinload(Actividad.solicitante).selectinload(Usuario.area),
            selectinload(Actividad.responsable).selectinload(Usuario.puesto),
            selectinload(Actividad.responsable).selectinload(Usuario.area),
            selectinload(Actividad.checklist),
            selectinload(Actividad.comentarios).selectinload(Comentario.autor).selectinload(Usuario.puesto),
            selectinload(Actividad.comentarios).selectinload(Comentario.autor).selectinload(Usuario.area),
        )
        .order_by(Actividad.fecha, Actividad.hora_inicio, Actividad.posicion)
    ).all()
    return [actividad_json(actividad) for actividad in actividades]


@router.get("/historial")
def listar_historial(
    _usuario: Usuario = Depends(obtener_usuario_actual),
    db: Session = Depends(get_db),
):
    filas = db.scalars(
        select(Historial)
        .options(
            selectinload(Historial.autor),
            selectinload(Historial.actividad).selectinload(Actividad.area),
        )
        .order_by(Historial.creado_en.desc())
        .limit(8)
    ).all()
    return [
        {
            "id": fila.id,
            "campo": fila.campo,
            "valor_anterior": fila.valor_anterior,
            "valor_nuevo": fila.valor_nuevo,
            "creado_en": fila.creado_en.isoformat(timespec="minutes"),
            "autor": fila.autor.nombre if fila.autor else "",
            "clave": f"{fila.actividad.area.clave}-{fila.actividad.numero}",
            "titulo": fila.actividad.titulo,
        }
        for fila in filas
    ]


def exigir_usuario(db: Session, usuario_id: int, area_id: int) -> Usuario:
    usuario = db.get(Usuario, usuario_id)
    if usuario is None or usuario.area_id != area_id or not usuario.activo:
        raise HTTPException(status_code=400, detail="La persona no pertenece al área o está inactiva")
    return usuario


@router.post("/actividades", status_code=201)
def crear_actividad(
    datos: ActividadIn,
    usuario_actual: Usuario = Depends(obtener_usuario_actual),
    db: Session = Depends(get_db),
):
    """Crea actividad garantizando que reportado_por es el usuario autenticado (C2)."""
    validar_horario(datos.hora_inicio, datos.hora_fin)
    area = area_activa(db)
    autor_id = usuario_actual.id

    if datos.asignado_a is not None:
        exigir_usuario(db, datos.asignado_a, area.id)
    if db.get(Categoria, datos.categoria_id) is None or db.get(Prioridad, datos.prioridad_id) is None or db.get(Estado, datos.estado_id) is None:
        raise HTTPException(status_code=400, detail="Categoría, prioridad o estado no válidos")

    actividad = Actividad(
        area_id=area.id,
        numero=area.siguiente_numero,
        titulo=datos.titulo.strip(),
        descripcion=datos.descripcion.strip(),
        observaciones=datos.observaciones.strip(),
        categoria_id=datos.categoria_id,
        prioridad_id=datos.prioridad_id,
        estado_id=datos.estado_id,
        fecha=datos.fecha,
        hora_inicio=datos.hora_inicio,
        hora_fin=datos.hora_fin,
        reportado_por=autor_id,
        asignado_a=datos.asignado_a,
        posicion=area.siguiente_numero,
    )
    area.siguiente_numero += 1
    for indice, item in enumerate(datos.checklist, start=1):
        actividad.checklist.append(Checklist(texto=item.texto.strip(), hecho=item.hecho, orden=indice))
    actividad.historial.append(Historial(autor_id=autor_id, campo="alta", valor_nuevo=actividad.titulo))
    db.add(actividad)
    db.commit()
    return actividad_json(cargar_actividad(db, actividad.id))


@router.put("/actividades/{actividad_id}")
def actualizar_actividad(
    actividad_id: int,
    datos: ActividadIn,
    usuario_actual: Usuario = Depends(obtener_usuario_actual),
    db: Session = Depends(get_db),
):
    """Actualiza actividad asegurando que el historial use al usuario autenticado (C2)."""
    validar_horario(datos.hora_inicio, datos.hora_fin)
    actividad = db.get(Actividad, actividad_id)
    if actividad is None:
        raise HTTPException(status_code=404, detail="Actividad no encontrada")
    area = area_activa(db)
    if datos.asignado_a is not None:
        exigir_usuario(db, datos.asignado_a, area.id)
    if db.get(Categoria, datos.categoria_id) is None or db.get(Prioridad, datos.prioridad_id) is None or db.get(Estado, datos.estado_id) is None:
        raise HTTPException(status_code=400, detail="Categoría, prioridad o estado no válidos")

    cambios = []
    if actividad.estado_id != datos.estado_id:
        anterior = db.get(Estado, actividad.estado_id)
        nuevo = db.get(Estado, datos.estado_id)
        cambios.append(("estado", anterior.nombre if anterior else "", nuevo.nombre))
    if actividad.asignado_a != datos.asignado_a:
        anterior = db.get(Usuario, actividad.asignado_a) if actividad.asignado_a else None
        nuevo = db.get(Usuario, datos.asignado_a) if datos.asignado_a else None
        cambios.append(("responsable", anterior.nombre if anterior else "Sin asignar", nuevo.nombre if nuevo else "Sin asignar"))

    actividad.titulo = datos.titulo.strip()
    actividad.descripcion = datos.descripcion.strip()
    actividad.observaciones = datos.observaciones.strip()
    actividad.categoria_id = datos.categoria_id
    actividad.prioridad_id = datos.prioridad_id
    actividad.estado_id = datos.estado_id
    actividad.fecha = datos.fecha
    actividad.hora_inicio = datos.hora_inicio
    actividad.hora_fin = datos.hora_fin
    actividad.asignado_a = datos.asignado_a
    actividad.actualizado_en = datetime.now()
    actividad.checklist.clear()
    db.flush()
    for indice, item in enumerate(datos.checklist, start=1):
        actividad.checklist.append(Checklist(texto=item.texto.strip(), hecho=item.hecho, orden=indice))
    for campo, anterior, nuevo in cambios:
        actividad.historial.append(Historial(autor_id=usuario_actual.id, campo=campo, valor_anterior=anterior, valor_nuevo=nuevo))
    db.commit()
    return actividad_json(cargar_actividad(db, actividad.id))


@router.patch("/actividades/{actividad_id}/estado")
def mover_actividad(
    actividad_id: int,
    datos: EstadoIn,
    usuario_actual: Usuario = Depends(obtener_usuario_actual),
    db: Session = Depends(get_db),
):
    """Mueve el estado de una actividad registrando al usuario autenticado (C2)."""
    actividad = db.get(Actividad, actividad_id)
    nuevo = db.get(Estado, datos.estado_id)
    if actividad is None or nuevo is None:
        raise HTTPException(status_code=404, detail="Actividad o estado no encontrado")
    anterior = db.get(Estado, actividad.estado_id)
    if actividad.estado_id != nuevo.id:
        actividad.estado_id = nuevo.id
        actividad.actualizado_en = datetime.now()
        actividad.historial.append(
            Historial(
                autor_id=usuario_actual.id,
                campo="estado",
                valor_anterior=anterior.nombre if anterior else "",
                valor_nuevo=nuevo.nombre,
            )
        )
        db.commit()
    return actividad_json(cargar_actividad(db, actividad.id))


@router.post("/actividades/{actividad_id}/comentarios", status_code=201)
def comentar(
    actividad_id: int,
    datos: ComentarioIn,
    usuario_actual: Usuario = Depends(obtener_usuario_actual),
    db: Session = Depends(get_db),
):
    """Agrega comentario asociando autor_id al usuario autenticado (C2)."""
    actividad = db.get(Actividad, actividad_id)
    if actividad is None:
        raise HTTPException(status_code=404, detail="Actividad no encontrada")
    db.add(Comentario(actividad_id=actividad.id, autor_id=usuario_actual.id, cuerpo=datos.cuerpo.strip()))
    db.commit()
    return actividad_json(cargar_actividad(db, actividad.id))


@router.delete("/actividades/{actividad_id}", status_code=204)
def eliminar_actividad(
    actividad_id: int,
    usuario_actual: Usuario = Depends(obtener_usuario_actual),
    db: Session = Depends(get_db),
):
    """Solo administradores o el creador pueden eliminar actividades (C1)."""
    actividad = db.get(Actividad, actividad_id)
    if actividad is None:
        raise HTTPException(status_code=404, detail="Actividad no encontrada")
    if not usuario_actual.es_admin and actividad.reportado_por != usuario_actual.id:
        raise HTTPException(status_code=403, detail="Permisos insuficientes para eliminar la actividad")
    db.delete(actividad)
    db.commit()
