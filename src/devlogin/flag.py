"""DEV ONLY — the single switch for the login-page account picker."""


def enabled(settings) -> bool:
    """Read from Settings so ``.env`` works, not only an exported variable."""
    return bool(settings.dev_login)
