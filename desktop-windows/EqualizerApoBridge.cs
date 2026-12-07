using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Threading;

namespace OpenSpeakerEQ
{
    public sealed class SpeakerSpecs
    {
        [JsonPropertyName("freq_min_hz")]
        public double FreqMinHz { get; set; } = 100;

        [JsonPropertyName("freq_max_hz")]
        public double FreqMaxHz { get; set; } = 14000;

        [JsonPropertyName("impedance_ohms")]
        public double ImpedanceOhms { get; set; } = 4;

        [JsonPropertyName("power_rms_watts")]
        public double PowerRmsWatts { get; set; } = 6;

        [JsonPropertyName("power_peak_watts")]
        public double PowerPeakWatts { get; set; } = 10;

        [JsonPropertyName("driver_type")]
        public string DriverType { get; set; } = "full_range";

        [JsonPropertyName("enclosure_type")]
        public string EnclosureType { get; set; } = "passive_radiator_compact";
    }

    public sealed class SpeakerProfile
    {
        [JsonPropertyName("id")]
        public string Id { get; set; } = string.Empty;

        [JsonPropertyName("model_name")]
        public string ModelName { get; set; } = string.Empty;

        [JsonPropertyName("brand")]
        public string Brand { get; set; } = string.Empty;

        [JsonPropertyName("category")]
        public string Category { get; set; } = string.Empty;

        [JsonPropertyName("is_generic_category_profile")]
        public bool IsGenericCategoryProfile { get; set; }

        [JsonPropertyName("confidence_level")]
        public string ConfidenceLevel { get; set; } = "estimado";

        [JsonPropertyName("data_source")]
        public string DataSource { get; set; } = string.Empty;

        [JsonPropertyName("claimed_pmpo_label")]
        public string? ClaimedPmpoLabel { get; set; }

        [JsonPropertyName("model_aliases")]
        public List<string> ModelAliases { get; set; } = new();

        [JsonPropertyName("specs")]
        public SpeakerSpecs Specs { get; set; } = new();

        [JsonPropertyName("connections")]
        public List<string> Connections { get; set; } = new();

        [JsonPropertyName("channel_mode")]
        public string? ChannelMode { get; set; }

        [JsonPropertyName("bluetooth_keywords")]
        public List<string>? BluetoothKeywords { get; set; }

        [JsonPropertyName("base_eq_gains")]
        public List<double>? BaseEqGains { get; set; }

        [JsonPropertyName("notes")]
        public string Notes { get; set; } = string.Empty;

        public override string ToString() => ModelName;
    }

    public sealed class SpeakerCatalogRoot
    {
        [JsonPropertyName("schema_version")]
        public string SchemaVersion { get; set; } = "1.0.0";

        [JsonPropertyName("speakers")]
        public List<SpeakerProfile> Speakers { get; set; } = new();
    }

    public sealed class UsePresetDefinition
    {
        public string Id { get; }
        public string Label { get; }
        public double[] Offsets { get; }

        public UsePresetDefinition(string id, string label, double[] offsets)
        {
            Id = id;
            Label = label;
            Offsets = offsets;
        }
    }

    public sealed class DspOptions
    {
        public string PresetId { get; set; } = "flat_target";
        public int BassBoostPct { get; set; }
        public int VocalClarityPct { get; set; }
        public int SafeLoudnessPct { get; set; }
        public double BassDb { get; set; }
        public double TrebleDb { get; set; }
        public double[] UserOffsetsDb { get; set; } = new double[10];
        public bool HpfEnabled { get; set; } = true;
        public bool LimiterEnabled { get; set; } = true;
        public bool Bypassed { get; set; }
    }

    public sealed class DspResult
    {
        public int[] BandsHz { get; init; } = EqualizerApoBridge.IsoBandsHz;
        public double QFactor { get; init; } = 1.414;
        public int HpfHz { get; init; }
        public double[] BaseGains { get; init; } = new double[10];
        public string PresetId { get; init; } = "flat_target";
        public bool NightMode { get; init; }
        public double[] FinalGains { get; init; } = new double[10];
        public double[] CombinedGains { get; init; } = new double[10];
        public int SafeBassHz { get; init; }
        public double SafeBassGainDb { get; init; }
        public int VocalClarityPct { get; init; }
        public double VocalClarityBoostDb { get; init; }
        public double VocalClarityCutDb { get; init; }
        public int SafeLoudnessPct { get; init; }
        public double SafeLoudnessGainDb { get; init; }
        public bool CompressorEnabled { get; init; }
        public double CompressorThresholdDb { get; init; }
        public double CompressorRatio { get; init; }
        public double PreGainDb { get; init; }
        public double LimiterThresholdDb { get; init; }
    }

