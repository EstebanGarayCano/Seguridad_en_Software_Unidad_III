// Robot de monitoreo de alertas (Samuel). Corre cada 1 s.
#include <iostream>
#include <string>

#include "comun.h"

void ciclo_alertas(const std::string& backend, const std::string& token) {
    const bool esquema_valido =
        backend.rfind("http://", 0) == 0 || backend.rfind("https://", 0) == 0;
    if (!esquema_valido || token.empty()) {
        std::cerr << "[robot:alertas] Configuración inválida del ciclo" << std::endl;
        return;
    }

    std::string base = backend;
    while (base.size() > std::string("https://").size() && base.back() == '/') {
        base.pop_back();
    }

    long codigo = 0;
    const std::string respuesta =
        http_post(base + "/api/internal/alertas/evaluar", token, "{}", &codigo);
    if (codigo == 0) {
        std::cerr << "[robot:alertas] Error de red al evaluar alertas" << std::endl;
        return;
    }
    if (codigo < 200 || codigo >= 300) {
        std::cerr << "[robot:alertas] El backend respondió HTTP " << codigo << std::endl;
        return;
    }
    if (respuesta.empty()) {
        std::cerr << "[robot:alertas] El backend devolvió una respuesta vacía" << std::endl;
        return;
    }
    std::cout << "[robot:alertas] Ciclo de evaluación completado (HTTP " << codigo << ")" << std::endl;
}
