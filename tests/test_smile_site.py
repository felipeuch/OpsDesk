import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "opsdesk"))

from infrastructure.smile_site import (
    SMILE_BASE_URL_ENV,
    resolve_smile_url,
    smile_environment,
)


CL_LOGIN = "https://smileclinica.udd.cl/index.php/autentificacion/login/"


class SmileSiteTests(unittest.TestCase):
    def test_without_override_keeps_url(self):
        with mock.patch.dict(os.environ, {SMILE_BASE_URL_ENV: ""}):
            self.assertEqual(resolve_smile_url(CL_LOGIN), CL_LOGIN)

    def test_override_replaces_scheme_and_domain_only(self):
        with mock.patch.dict(os.environ, {SMILE_BASE_URL_ENV: "http://smileclinica.udd.net/"}):
            self.assertEqual(
                resolve_smile_url(CL_LOGIN),
                "http://smileclinica.udd.net/index.php/autentificacion/login/",
            )
            self.assertEqual(
                resolve_smile_url("https://smileclinica.udd.cl/ADMINISTRADOR/index.php/alumnos"),
                "http://smileclinica.udd.net/ADMINISTRADOR/index.php/alumnos",
            )

    def test_test_environment_adds_path_prefix(self):
        for value in ("pruebas", "https://testsmileccp.int.udd.cl/PRUEBA/sto/"):
            with mock.patch.dict(os.environ, {SMILE_BASE_URL_ENV: value}):
                self.assertEqual(
                    resolve_smile_url(
                        "https://smileclinica.udd.cl/ADMINISTRADOR/"
                        "index.php/autentificacion/login/"
                    ),
                    "https://testsmileccp.int.udd.cl/PRUEBA/sto/ADMINISTRADOR/"
                    "index.php/autentificacion/login/",
                )
                self.assertEqual(smile_environment()[0], "PRUEBAS")
                self.assertFalse(smile_environment()[2])

    def test_environment_label_marks_production(self):
        with mock.patch.dict(os.environ, {SMILE_BASE_URL_ENV: ""}):
            self.assertEqual(smile_environment()[0], "Producción")
        with mock.patch.dict(os.environ, {SMILE_BASE_URL_ENV: "http://smileclinica.udd.net"}):
            name, _, is_production = smile_environment()
            self.assertEqual(name, "Producción")
            self.assertTrue(is_production)


if __name__ == "__main__":
    unittest.main()