    public sealed class ApoIntegrationStatus
    {
        public bool IsInstalled { get; init; }
        public string ConfigDir { get; init; } = EqualizerApoBridge.DefaultApoConfigDir;
        public string MainConfigPath { get; init; } = string.Empty;
        public string OpenEqFilePath { get; init; } = string.Empty;
        public bool IsLinkedInConfig { get; init; }
        public bool CanWriteDirectly { get; init; }
        public string SummaryText { get; init; } = string.Empty;
    }

    public sealed class DesktopAppSettings
    {
        public string SpeakerId { get; set; } = "cat-compact-passive-radiator";
        public string PresetId { get; set; } = "flat_target";
        public int BassBoostPct { get; set; }
        public int VocalClarityPct { get; set; }
        public int SafeLoudnessPct { get; set; }
        public double[] UserOffsetsDb { get; set; } = new double[10];
        public bool HpfEnabled { get; set; } = true;
        public bool LimiterEnabled { get; set; } = true;
        public bool Bypassed { get; set; }
        public bool MinimizeToTray { get; set; } = true;
        public bool AutoSwitchByDevice { get; set; } = true;
        public bool AutoSwitchByApp { get; set; } = true;
        public Dictionary<string, string> DeviceBindings { get; set; } = new(StringComparer.OrdinalIgnoreCase);
        public Dictionary<string, string> AppBindings { get; set; } = new(StringComparer.OrdinalIgnoreCase);
    }

    public sealed class EqualizerApoBridge : IDisposable
    {
        public const string DefaultApoConfigDir = @"C:\Program Files\EqualizerAPO\config";
        public const string EqualizerApoDownloadUrl = "https://sourceforge.net/projects/equalizerapo/";
        public static readonly int[] IsoBandsHz = { 31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000 };

        public static readonly IReadOnlyDictionary<string, UsePresetDefinition> UsePresets =
            new Dictionary<string, UsePresetDefinition>(StringComparer.OrdinalIgnoreCase)
            {
                ["flat_target"] = new UsePresetDefinition("flat_target", "Base", new double[] { 0, 0, 0, 0, 0, 0, 0, 0, 0, 0 }),
                ["music"] = new UsePresetDefinition("music", "Música", new double[] { 0, 1.0, 1.5, -0.5, 0, 0, 0.5, 1.0, 1.5, 1.0 }),
                ["voice"] = new UsePresetDefinition("voice", "Voz", new double[] { -3.0, -3.0, -2.0, -1.0, 1.5, 2.5, 3.0, 1.5, -1.0, -2.0 }),
                ["cinema"] = new UsePresetDefinition("cinema", "Cine", new double[] { -1.0, 1.0, 1.5, -1.5, 1.0, 2.0, 2.5, 1.5, 0.5, 0 }),
                ["bass_safe"] = new UsePresetDefinition("bass_safe", "Graves Seguros", new double[] { 0, 1.5, 3.0, 1.0, -0.5, 0, 0, 0.5, 1.0, 0.5 }),
                ["night-dialogue"] = new UsePresetDefinition("night-dialogue", "Modo Noche", new double[] { 0, -4.0, -2.5, -2.0, 0, 0, 3.0, 2.0, 0, 0 })
            };

        private static readonly JsonSerializerOptions JsonOptions = new()
        {
            PropertyNameCaseInsensitive = true,
            WriteIndented = true
        };

        private readonly object _syncLock = new();
        private System.Threading.Timer? _debounceTimer;
        private string? _pendingContent;
        private Action<bool, string>? _pendingCallback;
        private bool _disposed;

        public string ApoConfigDir { get; }
        public string MainConfigPath => Path.Combine(ApoConfigDir, "config.txt");
        public string BackupConfigPath => Path.Combine(ApoConfigDir, "config.txt.bak");
        public string OpenEqFilePath => Path.Combine(ApoConfigDir, "openspeaker_eq.txt");

        public EqualizerApoBridge(string? customApoConfigDir = null)
        {
            ApoConfigDir = string.IsNullOrWhiteSpace(customApoConfigDir)
                ? DefaultApoConfigDir
                : customApoConfigDir;
        }

