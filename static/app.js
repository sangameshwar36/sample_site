/* Horizon Institute of Technology: client-side helpers (no build step). */
(function () {
  "use strict";

  // ---------- Load-test control panel drawer ----------
  const drawer = document.getElementById("chaos-drawer");
  const output = document.getElementById("chaos-output");

  document.querySelectorAll("[data-drawer-toggle]").forEach(function (el) {
    el.addEventListener("click", function () {
      const open = drawer.classList.toggle("open");
      drawer.setAttribute("aria-hidden", String(!open));
    });
  });

  function chaosUrl(action) {
    if (action === "delay") {
      return "/simulate/delay?ms=" + encodeURIComponent(document.getElementById("chaos-delay").value || 0);
    }
    if (action === "cpu") {
      return "/simulate/cpu?load=" + encodeURIComponent(document.getElementById("chaos-cpu").value || 0) +
             "&burn=" + encodeURIComponent(document.getElementById("chaos-burn").value || 0);
    }
    return "/simulate/" + action;
  }

  document.querySelectorAll("[data-chaos]").forEach(function (btn) {
    btn.addEventListener("click", async function () {
      const url = chaosUrl(btn.dataset.chaos);
      output.textContent = "POST " + url + " …";
      try {
        const res = await fetch(url, { method: "POST", cache: "no-store" });
        const body = await res.json();
        output.textContent = "POST " + url + "\nHTTP " + res.status +
          " · X-Served-By: " + res.headers.get("X-Served-By") + "\n\n" + JSON.stringify(body, null, 2);
      } catch (err) {
        output.textContent = "POST " + url + " failed: " + err;
      }
    });
  });

  // ---------- API status widget (contact page) ----------
  window.initStatusWidget = function () {
    const el = function (id) { return document.getElementById(id); };
    const history = el("status-history");
    let timer = null;

    async function check() {
      const started = performance.now();
      const stamp = new Date().toLocaleTimeString();
      try {
        const res = await fetch("/api/status", { cache: "no-store", headers: { "Accept": "application/json" } });
        const rtt = (performance.now() - started).toFixed(1);
        let body = {};
        try { body = await res.json(); } catch (_) { /* non-JSON error page */ }
        const server = body.server || res.headers.get("X-Served-By") || "unknown";
        const port = body.port || res.headers.get("X-Server-Port") || "?";
        const ok = res.ok && body.status === "OK";

        el("status-light").className = "status-light " + (ok ? "ok" : "bad");
        el("status-text").textContent = ok ? "All systems operational" : "Degraded (" + (body.status || body.error || res.statusText) + ")";
        el("status-server").textContent = server + " (Port " + port + ")";
        el("status-code").textContent = String(res.status);
        el("status-rtt").textContent = rtt + " ms";
        el("status-uptime").textContent = body.uptime_seconds != null ? body.uptime_seconds + " s" : "–";
        el("status-time").textContent = stamp;
        addHistory(ok, stamp + "  " + res.status + "  " + server + ":" + port + "  " + rtt + " ms");
      } catch (err) {
        el("status-light").className = "status-light bad";
        el("status-text").textContent = "Unreachable";
        el("status-code").textContent = "network error";
        el("status-time").textContent = stamp;
        addHistory(false, stamp + "  ERR  " + err.message);
      }
    }

    function addHistory(ok, text) {
      const li = document.createElement("li");
      li.className = ok ? "ok" : "bad";
      li.textContent = text;
      history.prepend(li);
      while (history.children.length > 15) history.removeChild(history.lastChild);
    }

    function schedule() {
      clearInterval(timer);
      if (el("status-auto").checked) timer = setInterval(check, 3000);
    }

    el("status-refresh").addEventListener("click", check);
    el("status-auto").addEventListener("change", schedule);
    check();
    schedule();
  };
})();
