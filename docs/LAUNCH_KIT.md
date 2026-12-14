# OpenSpeaker EQ v2.1.0 — Launch & Directory Kit

Ready-to-paste copy, metadata, technical posts, and package manifest for the public **v2.1.0** release of **OpenSpeaker EQ** (`devfoundry-io/open-speaker-eq`).

---

## 1. GitHub Repository "About" & Topics

* **Description (224 chars, limit 350):**
  `Free open-source cross-platform DSP equalizer, generic headphone optimizer & dual Bluetooth speaker sync (no echo/drift). Standalone Windows 11 WASAPI loopback (no Equalizer APO), Web PWA, Chrome/Firefox, Android & iOS. 100% offline, 0 telemetry, <50 MB RAM.`
* **Website:**
  `https://devfoundry-io.github.io/open-speaker-eq/`
* **Topics (18 tags — space-separated):**
  ```text
  equalizer dsp audio wasapi bluetooth-speaker dual-audio equalizer-apo-alternative voicemeeter-alternative web-audio-api android-equalizer ios-audio headphone-eq pwa open-source offline-first privacy-first windows-11 firefox-extension
  ```

---

## 2. AlternativeTo.net Listing

* **Name:** `OpenSpeaker EQ`
* **Official URL:** `https://devfoundry-io.github.io/open-speaker-eq/`
* **Repository:** `https://github.com/devfoundry-io/open-speaker-eq`
* **License:** Open Source (`MIT` code / `CC BY 4.0` acoustic catalog)
* **Platforms:** Windows, Web, Chrome, Firefox, Android, iOS, iPadOS
* **Alternatives Replaced:** `Equalizer APO`, `Voicemeeter`, `FxSound`, `Wavelet`, `Boom 3D`
* **Tags:** `equalizer`, `dsp`, `audio`, `wasapi`, `bluetooth`, `headphones`, `open-source`, `offline`
* **Description:**
  > **OpenSpeaker EQ** is a free, 100% offline, zero-telemetry DSP equalizer and acoustic protection suite under 50 MB RAM. On Windows 11, it operates as a standalone WASAPI loopback engine (`OpenSpeaker-EQ-Setup.exe`) without requiring Equalizer APO or Voicemeeter, supporting per-browser routing and synchronized Dual-Speaker output (`0–400 ms` delay, Sync Pulse, and `±0.15%` Clock Drift Lock) over Bluetooth, USB, or AUX without echo. Across Windows, Web PWA, Chromium/Firefox Manifest V3 extensions, Android (`DynamicsProcessing`), and iOS/iPadOS (`AVAudioEngine` + Safari Web Extension), it runs a consistent 2nd-order RBJ biquad chain with 24 dB/oct Butterworth high-pass speaker protection, automatic negative pre-gain, resonance notches, anti-clipping limiters, and 19 RMS-calibrated profiles (9 speakers + 10 generic headphone archetypes with Fit & Seal compensation, `<700 Hz` crossfeed, and `4.5–10 kHz` De-Esser).

---

## 3. Reddit Launch Drafts

### Post 1 — `r/Windows11` / `r/Bluetooth_Speakers`
**Title:** `I built a free, open-source Windows 11 equalizer & Dual Bluetooth Speaker Sync tool (standalone WASAPI, no Equalizer APO/Voicemeeter, <50 MB RAM)`

**Body:**
> Trying to play audio through two Bluetooth/wired speakers at once on Windows—or applying a real protective high-pass filter to cheap portable speakers without Equalizer APO or Voicemeeter—usually turns into latency, echo, or clipping headaches.
>
> I just released **OpenSpeaker EQ v2.1.0** (MIT-licensed, 100% offline, zero telemetry, standalone `OpenSpeaker-EQ-Setup.exe`):
> - **Dual Sync Output (Speaker A + Speaker B):** Route one stream to two physical outputs (e.g. AUX + Bluetooth) with a `0.0–400.0 ms` ring-buffer delay slider, Sync Pulse calibration click, hardware latency offset, and a `±0.15%` Clock Drift Lock so long sessions don't drift back into echo.
> - **Standalone WASAPI Loopback (`pyaudiowpatch` + `numpy` + `pycaw`):** No APO driver hooks or virtual audio clutter required, plus live silence detection (`RMS < -65 dBFS`) and browser session checks (Opera GX, Chrome, Edge, Firefox, Brave).
> - **Speaker & Hearing Protection:** Strict 24 dB/oct Butterworth HPF, automatic negative pre-gain (`<= -(peak + 1.0 dB)`), resonance notch finder (`-4 dB, Q=6`), and peak limiters calibrated strictly on conservative RMS (`W` / `mW` / `Ω`)—no inflated PMPO claims.
> - **Cross-Platform Companion:** Same DSP math across Windows 11, Web PWA (offline, mic calibration, APO/EasyEffects/Wavelet exports), Chrome/Firefox extensions, Android APK, and iOS/iPadOS + Safari extension.
>
> GitHub & Downloads: https://github.com/devfoundry-io/open-speaker-eq/releases/latest
> Web PWA: https://devfoundry-io.github.io/open-speaker-eq/
>
> Feedback from dual-Bluetooth setups and Windows audio folks is welcome—happy to answer any WASAPI or DSP questions.

