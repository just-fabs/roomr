"""Gemeinsames Test-Setup.

Setzt VOR dem ersten Import von ``app.*`` alle Umgebungswerte auf Wegwerf-Werte und legt
Daten und Uploads in einen Temp-Ordner je Testlauf. Damit erreicht kein Test
die echte Datenbank, echte Uploads oder einen echten KI-Key (auch nicht über ROOMR_*-Variablen
der aufrufenden Shell: direkte Zuweisung überschreibt sie).
"""
import atexit
import hashlib
import os
import shutil
import tempfile

_TMP = tempfile.mkdtemp(prefix="roomr-test-")
atexit.register(shutil.rmtree, _TMP, ignore_errors=True)

TEST_ADMIN_USER = "test-admin"
TEST_ADMIN_PASSWORD = "test-passwort-nicht-echt"
TEST_ADMIN_SALT = "test-salt-nicht-echt"
TEST_ADMIN_HASH = hashlib.pbkdf2_hmac(
    "sha256", TEST_ADMIN_PASSWORD.encode(), TEST_ADMIN_SALT.encode(), 100_000
).hex()

os.environ["ROOMR_DATA_DIR"] = os.path.join(_TMP, "data")
os.environ["ROOMR_UPLOAD_DIR"] = os.path.join(_TMP, "uploads")
os.environ["ROOMR_JWT_SECRET"] = "test-jwt-secret-nicht-echt-0123456789abcdef"
os.environ["ROOMR_ADMIN_USER"] = TEST_ADMIN_USER
os.environ["ROOMR_ADMIN_PASSWORD_SALT"] = TEST_ADMIN_SALT
os.environ["ROOMR_ADMIN_PASSWORD_HASH"] = TEST_ADMIN_HASH
os.environ["ROOMR_DEVICE_TOKEN"] = "test-device-token-nicht-echt"
os.environ["ROOMR_AI_API_KEY"] = "test-ki-key-nicht-echt"
os.environ["ROOMR_AI_BASE_URL"] = "https://ki.example.invalid/v1"
os.environ["ROOMR_AI_VISION_MODEL"] = "test-vision-modell"
os.environ["ROOMR_AI_TEXT_MODEL"] = "test-text-modell"

import pytest  # noqa: E402


@pytest.fixture
def auth_headers():
    from app.core.auth import issue_access_token
    return {"Authorization": f"Bearer {issue_access_token(1)}"}
