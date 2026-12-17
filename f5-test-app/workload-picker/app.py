import ipaddress
import re
from pathlib import Path

import yaml
from flask import Flask, render_template, request

import aws_picker

WORKLOADS = {
    "container_app": ("Existing Azure Container App", "template_container_app.yaml"),
    "docker_swarm": ("Existing Docker Swarm service", "template_docker_swarm.yaml"),
    "webapp": ("Azure Web App (YAML only; deploy separately)", "template_webapp.yaml"),
    "routes": ("Existing Web Apps or HTTPS hostnames", "template_multi_webapp.yaml"),
    "ip_pool": ("Existing backend IP addresses and ports", "template_ip_pool.yaml"),
}
REGIONS = {"canadacentral": "Canada Central", "canadaeast": "Canada East"}
HERE = Path(__file__).resolve().parent
WORKLOAD_DIR = HERE / "workload_templates"
NAME = r"[a-z][a-z0-9-]{0,39}"
HOSTNAME = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*"
GUID = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
RESOURCE_GROUP = r"[A-Za-z0-9_().-]{1,90}"
ROUTE_PREFIX = r"/(?:[A-Za-z0-9._~-]+(?:/[A-Za-z0-9._~-]+)*/?)?"
MAX_ROWS = 50

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 128 * 1024


class InvalidInput(ValueError):
    pass


def text(values, key, label, pattern, *, optional=False):
    raw = values.get(key, "")
    if isinstance(raw, str):
        value = raw.strip()
        if value == "" and optional:
            return value
        if len(value) <= 253 and re.fullmatch(pattern, value):
            return value
    raise InvalidInput(f"Enter a valid {label}.")


def choice(values, key, label, options):
    value = values.get(key)
    if not isinstance(value, str) or value not in options:
        raise InvalidInput(f"Select a valid {label}.")
    return value


def port(values, key, label):
    value = int(text(values, key, label, r"[0-9]{1,5}"))
    if not 1 <= value <= 65535:
        raise InvalidInput(f"{label.capitalize()} must be between 1 and 65535.")
    return value


def ipv4(values, key, label, *, cidr=False):
    value = text(values, key, label, r"[0-9./]+" if cidr else r"[0-9.]+")
    try:
        if cidr and "/" in value:
            return str(ipaddress.IPv4Network(value))
        return str(ipaddress.IPv4Address(value))
    except ValueError as error:
        raise InvalidInput(f"Enter a valid {label}.") from error


def private_dns(values, label):
    return {
        "source_resource_group": text(values, "dns_group", f"{label} DNS resource group", RESOURCE_GROUP),
        "source_subscription_id": text(values, "dns_subscription", f"{label} DNS subscription ID", GUID),
    }


def rows(values, key, label):
    entries = values.get(key)
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_ROWS:
        raise InvalidInput(f"Add between 1 and {MAX_ROWS} {label}.")
    if not all(isinstance(entry, dict) for entry in entries):
        raise InvalidInput(f"Enter valid {label}.")
    return entries


def unique(values, label):
    if len(values) != len(set(values)):
        raise InvalidInput(f"{label} must be unique.")


def configure_pool(application, values):
    mode = choice(values, "ssl_mode", "client TLS mode", ("offload", "passthrough"))
    application["ssl_mode"] = mode
    if mode == "passthrough":
        application["backend_tls"] = False
        application["monitor_type"] = "tcp"
        application.pop("backend_tls_verify", None)
        application.pop("backend_tls_name", None)
    else:
        protocol = choice(values, "pool_protocol", "pool protocol", ("http", "https-verify", "https-insecure"))
        application["backend_tls"] = protocol != "http"
        application["monitor_type"] = choice(
            values, "monitor", "pool monitor", ("tcp", "https" if application["backend_tls"] else "http")
        )
        if application["backend_tls"]:
            verify = protocol == "https-verify"
            application["backend_tls_verify"] = verify
            tls_name = text(values, "pool_tls_name", "backend TLS hostname", HOSTNAME, optional=not verify)
            if tls_name:
                application["backend_tls_name"] = tls_name
            else:
                application.pop("backend_tls_name", None)
        else:
            application.pop("backend_tls_verify", None)
            application.pop("backend_tls_name", None)
        backend_host = text(values, "backend_host", "backend Host header", HOSTNAME, optional=True)
        if backend_host:
            application["backend_host"] = backend_host
    members = []
    for index, member in enumerate(rows(values, "members", "pool members"), start=1):
        label = f"pool member {index}"
        members.append({
            "name": text(member, "name", f"{label} name", r"[A-Za-z0-9][A-Za-z0-9_.-]*"),
            "address": ipv4(member, "address", f"{label} IPv4 address"),
            "port": port(member, "port", f"{label} port"),
        })
    unique([member["name"].lower() for member in members], "Pool member names")
    unique([member["address"] for member in members], "Pool member addresses")
    application["pool_members"] = members
    application.pop("backend_port", None)


