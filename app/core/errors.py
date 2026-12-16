"""Eigene Konfigurationsfehler, damit jeder Fehler seinen eigenen Antwortcode bekommt."""


class VisionConfigError(RuntimeError):
    """KI-Konfiguration fehlt oder ist ungültig (ROOMR_AI_*) -> 502 ERR_VISION_CONFIG."""


class AuthConfigError(RuntimeError):
    """Anmelde-Konfiguration fehlt (ROOMR_JWT_SECRET, ROOMR_ADMIN_*) -> 500 ERR_AUTH_CONFIG.

    Die Meldung nennt nur Variablennamen, nie einen Wert.
    """
