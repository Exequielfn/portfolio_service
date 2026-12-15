# Portfolio Optimizer Service

Small Python HTTP service that computes Markowitz mean-variance optimal portfolios from daily asset returns.

## What it does

- Loads daily returns (CSV with a `Date` column + one column per asset).
- Annualizes returns/covariance (`×252` trading days).
- Solves for portfolio weights that **maximize expected annual return** subject to:
  - annualized volatility `<= Risk_level`
  - per-asset weight `<= max_weight`
  - Long-only (`weight >= 0`) and fully invested (`sum(weights) = 1`)
- Reports Sharpe ratio with `rf = 0`.

Optimization uses `scipy.optimize.minimize` (SLSQP).

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
```

## Run

From the `portfolio_service/` folder:

```powershell
..\.venv\Scripts\python.exe -m uvicorn app:app --host 0.0.0.0 --port 8000
```

API docs (Swagger): `http://localhost:8000/docs`

## API

### `POST /optimize-portfolio`

- Content type: `multipart/form-data`
- Parameters:

| Field | Type | Required | Description |
|---|---|---:|---|
| `Risk_level` | float | yes | Max allowed annualized volatility (decimal, e.g. `0.20` = 20%) |
| `max_weight` | float | yes | Max weight per asset (decimal, e.g. `0.30` = 30%, `1.0` = 100%) |
| `file` | CSV file | no | Daily returns CSV (`Date` + ticker columns). Defaults to bundled `ytd_2026_daily_returns.csv`. |

#### Example (default bundled data)

```powershell
curl -X POST http://localhost:8000/optimize-portfolio -F "Risk_level=0.20" -F "max_weight=0.30"
```

#### Example (upload CSV)

```powershell
curl -X POST http://localhost:8000/optimize-portfolio -F "Risk_level=0.20" -F "max_weight=1.0" -F "file=@ytd_2026_daily_returns.csv;type=text/csv"
```

#### Success response (`200`)

```json
{
  "weights": {"SPY": 0.0, "FTEC": 0.10417279, "...": 0.0},
  "expected_annual_return": 0.13628144,
  "annual_volatility": 0.2,
  "sharpe_ratio": 0.68140721,
  "risk_level": 0.2,
  "max_weight": 0.3,
  "n_assets": 12
}
```

#### Error response (`400`)

Returned when inputs are invalid or the problem is infeasible, e.g.:

```json
{"detail": "Infeasible: minimum achievable volatility is 0.059541 but Risk_level is 0.001000"}
```

### `GET /health`

Health probe for load balancers/orchestrators.

```json
{"status": "ok"}
```

## Data format

The bundled `ytd_2026_daily_returns.csv` is the reference format:

```csv
Date,SPY,FTEC,KOMP,...
2026-01-05,0.00666,0.00173,...
```

Values are daily returns (decimal), not prices.

## Notes

- Risk is measured as annualized volatility (standard deviation).
- If `Risk_level` is below the minimum feasible volatility, or `max_weight * n_assets < 1`, the API returns a `400` with a clear message.
- No auth, persistence, or rate limiting (minimal service).

## Proposed production architecture

Goal: make the optimizer available as a scalable, secure, and observable service for clients.

### High-level architecture

```mermaid
flowchart LR
    Ui[Client / Browser] --> Flet Frontend
    FLET -->|HTTPS| GW[API Gateway / Load Balancer]
    GW --> API[FastAPI Optimizer Service]
    API -->|optional| OBJ[(Object Storage\nreturns CSVs)]
    API --> MET[Monitoring / Logs]
    [CI/CD Pipeline] --> REG[Container Registry]
    REG --> K8S[Kubernetes / Cloud Run]
    K8S --> API
```

### Components

| Component | Responsibility | Suggested tech |
|---|---|---|
| API service | Portfolio optimization (`/optimize-portfolio`, `/health`) | FastAPI + Uvicorn/Gunicorn (current code) |
| Frontend | User form (risk, max weight, CSV upload), results table/chart | **Flet** (Python) as web app, calling the API over HTTPS |
| API gateway / ingress | TLS, routing, rate limiting, auth | NGINX Ingress / GCP API Gateway / Cloud Endpoints |
| Object storage (optional) | Store uploaded/curated return datasets | GCS (Google Cloud Storage) / S3 |
| Container registry | Versioned images | Artifact Registry (GCP) / GHCR |
| Orchestration | Deploy, scale, heal | GKE (Kubernetes) or Cloud Run |
| CI/CD | Build, test, deploy | GitHub Actions / Cloud Build |
| Observability | Metrics, logs, traces, alerts | Cloud Monitoring + Cloud Logging, Prometheus/Grafana, OpenTelemetry |

### 1) API service (backend)

