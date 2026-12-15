-- Esquema de los módulos de HealthSync (compartido por todo el equipo).
-- Se ejecuta SOLO al crear el volumen: docker compose down -v && docker compose up --build
-- Cambios de esquema: avisar a Jorge y editar SOLO este archivo.
-- Créditos = enteros (1 crédito = 1 unidad).

-- ---------------------------------------------------------------- Cuentas (extensión)
ALTER TABLE cuentas
    ADD COLUMN fecha_nacimiento DATE NULL,
    ADD COLUMN creditos         BIGINT NOT NULL DEFAULT 0,
    ADD COLUMN puntos           INT NOT NULL DEFAULT 0,
    ADD COLUMN codigo_referido  VARCHAR(12) NULL,
    ADD COLUMN referido_por     BIGINT UNSIGNED NULL,
    ADD COLUMN premium_hasta    DATE NULL,
    ADD CONSTRAINT uq_cuentas_codigo_referido UNIQUE (codigo_referido),
    ADD CONSTRAINT fk_cuentas_referido_por FOREIGN KEY (referido_por) REFERENCES cuentas(id);

-- ---------------------------------------------------------------- Módulo 1: Registro (Esteban)
CREATE TABLE perfiles_profesionales (
    cuenta_id       BIGINT UNSIGNED PRIMARY KEY,
    especialidad    VARCHAR(80)  NULL,
    tarjeta_archivo VARCHAR(255) NULL,          -- ruta/nombre del archivo en UPLOAD_DIR
    documentacion_validada TINYINT(1) NOT NULL DEFAULT 0,
    costo_consulta  INT NOT NULL DEFAULT 10,    -- créditos por consulta
    validado_en     TIMESTAMP NULL,
    validado_por    BIGINT UNSIGNED NULL,       -- admin o NULL si lo validó el robot
    CONSTRAINT fk_perfprof_cuenta FOREIGN KEY (cuenta_id) REFERENCES cuentas(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE referidos (
    id             BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    referidor_id   BIGINT UNSIGNED NOT NULL,
    referido_id    BIGINT UNSIGNED NOT NULL,
    puntos         INT NOT NULL,
    creado_en      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_referidos_referido UNIQUE (referido_id),   -- un usuario solo puede ser referido una vez
    CONSTRAINT fk_ref_referidor FOREIGN KEY (referidor_id) REFERENCES cuentas(id),
    CONSTRAINT fk_ref_referido  FOREIGN KEY (referido_id)  REFERENCES cuentas(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------- Módulo 2: Wearables (Carlos)
CREATE TABLE dispositivos (
    id          BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    paciente_id BIGINT UNSIGNED NOT NULL,
    nombre      VARCHAR(80) NOT NULL,
    tipo        VARCHAR(40) NOT NULL,
    vinculado_en TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_disp_paciente FOREIGN KEY (paciente_id) REFERENCES cuentas(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE metricas (
    id          BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    paciente_id BIGINT UNSIGNED NOT NULL,
    tipo        ENUM('heart-rate','step-count','oxygen-saturation','sleep-duration') NOT NULL,
    valor       DECIMAL(10,2) NOT NULL,
    unidad      VARCHAR(20) NOT NULL,
    medido_en   DATETIME NOT NULL,
    CONSTRAINT uq_metricas UNIQUE (paciente_id, tipo, medido_en),   -- reimportar no duplica
    CONSTRAINT fk_met_paciente FOREIGN KEY (paciente_id) REFERENCES cuentas(id) ON DELETE CASCADE,
    INDEX ix_metricas_reciente (paciente_id, tipo, medido_en)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------- Módulo 3: Consultas (Alejandro)
CREATE TABLE consultas (
    id                  BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    paciente_id         BIGINT UNSIGNED NOT NULL,
    profesional_id      BIGINT UNSIGNED NOT NULL,
    fecha_hora          DATETIME NOT NULL,
    estado              ENUM('agendada','realizada','cancelada') NOT NULL DEFAULT 'agendada',
    costo_creditos      INT NOT NULL,
    diagnostico_resumido VARCHAR(255) NULL,
    notas_clinicas      TEXT NULL,
    creado_en           TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_cons_paciente FOREIGN KEY (paciente_id) REFERENCES cuentas(id),
    CONSTRAINT fk_cons_prof     FOREIGN KEY (profesional_id) REFERENCES cuentas(id),
    CONSTRAINT uq_cons_horario UNIQUE (profesional_id, fecha_hora),  -- sin doble reserva
    INDEX ix_cons_paciente (paciente_id), INDEX ix_cons_prof (profesional_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Consentimiento explícito del paciente. tipo: 'metricas' (ver historial) o 'alertas' (recibir alertas).
CREATE TABLE consentimientos (
    id             BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    paciente_id    BIGINT UNSIGNED NOT NULL,
    profesional_id BIGINT UNSIGNED NOT NULL,
    tipo           ENUM('metricas','alertas') NOT NULL,
    otorgado       TINYINT(1) NOT NULL DEFAULT 1,
    actualizado_en TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT uq_consent UNIQUE (paciente_id, profesional_id, tipo),
    CONSTRAINT fk_consent_pac  FOREIGN KEY (paciente_id) REFERENCES cuentas(id) ON DELETE CASCADE,
    CONSTRAINT fk_consent_prof FOREIGN KEY (profesional_id) REFERENCES cuentas(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------- Módulo 4: Alertas (Samuel)
CREATE TABLE alertas (
    id                   BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    paciente_id          BIGINT UNSIGNED NOT NULL,
    metrica              ENUM('heart-rate','step-count','oxygen-saturation','sleep-duration') NOT NULL,
    operador             ENUM('mayor','menor') NOT NULL,
    umbral               DECIMAL(10,2) NOT NULL,
    notificar_profesional TINYINT(1) NOT NULL DEFAULT 0,
    profesional_id       BIGINT UNSIGNED NULL,
    activa               TINYINT(1) NOT NULL DEFAULT 1,
    creado_en            TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_alerta_pac  FOREIGN KEY (paciente_id) REFERENCES cuentas(id) ON DELETE CASCADE,
    CONSTRAINT fk_alerta_prof FOREIGN KEY (profesional_id) REFERENCES cuentas(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Un disparo por (alerta, métrica): evita correos repetidos cada segundo.
CREATE TABLE alertas_disparos (
    id          BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    alerta_id   BIGINT UNSIGNED NOT NULL,
    metrica_id  BIGINT UNSIGNED NOT NULL,
    valor       DECIMAL(10,2) NOT NULL,
    disparada_en TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_disparo UNIQUE (alerta_id, metrica_id),
    CONSTRAINT fk_disp_alerta  FOREIGN KEY (alerta_id)  REFERENCES alertas(id)  ON DELETE CASCADE,
    CONSTRAINT fk_disp_metrica FOREIGN KEY (metrica_id) REFERENCES metricas(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------- Módulo 5: Créditos (Carlos)
-- Libro de movimientos: toda variación de cuentas.creditos deja una fila.
CREATE TABLE movimientos_credito (
    id         BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    cuenta_id  BIGINT UNSIGNED NOT NULL,
    tipo       ENUM('consulta','transferencia_enviada','transferencia_recibida','canje_premium','ajuste') NOT NULL,
    monto      BIGINT NOT NULL,                 -- negativo = salida, positivo = entrada
    referencia VARCHAR(80) NULL,                -- p. ej. id de consulta o de transferencia
    creado_en  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_mov_cuenta FOREIGN KEY (cuenta_id) REFERENCES cuentas(id),
    INDEX ix_mov_cuenta (cuenta_id, creado_en)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE transferencias (
    id         BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    origen_id  BIGINT UNSIGNED NOT NULL,
    destino_id BIGINT UNSIGNED NOT NULL,
    monto      BIGINT NOT NULL,
    creado_en  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_tr_origen  FOREIGN KEY (origen_id)  REFERENCES cuentas(id),
    CONSTRAINT fk_tr_destino FOREIGN KEY (destino_id) REFERENCES cuentas(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
