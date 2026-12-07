using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using Microsoft.Win32;

namespace OpenSpeakerEQ
{
    public sealed class SystemTrayController : IDisposable
    {
        private const string RunRegistryKey = @"SOFTWARE\Microsoft\Windows\CurrentVersion\Run";
        private const string RunAppValueName = "OpenSpeakerEQ";

        private const uint ModAlt = 0x0001;
        private const uint ModControl = 0x0002;
        private const uint ModNoRepeat = 0x4000;
        private const int WmHotkey = 0x0312;

        private const int HotkeyToggleBypassId = 0x5101;
        private const int HotkeyBassUpId = 0x5102;
        private const int HotkeyBassDownId = 0x5103;

        private readonly NotifyIcon _notifyIcon;
        private readonly ContextMenuStrip _contextMenu;
        private readonly ToolStripMenuItem _statusItem;
        private readonly ToolStripMenuItem _toggleBypassItem;
        private readonly ToolStripMenuItem _speakersSubMenu;
        private readonly ToolStripMenuItem _presetsSubMenu;
        private readonly HotkeyMessageWindow _hotkeyWindow;
        private readonly Icon? _baseAppIcon;

        private Icon? _activeStatusIcon;
        private bool _disposed;

        public event Action? OpenWindowRequested;
        public event Action? ToggleBypassRequested;
        public event Action<int>? BassStepRequested;
        public event Action<string>? SpeakerSelectedRequested;
        public event Action<string>? PresetSelectedRequested;
        public event Action? ExitRequested;

        public SystemTrayController()
        {
            _baseAppIcon = LoadEmbeddedAppIcon();

            _contextMenu = new ContextMenuStrip
            {
                Renderer = new DarkMenuRenderer(),
                ShowImageMargin = false
            };

            _statusItem = new ToolStripMenuItem("OpenSpeaker EQ — Listo")
            {
                Enabled = false
            };

            _toggleBypassItem = new ToolStripMenuItem("Alternar EQ ON / Bypass (Ctrl+Alt+B)");
            _toggleBypassItem.Click += (_, _) => ToggleBypassRequested?.Invoke();

            _speakersSubMenu = new ToolStripMenuItem("Cambiar Bocina");
            _presetsSubMenu = new ToolStripMenuItem("Cambiar Escena (Preset)");

            var openItem = new ToolStripMenuItem("Abrir OpenSpeaker EQ")
            {
                Font = new Font("Segoe UI", 9f, FontStyle.Bold)
            };
            openItem.Click += (_, _) => OpenWindowRequested?.Invoke();

            var exitItem = new ToolStripMenuItem("Salir completamente");
            exitItem.Click += (_, _) => ExitRequested?.Invoke();

            _contextMenu.Items.Add(_statusItem);
            _contextMenu.Items.Add(new ToolStripSeparator());
            _contextMenu.Items.Add(_toggleBypassItem);
            _contextMenu.Items.Add(_speakersSubMenu);
            _contextMenu.Items.Add(_presetsSubMenu);
            _contextMenu.Items.Add(new ToolStripSeparator());
            _contextMenu.Items.Add(openItem);
            _contextMenu.Items.Add(exitItem);

            _activeStatusIcon = BuildTrayIcon(bypassed: false);

            _notifyIcon = new NotifyIcon
            {
                Icon = _activeStatusIcon ?? _baseAppIcon ?? SystemIcons.Application,
                Text = "OpenSpeaker EQ — Activo",
                Visible = true,
                ContextMenuStrip = _contextMenu
            };
            _notifyIcon.DoubleClick += (_, _) => OpenWindowRequested?.Invoke();

            _hotkeyWindow = new HotkeyMessageWindow(OnGlobalHotkeyPressed);
            RegisterHotkeys();
        }

        public Icon? GetAppIcon() => _baseAppIcon;

