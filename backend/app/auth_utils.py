import base64
import hashlib
import hmac
import json
import os
import re
import time

MIN_LONGITUD_CLAVE = 10
DOMINIO_CORPORATIVO = "amphos21.com"

RE_MAYUSCULA = re.compile(r"[A-ZÁÉÍÓÚÑ]")
RE_MINUSCULA = re.compile(r"[a-záéíóúñ]")
RE_NUMERO = re.compile(r"\d")
RE_SIMBOLO = re.compile(r"[^A-Za-zÁÉÍÓÚÑáéíóúñ0-9\s]")

SECRET_KEY = os.getenv("SECRET_KEY", "amphos21-planificador-dsi-token-secret-key-2026")


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("utf-8")


def _b64url_decode(data: str) -> bytes:
    padding = 4 - (len(data) % 4)
    if padding and padding != 4:
        data += "=" * padding
    return base64.urlsafe_b64decode(data)


def crear_token_acceso(datos: dict, expira_minutos: int = 60 * 24 * 7) -> str:
    ahora = int(time.time())
    expira = ahora + (expira_minutos * 60)
    payload = {**datos, "iat": ahora, "exp": expira}

    header = {"alg": "HS256", "typ": "JWT"}
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))

    firma_input = f"{header_b64}.{payload_b64}".encode("utf-8")
    firma = hmac.new(SECRET_KEY.encode("utf-8"), firma_input, hashlib.sha256).digest()
    firma_b64 = _b64url_encode(firma)

    return f"{header_b64}.{payload_b64}.{firma_b64}"


def decodificar_token_acceso(token: str) -> dict | None:
    try:
        partes = token.strip().split(".")
        if len(partes) != 3:
            return None
        header_b64, payload_b64, firma_b64 = partes
        firma_input = f"{header_b64}.{payload_b64}".encode("utf-8")
        firma_esperada = hmac.new(SECRET_KEY.encode("utf-8"), firma_input, hashlib.sha256).digest()
        firma_recibida = _b64url_decode(firma_b64)
        if not hmac.compare_digest(firma_esperada, firma_recibida):
            return None
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        exp = payload.get("exp")
        if exp and int(time.time()) > exp:
            return None
        return payload
    except Exception:
        return None


def hashear_clave(clave: str) -> str:
    salt = os.urandom(16).hex()
    h = hashlib.pbkdf2_hmac("sha256", clave.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()
    return f"{salt}${h}"


def verificar_clave(clave: str, hash_almacenado: str) -> bool:
    if not hash_almacenado or "$" not in hash_almacenado:
        return False
    salt, h = hash_almacenado.split("$", 1)
    calculado = hashlib.pbkdf2_hmac("sha256", clave.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()
    return hmac.compare_digest(h, calculado)


# Hash señuelo precalculado al iniciar para comparación en tiempo constante cuando el usuario no existe (A4)
HASH_SENUELO = hashear_clave("Senuelo*AntiEnumeracion#2026")


def validar_clave_robusta(clave: str, identificador: str = "") -> str:
    """Valida requisitos de contraseña según política ISO 27001 acordada."""
    if not clave or len(clave) < MIN_LONGITUD_CLAVE:
        raise ValueError(f"La contraseña debe tener al menos {MIN_LONGITUD_CLAVE} caracteres.")
    if any(ch.isspace() for ch in clave):
        raise ValueError("La contraseña no debe contener espacios en blanco.")
    if not RE_MAYUSCULA.search(clave):
        raise ValueError("La contraseña debe incluir al menos una letra mayúscula.")
    if not RE_MINUSCULA.search(clave):
        raise ValueError("La contraseña debe incluir al menos una letra minúscula.")
    if not RE_NUMERO.search(clave):
        raise ValueError("La contraseña debe incluir al menos un número.")
    if not RE_SIMBOLO.search(clave):
        raise ValueError("La contraseña debe incluir al menos un símbolo especial (ej. @ # * $ ! %).")

    ident_limpio = (identificador or "").strip().lower()
    if ident_limpio:
        clave_baja = clave.lower()
        parte_local = ident_limpio.split("@", 1)[0]
        if ident_limpio in clave_baja or (len(parte_local) >= 3 and parte_local in clave_baja):
            raise ValueError("La contraseña no puede contener tu usuario ni correo corporativo.")

    return clave


def validar_email_corporativo(email: str) -> str:
    """Exige formato válido y dominio estricto @amphos21.com."""
    email = email.strip().lower()
    patron = rf"^[a-z0-9][\w\.\-]*@{re.escape(DOMINIO_CORPORATIVO)}$"
    if not re.match(patron, email):
        raise ValueError(f"Solo se permiten correos corporativos @{DOMINIO_CORPORATIVO} (ej. usuario@{DOMINIO_CORPORATIVO}).")
    return email
