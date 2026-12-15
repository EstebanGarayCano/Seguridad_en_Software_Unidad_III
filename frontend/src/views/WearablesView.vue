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
const dias = ref(1);
const sincronizando = ref(false);
const resultado = ref("");
const errorSync = ref("");
const metricas = ref([]);
const filtro = ref("");
const siguiente = ref(null);
const cargandoHistorial = ref(false);
const errorHistorial = ref("");
const etiquetas = {
  "heart-rate": "Frecuencia cardíaca",
  "step-count": "Pasos",
  "oxygen-saturation": "Oxígeno en sangre",
  "sleep-duration": "Horas de sueño",
};
const unidades = { "beats/min": "lat/min", steps: "pasos", "%": "%", h: "h" };
const fechaLocal = new Intl.DateTimeFormat("es-CO", { dateStyle: "short", timeStyle: "short" });

async function cargarHistorial(agregar = false) {
  cargandoHistorial.value = true;
  errorHistorial.value = "";
  if (!agregar) {
    metricas.value = [];
    siguiente.value = null;
  }
  try {
    const params = new URLSearchParams();
    if (filtro.value) params.set("tipo", filtro.value);
    if (agregar) params.set("antes", siguiente.value);
    const datos = await api(`/wearables/metricas?${params}`);
    metricas.value = agregar ? metricas.value.concat(datos.metricas) : datos.metricas;
    siguiente.value = datos.siguiente;
  } catch (error) {
    errorHistorial.value = error.message;
  } finally {
    cargandoHistorial.value = false;
  }
}

async function sincronizar() {
  if (sincronizando.value) return;
  sincronizando.value = true;
  resultado.value = "";
  errorSync.value = "";
  try {
    const datos = await api("/wearables/sincronizar", { metodo: "POST", cuerpo: { dias: dias.value } });
    resultado.value = `Lecturas recibidas: ${datos.recibidas}. Nuevas: ${datos.nuevas}.`;
    await cargarHistorial();
  } catch (error) {
    errorSync.value = error.message;
  } finally {
    sincronizando.value = false;
  }
}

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
onMounted(cargarHistorial);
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
        <button type="submit" class="btn btn-primary" :disabled="!nombre || !tipo">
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
      <button type="button" class="btn btn-link" :disabled="guardando" @click="cargarDispositivos">Reintentar</button>
    </div>
    <p v-else-if="!dispositivos.length" class="text-secondary">Aún no tienes dispositivos vinculados.</p>
    <ul v-else class="list-group">
      <li v-for="dispositivo in dispositivos" :key="dispositivo.id" class="list-group-item">
        <strong>{{ dispositivo.nombre }}</strong>
        <span class="ms-2 text-secondary">{{ dispositivo.tipo }}</span>
      </li>
    </ul>
    <section class="card card-body my-4">
      <h2 class="h5">Sincronizar métricas</h2>
      <p class="text-secondary">Importa las lecturas del simulador de Open mHealth a tu perfil.</p>
      <form @submit.prevent="sincronizar">
        <label for="periodo" class="form-label">Últimos días (1 a 30)</label>
        <div class="d-flex gap-2 align-items-center flex-wrap">
          <input id="periodo" v-model.number="dias" type="number" min="1" max="30" step="1" required
                 class="form-control w-auto" :disabled="sincronizando" />
          <button type="submit" class="btn btn-primary" :disabled="!dispositivos.length || sincronizando || cargandoHistorial">
            {{ sincronizando ? "Sincronizando…" : "Sincronizar métricas" }}
          </button>
        </div>
      </form>
      <p v-if="!cargando && !errorLista && !dispositivos.length" class="mt-2 mb-0">Vincula un dispositivo para sincronizar.</p>
      <p v-if="resultado" class="text-success mt-2 mb-0" role="status">{{ resultado }}</p>
      <p v-if="errorSync" class="text-danger mt-2 mb-0" role="alert">{{ errorSync }}</p>
    </section>
    <section>
      <h2 class="h5">Historial de métricas</h2>
      <label for="metrica" class="form-label">Métrica</label>
      <select id="metrica" v-model="filtro" class="form-select mb-3" :disabled="cargandoHistorial || sincronizando"
              @change="cargarHistorial()">
        <option value="">Todas las métricas</option>
        <option v-for="(etiqueta, clave) in etiquetas" :key="clave" :value="clave">{{ etiqueta }}</option>
      </select>
      <div v-if="errorHistorial" class="alert alert-danger" role="alert">
        {{ errorHistorial }}
        <button type="button" class="btn btn-link" :disabled="sincronizando" @click="cargarHistorial()">Reintentar</button>
      </div>
      <p v-if="cargandoHistorial" role="status">Cargando historial…</p>
      <p v-else-if="!errorHistorial && !metricas.length">Todavía no hay lecturas para esta selección.</p>
      <div v-if="metricas.length" class="table-responsive">
        <table class="table">
          <thead><tr><th>Fecha y hora local</th><th>Métrica</th><th>Valor</th><th>Unidad</th></tr></thead>
          <tbody>
            <tr v-for="fila in metricas" :key="fila.id">
              <td>{{ fechaLocal.format(new Date(fila.medido_en)) }}</td><td>{{ etiquetas[fila.tipo] }}</td>
              <td>{{ Number(fila.valor).toLocaleString("es-CO") }}</td><td>{{ unidades[fila.unidad] || fila.unidad }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <button v-if="siguiente" type="button" class="btn btn-outline-secondary" :disabled="cargandoHistorial || sincronizando"
              @click="cargarHistorial(true)">Ver lecturas anteriores</button>
    </section>
  </div>
</template>
