"""Tests de /api/productos: CRUD, RBAC de catálogo, y validación real de
imágenes (no solo por extensión)."""
import io

import pytest
from PIL import Image


def _png_en_memoria(color=(200, 50, 50)):
    buffer = io.BytesIO()
    Image.new("RGB", (20, 20), color).save(buffer, format="PNG")
    buffer.seek(0)
    return buffer


def _crear_producto_multipart(client, headers, **overrides):
    data = {"codigo": "ABC-1", "nombre": "Producto de prueba", "precio": "1000", "stock": "5", "etiquetas": "ropa, oferta"}
    data.update(overrides)
    return client.post("/api/productos", data=data, headers=headers, content_type="multipart/form-data")


def test_crear_producto_como_usuario_normal(client, usuario_jwt):
    """Gestión del catálogo es de cualquier usuario logueado, no solo admin
    (decisión explícita del dueño del proyecto) — a diferencia de compras
    y de eliminar una venta, que sí siguen siendo solo-admin."""
    resp = _crear_producto_multipart(client, usuario_jwt)
    assert resp.status_code == 201


def test_crear_producto_como_admin(client, admin_jwt):
    resp = _crear_producto_multipart(client, admin_jwt)
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["codigo"] == "ABC-1"
    assert body["stock"] == 5
    assert sorted(body["etiquetas"]) == ["oferta", "ropa"]


def test_crear_producto_codigo_duplicado_devuelve_409(client, admin_jwt):
    _crear_producto_multipart(client, admin_jwt)
    resp = _crear_producto_multipart(client, admin_jwt)
    assert resp.status_code == 409


def test_crear_producto_precio_invalido_devuelve_400(client, admin_jwt):
    resp = _crear_producto_multipart(client, admin_jwt, precio="no-es-numero")
    assert resp.status_code == 400


def test_crear_producto_sin_nombre_devuelve_400(client, admin_jwt):
    resp = _crear_producto_multipart(client, admin_jwt, nombre="")
    assert resp.status_code == 400


