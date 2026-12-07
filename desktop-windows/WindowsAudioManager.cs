using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Threading;
using NAudio.CoreAudioApi;
using NAudio.CoreAudioApi.Interfaces;
using NAudio.Dsp;
using NAudio.Wave;

namespace OpenSpeakerEQ
{
    public sealed class AudioOutputDeviceInfo
    {
        public string Id { get; init; } = string.Empty;
        public string FriendlyName { get; init; } = string.Empty;
        public bool IsDefault { get; init; }

        public override string ToString() => IsDefault ? $"{FriendlyName} (Predeterminado)" : FriendlyName;
    }

    public sealed class AudioTelemetrySnapshot
    {
        public float[] SpectrumBars { get; init; } = Array.Empty<float>();
        public double RmsDb { get; init; } = -90.0;
        public double PeakDb { get; init; } = -90.0;
        public bool IsClipping { get; init; }
        public bool IsCapturing { get; init; }
    }

    public sealed class WindowsAudioManager : IMMNotificationClient, IDisposable
    {
        private const int FftSize = 1024;
        private const int FftLog2 = 10;
        private const int SpectrumBarCount = 24;

        private readonly object _sync = new();
        private readonly float[] _ringBuffer = new float[FftSize];
        private readonly Complex[] _fftBuffer = new Complex[FftSize];
        private readonly float[] _smoothedBars = new float[SpectrumBarCount];
        private readonly double[] _hannWindow = new double[FftSize];

        private MMDeviceEnumerator? _enumerator;
        private WasapiLoopbackCapture? _loopbackCapture;
        private System.Threading.Timer? _sessionPollTimer;
        private int _ringIndex;
        private long _lastUiEmitTicks;
        private float _peakHoldSample;
        private double _rmsAccumulator;
        private int _rmsSamples;
        private string _lastAppsSignature = string.Empty;
        private bool _notificationRegistered;
        private bool _disposed;

        public event Action<AudioOutputDeviceInfo?>? DefaultDeviceChanged;
        public event Action? DevicesChanged;
        public event Action<AudioTelemetrySnapshot>? TelemetryUpdated;
        public event Action<IReadOnlyList<string>>? ActiveAppsChanged;

        public WindowsAudioManager()
        {
            for (int i = 0; i < FftSize; i++)
            {
                _hannWindow[i] = 0.5 * (1.0 - Math.Cos((2.0 * Math.PI * i) / (FftSize - 1)));
            }
        }

        public void Start()
        {
            lock (_sync)
            {
                if (_disposed) return;

                try
                {
                    _enumerator = new MMDeviceEnumerator();
                    _enumerator.RegisterEndpointNotificationCallback(this);
                    _notificationRegistered = true;
                }
                catch
                {
                    _enumerator = null;
                }
            }

            StartLoopbackCapture();

            _sessionPollTimer = new System.Threading.Timer(_ => PollActiveAudioSessions(), null, 1200, 2200);
        }

        public IReadOnlyList<AudioOutputDeviceInfo> GetRenderDevices()
        {
            var result = new List<AudioOutputDeviceInfo>();
            try
            {
                using var enumerator = new MMDeviceEnumerator();
                string? defaultId = null;
                try
                {
                    using var def = enumerator.GetDefaultAudioEndpoint(DataFlow.Render, Role.Multimedia);
                    defaultId = def?.ID;
                }
                catch
                {
                    defaultId = null;
                }

                var devices = enumerator.EnumerateAudioEndPoints(DataFlow.Render, DeviceState.Active);
                foreach (var dev in devices)
                {
                    using (dev)
                    {
                        result.Add(new AudioOutputDeviceInfo
                        {
                            Id = dev.ID,
                            FriendlyName = dev.FriendlyName,
                            IsDefault = string.Equals(dev.ID, defaultId, StringComparison.OrdinalIgnoreCase)
                        });
                    }
                }
            }
            catch
            {
                // Ignorar si no hay dispositivos WASAPI disponibles temporalmente.
            }

            return result;
        }

        public AudioOutputDeviceInfo? GetDefaultRenderDevice()
        {
            try
            {
                using var enumerator = new MMDeviceEnumerator();
                using var def = enumerator.GetDefaultAudioEndpoint(DataFlow.Render, Role.Multimedia);
                if (def == null) return null;
                return new AudioOutputDeviceInfo
                {
                    Id = def.ID,
                    FriendlyName = def.FriendlyName,
                    IsDefault = true
                };
            }
            catch
            {
                return null;
            }
        }

        public void RestartLoopback()
        {
            StopLoopbackCapture();
            StartLoopbackCapture();
        }

