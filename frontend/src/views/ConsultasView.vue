<script setup>
// Consultas virtuales — responsable: Alejandro.
// Paciente: agenda (cobro en créditos al confirmar), consentimientos e historial.
// Profesional: historial, notas clínicas y métricas del paciente (con su consentimiento).
// La interfaz solo organiza la información: quién puede hacer qué lo decide el backend.
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { api } from "@/api";
import { sesion } from "@/sesion";

const route = useRoute();
const rol = computed(() => sesion.usuario?.rol);

const NOMBRES_METRICAS = {
  "heart-rate": "Frecuencia cardíaca",
  "step-count": "Pasos",
  "oxygen-saturation": "Oxígeno en sangre",
  "sleep-duration": "Horas de sueño",
};
const ESTADOS = {
  agendada: { texto: "Agendada", clase: "text-bg-primary" },
  realizada: { texto: "Realizada", clase: "text-bg-success" },
  cancelada: { texto: "Cancelada", clase: "text-bg-secondary" },
};

const consultas = ref([]);
const saldo = ref(0);
const profesionales = ref([]);
const consentimientos = ref([]);
const mensaje = ref("");
const error = ref("");
const cargando = ref(false);

// ---------------------------------------------------------------- utilidades
function hoyLocal() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function fechaLegible(valor) {
  if (!valor) return "";
  const [fecha, hora] = valor.split("T");
  return `${fecha} ${hora || ""}`.trim();
}

function avisar(texto) {
  mensaje.value = texto;
  error.value = "";
}

function fallar(e) {
  error.value = e?.message || String(e);
  mensaje.value = "";
}

async function cargarHistorial() {
  const datos = await api("/consultas");
  consultas.value = datos.consultas;
  saldo.value = datos.saldo;
}

async function cargarConsentimientos() {
  consentimientos.value = (await api("/consultas/consentimientos")).consentimientos;
}

async function cargarTodo() {
  cargando.value = true;
  error.value = "";
  try {
    const tareas = [cargarHistorial(), cargarConsentimientos()];
    if (rol.value === "paciente") {
      tareas.push(api("/consultas/profesionales").then((d) => (profesionales.value = d.profesionales)));
    }
    const resultados = await Promise.allSettled(tareas);
    const rechazado = resultados.find((resultado) => resultado.status === "rejected");
    if (rechazado) fallar(rechazado.reason);
  } finally {
    cargando.value = false;
  }
}

// ------------------------------------------------------- Paciente: agendar
const formulario = ref({
  profesional_id: Number(route.query.profesional) || null,
  fecha: hoyLocal(),
  hora: "",
});
const ocupados = ref([]);

const profesionalElegido = computed(() =>
  profesionales.value.find((p) => p.id === formulario.value.profesional_id),
);

const turnos = computed(() => {
  const lista = [];
  const ahora = new Date();
  for (let h = 7; h < 19; h++) {
    for (const m of [0, 30]) {
      const hora = `${String(h).padStart(2, "0")}:${m === 0 ? "00" : "30"}`;
      const valor = `${formulario.value.fecha}T${hora}`;
      const pasado = new Date(valor) <= ahora;
      lista.push({ hora, valor, disponible: !pasado && !ocupados.value.includes(valor) });
    }
  }
  return lista;
});

async function cargarOcupados() {
  formulario.value.hora = "";
  ocupados.value = [];
  if (!formulario.value.profesional_id || !formulario.value.fecha) return;
  try {
    const q = `profesional_id=${formulario.value.profesional_id}&fecha=${formulario.value.fecha}`;
    ocupados.value = (await api(`/consultas/horarios-ocupados?${q}`)).ocupados;
  } catch (e) {
    fallar(e);
  }
}

watch(() => [formulario.value.profesional_id, formulario.value.fecha], cargarOcupados);

async function agendar() {
  const profesional = profesionalElegido.value;
  if (!profesional || !formulario.value.hora) return;
  const confirmado = window.confirm(
    `¿Confirmar la consulta con ${profesional.nombre} el ${formulario.value.fecha} a las ` +
      `${formulario.value.hora.split("T")[1]}? Se descontarán ${profesional.costo_consulta} créditos.`,
  );
  if (!confirmado) return;
  cargando.value = true;
  try {
    const datos = await api("/consultas", {
      metodo: "POST",
      cuerpo: { profesional_id: profesional.id, fecha_hora: formulario.value.hora },
    });
    avisar(datos.mensaje);
    await Promise.all([cargarHistorial(), cargarConsentimientos(), cargarOcupados()]);
  } catch (e) {
    fallar(e);
  } finally {
    cargando.value = false;
  }
}

