"use strict";

const form = document.querySelector("#aws-form");
const members = document.querySelector("#members");
const routes = document.querySelector("#routes");
const result = document.querySelector("#result");
const error = document.querySelector("#error");
const download = document.querySelector("#download");
form.noValidate = true;
let revision = 0;
let downloadUrl = null;
let downloadFilename = "";

function invalidate() {
  fieldValidation.clear(form);
  revision += 1;
  if (downloadUrl) {
    URL.revokeObjectURL(downloadUrl);
    downloadUrl = null;
  }
  download.disabled = true;
  result.hidden = true;
  error.hidden = true;
}

function updateFields() {
  const isPool = form.elements.workload_type.value === "pool";
  const passthrough = form.elements.ssl_mode.value === "passthrough";
  const protocol = form.elements.backend_protocol.value;
  const pool = document.querySelector("#pool-settings");
  const routeSettings = document.querySelector("#route-settings");
  pool.hidden = !isPool;
  pool.disabled = !isPool;
  routeSettings.hidden = isPool;
  routeSettings.disabled = isPool;
  const offload = document.querySelector("#offload-settings");
  offload.hidden = passthrough;
  offload.disabled = passthrough;
  document.querySelector("#tls-name-label").hidden = protocol === "http";
  form.elements.backend_tls_name.disabled = protocol === "http";
  form.elements.backend_tls_name.required = !passthrough && protocol === "https-verify";
  document.querySelector("#ca-label").hidden = protocol !== "https-verify";
  form.elements.backend_ca_file.disabled = protocol !== "https-verify";
  if (passthrough) form.elements.monitor_type.value = "tcp";
  form.elements.monitor_type.disabled = passthrough;
}

function addRow(list) {
  if (list.children.length >= Number(form.dataset.maxRows)) return;
  list.append(document.querySelector(`#${list.id}-row`).content.cloneNode(true));
  updateRows(list);
}

function updateRows(list) {
  for (const row of list.children) row.querySelector("[data-remove]").disabled = list.children.length === 1;
  form.querySelector(`[data-add=${list.id}]`).disabled = list.children.length >= Number(form.dataset.maxRows);
}

form.addEventListener("input", invalidate);
form.addEventListener("change", () => { invalidate(); updateFields(); });
form.addEventListener("click", event => {
  const add = event.target.closest("[data-add]");
  const remove = event.target.closest("[data-remove]");
  if (add) addRow(document.getElementById(add.dataset.add));
  else if (remove) {
    const row = remove.closest("[data-row]");
    const list = row.parentElement;
    row.remove();
    updateRows(list);
  } else return;
  invalidate();
});

function collectRows(list) {
  return Array.from(list.children, row => Object.fromEntries(
    Array.from(row.querySelectorAll("[name]"), input => [input.name, input.value])
  ));
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  invalidate();
  if (!fieldValidation.native(form)) return;
  const submittedRevision = revision;
  const values = Object.fromEntries(new FormData(form));
  values.cloud = "aws";
  if (values.workload_type === "pool") {
    values.members = collectRows(members);
    if (values.ssl_mode === "passthrough") values.monitor_type = "tcp";
  } else {
    values.routes = collectRows(routes);
  }
  try {
    const response = await fetch(form.action, {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(values)
    });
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
  } catch (problem) {
    if (submittedRevision !== revision) return;
    error.textContent = `Unable to generate YAML: ${problem.message}`;
    error.hidden = false;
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
addRow(routes);
routes.querySelector("[name=path_prefix]").value = "/";
updateFields();
