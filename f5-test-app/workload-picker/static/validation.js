"use strict";

const fieldValidation = (() => {
  let nextId = 0;

  function clear(form) {
    for (const field of form.querySelectorAll("[data-validation-error]")) {
      const id = field.dataset.validationError;
      document.getElementById(id)?.remove();
      const descriptions = (field.getAttribute("aria-describedby") || "").split(/\s+/).filter(value => value && value !== id);
      if (descriptions.length) field.setAttribute("aria-describedby", descriptions.join(" "));
      else field.removeAttribute("aria-describedby");
      field.removeAttribute("aria-invalid");
      delete field.dataset.validationError;
    }
  }

  function show(field, message) {
    const label = field.closest("label");
    if (!label) return false;
    const notice = document.createElement("span");
    notice.id = `validation-error-${++nextId}`;
    notice.className = "field-error";
    notice.setAttribute("role", "alert");
    notice.textContent = message;
    field.insertAdjacentElement("beforebegin", notice);
    field.setAttribute("aria-describedby", [field.getAttribute("aria-describedby"), notice.id].filter(Boolean).join(" "));
    field.setAttribute("aria-invalid", "true");
    field.dataset.validationError = notice.id;
    field.focus();
    return true;
  }

  function native(form) {
    const field = Array.from(form.elements).find(element => element.willValidate && !element.validity.valid);
    if (!field) return true;
    if (!show(field, field.validationMessage)) field.reportValidity();
    return false;
  }

  function server(form, body) {
    if (!body.field) return false;
    let scope = form;
    if (body.section) {
      if (!["members", "routes"].includes(body.section) || !Number.isInteger(body.index)) return false;
      scope = form.querySelector(`#${body.section}`)?.children[body.index];
      if (!scope) return false;
    }
    const field = Array.from(scope.querySelectorAll("[name]")).find(element =>
      element.name === body.field && !element.matches(":disabled") &&
      (body.section || !element.closest("[data-row]"))
    );
    return field ? show(field, body.error) : false;
  }

  return {clear, native, server};
})();