async function cancelar(consulta) {
  if (!window.confirm("¿Cancelar esta consulta? Los créditos se devolverán al paciente.")) return;
  cargando.value = true;
  try {
    avisar((await api(`/consultas/${consulta.id}/cancelar`, { metodo: "POST" })).mensaje);
    seleccionada.value = null;
    await Promise.all([cargarHistorial(), cargarConsentimientos()]);
  } catch (e) {
    fallar(e);
  } finally {
    cargando.value = false;
  }
}

// ------------------------------------------------- Paciente: consentimientos
async function cambiarConsentimiento(fila, tipo) {
  const otorgado = !fila[tipo];
  try {
    const datos = await api("/consultas/consentimientos", {
      metodo: "PUT",
      cuerpo: { profesional_id: fila.profesional_id, tipo, otorgado },
    });
    fila[tipo] = otorgado;
    avisar(datos.mensaje);
  } catch (e) {
    fallar(e);
  }
}

// ---------------------------------------------- Detalle de una consulta
const seleccionada = ref(null);
const notas = ref({ diagnostico_resumido: "", notas_clinicas: "" });
const metricas = ref(null);
const errorMetricas = ref("");

function seleccionar(consulta) {
  if (seleccionada.value?.id === consulta.id) {
    seleccionada.value = null;
    return;
  }
  seleccionada.value = consulta;
  notas.value = {
    diagnostico_resumido: consulta.diagnostico_resumido || "",
    notas_clinicas: consulta.notas_clinicas || "",
  };
  metricas.value = null;
  errorMetricas.value = "";
}

async function guardarNotas() {
  cargando.value = true;
  try {
    const datos = await api(`/consultas/${seleccionada.value.id}/notas`, { metodo: "PUT", cuerpo: notas.value });
    avisar(datos.mensaje);
    const id = seleccionada.value.id;
    await cargarHistorial();
    seleccionada.value = consultas.value.find((c) => c.id === id) || null;
  } catch (e) {
    fallar(e);
  } finally {
    cargando.value = false;
  }
}

async function verMetricas() {
  errorMetricas.value = "";
  metricas.value = null;
  try {
    metricas.value = (await api(`/consultas/${seleccionada.value.id}/metricas`)).metricas;
  } catch (e) {
    errorMetricas.value = e.message;
  }
}

const consentimientosRecibidos = computed(() => {
  // Profesional: agrupa por paciente los tipos autorizados.
  const porPaciente = {};
  for (const c of consentimientos.value) {
    porPaciente[c.paciente_id] ??= { nombre: c.paciente_nombre, tipos: [] };
    porPaciente[c.paciente_id].tipos.push(c.tipo === "metricas" ? "métricas" : "alertas");
  }
  return Object.values(porPaciente);
});

onMounted(cargarTodo);
</script>