### Post 2 — `r/opensource` / `r/audio`
**Title:** `OpenSpeaker EQ v2.1.0: MIT-licensed offline DSP equalizer across 5 platforms (Windows WASAPI, Web Audio, MV3 Extensions, Android, iOS) using <50 MB RAM`

**Body:**
> **OpenSpeaker EQ** (`devfoundry-io/open-speaker-eq`) is a lightweight, 100% offline open-source equalizer designed around physical driver safety rather than generic "+12 dB bass boost" sliders.
>
> What's in v2.1.0:
> 1. **Consistent RBJ 2nd-Order Biquad Engine** ported across Python/NumPy (`desktop-windows`), Web Audio/AudioWorklet (`web-pwa`), Manifest V3 (`browser-extension`), Kotlin `DynamicsProcessing` (`android-app`), and Swift `AVAudioEngine`/`Accelerate.vDSP` (`ios-app`).
> 2. **19 Calibrated Profiles (`CC BY 4.0`):** 9 multimedia speakers (including `kbroad-kts-2466`) and 10 generic headphone archetypes (Chi-Fi hybrid DD+BA IEMs, TWS silicone/semi-in-ear, closed over-ear, gaming, bone conduction) with Fit & Seal compensation, `<700 Hz` psychoacoustic crossfeed, and `4.5–10 kHz` De-Esser.
> 3. **Zero Telemetry, $0, No Accounts:** Everything executes locally with no external CDNs or tracking.
>
> Repo: https://github.com/devfoundry-io/open-speaker-eq
> Live PWA: https://devfoundry-io.github.io/open-speaker-eq/

---

## 4. Hacker News (`Show HN`) & Dev.to Technical Article

### Show HN Draft
* **Title:** `Show HN: OpenSpeaker EQ – Offline cross-platform DSP EQ and dual-speaker sync`
* **URL:** `https://github.com/devfoundry-io/open-speaker-eq`
* **Pinned Comment:**
  > Hi HN! I built OpenSpeaker EQ to solve two practical audio problems without telemetry, cloud accounts, or driver-level fragility:
  > 1. Synchronizing two heterogeneous Windows speakers (e.g., AUX + Bluetooth) with `0–400 ms` delay tuning, a Sync Pulse click, and a `±0.15%` fractional resampling Clock Drift Lock.
  > 2. Protecting small speakers and generic IEMs/headphones from cone bottoming and digital clipping using a cascaded RBJ biquad pipeline: automatic negative pre-gain computed from the continuous frequency response peak, 24 dB/oct Butterworth HPF, narrow resonance notches, `<700 Hz` crossfeed, and a hard peak limiter.
  >
  > The same DSP calculator and 19-profile `CC BY 4.0` catalog run on Windows 11 (standalone WASAPI loopback, `<50 MB RAM`), Web PWA, Chromium/Firefox MV3 extensions, Android (`DynamicsProcessing`), and iOS (`AVAudioEngine` + Safari Web Extension). Curious to hear feedback on the drift-lock math or WASAPI buffering!

### Dev.to Technical Article Draft
**Title:** `Building a <50 MB Offline Cross-Platform DSP Equalizer & Dual-Speaker Clock Drift Lock (Windows, Web, Android, iOS)`  
**Tags:** `opensource`, `audio`, `dsp`, `python`