        private void StartLoopbackCapture()
        {
            lock (_sync)
            {
                if (_disposed) return;
                StopLoopbackCaptureLocked();

                try
                {
                    var capture = new WasapiLoopbackCapture();
                    capture.DataAvailable += OnLoopbackDataAvailable;
                    capture.RecordingStopped += OnLoopbackRecordingStopped;
                    capture.StartRecording();
                    _loopbackCapture = capture;
                }
                catch
                {
                    _loopbackCapture = null;
                    TelemetryUpdated?.Invoke(new AudioTelemetrySnapshot
                    {
                        SpectrumBars = new float[SpectrumBarCount],
                        RmsDb = -90.0,
                        PeakDb = -90.0,
                        IsClipping = false,
                        IsCapturing = false
                    });
                }
            }
        }

        private void StopLoopbackCapture()
        {
            lock (_sync)
            {
                StopLoopbackCaptureLocked();
            }
        }

        private void StopLoopbackCaptureLocked()
        {
            if (_loopbackCapture == null) return;
            try
            {
                _loopbackCapture.DataAvailable -= OnLoopbackDataAvailable;
                _loopbackCapture.RecordingStopped -= OnLoopbackRecordingStopped;
                _loopbackCapture.StopRecording();
                _loopbackCapture.Dispose();
            }
            catch
            {
                // Ignorar error al liberar captura WASAPI previa.
            }
            finally
            {
                _loopbackCapture = null;
            }
        }

        private void OnLoopbackRecordingStopped(object? sender, StoppedEventArgs e)
        {
            if (_disposed) return;
            ThreadPool.QueueUserWorkItem(_ =>
            {
                Thread.Sleep(500);
                if (!_disposed)
                {
                    StartLoopbackCapture();
                }
            });
        }

        private void OnLoopbackDataAvailable(object? sender, WaveInEventArgs e)
        {
            if (_disposed || e.BytesRecorded <= 0 || _loopbackCapture == null) return;

            var fmt = _loopbackCapture.WaveFormat;
            int channels = Math.Max(1, fmt.Channels);
            int bytesPerSample = fmt.BitsPerSample / 8;
            if (bytesPerSample <= 0) return;

            int frameBytes = channels * bytesPerSample;
            int frameCount = e.BytesRecorded / frameBytes;

            for (int frame = 0; frame < frameCount; frame++)
            {
                int offset = frame * frameBytes;
                float mono = 0f;

                if (fmt.Encoding == WaveFormatEncoding.IeeeFloat && bytesPerSample == 4)
                {
                    for (int ch = 0; ch < channels; ch++)
                    {
                        mono += BitConverter.ToSingle(e.Buffer, offset + ch * 4);
                    }
                    mono /= channels;
                }
                else if (bytesPerSample == 2)
                {
                    for (int ch = 0; ch < channels; ch++)
                    {
                        mono += BitConverter.ToInt16(e.Buffer, offset + ch * 2) / 32768f;
                    }
                    mono /= channels;
                }

                float abs = Math.Abs(mono);
                if (abs > _peakHoldSample) _peakHoldSample = abs;
                _rmsAccumulator += mono * mono;
                _rmsSamples++;

                _ringBuffer[_ringIndex] = mono;
                _ringIndex = (_ringIndex + 1) % FftSize;
            }

            long nowTicks = Stopwatch.GetTimestamp();
            double elapsedMs = (nowTicks - _lastUiEmitTicks) * 1000.0 / Stopwatch.Frequency;
            if (elapsedMs < 33.0) return;

            _lastUiEmitTicks = nowTicks;

            int sampleRate = Math.Max(8000, fmt.SampleRate);
            int idx = _ringIndex;
            for (int i = 0; i < FftSize; i++)
            {
                double windowed = _ringBuffer[idx] * _hannWindow[i];
                _fftBuffer[i].X = (float)windowed;
                _fftBuffer[i].Y = 0f;
                idx = (idx + 1) % FftSize;
            }

            FastFourierTransform.FFT(true, FftLog2, _fftBuffer);

            var bars = new float[SpectrumBarCount];
            const double minFreq = 32.0;
            const double maxFreq = 16000.0;
            double halfRate = sampleRate / 2.0;

            for (int b = 0; b < SpectrumBarCount; b++)
            {
                double fStart = minFreq * Math.Pow(maxFreq / minFreq, (double)b / SpectrumBarCount);
                double fEnd = minFreq * Math.Pow(maxFreq / minFreq, (double)(b + 1) / SpectrumBarCount);

                int binStart = Math.Clamp((int)Math.Floor(fStart * FftSize / sampleRate), 1, FftSize / 2 - 1);
                int binEnd = Math.Clamp((int)Math.Ceiling(fEnd * FftSize / sampleRate), binStart, FftSize / 2 - 1);
                if (fStart > halfRate) binStart = binEnd = FftSize / 2 - 1;

                double peakMag = 0.0;
                for (int bin = binStart; bin <= binEnd; bin++)
                {
                    double mag = Math.Sqrt(_fftBuffer[bin].X * _fftBuffer[bin].X + _fftBuffer[bin].Y * _fftBuffer[bin].Y);
                    if (mag > peakMag) peakMag = mag;
                }

                double db = 20.0 * Math.Log10(Math.Max(1e-6, peakMag * 2.0));
                float normalized = (float)Math.Clamp((db + 64.0) / 60.0, 0.0, 1.0);
                _smoothedBars[b] = normalized > _smoothedBars[b]
                    ? normalized
                    : _smoothedBars[b] * 0.78f + normalized * 0.22f;
                bars[b] = _smoothedBars[b];
            }

            double rms = _rmsSamples > 0 ? Math.Sqrt(_rmsAccumulator / _rmsSamples) : 0.0;
            double rmsDb = Math.Clamp(20.0 * Math.Log10(Math.Max(1e-5, rms)), -90.0, 0.0);
            double peakDb = Math.Clamp(20.0 * Math.Log10(Math.Max(1e-5, _peakHoldSample)), -90.0, 3.0);
            bool clipping = _peakHoldSample >= 0.985f;

            _peakHoldSample = 0f;
            _rmsAccumulator = 0.0;
            _rmsSamples = 0;

            TelemetryUpdated?.Invoke(new AudioTelemetrySnapshot
            {
                SpectrumBars = bars,
                RmsDb = rmsDb,
                PeakDb = peakDb,
                IsClipping = clipping,
                IsCapturing = true
            });
        }

