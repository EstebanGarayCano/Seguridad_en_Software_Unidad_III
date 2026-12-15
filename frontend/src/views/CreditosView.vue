<script setup>
import { onMounted, ref } from "vue";
import { api } from "@/api";

const saldo = ref(null);
const movimientos = ref([]);
const siguiente = ref(null);
const destino = ref("");
const monto = ref("");
const pendiente = ref(null);
const cargando = ref(false);
const enviando = ref(false);
const aviso = ref("");
const errorConsulta = ref("");
const errorEnvio = ref("");
const tipos = {
  transferencia_enviada: "Transferencia enviada",
  transferencia_recibida: "Transferencia recibida",
  consulta: "Consulta médica",
  ajuste: "Ajuste",
  canje_premium: "Canje premium",
};

async function actualizar(agregar = false) {
  cargando.value = true;
  errorConsulta.value = "";
  try {
    const ruta = agregar ? `/creditos/movimientos?antes=${siguiente.value}` : "/creditos/movimientos";
    const [cuenta, pagina] = await Promise.all([api("/creditos/saldo"), api(ruta)]);
    saldo.value = cuenta.saldo;
    movimientos.value = agregar ? movimientos.value.concat(pagina.movimientos) : pagina.movimientos;
    siguiente.value = pagina.siguiente;
  } catch (e) {
    errorConsulta.value = e.message;
  } finally {
    cargando.value = false;
  }
}

function revisar() {
  errorEnvio.value = "";
  aviso.value = "";
  pendiente.value = { destino: destino.value.trim(), monto: monto.value, operacion: crypto.randomUUID() };
}

async function confirmar() {
  if (!pendiente.value || enviando.value) return;
  enviando.value = true;
  errorEnvio.value = "";
  try {
    const resultado = await api("/creditos/transferencias", { metodo: "POST", cuerpo: pendiente.value });
    aviso.value = `Transferencia n.º ${resultado.transferencia} confirmada.`;
    pendiente.value = null;
    destino.value = "";
    monto.value = "";
    await actualizar();
  } catch (e) {
    errorEnvio.value = e.message;
  } finally {
    enviando.value = false;
  }
}
onMounted(actualizar);
</script>

<template>
  <div class="col-lg-8">
    <h1 class="h3">Créditos y transferencias</h1>
    <p v-if="saldo !== null" class="fs-5">Saldo disponible: <strong>{{ saldo }} créditos</strong></p>
    <section class="card card-body my-3">
      <h2 class="h5">Transferir créditos</h2>
      <form v-if="!pendiente" @submit.prevent="revisar">
        <label for="destino" class="form-label">Correo del destinatario</label>
        <input id="destino" v-model.trim="destino" type="email" maxlength="254" required class="form-control mb-3" />
        <label for="monto" class="form-label">Monto en créditos</label>
        <input id="monto" v-model="monto" inputmode="numeric" pattern="[1-9][0-9]*" maxlength="19"
               required class="form-control mb-3" />
        <button type="submit" class="btn btn-primary" :disabled="cargando || saldo === null">Revisar transferencia</button>
      </form>
      <div v-else>
        <p>Vas a enviar <strong>{{ pendiente.monto }} créditos</strong> a <strong>{{ pendiente.destino }}</strong>.</p>
        <button type="button" class="btn btn-primary me-2" :disabled="enviando" @click="confirmar">
          {{ enviando ? "Enviando…" : "Confirmar transferencia" }}
        </button>
        <button type="button" class="btn btn-outline-secondary" :disabled="enviando" @click="pendiente = null; errorEnvio = ''">Volver</button>
      </div>
      <p v-if="aviso" class="text-success mt-2 mb-0" role="status">{{ aviso }}</p>
      <p v-if="errorEnvio" class="text-danger mt-2 mb-0" role="alert">{{ errorEnvio }}</p>
    </section>
    <section>
      <div class="d-flex align-items-center justify-content-between">
        <h2 class="h5">Historial de movimientos</h2>
        <button type="button" class="btn btn-link" :disabled="cargando || enviando" @click="actualizar()">Actualizar</button>
      </div>
      <p v-if="cargando" role="status">Cargando movimientos…</p>
      <p v-if="errorConsulta" role="alert" class="text-danger">{{ errorConsulta }}</p>
      <p v-else-if="!cargando && !movimientos.length">Aún no tienes movimientos.</p>
      <div v-if="movimientos.length" class="table-responsive">
        <table class="table">
          <thead><tr><th>Fecha</th><th>Movimiento</th><th>Referencia</th><th class="text-end">Créditos</th></tr></thead>
          <tbody>
            <tr v-for="fila in movimientos" :key="fila.id">
              <td>{{ fila.creado_en }}</td><td>{{ tipos[fila.tipo] || fila.tipo }}</td>
              <td>{{ fila.referencia || "—" }}</td>
              <td class="text-end">{{ fila.monto.startsWith("-") ? fila.monto : "+" + fila.monto }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <button v-if="siguiente" type="button" class="btn btn-outline-secondary" :disabled="cargando || enviando"
              @click="actualizar(true)">Ver movimientos anteriores</button>
    </section>
  </div>
</template>
