<p align="right">[🇺🇸 <strong>English</strong>] | [🇪🇸 <a href="README.es.md">Español</a>]</p>

<div align="center">
  <img src="web-pwa/icons/icon-192.png" alt="OpenSpeaker EQ Logo" width="128" height="128" />
  <h1>OpenSpeaker EQ — Free Open-Source Cross-Platform DSP Equalizer, Headphone Optimizer &amp; Dual-Speaker Sync</h1>
  <p><strong>100% offline, zero-telemetry, &lt;50 MB RAM acoustic optimization and physical/hearing protection suite for Windows 11, Web PWA, Chromium/Firefox Extensions, Android, and iOS/iPadOS.</strong></p>

  <p>
    <a href="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/deploy-pages.yml"><img src="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/deploy-pages.yml/badge.svg" alt="Deploy Pages" /></a>
    <a href="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-windows-installer.yml"><img src="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-windows-installer.yml/badge.svg" alt="Build Windows Installer" /></a>
    <a href="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-browser-extensions.yml"><img src="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-browser-extensions.yml/badge.svg" alt="Build Browser Extensions" /></a>
    <a href="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-android-apk.yml"><img src="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-android-apk.yml/badge.svg" alt="Build Android APK" /></a>
    <a href="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-ios.yml"><img src="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-ios.yml/badge.svg" alt="Build iOS App" /></a>
    <a href="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/validate-data.yml"><img src="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/validate-data.yml/badge.svg" alt="Validate Data" /></a>
  </p>
  <p>
    <a href="LICENSE"><img src="https://img.shields.io/badge/Code-MIT-blue.svg" alt="MIT License" /></a>
    <a href="data/speakers.json"><img src="https://img.shields.io/badge/Data-CC%20BY%204.0-22C55E.svg" alt="Data License CC BY 4.0" /></a>
    <a href="https://github.com/devfoundry-io/open-speaker-eq/releases/latest"><img src="https://img.shields.io/badge/Release-v2.1.3-38BDF8.svg" alt="Release v2.1.3" /></a>
    <img src="https://img.shields.io/badge/Offline-100%25%20Local%20%C2%B7%20%240%20%C2%B7%200%20Telemetry%20%C2%B7%20%3C50MB%20RAM-0EA5E9.svg" alt="100% Offline, $0, Zero Telemetry, <50MB RAM" />
  </p>
  <p>
    <a href="https://devfoundry-io.github.io/open-speaker-eq/"><strong>🌐 Launch Web PWA</strong></a> ·
    <a href="https://github.com/devfoundry-io/open-speaker-eq/releases/latest"><strong>⬇️ Download v2.1.3 (GitHub Releases)</strong></a>
  </p>
</div>

**OpenSpeaker EQ** is a **lightweight offline equalizer (&lt; 50 MB RAM) for Windows, Web PWA, Firefox/Chrome Extensions, Android and iOS** engineered around real acoustic physics (`RMS` power in `W`/`mW`, impedance `Ω`, minimum safe cutoff `fMin`, and enclosure/earcup coupling). Everything runs **100% locally** at **$0 cost** with **zero user accounts, zero external servers, zero CDN fonts, and zero telemetry**.

If you need a **WASAPI loopback equalizer for Windows 11 without Equalizer APO or Voicemeeter**, or a **free open-source dual Bluetooth speaker sync for Windows (without echo or drift)**, OpenSpeaker EQ installs as a standalone app (`OpenSpeaker-EQ-Setup.exe`) and runs cleanly even on 4 GB RAM machines.

---

## Key Capabilities & Acoustic Safety