        private void PollActiveAudioSessions()
        {
            if (_disposed) return;

            try
            {
                using var enumerator = new MMDeviceEnumerator();
                using var device = enumerator.GetDefaultAudioEndpoint(DataFlow.Render, Role.Multimedia);
                if (device == null) return;

                var activeProcesses = new List<string>();
                var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

                var sessions = device.AudioSessionManager?.Sessions;
                if (sessions != null)
                {
                    int currentPid = Environment.ProcessId;
                    for (int i = 0; i < sessions.Count; i++)
                    {
                        using var session = sessions[i];
                        if (session.State != AudioSessionState.AudioSessionStateActive) continue;

                        uint pid = session.GetProcessID;
                        if (pid == 0 || pid == currentPid) continue;

                        try
                        {
                            using var proc = Process.GetProcessById((int)pid);
                            string name = proc.ProcessName;
                            if (!string.IsNullOrWhiteSpace(name) && seen.Add(name))
                            {
                                activeProcesses.Add(name);
                            }
                        }
                        catch
                        {
                            // El proceso pudo haber finalizado entre lecturas.
                        }
                    }
                }

                string sig = string.Join("|", activeProcesses.OrderBy(s => s, StringComparer.OrdinalIgnoreCase));
                if (!string.Equals(sig, _lastAppsSignature, StringComparison.Ordinal))
                {
                    _lastAppsSignature = sig;
                    ActiveAppsChanged?.Invoke(activeProcesses);
                }
            }
            catch
            {
                // Ignorar fallos momentáneos de sesiones WASAPI.
            }
        }

        public void OnDefaultDeviceChanged(DataFlow dataFlow, Role deviceRole, string defaultDeviceId)
        {
            if (_disposed || dataFlow != DataFlow.Render) return;
            if (deviceRole != Role.Multimedia && deviceRole != Role.Console) return;

            ThreadPool.QueueUserWorkItem(_ =>
            {
                if (_disposed) return;
                RestartLoopback();
                DefaultDeviceChanged?.Invoke(GetDefaultRenderDevice());
                DevicesChanged?.Invoke();
            });
        }

        public void OnDeviceAdded(string pwstrDeviceId)
        {
            if (!_disposed) DevicesChanged?.Invoke();
        }

        public void OnDeviceRemoved(string deviceId)
        {
            if (!_disposed) DevicesChanged?.Invoke();
        }

        public void OnDeviceStateChanged(string deviceId, DeviceState newState)
        {
            if (!_disposed) DevicesChanged?.Invoke();
        }

        public void OnPropertyValueChanged(string pwstrDeviceId, PropertyKey key)
        {
            // No es necesario recargar ante metadatos menores del endpoint.
        }

        public void Dispose()
        {
            lock (_sync)
            {
                if (_disposed) return;
                _disposed = true;
            }

            _sessionPollTimer?.Dispose();
            _sessionPollTimer = null;

            StopLoopbackCapture();

            if (_enumerator != null)
            {
                try
                {
                    if (_notificationRegistered)
                    {
                        _enumerator.UnregisterEndpointNotificationCallback(this);
                    }
                    _enumerator.Dispose();
                }
                catch
                {
                    // Ignorar al cerrar.
                }
                _enumerator = null;
            }
        }
    }
}
