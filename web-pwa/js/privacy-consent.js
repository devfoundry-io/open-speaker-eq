/**
 * Gestor de consentimiento opt-in estricto para Microsoft Clarity (Consent API v2).
 *
 * - Sin decisión previa: no se inyecta clarity.ms ni se emiten peticiones externas.
 * - "granted": carga el tag zv34btwjab una sola vez y envía consentv2 con
 *   { ad_Storage: 'denied', analytics_Storage: 'granted' }.
 * - "denied": guarda la preferencia; si Clarity ya estaba activo en la sesión,
 *   envía consentv2 con { ad_Storage: 'denied', analytics_Storage: 'denied' }
 *   y elimina las cookies _clck / _clsk de forma defensiva.
 */
(function () {
  'use strict';

  var CONSENT_KEY = 'openspeaker_clarity_consent';
  var CLARITY_PROJECT_ID = 'zv34btwjab';
  var CLARITY_SCRIPT_ID = 'openspeaker-clarity-script';
  var CLARITY_TAG_URL = 'https://www.clarity.ms/tag/' + CLARITY_PROJECT_ID;

  function readConsent() {
    try {
      var val = window.localStorage.getItem(CONSENT_KEY);
      if (val === 'granted' || val === 'denied') {
        return val;
      }
      return null;
    } catch (err) {
      return null;
    }
  }

  function writeConsent(value) {
    try {
      window.localStorage.setItem(CONSENT_KEY, value);
    } catch (err) {
      // Sin almacenamiento disponible (ej. navegación privada estricta)
    }
  }

  function ensureClarityQueue() {
    if (typeof window.clarity !== 'function') {
      window.clarity = function () {
        (window.clarity.q = window.clarity.q || []).push(arguments);
      };
    }
  }

  function sendConsentV2(analyticsState) {
    ensureClarityQueue();
    window.clarity('consentv2', {
      ad_Storage: 'denied',
      analytics_Storage: analyticsState
    });
  }

  function loadClarityOnce() {
    ensureClarityQueue();
    if (document.getElementById(CLARITY_SCRIPT_ID)) {
      return;
    }
    var script = document.createElement('script');
    script.id = CLARITY_SCRIPT_ID;
    script.type = 'text/javascript';
    script.async = true;
    script.src = CLARITY_TAG_URL;

    var firstScript = document.getElementsByTagName('script')[0];
    if (firstScript && firstScript.parentNode) {
      firstScript.parentNode.insertBefore(script, firstScript);
    } else if (document.head) {
      document.head.appendChild(script);
    }
  }

  function expireCookie(name) {
    var base = name + '=; Max-Age=0; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/; SameSite=Lax';
    document.cookie = base;
    var hostname = window.location.hostname;
    if (hostname && hostname.indexOf('.') !== -1) {
      document.cookie = base + '; domain=' + hostname;
      document.cookie = base + '; domain=.' + hostname;
      var parts = hostname.split('.');
      if (parts.length > 2) {
        var parentDomain = parts.slice(-2).join('.');
        document.cookie = base + '; domain=.' + parentDomain;
      }
    }
  }

  function clearClarityCookies() {
    expireCookie('_clck');
    expireCookie('_clsk');
  }

  function updateStatusLabel(statusEl, state) {
    if (!statusEl) {
      return;
    }
    if (state === 'granted') {
      statusEl.textContent = 'Estado actual: analítica opcional activada en este sitio web.';
      statusEl.hidden = false;
    } else if (state === 'denied') {
      statusEl.textContent = 'Estado actual: solo esencial (analítica desactivada).';
      statusEl.hidden = false;
    } else {
      statusEl.textContent = '';
      statusEl.hidden = true;
    }
  }

  function applyGranted() {
    loadClarityOnce();
    sendConsentV2('granted');
  }

  function applyDenied() {
    if (typeof window.clarity === 'function') {
      sendConsentV2('denied');
      clearClarityCookies();
    }
  }

  function initPrivacyConsent() {
    var banner = document.getElementById('privacyConsentBanner');
    var acceptBtn = document.getElementById('privacyAcceptBtn');
    var rejectBtn = document.getElementById('privacyRejectBtn');
    var openBtn = document.getElementById('openPrivacySettingsBtn');
    var statusEl = document.getElementById('privacyConsentStatus');

    var current = readConsent();

    if (current === 'granted') {
      applyGranted();
      if (banner) {
        banner.hidden = true;
      }
    } else if (current === 'denied') {
      if (banner) {
        banner.hidden = true;
      }
    } else if (banner) {
      updateStatusLabel(statusEl, null);
      banner.hidden = false;
    }

    if (acceptBtn) {
      acceptBtn.addEventListener('click', function () {
        writeConsent('granted');
        applyGranted();
        updateStatusLabel(statusEl, 'granted');
        if (banner) {
          banner.hidden = true;
        }
        if (openBtn && document.activeElement === acceptBtn) {
          openBtn.focus();
        }
      });
    }

    if (rejectBtn) {
      rejectBtn.addEventListener('click', function () {
        writeConsent('denied');
        applyDenied();
        updateStatusLabel(statusEl, 'denied');
        if (banner) {
          banner.hidden = true;
        }
        if (openBtn && document.activeElement === rejectBtn) {
          openBtn.focus();
        }
      });
    }

    if (openBtn && banner) {
      openBtn.addEventListener('click', function () {
        updateStatusLabel(statusEl, readConsent());
        banner.hidden = false;
        if (rejectBtn) {
          rejectBtn.focus();
        }
      });
    }

    if (banner) {
      banner.addEventListener('keydown', function (event) {
        if (event.key === 'Escape' && readConsent() !== null) {
          banner.hidden = true;
          if (openBtn) {
            openBtn.focus();
          }
        }
      });
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initPrivacyConsent);
  } else {
    initPrivacyConsent();
  }
})();
