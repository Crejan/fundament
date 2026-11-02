"""Topology exporter: shapes Prometheus LLDP/bond metrics into a Grafana
Node Graph document (nodes + edges arrays) served over HTTP.

The interpreter is the one fundament.linux.host_kit materialises, named here as well
as in the unit, so a run by hand is the run the unit makes. This program imports
nothing from fundament_host - it starts no child, writes no file and reads its
settings from the environment - which is why it was the kit's first consumer:
what it proved was the runtime, not the library.

Grafana's Node Graph panel can't read raw Prometheus time series, so this
thin layer queries the local Prometheus HTTP API and emits one JSON document
the Infinity datasource splits into two queries (root selectors `nodes` and
`edges`).

Endpoints:
  GET /topology  -> {"nodes": [...], "edges": [...]}
  GET /healthz   -> "ok"

Node Graph field contract:
  nodes: id, title, subTitle, mainStat, secondaryStat, color, arc__up, arc__down
  edges: id, source, target, mainStat

No third-party deps — stdlib http.server + urllib only.
"""

import json
import os
import re
import sys
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Prometheus runs with --web.external-url=/prometheus/, so its API lives under
# that path prefix. Override via env for a bare-root Prometheus.
PROM_URL = os.environ.get("PROM_URL", "http://localhost:9090/prometheus")
LISTEN_ADDR = os.environ.get("TOPOLOGY_LISTEN_ADDR", "0.0.0.0")
LISTEN_PORT = int(os.environ.get("TOPOLOGY_LISTEN_PORT", "8088"))
QUERY_TIMEOUT = float(os.environ.get("TOPOLOGY_QUERY_TIMEOUT", "5"))

# Only keep interfaces wearing one of our managed systemd.link names — prefix
# (lan/sfp/qsfp/mgt) plus a digit. Everything else (enx*, usb*, raw kernel
# names, eth*) is BMC/management noise and gets dropped. Prefixes are env-
# overridable so the convention can grow without a code change.
IFACE_PREFIXES = [
    p.strip()
    for p in os.environ.get("TOPOLOGY_IFACE_PREFIXES", "lan,sfp,qsfp,mgt").split(",")
    if p.strip()
]
MANAGED_IFACE_RE = re.compile(
    r"^(?:%s)\d+$" % "|".join(re.escape(p) for p in IFACE_PREFIXES)
)


def is_managed_iface(interface):
    """True if the interface wears a managed systemd.link name (lan0, sfp1, ...)."""
    return bool(IFACE_PREFIXES) and bool(MANAGED_IFACE_RE.match(interface or ""))


def prom_query(expr):
    """Run an instant query against Prometheus; return the result vector."""
    url = PROM_URL.rstrip("/") + "/api/v1/query?" + urllib.parse.urlencode(
        {"query": expr}
    )
    with urllib.request.urlopen(url, timeout=QUERY_TIMEOUT) as resp:
        payload = json.load(resp)
    if payload.get("status") != "success":
        raise RuntimeError("prometheus query failed: %s" % expr)
    return payload["data"]["result"]


def friendly_host(instance):
    """Strip the scrape port (:9100 etc.) for a readable node title."""
    if not instance:
        return "unknown"
    # IPv6 instances would be bracketed; our instances are IPv4 or hostnames.
    return instance.rsplit(":", 1)[0] if ":" in instance else instance


def safe_id(value):
    """Node Graph ids must be stable strings; keep them filesystem-safe."""
    return "".join(c if c.isalnum() or c in "-._" else "_" for c in value)


