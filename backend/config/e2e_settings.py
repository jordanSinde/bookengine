import os
import re

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F403
from .settings import CSRF_TRUSTED_ORIGINS, DATABASES

database = os.getenv("BOOKENGINE_E2E_DATABASE", "")
if (
    not re.fullmatch(r"bookengine_e2e_[a-f0-9]{32}", database)
    or DATABASES["default"]["NAME"] != database
):
    raise ImproperlyConfigured("Playwright requires a disposable BookEngine database.")

CSRF_TRUSTED_ORIGINS = [*CSRF_TRUSTED_ORIGINS, "http://127.0.0.1:4189"]
