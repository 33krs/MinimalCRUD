"""Tests del comando `flask create-admin`: el bootstrap del primer admin,
necesario porque /api/auth/register ahora exige un admin ya existente."""


def test_create_admin_crea_usuario_con_rol_admin(app):
    runner = app.test_cli_runner()
    resultado = runner.invoke(
        args=["create-admin"],
        input="Admin CLI\nadmincli@example.com\nclaveCli1234\nclaveCli1234\n",
    )

    assert resultado.exit_code == 0

    from app.data import obtener_usuario_por_email

    usuario = obtener_usuario_por_email("admincli@example.com")
    assert usuario is not None
    assert usuario["rol"] == "admin"


def test_create_admin_password_corta_falla(app):
    runner = app.test_cli_runner()
    resultado = runner.invoke(
        args=["create-admin"],
        input="Admin\nadmin@example.com\ncorta\ncorta\n",
    )
    assert resultado.exit_code != 0


def test_create_admin_email_duplicado_falla(app):
    runner = app.test_cli_runner()
    entrada = "Admin\nduplicado@example.com\nclaveCli1234\nclaveCli1234\n"
    runner.invoke(args=["create-admin"], input=entrada)
    resultado = runner.invoke(args=["create-admin"], input=entrada)
    assert resultado.exit_code != 0


def test_admin_creado_por_cli_puede_hacer_login(app, client):
    runner = app.test_cli_runner()
    runner.invoke(
        args=["create-admin"],
        input="Admin CLI\nlogincli@example.com\nclaveCli1234\nclaveCli1234\n",
    )
    resp = client.post(
        "/api/auth/login", json={"email": "logincli@example.com", "password": "claveCli1234"}
    )
    assert resp.status_code == 200
