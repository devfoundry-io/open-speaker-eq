import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const EqCalc = require('../web-pwa/js/eqCalculator.js');
const AutoEqParser = require('../web-pwa/js/autoEqParser.js');

const speakersDb = JSON.parse(
  fs.readFileSync(path.resolve(process.cwd(), 'data/speakers.json'), 'utf-8')
);

test('data/speakers.json contains the 6 base generic profiles plus Echo Show 5 (2021) and HM 805 with valid v2 metadata', () => {
  assert.equal(speakersDb.speakers.length, 8);
  const ids = speakersDb.speakers.map((s: { id: string }) => s.id);
  assert.deepEqual(ids, [
    'cat-compact-passive-radiator',
    'cat-tower-subwoofer',
    'cat-party-trolley',
    'amazon-echo-show-5-2021',
    'generic-hm-805',
    'compact-tv-soundbar',
    'desktop-2-0-monitors',
    'cylindrical-portable-360'
  ]);

  const validPlacements = new Set(['free', 'wall', 'corner', 'outdoor']);
  for (const spk of speakersDb.speakers) {
    assert.equal(spk.confidence_level, 'estimado');
    const allLabels = [spk.model_name, spk.brand, ...(spk.model_aliases || [])].join(' ');
    assert.equal(/\bjbl\b/i.test(allLabels), false, `Forbidden brand detected in ${spk.id}`);
    if (spk.recommendedPlacement !== undefined) {
      assert.equal(validPlacements.has(spk.recommendedPlacement), true, `Invalid placement in ${spk.id}`);
    }
    if (spk.monoRecommended !== undefined) {
      assert.equal(typeof spk.monoRecommended, 'boolean', `Invalid monoRecommended in ${spk.id}`);
    }
    if (spk.notchHintsHz !== undefined) {
      assert.equal(Array.isArray(spk.notchHintsHz), true, `Invalid notchHintsHz in ${spk.id}`);
    }
  }
});

test('Echo Show 5 (2021) and HM 805 profiles compute exact HPF, safe pre-gain, safeBassHz, and clamped base curves', () => {
  const echoShow = speakersDb.speakers.find((s: { id: string }) => s.id === 'amazon-echo-show-5-2021');
  const hm805 = speakersDb.speakers.find((s: { id: string }) => s.id === 'generic-hm-805');
  assert.ok(echoShow && hm805);

  const echoDsp = EqCalc.calculateDspProfile(echoShow, { presetId: 'flat_target', bassBoostPct: 100 });
  assert.equal(echoDsp.hpfHz, 100);
  assert.equal(echoDsp.effects.safeBassHz, 135);
  assert.deepEqual(echoDsp.finalGains, [-5, -3.5, 1.5, -2.5, -1, -0.5, 0, 1, 2, 2.5]);
  for (const g of echoDsp.baseGains) {
    assert.ok(g >= -5.0 && g <= 4.5, `Echo Show base gain out of bounds: ${g}`);
  }
  assert.equal(EqCalc.calculateDspProfile(echoShow, { presetId: 'flat_target' }).preGainDb, -3.5);
  assert.ok(echoDsp.preGainDb <= -7.0);

  const hmDsp = EqCalc.calculateDspProfile(hm805, { presetId: 'flat_target', bassBoostPct: 100 });
  assert.equal(hmDsp.hpfHz, 90);
  assert.equal(hmDsp.effects.safeBassHz, 122);
  assert.deepEqual(hmDsp.finalGains, [-3, -1.5, 1.5, -2, 0, 0, -1.5, -1, 1.5, 2]);
  for (const g of hmDsp.baseGains) {
    assert.ok(g >= -5.0 && g <= 4.5, `HM 805 base gain out of bounds: ${g}`);
  }
  assert.equal(EqCalc.calculateDspProfile(hm805, { presetId: 'flat_target' }).preGainDb, -3.0);
  assert.ok(hmDsp.preGainDb <= -7.0);
});

