// Cliente mínimo para el backend. Todas las rutas son relativas (/api/...).

export class ErrorApi extends Error {
  constructor(mensaje, estado) {
    super(mensaje);
    this.estado = estado;
  }
}

const METODOS_SIN_CSRF = new Set(["GET", "HEAD", "OPTIONS"]);
let tokenCsrf = "";
let cargaTokenCsrf = null;

async function obtenerTokenCsrf() {
  if (tokenCsrf) return tokenCsrf;
  if (!cargaTokenCsrf) {
    cargaTokenCsrf = fetch("/api/auth/csrf", {
      method: "GET",
      credentials: "include",
      headers: { Accept: "application/json" },
      cache: "no-store",
    })
      .then(async (respuesta) => {
        const datos = await respuesta.json().catch(() => ({}));
        if (!respuesta.ok) {
          throw new ErrorApi(datos.error || "No fue posible obtener el token CSRF.", respuesta.status);
        }
        const token =
          respuesta.headers.get("X-CSRF-Token") ||
          datos.token ||
          datos.csrf_token ||
          datos.csrfToken;
        if (!token) throw new ErrorApi("La respuesta CSRF no contiene un token.");
        tokenCsrf = token;
        return tokenCsrf;
      })
      .finally(() => {
        cargaTokenCsrf = null;
      });
  }
  return cargaTokenCsrf;
}

export async function api(ruta, { metodo = "GET", cuerpo } = {}) {
  metodo = metodo.toUpperCase();
  const opciones = {
    method: metodo,
    credentials: "include",
    headers: { Accept: "application/json" },
  };
  if (!METODOS_SIN_CSRF.has(metodo)) {
    opciones.headers["X-CSRF-Token"] = await obtenerTokenCsrf();
    if (cuerpo instanceof FormData) {
      // Subida de archivos: el navegador fija el Content-Type multipart con su boundary.
      opciones.body = cuerpo;
    } else {
      opciones.headers["Content-Type"] = "application/json";
      opciones.body = JSON.stringify(cuerpo ?? {});
    }
  }
  const respuesta = await fetch(`/api${ruta}`, opciones);
  const datos = await respuesta.json().catch(() => ({}));
  if (!respuesta.ok) {
    throw new ErrorApi(datos.error || `Error ${respuesta.status}`, respuesta.status);
  }
  if (datos.csrf_token) tokenCsrf = datos.csrf_token;
  return datos;
}
