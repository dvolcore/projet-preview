/* Intent-only analytics. No third-party provider is loaded or enabled by this file.
   On the live domain it also counts button taps and form actions with a
   first-party, cookieless beacon to /api/event: event name, page and page area
   only. No identifiers, no form contents. */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root && root.document) { root.ProJetAnalytics = api; api.init(root); }
})(typeof window !== 'undefined' ? window : null, function () {
  'use strict';
  const events = new Set(['call_click', 'text_click', 'quote_start', 'quote_email_draft_prepared', 'quote_fallback', 'email_click', 'review_click', 'service_click', 'service_page_view', 'service_area_click']);
  const services = new Set(['hydro-jetting', 'camera-inspection', 'drain-clearing', 'emergency-drain-service', 'commercial']);
  const surfaces = new Set(['header', 'hero', 'footer', 'sticky_contact', 'quote_form', 'content']);
  const routes = new Set(['/', '/about/', '/accessibility/', '/camera-inspection/', '/commercial/', '/contact/', '/drain-cleaning-belton/', '/drain-cleaning-blue-springs/', '/drain-cleaning-buckner/', '/drain-cleaning-excelsior-springs/', '/drain-cleaning-gladstone/', '/drain-cleaning-grain-valley/', '/drain-cleaning-grandview/', '/drain-cleaning-harrisonville/', '/drain-cleaning-independence/', '/drain-cleaning-kansas-city-ks/', '/drain-cleaning-kansas-city-mo/', '/drain-cleaning-kearney/', '/drain-cleaning-lees-summit/', '/drain-cleaning-lenexa/', '/drain-cleaning-liberty/', '/drain-cleaning-north-kansas-city/', '/drain-cleaning-oak-grove/', '/drain-cleaning-olathe/', '/drain-cleaning-overland-park/', '/drain-cleaning-parkville/', '/drain-cleaning-peculiar/', '/drain-cleaning-pleasant-hill/', '/drain-cleaning-raymore/', '/drain-cleaning-raytown/', '/drain-cleaning-shawnee/', '/drain-cleaning-smithville/', '/drain-cleaning/', '/drain-clearing/', '/drain-guide/', '/drain-guide/basement-floor-drain-backing-up/', '/drain-guide/brown-friday-drain-calls/', '/drain-guide/cast-iron-pipe-failure/', '/drain-guide/clay-tile-sewer-pipe/', '/drain-guide/clogged-kitchen-sink-grease/', '/drain-guide/collapsed-sewer-line-signs/', '/drain-guide/cooking-grease-down-the-drain/', '/drain-guide/drain-backing-up-during-holiday-dinner/', '/drain-guide/garbage-disposal-what-not-to-put-in/', '/drain-guide/holiday-guests-drain-overload/', '/drain-guide/holiday-winter-emergency-drain-service/', '/drain-guide/how-often-to-clean-a-drain/', '/drain-guide/hydro-jetting-vs-snaking/', '/drain-guide/main-line-clog-vs-single-drain/', '/drain-guide/property-manager-drain-maintenance/', '/drain-guide/restaurant-grease-line-maintenance/', '/drain-guide/sewer-camera-inspection-explained/', '/drain-guide/sewer-inspection-before-listing-a-house/', '/drain-guide/sewer-scope-before-buying-a-house/', '/drain-guide/sewer-smell-in-house/', '/drain-guide/slow-drain-causes/', '/drain-guide/tree-roots-in-sewer-line/', '/drain-guide/who-pays-for-sewer-repair-in-a-home-sale/', '/emergency-drain-service/', '/equipment/', '/faq/', '/hero-lab/', '/hydro-jetting/', '/preview-c/', '/pricing/', '/privacy/', '/real-estate/', '/request-quote/', '/request-quote/thank-you/', '/review/', '/review/card/', '/reviews/', '/sewer-line-cleaning/', '/sewer-repair/']);
  const bound = new WeakSet();

  function sanitizeEvent(name, detail) {
    if (!events.has(name)) return null;
    const safe = {};
    if (detail && surfaces.has(detail.surface)) safe.surface = detail.surface;
    if (detail && services.has(detail.service)) safe.service = detail.service;
    return safe;
  }

  function createTracker(win) {
    return function track(name, detail) {
      const params = sanitizeEvent(name, detail);
      const config = win.PROJET_ANALYTICS || {};
      if (!params || config.enabled !== true || config.consent !== 'granted' || typeof win.gtag !== 'function') return false;
      if (!/^G-[A-Z0-9]{4,15}$/.test(config.measurementId || '')) return false;
      if (!/^https:\/\/[a-z0-9.-]+(?::\d+)?$/i.test(config.allowedOrigin || '') || config.allowedOrigin !== win.location.origin) return false;
      const base = /^\/(?:[a-z0-9_-]+\/)*$/i.test(config.basePath || '') ? config.basePath : '/';
      let path = String(win.location.pathname || '/').replace(/index\.html$/, '');
      if (base !== '/' && path.startsWith(base)) path = '/' + path.slice(base.length);
      if (!routes.has(path)) path = '/';
      try {
        win.gtag('event', name, { ...params, send_to: config.measurementId, page_location: config.allowedOrigin + base + path.slice(1), page_referrer: '' });
        return true;
      } catch (_) { return false; }
    };
  }

  const counted = new Set(['call_click', 'text_click', 'email_click', 'review_click', 'quote_start', 'quote_fallback']);
  const liveHosts = new Set(['projetkc.com', 'www.projetkc.com']);

  function createCounter(win) {
    return function count(name, detail) {
      if (!counted.has(name) || !liveHosts.has(win.location.hostname)) return false;
      const nav = win.navigator || {};
      if (nav.globalPrivacyControl === true || nav.doNotTrack === '1' || typeof nav.sendBeacon !== 'function') return false;
      let path = String(win.location.pathname || '/').replace(/index\.html$/, '');
      if (!routes.has(path)) path = '/';
      const safe = sanitizeEvent(name, detail);
      try { return nav.sendBeacon('/api/event', JSON.stringify({ e: name, p: path, s: safe.surface || 'content' })); }
      catch (_) { return false; }
    };
  }

  function init(win) {
    const doc = win.document;
    if (!doc || bound.has(doc)) return;
    bound.add(doc);
    const provider = createTracker(win);
    const count = createCounter(win);
    const track = (name, detail) => { count(name, detail); provider(name, detail); };
    const started = new WeakSet();
    const surface = element => {
      if (element.closest('.site-header')) return 'header';
      if (element.closest('.callbar')) return 'sticky_contact';
      if (element.closest('.site-footer')) return 'footer';
      if (element.closest('form[data-quote],form[data-lead]')) return 'quote_form';
      if (element.closest('.hero,.page-hero')) return 'hero';
      return 'content';
    };
    doc.addEventListener('click', event => {
      const link = event.target.closest?.('a[href]');
      if (!link) return;
      const href = link.getAttribute('href') || '';
      const detail = { surface: surface(link) };
      if (/^tel:/i.test(href)) track('call_click', detail);
      else if (/^sms:/i.test(href)) track('text_click', detail);
      else if (/^mailto:/i.test(href)) track('email_click', detail);
      else if (/^https:\/\/search\.google\.com\/local\/writereview/i.test(href)) track('review_click', detail);
      else {
        let url;
        try { url = new URL(href, win.location.href); } catch (_) { return; }
        if (url.origin !== win.location.origin) return;
        const service = url.pathname.replace(/\/$/, '').split('/').pop();
        if (services.has(service)) track('service_click', { ...detail, service });
        else if (['#service-area', '#area-title'].includes(url.hash)) track('service_area_click', detail);
      }
    });
    doc.addEventListener('focusin', event => {
      const form = event.target.closest?.('form[data-quote],form[data-lead]');
      if (!form || started.has(form)) return;
      started.add(form);
      track('quote_start', { surface: 'quote_form' });
    });
    doc.addEventListener('projet:quote-fallback', () => track('quote_fallback', { surface: 'quote_form' }));
    doc.addEventListener('projet:quote-email-draft-prepared', () => track('quote_email_draft_prepared', { surface: 'quote_form' }));
    const service = doc.querySelector('[data-ga-service]')?.getAttribute('data-ga-service');
    if (services.has(service)) track('service_page_view', { service, surface: 'content' });
  }
  return { sanitizeEvent, createTracker, createCounter, routes, init };
});