- Keep the service **stateless**: no in-memory user state; inputs come per request (form + optional CSV). This makes horizontal scaling safe.
- Run with a production ASGI server:
  ```powershell
  python -m uvicorn app:app --host 0.0.0.0 --port 8000 --workers 2
  ```
  (Or `gunicorn -k uvicorn.workers.UvicornWorker -w 2 -b 0.0.0.0:8000 app:app` on Linux.)
- Add (next steps): request size limits for CSV uploads, API key/JWT auth, CORS policy (for Flet web), and structured logging.

### 2) Frontend with Flet

A small Flet app provides the client UI and calls the API.

- Inputs: `Risk_level`, `max_weight`, CSV file picker (optional).
- Output: weights table, return/volatility/Sharpe summary, error messages.
- Example skeleton:

```python
# frontend_flet.py (proposed)
import flet as ft
import requests

API_URL = "https://<api-host>/optimize-portfolio"

def main(page: ft.Page):
    risk = ft.TextField(label="Risk level (annual vol, e.g. 0.20)")
    max_w = ft.TextField(label="Max weight per asset (e.g. 0.30)")
    result = ft.Text()

    def submit(e):
        r = requests.post(API_URL, data={"Risk_level": risk.value, "max_weight": max_w.value})
        result.value = r.text
        page.update()

    page.add(risk, max_w, ft.ElevatedButton("Optimize", on_click=submit), result)

ft.app(target=main, view=ft.AppView.WEB_BROWSER, port=8550)
```

- Deploy Flet as a separate container/web app; configure `API_URL` via environment variable.

### 3) Containerization (Docker)

Example `Dockerfile` (proposed):

```dockerfile
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
```

Build & run locally:

```powershell
docker build -t portfolio-optimizer:latest .
docker run --rm -p 8000:8000 portfolio-optimizer:latest
```

Optional `docker-compose.yml` for API + Flet frontend:

```yaml
services:
  api:
    build: ./portfolio_service
    ports: ["8000:8000"]
  frontend:
    build: ./frontend
    environment:
      - API_URL=http://api:8000/optimize-portfolio
    ports: ["8550:8550"]
    depends_on: [api]
```

### 4) Orchestration & deployment (Google Cloud)

**Cloud Run (simplest):**
```powershell
gcloud builds submit --tag REGION-docker.pkg.dev/PROJECT/repo/portfolio-optimizer
gcloud run deploy portfolio-optimizer --image REGION-docker.pkg.dev/PROJECT/repo/portfolio-optimizer --port 8000 --allow-unauthenticated
```
Optional**
**Kubernetes (GKE) essentials:**
- `Deployment` with replicas >= 2, CPU/memory requests/limits, liveness/readiness probes (`GET /health`).
- `Service` (ClusterIP) + `Ingress` (TLS cert via managed cert).
- `HorizontalPodAutoscaler` on CPU (e.g. target 70%) / requests-per-second.
- Secrets via Secret Manager / K8s Secrets (API keys, etc.).

Example probe config:
```yaml
livenessProbe:
  httpGet: { path: /health, port: 8000 }
  initialDelaySeconds: 5
readinessProbe:
  httpGet: { path: /health, port: 8000 }
  initialDelaySeconds: 2
```

### 5) CI/CD

Pipeline (GitHub Actions or Cloud Build) on every push/PR:

1. **Lint/format** — `ruff` / `black --check` (optional).
2. **Test** — run `python optimizer.py` self-check (and unit tests).
3. **Build** — Docker image tagged with commit SHA.
4. **Push** — to Artifact Registry / GHCR.
5. **Deploy** — to Cloud Run / GKE (staging -> prod), with manual approval for prod.


### 6) Monitoring & observability

- **Logs:** structured JSON logs to stdout; collected by Cloud Logging / ELK.
- **Metrics:** request count/latency/errors (RED), optimization time, infeasible-request rate; expose via OpenTelemetry or Prometheus client.
- **Tracing:** OpenTelemetry traces for request -> optimization.
- **Alerts:** high 5xx rate, p95 latency, pod restarts, health-check failures.
- **Dashboards:** Cloud Monitoring / Grafana.

### 7) Security & scalability notes

- **HTTPS only** at ingress; TLS termination at load balancer.
- **Auth:** API key or OAuth2/JWT (e.g. Identity Platform / Firebase Auth) before exposing publicly.
- **Validation/rate limits:** cap upload size, rate-limit per client (API Gateway), keep timeouts.
- **Stateless scaling:** horizontal replicas behind a load balancer; HPA/autoscaling handles traffic.
- **Reproducibility:** pin dependency versions in `requirements.txt` for production images.
- **Data:** default CSV is bundled; client uploads are processed in-memory (no persistence) — suitable for stateless use. If datasets grow, move to GCS + signed URLs.

# CONCLUSION

So the desition for the stack proposed for the project has a very simple reason: It´s the most fast and the most efficient arquitecture for this kind of projects without lose quality.