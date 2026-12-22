/**
 * Utilidad accesible para copiar la URL del repositorio de OpenSpeaker EQ
 * desde la tarjeta de instalación de Android (FOSS / Obtainium).
 * 100 % local, sin dependencias externas ni telemetría.
 */
(function () {
  'use strict';

  var DEFAULT_REPO_URL = 'https://github.com/devfoundry-io/open-speaker-eq';
  var RESET_DELAY_MS = 2200;

  function fallbackCopyText(text) {
    var textarea = document.createElement('textarea');
    textarea.value = text;
    textarea.setAttribute('readonly', '');
    textarea.style.position = 'fixed';
    textarea.style.top = '-9999px';
    textarea.style.left = '-9999px';
    textarea.style.opacity = '0';
    document.body.appendChild(textarea);
    textarea.select();
    textarea.setSelectionRange(0, text.length);

    var ok = false;
    try {
      ok = document.execCommand('copy');
    } catch (err) {
      ok = false;
    }
    document.body.removeChild(textarea);
    return ok;
  }

  function copyToClipboard(text) {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
      return navigator.clipboard.writeText(text).then(
        function () {
          return true;
        },
        function () {
          return fallbackCopyText(text);
        }
      );
    }
    return Promise.resolve(fallbackCopyText(text));
  }

  function initAndroidFossCard() {
    var copyBtn = document.getElementById('copyObtainiumUrlBtn');
    var statusEl = document.getElementById('obtainiumCopyStatus');
    if (!copyBtn) {
      return;
    }

    var originalLabel = copyBtn.getAttribute('data-default-label') || copyBtn.textContent.trim();
    var resetTimer = null;

    function showFeedback(message, isSuccess) {
      if (resetTimer !== null) {
        window.clearTimeout(resetTimer);
      }

      if (statusEl) {
        statusEl.textContent = message;
        statusEl.classList.toggle('is-success', isSuccess);
      }

      copyBtn.classList.toggle('is-copied', isSuccess);
      if (isSuccess) {
        copyBtn.textContent = '¡URL copiada!';
      } else {
        copyBtn.textContent = originalLabel;
      }

      resetTimer = window.setTimeout(function () {
        copyBtn.textContent = originalLabel;
        copyBtn.classList.remove('is-copied');
        if (statusEl) {
          statusEl.textContent = '';
          statusEl.classList.remove('is-success');
        }
        resetTimer = null;
      }, RESET_DELAY_MS);
    }

    copyBtn.addEventListener('click', function () {
      var repoUrl = copyBtn.getAttribute('data-copy-url') || DEFAULT_REPO_URL;
      copyToClipboard(repoUrl).then(function (ok) {
        if (ok) {
          showFeedback('¡URL copiada! Pégala en Obtainium para seguir las Releases.', true);
        } else {
          showFeedback('No se pudo copiar automáticamente: ' + repoUrl, false);
        }
      });
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initAndroidFossCard);
  } else {
    initAndroidFossCard();
  }
})();
