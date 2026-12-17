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
        webapp = self.workload(
            "webapp", "webapp", **AZURE, sku="B1", image="nginx:latest", web_port="8080", egress_ip="192.0.2.11",
        )
        self.assertEqual(webapp["webapp"]["app_settings"]["WEBSITES_PORT"], "8080")
        self.assertEqual(webapp["access_rules"][0]["ip_address"], "192.0.2.11/32")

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
            "backend_host": "backend.example.net",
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
