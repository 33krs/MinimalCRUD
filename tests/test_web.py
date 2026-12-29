"""Tests de la View Layer: sesión de servidor, CSRF, patrón Post/Redirect/Get
y el RBAC de la capa web (admin_required_web)."""
import re

import pytest

from app.data import listar_productos, listar_ventas, obtener_producto

RUT_VALIDO = "12345678-5"  # dígito verificador real (módulo 11), no inventado


def _csrf_de(pagina_html):
    return pagina_html.split('name="csrf_token" value="', 1)[1].split('"', 1)[0]


def test_pagina_protegida_sin_sesion_redirige_a_login(client):
    resp = client.get("/clientes")
    assert resp.status_code == 302
    assert "/login" in resp.headers["Location"]


def test_login_web_con_csrf_redirige_a_inicio(client, credenciales, admin_jwt):
    client.post("/api/auth/register", json=credenciales, headers=admin_jwt)
    csrf = _csrf_de(client.get("/login").get_data(as_text=True))

    resp = client.post(
        "/login",
        data={"email": credenciales["email"], "password": credenciales["password"], "csrf_token": csrf},
    )

    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/inicio")


def test_login_web_sin_csrf_token_es_rechazado(client, credenciales, admin_jwt):
    client.post("/api/auth/register", json=credenciales, headers=admin_jwt)
    resp = client.post(
        "/login", data={"email": credenciales["email"], "password": credenciales["password"]}
    )
    assert resp.status_code == 400


def test_crear_cliente_web_prg_y_aparece_en_listado(sesion_web):
    csrf = _csrf_de(sesion_web.get("/clientes/nuevo").get_data(as_text=True))

    resp = sesion_web.post(
        "/clientes/nuevo",
        data={"nombre": "Cliente Web", "rut": RUT_VALIDO, "email": "web@demo.com", "csrf_token": csrf},
    )
    assert resp.status_code == 302  # Post/Redirect/Get, no re-renderiza el form

    listado = sesion_web.get(resp.headers["Location"]).get_data(as_text=True)
    assert "Cliente Web" in listado


def test_crear_cliente_web_rut_invalido_no_guarda(sesion_web):
    csrf = _csrf_de(sesion_web.get("/clientes/nuevo").get_data(as_text=True))

    sesion_web.post(
        "/clientes/nuevo",
        data={"nombre": "Cliente Malo", "rut": "11111111-2", "email": "malo@demo.com", "csrf_token": csrf},  # dígito verificador real es -1
    )

    listado = sesion_web.get("/clientes").get_data(as_text=True)
    assert "Cliente Malo" not in listado


def test_logout_borra_la_sesion(sesion_web):
    csrf = _csrf_de(sesion_web.get("/clientes").get_data(as_text=True))

    sesion_web.post("/logout", data={"csrf_token": csrf})

    resp = sesion_web.get("/clientes")
    assert resp.status_code == 302
    assert "/login" in resp.headers["Location"]


def test_usuario_normal_puede_gestionar_productos(sesion_web):
    """Gestión del catálogo (crear/editar/eliminar) es de cualquier usuario
    logueado, no solo admin — decisión explícita del dueño del proyecto,
    a diferencia de compras y de eliminar una venta, que sí siguen siendo
    solo-admin."""
    pagina = sesion_web.get("/productos").get_data(as_text=True)
    assert "Nuevo producto" in pagina
    assert sesion_web.get("/productos/nuevo").status_code == 200


def test_usuario_normal_no_puede_registrar_compra(sesion_web):
    """Registrar una compra (entrada de stock) sí sigue restringido a admin,
    a diferencia del resto de la gestión de productos."""
    sesion_web.post(
        "/productos/nuevo",
        data={
            "codigo": "COMPRA-1",
            "nombre": "Producto de prueba",
            "precio": "100",
            "stock": "1",
            "etiquetas": "",
            "csrf_token": _csrf_de(sesion_web.get("/productos/nuevo").get_data(as_text=True)),
        },
    )
    resp = sesion_web.get("/productos/1/comprar", follow_redirects=True)
    assert "permisos de administrador" in resp.get_data(as_text=True)


