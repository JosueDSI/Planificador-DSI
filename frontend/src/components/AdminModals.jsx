import { useMemo, useState } from "react";
import { api } from "../api";
import Icono from "./Icono";
import Modal from "./Modal";
import { BotonCarga, CampoClave } from "./ui";

const MIN_CLAVE = 10;
const DOMINIO_PERMITIDO = "amphos21.com";
const RE_EMAIL_AMPHOS = /^[a-z0-9][\w.-]*@amphos21\.com$/i;
const USUARIO_VACIO = { nombre: "", email: "", puesto_id: "", clave: "", es_admin: false };

export function evaluarReglasClave(clave = "", identificador = "") {
  const tieneContenido = clave.length > 0;
  const sinEspacios = !/\s/.test(clave);
  const identLimpio = (identificador || "").trim().toLowerCase();
  const parteLocal = identLimpio.split("@")[0] || "";
  const claveBaja = clave.toLowerCase();
  const contieneIdentidad =
    tieneContenido &&
    Boolean(identLimpio) &&
    (claveBaja.includes(identLimpio) || (parteLocal.length >= 3 && claveBaja.includes(parteLocal)));

  const reglas = [
    { id: "longitud", texto: `Mínimo ${MIN_CLAVE} caracteres`, ok: clave.length >= MIN_CLAVE },
    { id: "mayuscula", texto: "Al menos 1 letra mayúscula", ok: /[A-ZÁÉÍÓÚÑ]/.test(clave) },
    { id: "minuscula", texto: "Al menos 1 letra minúscula", ok: /[a-záéíóúñ]/.test(clave) },
    { id: "numero", texto: "Al menos 1 número (0–9)", ok: /\d/.test(clave) },
    {
      id: "simbolo",
      texto: "1 símbolo especial (@ # * $ ! %) y sin espacios",
      ok: /[^A-Za-zÁÉÍÓÚÑáéíóúñ0-9\s]/.test(clave) && sinEspacios,
    },
    {
      id: "identidad",
      texto: "No contiene tu usuario ni correo",
      ok: tieneContenido && !contieneIdentidad,
    },
  ];

  return {
    reglas,
    esValida: reglas.every((r) => r.ok),
    tieneContenido,
  };
}

function ChecklistClave({ clave, identificador }) {
  const { reglas, tieneContenido } = useMemo(() => evaluarReglasClave(clave, identificador), [clave, identificador]);

  return (
    <ul className="list-unstyled row g-1 mt-2 mb-0 p-2 rounded border bg-light mini-texto" aria-label="Requisitos de contraseña">
      {reglas.map((regla) => {
        const estadoClase = regla.ok
          ? "text-success fw-semibold"
          : tieneContenido
            ? "text-danger"
            : "text-secondary";
        return (
          <li key={regla.id} className={`col-12 col-sm-6 d-flex align-items-center gap-1 ${estadoClase}`}>
            <span aria-hidden="true" className="d-inline-flex align-items-center flex-shrink-0">
              {regla.ok ? <Icono nombre="check" tam={13} /> : <span style={{ width: 13, textAlign: "center" }}>•</span>}
            </span>
            <span>{regla.texto}</span>
          </li>
        );
      })}
    </ul>
  );
}

function Mensajes({ error, exito }) {
  return (
    <>
      {error && (
        <div className="alert alert-danger py-2 small d-flex gap-2" role="alert">
          <Icono nombre="alert" className="mt-1 flex-shrink-0" />
          <span>{error}</span>
        </div>
      )}
      {exito && (
        <div className="alert alert-success py-2 small d-flex gap-2" role="status">
          <Icono nombre="check" className="mt-1 flex-shrink-0" />
          <span>{exito}</span>
        </div>
      )}
    </>
  );
}