test('DSP formula computes exact HPF, bands, pre-gain, and limiter for compact passive radiator', () => {
  const compact = EqCalc.EMBEDDED_SPEAKERS[0];
  const dsp = EqCalc.calculateDspProfile(compact, { presetId: 'flat_target' });

  // fMin = 100, kEnclosure = 1.00 => hpfHz = 100
  assert.equal(dsp.hpfHz, 100);
  // pRms = 6 <= 10 => limiter threshold = -3.0 dBFS, punch capped at +2.0
  assert.equal(dsp.limiter.thresholdDb, -3.0);
  assert.equal(dsp.limiter.ratio, 20);

  // 31 Hz: -6*log2(100/31) = -10.14 -> -10.0
  // 62 Hz: -6*log2(100/62) = -4.14 -> -4.0
  // 125 Hz: punch = min(1.5 + 0.08*6 = 1.98, 2.0) = +2.0
  // 250 Hz: -2.0 (enclosure)
  // 500 Hz: -1.0 (enclosure)
  // 1000 Hz: 0
  // 2000 Hz: -1.5 (full_range)
  // 4000 Hz: -2.0 (full_range)
  // 8000 Hz: +2.0 (fMax 14000 <= 15000)
  // 16000 Hz: 0.0 (fMax < 16000)
  assert.deepEqual(dsp.finalGains, [-10, -4, 2, -2, -1, 0, -1.5, -2, 2, 0]);
  // max gain = 2.0 => preGainDb = -(2.0 + 1.0) = -3.0
  assert.equal(dsp.preGainDb, -3.0);
  assert.ok(Math.abs(dsp.preGainLinear - Math.pow(10, -3 / 20)) < 1e-6);
});

test('DSP formula computes exact HPF and limiter for tower subwoofer and party trolley', () => {
  const tower = EqCalc.EMBEDDED_SPEAKERS[1]; // fMin=65, fMax=16000, pRms=20, 2_way, bass_reflex_plastic
  const dspTower = EqCalc.calculateDspProfile(tower, { presetId: 'flat_target' });
  assert.equal(dspTower.hpfHz, Math.round(65 * 0.95)); // 62 Hz
  assert.equal(dspTower.limiter.thresholdDb, -2.0); // 10 < 20 <= 40
  // 125 Hz is >= 65 and closest to 1.25 * 65 = 81.25 (|62 - 81.25| ignored since 62 < 65, |125 - 81.25|=43.75)
  // punch = min(1.5 + 0.08*20 = 3.1, 3.0) = +3.0 at 125 Hz
  assert.deepEqual(dspTower.finalGains, [-6.5, -0.5, 3, -2, -1, 0, -1, -2.5, 1, 1]);
  assert.equal(dspTower.preGainDb, -4.0);

  const trolley = EqCalc.EMBEDDED_SPEAKERS[2]; // fMin=55, fMax=16500, pRms=35, 2_way, bass_reflex_plastic_large
  const dspTrolley = EqCalc.calculateDspProfile(trolley, { presetId: 'flat_target' });
  assert.equal(dspTrolley.hpfHz, Math.round(55 * 0.90)); // 50 Hz
  assert.equal(dspTrolley.limiter.thresholdDb, -2.0);
  // 62 Hz is >= 55 and closest to 1.25 * 55 = 68.75 -> punch +3.0 at 62 Hz
  assert.deepEqual(dspTrolley.finalGains, [-5, 3, 0, -1.5, 0, 0, -1, -2.5, 1, 1]);
  assert.equal(dspTrolley.preGainDb, -4.0);
});

test('Use presets add offsets and recalculate safe pre-gain', () => {
  const compact = EqCalc.EMBEDDED_SPEAKERS[0];
  const dspBassSafe = EqCalc.calculateDspProfile(compact, { presetId: 'bass_safe' });
  // Base 125 Hz (+2.0) + bass_safe 125 Hz (+3.0) = +5.0 dB => preGainDb = -6.0 dB
  assert.equal(dspBassSafe.finalGains[2], 5.0);
  assert.equal(dspBassSafe.preGainDb, -6.0);
});

