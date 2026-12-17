import ipaddress
import re

import yaml

from validation import InvalidInput, require_unique, row_context


def text(values, key, label, optional=False):
    value = values.get(key, "")
    if not isinstance(value, str) or len(value.strip()) > 253:
        raise InvalidInput(f"Enter a valid {label}.", key)
    value = value.strip()
    if not value and not optional:
        raise InvalidInput(f"Enter a valid {label}.", key)
    return value


def choice(values, key, label, options):
    value = text(values, key, label)
    if value not in options:
        raise InvalidInput(f"Select a valid {label}.", key)
    return value


def hostname(values, key, label, optional=False):
    value = text(values, key, label, optional).lower()
    if not value and optional:
        return value
    labels = value.split(".")
    if (len(labels) < 2 or re.fullmatch(r"[0-9.]+", value)
            or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels)):
        raise InvalidInput(f"Enter a valid {label}.", key)
    return value


def backend_header(values, label):
    if "backend_header" in values and "backend_host" in values:
        raise InvalidInput(f"Specify only backend_header, not both header fields for {label}.", "backend_header")
    key = "backend_host" if "backend_host" in values else "backend_header"
    return hostname(values, key, label, optional=True)


def address(values, key, label):
    value = text(values, key, label).lower()
    try:
        if str(ipaddress.IPv4Address(value)) == value:
            return value
    except ipaddress.AddressValueError:
        pass
    try:
        return hostname(values, key, label)
    except InvalidInput as error:
        raise InvalidInput(f"Enter a valid IPv4 address or hostname for {label}.", key) from error


def port(values, key, label):
    value = text(values, key, label)
    if not re.fullmatch(r"[0-9]{1,5}", value) or not 1 <= int(value) <= 65535:
        raise InvalidInput(f"Enter a {label} from 1 to 65535.", key)
    return int(value)


def rows(values, key, label):
    result = values.get(key)
    if not isinstance(result, list) or not 1 <= len(result) <= 50 or not all(isinstance(row, dict) for row in result):
        raise InvalidInput(f"Add between 1 and 50 valid {label}.", key)
    return result


def build_workload(values):
    if not isinstance(values, dict):
        raise InvalidInput("Enter workload settings.")
    name = text(values, "workload_name", "workload name")
    if not re.fullmatch(r"[a-z](?:[a-z0-9-]{0,25}[a-z0-9])?", name):
        raise InvalidInput("Use a lowercase workload name of up to 27 letters, numbers, or hyphens.", "workload_name")
    source = text(values, "workload_source", "source IPv4 CIDR")
    try:
        if str(ipaddress.IPv4Network(source, strict=True)) != source:
            raise ValueError()
    except ValueError as error:
        raise InvalidInput("Enter a canonical source IPv4 CIDR, for example 192.0.2.0/24.", "workload_source") from error
    listener = text(values, "workload_port", "BIG-IP listener port")
    if listener != "auto":
        listener = port(values, "workload_port", "BIG-IP listener port")
    kind = choice(values, "workload_type", "workload type", ("pool", "routes"))
    application = {"type": kind, "public_hostname": hostname(values, "public_hostname", "public hostname")}
    if kind == "pool":
        mode = choice(values, "ssl_mode", "client TLS mode", ("offload", "passthrough"))
        application["ssl_mode"] = mode
        application["monitor_type"] = choice(
            values, "monitor_type", "monitor", ("tcp",) if mode == "passthrough" else ("tcp", "http", "https")
        )
        protocol = "http" if mode == "passthrough" else choice(
            values, "backend_protocol", "backend protocol", ("http", "https-verify", "https-insecure")
        )
        application["backend_tls"] = protocol != "http"
        ca_file = text(values, "backend_ca_file", "backend CA bundle path", optional=True)
        if ca_file and protocol != "https-verify":
            raise InvalidInput("A backend CA bundle path requires HTTPS with certificate verification.", "backend_ca_file")
        if application["backend_tls"]:
            application["backend_tls_verify"] = protocol == "https-verify"
            tls_name = hostname(values, "backend_tls_name", "backend TLS hostname", optional=protocol != "https-verify")
            if tls_name:
                application["backend_tls_name"] = tls_name
            if ca_file:
                application["backend_ca_file"] = ca_file
        if mode == "offload":
            header = backend_header(values, "backend Host header")
            if header:
                application["backend_header"] = header
        members = []
        for index, row in enumerate(rows(values, "members", "pool members"), 1):
            with row_context("members", index - 1):
                member_name = text(row, "name", f"pool member {index} name")
                if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}", member_name):
                    raise InvalidInput(f"Enter a valid pool member {index} name.", "name")
                members.append({"name": member_name, "address": address(row, "address", f"pool member {index}"),
                                "port": port(row, "port", f"pool member {index} port")})
        require_unique([row["name"].lower() for row in members], "Pool member names", "members", "name")
        require_unique([row["address"] for row in members], "Pool member addresses", "members", "address")
        application["pool_members"] = members
    else:
        application["ssl_mode"] = "offload"
        routes = []
        for index, row in enumerate(rows(values, "routes", "routes"), 1):
            with row_context("routes", index - 1):
                route_name = text(row, "name", f"route {index} name")
                path = text(row, "path_prefix", f"route {index} path")
                if not re.fullmatch(r"[a-z](?:[a-z0-9-]{0,25}[a-z0-9])?", route_name):
                    raise InvalidInput(f"Enter a valid route {index} name.", "name")
                if not re.fullmatch(r"/(?:[A-Za-z0-9._~-]+(?:/[A-Za-z0-9._~-]+)*)?", path):
                    raise InvalidInput(f"Enter a valid route {index} path without a trailing slash.", "path_prefix")
                route = {"name": route_name, "path_prefix": path, "address": address(row, "address", f"route {index}"),
                         "port": port(row, "port", f"route {index} port"),
                         "tls_name": hostname(row, "tls_name", f"route {index} TLS hostname")}
                header = backend_header(row, f"route {index} Host header")
                if header:
                    route["backend_header"] = header
                routes.append(route)
        require_unique([row["name"] for row in routes], "Route names", "routes", "name")
        require_unique([row["path_prefix"] for row in routes], "Route paths", "routes", "path_prefix")
        if sum(row["path_prefix"] == "/" for row in routes) != 1:
            raise InvalidInput("Add exactly one default route with path /.", "path_prefix", "routes", 0)
        application["routes"] = routes
    workload = {"workloadCommonName": name, "workload_source": source, "workload_port": listener,
                "application": application}
    return {"filename": f"{name}.yaml", "yaml": yaml.safe_dump(workload, sort_keys=False, explicit_start=True)}
