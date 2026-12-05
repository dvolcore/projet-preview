/* Quote and contact form delivery.
   Each request goes two ways at once: to the lead service on this domain
   (stored, then pushed to a phone) and to the business inbox by email through
   FormSubmit. Either one succeeding is a delivered request. If both fail the
   visitor keeps what they typed and gets call, text and email options.
   Without JavaScript the form posts to FormSubmit exactly as its markup says. */
(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root && root.document) api.init(root);
})(typeof window !== "undefined" ? window : null, function () {
  "use strict";

  const LIVE_HOSTS = ["projetkc.com", "www.projetkc.com"];
  const EMAIL_ENDPOINT = "https://formsubmit.co/ajax/projetllckc@gmail.com";
  const THANK_YOU = "/request-quote/thank-you/";
  const FIELDS = ["name", "email", "phone", "zip", "service", "urgency", "contact_pref", "message", "_honey"];

  function newRequestId(win) {
    if (win.crypto && typeof win.crypto.randomUUID === "function") return win.crypto.randomUUID();
    const bytes = win.crypto.getRandomValues(new Uint8Array(16));
    return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  }

  async function timedFetch(win, url, options, ms) {
    const controller = new win.AbortController();
    const timer = win.setTimeout(() => controller.abort(), ms);
    try { return await win.fetch(url, Object.assign({}, options, { signal: controller.signal })); }
    finally { win.clearTimeout(timer); }
  }

  async function storeLead(win, endpoint, data, requestId, formName) {
    const body = new URLSearchParams();
    FIELDS.forEach((key) => body.set(key, data.get(key) || ""));
    body.set("request_id", requestId);
    body.set("form", formName);
    try {
      const res = await timedFetch(win, endpoint, {
        method: "POST", body, keepalive: true,
        headers: { Accept: "application/json", "Content-Type": "application/x-www-form-urlencoded" }
      }, 10000);
      if (!res.ok) return false;
      return !!win.ProJetQuote.validateReceipt(await res.json(), requestId);
    } catch (_) { return false; }
  }

  /* Same JSON shape the pages already used successfully with FormSubmit. */
  async function emailLead(win, data) {
    const body = {};
    data.forEach((value, key) => { if (key.charAt(0) !== "_") body[key] = value; });
    body._subject = data.get("_subject") || "New quote request from projetkc.com";
    body._template = "table";
    try {
      const res = await timedFetch(win, EMAIL_ENDPOINT, {
        method: "POST", keepalive: true, body: JSON.stringify(body),
        headers: { "Content-Type": "application/json", Accept: "application/json" }
      }, 10000);
      const reply = await res.json();
      return res.ok && String(reply && reply.success) === "true";
    } catch (_) { return false; }
  }

  /* Resolves as soon as the outcome is known: stored leads wait only briefly
     for the email copy, unstored leads wait for the email answer. */
  async function deliver(win, endpoint, data, requestId, formName) {
    const emailed = emailLead(win, data);
    const stored = await storeLead(win, endpoint, data, requestId, formName);
    const wait = new Promise((resolve) => win.setTimeout(() => resolve(false), stored ? 3000 : 11000));
    const mailed = await Promise.race([emailed, wait]);
    return { stored, mailed };
  }

  function init(win) {
    if (!LIVE_HOSTS.includes(win.location.hostname)) return;
    const tools = win.ProJetQuote;
    if (!tools || !win.fetch || !win.crypto) return;
    win.document.querySelectorAll("form[data-lead]").forEach((form) => bind(win, tools, form));
  }

  function bind(win, tools, form) {
    const button = form.querySelector("button[type=submit]");
    const status = form.querySelector(".form__status");
    if (!button || !status) return;
    const label = button.textContent;
    let requestId = null;
    let busy = false;

    /* An edited request is a new request: never let a retry reuse the old ID,
       or the stored copy would keep the uncorrected details. */
    form.addEventListener("change", () => { requestId = null; });
    form.addEventListener("input", (event) => {
      requestId = null;
      const field = event.target.closest && event.target.closest("[data-field]");
      if (field) { field.classList.remove("is-invalid"); event.target.setAttribute("aria-invalid", "false"); }
    });

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (busy) return;
      const data = new win.FormData(form);
      const fields = {};
      FIELDS.forEach((key) => { fields[key] = data.get(key) || ""; });
      const result = tools.validateQuote(fields);
      Object.keys(result.invalid).forEach((name) => {
        const field = form.querySelector('[data-field="' + name + '"]');
        if (!field) return;
        field.classList.toggle("is-invalid", result.invalid[name]);
        field.querySelectorAll("input, textarea").forEach((el) => el.setAttribute("aria-invalid", String(result.invalid[name])));
      });
      status.className = "form__status";
      status.textContent = "";
      if (!result.ok) {
        const first = form.querySelector(".is-invalid input, .is-invalid textarea");
        if (first) first.focus();
        return;
      }
      busy = true;
      button.disabled = true;
      button.textContent = "Sending";
      requestId = requestId || newRequestId(win);
      const formName = form.getAttribute("data-lead");
      const outcome = await deliver(win, form.getAttribute("data-endpoint") || "/api/lead", data, requestId, formName);
      if (outcome.stored || outcome.mailed) {
        if (!outcome.stored) form.dispatchEvent(new win.CustomEvent("projet:quote-fallback", { bubbles: true }));
        win.location.assign(THANK_YOU);
        return;
      }
      busy = false;
      button.disabled = false;
      button.textContent = label;
      status.className = "form__status is-err";
      status.innerHTML = '<strong>We could not confirm that this sent.</strong> Call or text <a href="tel:+18165066243">(816) 506-6243</a>, or <a data-draft>send it as an email</a>. What you typed is still here.';
      status.querySelector("[data-draft]").setAttribute("href", tools.buildQuoteMailto(fields));
      form.dispatchEvent(new win.CustomEvent("projet:quote-fallback", { bubbles: true }));
      status.scrollIntoView({ block: "nearest" });
    });

    /* Coming back with the browser's Back button must not leave a dead button. */
    win.addEventListener("pageshow", (event) => {
      if (!event.persisted) return;
      busy = false; requestId = null; button.disabled = false; button.textContent = label; form.reset();
    });
  }

  return { deliver, init, newRequestId };
});
