"""Puente nativo entre OpenSpeaker EQ y Equalizer APO en Windows."""

from bridge.apo_manager import (
    DEFAULT_APO_CONFIG_DIR,
    LIVE_FILENAME,
    detect_equalizer_apo,
    generate_equalizer_apo_config,
    get_live_config_path,
    is_autostart_enabled,
    launch_apo_configurator,
    link_equalizer_apo,
    request_elevated_link,
    set_autostart_with_windows,
    unlink_equalizer_apo,
    write_live_config_atomic,
)

__all__ = [
    "DEFAULT_APO_CONFIG_DIR",
    "LIVE_FILENAME",
    "detect_equalizer_apo",
    "generate_equalizer_apo_config",
    "get_live_config_path",
    "is_autostart_enabled",
    "launch_apo_configurator",
    "link_equalizer_apo",
    "request_elevated_link",
    "set_autostart_with_windows",
    "unlink_equalizer_apo",
    "write_live_config_atomic",
]