```markdown
Most consumer equalizers let users boost 62 Hz by +10 dB on a tiny 5 W Bluetooth speaker, immediately causing intersample clipping and violent woofer excursion. **OpenSpeaker EQ** (`devfoundry-io/open-speaker-eq`) enforces physical safety first across 5 platforms using zero external services and under 50 MB RAM.

### 1. Continuous Frequency-Response Pre-Gain (Anti-Clipping)
Summing multiple peaking EQ filters creates constructive phase peaks between band centers. Instead of guessing headroom, `eqCalculator` evaluates the complex transfer function magnitude $|H(e^{j\omega})|$ across a dense logarithmic grid (20 Hz – 20 kHz) for all active stages (10-band ISO EQ + shelf/placement/fit curves + notch filters + de-esser) and applies:

$$\text{preGain}_{\text{dB}} \le -(\max_\omega 20\log_{10}|H(\omega)| + 1.0\text{ dB})$$

Combined with a 24 dB/oct Butterworth High-Pass Filter (`fMin` clamped `>= 30 Hz` for speakers, `>= 18 Hz` for headphones) and a `-1.0..-3.0 dBFS` peak limiter, small drivers stay clean even at high listening levels.

### 2. Dual-Speaker Sync & ±0.15% Clock Drift Lock on Windows
Two consumer audio devices (such as Realtek AUX + a Bluetooth A2DP receiver) run on independent crystal oscillators. Even after aligning initial latency with a `0–400 ms` ring buffer and a Sync Pulse impulse, clock skew slowly introduces comb filtering and echo after 15–30 minutes.

`dual_sync.py` monitors buffer fill drift between the loopback capture stream and Output B, applying bounded micro-resampling (`±0.15%` pitch-imperceptible rate adjustment) to keep both speakers phase-coherent indefinitely without Equalizer APO or Voicemeeter.

### 3. Five Platforms, One Validated Catalog
Every release validates parity across Python (`unittest`), Node/JS (`EqCalc`), Android Kotlin (`DynamicsProcessing`), and iOS Swift (`AVAudioEngine` + `Accelerate.vDSP`) against a single `data/speakers.json` schema (`CC BY 4.0`).

- Source & Releases: https://github.com/devfoundry-io/open-speaker-eq/releases/latest
- Live Web PWA: https://devfoundry-io.github.io/open-speaker-eq/
```

---

## 5. `winget-pkgs` Base Manifest (`devfoundry-io.OpenSpeakerEQ`)

Save as `manifests/d/devfoundry-io/OpenSpeakerEQ/2.1.0/devfoundry-io.OpenSpeakerEQ.yaml` (and `.installer.yaml` / `.locale.en-US.yaml` when submitting PR to `microsoft/winget-pkgs`). Replace `<PASTE_SHA256_OF_OpenSpeaker-EQ-Setup.exe>` after downloading the built `v2.1.0` installer from GitHub Releases.

```yaml
# yaml-language-server: $schema=https://aka.ms/winget-manifest.singleton.1.6.0.schema.json
PackageIdentifier: devfoundry-io.OpenSpeakerEQ
PackageVersion: 2.1.0
PackageLocale: en-US
Publisher: devfoundry-io
PublisherUrl: https://github.com/devfoundry-io
PublisherSupportUrl: https://github.com/devfoundry-io/open-speaker-eq/issues
PackageName: OpenSpeaker EQ
PackageUrl: https://devfoundry-io.github.io/open-speaker-eq/
License: MIT
LicenseUrl: https://github.com/devfoundry-io/open-speaker-eq/blob/main/LICENSE
ShortDescription: Free open-source WASAPI DSP equalizer, headphone optimizer & dual-speaker sync without Equalizer APO.
Description: >-
  OpenSpeaker EQ is a 100% offline, zero-telemetry, <50 MB RAM Windows 11 WASAPI loopback DSP equalizer
  with 24 dB/oct Butterworth HPF speaker protection, automatic anti-clipping pre-gain, generic headphone
  profiles with Crossfeed & De-Esser, browser isolation, and Dual-Speaker Sync (0-400 ms + Clock Drift Lock).
Tags:
  - audio
  - bluetooth
  - dsp
  - equalizer
  - headphones
  - open-source
  - wasapi
InstallerType: inno
Scope: user
InstallModes:
  - interactive
  - silent
  - silentWithProgress
UpgradeBehavior: install
Installers:
  - Architecture: x64
    InstallerUrl: https://github.com/devfoundry-io/open-speaker-eq/releases/download/v2.1.0/OpenSpeaker-EQ-Setup.exe
    InstallerSha256: <PASTE_SHA256_OF_OpenSpeaker-EQ-Setup.exe>
ManifestType: singleton
ManifestVersion: 1.6.0
```
