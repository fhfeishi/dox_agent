"""DEV ONLY — account picker for the login page (see .logsdev/开发阶段的补丁/).

Enabled only when ``DOX_DEV_LOGIN=1``. Returns the same accounts the administrator console lists,
without any credential material, and does not require a session (the login page has none yet).

Delete this package and the four ``DEV-LOGIN`` lines in the repository to remove the feature.
"""

from .flag import enabled
from .routes import install

__all__ = ["enabled", "install"]
