# Production overlay for the Hostinger VPS. Hosts come from the env file, e.g.
#   APP_HOSTS=app.comfortplus.ae        (live)   or   test.comfortplus.ae   (test copy)
import os

from config.settings import *  # noqa: F401,F403

_hosts = [h.strip() for h in os.environ['APP_HOSTS'].split(',') if h.strip()]
ALLOWED_HOSTS = _hosts + ['localhost', '127.0.0.1', 'api', 'web']
CSRF_TRUSTED_ORIGINS = [f'https://{h}' for h in _hosts]
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
DEBUG = False