export function CrearUsuarioModal({ puestos, onCerrar, onCreado }) {
  const [datos, setDatos] = useState(USUARIO_VACIO);
  const [verClave, setVerClave] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState("");
  const [exito, setExito] = useState("");
  const sinPuestos = !puestos?.length;

  const emailTrim = datos.email.trim().toLowerCase();
  const emailInvalido = emailTrim.length > 0 && !RE_EMAIL_AMPHOS.test(emailTrim);
  const { esValida: claveValida, tieneContenido: claveEscrita } = useMemo(
    () => evaluarReglasClave(datos.clave, emailTrim),
    [datos.clave, emailTrim]
  );

  const actualizar = (campo) => (evento) => {
    const valor = evento.target.type === "checkbox" ? evento.target.checked : evento.target.value;
    setDatos((previo) => ({ ...previo, [campo]: valor }));
    setExito("");
  };

  async function enviar(evento) {
    evento.preventDefault();
    if (enviando || sinPuestos || emailInvalido || !claveValida) return;
    setEnviando(true);
    setError("");
    setExito("");
    try {
      const creado = await api.crearUsuario({
        nombre: datos.nombre.trim(),
        email: emailTrim,
        usuario_acceso: emailTrim,
        puesto_id: datos.puesto_id ? Number(datos.puesto_id) : null,
        clave: datos.clave,
        es_admin: datos.es_admin,
      });
      setExito(
        `Usuario ${creado?.nombre || datos.nombre.trim()} creado (${emailTrim}). Al iniciar sesión por primera vez deberá elegir su contraseña personal.`
      );
      setDatos(USUARIO_VACIO);
      onCreado?.(creado);
    } catch (err) {
      setError(err.message);
    } finally {
      setEnviando(false);
    }
  }

  return (
    <Modal
      titulo="Crear usuario"
      subtitulo="Da de alta a una persona del área"
      onCerrar={() => !enviando && onCerrar()}
      onSubmit={enviar}
      ancho={560}
      pie={
        <div className="d-flex justify-content-end gap-2 w-100">
          <button type="button" className="btn btn-light btn-sm" onClick={onCerrar} disabled={enviando}>
            Cerrar
          </button>
          <BotonCarga
            type="submit"
            className="btn btn-primary btn-sm px-3"
            cargando={enviando}
            textoCargando="Creando…"
            disabled={sinPuestos || !RE_EMAIL_AMPHOS.test(emailTrim) || !claveValida || datos.nombre.trim().length < 2 || !datos.puesto_id}
          >
            Crear usuario
          </BotonCarga>
        </div>
      }
    >
      <Mensajes error={error} exito={exito} />
      {sinPuestos && (
        <div className="alert alert-warning py-2 small" role="alert">
          No se pudieron cargar los puestos. Recarga la página antes de crear usuarios.
        </div>
      )}
      <div className="mb-3">
        <label htmlFor="nu-nombre" className="form-label small">
          Nombre y apellido *
        </label>
        <input
          id="nu-nombre"
          className="form-control"
          required
          minLength={2}
          maxLength={120}
          autoComplete="off"
          placeholder="Ej. Ana Martínez"
          value={datos.nombre}
          onChange={actualizar("nombre")}
        />
      </div>
      <div className="mb-3">
        <label htmlFor="nu-email" className="form-label small">
          Correo corporativo (@{DOMINIO_PERMITIDO}) *
        </label>
        <input
          id="nu-email"
          type="email"
          className={`form-control ${emailInvalido ? "is-invalid" : ""}`}
          required
          maxLength={160}
          autoComplete="off"
          placeholder={`usuario@${DOMINIO_PERMITIDO}`}
          value={datos.email}
          onChange={actualizar("email")}
          aria-invalid={emailInvalido || undefined}
          aria-describedby="nu-email-ayuda"
        />
        <div id="nu-email-ayuda" className={`form-text mini-texto ${emailInvalido ? "text-danger" : ""}`}>
          {emailInvalido
            ? `Solo se aceptan cuentas corporativas @${DOMINIO_PERMITIDO}.`
            : `Será su identificador para iniciar sesión (exclusivamente @${DOMINIO_PERMITIDO}).`}
        </div>
      </div>
      <div className="mb-3">
        <label htmlFor="nu-puesto" className="form-label small">
          Puesto / Cargo *
        </label>
        <select id="nu-puesto" className="form-select" required disabled={sinPuestos} value={datos.puesto_id} onChange={actualizar("puesto_id")}>
          <option value="">Selecciona un puesto…</option>
          {(puestos || []).map((puesto) => (
            <option key={puesto.id} value={puesto.id}>
              {puesto.nombre}
            </option>
          ))}
        </select>
      </div>
      <div className="mb-3">
        <label htmlFor="nu-clave" className="form-label small">
          Contraseña temporal inicial *
        </label>
        <CampoClave
          id="nu-clave"
          required
          minLength={MIN_CLAVE}
          autoComplete="new-password"
          placeholder="••••••••••"
          value={datos.clave}
          visible={verClave}
          invalido={claveEscrita && !claveValida}
          onAlternar={() => setVerClave((v) => !v)}
          onChange={actualizar("clave")}
        />
        <ChecklistClave clave={datos.clave} identificador={emailTrim} />
        <div className="form-text mini-texto mt-1">
          Compártela por un canal seguro. El sistema le pedirá cambiarla al iniciar sesión.
        </div>
      </div>
      <div className="form-check">
        <input type="checkbox" className="form-check-input" id="nu-admin" checked={datos.es_admin} onChange={actualizar("es_admin")} />
        <label className="form-check-label small" htmlFor="nu-admin">
          Privilegios de administrador (gestión de usuarios y asignaciones)
        </label>
      </div>
    </Modal>
  );
}

