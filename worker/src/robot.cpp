// Robot periódico (servicio "worker"). Un mismo binario sirve a los dos robots de HealthSync;
// la variable ROBOT_MODO elige cuál ejecutar ("validacion" o "alertas").
//   - robot_validacion.cpp: valida solicitudes de profesionales (cada minuto)
//   - robot_alertas.cpp:    evalúa umbrales de alertas (cada segundo)

#include <curl/curl.h>

#include <csignal>
#include <cstdlib>
#include <iostream>
#include <string>
#include <unistd.h>

#include "comun.h"

static volatile bool detener = false;

static void manejar_senal(int) { detener = true; }

static size_t acumular(char* datos, size_t tam, size_t n, void* destino) {
    static_cast<std::string*>(destino)->append(datos, tam * n);
    return tam * n;
}

static std::string peticion(const std::string& url, const std::string& token, const std::string* cuerpo, long* codigo) {
    std::string respuesta;
    *codigo = 0;
    CURL* curl = curl_easy_init();
    if (!curl) return respuesta;

    std::string encabezado = "X-Internal-Token: " + token;
    curl_slist* encabezados = curl_slist_append(nullptr, encabezado.c_str());
    if (cuerpo) encabezados = curl_slist_append(encabezados, "Content-Type: application/json");
    curl_easy_setopt(curl, CURLOPT_URL, url.c_str());
    curl_easy_setopt(curl, CURLOPT_HTTPHEADER, encabezados);
    curl_easy_setopt(curl, CURLOPT_TIMEOUT, 15L);
    curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, acumular);
    curl_easy_setopt(curl, CURLOPT_WRITEDATA, &respuesta);
    if (cuerpo) {
        curl_easy_setopt(curl, CURLOPT_POST, 1L);
        curl_easy_setopt(curl, CURLOPT_POSTFIELDS, cuerpo->c_str());
        curl_easy_setopt(curl, CURLOPT_POSTFIELDSIZE, static_cast<long>(cuerpo->size()));
    }
    if (curl_easy_perform(curl) == CURLE_OK) curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, codigo);
    curl_slist_free_all(encabezados);
    curl_easy_cleanup(curl);
    return respuesta;
}

std::string http_get(const std::string& url, const std::string& token, long* codigo) {
    return peticion(url, token, nullptr, codigo);
}

std::string http_post(const std::string& url, const std::string& token, const std::string& cuerpo, long* codigo) {
    return peticion(url, token, &cuerpo, codigo);
}

int main() {
    signal(SIGTERM, manejar_senal);
    signal(SIGINT, manejar_senal);

    const char* backend = getenv("BACKEND_URL");
    const char* token = getenv("WORKER_TOKEN");
    const char* intervalo_txt = getenv("WORKER_INTERVAL_SECONDS");
    const char* modo_txt = getenv("ROBOT_MODO");
    std::string url_backend = backend ? backend : "http://backend:8000";
    if (!token || !*token) {
        std::cerr << "[robot] WORKER_TOKEN es obligatorio" << std::endl;
        return 1;
    }
    std::string token_worker = token;
    std::string modo = modo_txt ? modo_txt : "validacion";
    int intervalo = intervalo_txt ? atoi(intervalo_txt) : 60;
    if (intervalo < 1) intervalo = 60;

    if (modo != "validacion" && modo != "alertas") {
        std::cerr << "[robot] ROBOT_MODO desconocido: " << modo << std::endl;
        return 1;
    }

    curl_global_init(CURL_GLOBAL_DEFAULT);
    std::cout << "[robot:" << modo << "] Iniciado. Intervalo: " << intervalo << " s" << std::endl;

    while (!detener) {
        if (modo == "validacion") ciclo_validacion(url_backend, token_worker);
        else ciclo_alertas(url_backend, token_worker);
        for (int i = 0; i < intervalo * 5 && !detener; i++) usleep(200000);
    }

    curl_global_cleanup();
    std::cout << "[robot:" << modo << "] Detenido." << std::endl;
    return 0;
}
