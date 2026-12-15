<script setup>
// Referidos y puntos (Esteban)
import { computed, onMounted, ref } from "vue";
import { api } from "@/api";

const datos = ref(null);
const meses = ref(1);
const mensaje = ref("");
const error = ref("");

const enlace = computed(() => (datos.value?.codigo ? `${location.origin}/registro?ref=${datos.value.codigo}` : ""));

async function cargar() {
  try {
    datos.value = await api("/registro/mi-referido");
  } catch (e) {
    error.value = e.message;
  }
}

async function canjear() {
  mensaje.value = "";
  error.value = "";
  try {
    mensaje.value = (await api("/registro/canjear", { metodo: "POST", cuerpo: { meses: Number(meses.value) } })).mensaje;
    await cargar();
  } catch (e) {
    error.value = e.message;
  }
}

onMounted(cargar);
</script>

<template>
  <div class="col-lg-8">
    <h1 class="h3 mb-3">Programa de referidos</h1>
    <div v-if="error" class="alert alert-danger py-2">{{ error }}</div>
    <div v-if="datos">
      <p>
        Su código: <code class="fs-5">{{ datos.codigo }}</code><br />
        <small class="text-secondary">Enlace para compartir: {{ enlace }}</small>
      </p>
      <p>
        Por cada persona que complete su registro con su código, usted suma <strong>{{ datos.puntos_por_referido }}</strong> puntos.
      </p>
      <ul>
        <li>Puntos acumulados: <strong>{{ datos.puntos }}</strong></li>
        <li>Personas referidas: <strong>{{ datos.referidos }}</strong></li>
        <li>Premium hasta: <strong>{{ datos.premium_hasta || "sin suscripción premium" }}</strong></li>
      </ul>
      <h2 class="h5 mt-4">Canjear por suscripción premium</h2>
      <p class="text-secondary">{{ datos.puntos_por_mes }} puntos = 1 mes.</p>
      <form class="d-flex gap-2 align-items-center" @submit.prevent="canjear">
        <label class="visually-hidden" for="meses-premium">Meses de suscripción</label>
        <input id="meses-premium" v-model="meses" type="number" min="1" max="12" class="form-control w-auto" />
        <span>mes(es)</span>
        <button type="submit" class="btn btn-dark">Canjear</button>
      </form>
      <div v-if="mensaje" class="alert alert-success py-2 mt-3">{{ mensaje }}</div>
    </div>
  </div>
</template>
