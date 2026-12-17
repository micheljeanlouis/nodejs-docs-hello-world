"use strict";

const form = document.querySelector("#workload");
const workloadType = form.elements.namedItem("workload_type");
const previewButton = document.querySelector("#preview-button");
const result = document.querySelector("#result");
const errorMessage = document.querySelector("#error");
const members = document.querySelector("#members");
const routes = document.querySelector("#routes");
const sslMode = form.elements.namedItem("ssl_mode");
const poolProtocol = form.elements.namedItem("pool_protocol");
const tlsName = form.elements.namedItem("pool_tls_name");
const monitor = form.elements.namedItem("monitor");
const download = document.querySelector("#download");
form.noValidate = true;
let revision = 0;
let downloadUrl = null;
let downloadFilename = "";

document.querySelector("#cloud").addEventListener("change", (event) => {
  const isAws = event.target.value === "aws";
  document.querySelector("#azure-picker").hidden = isAws;
  document.querySelector("#aws-picker").hidden = !isAws;
  invalidatePreview();
});

function toggleFieldset(fieldset, enabled) {
  fieldset.hidden = !enabled;
  fieldset.disabled = !enabled;
}

function showWorkload() {
  for (const fieldset of form.querySelectorAll("[data-types]")) {
    toggleFieldset(fieldset, fieldset.dataset.types.split(" ").includes(workloadType.value));
  }
  const filename = workloadType.selectedOptions[0].dataset.template;
  document.querySelector("#selected-template").textContent = filename ? `Template: ${filename}` : "";
  previewButton.disabled = !filename;
}

function showPoolSettings() {
  const offload = sslMode.value === "offload";
  const https = poolProtocol.value !== "http";
  toggleFieldset(document.querySelector("#offload-settings"), offload);
  document.querySelector("#passthrough-note").hidden = offload;
  document.querySelector("#pool-tls-label").hidden = !https;
  tlsName.disabled = !https;
  tlsName.required = poolProtocol.value === "https-verify";
  for (const option of monitor.options) {
    option.disabled = option.value !== "tcp" && option.value !== (https ? "https" : "http");
    option.hidden = option.disabled;
  }
  if (!monitor.selectedOptions[0] || monitor.selectedOptions[0].disabled) monitor.value = "tcp";
}

function showRouteBackend(row) {
  const type = row.querySelector("[name=backend_type]").value;
  for (const fieldset of row.querySelectorAll("[data-backend]")) {
    toggleFieldset(fieldset, fieldset.dataset.backend === (type === "webapp" ? "webapp" : "fqdn"));
  }
  const source = row.querySelector("[name=dns_source]");
  const none = source.querySelector('[value="none"]');
  none.disabled = type === "webapp";
  none.hidden = none.disabled;
  if (none.disabled && source.value === "none") source.value = "dns_zone";
  showDnsSettings(row);
}

function showDnsSettings(scope) {
  const source = scope.querySelector("[name=dns_source]").value;
  const target = scope.querySelector("[data-dns-enabled]");
  if (target) toggleFieldset(target, source !== "none");
  for (const fieldset of scope.querySelectorAll("[data-dns-source]")) {
    toggleFieldset(fieldset, fieldset.dataset.dnsSource === source);
  }
}

function updateRows(list) {
  const label = list === routes ? "Route" : "Pool member";
  for (const [index, row] of Array.from(list.children).entries()) {
    row.querySelector("legend").textContent = `${label} ${index + 1}`;
    const removeButton = row.querySelector("[data-remove]");
    removeButton.disabled = list.children.length === 1;
    removeButton.setAttribute("aria-label", `Remove ${label.toLowerCase()} ${index + 1}`);
  }
  form.querySelector(`[data-add=${list.id}]`).disabled = list.children.length >= Number(form.dataset.maxRows);
}

function addRow(list, defaults = {}) {
  const fragment = document.querySelector(`#${list.id}-row`).content.cloneNode(true);
  const row = fragment.firstElementChild;
  for (const [name, value] of Object.entries(defaults)) row.querySelector(`[name="${name}"]`).value = value;
  if (list === routes) showRouteBackend(row);
  list.append(fragment);
  updateRows(list);
  return row;
}

function invalidatePreview() {
  fieldValidation.clear(form);
  revision += 1;
  if (downloadUrl) {
    URL.revokeObjectURL(downloadUrl);
    downloadUrl = null;
  }
  download.disabled = true;
  result.hidden = true;
  errorMessage.hidden = true;
}

form.addEventListener("input", invalidatePreview);
form.addEventListener("change", (event) => {
  if (event.target === workloadType) showWorkload();
  if (event.target === poolProtocol || event.target === sslMode) showPoolSettings();
  if (event.target.name === "backend_type") showRouteBackend(event.target.closest("[data-row]"));
  if (event.target.name === "dns_source") showDnsSettings(event.target.closest("[data-dns-scope]"));
  invalidatePreview();
});

form.addEventListener("click", (event) => {
  const add = event.target.closest("[data-add]");
  const remove = event.target.closest("[data-remove]");
  if (add) {
    addRow(document.getElementById(add.dataset.add)).querySelector("input").focus();
  } else if (remove) {
    const row = remove.closest("[data-row]");
    const list = row.parentElement;
    const nextFocus = (row.nextElementSibling || row.previousElementSibling).querySelector("input");
    row.remove();
    updateRows(list);
    nextFocus.focus();
  } else {
    return;
  }
  invalidatePreview();
});

function collectFields(scope, include) {
  return Object.fromEntries(
    Array.from(scope.querySelectorAll("[name]:not(:disabled)"))
      .filter(include)
      .map((field) => [field.name, field.value]),
  );
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  invalidatePreview();
  if (!fieldValidation.native(form)) return;
  const submittedRevision = revision;
  const values = collectFields(form, (field) => !field.closest("[data-row]"));
  if (values.workload_type === "ip_pool") values.members = Array.from(members.children, (row) => collectFields(row, () => true));
  if (values.workload_type === "routes") values.routes = Array.from(routes.children, (row) => collectFields(row, () => true));
  try {
    const response = await fetch(form.action, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(values),
    });
    if (!response.headers.get("Content-Type")?.includes("application/json")) {
      throw new Error(`YAML generation failed (HTTP ${response.status}).`);
    }
    const body = await response.json();
    if (submittedRevision !== revision) return;
    if (!response.ok) {
      if (fieldValidation.server(form, body)) return;
      throw new Error(body.error || `YAML generation failed (HTTP ${response.status}).`);
    }
    downloadUrl = URL.createObjectURL(new Blob([body.yaml], {type: "application/yaml"}));
    downloadFilename = body.filename;
    download.disabled = false;
    document.querySelector("#preview").textContent = body.yaml;
    result.hidden = false;
    document.querySelector("#result-title").focus();
  } catch (error) {
    if (submittedRevision !== revision) return;
    errorMessage.textContent = error.message;
    errorMessage.hidden = false;
    errorMessage.focus();
  }
});

download.addEventListener("click", () => {
  if (!downloadUrl) return;
  const link = document.createElement("a");
  link.href = downloadUrl;
  link.download = downloadFilename;
  link.click();
});

addRow(members);
addRow(routes, {name: "default", path_prefix: "/"});
showDnsSettings(document.querySelector("#application-dns"));
showPoolSettings();
showWorkload();