export function RestablecerClaveModal({ usuarios, onCerrar }) {
  const [datos, setDatos] = useState({ usuario_id: "", nueva_clave: "", confirmar: "" });
  const [verClave, setVerClave] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState("");
  const [exito, setExito] = useState("");

  const usuarioSeleccionado = useMemo(
    () => usuarios.find((u) => u.id === Number(datos.usuario_id)),
    [usuarios, datos.usuario_id]
  );
  const identObjetivo = usuarioSeleccionado?.email || usuarioSeleccionado?.usuario_acceso || "";
  const { esValida: claveValida, tieneContenido: claveEscrita } = useMemo(
    () => evaluarReglasClave(datos.nueva_clave, identObjetivo),
    [datos.nueva_clave, identObjetivo]
  );
  const noCoincide = datos.confirmar.length > 0 && datos.confirmar !== datos.nueva_clave;

  const actualizar = (campo) => (evento) => {
    setDatos((previo) => ({ ...previo, [campo]: evento.target.value }));
    setExito("");
  };

  async function enviar(evento) {
    evento.preventDefault();
    if (enviando || !datos.usuario_id || !claveValida || noCoincide || datos.confirmar !== datos.nueva_clave) return;
    setEnviando(true);
    setError("");
    setExito("");
    try {
      const respuesta = await api.recuperarClave(Number(datos.usuario_id), datos.nueva_clave);
      setExito(respuesta?.mensaje || "Contraseña restablecida con éxito");
      setDatos({ usuario_id: "", nueva_clave: "", confirmar: "" });
    } catch (err) {
      setError(err.message);
    } finally {
      setEnviando(false);
    }
  }

  return (
    <Modal
      titulo="Restablecer contraseña"
      subtitulo="Asigna una clave temporal y desbloquea la cuenta si estaba retenida"
      onCerrar={() => !enviando && onCerrar()}
      onSubmit={enviar}
      ancho={540}
      pie={
        <div className="d-flex justify-content-end gap-2 w-100">
          <button type="button" className="btn btn-light btn-sm" onClick={onCerrar} disabled={enviando}>
            Cerrar
          </button>
          <BotonCarga
            type="submit"
            className="btn btn-primary btn-sm px-3"
            cargando={enviando}
            textoCargando="Guardando…"
            disabled={!datos.usuario_id || !claveValida || noCoincide || !datos.confirmar}
          >
            Guardar contraseña
          </BotonCarga>
        </div>
      }
    >
      <Mensajes error={error} exito={exito} />
      <div className="mb-3">
        <label htmlFor="rc-usuario" className="form-label small">
          Persona *
        </label>
        <select id="rc-usuario" className="form-select" required value={datos.usuario_id} onChange={actualizar("usuario_id")}>
          <option value="">Selecciona una persona…</option>
          {usuarios.map((usuario) => (
            <option key={usuario.id} value={usuario.id}>
              {usuario.nombre} ({usuario.email || usuario.usuario_acceso})
            </option>
          ))}
        </select>
      </div>
      <div className="mb-3">
        <label htmlFor="rc-clave" className="form-label small">
          Nueva contraseña temporal *
        </label>
        <CampoClave
          id="rc-clave"
          required
          minLength={MIN_CLAVE}
          autoComplete="new-password"
          placeholder="••••••••••"
          value={datos.nueva_clave}
          visible={verClave}
          invalido={claveEscrita && !claveValida}
          onAlternar={() => setVerClave((v) => !v)}
          onChange={actualizar("nueva_clave")}
        />
        <ChecklistClave clave={datos.nueva_clave} identificador={identObjetivo} />
      </div>
      <div className="mb-1">
        <label htmlFor="rc-confirmar" className="form-label small">
          Confirmar contraseña *
        </label>
        <input
          id="rc-confirmar"
          type={verClave ? "text" : "password"}
          className={`form-control ${noCoincide ? "is-invalid" : ""}`}
          required
          autoComplete="new-password"
          placeholder="••••••••••"
          value={datos.confirmar}
          onChange={actualizar("confirmar")}
          aria-invalid={noCoincide || undefined}
        />
        {noCoincide && <div className="invalid-feedback">Las contraseñas no coinciden.</div>}
        <div className="form-text mini-texto mt-1">
          La persona deberá cambiar esta contraseña temporal apenas inicie sesión.
        </div>
      </div>
    </Modal>
  );
}