def test_crear_producto_sin_descripcion_ni_etiquetas_es_valido(client, admin_jwt):
    """descripcion y etiquetas son ambas opcionales — solo nombre/código/precio
    son obligatorios."""
    resp = client.post(
        "/api/productos",
        data={"codigo": "MIN-1", "nombre": "Solo lo mínimo", "precio": "500", "stock": "1"},
        headers=admin_jwt,
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["descripcion"] is None
    assert body["etiquetas"] == []


def test_buscar_productos_por_nombre_o_codigo(client, admin_jwt):
    _crear_producto_multipart(client, admin_jwt, codigo="ZAP-1", nombre="Zapatillas urbanas")
    _crear_producto_multipart(client, admin_jwt, codigo="POL-1", nombre="Polera básica")

    por_nombre = client.get("/api/productos?buscar=zapatillas", headers=admin_jwt).get_json()
    assert [p["codigo"] for p in por_nombre] == ["ZAP-1"]

    por_codigo = client.get("/api/productos?buscar=POL-1", headers=admin_jwt).get_json()
    assert [p["codigo"] for p in por_codigo] == ["POL-1"]


def test_listar_y_obtener_producto_abierto_a_cualquier_usuario(client, admin_jwt, usuario_jwt):
    producto_id = _crear_producto_multipart(client, admin_jwt).get_json()["id"]
    assert client.get("/api/productos", headers=usuario_jwt).status_code == 200
    assert client.get(f"/api/productos/{producto_id}", headers=usuario_jwt).status_code == 200


def test_filtrar_productos_por_etiqueta(client, admin_jwt):
    _crear_producto_multipart(client, admin_jwt, codigo="A", etiquetas="verano")
    _crear_producto_multipart(client, admin_jwt, codigo="B", etiquetas="invierno")

    resp = client.get("/api/productos?etiqueta=verano", headers=admin_jwt)

    codigos = [p["codigo"] for p in resp.get_json()]
    assert codigos == ["A"]


def test_actualizar_producto_como_usuario_normal(client, usuario_jwt, admin_jwt):
    producto_id = _crear_producto_multipart(client, admin_jwt).get_json()["id"]
    resp = client.put(
        f"/api/productos/{producto_id}",
        data={"codigo": "ABC-1", "nombre": "Editado", "precio": "2000", "etiquetas": ""},
        headers=usuario_jwt,
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200


def test_eliminar_producto_como_usuario_normal(client, usuario_jwt, admin_jwt):
    producto_id = _crear_producto_multipart(client, admin_jwt).get_json()["id"]
    resp = client.delete(f"/api/productos/{producto_id}", headers=usuario_jwt)
    assert resp.status_code == 204


def test_registrar_compra_sigue_requiriendo_admin(client, usuario_jwt, admin_jwt):
    """La única acción de productos que sigue siendo solo-admin."""
    producto_id = _crear_producto_multipart(client, admin_jwt).get_json()["id"]
    resp = client.post(
        f"/api/productos/{producto_id}/compras", json={"cantidad": 5}, headers=usuario_jwt
    )
    assert resp.status_code == 403


def test_actualizar_producto_no_toca_stock(client, admin_jwt):
    producto_id = _crear_producto_multipart(client, admin_jwt, stock="10").get_json()["id"]
    resp = client.put(
        f"/api/productos/{producto_id}",
        data={"codigo": "ABC-1", "nombre": "Editado", "precio": "2000", "etiquetas": ""},
        headers=admin_jwt,
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200
    assert resp.get_json()["stock"] == 10  # el stock solo cambia vía compras/ventas


def test_eliminar_producto_con_ventas_devuelve_409(client, admin_jwt, usuario_jwt, cliente_id):
    producto_id = _crear_producto_multipart(client, admin_jwt, stock="5").get_json()["id"]
    client.post(
        "/api/ventas",
        json={"cliente_id": cliente_id, "items": [{"producto_id": producto_id, "cantidad": 1}]},
        headers=usuario_jwt,
    )
    resp = client.delete(f"/api/productos/{producto_id}", headers=admin_jwt)
    assert resp.status_code == 409


def test_eliminar_producto_sin_ventas(client, admin_jwt):
    producto_id = _crear_producto_multipart(client, admin_jwt).get_json()["id"]
    resp = client.delete(f"/api/productos/{producto_id}", headers=admin_jwt)
    assert resp.status_code == 204
    assert client.get(f"/api/productos/{producto_id}", headers=admin_jwt).status_code == 404


# ------------------------------------------------------------- imágenes ---

def test_subir_imagen_valida_queda_accesible(client, admin_jwt):
    resp = client.post(
        "/api/productos",
        data={
            "codigo": "IMG-1",
            "nombre": "Con imagen",
            "precio": "1000",
            "stock": "1",
            "etiquetas": "",
            "imagen": (_png_en_memoria(), "foto.png"),
        },
        headers=admin_jwt,
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201
    producto = resp.get_json()
    assert producto["imagen_filename"]
    # el nombre en disco NUNCA es el que subió el cliente (elimina path traversal)
    assert producto["imagen_filename"] != "foto.png"
    assert producto["imagen_filename"].endswith(".png")

    resp_estatico = client.get(f"/static/uploads/{producto['imagen_filename']}")
    assert resp_estatico.status_code == 200


def test_subir_archivo_no_imagen_es_rechazado(client, admin_jwt):
    archivo_falso = io.BytesIO(b"esto no es una imagen, es texto plano")
    resp = client.post(
        "/api/productos",
        data={
            "codigo": "FAKE-1",
            "nombre": "Imagen falsa",
            "precio": "1000",
            "stock": "1",
            "etiquetas": "",
            "imagen": (archivo_falso, "foto.png"),  # extensión .png pero contenido no es imagen
        },
        headers=admin_jwt,
        content_type="multipart/form-data",
    )
    assert resp.status_code == 400


def test_subir_png_con_cabecera_valida_pero_cuerpo_corrupto_es_rechazado(client, admin_jwt):
    """Regresión: un PNG con cabecera reconocible pero datos corruptos hace
    que Pillow lance SyntaxError (no UnidentifiedImageError) al verificar
    — eso no debe tumbar el servidor con un 500, debe dar 400."""
    png_valido = _png_en_memoria().read()
    # Corrompe unos bytes a mitad del archivo (después de la cabecera, en
    # el chunk IDAT) para que la firma PNG siga siendo válida pero el CRC no.
    corrupto = bytearray(png_valido)
    mitad = len(corrupto) // 2
    corrupto[mitad:mitad + 4] = b"\x00\x00\x00\x00"

    resp = client.post(
        "/api/productos",
        data={
            "codigo": "CORRUPT-1",
            "nombre": "PNG corrupto",
            "precio": "1000",
            "stock": "1",
            "etiquetas": "",
            "imagen": (io.BytesIO(bytes(corrupto)), "foto.png"),
        },
        headers=admin_jwt,
        content_type="multipart/form-data",
    )
    assert resp.status_code == 400


def test_etiqueta_demasiado_larga_devuelve_400(client, admin_jwt):
    resp = _crear_producto_multipart(client, admin_jwt, etiquetas="a" * 51)

    assert resp.status_code == 400
    assert client.get("/api/productos", headers=admin_jwt).get_json() == []


def test_etiqueta_de_50_caracteres_es_valida(client, admin_jwt):
    resp = _crear_producto_multipart(client, admin_jwt, etiquetas="a" * 50)

    assert resp.status_code == 201
    assert resp.get_json()["etiquetas"] == ["a" * 50]


@pytest.mark.parametrize("clave, valor", [("max_bytes", 10), ("formatos_validos", ["JPEG"])])
def test_imagen_respeta_los_limites_de_settings(app, client, admin_jwt, clave, valor):
    app.config["SETTINGS"]["productos"]["imagen"][clave] = valor

    resp = _crear_producto_multipart(client, admin_jwt, imagen=(_png_en_memoria(), "foto.png"))

    assert resp.status_code == 400


def test_imagen_se_reduce_a_la_dimension_de_settings(app, client, admin_jwt):
    app.config["SETTINGS"]["productos"]["imagen"]["max_dimension_px"] = 10

    resp = _crear_producto_multipart(client, admin_jwt, imagen=(_png_en_memoria(), "foto.png"))

    guardada = client.get(f"/static/uploads/{resp.get_json()['imagen_filename']}")
    assert Image.open(io.BytesIO(guardada.data)).size == (10, 10)
