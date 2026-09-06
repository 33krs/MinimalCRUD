"""Script de arranque para desarrollo local (servidor Werkzeug embebido).

En producción, el Dockerfile usa gunicorn en lugar de este servidor de
desarrollo. Equivalente moderno al "atelier.py" que sustituyó los
despliegues WAR/Tomcat del sistema legacy original.
"""
import locale
import os

from app import create_app

try:
    locale.setlocale(locale.LC_ALL, "es_ES.UTF-8")
except locale.Error:
    # No todos los sistemas (p. ej. Windows) tienen ese locale instalado;
    # no es crítico para el funcionamiento del servicio.
    pass

app = create_app()

if __name__ == "__main__":
    debug = os.environ.get("FLASK_ENV") != "production"
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=debug)
