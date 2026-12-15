-- Estado de autenticación compartido entre procesos y sesiones revocables.
CREATE TABLE IF NOT EXISTS sesiones (
    id          BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    sid_hash    CHAR(64) NOT NULL,
    cuenta_id   BIGINT UNSIGNED NOT NULL,
    creada_en   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expira_en   DATETIME NOT NULL,
    revocada_en DATETIME NULL,
    CONSTRAINT uq_sesiones_sid_hash UNIQUE (sid_hash),
    CONSTRAINT fk_sesiones_cuenta FOREIGN KEY (cuenta_id) REFERENCES cuentas(id) ON DELETE CASCADE,
    INDEX ix_sesiones_vigencia (cuenta_id, expira_en, revocada_en)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS intentos_ingreso (
    clave     CHAR(64) PRIMARY KEY,
    intentos  INT UNSIGNED NOT NULL,
    expira_en DATETIME NOT NULL,
    INDEX ix_intentos_expira (expira_en)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
