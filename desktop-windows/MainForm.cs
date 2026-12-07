using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Globalization;
using System.Linq;
using System.Threading;
using System.Windows.Forms;

namespace OpenSpeakerEQ
{
    public sealed class MainForm : Form
    {
        private static readonly Color BgRoot = Color.FromArgb(11, 17, 32);
        private static readonly Color BgCard = Color.FromArgb(20, 29, 47);
        private static readonly Color BgInput = Color.FromArgb(15, 23, 42);
        private static readonly Color BorderSubtle = Color.FromArgb(43, 57, 84);
        private static readonly Color TextPrimary = Color.FromArgb(241, 245, 249);
        private static readonly Color TextMuted = Color.FromArgb(148, 163, 184);
        private static readonly Color AccentCyan = Color.FromArgb(56, 189, 248);
        private static readonly Color ActiveGreen = Color.FromArgb(34, 197, 94);
        private static readonly Color WarnAmber = Color.FromArgb(245, 158, 11);
        private static readonly Color DangerRed = Color.FromArgb(239, 68, 68);

        private readonly EqualizerApoBridge _apoBridge = new();
        private readonly WindowsAudioManager _audioManager = new();
        private readonly SystemTrayController _trayController = new();
        private readonly EventWaitHandle _showSignal;
        private readonly bool _startMinimized;

        private readonly IReadOnlyList<SpeakerProfile> _allSpeakers;
        private readonly DesktopAppSettings _settings;
        private readonly Dictionary<string, Button> _presetButtons = new(StringComparer.OrdinalIgnoreCase);
        private readonly TrackBar[] _bandSliders = new TrackBar[10];
        private readonly Label[] _bandValueLabels = new Label[10];

        private List<SpeakerProfile> _filteredSpeakers = new();
        private SpeakerProfile _selectedSpeaker;
        private DspResult _currentDsp;
        private AudioTelemetrySnapshot _latestTelemetry = new()
        {
            SpectrumBars = new float[24],
            RmsDb = -90.0,
            PeakDb = -90.0
        };

        private bool _isUpdatingUi;
        private bool _forceExit;
        private string? _activeAutoAppMatched;
        private RegisteredWaitHandle? _showWaitRegistration;

        private Label _statusBadgeLabel = null!;
        private Label _apoStatusLabel = null!;
        private Button _linkApoButton = null!;
        private Button _installApoButton = null!;
        private Button _bypassButton = null!;

        private TextBox _searchBox = null!;
        private ComboBox _speakerCombo = null!;
        private Label _speakerMetaLabel = null!;
        private Label _speakerNotesLabel = null!;

        private ComboBox _deviceCombo = null!;
        private Button _bindDeviceButton = null!;
        private CheckBox _autoDeviceCheck = null!;

        private Label _activeAppsLabel = null!;
        private CheckBox _autoAppCheck = null!;
        private ComboBox _appProcessCombo = null!;
        private ComboBox _appPresetCombo = null!;
        private Button _saveAppRuleButton = null!;

        private TrackBar _bassBoostSlider = null!;
        private Label _bassBoostLabel = null!;
        private TrackBar _vocalClaritySlider = null!;
        private Label _vocalClarityLabel = null!;
        private TrackBar _safeLoudnessSlider = null!;
        private Label _safeLoudnessLabel = null!;

        private CheckBox _hpfCheck = null!;
        private CheckBox _limiterCheck = null!;
        private Label _preGainReadoutLabel = null!;
        private Label _meterReadoutLabel = null!;
        private Label _clipLedLabel = null!;
        private CheckBox _minimizeToTrayCheck = null!;
        private CheckBox _autoStartCheck = null!;

        private BufferedCanvasPanel _spectrumPanel = null!;

        public MainForm(bool startMinimized, EventWaitHandle showSignal)
        {
            _startMinimized = startMinimized;
            _showSignal = showSignal;

            _allSpeakers = EqualizerApoBridge.LoadSpeakers();
            _settings = EqualizerApoBridge.LoadSettings();
            _selectedSpeaker = _allSpeakers.FirstOrDefault(s =>
                string.Equals(s.Id, _settings.SpeakerId, StringComparison.OrdinalIgnoreCase)) ?? _allSpeakers[0];
            _currentDsp = EqualizerApoBridge.CalculateDspProfile(_selectedSpeaker, BuildOptionsFromSettings());

            InitializeWindow();
            BuildLayout();
            WireEvents();

            RefreshApoBanner();
            RefreshDevicesList();
            PopulateSpeakersCombo(preserveSelection: true);
            SyncUiFromSettingsAndRecalculate(writeLive: true);

            _audioManager.Start();

            _showWaitRegistration = ThreadPool.RegisterWaitForSingleObject(
                _showSignal,
                (_, timedOut) =>
                {
                    if (!timedOut && !IsDisposed)
                    {
                        BeginInvoke(RestoreFromTray);
                    }
                },
                null,
                Timeout.Infinite,
                false);
        }

        private void InitializeWindow()
        {
            Text = "OpenSpeaker EQ — Desktop Audio DSP (Windows)";
            MinimumSize = new Size(1020, 720);
            ClientSize = new Size(1120, 770);
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = BgRoot;
            ForeColor = TextPrimary;
            Font = new Font("Segoe UI", 9f, FontStyle.Regular);
            Icon = _trayController.GetAppIcon() ?? SystemIcons.Application;
        }

        private void BuildLayout()
        {
            var rootTable = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                Padding = new Padding(12),
                ColumnCount = 1,
                RowCount = 4,
                BackColor = BgRoot
            };
            rootTable.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            rootTable.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            rootTable.RowStyles.Add(new RowStyle(SizeType.Percent, 54f));
            rootTable.RowStyles.Add(new RowStyle(SizeType.Percent, 46f));

            rootTable.Controls.Add(BuildHeaderCard(), 0, 0);
            rootTable.Controls.Add(BuildHardwareAndSpeakerCard(), 0, 1);
            rootTable.Controls.Add(BuildVisualAndEffectsRow(), 0, 2);
            rootTable.Controls.Add(BuildTenBandEqAndSystemRow(), 0, 3);

            Controls.Add(rootTable);
        }