        public static string SettingsFilePath => Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "OpenSpeakerEQ",
            "settings.json");

        public static DesktopAppSettings LoadSettings()
        {
            try
            {
                if (File.Exists(SettingsFilePath))
                {
                    string json = File.ReadAllText(SettingsFilePath, Encoding.UTF8);
                    var loaded = JsonSerializer.Deserialize<DesktopAppSettings>(json, JsonOptions);
                    if (loaded != null)
                    {
                        if (loaded.UserOffsetsDb == null || loaded.UserOffsetsDb.Length != 10)
                        {
                            loaded.UserOffsetsDb = new double[10];
                        }
                        loaded.DeviceBindings ??= new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                        loaded.AppBindings ??= new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                        EnsureDefaultAppBindings(loaded.AppBindings);
                        return loaded;
                    }
                }
            }
            catch
            {
                // Usar configuración predeterminada si el archivo está corrupto o inaccesible.
            }

            var defaults = new DesktopAppSettings();
            EnsureDefaultAppBindings(defaults.AppBindings);
            return defaults;
        }

        public static void SaveSettings(DesktopAppSettings settings)
        {
            try
            {
                string? dir = Path.GetDirectoryName(SettingsFilePath);
                if (!string.IsNullOrEmpty(dir))
                {
                    Directory.CreateDirectory(dir);
                }
                string json = JsonSerializer.Serialize(settings, JsonOptions);
                File.WriteAllText(SettingsFilePath, json, new UTF8Encoding(false));
            }
            catch
            {
                // Ignorar error de disco en entornos de solo lectura.
            }
        }

        private static void EnsureDefaultAppBindings(Dictionary<string, string> map)
        {
            if (map.Count > 0) return;
            map["zoom"] = "voice";
            map["teams"] = "voice";
            map["ms-teams"] = "voice";
            map["discord"] = "voice";
            map["meet"] = "voice";
            map["spotify"] = "music";
            map["vlc"] = "cinema";
            map["mpc-hc64"] = "cinema";
        }

        public static IReadOnlyList<SpeakerProfile> LoadSpeakers()
        {
            try
            {
                string externalPath = Path.Combine(AppContext.BaseDirectory, "speakers.json");
                if (File.Exists(externalPath))
                {
                    var parsed = JsonSerializer.Deserialize<SpeakerCatalogRoot>(
                        File.ReadAllText(externalPath, Encoding.UTF8),
                        JsonOptions);
                    if (parsed?.Speakers is { Count: > 0 })
                    {
                        return parsed.Speakers;
                    }
                }

                var asm = Assembly.GetExecutingAssembly();
                using Stream? stream = asm.GetManifestResourceStream("OpenSpeakerEQ.speakers.json");
                if (stream != null)
                {
                    var parsed = JsonSerializer.Deserialize<SpeakerCatalogRoot>(stream, JsonOptions);
                    if (parsed?.Speakers is { Count: > 0 })
                    {
                        return parsed.Speakers;
                    }
                }
            }
            catch
            {
                // Usar respaldo mínimo integrado si falla la lectura.
            }

            return new List<SpeakerProfile>
            {
                new SpeakerProfile
                {
                    Id = "cat-compact-passive-radiator",
                    ModelName = "Bocina portátil compacta con radiadores pasivos (genérica)",
                    Brand = "Genérica (Categoría Base)",
                    Category = "compact_portable",
                    IsGenericCategoryProfile = true,
                    ConfidenceLevel = "estimado",
                    Specs = new SpeakerSpecs
                    {
                        FreqMinHz = 100,
                        FreqMaxHz = 14000,
                        PowerRmsWatts = 6,
                        DriverType = "full_range",
                        EnclosureType = "passive_radiator_compact"
                    },
                    Notes = "Perfil base de protección física bajo 100 Hz."
                }
            };
        }