* **Free Open-Source Dual Bluetooth Speaker Sync for Windows (without echo or drift):** Drive two physical audio outputs simultaneously (`Speaker A + Speaker B`) over Bluetooth, AUX, or USB with `0.0–400.0 ms` precision delay, hardware latency compensation, `±0.15%` Clock Drift Lock, Sync Pulse calibration, per-speaker EQ, and `Dual Stereo / Dual Mono / L-R Stereo Pair` routing.
* **WASAPI Loopback Equalizer for Windows 11 without Equalizer APO or Voicemeeter:** Standalone zero-allocation engine (`pyaudiowpatch`, `numpy`, `pycaw`) with automatic sample-rate negotiation (`48000 Hz` / `44100 Hz`), browser session isolation (**Opera GX**, Chrome, Edge, Firefox, Brave), and live silence detection (`RMS < -65 dBFS`).
* **DSP Speaker Protection (24 dB/oct HPF, automatic negative pre-gain, anti-clipping limiter):** Cascaded RBJ 2nd-order biquad pipeline with Butterworth high-pass filtering (`>= 30 Hz` speakers / `>= 18 Hz` headphones), automatic negative pre-gain (`<= -(maxPeak + 1.0 dB)`), narrow resonance notches (`-4 dB, Q=6`), and peak limiters (`-1.0..-3.0 dBFS`).
* **Generic Chi-Fi IEM, TWS & Over-Ear Headphone EQ Profiles with Fit Compensation and Crossfeed:** Dedicated **`[ Speakers | Headphones ]`** switcher covering 10 universal headphone archetypes (`Over-Ear`, `On-Ear`, `IEM`, `Chi-Fi Hybrid DD+BA`, `TWS Silicone`, `TWS Semi-In-Ear`, `Gaming`, `Open-Ear`, `Retro`, `USB-C Flat`), Fit & Seal compensation, `<700 Hz` Crossfeed, and `4.5–10 kHz` anti-sibilance De-Esser.

---

## 1. Cross-Platform Ecosystem (5 Platforms)

