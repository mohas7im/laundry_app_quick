# Django API: gunicorn behind nginx (web). Settings: prod_settings.py (hosts from the env file).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn==23.0.0
COPY api/ .
COPY deploy/hostinger/prod_settings.py .
RUN useradd -r -u 10001 app && chown -R app /app
USER app
# migrations run on every start (safe: Django only applies new ones)
CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn config.wsgi -b 0.0.0.0:8000 -w 3 --timeout 60 --access-logfile -"]