        public static DspResult CalculateDspProfile(SpeakerProfile? speaker, DspOptions? options)
        {
            var opts = options ?? new DspOptions();
            var specs = speaker?.Specs ?? new SpeakerSpecs();

            double fMin = Math.Clamp(specs.FreqMinHz > 0 ? specs.FreqMinHz : 100, 30, 300);
            double fMax = Math.Clamp(specs.FreqMaxHz > 0 ? specs.FreqMaxHz : 14000, 8000, 24000);
            double pRms = Math.Clamp(specs.PowerRmsWatts > 0 ? specs.PowerRmsWatts : 6, 1, 500);
            string driverType = string.IsNullOrEmpty(specs.DriverType) ? "full_range" : specs.DriverType;
            string enclosureType = string.IsNullOrEmpty(specs.EnclosureType) ? "passive_radiator_compact" : specs.EnclosureType;

            var preset = UsePresets.TryGetValue(opts.PresetId ?? "flat_target", out var foundPreset)
                ? foundPreset
                : UsePresets["flat_target"];
            bool isNightDialogue = string.Equals(preset.Id, "night-dialogue", StringComparison.OrdinalIgnoreCase);

            double kEnclosure = enclosureType switch
            {
                "passive_radiator_compact" => 1.00,
                "bass_reflex_plastic" => 0.95,
                "bass_reflex_plastic_large" => 0.90,
                _ => 1.00
            };

            int baseHpfHz = (int)Math.Round(fMin * kEnclosure, MidpointRounding.AwayFromZero);
            int hpfHz = isNightDialogue
                ? Math.Max(110, (int)Math.Round(fMin * 1.25, MidpointRounding.AwayFromZero))
                : baseHpfHz;

            double[] rawBase = new double[IsoBandsHz.Length];
            for (int i = 0; i < IsoBandsHz.Length; i++)
            {
                int freq = IsoBandsHz[i];
                if (freq < fMin)
                {
                    double octavesBelow = Math.Log2(fMin / freq);
                    rawBase[i] += Math.Clamp(-6.0 * octavesBelow, -12.0, 0.0);
                }
            }

            double targetPunchHz = 1.25 * fMin;
            int punchBandIndex = -1;
            double smallestDist = double.PositiveInfinity;
            for (int i = 0; i < IsoBandsHz.Length; i++)
            {
                int freq = IsoBandsHz[i];
                if (freq >= fMin)
                {
                    double dist = Math.Abs(freq - targetPunchHz);
                    if (dist < smallestDist)
                    {
                        smallestDist = dist;
                        punchBandIndex = i;
                    }
                }
            }

            if (punchBandIndex != -1)
            {
                double punchDb = Math.Clamp(1.5 + 0.08 * pRms, 0.0, 3.0);
                if (pRms < 10.0)
                {
                    punchDb = Math.Min(punchDb, 2.0);
                }
                rawBase[punchBandIndex] += punchDb;
            }

            int idx250 = Array.IndexOf(IsoBandsHz, 250);
            int idx500 = Array.IndexOf(IsoBandsHz, 500);
            if (enclosureType == "passive_radiator_compact" || enclosureType == "bass_reflex_plastic")
            {
                rawBase[idx250] -= 2.0;
                rawBase[idx500] -= 1.0;
            }
            else if (enclosureType == "bass_reflex_plastic_large")
            {
                rawBase[idx250] -= 1.5;
            }

            int idx2k = Array.IndexOf(IsoBandsHz, 2000);
            int idx4k = Array.IndexOf(IsoBandsHz, 4000);
            if (driverType == "full_range")
            {
                rawBase[idx2k] -= 1.5;
                rawBase[idx4k] -= 2.0;
            }
            else if (driverType == "2_way_woofer_tweeter")
            {
                rawBase[idx2k] -= 1.0;
                rawBase[idx4k] -= 2.5;
            }

            int idx8k = Array.IndexOf(IsoBandsHz, 8000);
            int idx16k = Array.IndexOf(IsoBandsHz, 16000);
            rawBase[idx8k] += fMax <= 15000 ? 2.0 : 1.0;
            rawBase[idx16k] += fMax >= 16000 ? 1.0 : 0.0;

            double[] baseGains = new double[10];
            if (speaker?.BaseEqGains != null && speaker.BaseEqGains.Count == 10)
            {
                for (int i = 0; i < 10; i++)
                {
                    baseGains[i] = Math.Clamp(RoundToHalfDb(speaker.BaseEqGains[i]), -5.0, 4.5);
                }
            }
            else
            {
                for (int i = 0; i < 10; i++)
                {
                    baseGains[i] = Math.Clamp(RoundToHalfDb(rawBase[i]), -12.0, 12.0);
                }
            }

            double[] userOffsets = opts.UserOffsetsDb is { Length: 10 } ? opts.UserOffsetsDb : new double[10];
            double[] finalGains = new double[10];
            for (int i = 0; i < 10; i++)
            {
                double combined = baseGains[i] + preset.Offsets[i] + userOffsets[i];
                finalGains[i] = Math.Clamp(RoundToHalfDb(combined), -12.0, 12.0);
            }

            int bassBoostPct = Math.Clamp(opts.BassBoostPct, 0, 100);
            int safeBassHz = (int)Math.Round(Math.Clamp(1.35 * fMin, 80.0, 160.0), MidpointRounding.AwayFromZero);
            double safeBassGainDb = RoundToHalfDb((bassBoostPct / 100.0) * 6.0);

            int vocalClarityPct = Math.Clamp(opts.VocalClarityPct, 0, 100);
            double vocalClarityBoostDb = RoundToHalfDb((vocalClarityPct / 100.0) * 4.5);
            double vocalClarityCutDb = RoundToHalfDb(-(vocalClarityPct / 100.0) * 1.5);

            int safeLoudnessPct = Math.Clamp(opts.SafeLoudnessPct, 0, 100);
            double safeLoudnessGainDb = RoundToHalfDb((safeLoudnessPct / 100.0) * 5.0);

            double bassShelfDb = Math.Clamp(opts.BassDb, -6.0, 6.0);
            double trebleShelfDb = Math.Clamp(opts.TrebleDb, -6.0, 6.0);

            double[] effectBandOffsets = new double[10];
            double[] combinedGains = new double[10];
            for (int i = 0; i < 10; i++)
            {
                int freq = IsoBandsHz[i];
                double delta = 0.0;
                if (safeBassGainDb > 0 && freq >= Math.Max(60.0, hpfHz * 0.8))
                {
                    delta += safeBassGainDb * BellWeight(freq, safeBassHz, 0.55);
                }
                if (vocalClarityPct > 0)
                {
                    delta += vocalClarityCutDb * BellWeight(freq, 250.0, 0.45);
                    delta += vocalClarityBoostDb * BellWeight(freq, 1750.0, 0.72);
                }
                effectBandOffsets[i] = RoundToHalfDb(delta);
                combinedGains[i] = Math.Clamp(RoundToHalfDb(finalGains[i] + effectBandOffsets[i]), -12.0, 12.0);
            }

            double maxBandBoost = Math.Max(0.0, finalGains.Max());
            if (safeBassGainDb > 0 || vocalClarityBoostDb > 0 || bassShelfDb > 0 || trebleShelfDb > 0)
            {
                int nearestIdx = 0;
                double minDist = double.PositiveInfinity;
                for (int i = 0; i < IsoBandsHz.Length; i++)
                {
                    double d = Math.Abs(IsoBandsHz[i] - safeBassHz);
                    if (d < minDist)
                    {
                        minDist = d;
                        nearestIdx = i;
                    }
                }

                double peakAtSafeBass = safeBassGainDb + Math.Max(0.0, finalGains[nearestIdx]) + Math.Max(0.0, bassShelfDb);
                double peakAtVocal = vocalClarityBoostDb + Math.Max(0.0, Math.Max(finalGains[5], finalGains[6]));
                double peakAtShelfLow = Math.Max(0.0, bassShelfDb) + Math.Max(0.0, Math.Max(finalGains[1], finalGains[2]));
                double peakAtShelfHigh = Math.Max(0.0, trebleShelfDb) + Math.Max(0.0, Math.Max(finalGains[8], finalGains[9]));

                maxBandBoost = new[]
                {
                    maxBandBoost,
                    combinedGains.Max(),
                    peakAtSafeBass,
                    peakAtVocal,
                    peakAtShelfLow,
                    peakAtShelfHigh
                }.Max();
            }

            double preGainDb = -RoundToHalfDb(maxBandBoost + 1.0);

            double limiterThresholdDb = -1.0;
            if (pRms <= 10.0) limiterThresholdDb = -3.0;
            else if (pRms <= 40.0) limiterThresholdDb = -2.0;
            if (isNightDialogue) limiterThresholdDb = Math.Min(limiterThresholdDb, -3.0);

            double baseCompRatio = Math.Round(1.0 + (safeLoudnessPct / 100.0) * 1.8, 2);

            return new DspResult
            {
                BandsHz = IsoBandsHz,
                QFactor = 1.414,
                HpfHz = hpfHz,
                BaseGains = baseGains,
                PresetId = preset.Id,
                NightMode = isNightDialogue,
                FinalGains = finalGains,
                CombinedGains = combinedGains,
                SafeBassHz = safeBassHz,
                SafeBassGainDb = safeBassGainDb,
                VocalClarityPct = vocalClarityPct,
                VocalClarityBoostDb = vocalClarityBoostDb,
                VocalClarityCutDb = vocalClarityCutDb,
                SafeLoudnessPct = safeLoudnessPct,
                SafeLoudnessGainDb = safeLoudnessGainDb,
                CompressorEnabled = isNightDialogue || safeLoudnessPct > 0,
                CompressorThresholdDb = isNightDialogue ? -24.0 : -22.0,
                CompressorRatio = isNightDialogue ? Math.Max(1.8, baseCompRatio) : baseCompRatio,
                PreGainDb = preGainDb,
                LimiterThresholdDb = limiterThresholdDb
            };
        }

