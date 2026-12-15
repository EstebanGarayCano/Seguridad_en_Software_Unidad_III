// Robot de validación de profesionales (Esteban). Corre cada 60 s y simula a un administrador.
//
// Cada ciclo pide al backend los ids de profesionales pendientes con documentación completa
// (tarjeta, especialidad y fecha de nacimiento, mayores de edad) y pide validar cada uno. Es el
// backend quien vuelve a comprobar los criterios, activa la cuenta y envía el correo de activación.
//
// Además conserva el registro de cuentas pendientes de la plantilla original (registrar_pendiente).
#include <iostream>
#include <sstream>
#include <string>

#include "comun.h"

static bool es_id_valido(const std::string& texto) {
    if (texto.empty() || texto.size() > 18) return false;
    for (char c : texto) {
        if (c < '0' || c > '9') return false;
    }
    return true;
}

void ciclo_validacion(const std::string& backend, const std::string& token) {
    long codigo = 0;
    std::string respuesta =
        http_get(backend + "/api/internal/profesionales/pendientes-validables", token, &codigo);
    if (codigo != 200) {
        std::cout << "[robot:validacion] El backend respondió " << codigo << std::endl;
        return;
    }

    int validados = 0;
    int omitidos = 0;
    std::istringstream lineas(respuesta);
    std::string linea;
    while (std::getline(lineas, linea)) {
        if (!linea.empty() && linea.back() == '\r') linea.pop_back();
        if (linea.empty()) continue;
        if (!es_id_valido(linea)) {
            std::cout << "[robot:validacion] Línea ignorada (no es un id)" << std::endl;
            omitidos++;
            continue;
        }
        long resultado = 0;
        http_post(
            backend + "/api/internal/profesionales/" + linea + "/aprobar",
            token,
            "{}",
            &resultado);
        if (resultado == 200) {
            std::cout << "[robot:validacion] Documentación #" << linea
                      << " prevalidada para revisión administrativa" << std::endl;
            validados++;
        } else {
            std::cout << "[robot:validacion] Documentación #" << linea
                      << " no validada (HTTP " << resultado << ")" << std::endl;
            omitidos++;
        }
    }
    std::cout << "[robot:validacion] Ciclo terminado. Prevalidados: "
              << validados << ", omitidos: " << omitidos << std::endl;
}