        public void UpdateState(
            string speakerName,
            string presetLabel,
            bool bypassed,
            IReadOnlyList<SpeakerProfile> speakers,
            string activeSpeakerId,
            string activePresetId)
        {
            if (_disposed) return;

            string stateBadge = bypassed ? "BYPASS" : "EQ ON";
            _statusItem.Text = $"{stateBadge} · {Truncate(speakerName, 34)}";
            _toggleBypassItem.Text = bypassed
                ? "Activar EQ protector (Ctrl+Alt+B)"
                : "Poner en Bypass A/B (Ctrl+Alt+B)";

            string tip = $"OpenSpeaker EQ [{stateBadge}]\n{Truncate(speakerName, 26)} ({presetLabel})";
            _notifyIcon.Text = tip.Length > 63 ? tip[..63] : tip;

            var oldIcon = _activeStatusIcon;
            _activeStatusIcon = BuildTrayIcon(bypassed);
            _notifyIcon.Icon = _activeStatusIcon ?? _baseAppIcon ?? SystemIcons.Application;
            oldIcon?.Dispose();

            _speakersSubMenu.DropDownItems.Clear();
            foreach (var spk in speakers)
            {
                var item = new ToolStripMenuItem(Truncate(spk.ModelName, 44))
                {
                    Checked = string.Equals(spk.Id, activeSpeakerId, StringComparison.OrdinalIgnoreCase)
                };
                string targetId = spk.Id;
                item.Click += (_, _) => SpeakerSelectedRequested?.Invoke(targetId);
                _speakersSubMenu.DropDownItems.Add(item);
            }

            _presetsSubMenu.DropDownItems.Clear();
            foreach (var preset in EqualizerApoBridge.UsePresets.Values)
            {
                var item = new ToolStripMenuItem(preset.Label)
                {
                    Checked = string.Equals(preset.Id, activePresetId, StringComparison.OrdinalIgnoreCase)
                };
                string targetPresetId = preset.Id;
                item.Click += (_, _) => PresetSelectedRequested?.Invoke(targetPresetId);
                _presetsSubMenu.DropDownItems.Add(item);
            }
        }

        public void ShowNotification(string title, string message, ToolTipIcon icon = ToolTipIcon.Info)
        {
            if (_disposed) return;
            try
            {
                _notifyIcon.ShowBalloonTip(2200, title, message, icon);
            }
            catch
            {
                // Ignorar si Windows silencia notificaciones toast temporalmente.
            }
        }

        public static bool IsAutoStartEnabled()
        {
            try
            {
                using RegistryKey? key = Registry.CurrentUser.OpenSubKey(RunRegistryKey, writable: false);
                object? value = key?.GetValue(RunAppValueName);
                return value is string str && !string.IsNullOrWhiteSpace(str);
            }
            catch
            {
                return false;
            }
        }

        public static bool SetAutoStart(bool enabled)
        {
            try
            {
                using RegistryKey? key = Registry.CurrentUser.OpenSubKey(RunRegistryKey, writable: true);
                if (key == null) return false;

                if (enabled)
                {
                    string? exePath = Environment.ProcessPath;
                    if (string.IsNullOrWhiteSpace(exePath)) return false;
                    key.SetValue(RunAppValueName, $"\"{exePath}\" --minimized", RegistryValueKind.String);
                }
                else
                {
                    key.DeleteValue(RunAppValueName, throwOnMissingValue: false);
                }
                return true;
            }
            catch
            {
                return false;
            }
        }

        private void RegisterHotkeys()
        {
            IntPtr hWnd = _hotkeyWindow.Handle;
            if (hWnd == IntPtr.Zero) return;

            RegisterHotKey(hWnd, HotkeyToggleBypassId, ModControl | ModAlt | ModNoRepeat, (uint)Keys.B);
            RegisterHotKey(hWnd, HotkeyBassUpId, ModControl | ModAlt | ModNoRepeat, (uint)Keys.Up);
            RegisterHotKey(hWnd, HotkeyBassDownId, ModControl | ModAlt | ModNoRepeat, (uint)Keys.Down);
        }

        private void UnregisterHotkeys()
        {
            IntPtr hWnd = _hotkeyWindow.Handle;
            if (hWnd == IntPtr.Zero) return;

            UnregisterHotKey(hWnd, HotkeyToggleBypassId);
            UnregisterHotKey(hWnd, HotkeyBassUpId);
            UnregisterHotKey(hWnd, HotkeyBassDownId);
        }

        private void OnGlobalHotkeyPressed(int hotkeyId)
        {
            switch (hotkeyId)
            {
                case HotkeyToggleBypassId:
                    ToggleBypassRequested?.Invoke();
                    break;
                case HotkeyBassUpId:
                    BassStepRequested?.Invoke(10);
                    break;
                case HotkeyBassDownId:
                    BassStepRequested?.Invoke(-10);
                    break;
            }
        }