def configure_routes(application, values):
    routes = []
    for index, route in enumerate(rows(values, "routes", "routes"), start=1):
        label = f"route {index}"
        name = text(route, "name", f"{label} component name", NAME)
        prefix = text(route, "path_prefix", f"{label} path prefix", ROUTE_PREFIX)
        backend_type = choice(route, "backend_type", f"{label} backend type", ("webapp", "fqdn"))
        backend = {"type": backend_type}
        if backend_type == "webapp":
            backend.update(
                resource_group=text(route, "resource_group", f"{label} Web App resource group", RESOURCE_GROUP),
                webapp_name=text(route, "webapp_name", f"{label} Web App name", r"[A-Za-z0-9-]{1,60}"),
                private_dns=private_dns(route, label),
            )
        else:
            backend["fqdn"] = text(route, "fqdn", f"{label} backend hostname", HOSTNAME)
        backend["port"] = port(route, "port", f"{label} backend port")
        routes.append({"name": name, "path_prefix": prefix, "backend": backend})
    unique([route["name"] for route in routes], "Route component names")
    prefixes = [route["path_prefix"].rstrip("/") or "/" for route in routes]
    unique(prefixes, "Route paths")
    if "/" not in prefixes:
        raise InvalidInput("Add a default route with path prefix /.")
    application["routes"] = routes


def build_workload(values):
    if not isinstance(values, dict):
        raise InvalidInput("Enter workload settings.")
    kind = choice(values, "workload_type", "workload type", WORKLOADS)
    name = text(values, "client_name", "experiment name (lowercase, starting with a letter)", NAME)
    if name in ("replace-with-client-name", "replace-with-experiment-name"):
        raise InvalidInput("Replace the experiment name placeholder with the actual experiment name.")
    hostname = text(values, "public_hostname", "public hostname", HOSTNAME).lower()
    if "." not in hostname and not (kind == "ip_pool" and values.get("ssl_mode") == "passthrough"):
        raise InvalidInput("TLS offload requires a fully qualified public hostname.")

    with (WORKLOAD_DIR / WORKLOADS[kind][1]).open(encoding="utf-8") as template:
        workload = yaml.safe_load(template)
    workload["workloadCommonName"] = name
    workload["location"] = choice(values, "location", "Azure region", REGIONS)
    listener = workload["workload_North_South_rules"][0]
    listener["sourceIP"] = ipv4(values, "source_ip", "client source IPv4 address or CIDR", cidr=True)
    application = workload["application"]
    application["public_hostname"] = hostname

    if kind in ("container_app", "webapp"):
        application["resource_group"] = text(values, "resource_group", "application resource group", RESOURCE_GROUP)
        application["private_dns"] = private_dns(values, "application")
        application["backend_tls_name"] = text(values, "azure_tls_name", "backend TLS hostname", HOSTNAME)
        backend_host = text(values, "backend_host", "backend Host header", HOSTNAME, optional=True)
        if backend_host:
            application["backend_host"] = backend_host
        if kind == "container_app":
            application["container_app"]["name"] = text(values, "app_name", "Container App name", r"[a-z0-9-]{2,32}")
        else:
            application["webapp"]["name"] = text(values, "app_name", "Web App name", r"[a-zA-Z0-9-]{2,60}")
            application["service_plan"]["sku"] = text(values, "sku", "App Service plan SKU", r"[A-Za-z0-9]+")
            application["webapp"]["container_settings"]["name"] = text(
                values, "image", "container image reference", r"[a-zA-Z0-9][a-zA-Z0-9._:/@-]*"
            )
            application["webapp"]["app_settings"]["WEBSITES_PORT"] = str(port(values, "web_port", "container port"))
            egress_ip = ipv4(values, "egress_ip", "BIG-IP outbound public IPv4 address")
            application["access_rules"][0]["ip_address"] = f"{egress_ip}/32"
    elif kind == "docker_swarm":
        application["server_ip"] = ipv4(values, "server_ip", "Swarm node IPv4 address")
        application["backend_port"] = port(values, "swarm_port", "Swarm published port")
        backend_host = text(values, "backend_host", "backend Host header", HOSTNAME, optional=True)
        if backend_host:
            application["backend_host"] = backend_host
    elif kind == "ip_pool":
        configure_pool(application, values)
    elif kind == "routes":
        configure_routes(application, values)

    content = yaml.safe_dump(workload, sort_keys=False, explicit_start=True)
    if "REPLACE_WITH_" in content:
        raise InvalidInput("Replace all REPLACE_WITH_ placeholders before generating YAML.")
    return {"filename": f"{name}.yaml", "yaml": content, "template": WORKLOADS[kind][1]}


@app.get("/")
def index():
    return render_template("index.html", workloads=WORKLOADS, regions=REGIONS, max_rows=MAX_ROWS)


@app.get("/aws")
def aws_index():
    return render_template("aws.html", max_rows=MAX_ROWS)


@app.post("/generate")
def generate():
    try:
        values = request.get_json(silent=True)
        cloud = values.get("cloud", "azure") if isinstance(values, dict) else "azure"
        if cloud == "aws":
            return aws_picker.build_workload(values)
        if cloud != "azure":
            raise InvalidInput("Select a valid cloud.")
        return build_workload(values)
    except (InvalidInput, aws_picker.InvalidInput) as error:
        return {"error": str(error)}, 400