        public static string GenerateEqualizerApoConfig(SpeakerProfile? speaker, DspResult dsp, DspOptions? options)
        {
            var opts = options ?? new DspOptions();
            string spkName = speaker?.ModelName ?? "Bocina genérica";
            string presetId = dsp.PresetId;
            var ic = CultureInfo.InvariantCulture;

            var sb = new StringBuilder();
            sb.AppendLine("# OpenSpeaker EQ - Configuración para Equalizer APO (Windows)");
            sb.AppendLine($"# Bocina: {spkName}");
            sb.AppendLine($"# Preset: {presetId} | Nivel: {speaker?.ConfidenceLevel ?? "estimado"} | PMPO ignorado (solo RMS)");
            sb.AppendLine();

            if (opts.Bypassed)
            {
                sb.AppendLine("# Estado: Bypass A/B activo (audio sin procesar)");
                sb.AppendLine("Preamp: 0 dB");
                sb.AppendLine();
                return sb.ToString();
            }

            sb.AppendLine("# Pre-Ganancia automática anti-clipping");
            sb.AppendLine($"Preamp: {dsp.PreGainDb.ToString("0.0", ic)} dB");
            sb.AppendLine();

            if (opts.HpfEnabled && dsp.HpfHz > 0)
            {
                sb.AppendLine("# Filtro Paso Alto protector 24 dB/oct (2x Butterworth Q=0.707)");
                sb.AppendLine($"Filter: ON HPQ Fc {dsp.HpfHz.ToString(ic)} Hz Q 0.707");
                sb.AppendLine($"Filter: ON HPQ Fc {dsp.HpfHz.ToString(ic)} Hz Q 0.707");
                sb.AppendLine();
            }

            sb.AppendLine("# Ecualizador de 10 bandas ISO (Q=1.414)");
            for (int i = 0; i < dsp.BandsHz.Length; i++)
            {
                sb.AppendLine($"Filter: ON PK Fc {dsp.BandsHz[i].ToString(ic)} Hz Gain {dsp.FinalGains[i].ToString("0.0", ic)} dB Q 1.414");
            }

            if (Math.Abs(dsp.SafeBassGainDb) >= 0.1)
            {
                sb.AppendLine();
                sb.AppendLine("# Refuerzo de Bajos Seguro (dinámico sobre fMin)");
                sb.AppendLine($"Filter: ON PK Fc {dsp.SafeBassHz.ToString(ic)} Hz Gain {dsp.SafeBassGainDb.ToString("0.0", ic)} dB Q 1.050");
            }

            if (dsp.VocalClarityPct > 0)
            {
                sb.AppendLine();
                sb.AppendLine("# Claridad Vocal");
                if (Math.Abs(dsp.VocalClarityCutDb) >= 0.1)
                {
                    sb.AppendLine($"Filter: ON PK Fc 250 Hz Gain {dsp.VocalClarityCutDb.ToString("0.0", ic)} dB Q 1.400");
                }
                if (Math.Abs(dsp.VocalClarityBoostDb) >= 0.1)
                {
                    sb.AppendLine($"Filter: ON PK Fc 1750 Hz Gain {dsp.VocalClarityBoostDb.ToString("0.0", ic)} dB Q 0.850");
                }
            }

            if (Math.Abs(opts.BassDb) >= 0.1 || Math.Abs(opts.TrebleDb) >= 0.1)
            {
                sb.AppendLine();
                sb.AppendLine("# Ajuste fino de tono (Shelves)");
                if (Math.Abs(opts.BassDb) >= 0.1)
                {
                    sb.AppendLine($"Filter: ON LSC Fc 140 Hz Gain {opts.BassDb.ToString("0.0", ic)} dB");
                }
                if (Math.Abs(opts.TrebleDb) >= 0.1)
                {
                    sb.AppendLine($"Filter: ON HSC Fc 6000 Hz Gain {opts.TrebleDb.ToString("0.0", ic)} dB");
                }
            }

            if (dsp.SafeLoudnessGainDb >= 0.1)
            {
                sb.AppendLine();
                sb.AppendLine($"# Volumen Seguro / Modo Noche: compensación +{dsp.SafeLoudnessGainDb.ToString("0.0", ic)} dB protegida por techo {dsp.LimiterThresholdDb.ToString("0.0", ic)} dB");
                sb.AppendLine($"Preamp: {(dsp.PreGainDb + Math.Min(2.0, dsp.SafeLoudnessGainDb * 0.4)).ToString("0.0", ic)} dB");
            }

            sb.AppendLine();
            return sb.ToString();
        }

