// El navegador conserva solamente metadatos para renderizar la interfaz.
// La cookie de autenticación es HttpOnly y nunca se consulta desde JavaScript.
import { reactive } from "vue";
import { api } from "./api";

function leerGuardado() {
  try {
    return JSON.parse(localStorage.getItem("usuario"));
  } catch {
    return null;
  }
}

export const sesion = reactive({
  usuario: leerGuardado(),

  iniciar(usuario) {
    this.usuario = usuario;
    localStorage.setItem("usuario", JSON.stringify(usuario));
  },

  async salir() {
    await api("/auth/salir", { metodo: "POST" }).catch(() => {});
    this.usuario = null;
    localStorage.removeItem("usuario");
  },

  async restaurar() {
    try {
      const datos = await api("/auth/yo");
      this.iniciar(datos.usuario);
    } catch {
      this.usuario = null;
      localStorage.removeItem("usuario");
    }
  },

  activa() {
    return this.usuario !== null;
  },
});