def test_todas_las_paginas_de_detalle_renderizan_sin_error(sesion_web):
    """Regresión directa: venta_detalle.html usaba `venta.items` en Jinja,
    que colisiona con el método builtin dict.items() (Jinja resuelve
    atributos con notación de punto vía getattr antes que __getitem__) y
    tumbaba la página con 500 en cuanto una venta tenía algún ítem. Ninguno
    de los tests de API lo detectaba porque nunca renderizan plantillas.
    Este test crea datos reales y efectivamente renderiza cada página de
    detalle, no solo llama a la capa de datos."""
    csrf = _csrf_de(sesion_web.get("/clientes/nuevo").get_data(as_text=True))
    sesion_web.post(
        "/clientes/nuevo",
        data={"nombre": "Cliente Render", "rut": RUT_VALIDO, "email": "render@demo.com", "csrf_token": csrf},
    )
    clientes_html = sesion_web.get("/clientes").get_data(as_text=True)
    cliente_id = re.search(r'/clientes/(\d+)"', clientes_html).group(1)

    csrf = _csrf_de(sesion_web.get("/productos/nuevo").get_data(as_text=True))
    sesion_web.post(
        "/productos/nuevo",
        data={"codigo": "RENDER-1", "nombre": "Producto Render", "precio": "1000", "stock": "5", "csrf_token": csrf},
    )
    productos_html = sesion_web.get("/productos").get_data(as_text=True)
    producto_id = re.search(r'/productos/(\d+)/historial', productos_html).group(1)

    csrf = _csrf_de(sesion_web.get("/ventas/nueva").get_data(as_text=True))
    resp_venta = sesion_web.post(
        "/ventas/nueva",
        data={
            "csrf_token": csrf,
            "cliente_id": cliente_id,
            "producto_id[]": producto_id,
            "cantidad[]": "1",
        },
    )
    venta_id = resp_venta.headers["Location"].rsplit("/", 1)[-1]

    assert sesion_web.get(f"/ventas/{venta_id}").status_code == 200
    assert sesion_web.get(f"/clientes/{cliente_id}").status_code == 200
    assert sesion_web.get(f"/productos/{producto_id}/historial").status_code == 200
    assert sesion_web.get(f"/productos/{producto_id}/editar").status_code == 200


def _registrar_venta_web(sesion_web, cliente_id, producto_ids, cantidades):
    csrf = _csrf_de(sesion_web.get("/ventas/nueva").get_data(as_text=True))
    return sesion_web.post(
        "/ventas/nueva",
        data={
            "csrf_token": csrf,
            "cliente_id": cliente_id,
            "producto_id[]": producto_ids,
            "cantidad[]": cantidades,
        },
    )


@pytest.mark.parametrize("cantidad", ["", "abc", "0", "-2"])
def test_venta_web_con_cantidad_invalida_no_registra_nada(
    sesion_web, cliente_id, crear_producto_test, cantidad
):
    """Descartar solo la fila inválida dejaba una venta incompleta, con stock
    sin descontar y mensaje de éxito."""
    primero, segundo = crear_producto_test(stock=5), crear_producto_test(stock=5)

    resp = _registrar_venta_web(sesion_web, cliente_id, [primero, segundo], ["1", cantidad])

    assert resp.status_code == 200
    assert "cantidad entera positiva" in resp.get_data(as_text=True)
    assert not listar_ventas()
    assert obtener_producto(primero)["stock"] == 5
    assert obtener_producto(segundo)["stock"] == 5


def test_venta_web_ignora_las_filas_sin_producto(sesion_web, cliente_id, crear_producto_test):
    producto = crear_producto_test(stock=5)

    resp = _registrar_venta_web(sesion_web, cliente_id, [producto, ""], ["2", ""])

    assert resp.status_code == 302
    assert obtener_producto(producto)["stock"] == 3


def test_producto_web_con_etiqueta_demasiado_larga_se_rechaza(sesion_web):
    csrf = _csrf_de(sesion_web.get("/productos/nuevo").get_data(as_text=True))

    resp = sesion_web.post(
        "/productos/nuevo",
        data={"csrf_token": csrf, "codigo": "TAG-1", "nombre": "x", "precio": "1", "stock": "1", "etiquetas": "a" * 51},
    )

    assert resp.status_code == 200
    assert "caracteres por etiqueta" in resp.get_data(as_text=True)
    assert listar_productos() == []