        public ApoIntegrationStatus GetApoStatus()
        {
            bool installed = Directory.Exists(ApoConfigDir);
            bool linked = false;
            bool canWrite = false;

            if (installed && File.Exists(MainConfigPath))
            {
                try
                {
                    string mainContent = File.ReadAllText(MainConfigPath, Encoding.UTF8);
                    linked = mainContent.IndexOf("Include: openspeaker_eq.txt", StringComparison.OrdinalIgnoreCase) >= 0;
                }
                catch
                {
                    linked = false;
                }
            }

            if (installed && File.Exists(OpenEqFilePath))
            {
                try
                {
                    using var fs = new FileStream(OpenEqFilePath, FileMode.Open, FileAccess.Write, FileShare.ReadWrite);
                    canWrite = true;
                }
                catch
                {
                    canWrite = false;
                }
            }

            string summary;
            if (!installed)
            {
                summary = "Equalizer APO no detectado en C:\\Program Files\\EqualizerAPO\\config";
            }
            else if (!linked || !canWrite)
            {
                summary = "Equalizer APO instalado — falta vincular config.txt en 1 clic";
            }
            else
            {
                summary = "Vinculado en vivo con Equalizer APO (escritura instantánea activa)";
            }

            return new ApoIntegrationStatus
            {
                IsInstalled = installed,
                ConfigDir = ApoConfigDir,
                MainConfigPath = MainConfigPath,
                OpenEqFilePath = OpenEqFilePath,
                IsLinkedInConfig = linked,
                CanWriteDirectly = canWrite,
                SummaryText = summary
            };
        }

