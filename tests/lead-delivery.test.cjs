const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const delivery = require("../js/lead-delivery.js");
const quote = require("../js/quote-preview.js");
const analytics = require("../js/analytics-events.js");

const root = path.join(__dirname, "..");
const REQUEST_ID = "abcdefgh-1234-5678-abcd";

function fakeWindow(answers) {
  const calls = [];
  return {
    calls, ProJetQuote: quote, AbortController, FormData, setTimeout: (fn) => setTimeout(fn, 5), clearTimeout,
    fetch: async (url, options) => {
      calls.push({ url, options });
      const answer = url.startsWith("https://formsubmit.co/") ? answers.mail : answers.store;
      if (answer === "down") throw new Error("offline");
      return { ok: true, json: async () => answer };
    }
  };
}
const form = () => { const d = new FormData(); d.set("name", "A B"); d.set("phone", "8165550100"); d.set("message", "Kitchen line backing up."); d.set("_next", "https://projetkc.com/x"); return d; };
const receipt = { schema_version: 1, request_id: REQUEST_ID, state: "received", accepted_at: "2026-12-05T20:12:29.713Z" };

test("a stored lead and an emailed copy are both attempted", async () => {
  const win = fakeWindow({ store: receipt, mail: { success: "true" } });
  assert.deepEqual(await delivery.deliver(win, "/api/lead", form(), REQUEST_ID, "quote"), { stored: true, mailed: true });
  assert.equal(win.calls.length, 2);
  const mail = win.calls.find((c) => c.url.startsWith("https://formsubmit.co/"));
  const sent = JSON.parse(mail.options.body);
  assert.equal(sent.phone, "8165550100");
  assert.equal("_next" in sent, false);
  assert.equal(sent._template, "table");
});

test("either path alone delivers; neither is reported honestly", async () => {
  assert.deepEqual(await delivery.deliver(fakeWindow({ store: "down", mail: { success: "true" } }), "/api/lead", form(), REQUEST_ID, "quote"), { stored: false, mailed: true });
  assert.deepEqual(await delivery.deliver(fakeWindow({ store: receipt, mail: "down" }), "/api/lead", form(), REQUEST_ID, "quote"), { stored: true, mailed: false });
  assert.deepEqual(await delivery.deliver(fakeWindow({ store: { ok: true }, mail: { success: "false", message: "needs Activation" } }), "/api/lead", form(), REQUEST_ID, "quote"), { stored: false, mailed: false });
});

test("both public forms are wired and still post by email without JavaScript", () => {
  for (const [file, name] of [["request-quote/index.html", "quote"], ["contact/index.html", "contact"]]) {
    const html = fs.readFileSync(path.join(root, file), "utf8");
    assert.match(html, new RegExp(`action="https://formsubmit\\.co/projetllckc@gmail\\.com" method="post" data-lead="${name}" data-endpoint="/api/lead"`));
    assert.equal(html.includes("formsubmit.co/ajax"), false, "one email sender per form: " + file);
    assert.ok(html.indexOf("js/quote-preview.js") > 0 && html.indexOf("js/quote-preview.js") < html.indexOf("js/lead-delivery.js"), file);
  }
});

test("the live-site counter sends only event, page and area", () => {
  const sent = [];
  const win = { location: { hostname: "projetkc.com", pathname: "/hydro-jetting/", search: "?name=secret" }, navigator: { sendBeacon: (url, body) => { sent.push([url, body]); return true; } } };
  const count = analytics.createCounter(win);
  assert.equal(count("call_click", { surface: "header", phone: "x" }), true);
  assert.deepEqual(sent, [["/api/event", '{"e":"call_click","p":"/hydro-jetting/","s":"header"}']]);
  assert.equal(count("service_page_view", {}), false);
  win.navigator.doNotTrack = "1";
  assert.equal(count("call_click", {}), false);
  win.navigator.doNotTrack = undefined;
  win.location.hostname = "localhost";
  assert.equal(count("call_click", {}), false);
});

test("every sitemap page is counted under its own path", () => {
  const sitemap = fs.readFileSync(path.join(root, "sitemap.xml"), "utf8");
  const paths = [...sitemap.matchAll(/<loc>https:\/\/projetkc\.com(\/[^<]*)<\/loc>/g)].map((m) => m[1]);
  assert.ok(paths.length > 50);
  assert.deepEqual(paths.filter((p) => !analytics.routes.has(p)), []);
});
