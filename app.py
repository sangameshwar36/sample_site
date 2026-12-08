"""
Horizon Institute of Technology - stateless college portal for load-balancer testing.

Run one instance:
    python app.py --port 9001 --server-name Server-1

Configuration (CLI flag wins over env var, env var wins over default):
    --port         / PORT         (default 9001)
    --server-name  / SERVER_NAME  (default "Server-1")
    --host         / HOST         (default 0.0.0.0)

The app keeps NO per-user state (no sessions, no cookies). The only in-memory
state is per-instance operational data (uptime, request counters and the chaos
switches), which is exactly what a load balancer is supposed to observe.
"""

import argparse
import os
import threading
import time
from collections import deque
from datetime import datetime, timezone

from flask import Flask, g, jsonify, render_template, request

try:
    import psutil  # optional: real CPU / memory numbers
except ImportError:  # pragma: no cover
    psutil = None


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
def parse_config():
    parser = argparse.ArgumentParser(description="Horizon Institute of Technology test server")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", 9001)))
    parser.add_argument("--server-name", default=os.environ.get("SERVER_NAME", "Server-1"))
    parser.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"))
    args, _ = parser.parse_known_args()
    return args


CONFIG = parse_config()
SERVER_NAME = CONFIG.server_name
PORT = CONFIG.port
START_TIME = time.time()

app = Flask(__name__)
app.json.sort_keys = False  # keep JSON keys in declared order


# --------------------------------------------------------------------------- #
# Per-instance operational state (NOT user state)
# --------------------------------------------------------------------------- #
class InstanceState:
    def __init__(self):
        self.lock = threading.Lock()
        self.delay_ms = 0
        self.simulated_cpu = None  # None => report real CPU
        self.unhealthy = False
        self.burn_until = 0.0
        self.active_requests = 0
        self.total_requests = 0
        self.total_errors = 0
        self.response_times = deque(maxlen=200)  # last N response times (ms)

    def snapshot(self):
        with self.lock:
            return {
                "delay_ms": self.delay_ms,
                "simulated_cpu_percent": self.simulated_cpu,
                "unhealthy": self.unhealthy,
                "cpu_burn_active": time.time() < self.burn_until,
            }


STATE = InstanceState()

# Routes that are always fast and never fail because of chaos settings, so the
# load balancer / operator can still observe and control a "broken" instance.
CONTROL_PREFIXES = ("/health", "/metrics", "/simulate", "/chaos", "/static")


def is_control_path(path):
    return path.startswith(CONTROL_PREFIXES)


# --------------------------------------------------------------------------- #
# Request lifecycle hooks
# --------------------------------------------------------------------------- #
@app.before_request
def start_request():
    g.start = time.perf_counter()
    g.request_time = datetime.now(timezone.utc)
    with STATE.lock:
        STATE.active_requests += 1
        STATE.total_requests += 1
        delay_ms = STATE.delay_ms
        unhealthy = STATE.unhealthy

    if is_control_path(request.path):
        return None

    if delay_ms > 0:
        time.sleep(delay_ms / 1000.0)

    if unhealthy:
        if request.path.startswith("/api/"):
            return jsonify(error="Simulated failure", server=SERVER_NAME, port=PORT), 500
        return render_template("error.html", code=500,
                               message="This instance is in simulated UNHEALTHY mode."), 500
    return None


@app.after_request
def add_headers(response):
    elapsed_ms = (time.perf_counter() - g.get("start", time.perf_counter())) * 1000.0
    response.headers["X-Served-By"] = SERVER_NAME
    response.headers["X-Server-Port"] = str(PORT)
    response.headers["X-Response-Time-Ms"] = f"{elapsed_ms:.2f}"
    # Make sure no intermediary caches a page that belongs to one instance.
    response.headers["Cache-Control"] = "no-store"
    with STATE.lock:
        if not is_control_path(request.path):
            STATE.response_times.append(elapsed_ms)
        if response.status_code >= 500:
            STATE.total_errors += 1
    return response


@app.teardown_request
def finish_request(_exc):
    with STATE.lock:
        STATE.active_requests = max(0, STATE.active_requests - 1)


