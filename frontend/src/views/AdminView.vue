<script setup>
// Administración: solicitudes de profesionales de salud (Esteban)
import { onMounted, ref, watch } from "vue";
import { api } from "@/api";

const estado = ref("pendiente");
const solicitudes = ref([]);
const tarjetaAbierta = ref(null);
const motivos = ref({});
const mensaje = ref("");
const error = ref("");
const cargando = ref(false);

async function cargar() {
  error.value = "";
  try {
    solicitudes.value = (await api(`/registro/solicitudes?estado=${estado.value}`)).solicitudes;
  } catch (e) {
    error.value = e.message;
  }
}

async function resolver(solicitud, accion) {
  mensaje.value = "";
  error.value = "";
  cargando.value = true;
  try {
    const cuerpo = accion === "rechazar" ? { motivo: motivos.value[solicitud.id] || "" } : {};
    mensaje.value = (await api(`/registro/solicitudes/${solicitud.id}/${accion}`, { metodo: "POST", cuerpo })).mensaje;
    tarjetaAbierta.value = null;
    await cargar();
  } catch (e) {
    error.value = e.message;
    await cargar();
  } finally {
    cargando.value = false;
  }
}

function alternarTarjeta(id) {
  tarjetaAbierta.value = tarjetaAbierta.value === id ? null : id;
}

watch(estado, cargar);
onMounted(cargar);
</script>

<template>
  <div class="col-lg-10">
    <h1 class="h3 mb-3">Solicitudes de profesionales</h1>
    <p class="text-secondary">
      El robot precomprueba cada minuto la estructura documental de profesionales mayores de edad.
      La aprobación o rechazo final siempre se realiza aquí.
    </p>
    <div class="mb-3 d-flex gap-2 align-items-center">
      <label class="form-label mb-0" for="estado">Estado</label>
      <select id="estado" v-model="estado" class="form-select w-auto">
        <option value="pendiente">Pendientes</option>
        <option value="activo">Activos</option>
        <option value="rechazado">Rechazados</option>
      </select>
      <button type="button" class="btn btn-outline-dark btn-sm" @click="cargar">Actualizar</button>
    </div>
    <div v-if="mensaje" class="alert alert-success py-2">{{ mensaje }}</div>
    <div v-if="error" class="alert alert-danger py-2">{{ error }}</div>
    <p v-if="!solicitudes.length" class="text-secondary">No hay solicitudes en este estado.</p>
    <div v-for="s in solicitudes" :key="s.id" class="card mb-3">
      <div class="card-body">
        <div class="d-flex justify-content-between flex-wrap gap-2">
          <div>
            <strong>{{ s.nombre }}</strong> <span class="text-secondary">&lt;{{ s.email }}&gt;</span><br />
            <small class="text-secondary">
              {{ s.especialidad || "Sin especialidad" }} · Nació: {{ s.fecha_nacimiento || "—" }} ·
              Tarjeta: {{ s.tiene_tarjeta ? "adjunta" : "no adjunta" }} ·
              {{ s.documentacion_validada ? "Prevalidada por el robot" : "Pendiente de prevalidación estructural" }}
            </small>
          </div>
          <span class="badge text-bg-secondary align-self-start">{{ s.estado }}</span>
        </div>
        <div v-if="s.tiene_tarjeta" class="mt-2">
          <button type="button" class="btn btn-outline-secondary btn-sm" @click="alternarTarjeta(s.id)">
            {{ tarjetaAbierta === s.id ? "Ocultar tarjeta" : "Ver tarjeta" }}
          </button>
          <div v-if="tarjetaAbierta === s.id" class="mt-2">
            <img :src="`/api/registro/solicitudes/${s.id}/tarjeta`" alt="Tarjeta profesional" class="img-fluid border rounded tarjeta-profesional" />
          </div>
        </div>
        <div v-if="s.estado === 'pendiente'" class="mt-3 d-flex gap-2 flex-wrap">
          <button type="button" class="btn btn-success btn-sm" :disabled="cargando" @click="resolver(s, 'aprobar')">Aprobar</button>
          <label class="visually-hidden" :for="`motivo-${s.id}`">Motivo del rechazo</label>
          <input :id="`motivo-${s.id}`" v-model="motivos[s.id]" class="form-control form-control-sm w-auto" placeholder="Motivo (opcional)" maxlength="255" />
          <button type="button" class="btn btn-danger btn-sm" :disabled="cargando" @click="resolver(s, 'rechazar')">Rechazar</button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.tarjeta-profesional {
  max-height: 320px;
}
</style>
