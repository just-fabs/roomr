"""Gemeinsames Test-Setup: liefert einen gültigen JWT für die geschützten /api-Routen."""
import pytest


@pytest.fixture
def auth_headers():
    from app.core.auth import issue_access_token
    return {"Authorization": f"Bearer {issue_access_token(1)}"}