@app.context_processor
def inject_server_info():
    def render_ms():
        return f"{(time.perf_counter() - g.start) * 1000.0:.2f}"

    ts = g.get("request_time", datetime.now(timezone.utc))
    return {
        "server_name": SERVER_NAME,
        "server_port": PORT,
        "request_timestamp": ts.strftime("%Y-%m-%d %H:%M:%S.") + f"{ts.microsecond // 1000:03d} UTC",
        "render_ms": render_ms,
        "chaos": STATE.snapshot(),
        "nav_path": request.path,
    }


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def uptime_seconds():
    return round(time.time() - START_TIME, 2)


def real_cpu_percent():
    if psutil:
        return psutil.cpu_percent(interval=None)
    try:
        return round(min(100.0, os.getloadavg()[0] / (os.cpu_count() or 1) * 100.0), 2)
    except (OSError, AttributeError):
        return 0.0


def memory_percent():
    if psutil:
        return psutil.virtual_memory().percent
    try:
        info = {}
        with open("/proc/meminfo") as fh:
            for line in fh:
                key, value = line.split(":", 1)
                info[key] = int(value.split()[0])
        return round(100.0 * (1 - info["MemAvailable"] / info["MemTotal"]), 2)
    except (OSError, KeyError, ValueError):
        return 0.0


def process_memory_mb():
    if psutil:
        return round(psutil.Process().memory_info().rss / (1024 * 1024), 2)
    return None


def cpu_burn(seconds):
    """Spin one busy thread per core for `seconds` to produce real CPU load."""
    end = time.time() + seconds
    with STATE.lock:
        already_burning = time.time() < STATE.burn_until
        STATE.burn_until = max(STATE.burn_until, end)
    if already_burning:
        return  # existing threads simply run longer

    def spin():
        x = 0
        # Re-read burn_until each loop so /simulate/reset stops the burn early.
        while time.time() < STATE.burn_until:
            for _ in range(10_000):
                x = (x * 31 + 7) % 1_000_003

    for _ in range(os.cpu_count() or 1):
        threading.Thread(target=spin, daemon=True).start()


def get_param(name, default=None):
    """Read a parameter from the query string, form body, or JSON body."""
    value = request.values.get(name)
    if value is None:
        body = request.get_json(silent=True) or {}
        value = body.get(name, default)
    return value


# --------------------------------------------------------------------------- #
# The 5 college pages
# --------------------------------------------------------------------------- #
@app.route("/")
def home():
    return render_template("home.html", page="home")


@app.route("/departments")
def departments():
    depts = [
        {"code": "CSE", "name": "Computer Science & Engineering", "icon": "💻",
         "hod": "Dr. Ananya Rao", "faculty": 48, "intake": 240,
         "labs": ["AI & Machine Learning Lab", "Cloud Computing Lab", "Cyber Security Lab",
                  "Distributed Systems Lab"]},
        {"code": "ECE", "name": "Electronics & Communication Engineering", "icon": "📡",
         "hod": "Dr. Vikram Menon", "faculty": 36, "intake": 180,
         "labs": ["VLSI Design Lab", "Embedded Systems Lab", "RF & Microwave Lab", "IoT Lab"]},
        {"code": "ME", "name": "Mechanical Engineering", "icon": "⚙️",
         "hod": "Dr. Suresh Iyer", "faculty": 32, "intake": 120,
         "labs": ["CAD/CAM Lab", "Thermal Engineering Lab", "Robotics Lab", "Fluid Mechanics Lab"]},
        {"code": "CE", "name": "Civil Engineering", "icon": "🏗️",
         "hod": "Dr. Meera Kulkarni", "faculty": 28, "intake": 120,
         "labs": ["Structural Engineering Lab", "Geotechnical Lab", "Surveying Lab",
                  "Environmental Engineering Lab"]},
    ]
    return render_template("departments.html", page="departments", depts=depts)


@app.route("/admissions", methods=["GET", "POST"])
def admissions():
    submission = None
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()[:100]
        program = (request.form.get("program") or "").strip()[:100]
        submission = {
            "name": name or "Applicant",
            "program": program or "Not specified",
            "reference": f"HIT-{int(time.time() * 1000) % 10_000_000:07d}",
        }
    return render_template("admissions.html", page="admissions", submission=submission)


@app.route("/campus-life")
def campus_life():
    return render_template("campus_life.html", page="campus-life")


@app.route("/contact")
def contact():
    return render_template("contact.html", page="contact")


# --------------------------------------------------------------------------- #
# Observability endpoints
# --------------------------------------------------------------------------- #
@app.route("/api/status")
def api_status():
    snap = STATE.snapshot()
    return jsonify(
        status="UNHEALTHY" if snap["unhealthy"] else "OK",
        server=SERVER_NAME,
        port=PORT,
        uptime_seconds=uptime_seconds(),
        timestamp=datetime.now(timezone.utc).isoformat(),
        chaos=snap,
    )


