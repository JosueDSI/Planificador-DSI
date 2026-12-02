from datetime import date, time

from pydantic import BaseModel, Field, field_validator, model_validator

from .auth_utils import validar_clave_robusta, validar_email_corporativo


class ChecklistIn(BaseModel):
    id: int | None = None
    texto: str = Field(min_length=1, max_length=200)
    hecho: bool = False
    orden: int = 0

    @field_validator("texto")
    @classmethod
    def validar_texto(cls, valor: str) -> str:
        limpio = valor.strip()
        if not limpio:
            raise ValueError("El texto de la subtarea no puede estar vacío")
        return limpio


class ActividadIn(BaseModel):
    titulo: str = Field(min_length=1, max_length=180)
    descripcion: str = Field(default="", max_length=1000)
    observaciones: str = Field(default="", max_length=1000)
    categoria_id: int
    prioridad_id: int
    estado_id: int
    fecha: date
    hora_inicio: time
    hora_fin: time
    reportado_por: int | None = None
    asignado_a: int | None = None
    checklist: list[ChecklistIn] = []

    @field_validator("titulo")
    @classmethod
    def validar_titulo(cls, valor: str) -> str:
        limpio = valor.strip()
        if not limpio:
            raise ValueError("El nombre de la actividad no puede estar vacío")
        return limpio


class ComentarioIn(BaseModel):
    autor_id: int | None = None
    cuerpo: str = Field(min_length=1, max_length=1000)

    @field_validator("cuerpo")
    @classmethod
    def validar_cuerpo(cls, valor: str) -> str:
        limpio = valor.strip()
        if not limpio:
            raise ValueError("El comentario no puede estar vacío")
        return limpio


class EstadoIn(BaseModel):
    estado_id: int
    autor_id: int | None = None


# --- Autenticación y Usuarios ---


class LoginIn(BaseModel):
    identificador: str = Field(min_length=3, max_length=160)
    clave: str = Field(min_length=1, max_length=255)


class UsuarioCrearIn(BaseModel):
    nombre: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=160)
    usuario_acceso: str | None = Field(default=None, max_length=160)
    clave: str = Field(min_length=10, max_length=128)
    puesto_id: int | None = None
    es_admin: bool = False

    @field_validator("nombre")
    @classmethod
    def check_nombre(cls, v: str) -> str:
        limpio = v.strip()
        if len(limpio) < 2:
            raise ValueError("El nombre debe tener al menos 2 caracteres.")
        return limpio

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return validar_email_corporativo(v)

    @model_validator(mode="after")
    def check_clave_robusta(self) -> "UsuarioCrearIn":
        validar_clave_robusta(self.clave, self.email)
        return self


class RecuperarClaveIn(BaseModel):
    usuario_id: int
    nueva_clave: str = Field(min_length=10, max_length=128)

    @field_validator("nueva_clave")
    @classmethod
    def check_nueva_clave(cls, v: str) -> str:
        return validar_clave_robusta(v)


class CambiarMiClaveIn(BaseModel):
    clave_actual: str = Field(min_length=1, max_length=255)
    nueva_clave: str = Field(min_length=10, max_length=128)

    @field_validator("nueva_clave")
    @classmethod
    def check_nueva_clave(cls, v: str) -> str:
        return validar_clave_robusta(v)
