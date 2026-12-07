using System;
using System.IO;
using System.Linq;
using System.Threading;
using System.Windows.Forms;

namespace OpenSpeakerEQ
{
    internal static class Program
    {
        private const string SingleInstanceMutexName = "Local\\OpenSpeakerEQ_SingleInstance_Mutex";
        private const string ShowWindowEventName = "Local\\OpenSpeakerEQ_ShowWindow_Event";

        [STAThread]
        private static int Main(string[] args)
        {
            if (args.Any(a => string.Equals(a, "--link-apo", StringComparison.OrdinalIgnoreCase)))
            {
                bool ok = EqualizerApoBridge.ExecuteElevatedLink(out string resultMessage);
                try
                {
                    string statusPath = Path.Combine(
                        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                        "OpenSpeakerEQ",
                        "apo_link_result.txt");
                    string? dir = Path.GetDirectoryName(statusPath);
                    if (!string.IsNullOrEmpty(dir))
                    {
                        Directory.CreateDirectory(dir);
                    }
                    File.WriteAllText(statusPath, (ok ? "OK|" : "ERR|") + resultMessage);
                }
                catch
                {
                    // Ignorar fallo al escribir archivo auxiliar de estado.
                }

                return ok ? 0 : 1;
            }

            bool startMinimized = args.Any(a => string.Equals(a, "--minimized", StringComparison.OrdinalIgnoreCase));

            using var mutex = new Mutex(true, SingleInstanceMutexName, out bool isFirstInstance);
            if (!isFirstInstance)
            {
                try
                {
                    using var showEvent = EventWaitHandle.OpenExisting(ShowWindowEventName);
                    showEvent.Set();
                }
                catch
                {
                    // Si el evento aún no existe, continuar sin error.
                }
                return 0;
            }

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.SetHighDpiMode(HighDpiMode.PerMonitorV2);

            using var showSignal = new EventWaitHandle(false, EventResetMode.AutoReset, ShowWindowEventName);
            using var mainForm = new MainForm(startMinimized, showSignal);
            Application.Run(mainForm);
            return 0;
        }
    }
}