@app.route("/health")
def health():
    with STATE.lock:
        unhealthy = STATE.unhealthy
    body = {
        "status": "DOWN" if unhealthy else "UP",
        "server": SERVER_NAME,
        "port": PORT,
        "uptime_seconds": uptime_seconds(),
    }
    return jsonify(body), (503 if unhealthy else 200)


@app.route("/metrics")
def metrics():
    real_cpu = real_cpu_percent()
    with STATE.lock:
        times = list(STATE.response_times)
        simulated_cpu = STATE.simulated_cpu
        active = STATE.active_requests - 1  # exclude this /metrics request itself
        total = STATE.total_requests
        errors = STATE.total_errors
        delay_ms = STATE.delay_ms
        unhealthy = STATE.unhealthy
    cpu = max(real_cpu, simulated_cpu) if simulated_cpu is not None else real_cpu
    avg = round(sum(times) / len(times), 2) if times else 0.0
    p95 = round(sorted(times)[int(0.95 * (len(times) - 1))], 2) if times else 0.0
    return jsonify(
        server=SERVER_NAME,
        port=PORT,
        cpu_usage_percent=round(cpu, 2),
        cpu_real_percent=round(real_cpu, 2),
        cpu_simulated=simulated_cpu is not None,
        memory_usage_percent=round(memory_percent(), 2),
        process_memory_mb=process_memory_mb(),
        active_requests=max(0, active),
        avg_response_time_ms=avg,
        p95_response_time_ms=p95,
        sample_size=len(times),
        total_requests=total,
        total_errors=errors,
        uptime_seconds=uptime_seconds(),
        healthy=not unhealthy,
        injected_delay_ms=delay_ms,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )


# --------------------------------------------------------------------------- #
# Chaos / load-test controls
# --------------------------------------------------------------------------- #
def chaos_response(message):
    return jsonify(message=message, server=SERVER_NAME, port=PORT, state=STATE.snapshot())


@app.route("/chaos", methods=["GET"])
def chaos_state():
    return chaos_response("Current chaos state")


@app.route("/simulate/delay", methods=["POST"])
def simulate_delay():
    try:
        ms = int(get_param("ms", 2000))
    except (TypeError, ValueError):
        return jsonify(error="ms must be an integer"), 400
    ms = max(0, min(ms, 60_000))
    with STATE.lock:
        STATE.delay_ms = ms
    return chaos_response(f"Page responses on {SERVER_NAME} now delayed by {ms} ms")


@app.route("/simulate/cpu", methods=["POST"])
def simulate_cpu():
    try:
        load = float(get_param("load", 90))
        burn = float(get_param("burn", 0))  # optional: seconds of real CPU burn
    except (TypeError, ValueError):
        return jsonify(error="load and burn must be numbers"), 400
    load = max(0.0, min(load, 100.0))
    burn = max(0.0, min(burn, 120.0))
    with STATE.lock:
        STATE.simulated_cpu = load
    if burn > 0:
        cpu_burn(burn)
    msg = f"{SERVER_NAME} now reports CPU >= {load:.0f}%"
    if burn > 0:
        msg += f" and is burning real CPU for {burn:.0f}s"
    return chaos_response(msg)


@app.route("/simulate/unhealthy", methods=["POST"])
def simulate_unhealthy():
    with STATE.lock:
        STATE.unhealthy = True
    return chaos_response(f"{SERVER_NAME} is now UNHEALTHY (/health -> 503, pages -> 500)")


@app.route("/simulate/reset", methods=["POST"])
def simulate_reset():
    with STATE.lock:
        STATE.delay_ms = 0
        STATE.simulated_cpu = None
        STATE.unhealthy = False
        STATE.burn_until = 0.0
        STATE.response_times.clear()
    return chaos_response(f"{SERVER_NAME} restored to normal operation")


@app.errorhandler(404)
def not_found(_e):
    return render_template("error.html", code=404, message="Page not found."), 404


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    if psutil:
        psutil.cpu_percent(interval=None)  # prime the CPU counter
    print(f" * {SERVER_NAME} starting on http://{CONFIG.host}:{PORT}")
    app.run(host=CONFIG.host, port=PORT, threaded=True, debug=False, use_reloader=False)