        private Panel BuildHeaderCard()
        {
            var card = CreateCardPanel(new Padding(12, 10, 12, 10));
            card.Margin = new Padding(0, 0, 0, 8);

            var layout = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 5,
                RowCount = 1,
                AutoSize = true
            };
            layout.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));
            layout.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            layout.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            layout.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));

            var titleStack = new FlowLayoutPanel
            {
                FlowDirection = FlowDirection.TopDown,
                AutoSize = true,
                WrapContents = false,
                Margin = new Padding(0, 0, 16, 0)
            };
            var titleLbl = new Label
            {
                Text = "OpenSpeaker EQ · Windows Audio Engine",
                Font = new Font("Segoe UI", 12.5f, FontStyle.Bold),
                ForeColor = TextPrimary,
                AutoSize = true
            };
            _apoStatusLabel = new Label
            {
                Text = "Verificando Equalizer APO...",
                Font = new Font("Segoe UI", 8.5f, FontStyle.Regular),
                ForeColor = TextMuted,
                AutoSize = true
            };
            titleStack.Controls.Add(titleLbl);
            titleStack.Controls.Add(_apoStatusLabel);

            _statusBadgeLabel = new Label
            {
                Text = "EQ ACTIVO",
                Font = new Font("Segoe UI", 9f, FontStyle.Bold),
                ForeColor = BgRoot,
                BackColor = ActiveGreen,
                AutoSize = true,
                Padding = new Padding(10, 5, 10, 5),
                Margin = new Padding(4, 7, 8, 0)
            };

            _installApoButton = CreateStyledButton("Descargar Equalizer APO", BorderSubtle, TextPrimary);
            _installApoButton.Visible = false;
            _installApoButton.Click += (_, _) =>
            {
                try
                {
                    Process.Start(new ProcessStartInfo
                    {
                        FileName = EqualizerApoBridge.EqualizerApoDownloadUrl,
                        UseShellExecute = true
                    });
                }
                catch
                {
                    // Ignorar si no hay navegador predeterminado.
                }
            };

            _linkApoButton = CreateStyledButton("Vincular con Windows (1 clic)", AccentCyan, BgRoot);
            _linkApoButton.Click += OnLinkApoClicked;

            _bypassButton = CreateStyledButton("Comparar A/B (Ctrl+Alt+B)", Color.FromArgb(30, 41, 59), TextPrimary);
            _bypassButton.Click += (_, _) => ToggleBypass();

            layout.Controls.Add(titleStack, 0, 0);
            layout.Controls.Add(_statusBadgeLabel, 1, 0);
            layout.Controls.Add(_installApoButton, 2, 0);
            layout.Controls.Add(_linkApoButton, 3, 0);
            layout.Controls.Add(_bypassButton, 4, 0);

            card.Controls.Add(layout);
            return card;
        }

        private Panel BuildHardwareAndSpeakerCard()
        {
            var grid = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 2,
                RowCount = 1,
                AutoSize = true,
                Margin = new Padding(0, 0, 0, 8)
            };
            grid.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 52f));
            grid.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 48f));

            // Izquierda: Selector de bocina y nota acústica
            var speakerCard = CreateCardPanel(new Padding(12));
            speakerCard.Margin = new Padding(0, 0, 6, 0);

            var spkLayout = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 2,
                RowCount = 4,
                AutoSize = true
            };
            spkLayout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 36f));
            spkLayout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 64f));

            var spkHeader = new Label
            {
                Text = "PERFIL DE ALTAVOZ Y PROTECCIÓN FÍSICA",
                Font = new Font("Segoe UI", 8.5f, FontStyle.Bold),
                ForeColor = AccentCyan,
                AutoSize = true
            };
            spkLayout.SetColumnSpan(spkHeader, 2);
            spkLayout.Controls.Add(spkHeader, 0, 0);

            _searchBox = new TextBox
            {
                Dock = DockStyle.Fill,
                BackColor = BgInput,
                ForeColor = TextPrimary,
                BorderStyle = BorderStyle.FixedSingle,
                PlaceholderText = "Buscar modelo, alias o BT..."
            };
            _speakerCombo = new ComboBox
            {
                Dock = DockStyle.Fill,
                DropDownStyle = ComboBoxStyle.DropDownList,
                BackColor = BgInput,
                ForeColor = TextPrimary,
                FlatStyle = FlatStyle.Flat
            };
            spkLayout.Controls.Add(_searchBox, 0, 1);
            spkLayout.Controls.Add(_speakerCombo, 1, 1);

            _speakerMetaLabel = new Label
            {
                Text = "Nivel: estimado · HPF 100 Hz",
                Font = new Font("Segoe UI", 8.5f, FontStyle.Bold),
                ForeColor = WarnAmber,
                AutoSize = true,
                Margin = new Padding(0, 6, 0, 2)
            };
            spkLayout.SetColumnSpan(_speakerMetaLabel, 2);
            spkLayout.Controls.Add(_speakerMetaLabel, 0, 2);

            _speakerNotesLabel = new Label
            {
                Text = string.Empty,
                Font = new Font("Segoe UI", 8.2f, FontStyle.Regular),
                ForeColor = TextMuted,
                AutoSize = true,
                MaximumSize = new Size(520, 44)
            };
            spkLayout.SetColumnSpan(_speakerNotesLabel, 2);
            spkLayout.Controls.Add(_speakerNotesLabel, 0, 3);
            speakerCard.Controls.Add(spkLayout);

            // Derecha: Detección automática de dispositivo Windows + Reglas por App
            var autoCard = CreateCardPanel(new Padding(12));
            autoCard.Margin = new Padding(6, 0, 0, 0);

            var autoLayout = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 3,
                RowCount = 4,
                AutoSize = true
            };
            autoLayout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 58f));
            autoLayout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 22f));
            autoLayout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 20f));

            var autoHeader = new Label
            {
                Text = "DETECCIÓN WASAPI (SALIDA Y APLICACIONES ACTIVAS)",
                Font = new Font("Segoe UI", 8.5f, FontStyle.Bold),
                ForeColor = AccentCyan,
                AutoSize = true
            };
            autoLayout.SetColumnSpan(autoHeader, 3);
            autoLayout.Controls.Add(autoHeader, 0, 0);

            _deviceCombo = new ComboBox
            {
                Dock = DockStyle.Fill,
                DropDownStyle = ComboBoxStyle.DropDownList,
                BackColor = BgInput,
                ForeColor = TextPrimary,
                FlatStyle = FlatStyle.Flat
            };
            _bindDeviceButton = CreateStyledButton("Asignar Bocina", Color.FromArgb(30, 41, 59), AccentCyan);
            _bindDeviceButton.Dock = DockStyle.Fill;
            _autoDeviceCheck = new CheckBox
            {
                Text = "Auto-Dispositivo",
                Checked = _settings.AutoSwitchByDevice,
                ForeColor = TextPrimary,
                AutoSize = true,
                Margin = new Padding(6, 4, 0, 0)
            };
            autoLayout.Controls.Add(_deviceCombo, 0, 1);
            autoLayout.Controls.Add(_bindDeviceButton, 1, 1);
            autoLayout.Controls.Add(_autoDeviceCheck, 2, 1);

            _activeAppsLabel = new Label
            {
                Text = "Apps con audio ahora: esperando reproducción...",
                Font = new Font("Segoe UI", 8.3f, FontStyle.Regular),
                ForeColor = TextMuted,
                AutoSize = true,
                Margin = new Padding(0, 6, 0, 4)
            };
            autoLayout.SetColumnSpan(_activeAppsLabel, 2);
            _autoAppCheck = new CheckBox
            {
                Text = "Auto-App",
                Checked = _settings.AutoSwitchByApp,
                ForeColor = TextPrimary,
                AutoSize = true,
                Margin = new Padding(6, 5, 0, 0)
            };
            autoLayout.Controls.Add(_activeAppsLabel, 0, 2);
            autoLayout.Controls.Add(_autoAppCheck, 2, 2);

            _appProcessCombo = new ComboBox
            {
                Dock = DockStyle.Fill,
                DropDownStyle = ComboBoxStyle.DropDown,
                BackColor = BgInput,
                ForeColor = TextPrimary,
                FlatStyle = FlatStyle.Flat,
                Text = "spotify"
            };
            _appProcessCombo.Items.AddRange(new object[] { "spotify", "zoom", "teams", "discord", "vlc", "chrome", "msedge", "firefox" });

            _appPresetCombo = new ComboBox
            {
                Dock = DockStyle.Fill,
                DropDownStyle = ComboBoxStyle.DropDownList,
                BackColor = BgInput,
                ForeColor = TextPrimary,
                FlatStyle = FlatStyle.Flat
            };
            foreach (var preset in EqualizerApoBridge.UsePresets.Values)
            {
                _appPresetCombo.Items.Add(new ComboPresetItem(preset.Id, preset.Label));
            }
            if (_appPresetCombo.Items.Count > 1) _appPresetCombo.SelectedIndex = 1;

            _saveAppRuleButton = CreateStyledButton("Guardar Regla", Color.FromArgb(30, 41, 59), TextPrimary);
            _saveAppRuleButton.Dock = DockStyle.Fill;

            autoLayout.Controls.Add(_appProcessCombo, 0, 3);
            autoLayout.Controls.Add(_appPresetCombo, 1, 3);
            autoLayout.Controls.Add(_saveAppRuleButton, 2, 3);

            autoCard.Controls.Add(autoLayout);

            grid.Controls.Add(speakerCard, 0, 0);
            grid.Controls.Add(autoCard, 1, 0);
            return grid;
        }

        private Panel BuildVisualAndEffectsRow()
        {
            var row = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 2,
                RowCount = 1,
                Margin = new Padding(0, 0, 0, 8)
            };
            row.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 58f));
            row.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 42f));

            // Panel izquierdo: Analizador de espectro en vivo + Curva DSP + Vúmetro + Clipping LED
            var visualCard = CreateCardPanel(new Padding(10));
            visualCard.Margin = new Padding(0, 0, 6, 0);

            var visTable = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 3,
                RowCount = 2
            };
            visTable.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 50f));
            visTable.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 35f));
            visTable.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            visTable.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            visTable.RowStyles.Add(new RowStyle(SizeType.Percent, 100f));

            var visTitle = new Label
            {
                Text = "ESPECTRO EN VIVO (WASAPI LOOPBACK) + CURVA DSP",
                Font = new Font("Segoe UI", 8.5f, FontStyle.Bold),
                ForeColor = AccentCyan,
                AutoSize = true
            };
            _meterReadoutLabel = new Label
            {
                Text = "RMS: -90.0 dB · Pico: -90.0 dB",
                Font = new Font("Consolas", 8.5f, FontStyle.Regular),
                ForeColor = TextMuted,
                AutoSize = true,
                TextAlign = ContentAlignment.MiddleRight
            };
            _clipLedLabel = new Label
            {
                Text = "● LIMPIO",
                Font = new Font("Segoe UI", 8.2f, FontStyle.Bold),
                ForeColor = ActiveGreen,
                AutoSize = true,
                Margin = new Padding(8, 0, 0, 0)
            };

            _spectrumPanel = new BufferedCanvasPanel
            {
                Dock = DockStyle.Fill,
                BackColor = Color.FromArgb(9, 14, 26),
                Margin = new Padding(0, 6, 0, 0)
            };
            _spectrumPanel.Paint += OnPaintSpectrumAndCurve;
            visTable.SetColumnSpan(_spectrumPanel, 3);

            visTable.Controls.Add(visTitle, 0, 0);
            visTable.Controls.Add(_meterReadoutLabel, 1, 0);
            visTable.Controls.Add(_clipLedLabel, 2, 0);
            visTable.Controls.Add(_spectrumPanel, 0, 1);
            visualCard.Controls.Add(visTable);

            // Panel derecho: Escenas rápidas + Controles esenciales
            var fxCard = CreateCardPanel(new Padding(12));
            fxCard.Margin = new Padding(6, 0, 0, 0);

            var fxLayout = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 1,
                RowCount = 5
            };
            fxLayout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            fxLayout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            fxLayout.RowStyles.Add(new RowStyle(SizeType.Percent, 33f));
            fxLayout.RowStyles.Add(new RowStyle(SizeType.Percent, 33f));
            fxLayout.RowStyles.Add(new RowStyle(SizeType.Percent, 34f));

            var sceneHeader = new Label
            {
                Text = "ESCENAS ACÚSTICAS Y CONTROLES INTELIGENTES",
                Font = new Font("Segoe UI", 8.5f, FontStyle.Bold),
                ForeColor = AccentCyan,
                AutoSize = true
            };
            fxLayout.Controls.Add(sceneHeader, 0, 0);

            var presetFlow = new FlowLayoutPanel
            {
                Dock = DockStyle.Fill,
                AutoSize = true,
                WrapContents = true,
                Margin = new Padding(0, 6, 0, 6)
            };
            foreach (var preset in EqualizerApoBridge.UsePresets.Values)
            {
                var btn = CreateStyledButton(preset.Label, BgInput, TextPrimary);
                btn.Margin = new Padding(0, 0, 6, 6);
                string pid = preset.Id;
                btn.Click += (_, _) => SelectPreset(pid);
                _presetButtons[pid] = btn;
                presetFlow.Controls.Add(btn);
            }
            fxLayout.Controls.Add(presetFlow, 0, 1);

            fxLayout.Controls.Add(BuildEffectSliderRow("Refuerzo de Bajos Seguro (Ctrl+Alt+↑/↓)", out _bassBoostSlider, out _bassBoostLabel), 0, 2);
            fxLayout.Controls.Add(BuildEffectSliderRow("Claridad Vocal (Diálogos)", out _vocalClaritySlider, out _vocalClarityLabel), 0, 3);
            fxLayout.Controls.Add(BuildEffectSliderRow("Volumen Seguro (Dinámica)", out _safeLoudnessSlider, out _safeLoudnessLabel), 0, 4);

            fxCard.Controls.Add(fxLayout);

            row.Controls.Add(visualCard, 0, 0);
            row.Controls.Add(fxCard, 1, 0);
            return row;
        }

        private Panel BuildTenBandEqAndSystemRow()
        {
            var card = CreateCardPanel(new Padding(12));

            var layout = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 1,
                RowCount = 3
            };
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100f));
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));

            // Fila superior: Título EQ + Pre-Ganancia + Protecciones
            var topBar = new FlowLayoutPanel
            {
                Dock = DockStyle.Fill,
                AutoSize = true,
                WrapContents = true
            };

            var eqTitle = new Label
            {
                Text = "ECUALIZADOR 10 BANDAS ISO (AJUSTE FINO)",
                Font = new Font("Segoe UI", 8.5f, FontStyle.Bold),
                ForeColor = AccentCyan,
                AutoSize = true,
                Margin = new Padding(0, 4, 16, 0)
            };

            _preGainReadoutLabel = new Label
            {
                Text = "Pre-Ganancia Segura: -3.0 dB · HPF: 100 Hz",
                Font = new Font("Consolas", 8.8f, FontStyle.Bold),
                ForeColor = ActiveGreen,
                AutoSize = true,
                Margin = new Padding(0, 4, 16, 0)
            };

            _hpfCheck = new CheckBox
            {
                Text = "HPF Protector 24 dB/oct",
                Checked = true,
                ForeColor = TextPrimary,
                AutoSize = true,
                Margin = new Padding(0, 2, 12, 0)
            };
            _limiterCheck = new CheckBox
            {
                Text = "Techo Limitador",
                Checked = true,
                ForeColor = TextPrimary,
                AutoSize = true,
                Margin = new Padding(0, 2, 12, 0)
            };

            var resetBtn = CreateStyledButton("Restablecer Curva", Color.FromArgb(30, 41, 59), TextPrimary);
            resetBtn.Padding = new Padding(8, 2, 8, 2);
            resetBtn.Click += (_, _) =>
            {
                Array.Clear(_settings.UserOffsetsDb, 0, 10);
                _settings.BassBoostPct = 0;
                _settings.VocalClarityPct = 0;
                _settings.SafeLoudnessPct = 0;
                _settings.PresetId = "flat_target";
                SyncUiFromSettingsAndRecalculate(writeLive: true);
            };

            topBar.Controls.Add(eqTitle);
            topBar.Controls.Add(_preGainReadoutLabel);
            topBar.Controls.Add(_hpfCheck);
            topBar.Controls.Add(_limiterCheck);
            topBar.Controls.Add(resetBtn);
            layout.Controls.Add(topBar, 0, 0);

            // Fila central: 10 TrackBars verticales
            var bandsGrid = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 10,
                RowCount = 1,
                Margin = new Padding(0, 6, 0, 4)
            };
            for (int i = 0; i < 10; i++)
            {
                bandsGrid.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 10f));
                bandsGrid.Controls.Add(BuildSingleBandColumn(i, EqualizerApoBridge.IsoBandsHz[i]), i, 0);
            }
            layout.Controls.Add(bandsGrid, 0, 1);

            // Pie: Sistema, Bandeja y Atajos
            var footerBar = new FlowLayoutPanel
            {
                Dock = DockStyle.Fill,
                AutoSize = true,
                WrapContents = true
            };

            _minimizeToTrayCheck = new CheckBox
            {
                Text = "Minimizar a la bandeja del sistema al cerrar",
                Checked = _settings.MinimizeToTray,
                ForeColor = TextPrimary,
                AutoSize = true,
                Margin = new Padding(0, 2, 18, 0)
            };
            _autoStartCheck = new CheckBox
            {
                Text = "Iniciar automáticamente con Windows",
                Checked = SystemTrayController.IsAutoStartEnabled(),
                ForeColor = TextPrimary,
                AutoSize = true,
                Margin = new Padding(0, 2, 18, 0)
            };

            var hotkeysHint = new Label
            {
                Text = "Atajos globales: Ctrl+Alt+B (Bypass A/B) · Ctrl+Alt+↑/↓ (Bajos Seguros)",
                Font = new Font("Segoe UI", 8.2f, FontStyle.Regular),
                ForeColor = TextMuted,
                AutoSize = true,
                Margin = new Padding(0, 4, 0, 0)
            };

            footerBar.Controls.Add(_minimizeToTrayCheck);
            footerBar.Controls.Add(_autoStartCheck);
            footerBar.Controls.Add(hotkeysHint);
            layout.Controls.Add(footerBar, 0, 2);

            card.Controls.Add(layout);
            return card;
        }

        private Control BuildSingleBandColumn(int index, int freqHz)
        {
            var col = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 1,
                RowCount = 3,
                BackColor = BgInput,
                Padding = new Padding(2, 4, 2, 4),
                Margin = new Padding(2, 0, 2, 0)
            };
            col.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            col.RowStyles.Add(new RowStyle(SizeType.Percent, 100f));
            col.RowStyles.Add(new RowStyle(SizeType.AutoSize));

            var valLbl = new Label
            {
                Text = "0.0 dB",
                Font = new Font("Consolas", 8f, FontStyle.Bold),
                ForeColor = AccentCyan,
                Dock = DockStyle.Fill,
                TextAlign = ContentAlignment.MiddleCenter
            };
            _bandValueLabels[index] = valLbl;

            var slider = new TrackBar
            {
                Orientation = Orientation.Vertical,
                Dock = DockStyle.Fill,
                Minimum = -24,
                Maximum = 24,
                TickFrequency = 6,
                Value = 0,
                BackColor = BgInput
            };
            int bandIdx = index;
            slider.ValueChanged += (_, _) =>
            {
                if (_isUpdatingUi) return;
                _settings.UserOffsetsDb[bandIdx] = slider.Value / 2.0;
                SyncUiFromSettingsAndRecalculate(writeLive: true);
            };
            _bandSliders[index] = slider;

            string freqText = freqHz >= 1000 ? $"{freqHz / 1000}k" : freqHz.ToString(CultureInfo.InvariantCulture);
            var freqLbl = new Label
            {
                Text = freqText,
                Font = new Font("Segoe UI", 8.2f, FontStyle.Bold),
                ForeColor = TextMuted,
                Dock = DockStyle.Fill,
                TextAlign = ContentAlignment.MiddleCenter
            };

            col.Controls.Add(valLbl, 0, 0);
            col.Controls.Add(slider, 0, 1);
            col.Controls.Add(freqLbl, 0, 2);
            return col;
        }

        private Control BuildEffectSliderRow(string title, out TrackBar slider, out Label valueLabel)
        {
            var row = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 2,
                RowCount = 2,
                Margin = new Padding(0, 2, 0, 2)
            };
            row.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 78f));
            row.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 22f));
            row.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            row.RowStyles.Add(new RowStyle(SizeType.AutoSize));

            var lbl = new Label
            {
                Text = title,
                Font = new Font("Segoe UI", 8.5f, FontStyle.Regular),
                ForeColor = TextPrimary,
                AutoSize = true
            };
            valueLabel = new Label
            {
                Text = "0%",
                Font = new Font("Consolas", 8.5f, FontStyle.Bold),
                ForeColor = AccentCyan,
                Dock = DockStyle.Fill,
                TextAlign = ContentAlignment.MiddleRight
            };
            slider = new TrackBar
            {
                Dock = DockStyle.Fill,
                Minimum = 0,
                Maximum = 100,
                TickFrequency = 10,
                Value = 0,
                BackColor = BgCard
            };
            row.SetColumnSpan(slider, 2);
            row.Controls.Add(lbl, 0, 0);
            row.Controls.Add(valueLabel, 1, 0);
            row.Controls.Add(slider, 0, 1);
            return row;
        }

        private void WireEvents()
        {
            _searchBox.TextChanged += (_, _) => PopulateSpeakersCombo(preserveSelection: true);

            _speakerCombo.SelectedIndexChanged += (_, _) =>
            {
                if (_isUpdatingUi) return;
                if (_speakerCombo.SelectedItem is SpeakerProfile spk)
                {
                    SelectSpeaker(spk.Id);
                }
            };

            _bindDeviceButton.Click += (_, _) =>
            {
                if (_deviceCombo.SelectedItem is AudioOutputDeviceInfo dev)
                {
                    _settings.DeviceBindings[dev.Id] = _selectedSpeaker.Id;
                    EqualizerApoBridge.SaveSettings(_settings);
                    _trayController.ShowNotification(
                        "Dispositivo vinculado",
                        $"{dev.FriendlyName} usará {_selectedSpeaker.ModelName}");
                }
            };

            _autoDeviceCheck.CheckedChanged += (_, _) =>
            {
                _settings.AutoSwitchByDevice = _autoDeviceCheck.Checked;
                EqualizerApoBridge.SaveSettings(_settings);
            };

            _autoAppCheck.CheckedChanged += (_, _) =>
            {
                _settings.AutoSwitchByApp = _autoAppCheck.Checked;
                EqualizerApoBridge.SaveSettings(_settings);
            };

            _saveAppRuleButton.Click += (_, _) =>
            {
                string proc = _appProcessCombo.Text.Trim().ToLowerInvariant();
                if (string.IsNullOrEmpty(proc) || _appPresetCombo.SelectedItem is not ComboPresetItem presetItem) return;

                _settings.AppBindings[proc] = presetItem.Id;
                EqualizerApoBridge.SaveSettings(_settings);
                _trayController.ShowNotification(
                    "Regla Auto-App guardada",
                    $"{proc}.exe -> escena {presetItem.Label}");
            };

            _bassBoostSlider.ValueChanged += (_, _) =>
            {
                if (_isUpdatingUi) return;
                _settings.BassBoostPct = _bassBoostSlider.Value;
                SyncUiFromSettingsAndRecalculate(writeLive: true);
            };

            _vocalClaritySlider.ValueChanged += (_, _) =>
            {
                if (_isUpdatingUi) return;
                _settings.VocalClarityPct = _vocalClaritySlider.Value;
                SyncUiFromSettingsAndRecalculate(writeLive: true);
            };

            _safeLoudnessSlider.ValueChanged += (_, _) =>
            {
                if (_isUpdatingUi) return;
                _settings.SafeLoudnessPct = _safeLoudnessSlider.Value;
                SyncUiFromSettingsAndRecalculate(writeLive: true);
            };

            _hpfCheck.CheckedChanged += (_, _) =>
            {
                if (_isUpdatingUi) return;
                _settings.HpfEnabled = _hpfCheck.Checked;
                SyncUiFromSettingsAndRecalculate(writeLive: true);
            };

            _limiterCheck.CheckedChanged += (_, _) =>
            {
                if (_isUpdatingUi) return;
                _settings.LimiterEnabled = _limiterCheck.Checked;
                SyncUiFromSettingsAndRecalculate(writeLive: true);
            };

            _minimizeToTrayCheck.CheckedChanged += (_, _) =>
            {
                _settings.MinimizeToTray = _minimizeToTrayCheck.Checked;
                EqualizerApoBridge.SaveSettings(_settings);
            };

            _autoStartCheck.CheckedChanged += (_, _) =>
            {
                if (_isUpdatingUi) return;
                if (!SystemTrayController.SetAutoStart(_autoStartCheck.Checked))
                {
                    _isUpdatingUi = true;
                    _autoStartCheck.Checked = SystemTrayController.IsAutoStartEnabled();
                    _isUpdatingUi = false;
                }
            };

            _audioManager.DefaultDeviceChanged += dev =>
            {
                if (IsDisposed) return;
                BeginInvoke(() => HandleDefaultDeviceChanged(dev));
            };

            _audioManager.DevicesChanged += () =>
            {
                if (IsDisposed) return;
                BeginInvoke(RefreshDevicesList);
            };

            _audioManager.TelemetryUpdated += snap =>
            {
                if (IsDisposed) return;
                BeginInvoke(() => HandleTelemetryUpdated(snap));
            };

            _audioManager.ActiveAppsChanged += apps =>
            {
                if (IsDisposed) return;
                BeginInvoke(() => HandleActiveAppsChanged(apps));
            };

            _trayController.OpenWindowRequested += () => BeginInvoke(RestoreFromTray);
            _trayController.ToggleBypassRequested += () => BeginInvoke(ToggleBypass);
            _trayController.BassStepRequested += delta => BeginInvoke(() => StepSafeBass(delta));
            _trayController.SpeakerSelectedRequested += id => BeginInvoke(() => SelectSpeaker(id));
            _trayController.PresetSelectedRequested += pid => BeginInvoke(() => SelectPreset(pid));
            _trayController.ExitRequested += () => BeginInvoke(ExitApplication);
        }

        protected override void SetVisibleCore(bool value)
        {
            if (_startMinimized && !IsHandleCreated && value)
            {
                base.SetVisibleCore(false);
                CreateHandle();
                return;
            }
            base.SetVisibleCore(value);
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            if (!_forceExit && _settings.MinimizeToTray && e.CloseReason == CloseReason.UserClosing)
            {
                e.Cancel = true;
                Hide();
                _trayController.ShowNotification(
                    "OpenSpeaker EQ sigue activo",
                    "Ecualizador ejecutándose en segundo plano (Ctrl+Alt+B para Bypass).");
                return;
            }

            base.OnFormClosing(e);
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing)
            {
                _showWaitRegistration?.Unregister(null);
                _showWaitRegistration = null;
                _audioManager.Dispose();
                _apoBridge.Dispose();
                _trayController.Dispose();
            }
            base.Dispose(disposing);
        }

        private void RestoreFromTray()
        {
            Show();
            if (WindowState == FormWindowState.Minimized)
            {
                WindowState = FormWindowState.Normal;
            }
            Activate();
        }

        private void ExitApplication()
        {
            _forceExit = true;
            Close();
            Application.Exit();
        }

        private void OnLinkApoClicked(object? sender, EventArgs e)
        {
            var status = _apoBridge.GetApoStatus();
            if (!status.IsInstalled)
            {
                MessageBox.Show(
                    this,
                    "Primero instala Equalizer APO desde el botón 'Descargar Equalizer APO', selecciona tu dispositivo de salida en su Configurator y reinicia Windows.",
                    "Equalizer APO requerido",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Information);
                return;
            }

            bool ok = EqualizerApoBridge.LinkWithAdminElevation(out string msg);
            RefreshApoBanner();
            if (ok)
            {
                SyncUiFromSettingsAndRecalculate(writeLive: true);
                MessageBox.Show(this, msg, "OpenSpeaker EQ", MessageBoxButtons.OK, MessageBoxIcon.Information);
            }
            else
            {
                MessageBox.Show(this, msg, "Aviso de vinculación", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }
        }

        private void RefreshApoBanner()
        {
            var status = _apoBridge.GetApoStatus();
            _apoStatusLabel.Text = status.SummaryText;
            _apoStatusLabel.ForeColor = status.IsLinkedInConfig && status.CanWriteDirectly
                ? ActiveGreen
                : (status.IsInstalled ? WarnAmber : DangerRed);

            _installApoButton.Visible = !status.IsInstalled;
            _linkApoButton.Text = status.IsLinkedInConfig && status.CanWriteDirectly
                ? "Re-vincular Windows"
                : "Vincular con Windows (1 clic)";
        }

        private void PopulateSpeakersCombo(bool preserveSelection)
        {
            string query = _searchBox.Text.Trim().ToLowerInvariant();
            _filteredSpeakers = _allSpeakers.Where(s =>
            {
                if (string.IsNullOrEmpty(query)) return true;
                string hay = string.Join(" ",
                    s.ModelName,
                    s.Brand,
                    s.Category,
                    string.Join(" ", s.ModelAliases),
                    string.Join(" ", s.BluetoothKeywords ?? new List<string>())).ToLowerInvariant();
                return hay.Contains(query);
            }).ToList();

            if (_filteredSpeakers.Count == 0)
            {
                _filteredSpeakers = _allSpeakers.ToList();
            }

            _isUpdatingUi = true;
            _speakerCombo.BeginUpdate();
            _speakerCombo.Items.Clear();
            foreach (var spk in _filteredSpeakers)
            {
                _speakerCombo.Items.Add(spk);
            }

            int idx = preserveSelection
                ? _filteredSpeakers.FindIndex(s => string.Equals(s.Id, _selectedSpeaker.Id, StringComparison.OrdinalIgnoreCase))
                : 0;
            if (idx < 0) idx = 0;
            _speakerCombo.SelectedIndex = idx;
            _selectedSpeaker = _filteredSpeakers[idx];
            _speakerCombo.EndUpdate();
            _isUpdatingUi = false;
        }

        private void RefreshDevicesList()
        {
            var devices = _audioManager.GetRenderDevices();
            _deviceCombo.BeginUpdate();
            _deviceCombo.Items.Clear();
            int defaultIdx = -1;
            for (int i = 0; i < devices.Count; i++)
            {
                _deviceCombo.Items.Add(devices[i]);
                if (devices[i].IsDefault) defaultIdx = i;
            }
            if (defaultIdx >= 0) _deviceCombo.SelectedIndex = defaultIdx;
            else if (_deviceCombo.Items.Count > 0) _deviceCombo.SelectedIndex = 0;
            _deviceCombo.EndUpdate();
        }

        private void HandleDefaultDeviceChanged(AudioOutputDeviceInfo? dev)
        {
            RefreshDevicesList();
            if (!_settings.AutoSwitchByDevice || dev == null) return;

            if (_settings.DeviceBindings.TryGetValue(dev.Id, out string? mappedSpeakerId))
            {
                SelectSpeaker(mappedSpeakerId, showTrayToast: true, reason: dev.FriendlyName);
                return;
            }

            // Coincidencia automática por palabras clave Bluetooth si existe en el catálogo.
            foreach (var spk in _allSpeakers)
            {
                if (spk.BluetoothKeywords == null) continue;
                if (spk.BluetoothKeywords.Any(k => dev.FriendlyName.Contains(k, StringComparison.OrdinalIgnoreCase)))
                {
                    SelectSpeaker(spk.Id, showTrayToast: true, reason: dev.FriendlyName);
                    return;
                }
            }
        }

        private void HandleActiveAppsChanged(IReadOnlyList<string> apps)
        {
            _activeAppsLabel.Text = apps.Count > 0
                ? $"Apps con audio ahora: {string.Join(", ", apps.Take(5))}"
                : "Apps con audio ahora: ninguna activa";

            if (!_settings.AutoSwitchByApp || apps.Count == 0) return;

            foreach (string proc in apps)
            {
                if (_settings.AppBindings.TryGetValue(proc.ToLowerInvariant(), out string? targetPreset))
                {
                    if (!string.Equals(_settings.PresetId, targetPreset, StringComparison.OrdinalIgnoreCase) ||
                        !string.Equals(_activeAutoAppMatched, proc, StringComparison.OrdinalIgnoreCase))
                    {
                        _activeAutoAppMatched = proc;
                        SelectPreset(targetPreset, notify: true, sourceApp: proc);
                    }
                    return;
                }
            }
        }

        private void HandleTelemetryUpdated(AudioTelemetrySnapshot snap)
        {
            _latestTelemetry = snap;
            _meterReadoutLabel.Text = $"RMS: {snap.RmsDb:0.0} dB · Pico: {snap.PeakDb:0.0} dB";
            if (snap.IsClipping)
            {
                _clipLedLabel.Text = "● CLIPPING";
                _clipLedLabel.ForeColor = DangerRed;
            }
            else if (snap.RmsDb > -55.0)
            {
                _clipLedLabel.Text = "● ACTIVO";
                _clipLedLabel.ForeColor = ActiveGreen;
            }
            else
            {
                _clipLedLabel.Text = "● SILENCIO";
                _clipLedLabel.ForeColor = TextMuted;
            }
            _spectrumPanel.Invalidate();
        }

        private void SelectSpeaker(string speakerId, bool showTrayToast = false, string? reason = null)
        {
            var found = _allSpeakers.FirstOrDefault(s => string.Equals(s.Id, speakerId, StringComparison.OrdinalIgnoreCase));
            if (found == null) return;

            _selectedSpeaker = found;
            _settings.SpeakerId = found.Id;
            PopulateSpeakersCombo(preserveSelection: true);
            SyncUiFromSettingsAndRecalculate(writeLive: true);

            if (showTrayToast && !Visible)
            {
                _trayController.ShowNotification(
                    "Perfil de bocina activado",
                    string.IsNullOrEmpty(reason) ? found.ModelName : $"{reason} -> {found.ModelName}");
            }
        }

        private void SelectPreset(string presetId, bool notify = false, string? sourceApp = null)
        {
            if (!EqualizerApoBridge.UsePresets.TryGetValue(presetId, out var preset)) return;
            _settings.PresetId = preset.Id;
            SyncUiFromSettingsAndRecalculate(writeLive: true);

            if (notify && !Visible)
            {
                _trayController.ShowNotification(
                    "Auto-App activado",
                    $"{sourceApp} -> escena {preset.Label}");
            }
        }

        private void ToggleBypass()
        {
            _settings.Bypassed = !_settings.Bypassed;
            SyncUiFromSettingsAndRecalculate(writeLive: true);

            if (!Visible)
            {
                _trayController.ShowNotification(
                    _settings.Bypassed ? "Bypass A/B Activado" : "OpenSpeaker EQ Activado",
                    _settings.Bypassed
                        ? "Audio sin ecualización (comparación directa)."
                        : $"Aplicando {_selectedSpeaker.ModelName}");
            }
        }

        private void StepSafeBass(int delta)
        {
            _settings.BassBoostPct = Math.Clamp(_settings.BassBoostPct + delta, 0, 100);
            SyncUiFromSettingsAndRecalculate(writeLive: true);
            if (!Visible)
            {
                _trayController.ShowNotification("Refuerzo de Bajos Seguro", $"Nivel actual: {_settings.BassBoostPct}%");
            }
        }

        private DspOptions BuildOptionsFromSettings() => new()
        {
            PresetId = _settings.PresetId,
            BassBoostPct = _settings.BassBoostPct,
            VocalClarityPct = _settings.VocalClarityPct,
            SafeLoudnessPct = _settings.SafeLoudnessPct,
            UserOffsetsDb = _settings.UserOffsetsDb,
            HpfEnabled = _settings.HpfEnabled,
            LimiterEnabled = _settings.LimiterEnabled,
            Bypassed = _settings.Bypassed
        };

        private void SyncUiFromSettingsAndRecalculate(bool writeLive)
        {
            var opts = BuildOptionsFromSettings();
            _currentDsp = EqualizerApoBridge.CalculateDspProfile(_selectedSpeaker, opts);

            _isUpdatingUi = true;
            _bassBoostSlider.Value = Math.Clamp(_settings.BassBoostPct, 0, 100);
            _bassBoostLabel.Text = $"{_settings.BassBoostPct}% (+{_currentDsp.SafeBassGainDb:0.0} dB)";

            _vocalClaritySlider.Value = Math.Clamp(_settings.VocalClarityPct, 0, 100);
            _vocalClarityLabel.Text = $"{_settings.VocalClarityPct}% (+{_currentDsp.VocalClarityBoostDb:0.0} dB)";

            _safeLoudnessSlider.Value = Math.Clamp(_settings.SafeLoudnessPct, 0, 100);
            _safeLoudnessLabel.Text = $"{_settings.SafeLoudnessPct}% (+{_currentDsp.SafeLoudnessGainDb:0.0} dB)";

            _hpfCheck.Checked = _settings.HpfEnabled;
            _limiterCheck.Checked = _settings.LimiterEnabled;

            for (int i = 0; i < 10; i++)
            {
                int trackVal = Math.Clamp((int)Math.Round(_settings.UserOffsetsDb[i] * 2.0), -24, 24);
                _bandSliders[i].Value = trackVal;
                double combined = _currentDsp.CombinedGains[i];
                _bandValueLabels[i].Text = $"{(combined >= 0 ? "+" : "")}{combined:0.0}";
                _bandValueLabels[i].ForeColor = combined > 0.1 ? ActiveGreen : (combined < -0.1 ? WarnAmber : AccentCyan);
            }

            foreach (var kv in _presetButtons)
            {
                bool active = string.Equals(kv.Key, _settings.PresetId, StringComparison.OrdinalIgnoreCase);
                kv.Value.BackColor = active ? AccentCyan : BgInput;
                kv.Value.ForeColor = active ? BgRoot : TextPrimary;
            }

            _statusBadgeLabel.Text = _settings.Bypassed ? "BYPASS A/B" : "EQ ACTIVO";
            _statusBadgeLabel.BackColor = _settings.Bypassed ? WarnAmber : ActiveGreen;
            _bypassButton.Text = _settings.Bypassed ? "Reactivar EQ (Ctrl+Alt+B)" : "Comparar A/B (Ctrl+Alt+B)";
            _bypassButton.BackColor = _settings.Bypassed ? WarnAmber : Color.FromArgb(30, 41, 59);
            _bypassButton.ForeColor = _settings.Bypassed ? BgRoot : TextPrimary;

            _speakerMetaLabel.Text =
                $"Confianza: {_selectedSpeaker.ConfidenceLevel.ToUpperInvariant()} · " +
                $"RMS est.: {_selectedSpeaker.Specs.PowerRmsWatts:0.#} W · " +
                $"HPF: {_currentDsp.HpfHz} Hz · PMPO ignorado";
            _speakerNotesLabel.Text = _selectedSpeaker.Notes;

            _preGainReadoutLabel.Text = _settings.Bypassed
                ? "Bypass activo: Preamp 0.0 dB"
                : $"Pre-Ganancia: {_currentDsp.PreGainDb:0.0} dB · HPF: {_currentDsp.HpfHz} Hz · Techo: {_currentDsp.LimiterThresholdDb:0.0} dB";
            _preGainReadoutLabel.ForeColor = _settings.Bypassed ? WarnAmber : ActiveGreen;
            _isUpdatingUi = false;

            string presetLabel = EqualizerApoBridge.UsePresets.TryGetValue(_settings.PresetId, out var pDef)
                ? pDef.Label
                : "Base";
            _trayController.UpdateState(
                _selectedSpeaker.ModelName,
                presetLabel,
                _settings.Bypassed,
                _allSpeakers,
                _selectedSpeaker.Id,
                _settings.PresetId);

            EqualizerApoBridge.SaveSettings(_settings);
            _spectrumPanel.Invalidate();

            if (writeLive)
            {
                _apoBridge.ScheduleLiveWrite(_selectedSpeaker, _currentDsp, opts, (ok, msg) =>
                {
                    if (!IsDisposed)
                    {
                        BeginInvoke(() =>
                        {
                            _apoStatusLabel.Text = msg;
                            _apoStatusLabel.ForeColor = ok ? ActiveGreen : WarnAmber;
                        });
                    }
                });
            }
        }

        private void OnPaintSpectrumAndCurve(object? sender, PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            int w = _spectrumPanel.ClientSize.Width;
            int h = _spectrumPanel.ClientSize.Height;
            if (w < 40 || h < 40) return;

            // Cuadrícula de referencia (+12 dB, 0 dB, -12 dB)
            using var gridPen = new Pen(Color.FromArgb(34, 48, 72), 1f);
            using var zeroPen = new Pen(Color.FromArgb(71, 85, 105), 1f) { DashStyle = DashStyle.Dash };
            g.DrawLine(gridPen, 0, h * 0.2f, w, h * 0.2f);
            g.DrawLine(zeroPen, 0, h * 0.5f, w, h * 0.5f);
            g.DrawLine(gridPen, 0, h * 0.8f, w, h * 0.8f);

            // Barras de espectro WASAPI en tiempo real
            float[] bars = _latestTelemetry.SpectrumBars;
            if (bars.Length > 0)
            {
                float barSlot = (float)w / bars.Length;
                float barWidth = Math.Max(3f, barSlot - 4f);
                using var barBrush = new SolidBrush(Color.FromArgb(115, 56, 189, 248));
                using var hotBrush = new SolidBrush(Color.FromArgb(145, 245, 158, 11));

                for (int i = 0; i < bars.Length; i++)
                {
                    float mag = Math.Clamp(bars[i], 0f, 1f);
                    float bh = mag * (h - 14f);
                    float x = i * barSlot + 2f;
                    float y = h - bh - 4f;
                    g.FillRectangle(mag > 0.82f ? hotBrush : barBrush, x, y, barWidth, bh);
                }
            }

            // Curva DSP proyectada sobre 10 bandas
            double[] gains = _settings.Bypassed ? new double[10] : _currentDsp.CombinedGains;
            var points = new PointF[10];
            for (int i = 0; i < 10; i++)
            {
                float x = 16f + (w - 32f) * (i / 9f);
                double clamped = Math.Clamp(gains[i], -12.0, 12.0);
                float y = (float)(h * 0.5 - (clamped / 12.0) * (h * 0.38));
                points[i] = new PointF(x, y);
            }

            Color curveColor = _settings.Bypassed ? WarnAmber : ActiveGreen;
            using var curvePen = new Pen(curveColor, 2.5f);
            using var dotBrush = new SolidBrush(curveColor);
            if (points.Length >= 2)
            {
                g.DrawCurve(curvePen, points, 0.35f);
            }
            foreach (var pt in points)
            {
                g.FillEllipse(dotBrush, pt.X - 3.5f, pt.Y - 3.5f, 7f, 7f);
            }
        }

        private static Panel CreateCardPanel(Padding padding) => new()
        {
            Dock = DockStyle.Fill,
            BackColor = BgCard,
            Padding = padding
        };

        private static Button CreateStyledButton(string text, Color backColor, Color foreColor)
        {
            var btn = new Button
            {
                Text = text,
                AutoSize = true,
                BackColor = backColor,
                ForeColor = foreColor,
                FlatStyle = FlatStyle.Flat,
                Font = new Font("Segoe UI", 8.8f, FontStyle.Bold),
                Padding = new Padding(10, 5, 10, 5),
                Cursor = Cursors.Hand
            };
            btn.FlatAppearance.BorderColor = BorderSubtle;
            btn.FlatAppearance.BorderSize = 1;
            return btn;
        }

        private sealed class ComboPresetItem
        {
            public string Id { get; }
            public string Label { get; }

            public ComboPresetItem(string id, string label)
            {
                Id = id;
                Label = label;
            }

            public override string ToString() => Label;
        }

        private sealed class BufferedCanvasPanel : Panel
        {
            public BufferedCanvasPanel()
            {
                DoubleBuffered = true;
                ResizeRedraw = true;
            }
        }
    }
}
