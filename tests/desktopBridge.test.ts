import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const WebEqCalc = require('../web-pwa/js/eqCalculator.js');
const ExtEqCalc = require('../browser-extension/shared/eqCalculator.js');
const DesktopBridge = require('../web-pwa/js/desktopBridge.js');

test('Browser extension eqCalculator matches web-pwa eqCalculator DSP output identically', () => {
  for (const spk of WebEqCalc.EMBEDDED_SPEAKERS) {
    for (const presetId of ['music', 'night-dialogue']) {
      const opts = {
        presetId,
        bassBoostPct: 60,
        vocalClarityPct: 40,
        safeLoudnessPct: 50
      };
      const webDsp = WebEqCalc.calculateDspProfile(spk, opts);
      const extDsp = ExtEqCalc.calculateDspProfile(spk, opts);

      assert.equal(extDsp.hpfHz, webDsp.hpfHz);
      assert.equal(extDsp.preGainDb, webDsp.preGainDb);
      assert.equal(extDsp.limiter.thresholdDb, webDsp.limiter.thresholdDb);
      assert.deepEqual(extDsp.finalGains, webDsp.finalGains);
      assert.deepEqual(extDsp.combinedGains, webDsp.combinedGains);
      assert.deepEqual(extDsp.effects, webDsp.effects);
    }
  }
});

test('Equalizer APO exporter generates exact Preamp, double HPQ (24 dB/oct), 10 PK bands, and clean Bypass', () => {
  const spk = WebEqCalc.EMBEDDED_SPEAKERS[0];
  const dsp = WebEqCalc.calculateDspProfile(spk, {
    presetId: 'flat_target',
    bassBoostPct: 50,
    vocalClarityPct: 50,
    placementMode: 'wall',
    notchFilters: [{ fc: 250, gainDb: -4.0, q: 6.0 }]
  });

  const activeTxt = DesktopBridge.generateEqualizerApoConfig(spk, dsp, {
    hpfEnabled: true,
    bypassed: false,
    bassDb: 0,
    trebleDb: 0
  });

  assert.match(activeTxt, new RegExp(`Preamp: ${dsp.preGainDb.toFixed(1)} dB`));
  const hpqMatches = activeTxt.match(/Filter: ON HPQ Fc 100 Hz Q 0\.707/g) || [];
  assert.equal(hpqMatches.length, 2, 'HPF 24 dB/oct must emit two HPQ Butterworth filters');
  const pkBandMatches = activeTxt.match(/Filter: ON PK Fc \d+ Hz Gain [-+]?\d+\.\d+ dB Q 1\.414/g) || [];
  assert.equal(pkBandMatches.length, 10, 'Must emit all 10 ISO peaking filters');
  assert.match(activeTxt, /Filter: ON PK Fc 135 Hz Gain 3\.0 dB Q 1\.050/);
  assert.match(activeTxt, /Filter: ON PK Fc 1750 Hz Gain 2\.5 dB Q 0\.850/);
  assert.match(activeTxt, /Filter: ON LSC Fc 180 Hz Gain -2\.5 dB/);
  assert.match(activeTxt, /Filter: ON PK Fc 250 Hz Gain -4\.0 dB Q 6\.00/);

  const bypassTxt = DesktopBridge.generateEqualizerApoConfig(spk, dsp, { bypassed: true });
  assert.match(bypassTxt, /^Preamp: 0 dB$/m);
  assert.equal(/Filter: ON/i.test(bypassTxt), false, 'Bypass mode must not emit active filters');
});

test('EasyEffects (Linux) and CamillaDSP (macOS/Linux) exporters generate valid structured configurations', () => {
  const spk = WebEqCalc.EMBEDDED_SPEAKERS[1];
  const dsp = WebEqCalc.calculateDspProfile(spk, {
    presetId: 'bass_safe',
    safeLoudnessPct: 60
  });

  const easy = DesktopBridge.generateEasyEffectsConfig(spk, dsp, {
    hpfEnabled: true,
    limiterEnabled: true,
    stereoWidthPct: 120,
    bypassed: false
  });
  assert.equal(easy.output['equalizer#0']['num-bands'], 10);
  assert.equal(easy.output['equalizer#0']['input-gain'], dsp.preGainDb);
  assert.equal(easy.output['filter#0'].mode, '24dB/oct Butterworth');
  assert.equal(easy.output['filter#0'].frequency, dsp.hpfHz);
  assert.equal(easy.output['limiter#0'].threshold, dsp.limiter.thresholdDb);
  assert.equal(Object.keys(easy.output['equalizer#0'].left).length, 10);

  const camilla = DesktopBridge.generateCamillaDspConfig(spk, dsp, {
    hpfEnabled: true,
    bypassed: false
  });
  assert.match(camilla, /^filters:/m);
  assert.match(camilla, /^pipeline:/m);
  assert.match(camilla, /hpf_stage1:/);
  assert.match(camilla, /hpf_stage2:/);
  assert.match(camilla, /eq_band_31:/);
  assert.match(camilla, /eq_band_16000:/);
});

