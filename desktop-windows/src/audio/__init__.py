"""Subsistema de audio nativo WASAPI (dispositivos, sesiones y motor DSP en tiempo real)."""

from audio.device_manager import (
    AudioDeviceInfo,
    compute_device_signature,
    find_loopback_for_output,
    is_audio_backend_available,
    list_input_devices,
    list_output_devices,
    resolve_output_device,
)
from audio.dsp_engine import NativeDspEngine
from audio.session_isolator import SessionIsolator, emergency_unmute_all

__all__ = [
    "AudioDeviceInfo",
    "NativeDspEngine",
    "SessionIsolator",
    "compute_device_signature",
    "emergency_unmute_all",
    "find_loopback_for_output",
    "is_audio_backend_available",
    "list_input_devices",
    "list_output_devices",
    "resolve_output_device",
]
