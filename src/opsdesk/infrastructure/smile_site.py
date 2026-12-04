"""Dirección del sitio SMILE.

Por defecto los robots usan SMILE de producción (red de la clínica).
Para usar otro sitio se define la variable de entorno OPSDESK_SMILE_BASE_URL
antes de abrir OpsDesk, solo en esa ventana de PowerShell:

    # Producción por VPN desde casa:
    $env:OPSDESK_SMILE_BASE_URL = "http://smileclinica.udd.net"

    # (El alias "pruebas" apunta al antiguo SMILE de pruebas, que ya no se usa.)

Aplica a todos los módulos SMILE (alumnos, pacientes de prueba, horarios,
asignaturas y tratamientos). Documentos SMILE NO la usa: siempre va a su
dirección configurada.

Se reemplazan el protocolo y el dominio, y si la dirección trae una ruta
(como /PRUEBA/sto en el ambiente de pruebas) se antepone a la ruta original:
  https://smileclinica.udd.cl/ADMINISTRADOR/index.php/alumnos
  → https://testsmileccp.int.udd.cl/PRUEBA/sto/ADMINISTRADOR/index.php/alumnos
"""

import os
from urllib.parse import urlsplit, urlunsplit


SMILE_BASE_URL_ENV = "OPSDESK_SMILE_BASE_URL"
DEFAULT_SMILE_BASE_URL = "https://smileclinica.udd.cl"
TEST_SMILE_BASE_URL = "https://testsmileccp.int.udd.cl/PRUEBA/sto"

# smileclinica.udd.net es el mismo SMILE de producción, accedido por VPN.
PRODUCTION_HOSTS = {"smileclinica.udd.cl", "smileclinica.udd.net"}

ALIASES = {
    "pruebas": TEST_SMILE_BASE_URL,
    "prueba": TEST_SMILE_BASE_URL,
    "test": TEST_SMILE_BASE_URL,
}


def smile_base_override():
    """(protocolo, dominio, prefijo de ruta) o None si se usa producción."""
    value = os.environ.get(SMILE_BASE_URL_ENV, "").strip()
    if not value:
        return None
    value = ALIASES.get(value.lower(), value)
    if "://" not in value:
        value = f"https://{value}"
    parts = urlsplit(value)
    if not parts.netloc:
        return None
    return parts.scheme, parts.netloc, parts.path.rstrip("/")


def resolve_smile_url(url):
    """Devuelve la URL apuntando al SMILE que corresponda."""
    override = smile_base_override()
    if override is None:
        return url
    scheme, netloc, prefix = override
    parts = urlsplit(url)
    path = parts.path if parts.path.startswith("/") else f"/{parts.path}"
    if prefix and not path.startswith(prefix + "/"):
        path = prefix + path
    return urlunsplit((scheme, netloc, path, parts.query, parts.fragment))


def smile_environment():
    """Para mostrar en pantalla qué SMILE se está usando.

    Devuelve (nombre, dirección, es_produccion).
    """
    override = smile_base_override()
    if override is None:
        return "Producción", urlsplit(DEFAULT_SMILE_BASE_URL).netloc, True
    scheme, netloc, prefix = override
    address = netloc + prefix
    test = urlsplit(TEST_SMILE_BASE_URL)
    if netloc == test.netloc:
        return "PRUEBAS", address, False
    if netloc in PRODUCTION_HOSTS:
        return "Producción", address, True
    return "Otro sitio", address, False
