<script setup>
// Directorio de profesionales — responsable: Alejandro.
// Seguridad: todo se pinta con interpolación {{ }} para que Vue escape el HTML.
import { onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { api } from "@/api";
import { sesion } from "@/sesion";

const route = useRoute();
const router = useRouter();
const termino = ref(typeof route.query.q === "string" ? route.query.q : "");
const buscado = ref("");
const resultados = ref([]);
const error = ref("");
const cargando = ref(false);

async function buscar() {
  error.value = "";
  cargando.value = true;
  router.replace({ query: termino.value ? { q: termino.value } : {} });
  try {
    resultados.value = (await api(`/directorio?q=${encodeURIComponent(termino.value)}`)).resultados;
    buscado.value = termino.value;
  } catch (e) {
    error.value = e.message;
  } finally {
    cargando.value = false;
  }
}

function agendar(profesional) {
  router.push({ path: "/consultas", query: { profesional: String(profesional.id) } });
}

onMounted(buscar);
</script>

<template>
  <div class="col-lg-9">
    <h1 class="h3 mb-1">Directorio de profesionales</h1>
    <p class="text-muted">Profesionales de salud verificados en la plataforma.</p>
    <form class="d-flex gap-2 mb-3" @submit.prevent="buscar">
      <label class="visually-hidden" for="buscar-profesional">Buscar profesional</label>
      <input id="buscar-profesional" v-model="termino" class="form-control" maxlength="80" placeholder="Buscar por nombre o especialidad" />
      <button type="submit" class="btn btn-dark" :disabled="cargando">Buscar</button>
    </form>
    <p v-if="buscado" class="text-secondary">Resultados para: <strong>{{ buscado }}</strong></p>
    <div v-if="error" class="alert alert-danger py-2">{{ error }}</div>
    <p v-if="!cargando && !error && resultados.length === 0" class="text-muted">No se encontraron profesionales.</p>
    <ul class="list-group">
      <li
        v-for="profesional in resultados"
        :key="profesional.id"
        class="list-group-item d-flex justify-content-between align-items-center gap-3"
      >
        <div>
          <div class="fw-semibold">{{ profesional.nombre }}</div>
          <div class="small text-secondary">{{ profesional.especialidad || "Sin especialidad registrada" }}</div>
        </div>
        <div class="d-flex align-items-center gap-2">
          <span class="badge text-bg-light border">{{ profesional.costo_consulta }} créditos</span>
          <button
            v-if="sesion.usuario?.rol === 'paciente'"
            type="button"
            class="btn btn-sm btn-primary"
            @click="agendar(profesional)"
          >
            Agendar
          </button>
        </div>
      </li>
    </ul>
    <p v-if="!sesion.usuario" class="small text-muted mt-3">
      <RouterLink to="/ingresar">Ingrese</RouterLink> como paciente para agendar una consulta.
    </p>
  </div>
</template>
