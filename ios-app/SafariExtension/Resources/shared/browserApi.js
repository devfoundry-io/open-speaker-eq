/**
 * browserApi.js
 * Capa ligera de compatibilidad multi-navegador (Chromium, Firefox, Safari)
 * basada en Promesas sin dependencias externas.
 */
(function (globalScope) {
  'use strict';

  const ext = globalScope.browser || globalScope.chrome;
  const usesNativePromises = typeof globalScope.browser !== 'undefined' && globalScope.browser === ext;

  function callApi(targetObj, methodName, ...args) {
    if (!targetObj || typeof targetObj[methodName] !== 'function') {
      return Promise.reject(new Error(`API no disponible: ${methodName}`));
    }

    if (usesNativePromises) {
      return Promise.resolve(targetObj[methodName](...args));
    }

    return new Promise((resolve, reject) => {
      try {
        let callbackCalled = false;
        const cb = (result) => {
          callbackCalled = true;
          const err = ext && ext.runtime && ext.runtime.lastError;
          if (err) {
            reject(new Error(err.message || 'Error en API de extensión'));
          } else {
            resolve(result);
          }
        };

        const maybePromise = targetObj[methodName](...args, cb);
        if (maybePromise && typeof maybePromise.then === 'function' && !callbackCalled) {
          maybePromise.then(resolve, reject);
        }
      } catch (err) {
        reject(err);
      }
    });
  }

  function detectEngineMode() {
    if (ext && ext.tabCapture && typeof ext.tabCapture.getMediaStreamId === 'function' && ext.offscreen) {
      return 'chromium-tabcapture';
    }
    return 'universal-hook';
  }

  function getEngineLabel() {
    return detectEngineMode() === 'chromium-tabcapture'
      ? 'Chromium TabCapture'
      : 'Firefox/Universal Hook';
  }

  const api = {
    ext,
    detectEngineMode,
    getEngineLabel,

    storageGet(keys) {
      if (!ext || !ext.storage || !ext.storage.local) return Promise.resolve({});
      return callApi(ext.storage.local, 'get', keys);
    },

    storageSet(items) {
      if (!ext || !ext.storage || !ext.storage.local) return Promise.resolve();
      return callApi(ext.storage.local, 'set', items);
    },

    tabsQuery(queryInfo) {
      if (!ext || !ext.tabs) return Promise.resolve([]);
      return callApi(ext.tabs, 'query', queryInfo);
    },

    tabsGet(tabId) {
      if (!ext || !ext.tabs) return Promise.resolve(null);
      return callApi(ext.tabs, 'get', tabId);
    },

    tabsSendMessage(tabId, message) {
      if (!ext || !ext.tabs) return Promise.reject(new Error('tabs API no disponible'));
      return callApi(ext.tabs, 'sendMessage', tabId, message);
    },

    runtimeSendMessage(message) {
      if (!ext || !ext.runtime) return Promise.reject(new Error('runtime API no disponible'));
      return callApi(ext.runtime, 'sendMessage', message);
    },

    runtimeGetURL(relPath) {
      if (!ext || !ext.runtime || typeof ext.runtime.getURL !== 'function') {
        return relPath;
      }
      return ext.runtime.getURL(relPath);
    },

    actionSetBadgeText(details) {
      const actionApi = ext && (ext.action || ext.browserAction);
      if (!actionApi || typeof actionApi.setBadgeText !== 'function') {
        return Promise.resolve();
      }
      return callApi(actionApi, 'setBadgeText', details).catch(() => {});
    },

    actionSetBadgeBackgroundColor(details) {
      const actionApi = ext && (ext.action || ext.browserAction);
      if (!actionApi || typeof actionApi.setBadgeBackgroundColor !== 'function') {
        return Promise.resolve();
      }
      return callApi(actionApi, 'setBadgeBackgroundColor', details).catch(() => {});
    },

    actionSetBadgeTextColor(details) {
      const actionApi = ext && (ext.action || ext.browserAction);
      if (!actionApi || typeof actionApi.setBadgeTextColor !== 'function') {
        return Promise.resolve();
      }
      return callApi(actionApi, 'setBadgeTextColor', details).catch(() => {});
    },

    scriptingExecute(details) {
      if (!ext || !ext.scripting || typeof ext.scripting.executeScript !== 'function') {
        return Promise.reject(new Error('scripting API no disponible'));
      }
      return callApi(ext.scripting, 'executeScript', details);
    },

    tabCaptureGetMediaStreamId(options) {
      if (!ext || !ext.tabCapture || typeof ext.tabCapture.getMediaStreamId !== 'function') {
        return Promise.reject(new Error('tabCapture API no disponible'));
      }
      return callApi(ext.tabCapture, 'getMediaStreamId', options);
    },

    async ensureOffscreenDocument(urlPath) {
      if (!ext || !ext.offscreen) {
        throw new Error('offscreen API no disponible');
      }
      if (typeof ext.runtime.getContexts === 'function') {
        const contexts = await ext.runtime.getContexts({
          contextTypes: ['OFFSCREEN_DOCUMENT'],
          documentUrls: [api.runtimeGetURL(urlPath)]
        });
        if (contexts.length > 0) return;
      } else if (typeof ext.offscreen.hasDocument === 'function') {
        const exists = await ext.offscreen.hasDocument();
        if (exists) return;
      }

      await callApi(ext.offscreen, 'createDocument', {
        url: urlPath,
        reasons: ['USER_MEDIA', 'AUDIO_PLAYBACK'],
        justification: 'Procesamiento DSP en tiempo real del audio capturado de la pestaña activa.'
      });
    }
  };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
  globalScope.OpenSpeakerExtApi = api;
})(typeof globalThis !== 'undefined' ? globalThis : self);