def build_topology():
    # --- pull metrics (best-effort: a missing series shouldn't 500) ---
    def q(expr):
        try:
            return prom_query(expr)
        except Exception as exc:  # noqa: BLE001 - exporter must stay up
            sys.stderr.write("query error (%s): %s\n" % (expr, exc))
            return []

    lldp = q("node_network_lldp_neighbor_info")
    up = q("up")
    bond_active = q("node_bonding_active")
    bond_slaves = q("node_bonding_slaves")

    # host instance -> up (1/0). Take max so any up scrape counts as up.
    up_by_instance = {}
    for s in up:
        inst = s["metric"].get("instance", "")
        val = float(s["value"][1])
        up_by_instance[inst] = max(up_by_instance.get(inst, 0.0), val)

    # host instance -> (active_members, configured_members) summed across bonds.
    active_by_instance = {}
    for s in bond_active:
        inst = s["metric"].get("instance", "")
        active_by_instance[inst] = active_by_instance.get(inst, 0.0) + float(
            s["value"][1]
        )
    slaves_by_instance = {}
    for s in bond_slaves:
        inst = s["metric"].get("instance", "")
        slaves_by_instance[inst] = slaves_by_instance.get(inst, 0.0) + float(
            s["value"][1]
        )

    nodes = {}
    edges = []

    def ensure_host_node(instance):
        nid = "host:" + safe_id(instance)
        if nid in nodes:
            return nid
        is_up = up_by_instance.get(instance, 1.0) >= 1.0
        slaves = slaves_by_instance.get(instance)
        active = active_by_instance.get(instance, 0.0)
        degraded = slaves is not None and (slaves - active) > 0

        if not is_up:
            color, status = "red", "down"
        elif degraded:
            color, status = "orange", "bond degraded"
        else:
            color, status = "green", "up"

        nodes[nid] = {
            "id": nid,
            "title": friendly_host(instance),
            "subTitle": "host",
            "mainStat": status,
            "secondaryStat": (
                "bond %d/%d" % (int(active), int(slaves))
                if slaves is not None
                else ""
            ),
            "color": color,
            # Node Graph donut arcs must sum to 1; one solid arc per status.
            "arc__up": 1.0 if (is_up and not degraded) else 0.0,
            "arc__degraded": 1.0 if (is_up and degraded) else 0.0,
            "arc__down": 0.0 if is_up else 1.0,
        }
        return nid

    def ensure_switch_node(sysname):
        nid = "switch:" + safe_id(sysname)
        if nid in nodes:
            return nid
        nodes[nid] = {
            "id": nid,
            "title": sysname,
            "subTitle": "switch",
            "mainStat": "switch",
            "secondaryStat": "",
            "color": "blue",
            "arc__up": 1.0,
            "arc__degraded": 0.0,
            "arc__down": 0.0,
        }
        return nid

    for s in lldp:
        m = s["metric"]
        instance = m.get("instance", "")
        interface = m.get("interface", "")
        sysname = m.get("remote_sysname") or m.get("remote_chassis") or "unknown-switch"
        remote_port = m.get("remote_port", "")

        # Drop BMC/management neighbours (enx*, usb*, raw kernel names): only
        # interfaces on a managed link name belong in the intended topology.
        if not is_managed_iface(interface):
            continue

        host_id = ensure_host_node(instance)
        switch_id = ensure_switch_node(sysname)
        edges.append(
            {
                # Stable per host-NIC so re-cabling updates the same edge.
                "id": "%s:%s" % (host_id, safe_id(interface)),
                "source": host_id,
                "target": switch_id,
                "mainStat": "%s → %s" % (interface, remote_port),
            }
        )

    # Prune orphan nodes: hosts/switches left with no managed edge (e.g. an AMI
    # chassis that only ever spoke LLDP over a BMC NIC) must not linger.
    linked = set()
    for e in edges:
        linked.add(e["source"])
        linked.add(e["target"])
    pruned_nodes = [n for n in nodes.values() if n["id"] in linked]

    return {"nodes": pruned_nodes, "edges": edges}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, content_type="application/json"):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802 - http.server API
        path = urllib.parse.urlparse(self.path).path
        if path == "/healthz":
            self._send(200, "ok", "text/plain")
            return
        if path in ("/topology", "/nodes", "/edges"):
            try:
                topo = build_topology()
            except Exception as exc:  # noqa: BLE001
                self._send(500, json.dumps({"error": str(exc)}))
                return
            if path == "/nodes":
                self._send(200, json.dumps(topo["nodes"]))
            elif path == "/edges":
                self._send(200, json.dumps(topo["edges"]))
            else:
                self._send(200, json.dumps(topo))
            return
        self._send(404, json.dumps({"error": "not found"}))

    def log_message(self, *args):  # quieter journal
        pass


def main():
    server = ThreadingHTTPServer((LISTEN_ADDR, LISTEN_PORT), Handler)
    sys.stderr.write(
        "topology-exporter listening on %s:%d (prom=%s)\n"
        % (LISTEN_ADDR, LISTEN_PORT, PROM_URL)
    )
    server.serve_forever()


if __name__ == "__main__":
    main()