        public bool WriteConfigNow(string content, out string statusMessage)
        {
            try
            {
                if (!Directory.Exists(ApoConfigDir))
                {
                    statusMessage = "Equalizer APO no encontrado.";
                    return false;
                }

                File.WriteAllText(OpenEqFilePath, content, new UTF8Encoding(false));
                statusMessage = $"Sincronizado en vivo ({DateTime.Now:HH:mm:ss})";
                return true;
            }
            catch (UnauthorizedAccessException)
            {
                statusMessage = "Falta permiso de escritura en openspeaker_eq.txt. Usa 'Vincular con Windows (1 clic)'.";
                return false;
            }
            catch (Exception ex)
            {
                statusMessage = $"Error al escribir en Equalizer APO: {ex.Message}";
                return false;
            }
        }

        public void ScheduleLiveWrite(SpeakerProfile? speaker, DspResult dsp, DspOptions options, Action<bool, string>? onCompleted = null)
        {
            string content = GenerateEqualizerApoConfig(speaker, dsp, options);
            lock (_syncLock)
            {
                if (_disposed) return;
                _pendingContent = content;
                _pendingCallback = onCompleted;

                _debounceTimer ??= new System.Threading.Timer(_ => FlushPendingWrite(), null, Timeout.Infinite, Timeout.Infinite);
                _debounceTimer.Change(30, Timeout.Infinite);
            }
        }

        private void FlushPendingWrite()
        {
            string? content;
            Action<bool, string>? callback;
            lock (_syncLock)
            {
                if (_disposed || _pendingContent == null) return;
                content = _pendingContent;
                callback = _pendingCallback;
                _pendingContent = null;
            }

            bool ok = WriteConfigNow(content, out string msg);
            callback?.Invoke(ok, msg);
        }

