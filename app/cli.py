"""Comandos de administración vía `flask --app run <comando>`.

Existen para el problema del huevo y la gallina: /api/auth/register exige un
JWT de admin, así que necesitamos una forma de crear el primer admin sin
depender de la propia API. No escribe en disco (el contenedor de producción
corre con filesystem de solo lectura), solo habla con MySQL.
"""
import click
import pymysql

from .auth import hash_password
from .data import crear_usuario, obtener_usuario_por_email


def register_cli(app):
    @app.cli.command("create-admin")
    @click.option("--nombre", prompt=True)
    @click.option("--email", prompt=True)
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def create_admin(nombre, email, password):
        """Crea un usuario con rol 'admin'."""
        email = email.strip().lower()

        if len(password) < 8:
            click.echo("Error: la contraseña debe tener al menos 8 caracteres", err=True)
            raise SystemExit(1)

        if obtener_usuario_por_email(email) is not None:
            click.echo(f"Error: ya existe un usuario registrado con el email {email}", err=True)
            raise SystemExit(1)

        try:
            usuario_id = crear_usuario(nombre.strip(), email, hash_password(password), "admin")
        except pymysql.err.IntegrityError:
            click.echo(f"Error: ya existe un usuario registrado con el email {email}", err=True)
            raise SystemExit(1)

        click.echo(f"Admin creado correctamente: id={usuario_id} email={email}")
