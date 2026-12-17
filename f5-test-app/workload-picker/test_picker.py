import unittest

import yaml

from app import app


COMMON = {
    "client_name": "test-client",
    "public_hostname": "app.example.com",
    "location": "canadacentral",
    "source_ip": "192.0.2.0/24",
}
AZURE = {
    "app_name": "test-app",
    "resource_group": "rg-apps",
    "dns_group": "rg-dns",
    "dns_subscription": "00000000-0000-0000-0000-000000000001",
    "azure_tls_name": "test-app.example.net",
}
ENDPOINT_ID = "/subscriptions/00000000-0000-0000-0000-000000000002/resourceGroups/spoke/providers/Microsoft.Network/privateEndpoints/app-endpoint"
DNS_TARGET = {
    "dns_zone": "privatelink.azurewebsites.net",
    "dns_target_subscription": "00000000-0000-0000-0000-000000000003",
    "dns_target_group": "hub-dns",
}
MEMBERS = [
    {"name": "docker-01", "address": "192.0.2.10", "port": "8443"},
    {"name": "docker-02", "address": "192.0.2.11", "port": "8443"},
]
DEFAULT_ROUTE = {
    "name": "main-app",
    "path_prefix": "/",
    "backend_type": "webapp",
    "port": "443",
    **AZURE,
    "webapp_name": AZURE["app_name"],
}
FILES_ROUTE = {
    "name": "files",
    "path_prefix": "/files/",
    "backend_type": "fqdn",
    "fqdn": "storage.example.net",
    "port": "443",
}


