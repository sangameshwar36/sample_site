# Horizon Institute of Technology: Load Balancer Test Site

A stateless, 5-page Flask college portal for testing an AI load balancer (SmartLB-AI).
Each instance identifies itself on every page and in every response header, and has
built-in chaos controls for failover and latency-routing tests.

## Project layout

```
app.py                 Flask app: pages, /health, /metrics, /api/status, /simulate/*
requirements.txt       Flask (+ psutil for real CPU/memory numbers; optional)
run_all.sh             Start 3 instances (Linux/macOS); Ctrl+C stops all
run_all.bat            Start 3 instances in 3 windows (Windows)
templates/             Jinja2 templates (base.html holds nav, server badge, chaos drawer)
static/style.css       All styling
static/app.js          Chaos drawer + live API status widget
```

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Run 3 instances

All at once (Linux/macOS):

```bash
./run_all.sh
```

Or one per terminal:

```bash
python app.py --port 9001 --server-name Server-1
python app.py --port 9002 --server-name Server-2
python app.py --port 9003 --server-name Server-3
```

Environment variables work too: `PORT=9002 SERVER_NAME=Server-2 python app.py`.
CLI flags override env vars, which override the defaults (`9001`, `Server-1`).
`--host` / `HOST` sets the bind address (default `0.0.0.0`).

## Pages

| Route          | Content                                                                  |
|----------------|--------------------------------------------------------------------------|
| `/`            | Hero, highlights, quick stats, announcements                             |
| `/departments`  | CSE, ECE, ME, CE cards with faculty counts and labs                     |
| `/admissions`   | Eligibility, fees, dates, inquiry form (POST shows which server handled it) |
| `/campus-life`  | Clubs, hostels, sports, techfest schedule                               |
| `/contact`      | Address, directory, live `/api/status` widget (auto-refresh every 3 s)  |

Every page has a fixed bottom bar showing `Served By: <name> (Port <port>)`, the
server-side generation time in ms, and the request timestamp. The **⚙ Load Test Panel**
button in that bar opens the chaos drawer.

## Headers on every response

```
X-Served-By: Server-1
X-Server-Port: 9001
X-Response-Time-Ms: 3.42
Cache-Control: no-store
```

## Observability endpoints

| Endpoint          | Response |
|-------------------|----------|
| `GET /health`     | `{"status":"UP","server":"Server-1","port":9001,"uptime_seconds":12.3}`, 200 (or `"DOWN"` with 503 when unhealthy) |
| `GET /metrics`    | `cpu_usage_percent`, `memory_usage_percent`, `active_requests`, `avg_response_time_ms` (rolling last 200 page requests), plus p95, totals, errors, uptime, `healthy`, `injected_delay_ms` |
| `GET /api/status` | Status JSON used by the contact page widget |
| `GET /chaos`      | Current chaos settings for this instance |

`/health`, `/metrics`, `/chaos`, `/simulate/*` and `/static/*` are never delayed or failed
by chaos settings, so the load balancer can always observe and control an instance.

## Chaos controls

```bash
curl -X POST "http://localhost:9002/simulate/delay?ms=2000"       # +2 s on every page
curl -X POST "http://localhost:9002/simulate/cpu?load=90"         # /metrics reports >= 90% CPU
curl -X POST "http://localhost:9002/simulate/cpu?load=90&burn=30" # ...and really burns CPU for 30 s
curl -X POST "http://localhost:9002/simulate/unhealthy"           # /health -> 503, pages -> 500
curl -X POST "http://localhost:9002/simulate/reset"               # back to normal
```

Parameters can come from the query string, a form body, or JSON (`{"ms": 2000}`).
Limits: `ms` 0–60000, `load` 0–100, `burn` 0–120 s.

Chaos settings are per instance. When you use the in-page drawer through the load
balancer, the command lands on whichever instance serves that POST, so open
`http://localhost:900X/` directly (or use curl) to target one server.

## Quick checks

```bash
for i in $(seq 1 9); do curl -s -o /dev/null -D - http://localhost:8080/ | grep X-Served-By; done
```
(replace `8080` with your load balancer's port)

```bash
for p in 9001 9002 9003; do curl -s localhost:$p/health; echo; done
```

## Notes

- Stateless: no sessions, cookies or per-user memory, so any instance can serve any request.
  The only in-memory state is per-instance operational data (counters, chaos flags).
- Uses Flask's threaded built-in server, which is fine for local load-balancer testing.
- `psutil` is optional; without it CPU comes from load average and memory from `/proc/meminfo`.
