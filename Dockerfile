FROM node:22-alpine AS vendor
WORKDIR /vendor
RUN npm install --no-audit --no-fund --save-exact tabulator-tables@6.6.1 bootstrap@5.3.8
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
COPY --from=vendor /vendor/node_modules/tabulator-tables/dist/js/tabulator.min.js /app/static/vendor/tabulator.min.js
COPY --from=vendor /vendor/node_modules/tabulator-tables/dist/css/tabulator.min.css /app/static/vendor/tabulator.min.css
COPY --from=vendor /vendor/node_modules/bootstrap/dist/css/bootstrap.min.css /app/static/vendor/bootstrap.min.css
RUN python -m unittest discover -v
CMD ["sh","-c","timeout 40s python -m media_cache || true; exec gunicorn --workers 1 --threads 4 --timeout 120 --bind 0.0.0.0:${PORT:-8080} app:app"]
