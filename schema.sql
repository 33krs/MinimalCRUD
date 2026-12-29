-- Esquema relacional del microservicio.
-- Ejecutado automáticamente por el contenedor de base de datos en el primer arranque
-- (docker-compose monta este archivo en /docker-entrypoint-initdb.d/).

SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS usuarios (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    nombre          VARCHAR(255) NOT NULL,
    email           VARCHAR(255) NOT NULL UNIQUE,
    password_hash   VARCHAR(255) NOT NULL,
    rol             VARCHAR(50)  NOT NULL DEFAULT 'user',
    creado_en       DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS clientes (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    nombre          VARCHAR(255) NOT NULL,
    rut             VARCHAR(12)  NOT NULL UNIQUE,
    email           VARCHAR(255) NOT NULL,
    telefono        VARCHAR(50),
    direccion       VARCHAR(255),
    creado_en       DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS productos (
    id                  INT AUTO_INCREMENT PRIMARY KEY,
    codigo              VARCHAR(50)  NOT NULL UNIQUE,
    nombre              VARCHAR(255) NOT NULL,
    descripcion         TEXT,
    precio              DECIMAL(10, 2) NOT NULL,
    stock               INT NOT NULL DEFAULT 0,
    imagen_filename     VARCHAR(255),
    creado_en           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT chk_productos_stock_no_negativo CHECK (stock >= 0),
    CONSTRAINT chk_productos_precio_no_negativo CHECK (precio >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS etiquetas (
    id      INT AUTO_INCREMENT PRIMARY KEY,
    nombre  VARCHAR(50) NOT NULL UNIQUE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS producto_etiquetas (
    producto_id     INT NOT NULL,
    etiqueta_id     INT NOT NULL,
    PRIMARY KEY (producto_id, etiqueta_id),
    CONSTRAINT fk_producto_etiquetas_producto
        FOREIGN KEY (producto_id) REFERENCES productos(id) ON DELETE CASCADE,
    CONSTRAINT fk_producto_etiquetas_etiqueta
        FOREIGN KEY (etiqueta_id) REFERENCES etiquetas(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- FK de negocio (clientes/productos) sin CASCADE deliberadamente: forzamos
-- a la capa de datos a resolver dependencias dentro de una transacción
-- explícita (ver app/data.py). producto_etiquetas SÍ usa CASCADE arriba
-- porque es una relación puramente estructural, no un registro de negocio.
CREATE TABLE IF NOT EXISTS ventas (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    cliente_id      INT NOT NULL,
    fecha           DATE NOT NULL DEFAULT (CURRENT_DATE),
    total           DECIMAL(10, 2) NOT NULL DEFAULT 0,
    creado_en       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_ventas_cliente
        FOREIGN KEY (cliente_id) REFERENCES clientes(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS venta_items (
    id                  INT AUTO_INCREMENT PRIMARY KEY,
    venta_id            INT NOT NULL,
    producto_id         INT NOT NULL,
    cantidad            INT NOT NULL,
    precio_unitario     DECIMAL(10, 2) NOT NULL,
    CONSTRAINT fk_venta_items_venta
        FOREIGN KEY (venta_id) REFERENCES ventas(id),
    CONSTRAINT fk_venta_items_producto
        FOREIGN KEY (producto_id) REFERENCES productos(id),
    CONSTRAINT chk_venta_items_cantidad_positiva CHECK (cantidad > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Libro de auditoría de inventario: productos.stock es la fuente de verdad
-- de "cuánto hay ahora", pero cada cambio queda explicado acá (incluidas
-- las compras/reposiciones y la reversión de stock al borrar una venta).
CREATE TABLE IF NOT EXISTS movimientos_stock (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    producto_id     INT NOT NULL,
    tipo            ENUM('compra', 'venta') NOT NULL,
    cantidad        INT NOT NULL,
    motivo          VARCHAR(255),
    venta_id        INT,
    fecha           DATE NOT NULL DEFAULT (CURRENT_DATE),
    creado_en       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- CASCADE con productos: el movimiento no tiene sentido sin el
    -- producto, y la venta real ya está protegida aparte por venta_items
    -- (RESTRICT), así que esto no abre la puerta a perder historial de
    -- ventas reales, solo el ruido de auditoría de un producto borrado.
    CONSTRAINT fk_movimientos_producto
        FOREIGN KEY (producto_id) REFERENCES productos(id) ON DELETE CASCADE,
    -- SET NULL con ventas: al eliminar una venta (que restaura stock), el
    -- movimiento de auditoría original debe sobrevivir como evidencia de
    -- que esa venta existió, solo pierde el vínculo directo al registro.
    CONSTRAINT fk_movimientos_venta
        FOREIGN KEY (venta_id) REFERENCES ventas(id) ON DELETE SET NULL,
    CONSTRAINT chk_movimientos_cantidad_positiva CHECK (cantidad > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX idx_ventas_cliente_id ON ventas (cliente_id);
CREATE INDEX idx_venta_items_venta_id ON venta_items (venta_id);
CREATE INDEX idx_venta_items_producto_id ON venta_items (producto_id);
CREATE INDEX idx_movimientos_producto_id ON movimientos_stock (producto_id);
CREATE INDEX idx_clientes_email ON clientes (email);
CREATE INDEX idx_clientes_rut ON clientes (rut);
CREATE INDEX idx_productos_codigo ON productos (codigo);
CREATE INDEX idx_productos_nombre ON productos (nombre);
