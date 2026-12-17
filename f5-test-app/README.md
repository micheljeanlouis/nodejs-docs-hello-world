# F5 test application

A small application for testing F5 routing. App 01 is the main page. The
Highcharts and TiTiler routes are test endpoints, not the actual products.

With `APP_ROLE=main`, `GET /` serves a page containing only
`hello this is webapp page`. Without that setting, `GET /` returns JSON.
`GET /health` and other GET paths return JSON containing the app name, status,
request path, and host. Responses are not cached. HEAD requests are supported
for health probes.

Run locally with Node.js 22 or later:

```sh
APP_NAME=app-01 APP_ROLE=main npm start
```

For private App Service endpoints, use each app's Azure hostname for the backend
Host header and TLS SNI, and resolve it to its private endpoint. Configure F5
health probes to use `/health` and the corresponding hostname.

## Workload YAML creator

The workload picker generates Azure or AWS workload YAML locally; it does not
connect to a cloud or deploy resources. From `f5-test-app`, run:

```sh
python3 -m venv .venv
.venv/bin/pip install -r workload-picker/requirements.txt
cd workload-picker
../.venv/bin/waitress-serve --listen=127.0.0.1:8081 app:app
```

Open http://127.0.0.1:8081/. Google Cloud is not yet supported.
**Existing Azure Web App** generates BIG-IP publishing configuration without
creating or modifying the Web App or its App Service plan.
Azure paths can target Web Apps, Storage, Container Instances, Container Apps,
or HTTPS hostnames. For private DNS, choose either a source zone or a private
endpoint ID and specify the hub DNS destination; FQDN routes may also use an
already-resolvable address. AWS backends use `backend_header` for an optional
HTTP Host header. Field validation appears above the relevant input.

The generated YAML must be reviewed and run separately with the corresponding
Azure or AWS workload playbooks. The picker does not discover resources or
configure cloud networking, DNS, certificates, or authentication.

## Deployed test environment

The three apps use the existing `scsx-jeanlouism-hello-plan` B1 plan in Canada
East, which also hosts an existing app. The private endpoints are in the East
US `f5-test-spoke-vnet` (`10.160.100.0/24`), peered with `hub_vnet`. The
existing `privatelink.azurewebsites.net` zone is linked to the hub.

| Route | Backend hostname | Private endpoint IP at deployment |
| --- | --- | --- |
| `/` (default) | mjl-f5test-bcbef7aa-01.azurewebsites.net | 10.160.100.7 |
| `/highcharts/` | mjl-f5test-bcbef7aa-02.azurewebsites.net | 10.160.100.4 |
| `/titiler/` | mjl-f5test-bcbef7aa-03.azurewebsites.net | 10.160.100.5 |
| `/files/` | mjlf5filesbcbef7aa.blob.core.windows.net | 10.160.100.8 |

The private Blob Storage account contains an empty `files` container. Anonymous
access is disabled: access to `/files/<blob>` requires appropriate authorization,
such as a short-lived SAS. Configure the F5 Blob backend Host header and TLS SNI
to the storage hostname, preserving the path and authorization query string.
The Blob private DNS zone is linked to the hub and test spoke.

Use HTTPS on port 443 and prefer DNS over hard-coded addresses. Public network
access is disabled for all three apps. The existing F5 configuration was not
modified; verify private DNS, routing, and health probes from the F5 before
using its virtual servers.

The shared B1 plan reached high CPU during deployment and startup. Check app
status and plan utilization before testing, and consider a separate plan with
sufficient quota and capacity. The four private endpoints continue to incur
charges while the apps are stopped; traffic may incur additional cross-region
charges.