<template>
  <div class="col-xl-11">
    <div class="d-flex justify-content-between align-items-center mb-3">
      <h1 class="h3 mb-0">Consultas virtuales</h1>
      <span v-if="rol === 'paciente'" class="badge text-bg-dark fs-6">Saldo: {{ saldo }} créditos</span>
    </div>

    <div v-if="mensaje" class="alert alert-success py-2">{{ mensaje }}</div>
    <div v-if="error" class="alert alert-danger py-2">{{ error }}</div>

    <!-- ============================== Paciente: agendar -->
    <div v-if="rol === 'paciente'" class="card mb-4">
      <div class="card-body">
        <h2 class="h5">Agendar una consulta</h2>
        <form class="row g-3" @submit.prevent="agendar">
          <div class="col-md-5">
            <label class="form-label" for="profesional">Profesional</label>
            <select id="profesional" v-model.number="formulario.profesional_id" class="form-select">
              <option :value="null" disabled>Seleccione un profesional</option>
              <option v-for="p in profesionales" :key="p.id" :value="p.id">
                {{ p.nombre }} — {{ p.especialidad || "General" }} ({{ p.costo_consulta }} créditos)
              </option>
            </select>
          </div>
          <div class="col-md-3">
            <label class="form-label" for="fecha">Fecha</label>
            <input id="fecha" v-model="formulario.fecha" type="date" class="form-control" :min="hoyLocal()" />
          </div>
          <div class="col-md-4">
            <label class="form-label" for="hora">Turno (30 min)</label>
            <select id="hora" v-model="formulario.hora" class="form-select" :disabled="!formulario.profesional_id">
              <option value="" disabled>Seleccione un turno</option>
              <option v-for="t in turnos" :key="t.valor" :value="t.valor" :disabled="!t.disponible">
                {{ t.hora }}{{ t.disponible ? "" : " (no disponible)" }}
              </option>
            </select>
          </div>
          <div class="col-12 d-flex align-items-center gap-3">
            <button type="submit" class="btn btn-primary" :disabled="cargando || !profesionalElegido || !formulario.hora">
              Confirmar y pagar {{ profesionalElegido ? profesionalElegido.costo_consulta : "" }} créditos
            </button>
            <span
              v-if="profesionalElegido && profesionalElegido.costo_consulta > saldo"
              class="text-danger small"
            >
              Su saldo no alcanza para esta consulta.
            </span>
          </div>
        </form>
      </div>
    </div>

    <!-- ============================== Paciente: consentimientos -->
    <div v-if="rol === 'paciente'" class="card mb-4">
      <div class="card-body">
        <h2 class="h5">Consentimientos</h2>
        <p class="text-muted small mb-2">
          Decida qué profesionales pueden ver sus métricas del wearable y recibir sus alertas de salud.
          Solo aparecen los profesionales con los que tiene consultas. Puede revocar el permiso cuando quiera.
        </p>
        <p v-if="consentimientos.length === 0" class="text-muted small mb-0">Aún no tiene consultas con profesionales.</p>
        <table v-else class="table table-sm align-middle mb-0">
          <thead>
            <tr><th>Profesional</th><th>Ver mis métricas</th><th>Recibir mis alertas</th></tr>
          </thead>
          <tbody>
            <tr v-for="fila in consentimientos" :key="fila.profesional_id">
              <td>{{ fila.profesional_nombre }}</td>
              <td v-for="tipo in ['metricas', 'alertas']" :key="tipo">
                <div class="form-check form-switch">
                  <input
                    :id="`consentimiento-${fila.profesional_id}-${tipo}`"
                    class="form-check-input"
                    type="checkbox"
                    role="switch"
                    :aria-label="`${tipo === 'metricas' ? 'Ver métricas' : 'Recibir alertas'} de ${fila.profesional_nombre}`"
                    :checked="fila[tipo]"
                    @change="cambiarConsentimiento(fila, tipo)"
                  />
                  <label class="small" :for="`consentimiento-${fila.profesional_id}-${tipo}`">
                    {{ fila[tipo] ? "Autorizado" : "No autorizado" }}
                  </label>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- ============================== Profesional: consentimientos recibidos -->
    <div v-if="rol === 'profesional'" class="card mb-4">
      <div class="card-body">
        <h2 class="h5">Pacientes que le dieron consentimiento</h2>
        <p v-if="consentimientosRecibidos.length === 0" class="text-muted small mb-0">Ningún paciente le ha otorgado permisos.</p>
        <ul v-else class="mb-0">
          <li v-for="p in consentimientosRecibidos" :key="p.nombre">{{ p.nombre }}: {{ p.tipos.join(" y ") }}</li>
        </ul>
      </div>
    </div>

    <!-- ============================== Historial (ambos roles) -->
    <div class="card mb-4">
      <div class="card-body">
        <h2 class="h5">Historial de consultas</h2>
        <p v-if="!cargando && consultas.length === 0" class="text-muted mb-0">No tiene consultas registradas.</p>
        <div v-else class="table-responsive">
          <table class="table table-hover align-middle mb-0">
            <thead>
              <tr>
                <th>Fecha</th>
                <th>{{ rol === "paciente" ? "Profesional" : "Paciente" }}</th>
                <th>Estado</th>
                <th>Costo</th>
                <th>Diagnóstico resumido</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="c in consultas"
                :key="c.id"
                :class="{ 'table-active': seleccionada?.id === c.id }"
                class="fila-consulta"
                @click="seleccionar(c)"
              >
                <td class="text-nowrap">{{ fechaLegible(c.fecha_hora) }}</td>
                <td>
                  <template v-if="rol === 'paciente'">
                    {{ c.profesional.nombre }}
                    <div class="small text-secondary">{{ c.profesional.especialidad }}</div>
                  </template>
                  <template v-else>{{ c.paciente.nombre }}</template>
                </td>
                <td><span class="badge" :class="ESTADOS[c.estado].clase">{{ ESTADOS[c.estado].texto }}</span></td>
                <td class="text-nowrap">{{ c.costo_creditos }} créditos</td>
                <td>{{ c.diagnostico_resumido || "—" }}</td>
                <td class="text-end text-nowrap">
                  <button
                    v-if="c.estado === 'agendada' && (c.cancelable || rol === 'profesional')"
                    type="button"
                    class="btn btn-sm btn-outline-danger"
                    @click.stop="cancelar(c)"
                  >
                    Cancelar
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-if="consultas.length" class="small text-muted mt-2 mb-0">Haga clic en una consulta para ver el detalle.</p>
      </div>
    </div>

    <!-- ============================== Detalle -->
    <div v-if="seleccionada" class="card mb-4 border-primary">
      <div class="card-body">
        <h2 class="h5">
          Consulta del {{ fechaLegible(seleccionada.fecha_hora) }} —
          {{ rol === "paciente" ? seleccionada.profesional.nombre : seleccionada.paciente.nombre }}
        </h2>

        <!-- Paciente: solo lectura -->
        <template v-if="rol === 'paciente'">
          <p class="mb-1"><strong>Diagnóstico resumido:</strong> {{ seleccionada.diagnostico_resumido || "Pendiente" }}</p>
          <p class="mb-0 notas-clinicas"><strong>Notas clínicas:</strong> {{ seleccionada.notas_clinicas || "Pendiente" }}</p>
        </template>

        <!-- Profesional: notas y métricas -->
        <template v-else>
          <p v-if="seleccionada.estado === 'agendada' && seleccionada.cancelable" class="text-muted small">
            Podrá registrar las notas clínicas cuando llegue la hora de la cita.
          </p>
          <form v-else-if="seleccionada.estado !== 'cancelada'" class="mb-3" @submit.prevent="guardarNotas">
            <div class="mb-2">
              <label class="form-label" for="diagnostico">Diagnóstico resumido</label>
              <input id="diagnostico" v-model="notas.diagnostico_resumido" class="form-control" maxlength="255" required />
            </div>
            <div class="mb-2">
              <label class="form-label" for="notas">Notas clínicas</label>
              <textarea id="notas" v-model="notas.notas_clinicas" class="form-control" rows="4" maxlength="5000"></textarea>
            </div>
            <button type="submit" class="btn btn-primary" :disabled="cargando">Guardar notas y marcar como realizada</button>
          </form>
          <p v-else class="text-muted">La consulta está cancelada.</p>

          <div v-if="seleccionada.estado !== 'cancelada'">
            <button type="button" class="btn btn-outline-dark btn-sm" @click="verMetricas">Ver métricas del wearable del paciente</button>
            <div v-if="errorMetricas" class="alert alert-warning py-2 mt-2 mb-0">{{ errorMetricas }}</div>
            <template v-if="metricas">
              <p v-if="metricas.length === 0" class="text-muted small mt-2 mb-0">
                El paciente autorizó el acceso, pero no tiene métricas en los últimos 30 días.
              </p>
              <div v-else class="table-responsive mt-2 tabla-metricas">
                <table class="table table-sm mb-0">
                  <thead><tr><th>Fecha</th><th>Métrica</th><th>Valor</th></tr></thead>
                  <tbody>
                    <tr v-for="(m, i) in metricas" :key="i">
                      <td class="text-nowrap">{{ fechaLegible(m.medido_en) }}</td>
                      <td>{{ NOMBRES_METRICAS[m.tipo] || m.tipo }}</td>
                      <td>{{ m.valor }} {{ m.unidad }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </template>

          </div>
        </template>
      </div>
    </div>
  </div>
</template>

<style scoped>
.fila-consulta {
  cursor: pointer;
}

.notas-clinicas {
  white-space: pre-wrap;
}

.tabla-metricas {
  max-height: 320px;
}
</style>
