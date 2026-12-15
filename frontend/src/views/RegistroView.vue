<script setup>
import { computed, onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import { api } from "@/api";

const route = useRoute();
const roles = ref({});
const formulario = ref({
  nombre: "",
  email: "",
  password: "",
  fecha_nacimiento: "",
  rol: "",
  especialidad: "",
  codigo_referido: String(route.query.ref || ""),
});
const tarjeta = ref(null);
const mensaje = ref("");
const error = ref("");
const hoy = new Date().toISOString().slice(0, 10);

// Solo se muestran en el formulario los roles de registro público.
const rolesPublicos = computed(() =>
  Object.entries(roles.value)
    .filter(([, datos]) => datos.registro_publico)
    .map(([clave, datos]) => ({ clave, etiqueta: datos.etiqueta })),
);
const esProfesional = computed(() => formulario.value.rol === "profesional");

onMounted(async () => {
  try {
    roles.value = (await api("/config")).roles;
    if (rolesPublicos.value.length) formulario.value.rol = rolesPublicos.value[0].clave;
  } catch (e) {
    error.value = e.message;
  }
});

function elegirTarjeta(evento) {
  tarjeta.value = evento.target.files[0] || null;
}

async function registrar() {
  mensaje.value = "";
  error.value = "";
  try {
    const cuerpo = new FormData();
    for (const [campo, valor] of Object.entries(formulario.value)) {
      if (campo === "especialidad" && !esProfesional.value) continue;
      cuerpo.append(campo, valor);
    }
    if (esProfesional.value && tarjeta.value) cuerpo.append("tarjeta", tarjeta.value);
    mensaje.value = (await api("/auth/registro", { metodo: "POST", cuerpo })).mensaje;
    formulario.value.password = "";
  } catch (e) {
    error.value = e.message;
  }
}
</script>

<template>
  <div class="col-md-6">
    <h1 class="h3 mb-3">Registro</h1>
    <form @submit.prevent="registrar">
      <div class="mb-3">
        <label class="form-label" for="nombre">Nombre</label>
        <input id="nombre" v-model="formulario.nombre" class="form-control" maxlength="120" required />
      </div>
      <div class="mb-3">
        <label class="form-label" for="email">Correo</label>
        <input id="email" v-model="formulario.email" type="email" class="form-control" autocomplete="email" required />
      </div>
      <div class="mb-3">
        <label class="form-label" for="password">Contraseña (mínimo 6 caracteres)</label>
        <input id="password" v-model="formulario.password" type="password" class="form-control" autocomplete="new-password" minlength="8" required />
      </div>
      <div class="mb-3">
        <label class="form-label" for="fecha">Fecha de nacimiento</label>
        <input id="fecha" v-model="formulario.fecha_nacimiento" type="date" class="form-control" :max="hoy" required />
      </div>
      <div class="mb-3">
        <label class="form-label" for="rol">Tipo de cuenta</label>
        <select id="rol" v-model="formulario.rol" class="form-select">
          <option v-for="rol in rolesPublicos" :key="rol.clave" :value="rol.clave">{{ rol.etiqueta }}</option>
        </select>
      </div>
      <template v-if="esProfesional">
        <div class="mb-3">
          <label class="form-label" for="especialidad">Especialidad</label>
          <input id="especialidad" v-model="formulario.especialidad" class="form-control" maxlength="80" required />
        </div>
        <div class="mb-3">
          <label class="form-label" for="tarjeta">Foto de la tarjeta profesional (PNG o JPEG, máx. 5 MB)</label>
          <input id="tarjeta" type="file" class="form-control" accept="image/png,image/jpeg" required @change="elegirTarjeta" />
          <div class="form-text">Use una imagen de ejemplo: no suba documentos reales.</div>
        </div>
      </template>
      <div class="mb-3">
        <label class="form-label" for="referido">Código de referido (opcional)</label>
        <input id="referido" v-model="formulario.codigo_referido" class="form-control" maxlength="12" />
      </div>
      <div v-if="mensaje" class="alert alert-success py-2">{{ mensaje }}</div>
      <div v-if="error" class="alert alert-danger py-2">{{ error }}</div>
      <button type="submit" class="btn btn-dark">Registrarse</button>
    </form>
  </div>
</template>
