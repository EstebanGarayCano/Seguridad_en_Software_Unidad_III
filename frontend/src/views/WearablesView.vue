<script setup>
import { onMounted, ref } from "vue";
import { api } from "@/api";

const dispositivos = ref([]);
const nombre = ref("");
const tipo = ref("");
const cargando = ref(true);
const guardando = ref(false);
const errorLista = ref("");
const errorFormulario = ref("");
const confirmacion = ref("");

async function cargarDispositivos() {
  cargando.value = true;
  errorLista.value = "";
  try {
    const datos = await api("/wearables/dispositivos");
    dispositivos.value = datos.dispositivos;
  } catch (error) {
    errorLista.value = error.message;
  } finally {
    cargando.value = false;
  }
}

async function vincular() {
  if (guardando.value) return;
  guardando.value = true;
  errorFormulario.value = "";
  confirmacion.value = "";
  try {
    const { dispositivo } = await api("/wearables/dispositivos", {
      metodo: "POST",
      cuerpo: { nombre: nombre.value, tipo: tipo.value },
    });
    dispositivos.value.unshift(dispositivo);
    confirmacion.value = `Se vinculó el dispositivo «${dispositivo.nombre}».`;
    nombre.value = "";
    tipo.value = "";
  } catch (error) {
    errorFormulario.value = error.message;
  } finally {
    guardando.value = false;
  }
}

onMounted(cargarDispositivos);
</script>

<template>
  <div class="col-lg-8">
    <h1 class="h3 mb-4">Mis dispositivos</h1>
    <form class="card card-body mb-4" @submit.prevent="vincular">
      <h2 class="h5 mb-3">Vincular un dispositivo</h2>
      <fieldset :disabled="guardando || cargando">
        <div class="mb-3">
          <label for="wearable-nombre" class="form-label">Nombre del dispositivo</label>
          <input id="wearable-nombre" v-model.trim="nombre" class="form-control" maxlength="80" required />
        </div>
        <div class="mb-3">
          <label for="wearable-tipo" class="form-label">Tipo de dispositivo</label>
          <input id="wearable-tipo" v-model.trim="tipo" class="form-control" maxlength="40"
                 placeholder="Por ejemplo, reloj o pulsera" required />
        </div>
        <button class="btn btn-primary" :disabled="!nombre || !tipo">
          {{ guardando ? "Vinculando…" : "Vincular dispositivo" }}
        </button>
      </fieldset>
      <p v-if="errorFormulario" class="text-danger mt-2 mb-0" role="alert">{{ errorFormulario }}</p>
      <p v-if="confirmacion" class="text-success mt-2 mb-0" role="status">{{ confirmacion }}</p>
    </form>

    <h2 class="h5">Dispositivos vinculados</h2>
    <p v-if="cargando" role="status">Cargando dispositivos…</p>
    <div v-else-if="errorLista" class="alert alert-danger">
      <span role="alert">{{ errorLista }}</span>
      <button class="btn btn-link" :disabled="guardando" @click="cargarDispositivos">Reintentar</button>
    </div>
    <p v-else-if="!dispositivos.length" class="text-secondary">Aún no tienes dispositivos vinculados.</p>
    <ul v-else class="list-group">
      <li v-for="dispositivo in dispositivos" :key="dispositivo.id" class="list-group-item">
        <strong>{{ dispositivo.nombre }}</strong>
        <span class="ms-2 text-secondary">{{ dispositivo.tipo }}</span>
      </li>
    </ul>
  </div>
</template>