test('searchSpeakers matches model aliases like Kimiso, GTS, Charge 3, trolley, Alexa, and 805', () => {
  assert.equal(EqCalc.searchSpeakers(speakersDb.speakers, 'Kimiso').length, 1);
  assert.equal(EqCalc.searchSpeakers(speakersDb.speakers, 'Kimiso')[0].id, 'cat-tower-subwoofer');
  assert.equal(EqCalc.searchSpeakers(speakersDb.speakers, 'Charge 3').length, 1);
  assert.equal(EqCalc.searchSpeakers(speakersDb.speakers, 'Hopestar').length, 1);
  assert.equal(EqCalc.searchSpeakers(speakersDb.speakers, 'Alexa').some((s: { id: string }) => s.id === 'amazon-echo-show-5-2021'), true);
  assert.equal(EqCalc.searchSpeakers(speakersDb.speakers, '805').some((s: { id: string }) => s.id === 'generic-hm-805'), true);
});

test('validateManualSpeakerInput rejects invalid physical ranges', () => {
  const bad = EqCalc.validateManualSpeakerInput({
    model_name: 'AB',
    brand: 'X',
    freq_min_hz: 15,
    freq_max_hz: 5000,
    power_rms_watts: 3000,
    impedance_ohms: 4
  });
  assert.equal(bad.valid, false);
  assert.ok(bad.errors.length >= 4);
});

test('Safe Bass Boost centers dynamically near 1.35 * fMin within [80, 160] Hz and recalculates negative pre-gain', () => {
  const compact = EqCalc.EMBEDDED_SPEAKERS[0]; // fMin = 100 -> 135 Hz
  const baseline = EqCalc.calculateDspProfile(compact, { presetId: 'flat_target' });
  const boosted = EqCalc.calculateDspProfile(compact, {
    presetId: 'flat_target',
    bassBoostPct: 100
  });

  assert.equal(boosted.effects.safeBassHz, 135);
  assert.equal(boosted.effects.safeBassGainDb, 6.0);
  // Sub-bass bands 31 Hz & 62 Hz must NEVER be boosted on small speakers
  assert.equal(boosted.combinedGains[0], baseline.finalGains[0]);
  assert.equal(boosted.combinedGains[1], baseline.finalGains[1]);
  // 125 Hz receives Safe Bass Boost while Pre-Gain lowers safely to prevent clipping
  assert.ok(boosted.combinedGains[2] > baseline.finalGains[2]);
  assert.ok(boosted.preGainDb <= -7.0, `Expected preGainDb <= -7.0, got ${boosted.preGainDb}`);

  // Large trolley (fMin = 55 -> 1.35*55 = 74.25 -> clamped to 80 Hz)
  const trolley = EqCalc.EMBEDDED_SPEAKERS[2];
  const trolleyBoosted = EqCalc.calculateDspProfile(trolley, { bassBoostPct: 50 });
  assert.equal(trolleyBoosted.effects.safeBassHz, 80);
  assert.equal(trolleyBoosted.effects.safeBassGainDb, 3.0);
});

test('Vocal Clarity boosts 1-3 kHz up to +4.5 dB, cleans 250 Hz (-1.5 dB), and caps Safe Loudness at +5.0 dB', () => {
  const compact = EqCalc.EMBEDDED_SPEAKERS[0];
  const fx = EqCalc.calculateDspProfile(compact, {
    presetId: 'flat_target',
    vocalClarityPct: 100,
    safeLoudnessPct: 100
  });

  assert.equal(fx.effects.vocalClarityBoostDb, 4.5);
  assert.equal(fx.effects.vocalClarityCutDb, -1.5);
  assert.equal(fx.effects.safeLoudnessGainDb, 5.0);
  // 250 Hz (index 3) cleaned further negative; 1 kHz / 2 kHz (indices 5,6) lifted cleanly
  assert.ok(fx.combinedGains[3] < fx.finalGains[3]);
  assert.ok(fx.combinedGains[5] > fx.finalGains[5]);
  assert.ok(fx.combinedGains[6] > fx.finalGains[6]);
  assert.ok(fx.preGainDb < -3.0);
});