| Platform | Audio Engine | Scope & Routing | Distribution |
| :--- | :--- | :--- | :--- |
| **Windows 11** (`desktop-windows/`) | WASAPI Loopback (`pyaudiowpatch`, `numpy`, `pycaw`) | System-wide + browser routing (**Opera GX**, Chrome, Edge, Firefox, Brave) + **Dual Sync (`0–400 ms`)**. | Standalone Inno Setup (`OpenSpeaker-EQ-Setup.exe`), no Equalizer APO needed. |
| **Web PWA** (`web-pwa/`) | Web Audio API / `AudioWorklet` / `Media Session API` | Gapless local playback (`MP3`, `WAV`, `FLAC`, `OGG`, `M4A`, `AAC`, `OPUS`), mic calibrator, QR preset sharing, APO/EasyEffects/Wavelet export. | Live at [GitHub Pages](https://devfoundry-io.github.io/open-speaker-eq/) with offline Service Worker (`v12`). |
| **Browser Extensions** (`browser-extension/`) | Manifest V3 (`tabCapture` + `offscreen` Chromium / `audioHook.js` Firefox) | Per-tab EQ on YouTube, Spotify Web, Twitch, Netflix, SoundCloud (0 AMO warnings, safe DOM nodes). | `OpenSpeaker-EQ-Chromium.zip` & `OpenSpeaker-EQ-Firefox.zip`. |
| **Android 9–17** (`android-app/`) | `DynamicsProcessing` (`12-band PreEQ` + `3-band MBC` + `10-band PostEQ` + Limiter) | Global Android system EQ (API 28–35), Bluetooth auto-profile switching, Dynamic Safe Bass, `1×1` & `4×1` widgets. | Native `OpenSpeaker-EQ-Android.apk` via [Releases](https://github.com/devfoundry-io/open-speaker-eq/releases/latest), [F-Droid Repo](https://devfoundry-io.github.io/open-speaker-eq/fdroid/), or [Obtainium](https://github.com/ImranR98/Obtainium). |
| **iOS / iPadOS** (`ios-app/`) | `AVAudioEngine`, `AVAudioUnitEQ`, `Accelerate.vDSP` + Safari Extension | Hi-Fi background local player (Files import + Lock Screen controls) + live Safari Web Extension for YouTube/web audio. | `OpenSpeaker-EQ-iOS-unsigned.ipa` (AltStore / SideStore / Sideloadly / Xcode). |

---

## 2. DSP Safety Chain

```text
[ Audio Input Signal ]
        │
        ▼
1. Automatic Negative Pre-Gain (Anti-Clipping) + Trim ±dB   <= -(maxPeak + 1.0 dB)
        ▼
2. 24 dB/oct Butterworth HPF                               Speakers >= 30 Hz | Headphones >= 18 Hz
        ▼
3. 10-Band ISO EQ + Resonance Notch (-4 dB Q=6) + Placement / Fit & Seal + De-Esser (4.5–10 kHz)
        ▼
4. Crossfeed (<700 Hz) & Stereo Matrix                     Mono Downmix -3 dB (0.7071) · Balance · Swap · 180° Phase
        ▼
5. Safe Effects                                            Safe Bass · Psychoacoustic Bass · Clarity · MBC
        ▼
6. Protective Peak Limiter                                 -1.0..-3.0 dBFS Speakers | -1.5..-2.5 dBFS Headphones
        │
        └──► [ Output A ] (+ 0–400 ms Ring Buffer -> [ Output B Dual Sync on Windows ])
```

---

## 3. Acoustic Catalog (`data/speakers.json` v2.1 — 19 Profiles)

| Profile ID | Archetype / Category | Useful Range | RMS / Impedance | HPF | Placement / Fit | Active Protections |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `cat-compact-passive-radiator` | **Compact Portable Speaker w/ Passive Radiator** | `100 Hz – 14 kHz` | `6 W · 4 Ω` | `100 Hz` | Free | Stereo (Passive radiator safe) |
| `cat-tower-subwoofer` | **Budget Multimedia Tower w/ Subwoofer** | `65 Hz – 16 kHz` | `20 W · 4 Ω` | `62 Hz` | Wall | Controlled low-end |
| `cat-party-trolley` | **Large Portable Party Trolley Speaker** | `55 Hz – 16.5 kHz` | `35 W · 4 Ω` | `50 Hz` | Outdoor | **Mono `-3 dB`** + Vocal projection |
| `kbroad-kts-2466` | **Kbroad KTS-2466 (Bass-Reflex Portable)** | `63 Hz – 17 kHz` | `15 W · 4 Ω` | `60 Hz` | Wall | **Mono `-3 dB`** + Notch `185/950 Hz` + `-2 dBFS` Limiter |
| `amazon-echo-show-5-2021` | **Smart Display Speaker (2nd Gen)** | `100 Hz – 15 kHz` | `4 W · 4 Ω` | `100 Hz` | Wall | **Mono `-3 dB`** + Voice clarity |
| `generic-hm-805` | **Generic Portable Speaker HM 805** | `90 Hz – 15 kHz` | `5 W · 4 Ω` | `90 Hz` | Free | Balanced stereo |
| `compact-tv-soundbar` | **Compact TV / Desktop Soundbar** | `85 Hz – 17 kHz` | `24 W · 4 Ω` | `81 Hz` | Wall | Spatial stereo width |
| `desktop-2-0-monitors` | **Desktop 2.0 Multimedia Monitors** | `70 Hz – 19 kHz` | `20 W · 4 Ω` | `67 Hz` | Free | Flat reference curve |
| `cylindrical-portable-360` | **Cylindrical 360° Diffuser Portable Speaker** | `95 Hz – 15 kHz` | `8 W · 4 Ω` | `95 Hz` | Outdoor | **Mono `-3 dB`** omnidirectional |
| `hp-over-ear-closed-generic` | **Generic Closed-Back Over-Ear Headphones** | `24 Hz – 20 kHz` | `50 mW · 32 Ω` | `23 Hz` | Sealed | `<700 Hz` Crossfeed |
| `hp-on-ear-portable-generic` | **Generic Foldable Portable On-Ear** | `32 Hz – 18.5 kHz` | `40 mW · 32 Ω` | `30 Hz` | Loose | `<700 Hz` Crossfeed |
| `hp-iem-wired-generic` | **Generic 3.5 mm Wired IEMs** | `20 Hz – 20 kHz` | `20 mW · 16 Ω` | `19 Hz` | Sealed | Crossfeed + `6.8 kHz` De-Ess |
| `hp-chifi-hybrid-iem` | **Chi-Fi Multi-Driver Hybrid DD+BA IEMs** | `18 Hz – 22 kHz` | `20 mW · 24 Ω` | `18 Hz` | Sealed | Crossfeed + `7.5 kHz` De-Ess |
| `hp-tws-silicone-tips` | **TWS Earbuds w/ Silicone Tips** | `22 Hz – 20 kHz` | `15 mW · 16 Ω` | `21 Hz` | Sealed | Crossfeed + `6.6 kHz` De-Ess |
| `hp-tws-semi-in-ear` | **Semi-In-Ear Stem TWS Earbuds** | `45 Hz – 18.5 kHz` | `15 mW · 32 Ω` | `43 Hz` | Loose | Crossfeed + `6.5 kHz` De-Ess |
| `hp-gaming-headset-generic` | **Generic USB / 3.5 mm Gaming Headset** | `28 Hz – 20 kHz` | `50 mW · 32 Ω` | `27 Hz` | Sealed | Crossfeed + Footstep clarity |
| `hp-open-ear-bone-conduction` | **Open-Ear / Bone Conduction Headphones** | `110 Hz – 16 kHz` | `30 mW · 8 Ω` | `105 Hz` | Cloth/Open | `6.4 kHz` De-Ess (Crossfeed Off) |
| `hp-retro-mini-headband` | **Retro Mini-Headband w/ Foam Pads** | `50 Hz – 18 kHz` | `30 mW · 32 Ω` | `48 Hz` | Cloth/Open | `<700 Hz` Crossfeed |
| `hp-usbc-dac-flat-earbud` | **USB-C Built-in DAC / Flat-Head Earbuds** | `35 Hz – 20 kHz` | `25 mW · 32 Ω` | `33 Hz` | Sealed | Crossfeed + `7.0 kHz` De-Ess |

---

## 4. Quick Start & Downloads

* **Direct Releases:** Download `OpenSpeaker-EQ-Setup.exe`, `OpenSpeaker-EQ-Chromium.zip`, `OpenSpeaker-EQ-Firefox.zip`, `OpenSpeaker-EQ-Android.apk`, and `OpenSpeaker-EQ-iOS-unsigned.ipa` from [GitHub Releases](https://github.com/devfoundry-io/open-speaker-eq/releases/latest).
* **Android Auto-Updates (FOSS):** Add our self-hosted [F-Droid Repository](https://devfoundry-io.github.io/open-speaker-eq/fdroid/) (`fdroidrepos://` / QR) or track GitHub Releases directly with [Obtainium](https://github.com/ImranR98/Obtainium).
* **Live Web PWA:** Open [https://devfoundry-io.github.io/open-speaker-eq/](https://devfoundry-io.github.io/open-speaker-eq/) or serve locally with `npx http-server web-pwa -p 3000`.
* **Windows Source Run:**
  ```powershell
  cd desktop-windows
  pip install -r requirements.txt
  python src/main.py --check-audio-deps
  ```
* **Dual Sync Guide (Windows):** Select `Speaker A`, enable `Dual Sync (Speaker B)`, click **Emit Sync Pulse**, and slide `0.0–400.0 ms` delay until the two clicks merge into one; enable **Clock Drift Lock** for long sessions.
* **iOS XcodeGen Build:**
  ```bash
  cd ios-app && xcodegen generate
  ```
  Enable the Safari extension in **iOS Settings > Safari > Extensions > OpenSpeaker EQ**.

### Windows Keyboard Shortcuts
`Ctrl+B` Bypass A/B · `Ctrl+M` Mono `-3 dB` · `Ctrl+Shift+M` Floating Mini-Console · `Ctrl+1..6` Presets · `Ctrl+Z/Y` Undo/Redo · `F11` Fullscreen · `Double-Click Slider` Reset `0.0 dB` · `Mouse Wheel` `±0.5 dB` fine trim.

---

## 5. Automated Testing & CI/CD

```bash
python3 scripts/validate_speakers.py
python3 -m unittest discover -s tests -p "test_*.py" -v
node --check browser-extension/shared/eqCalculator.js
```

GitHub Actions workflows validate schemas (`validate-data.yml`), deploy GitHub Pages with `llms.txt` / `robots.txt` / `sitemap.xml` (`deploy-pages.yml`), build all 5 platform binaries, and publish release assets on `v*` tags (`release-artifacts.yml`).

---

## 6. Licenses & Legal Notice

* **Source Code:** [MIT License](LICENSE)
* **Acoustic Catalog (`data/speakers.json`):** CC BY 4.0
* **Contribution & Legal Policy:** Generic profiles strictly exclude commercial trademarks and never rely on inflated `PMPO` figures—all safety math uses conservative `RMS` (`W` / `mW` / `Ω`) parameters. OpenSpeaker EQ is an independent open-source project not affiliated with or endorsed by any hardware manufacturer.