test('Browser extension manifests, shared modules, Windows .bat, and packaging workflow exist and are valid', () => {
  const unpackedManifest = JSON.parse(
    fs.readFileSync(path.resolve(process.cwd(), 'browser-extension/manifest.json'), 'utf-8')
  );
  const chromiumManifest = JSON.parse(
    fs.readFileSync(path.resolve(process.cwd(), 'browser-extension/manifests/manifest.chromium.json'), 'utf-8')
  );
  const firefoxManifest = JSON.parse(
    fs.readFileSync(path.resolve(process.cwd(), 'browser-extension/manifests/manifest.firefox.json'), 'utf-8')
  );

  assert.deepEqual(unpackedManifest, chromiumManifest);
  assert.equal(chromiumManifest.manifest_version, 3);
  assert.equal(chromiumManifest.version, '2.0.0');
  assert.ok(chromiumManifest.permissions.includes('tabCapture'));
  assert.ok(chromiumManifest.permissions.includes('offscreen'));
  assert.equal(chromiumManifest.background.service_worker, 'background.js');

  assert.equal(firefoxManifest.manifest_version, 3);
  assert.equal(firefoxManifest.version, '2.0.0');
  assert.ok(firefoxManifest.permissions.includes('scripting'));
  assert.ok(firefoxManifest.host_permissions.includes('<all_urls>'));
  assert.equal(firefoxManifest.browser_specific_settings.gecko.id, 'openspeaker-eq@devfoundry.io');
  assert.equal(firefoxManifest.browser_specific_settings.gecko.strict_min_version, '142.0');
  assert.deepEqual(firefoxManifest.browser_specific_settings.gecko.data_collection_permissions, {
    required: ['none']
  });

  // Verify every file declared in manifest.json exists physically inside browser-extension/
  const extRoot = path.resolve(process.cwd(), 'browser-extension');
  assert.equal(fs.existsSync(path.join(extRoot, unpackedManifest.action.default_popup)), true);
  assert.equal(fs.existsSync(path.join(extRoot, unpackedManifest.background.service_worker)), true);
  for (const rel of Object.values(unpackedManifest.icons) as string[]) {
    assert.equal(fs.existsSync(path.join(extRoot, rel)), true, `Missing MV3 icon in browser-extension/: ${rel}`);
  }
  for (const rel of Object.values(unpackedManifest.action.default_icon) as string[]) {
    assert.equal(fs.existsSync(path.join(extRoot, rel)), true, `Missing MV3 action icon in browser-extension/: ${rel}`);
  }
  for (const entry of unpackedManifest.web_accessible_resources) {
    for (const rel of entry.resources) {
      assert.equal(fs.existsSync(path.join(extRoot, rel)), true, `Missing MV3 web_accessible_resource: ${rel}`);
    }
  }

  const rootSpeakers = JSON.parse(fs.readFileSync(path.resolve(process.cwd(), 'data/speakers.json'), 'utf-8'));
  const extSpeakers = JSON.parse(fs.readFileSync(path.join(extRoot, 'data/speakers.json'), 'utf-8'));
  const androidSpeakers = JSON.parse(fs.readFileSync(path.resolve(process.cwd(), 'android-app/app/src/main/assets/speakers.json'), 'utf-8'));
  assert.deepEqual(extSpeakers, rootSpeakers);
  assert.deepEqual(androidSpeakers, rootSpeakers);

  for (const htmlFile of ['popup/popup.html', 'offscreen.html']) {
    const html = fs.readFileSync(path.join(extRoot, htmlFile), 'utf-8');
    assert.equal(/\son[a-z]+\s*=/i.test(html), false, `MV3 CSP violation inline handler in ${htmlFile}`);
    assert.equal(/<script(?![^>]*\bsrc=)[^>]*>/i.test(html), false, `MV3 CSP violation inline script in ${htmlFile}`);
  }

  const requiredFiles = [
    'browser-extension/manifest.json',
    'browser-extension/data/speakers.json',
    'browser-extension/icons/favicon-32.png',
    'browser-extension/icons/icon-48.png',
    'browser-extension/icons/icon-128.png',
    'browser-extension/icons/icon-192.png',
    'browser-extension/shared/browserApi.js',
    'browser-extension/shared/eqCalculator.js',
    'browser-extension/shared/dspEngine.js',
    'browser-extension/background.js',
    'browser-extension/offscreen.html',
    'browser-extension/offscreen.js',
    'browser-extension/content/audioHook.js',
    'browser-extension/popup/popup.html',
    'browser-extension/popup/popup.css',
    'browser-extension/popup/popup.js',
    'browser-extension/INSTALACION.md',
    'desktop/windows/vincular-openspeaker-apo.bat',
    '.github/workflows/build-browser-extensions.yml'
  ];
  for (const rel of requiredFiles) {
    assert.equal(fs.existsSync(path.resolve(process.cwd(), rel)), true, `Missing required file: ${rel}`);
  }

  const batContent = fs.readFileSync(
    path.resolve(process.cwd(), 'desktop/windows/vincular-openspeaker-apo.bat'),
    'utf-8'
  );
  assert.match(batContent, /EqualizerAPO\\config/);
  assert.match(batContent, /config\.txt\.bak/);
  assert.match(batContent, /Include: openspeaker_eq\.txt/);

  const webHtml = fs.readFileSync(path.resolve(process.cwd(), 'web-pwa/index.html'), 'utf-8');
  const rootHtml = fs.readFileSync(path.resolve(process.cwd(), 'index.html'), 'utf-8');
  for (const html of [webHtml, rootHtml]) {
    assert.equal(/\b(apk|android|tel[eé]fono)\b/i.test(html), false, 'Web UI must not mention APK or phones');
    assert.equal(html.includes('id="connectLiveApoBtn"'), true);
    assert.equal(html.includes('id="exportApoBtn"'), true);
    assert.equal(html.includes('id="exportEasyEffectsBtn"'), true);
    assert.equal(html.includes('id="exportCamillaBtn"'), true);
  }
});