test('Repository contains zero phone-model notices (redmi/xiaomi/hyperos) across Web, Android, and docs', () => {
  const forbidden = /\b(redmi|xiaomi|hyperos)\b/i;
  const targets = [
    'README.md',
    'index.html',
    'web-pwa/index.html',
    'web-pwa/css/styles.css',
    'web-pwa/js/app.js',
    'web-pwa/js/audioEngine.js',
    'web-pwa/js/eqCalculator.js',
    'android-app/app/src/main/AndroidManifest.xml',
    'android-app/app/src/main/res/layout/activity_main.xml',
    'android-app/app/src/main/java/com/openspeakereq/ui/MainActivity.kt',
    'android-app/app/src/main/java/com/openspeakereq/service/AudioGlobalService.kt',
    'android-app/app/src/main/java/com/openspeakereq/service/SessionManager.kt'
  ];

  for (const rel of targets) {
    const content = fs.readFileSync(path.resolve(process.cwd(), rel), 'utf-8');
    assert.equal(forbidden.test(content), false, `Forbidden device reference found in ${rel}`);
  }
});

test('PWA manifest and icons directory have valid PNG/ICO assets and no stale SVG icons', () => {
  const manifestPath = path.resolve(process.cwd(), 'web-pwa/manifest.json');
  const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf-8'));

  assert.equal(manifest.start_url, './');
  assert.equal(manifest.scope, './');
  assert.equal(manifest.id, './');
  assert.equal(manifest.orientation, 'any');
  assert.ok(Array.isArray(manifest.icons) && manifest.icons.length >= 3);

  const any192 = manifest.icons.find((i: { sizes: string; purpose: string }) => i.sizes === '192x192' && i.purpose === 'any');
  const any512 = manifest.icons.find((i: { sizes: string; purpose: string }) => i.sizes === '512x512' && i.purpose === 'any');
  const mask512 = manifest.icons.find((i: { sizes: string; purpose: string }) => i.sizes === '512x512' && i.purpose === 'maskable');
  assert.ok(any192 && any512 && mask512, 'Manifest must define separate any (192/512) and maskable (512) icons');

  for (const icon of manifest.icons) {
    assert.equal(icon.src.endsWith('.svg'), false, `Unexpected SVG icon in manifest: ${icon.src}`);
    const resolvedIcon = path.resolve(process.cwd(), 'web-pwa', icon.src.replace(/^\.\//, ''));
    assert.equal(fs.existsSync(resolvedIcon), true, `Missing manifest icon file: ${resolvedIcon}`);
  }

  const iconsDirFiles = fs.readdirSync(path.resolve(process.cwd(), 'web-pwa/icons'));
  assert.equal(iconsDirFiles.some((f) => f.endsWith('.svg')), false, 'Stale SVG icon files must not exist in web-pwa/icons');
  assert.ok(iconsDirFiles.includes('favicon.ico'));
  assert.ok(iconsDirFiles.includes('favicon-32.png'));
  assert.ok(iconsDirFiles.includes('apple-touch-icon.png'));
});

test('Service Worker precaches manifest, psychoBassWorklet, autoEqParser, desktopBridge, and speakers catalog and supports SKIP_WAITING', () => {
  const swContent = fs.readFileSync(path.resolve(process.cwd(), 'web-pwa/sw.js'), 'utf-8');
  assert.match(swContent, /openspeaker-eq-v\d+(?:\.\d+\.\d+)?/);
  assert.match(swContent, /\.\/js\/psychoBassWorklet\.js/);
  assert.match(swContent, /\.\/js\/autoEqParser\.js/);
  assert.match(swContent, /\.\/js\/desktopBridge\.js/);
  assert.match(swContent, /\.\/manifest\.json/);
  assert.match(swContent, /\.\/data\/speakers\.json/);
  assert.match(swContent, /SKIP_WAITING/);
});

test('Psychoacoustic bass computes safe negative Pre-Gain headroom without mutating dsp.effects', () => {
  const compact = EqCalc.EMBEDDED_SPEAKERS[0];
  const base = EqCalc.calculateDspProfile(compact, { presetId: 'flat_target', psychoBassPct: 0 });
  const boosted = EqCalc.calculateDspProfile(compact, { presetId: 'flat_target', psychoBassPct: 100 });

  assert.equal(base.psychoBass.pct, 0);
  assert.equal(base.psychoBass.headroomDb, 0);
  assert.equal(boosted.psychoBass.pct, 100);
  assert.equal(boosted.psychoBass.headroomDb, 3.0);
  assert.ok(boosted.psychoBass.lowHz >= 50 && boosted.psychoBass.lowHz <= 68);
  assert.ok(boosted.psychoBass.highHz >= 110 && boosted.psychoBass.highHz <= 130);
  assert.ok(boosted.preGainDb < base.preGainDb, 'Psychoacoustic bass must reduce Pre-Gain safely');
});

test('AutoEQ / REW parser parses PK/LS/HS filters, skips OFF filters, handles comma decimals, and projects 10 ISO bands within [-12, 12]', () => {
  const sampleTxt = [
    'Preamp: -5,4 dB',
    '# Comentario de prueba',
    'Filter 1: ON PK Fc 125 Hz Gain 4.5 dB Q 1.41',
    'Filter 2: ON PK Fc 250 Hz Gain -3.5 dB Q 1.80',
    'Filter 3: OFF PK Fc 1000 Hz Gain 9.0 dB Q 1.00',
    'Filter 4: ON HSC Fc 8000 Hz Gain 3.0 dB Q 0.70'
  ].join('\n');

  const res = AutoEqParser.parseAutoEqAndProject(sampleTxt, EqCalc.ISO_BANDS_HZ);
  assert.equal(res.valid, true);
  assert.equal(res.filterCount, 3);
  assert.equal(res.skippedDisabled, 1);
  assert.ok(Math.abs((res.preampDb ?? 0) - (-5.4)) < 1e-6);
  assert.equal(res.bands10.length, 10);
  assert.ok(res.bands10[2] >= 3.5, `Expected 125 Hz boost, got ${res.bands10[2]}`);
  assert.ok(res.bands10[3] <= -2.5, `Expected 250 Hz cut, got ${res.bands10[3]}`);
  assert.ok(res.bands10[8] >= 1.5, `Expected 8 kHz boost, got ${res.bands10[8]}`);
  for (const g of res.bands10) {
    assert.ok(g >= -12 && g <= 12);
  }

  const dsp = EqCalc.calculateDspProfile(EqCalc.EMBEDDED_SPEAKERS[0], {
    presetId: 'flat_target',
    userOffsetsDb: res.bands10
  });
  assert.ok(dsp.preGainDb <= -5.0);
});

test('web-pwa/index.html and root index.html stay synced with clean header status and all 7 new feature controls', () => {
  const pwaHtml = fs.readFileSync(path.resolve(process.cwd(), 'web-pwa/index.html'), 'utf-8');
  const rootHtml = fs.readFileSync(path.resolve(process.cwd(), 'index.html'), 'utf-8');

  const requiredIds = [
    'topStatusText',
    'abToggleBtn',
    'installPwaBtn',
    'offlineBanner',
    'shortcutFeedbackBanner',
    'playlistDropZone',
    'audioFileInput',
    'audioFolderInput',
    'audioFileNameLabel',
    'playerErrorBox',
    'prevTrackBtn',
    'nextTrackBtn',
    'repeatPlaylistBtn',
    'shufflePlaylistBtn',
    'clearPlaylistBtn',
    'playlistQueueSection',
    'playlistQueueList',
    'autoEqFileInput',
    'autoEqImportBtn',
    'autoEqFeedback',
    'psychoBassSlider',
    'psychoBassValue',
    'psychoBassMeta',
    'perfContextState',
    'perfSampleRate',
    'perfBaseLatency',
    'perfWorkletState',
    'lightModeToggle',
    'perfJankAlert',
    'enableLightModeNowBtn',
    'detectedOutputLabel',
    'audioOutputSelect',
    'refreshAudioDevicesBtn',
    'bindOutputSpeakerBtn',
    'outputBindingsList',
    'manualSuccess',
    'saveProfileFeedback',
    'compareSpeakerSelect',
    'compareSummaryCard',
    'compareHpfDiff',
    'comparePreGainDiff',
    'compareTonalDiff',
    'placementButtonsRow',
    'placementMetaLabel',
    'resonanceFreqSlider',
    'resonanceToneBtn',
    'markResonanceNotchBtn',
    'notchHintsContainer',
    'activeNotchesList',
    'slotABtn',
    'slotBBtn',
    'slotBypassBtn',
    'loudnessMatchBtn',
    'rtaToggleBtn',
    'undoEqBtn',
    'redoEqBtn',
    'monoModeToggle',
    'balanceLrSlider',
    'swapLrToggle',
    'polarityInvertToggle',
    'sleepTimerButtonsRow',
    'sleepTimerStatus'
  ];

  for (const html of [pwaHtml, rootHtml]) {
    assert.match(html, /<title>Open Speaker EQ<\/title>/);
    assert.equal(html.includes('topStatusPill'), false, 'Legacy #topStatusPill must be removed');
    assert.equal(/icons\/[^"']+\.svg/i.test(html), false, 'Legacy SVG icon links must be removed');
    assert.equal(html.includes('data-preset="night-dialogue"'), true, 'Missing night-dialogue preset button');
    assert.equal(fs.existsSync(path.resolve(process.cwd(), 'web-pwa/js/psychoBassWorklet.js')), true);
    assert.equal(fs.existsSync(path.resolve(process.cwd(), 'web-pwa/js/autoEqParser.js')), true);
    for (const id of requiredIds) {
      assert.equal(html.includes(`id="${id}"`), true, `Missing required element id="${id}"`);
    }
  }
});

test('night-dialogue preset raises HPF +25% (min 110 Hz), applies vocal/night offsets, lowers limiter to -3.0 dBFS, enables soft compression, and keeps safe pre-gain', () => {
  const echoShow = speakersDb.speakers.find((s: { id: string }) => s.id === 'amazon-echo-show-5-2021');
  const tower = speakersDb.speakers.find((s: { id: string }) => s.id === 'cat-tower-subwoofer');
  assert.ok(echoShow && tower);

  // Echo Show fMin=100 => 100 * 1.25 = 125 Hz
  const echoNight = EqCalc.calculateDspProfile(echoShow, { presetId: 'night-dialogue' });
  assert.equal(echoNight.hpfHz, 125);
  assert.equal(echoNight.nightMode, true);
  assert.equal(echoNight.limiter.thresholdDb, -3.0);
  assert.equal(echoNight.compressor.enabled, true);
  assert.ok(echoNight.compressor.ratio >= 1.8);
  assert.equal(echoNight.compressor.thresholdDb, -24.0);
  // Base Echo [-5.0, -3.5, 1.5, -2.5, -1.0, -0.5, 0.0, 1.0, 2.0, 2.5] + [0, -4, -2.5, -2, 0, 0, 3, 2, 0, 0]
  assert.deepEqual(echoNight.finalGains, [-5.0, -7.5, -1.0, -4.5, -1.0, -0.5, 3.0, 3.0, 2.0, 2.5]);
  assert.equal(echoNight.preGainDb, -4.0);

  // Tower fMin=65 => 65 * 1.25 = 81 -> raised to minimum 110 Hz; limiter lowered from -2.0 to -3.0 dBFS
  const towerNight = EqCalc.calculateDspProfile(tower, { presetId: 'night-dialogue' });
  assert.equal(towerNight.hpfHz, 110);
  assert.equal(towerNight.limiter.thresholdDb, -3.0);
  assert.ok(towerNight.preGainDb <= -3.0);
});

test('compareDspProfiles returns exact HPF diff (Hz), safe Pre-Gain diff (dB), and dominant tonal summary', () => {
  const echoShow = speakersDb.speakers.find((s: { id: string }) => s.id === 'amazon-echo-show-5-2021');
  const hm805 = speakersDb.speakers.find((s: { id: string }) => s.id === 'generic-hm-805');
  assert.ok(echoShow && hm805);

  const echoDsp = EqCalc.calculateDspProfile(echoShow, { presetId: 'flat_target' });
  const cmp = EqCalc.compareDspProfiles(echoShow, echoDsp, hm805, { presetId: 'flat_target' });
  assert.ok(cmp);
  assert.equal(cmp.hpfDiffHz, 10);
  assert.equal(cmp.preGainDiffDb, -0.5);
  assert.match(cmp.tonalSummary, /10 Hz más arriba en graves/);
});

test('v2.0 DSP computes boundary placement, normalized notch filters, mono -3 dB routing, and loudness-matched trims safely', () => {
  const spk = speakersDb.speakers[0]; // fMin=100, fMax=14000
  const wallDsp = EqCalc.calculateDspProfile(spk, {
    presetId: 'flat_target',
    placementMode: 'wall',
    notchFilters: [
      { fc: 250, gainDb: -4.0, q: 6.0 },
      { fc: 2600, gainDb: -4.0, q: 6.0 },
      { fc: 5000, gainDb: -4.0, q: 6.0 },
      { fc: 8000, gainDb: -4.0, q: 6.0 },
      { fc: 12000, gainDb: -4.0, q: 6.0 } // truncated to MAX_NOTCH_FILTERS=4
    ],
    monoMode: true,
    balanceLr: 0.5,
    swapLr: true,
    invertPolarity: true
  });

  assert.equal(wallDsp.placement.id, 'wall');
  assert.equal(wallDsp.placement.kind, 'low_shelf');
  assert.equal(wallDsp.placement.gainDb, -2.5);
  assert.equal(wallDsp.notchFilters.length, 4);
  assert.ok(wallDsp.combinedGains[3] < wallDsp.finalGains[3], '250 Hz band must reflect notch + wall cuts');
  assert.equal(wallDsp.routing.monoMode, true);
  assert.ok(Math.abs(wallDsp.routing.monoSumGain - 0.70710678) < 1e-6);
  assert.equal(wallDsp.routing.swapLr, true);
  assert.equal(wallDsp.routing.polarityLeft, -1);
  assert.equal(wallDsp.routing.polarityRight, -1);
  assert.ok(Math.abs(EqCalc.downmixStereoToMonoSample(1.0, 1.0) - Math.SQRT2) < 1e-6);

  const outdoorDsp = EqCalc.calculateDspProfile(spk, { placementMode: 'outdoor' });
  assert.equal(outdoorDsp.placement.kind, 'safe_boost');
  assert.ok(outdoorDsp.preGainDb <= -4.0, 'Outdoor boost must preserve safe negative Pre-Gain headroom');

  const trims = EqCalc.computeLoudnessMatchedTrims({
    A: { dsp: wallDsp },
    B: { dsp: outdoorDsp },
    bypass: { bypassed: true }
  });
  assert.ok(trims.A <= 0 && trims.B <= 0 && trims.bypass <= 0);
  assert.equal(Math.max(trims.A, trims.B, trims.bypass), 0);
});