class PickerTest(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def generate(self, workload_type, **fields):
        return self.client.post("/generate", json={**COMMON, "workload_type": workload_type, **fields})

    def workload(self, workload_type, template, **fields):
        response = self.generate(workload_type, **fields)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        output = response.get_json()
        self.assertEqual(output["filename"], "test-client.yaml")
        self.assertEqual(output["template"], f"template_{template}.yaml")
        self.assertNotIn("REPLACE_WITH_", output["yaml"])
        workload = yaml.safe_load(output["yaml"])
        self.assertEqual(workload["workloadCommonName"], COMMON["client_name"])
        self.assertEqual(workload["workload_North_South_rules"][0]["sourceIP"], COMMON["source_ip"])
        self.assertEqual(workload["application"]["type"], workload_type)
        return workload["application"]

    def test_azure_and_swarm_templates(self):
        container = self.workload("container_app", "container_app", **AZURE)
        self.assertEqual(container["container_app"]["name"], "test-app")
        self.assertEqual(container["private_dns"]["source_subscription_id"], AZURE["dns_subscription"])
        self.assertEqual(container["backend_tls_name"], AZURE["azure_tls_name"])
        swarm = self.workload("docker_swarm", "docker_swarm", server_ip="192.0.2.10", swarm_port="8080")
        self.assertEqual(swarm["server_ip"], "192.0.2.10")
        self.assertEqual(swarm["backend_port"], 8080)

    def test_existing_webapp_omits_provisioning_configuration(self):
        webapp = self.workload("webapp", "webapp", **AZURE, backend_host="app.azurewebsites.net")
        self.assertIs(webapp["manage"], False)
        self.assertEqual(webapp["webapp"], {"name": AZURE["app_name"]})
        self.assertEqual(webapp["backend_host"], "app.azurewebsites.net")
        self.assertEqual(webapp["backend_tls_name"], AZURE["azure_tls_name"])
        self.assertNotIn("service_plan", webapp)
        self.assertNotIn("access_rules", webapp)

    def test_ip_pool_tls_modes(self):
        insecure = self.workload(
            "ip_pool", "ip_pool", members=MEMBERS, ssl_mode="offload", pool_protocol="https-insecure",
            monitor="https", pool_tls_name="backend.example.net", backend_host="app.internal.example.net",
        )
        self.assertTrue(insecure["backend_tls"])
        self.assertFalse(insecure["backend_tls_verify"])
        self.assertEqual(insecure["backend_tls_name"], "backend.example.net")
        self.assertEqual(insecure["backend_host"], "app.internal.example.net")
        self.assertEqual(insecure["monitor_type"], "https")
        self.assertEqual([member["port"] for member in insecure["pool_members"]], [8443, 8443])
        passthrough = self.workload("ip_pool", "ip_pool", members=MEMBERS, ssl_mode="passthrough")
        self.assertEqual(passthrough["ssl_mode"], "passthrough")
        self.assertFalse(passthrough["backend_tls"])
        self.assertNotIn("backend_tls_name", passthrough)
        self.assertNotIn("backend_tls_verify", passthrough)
        self.assertEqual(passthrough["monitor_type"], "tcp")
        error = self.generate(
            "ip_pool", members=MEMBERS, ssl_mode="offload", pool_protocol="https-verify", monitor="tcp",
        )
        self.assertEqual(error.status_code, 400)
        self.assertIn("TLS hostname", error.get_json()["error"])

    def test_routes_replace_examples_and_require_unique_paths_and_default(self):
        application = self.workload("routes", "multi_webapp", routes=[DEFAULT_ROUTE, FILES_ROUTE])
        self.assertEqual([route["name"] for route in application["routes"]], ["main-app", "files"])
        self.assertEqual(application["routes"][0]["backend"]["webapp_name"], "test-app")
        self.assertEqual(application["routes"][1]["backend"], {"type": "fqdn", "fqdn": "storage.example.net", "port": 443})
        for routes, message in (
            ([FILES_ROUTE], "default route"),
            ([DEFAULT_ROUTE, FILES_ROUTE, {**FILES_ROUTE, "name": "files-alt", "path_prefix": "/files"}], "unique"),
            ([DEFAULT_ROUTE, {**FILES_ROUTE, "fqdn": "https://storage.example.net/path"}], "hostname"),
        ):
            with self.subTest(message=message):
                response = self.generate("routes", routes=routes)
                self.assertEqual(response.status_code, 400)
                self.assertIn(message, response.get_json()["error"])

    def test_named_route_backends_use_existing_fqdn_schema(self):
        routes = [DEFAULT_ROUTE]
        for kind in ("storage", "aci", "container_app"):
            routes.append({**FILES_ROUTE, "name": kind.replace("_", "-"),
                           "path_prefix": f"/{kind}", "backend_type": kind,
                           "fqdn": f"{kind.replace('_', '-')}.example.net"})
        application = self.workload("routes", "multi_webapp", routes=routes)
        for route, kind in zip(application["routes"][1:], ("storage", "aci", "container_app")):
            self.assertEqual(route["backend"], {
                "type": "fqdn", "fqdn": f"{kind.replace('_', '-')}.example.net", "port": 443,
            })

    def test_private_dns_source_choices_on_application_and_routes(self):
        endpoint = {"dns_source": "private_endpoint", "private_endpoint_id": ENDPOINT_ID, **DNS_TARGET}
        application = self.workload("container_app", "container_app", **{**AZURE, **endpoint})
        self.assertEqual(application["private_dns"], {
            "source": "private_endpoint", "private_endpoint_id": ENDPOINT_ID,
            "zone_name": DNS_TARGET["dns_zone"], "resource_group": DNS_TARGET["dns_target_group"],
            "target_subscription_id": DNS_TARGET["dns_target_subscription"],
        })
        dns_zone = {"dns_source": "dns_zone", "dns_group": "source-rg", "dns_subscription": AZURE["dns_subscription"],
                    "dns_source_record": "environment", **DNS_TARGET}
        routes = [{**DEFAULT_ROUTE, **endpoint}, {**FILES_ROUTE, **dns_zone}, {**FILES_ROUTE, "name": "external",
                  "path_prefix": "/external", "dns_source": "none"}]
        result = self.workload("routes", "multi_webapp", routes=routes)
        self.assertEqual(result["routes"][0]["backend"]["private_dns"]["private_endpoint_id"], ENDPOINT_ID)
        self.assertEqual(result["routes"][1]["backend"]["private_dns"]["source_record_name"], "environment")
        self.assertEqual(result["routes"][2]["backend"]["private_dns"], {"enabled": False})
        invalid = self.generate("routes", routes=[{**DEFAULT_ROUTE, **endpoint, "private_endpoint_id": "invalid"}])
        self.assertEqual((invalid.status_code, invalid.get_json()["field"]), (400, "private_endpoint_id"))

    def test_validation_identifies_fields_and_rows(self):
        result = self.generate("routes", routes=[DEFAULT_ROUTE, {**FILES_ROUTE, "fqdn": "https://invalid"}])
        self.assertEqual(result.status_code, 400)
        self.assertEqual((result.get_json()["field"], result.get_json()["section"], result.get_json()["index"]),
                         ("fqdn", "routes", 1))

    def test_invalid_port_and_legacy_do_not_generate_yaml(self):
        for kind, fields in (
            ("legacy", {}),
            ("docker_swarm", {"server_ip": "192.0.2.10", "swarm_port": "65536"}),
            ("ip_pool", {"ssl_mode": "passthrough", "members": [MEMBERS[0], {**MEMBERS[0], "name": "other"}]}),
        ):
            with self.subTest(kind=kind):
                result = self.generate(kind, **fields)
                self.assertEqual(result.status_code, 400)
                self.assertNotIn("yaml", result.get_json())

    def test_region_selection(self):
        for region in ("canadacentral", "canadaeast"):
            with self.subTest(region=region):
                result = self.generate("docker_swarm", location=region, server_ip="192.0.2.10", swarm_port="8080")
                self.assertEqual(result.status_code, 200)
                self.assertEqual(yaml.safe_load(result.get_json()["yaml"])["location"], region)
        result = self.generate("docker_swarm", location="westus", server_ip="192.0.2.10", swarm_port="8080")
        self.assertEqual(result.status_code, 400)
        self.assertIn("Azure region", result.get_json()["error"])

    def test_aws_pool_with_distinct_hostnames_and_custom_ca(self):
        response = self.client.post("/generate", json={
            "cloud": "aws", "workload_name": "eks-website", "public_hostname": "public.example.com",
            "workload_source": "192.0.2.0/24", "workload_port": "auto", "workload_type": "pool",
            "ssl_mode": "offload", "monitor_type": "https", "backend_protocol": "https-verify",
            "backend_tls_name": "backend.example.net", "backend_host": "backend.example.net",
            "backend_ca_file": "/Common/eks-ca.crt",
            "members": [{"name": "eks-ingress", "address": "ingress.example.net", "port": "443"}],
        })
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        workload = yaml.safe_load(response.get_json()["yaml"])
        self.assertEqual(workload["workload_source"], "192.0.2.0/24")
        self.assertEqual(workload["application"], {
            "type": "pool", "public_hostname": "public.example.com", "ssl_mode": "offload",
            "monitor_type": "https", "backend_tls": True, "backend_tls_verify": True,
            "backend_tls_name": "backend.example.net", "backend_ca_file": "/Common/eks-ca.crt",
            "backend_header": "backend.example.net",
            "pool_members": [{"name": "eks-ingress", "address": "ingress.example.net", "port": 443}],
        })
        self.assertNotIn("location", workload)

    def test_aws_routes_and_passthrough(self):
        common = {
            "cloud": "aws", "workload_name": "test-client", "public_hostname": "app.example.com",
            "workload_source": "192.0.2.0/24", "workload_port": "auto",
        }
        pool = {**common, "workload_type": "pool", "ssl_mode": "passthrough", "monitor_type": "tcp",
                "members": [{"name": "node", "address": "192.0.2.10", "port": "443"}]}
        response = self.client.post("/generate", json=pool)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertFalse(yaml.safe_load(response.get_json()["yaml"])["application"]["backend_tls"])
        route = {"name": "main", "path_prefix": "/", "address": "api.example.com",
                 "port": "443", "tls_name": "api.example.com"}
        response = self.client.post("/generate", json={**common, "workload_type": "routes", "routes": [route]})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual(yaml.safe_load(response.get_json()["yaml"])["application"]["routes"][0]["port"], 443)
        response = self.client.post("/generate", json={**common, "workload_type": "routes", "routes": [{**route, "path_prefix": "/api"}]})
        self.assertEqual(response.status_code, 400)
        self.assertIn("default route", response.get_json()["error"])
        self.assertEqual(self.client.post("/generate", json={**pool, "cloud": "unknown"}).status_code, 400)

    def test_experiment_name_placeholder_is_rejected(self):
        result = self.generate(
            "docker_swarm", client_name="replace-with-experiment-name",
            server_ip="192.0.2.10", swarm_port="8080",
        )
        self.assertEqual(result.status_code, 400)
        self.assertIn("experiment name", result.get_json()["error"])
