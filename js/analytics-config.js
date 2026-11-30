/* ---------------------------------------------------------------------------
   THE ONLY FILE THAT NEEDS EDITING TO TURN MEASUREMENT ON.

   Put the Google Analytics 4 measurement ID below, in the form G-XXXXXXXXXX,
   and tracking starts on the next deploy. Leave it empty and nothing loads:
   no Google script is fetched, no cookie is set, no request is made.

   Once it is set, the site reports:
     call_click   every tap on the phone number, and which part of the page
     text_click   every tap on the text link
     quote_start  someone began filling in the quote form
     service_click / service_page_view   which services get attention

   That is the number that answers "are we getting more phone calls".
   --------------------------------------------------------------------------- */
(function (w) {
  'use strict';
  var MEASUREMENT_ID = '';          // <-- put G-XXXXXXXXXX here

  if (!/^G-[A-Z0-9]{4,15}$/.test(MEASUREMENT_ID)) return;

  w.PROJET_ANALYTICS = {
    enabled: true,
    consent: 'granted',
    measurementId: MEASUREMENT_ID,
    allowedOrigin: w.location.origin,
    basePath: '/'
  };

  w.dataLayer = w.dataLayer || [];
  w.gtag = function () { w.dataLayer.push(arguments); };
  w.gtag('js', new Date());
  w.gtag('config', MEASUREMENT_ID, { anonymize_ip: true });

  var s = document.createElement('script');
  s.async = true;
  s.src = 'https://www.googletagmanager.com/gtag/js?id=' + encodeURIComponent(MEASUREMENT_ID);
  document.head.appendChild(s);
})(window);