        public static bool LinkWithAdminElevation(out string message)
        {
            try
            {
                string? exePath = Environment.ProcessPath;
                if (string.IsNullOrWhiteSpace(exePath))
                {
                    message = "No se pudo localizar el ejecutable actual.";
                    return false;
                }

                var psi = new ProcessStartInfo
                {
                    FileName = exePath,
                    Arguments = "--link-apo",
                    UseShellExecute = true,
                    Verb = "runas",
                    WindowStyle = ProcessWindowStyle.Hidden
                };

                using Process? proc = Process.Start(psi);
                if (proc == null)
                {
                    message = "No se inició el asistente de vinculación.";
                    return false;
                }

                proc.WaitForExit(15000);
                if (proc.ExitCode == 0)
                {
                    message = "Equalizer APO vinculado correctamente con Windows.";
                    return true;
                }

                string statusPath = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                    "OpenSpeakerEQ",
                    "apo_link_result.txt");
                if (File.Exists(statusPath))
                {
                    string raw = File.ReadAllText(statusPath).Trim();
                    int sep = raw.IndexOf('|');
                    message = sep >= 0 ? raw[(sep + 1)..] : raw;
                    return false;
                }

                message = "No se pudo completar la vinculación con Equalizer APO.";
                return false;
            }
            catch (System.ComponentModel.Win32Exception ex) when (ex.NativeErrorCode == 1223)
            {
                message = "Permiso UAC cancelado por el usuario.";
                return false;
            }
            catch (Exception ex)
            {
                message = $"Error al elevar permisos: {ex.Message}";
                return false;
            }
        }

        public static bool ExecuteElevatedLink(out string message)
        {
            const string apoDir = DefaultApoConfigDir;
            string mainConfig = Path.Combine(apoDir, "config.txt");
            string backupConfig = Path.Combine(apoDir, "config.txt.bak");
            string openEq = Path.Combine(apoDir, "openspeaker_eq.txt");

            try
            {
                if (!Directory.Exists(apoDir))
                {
                    message = $"No se encontró Equalizer APO en {apoDir}.";
                    return false;
                }

                var utf8NoBom = new UTF8Encoding(false);
                if (!File.Exists(mainConfig))
                {
                    File.WriteAllText(mainConfig, "# Configuracion principal de Equalizer APO" + Environment.NewLine, utf8NoBom);
                }

                if (!File.Exists(backupConfig))
                {
                    File.Copy(mainConfig, backupConfig, overwrite: false);
                }

                if (!File.Exists(openEq))
                {
                    File.WriteAllText(
                        openEq,
                        "# OpenSpeaker EQ - Archivo vinculado en tiempo real" + Environment.NewLine + "Preamp: 0 dB" + Environment.NewLine,
                        utf8NoBom);
                }

                string existingMain = File.ReadAllText(mainConfig, Encoding.UTF8);
                if (existingMain.IndexOf("Include: openspeaker_eq.txt", StringComparison.OrdinalIgnoreCase) < 0)
                {
                    string addition = Environment.NewLine + "# OpenSpeaker EQ - Inclusion automatica" + Environment.NewLine + "Include: openspeaker_eq.txt" + Environment.NewLine;
                    File.AppendAllText(mainConfig, addition, utf8NoBom);
                }

                // Permitir escritura directa sin UAC solo sobre openspeaker_eq.txt para actualizaciones en vivo (<50 ms).
                var fileInfo = new FileInfo(openEq);
                FileSecurity security = fileInfo.GetAccessControl();
                var usersSid = new SecurityIdentifier(WellKnownSidType.BuiltinUsersSid, null);
                security.AddAccessRule(new FileSystemAccessRule(
                    usersSid,
                    FileSystemRights.Modify,
                    AccessControlType.Allow));
                fileInfo.SetAccessControl(security);

                message = "Vinculación completada y respaldo config.txt.bak verificado.";
                return true;
            }
            catch (Exception ex)
            {
                message = $"Fallo en vinculación: {ex.Message}";
                return false;
            }
        }

        private static double RoundToHalfDb(double value) => Math.Round(value * 2.0, MidpointRounding.AwayFromZero) / 2.0;

        private static double BellWeight(double freqHz, double centerHz, double sigmaOctaves)
        {
            double octDist = Math.Log2(Math.Max(1.0, freqHz) / Math.Max(1.0, centerHz));
            return Math.Exp(-0.5 * Math.Pow(octDist / sigmaOctaves, 2.0));
        }

        public void Dispose()
        {
            lock (_syncLock)
            {
                if (_disposed) return;
                _disposed = true;
                _debounceTimer?.Dispose();
                _debounceTimer = null;
            }
        }
    }
}