        private Icon? BuildTrayIcon(bool bypassed)
        {
            try
            {
                using var bmp = new Bitmap(32, 32);
                using (var g = Graphics.FromImage(bmp))
                {
                    g.SmoothingMode = SmoothingMode.AntiAlias;
                    g.Clear(Color.Transparent);

                    if (_baseAppIcon != null)
                    {
                        g.DrawIcon(_baseAppIcon, new Rectangle(0, 0, 30, 30));
                    }
                    else
                    {
                        using var bgBrush = new SolidBrush(Color.FromArgb(15, 23, 42));
                        g.FillEllipse(bgBrush, 1, 1, 28, 28);
                        using var ringPen = new Pen(Color.FromArgb(56, 189, 248), 2.5f);
                        g.DrawEllipse(ringPen, 3, 3, 24, 24);
                    }

                    Color badgeColor = bypassed
                        ? Color.FromArgb(245, 158, 11)
                        : Color.FromArgb(34, 197, 94);
                    using var borderBrush = new SolidBrush(Color.FromArgb(11, 17, 32));
                    using var dotBrush = new SolidBrush(badgeColor);
                    g.FillEllipse(borderBrush, 18, 18, 13, 13);
                    g.FillEllipse(dotBrush, 20, 20, 9, 9);
                }

                IntPtr hIcon = bmp.GetHicon();
                try
                {
                    using var tempIcon = Icon.FromHandle(hIcon);
                    return (Icon)tempIcon.Clone();
                }
                finally
                {
                    DestroyIcon(hIcon);
                }
            }
            catch
            {
                return null;
            }
        }

        private static Icon? LoadEmbeddedAppIcon()
        {
            try
            {
                var asm = Assembly.GetExecutingAssembly();
                using Stream? stream = asm.GetManifestResourceStream("OpenSpeakerEQ.app.ico");
                if (stream != null)
                {
                    return new Icon(stream);
                }

                string localIco = Path.Combine(AppContext.BaseDirectory, "favicon.ico");
                if (File.Exists(localIco))
                {
                    return new Icon(localIco);
                }
            }
            catch
            {
                // Ignorar y usar ícono estándar si falla.
            }
            return null;
        }

        private static string Truncate(string text, int maxLen)
        {
            if (string.IsNullOrEmpty(text) || text.Length <= maxLen) return text;
            return text[..(maxLen - 1)] + "…";
        }

        public void Dispose()
        {
            if (_disposed) return;
            _disposed = true;

            UnregisterHotkeys();
            _hotkeyWindow.DestroyHandle();

            _notifyIcon.Visible = false;
            _notifyIcon.Dispose();
            _contextMenu.Dispose();
            _activeStatusIcon?.Dispose();
            _baseAppIcon?.Dispose();
        }

        private sealed class HotkeyMessageWindow : NativeWindow
        {
            private readonly Action<int> _onHotkey;

            public HotkeyMessageWindow(Action<int> onHotkey)
            {
                _onHotkey = onHotkey;
                CreateHandle(new CreateParams());
            }

            protected override void WndProc(ref Message m)
            {
                if (m.Msg == WmHotkey)
                {
                    _onHotkey((int)m.WParam);
                }
                base.WndProc(ref m);
            }
        }

        private sealed class DarkMenuRenderer : ToolStripProfessionalRenderer
        {
            public DarkMenuRenderer() : base(new DarkColorTable()) { }
        }

        private sealed class DarkColorTable : ProfessionalColorTable
        {
            public override Color MenuItemSelected => Color.FromArgb(30, 41, 59);
            public override Color MenuItemBorder => Color.FromArgb(56, 189, 248);
            public override Color MenuBorder => Color.FromArgb(51, 65, 85);
            public override Color ToolStripDropDownBackground => Color.FromArgb(15, 23, 42);
            public override Color ImageMarginGradientBegin => Color.FromArgb(15, 23, 42);
            public override Color ImageMarginGradientMiddle => Color.FromArgb(15, 23, 42);
            public override Color ImageMarginGradientEnd => Color.FromArgb(15, 23, 42);
            public override Color SeparatorDark => Color.FromArgb(51, 65, 85);
        }

        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool RegisterHotKey(IntPtr hWnd, int id, uint fsModifiers, uint vk);

        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool UnregisterHotKey(IntPtr hWnd, int id);

        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool DestroyIcon(IntPtr hIcon);
    }
}