export function CambiarMiClaveModal({ usuario, obligatorio = false, onCerrar, onActualizada, onCerrarSesion }) {
  const [datos, setDatos] = useState({ clave_actual: "", nueva_clave: "", confirmar: "" });
  const [verActual, setVerActual] = useState(false);
  const [verNueva, setVerNueva] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState("");

  const identUsuario = usuario?.email || usuario?.usuario_acceso || "";
  const { esValida: claveValida, tieneContenido: claveEscrita } = useMemo(
    () => evaluarReglasClave(datos.nueva_clave, identUsuario),
    [datos.nueva_clave, identUsuario]
  );
  const igualActual =
    datos.clave_actual.length > 0 && datos.nueva_clave.length > 0 && datos.nueva_clave === datos.clave_actual;
  const noCoincide = datos.confirmar.length > 0 && datos.confirmar !== datos.nueva_clave;

  const actualizar = (campo) => (evento) => {
    setDatos((previo) => ({ ...previo, [campo]: evento.target.value }));
    setError("");
  };

  async function enviar(evento) {
    evento.preventDefault();
    if (enviando || !datos.clave_actual || !claveValida || igualActual || noCoincide || datos.confirmar !== datos.nueva_clave) return;
    setEnviando(true);
    setError("");
    try {
      const respuesta = await api.cambiarMiClave(datos.clave_actual, datos.nueva_clave);
      onActualizada?.(respuesta?.usuario, respuesta?.mensaje || "Contraseña actualizada correctamente");
    } catch (err) {
      setError(err.message);
      setEnviando(false);
    }
  }

  return (
    <Modal
      titulo={obligatorio ? "Actualización obligatoria de contraseña" : "Cambiar mi contraseña"}
      subtitulo={
        obligatorio
          ? `Hola ${usuario?.nombre || ""}, define tu contraseña personal para acceder al sistema`
          : `${usuario?.nombre || ""} · ${identUsuario}`
      }
      onCerrar={obligatorio ? null : () => !enviando && onCerrar?.()}
      onSubmit={enviar}
      ancho={540}
      pie={
        <div className="d-flex justify-content-between align-items-center gap-2 w-100">
          {obligatorio ? (
            <button type="button" className="btn btn-outline-secondary btn-sm" onClick={onCerrarSesion} disabled={enviando}>
              Cerrar sesión
            </button>
          ) : (
            <button type="button" className="btn btn-light btn-sm ms-auto" onClick={onCerrar} disabled={enviando}>
              Cancelar
            </button>
          )}
          <BotonCarga
            type="submit"
            className="btn btn-primary btn-sm px-3"
            cargando={enviando}
            textoCargando="Actualizando…"
            disabled={!datos.clave_actual || !claveValida || igualActual || noCoincide || !datos.confirmar}
          >
            Guardar nueva contraseña
          </BotonCarga>
        </div>
      }
    >
      {obligatorio && (
        <div className="alert alert-warning py-2 small d-flex align-items-start gap-2" role="status">
          <Icono nombre="key" className="mt-1 flex-shrink-0" />
          <span>
            Estás ingresando con una contraseña temporal o recién restablecida. Por seguridad debes elegir una clave personal nueva antes de continuar.
          </span>
        </div>
      )}
      <Mensajes error={error} exito="" />
      <div className="mb-3">
        <label htmlFor="mc-actual" className="form-label small">
          {obligatorio ? "Contraseña temporal actual *" : "Contraseña actual *"}
        </label>
        <CampoClave
          id="mc-actual"
          data-autofocus
          required
          autoComplete="current-password"
          placeholder="••••••••••"
          value={datos.clave_actual}
          visible={verActual}
          onAlternar={() => setVerActual((v) => !v)}
          onChange={actualizar("clave_actual")}
        />
      </div>
      <div className="mb-3">
        <label htmlFor="mc-nueva" className="form-label small">
          Nueva contraseña personal *
        </label>
        <CampoClave
          id="mc-nueva"
          required
          minLength={MIN_CLAVE}
          autoComplete="new-password"
          placeholder="••••••••••"
          value={datos.nueva_clave}
          visible={verNueva}
          invalido={(claveEscrita && !claveValida) || igualActual}
          onAlternar={() => setVerNueva((v) => !v)}
          onChange={actualizar("nueva_clave")}
        />
        {igualActual && (
          <div className="text-danger mini-texto mt-1 fw-semibold">
            La nueva contraseña debe ser diferente a tu contraseña actual.
          </div>
        )}
        <ChecklistClave clave={datos.nueva_clave} identificador={identUsuario} />
      </div>
      <div className="mb-1">
        <label htmlFor="mc-confirmar" className="form-label small">
          Confirmar nueva contraseña *
        </label>
        <input
          id="mc-confirmar"
          type={verNueva ? "text" : "password"}
          className={`form-control ${noCoincide ? "is-invalid" : ""}`}
          required
          autoComplete="new-password"
          placeholder="••••••••••"
          value={datos.confirmar}
          onChange={actualizar("confirmar")}
          aria-invalid={noCoincide || undefined}
        />
        {noCoincide && <div className="invalid-feedback">Las contraseñas no coinciden.</div>}
      </div>
    </Modal>
  );
}
