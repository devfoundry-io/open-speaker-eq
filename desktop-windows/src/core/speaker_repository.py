"""
Repositorio de perfiles de bocinas, configuración persistente v2.0 y respaldos JSON.

Carga data/speakers.json (tanto en modo PyInstaller congelado como en ejecución directa),
sanitiza campos v1/v2 nulos o faltantes para evitar fallos en tiempo de ejecución y guarda
la configuración local en %APPDATA%\\OpenSpeakerEQ\\settings.json mediante escritura atómica.
"""

from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import unicodedata
from pathlib import Path
from typing import Any

from core.eq_calculator import (
    ALL_PRESETS,
    FIT_MODES,
    HEADPHONE_PRESETS,
    ISO_BANDS_HZ,
    PLACEMENT_MODES,
    PRESET_ORDER,
    HEADPHONE_PRESET_ORDER,
    clamp,
    normalize_notch_filters,
    safe_float,
    to_slug,
)

SPEAKER_CATEGORIES: tuple[str, ...] = (
    "compact_portable",
    "tower_subwoofer",
    "party_trolley",
    "soundbar",
    "bookshelf",
)
HEADPHONE_CATEGORIES: tuple[str, ...] = (
    "over_ear_closed",
    "on_ear_portable",
    "iem_wired",
    "tws_in_ear",
    "gaming_headset",
    "open_ear_bone",
)
VALID_DRIVER_TYPES: tuple[str, ...] = (
    "full_range",
    "2_way_woofer_tweeter",
    "dynamic_headphone",
    "iem_dynamic",
    "hybrid_dd_ba",
    "bone_conduction",
)
VALID_ENCLOSURE_TYPES: tuple[str, ...] = (
    "passive_radiator_compact",
    "bass_reflex_plastic",
    "bass_reflex_plastic_large",
    "closed_back_plastic",
    "in_ear_sealed",
    "semi_in_ear",
    "open_back_foam",
    "open_ear_acoustic",
)

EMBEDDED_SPEAKERS: list[dict[str, Any]] = [
    {
        "id": "cat-compact-passive-radiator",
        "model_name": "Bocina portátil compacta con radiadores pasivos (ej. tipo Charge 3 genérica)",
        "brand": "Genérica (Categoría Base)",
        "category": "compact_portable",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación acústica comunitaria para gabinetes portátiles compactos de plástico con radiadores pasivos laterales (sin ficha oficial verificada).",
        "claimed_pmpo_label": "Etiquetas comerciales comunes: 20W–50W (a menudo copian fichas ajenas)",
        "model_aliases": [
            "Bocina tipo Charge 3 (genérica)",
            "Clon tipo Charge 3+",
            "Clon tipo Charge 3 Mini",
            "Bocina cilíndrica Bluetooth con radiadores laterales",
        ],
        "specs": {
            "freq_min_hz": 100,
            "freq_max_hz": 14000,
            "impedance_ohms": 4,
            "power_rms_watts": 6,
            "power_peak_watts": 10,
            "sensitivity_db": None,
            "driver_type": "full_range",
            "enclosure_type": "passive_radiator_compact",
        },
        "connections": ["bluetooth", "aux", "usb", "microsd"],
        "recommendedPlacement": "free",
        "monoRecommended": False,
        "notchHintsHz": [250, 2600],
        "notes": "Las cajas falsas o réplicas suelen copiar especificaciones originales (65 Hz–20 kHz, 2x50 mm, 20 W RMS) sin cumplirlas físicamente. Este perfil protege los conos pequeños cortando subgraves bajo 100 Hz y suavizando resonancias plásticas en 250 Hz y estridencia en 2–4 kHz.",
    },
    {
        "id": "cat-tower-subwoofer",
        "model_name": "Torre de sonido económica con subwoofer (genérica)",
        "brand": "Genérica (Categoría Base)",
        "category": "tower_subwoofer",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación acústica comunitaria para torres multimedia económicas de gabinete plástico Bass-Reflex vendidas en El Salvador y Latinoamérica.",
        "claimed_pmpo_label": "Etiquetas comerciales comunes: 1500W–5000W PMPO (marketing, ignorado en DSP)",
        "model_aliases": [
            "Torre Bluetooth con luces LED y radio FM",
            "Torre estilo Kimiso KMS (sin ficha verificada)",
            "Torre estilo GTS con subwoofer (sin ficha verificada)",
            "Torre Single Electronics / Multimedia Speaker System",
        ],
        "specs": {
            "freq_min_hz": 65,
            "freq_max_hz": 16000,
            "impedance_ohms": 4,
            "power_rms_watts": 20,
            "power_peak_watts": 35,
            "sensitivity_db": None,
            "driver_type": "2_way_woofer_tweeter",
            "enclosure_type": "bass_reflex_plastic",
        },
        "connections": ["bluetooth", "aux", "usb", "microsd", "fm", "mic_in"],
        "recommendedPlacement": "wall",
        "monoRecommended": False,
        "notchHintsHz": [250, 3800],
        "notes": "Las cifras PMPO impresas en cajas locales son publicidad y no representan potencia real. Se estima un amplificador Clase D de ~20 W RMS totales con tendencia a resonar en 250 Hz y presentar agudos duros alrededor de 4 kHz.",
    },
    {
        "id": "cat-party-trolley",
        "model_name": "Bocina portátil grande tipo trolley de fiesta (genérica)",
        "brand": "Genérica (Categoría Base)",
        "category": "party_trolley",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación acústica comunitaria para cabinas portátiles grandes con ruedas y batería interna de 8 a 12 pulgadas (sin ficha técnica verificada).",
        "claimed_pmpo_label": "Etiquetas comerciales comunes: 3000W–10000W PMPO (marketing, ignorado en DSP)",
        "model_aliases": [
            "Bocina tipo trolley con ruedas y asa",
            "Bocina grande estilo Hopestar fiesta (sin ficha verificada)",
            "Karaoke Speaker / Wireless Party Speaker",
        ],
        "specs": {
            "freq_min_hz": 55,
            "freq_max_hz": 16500,
            "impedance_ohms": 4,
            "power_rms_watts": 35,
            "power_peak_watts": 60,
            "sensitivity_db": None,
            "driver_type": "2_way_woofer_tweeter",
            "enclosure_type": "bass_reflex_plastic_large",
        },
        "connections": ["bluetooth", "aux", "usb", "mic_in"],
        "recommendedPlacement": "outdoor",
        "monoRecommended": True,
        "notchHintsHz": [240, 4000],
        "notes": "Diseñada para alto volumen en exteriores, pero con gabinete plástico grande que suele presentar pico medio-grave en 250 Hz y tweeter piezoeléctrico o de compresión agresivo en 4 kHz.",
    },
    {
        "id": "amazon-echo-show-5-2021",
        "model_name": "Amazon Echo Show 5 (2.ª gen, 2021)",
        "brand": "Amazon",
        "category": "compact_portable",
        "is_generic_category_profile": False,
        "confidence_level": "estimado",
        "data_source": "Estimación física acústica para transductor único de 1.65 pulgadas (42 mm) orientado hacia atrás/abajo en gabinete compacto de escritorio (sin cámara anecoica).",
        "claimed_pmpo_label": None,
        "model_aliases": [
            "Alexa",
            "Echo Show 5",
            "Echo Show 5 2021",
            "Echo Show 2da gen",
            "Amazon Alexa 5",
        ],
        "specs": {
            "freq_min_hz": 100,
            "freq_max_hz": 15000,
            "impedance_ohms": 4,
            "power_rms_watts": 4,
            "power_peak_watts": 8,
            "sensitivity_db": None,
            "driver_type": "full_range",
            "enclosure_type": "passive_radiator_compact",
        },
        "connections": ["bluetooth"],
        "channel_mode": "mono",
        "bluetooth_keywords": ["Echo Show", "Echo Show 5"],
        "base_eq_gains": [-5.0, -3.5, 1.5, -2.5, -1.0, -0.5, 0.0, 1.0, 2.0, 2.5],
        "recommendedPlacement": "wall",
        "monoRecommended": True,
        "notchHintsHz": [250, 2200],
        "notes": "Curva base calculada por física acústica del driver de 42 mm y orientación trasera/inferior (sin cámara anecoica), lista para ajuste fino. Dispositivo MONO: activa el downmix Mono (-3 dB) para evitar cancelación de fase. El HPF estricto en 100 Hz protege el cono y evita vibración del chasis.",
    },
    {
        "id": "generic-hm-805",
        "model_name": "Bocina portátil HM 805 (genérica)",
        "brand": "Genérica / OEM",
        "category": "compact_portable",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación física acústica para bocina compacta OEM sin curva anecoica publicada y con posibles variaciones de driver entre lotes.",
        "claimed_pmpo_label": "Cifras PMPO de caja ignoradas en DSP (solo estimación física conservadora)",
        "model_aliases": [
            "HM 805",
            "HM-805",
            "HM805",
            "Bocina HM 805",
            "Parlante HM805",
        ],
        "specs": {
            "freq_min_hz": 90,
            "freq_max_hz": 15000,
            "impedance_ohms": 4,
            "power_rms_watts": 5,
            "power_peak_watts": 8,
            "sensitivity_db": None,
            "driver_type": "full_range",
            "enclosure_type": "passive_radiator_compact",
        },
        "connections": ["bluetooth", "aux", "usb", "microsd"],
        "channel_mode": "stereo",
        "bluetooth_keywords": ["HM 805", "HM-805", "HM805"],
        "base_eq_gains": [-3.0, -1.5, 1.5, -2.0, 0.0, 0.0, -1.5, -1.0, 1.5, 2.0],
        "recommendedPlacement": "free",
        "monoRecommended": False,
        "notchHintsHz": [240, 2100],
        "notes": "Curva base estimada por tamaño de gabinete plástico portátil (sin potencia RMS certificada ni medición anecoica). Al existir variaciones de fabricación en el modelo HM 805, se recomienda afinar las bandas de 125 Hz y 2 kHz usando el comparador A/B/C o el asistente auditivo.",
    },
    {
        "id": "compact-tv-soundbar",
        "model_name": "Barra de sonido compacta para TV / escritorio (genérica)",
        "brand": "Genérica (Categoría Base)",
        "category": "soundbar",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación acústica comunitaria para barras de sonido compactas 2.0 de escritorio o televisor con transductores de rango medio (sin medición anecoica).",
        "claimed_pmpo_label": "Etiquetas comerciales comunes: 100W–600W PMPO (marketing, ignorado en DSP)",
        "model_aliases": [
            "Soundbar compacta Bluetooth/AUX (genérica)",
            "Barra de sonido para TV o monitor 2.0",
            "Soundbar económica de escritorio USB/AUX",
        ],
        "specs": {
            "freq_min_hz": 85,
            "freq_max_hz": 17000,
            "impedance_ohms": 4,
            "power_rms_watts": 24,
            "power_peak_watts": 40,
            "sensitivity_db": None,
            "driver_type": "2_way_woofer_tweeter",
            "enclosure_type": "bass_reflex_plastic",
        },
        "connections": ["bluetooth", "aux", "usb"],
        "channel_mode": "stereo",
        "recommendedPlacement": "wall",
        "monoRecommended": False,
        "notchHintsHz": [220, 3200],
        "notes": "Las barras compactas colocadas debajo del televisor o junto a la pared tienden a reforzar en exceso los 180–250 Hz y a sonar sibilantes cerca de 3.2 kHz. El HPF protector en 81 Hz mantiene limpios los diálogos sin exigir subgraves imposibles.",
    },
    {
        "id": "desktop-2-0-monitors",
        "model_name": "Monitores de escritorio 2.0 multimedia (genéricos)",
        "brand": "Genérica (Categoría Base)",
        "category": "bookshelf",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación acústica comunitaria para pares de monitores activos 2.0 compactos de escritorio con woofers de 3 a 4 pulgadas (sin cámara anecoica).",
        "claimed_pmpo_label": "Etiquetas comerciales comunes: 50W–300W PMPO (marketing, ignorado en DSP)",
        "model_aliases": [
            "Parlantes 2.0 de escritorio USB/AUX/Bluetooth (genéricos)",
            "Monitores multimedia económicos para PC",
            "Bocinas estéreo compactas de escritorio",
        ],
        "specs": {
            "freq_min_hz": 70,
            "freq_max_hz": 19000,
            "impedance_ohms": 4,
            "power_rms_watts": 20,
            "power_peak_watts": 36,
            "sensitivity_db": None,
            "driver_type": "2_way_woofer_tweeter",
            "enclosure_type": "bass_reflex_plastic",
        },
        "connections": ["aux", "bluetooth", "usb"],
        "channel_mode": "stereo",
        "recommendedPlacement": "free",
        "monoRecommended": False,
        "notchHintsHz": [160, 2800],
        "notes": "Pensada para escucha cercana en escritorio. Controla el acople acústico en la mesa alrededor de 160–250 Hz, suaviza el cruce agudo en 2.8–4 kHz para evitar fatiga y conserva la separación estéreo L/R natural.",
    },
    {
        "id": "cylindrical-portable-360",
        "model_name": "Bocina portátil cilíndrica 360° con difusor cónico (genérica)",
        "brand": "Genérica (Categoría Base)",
        "category": "compact_portable",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación física acústica para bocinas portátiles cilíndricas verticales con radiador pasivo inferior y difusor omnidireccional de 360 grados.",
        "claimed_pmpo_label": "Etiquetas comerciales comunes: 15W–40W comerciales (ignorado en DSP)",
        "model_aliases": [
            "Bocina cilíndrica vertical 360 grados (genérica)",
            "Parlante portátil omnidireccional tipo botella",
            "Bocina Bluetooth 360 con radiador inferior",
        ],
        "specs": {
            "freq_min_hz": 95,
            "freq_max_hz": 15000,
            "impedance_ohms": 4,
            "power_rms_watts": 8,
            "power_peak_watts": 14,
            "sensitivity_db": None,
            "driver_type": "full_range",
            "enclosure_type": "passive_radiator_compact",
        },
        "connections": ["bluetooth", "aux", "usb", "microsd"],
        "channel_mode": "mono",
        "recommendedPlacement": "outdoor",
        "monoRecommended": True,
        "notchHintsHz": [280, 2400],
        "notes": "El diseño vertical 360° utiliza comúnmente un único transductor interno (Downmix Mono -3 dB recomendado) y presenta resonancia del tubo plástico entre 250 y 300 Hz más pérdida de agudos por difracción superior.",
    },
    {
        "id": "kbroad-kts-2466",
        "deviceClass": "speaker",
        "model_name": "Kbroad KTS-2466 (Bocina Portátil Bass-Reflex)",
        "brand": "Kbroad",
        "category": "party_trolley",
        "is_generic_category_profile": False,
        "confidence_level": "estimado",
        "data_source": "Modelado físico acústico para gabinete portátil ABS bass-reflex, transductores de rango completo con cono difusor y amplificación Clase-D alimentada por batería interna (sin cámara anecoica).",
        "claimed_pmpo_label": None,
        "model_aliases": [
            "KTS-2466",
            "KTS 2466",
            "KTS2466",
            "Kbroad KTS-2466",
            "Kbroad 2466",
        ],
        "specs": {
            "freq_min_hz": 63,
            "freq_max_hz": 17000,
            "impedance_ohms": 4,
            "power_rms_watts": 15,
            "power_peak_watts": 25,
            "sensitivity_db": None,
            "driver_type": "full_range",
            "enclosure_type": "bass_reflex_plastic",
        },
        "connections": ["bluetooth", "aux", "usb", "microsd", "fm", "mic_in"],
        "channel_mode": "mono",
        "bluetooth_keywords": ["KTS-2466", "KTS 2466", "KTS2466", "Kbroad KTS-2466"],
        "base_eq_gains": [-4.5, 1.5, 2.5, -3.0, -1.0, -1.5, 1.5, 2.5, 1.5, 3.5],
        "recommendedPlacement": "wall",
        "monoRecommended": True,
        "notchHintsHz": [185, 950],
        "notes": "Calibración protectora para KTS-2466 (15 W RMS estimados). Corta subgraves bajo 60 Hz para evitar golpe de cono en puerto bass-reflex ABS, limpia resonancia en 185–250 Hz y realza 2–4 kHz y 16 kHz. Usa Downmix Mono (-3 dB), Pared (15–25 cm) y volumen físico al 80–85 %.",
    },
    {
        "id": "hp-over-ear-closed-generic",
        "deviceClass": "headphone",
        "model_name": "Audífonos Over-Ear Cerrados de Diadema (genéricos)",
        "brand": "Genérica (Categoría Audífonos)",
        "category": "over_ear_closed",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación acústica comunitaria para diademas cerradas circunmaurales genéricas con transductores dinámicos de 40 mm y copas plásticas.",
        "claimed_pmpo_label": None,
        "model_aliases": [
            "Diadema Over-Ear cerrada Bluetooth o 3.5 mm (genérica)",
            "Audífonos de estudio cerrados económicos",
            "Cascos circumaurales cerrados genéricos",
        ],
        "specs": {
            "freq_min_hz": 24,
            "freq_max_hz": 20000,
            "impedance_ohms": 32,
            "power_rms_watts": 0.05,
            "power_peak_watts": 0.1,
            "sensitivity_db": 100,
            "driver_type": "dynamic_headphone",
            "enclosure_type": "closed_back_plastic",
            "form_factor": "over_ear",
        },
        "connections": ["aux", "bluetooth"],
        "channel_mode": "stereo",
        "bluetooth_keywords": ["Wireless Headphone", "Over-Ear", "BT Headphone"],
        "base_eq_gains": [-1.0, -2.0, -2.5, -1.5, 0.5, 0.5, 1.5, 1.0, -1.5, 0.5],
        "recommendedFit": "sealed",
        "monoRecommended": False,
        "crossfeedDefault": True,
        "sibilanceGuardDefault": False,
        "sibilanceGuardHz": 6800,
        "notchHintsHz": [220, 6800],
        "notes": "Las diademas cerradas económicas suelen acumular resonancia en 125–250 Hz por copas plásticas poco amortiguadas y presentar un pico en 6–7 kHz. El Crossfeed suave (<700 Hz) reduce la fatiga auditiva en escucha prolongada.",
    },
    {
        "id": "hp-on-ear-portable-generic",
        "deviceClass": "headphone",
        "model_name": "Audífonos On-Ear Portátiles Plegables (genéricos)",
        "brand": "Genérica (Categoría Audífonos)",
        "category": "on_ear_portable",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación acústica comunitaria para diademas supraaurales plegables sobre la oreja con drivers de 30–40 mm y almohadillas sintéticas.",
        "claimed_pmpo_label": None,
        "model_aliases": [
            "Audífonos On-Ear plegables Bluetooth/AUX (genéricos)",
            "Diadema portátil sobre la oreja",
            "Cascos compactos supraaurales",
        ],
        "specs": {
            "freq_min_hz": 32,
            "freq_max_hz": 18500,
            "impedance_ohms": 32,
            "power_rms_watts": 0.04,
            "power_peak_watts": 0.08,
            "sensitivity_db": 99,
            "driver_type": "dynamic_headphone",
            "enclosure_type": "closed_back_plastic",
            "form_factor": "on_ear",
        },
        "connections": ["bluetooth", "aux"],
        "channel_mode": "stereo",
        "bluetooth_keywords": ["On-Ear", "BT-Headset", "Stereo Headphone"],
        "base_eq_gains": [1.5, 1.0, -1.5, -2.0, 0.5, 1.0, 1.5, 0.5, -1.0, 1.0],
        "recommendedFit": "loose",
        "monoRecommended": False,
        "crossfeedDefault": True,
        "sibilanceGuardDefault": False,
        "sibilanceGuardHz": 7000,
        "notchHintsHz": [250, 7000],
        "notes": "Al apoyar sobre el pabellón auditivo sin sellado completo, los On-Ear pierden subgrave bajo 60 Hz y abultan la zona nasal en 250 Hz. Se recomienda usar el modo Ajuste Suelto si se escuchan delgados al aire libre.",
    },
    {
        "id": "hp-iem-wired-generic",
        "deviceClass": "headphone",
        "model_name": "Audífonos In-Ear Alámbricos IEM 3.5 mm (genéricos)",
        "brand": "Genérica (Categoría Audífonos)",
        "category": "iem_wired",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación acústica comunitaria para monitores intrauditivos alámbricos de un driver dinámico de 10 mm con cable de 3.5 mm.",
        "claimed_pmpo_label": None,
        "model_aliases": [
            "IEM dinámico genérico 3.5 mm",
            "Chícharos con gomita intrauditivos con cable",
            "Monitores In-Ear económicos de un driver",
        ],
        "specs": {
            "freq_min_hz": 20,
            "freq_max_hz": 20000,
            "impedance_ohms": 16,
            "power_rms_watts": 0.02,
            "power_peak_watts": 0.05,
            "sensitivity_db": 106,
            "driver_type": "iem_dynamic",
            "enclosure_type": "in_ear_sealed",
            "form_factor": "iem",
        },
        "connections": ["aux"],
        "channel_mode": "stereo",
        "base_eq_gains": [-1.5, -2.0, -1.5, -1.0, 1.0, 1.0, -0.5, -1.5, -2.0, 0.0],
        "recommendedFit": "sealed",
        "monoRecommended": False,
        "crossfeedDefault": True,
        "sibilanceGuardDefault": True,
        "sibilanceGuardHz": 6800,
        "notchHintsHz": [4500, 6800],
        "notes": "Los In-Ear genéricos suelen aplicar una curva en V pronunciada (graves inflados en 62–125 Hz y pico sibilante entre 4.5 y 8 kHz dentro del canal auditivo). El protector Anti-Sibilancia y el Crossfeed suavizan la escucha.",
    },
    {
        "id": "hp-chifi-hybrid-iem",
        "deviceClass": "headphone",
        "model_name": "IEM Chi-Fi Híbridos Multi-Driver DD+BA (genéricos)",
        "brand": "Genérica (Categoría Audífonos)",
        "category": "iem_wired",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación acústica comunitaria para monitores intrauditivos híbridos con driver dinámico para graves y armadura balanceada para agudos.",
        "claimed_pmpo_label": None,
        "model_aliases": [
            "IEM híbrido DD + BA (genérico)",
            "Monitor Chi-Fi multi-driver con cable desmontable",
            "In-Ear de armadura balanceada e imán dinámico",
        ],
        "specs": {
            "freq_min_hz": 18,
            "freq_max_hz": 22000,
            "impedance_ohms": 24,
            "power_rms_watts": 0.02,
            "power_peak_watts": 0.05,
            "sensitivity_db": 108,
            "driver_type": "hybrid_dd_ba",
            "enclosure_type": "in_ear_sealed",
            "form_factor": "iem_hybrid",
        },
        "connections": ["aux"],
        "channel_mode": "stereo",
        "base_eq_gains": [0.5, -0.5, -1.0, -1.0, 0.5, 1.0, -1.5, -2.5, -3.5, -1.0],
        "recommendedFit": "sealed",
        "monoRecommended": False,
        "crossfeedDefault": True,
        "sibilanceGuardDefault": True,
        "sibilanceGuardHz": 7500,
        "notchHintsHz": [4200, 7500],
        "notes": "Los híbridos DD+BA destacan por gran detalle, pero su transductor de armadura balanceada suele generar picos metálicos en 4–8 kHz. Se doma ese brillo extremo manteniendo subgraves limpios y voces naturales.",
    },
    {
        "id": "hp-tws-silicone-tips",
        "deviceClass": "headphone",
        "model_name": "Auriculares TWS con Gomitas de Silicón (genéricos)",
        "brand": "Genérica (Categoría Audífonos)",
        "category": "tws_in_ear",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación acústica comunitaria para auriculares inalámbricos verdaderos (TWS) con puntas de silicón selladas.",
        "claimed_pmpo_label": None,
        "model_aliases": [
            "Audífonos TWS Bluetooth con gomitas (genéricos)",
            "Auriculares inalámbricos intrauditivos con estuche",
            "Earbuds TWS con sellado de silicón",
        ],
        "specs": {
            "freq_min_hz": 22,
            "freq_max_hz": 20000,
            "impedance_ohms": 16,
            "power_rms_watts": 0.015,
            "power_peak_watts": 0.03,
            "sensitivity_db": 104,
            "driver_type": "iem_dynamic",
            "enclosure_type": "in_ear_sealed",
            "form_factor": "tws_in_ear",
        },
        "connections": ["bluetooth"],
        "channel_mode": "stereo",
        "bluetooth_keywords": ["TWS", "TWS Earbuds", "BT5.3", "Earbuds"],
        "base_eq_gains": [-2.0, -2.5, -2.0, -1.0, 1.0, 1.5, 0.5, -1.0, -1.5, 0.5],
        "recommendedFit": "sealed",
        "monoRecommended": False,
        "crossfeedDefault": True,
        "sibilanceGuardDefault": True,
        "sibilanceGuardHz": 6600,
        "notchHintsHz": [125, 6600],
        "notes": "Muchos TWS económicos vienen pre-ecualizados de fábrica con exceso en 60–125 Hz y agudos comprimidos por el códec Bluetooth. Este perfil limpia el retumbo y protege contra fatiga auditiva en traslados.",
    },
    {
        "id": "hp-tws-semi-in-ear",
        "deviceClass": "headphone",
        "model_name": "Auriculares TWS Semi-In-Ear Tipo Bastón Sin Gomita (genéricos)",
        "brand": "Genérica (Categoría Audífonos)",
        "category": "tws_in_ear",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación acústica comunitaria para auriculares TWS de carcasa rígida sin puntas de silicón (diseño abierto tipo bastón).",
        "claimed_pmpo_label": None,
        "model_aliases": [
            "TWS sin gomita tipo bastón (genéricos)",
            "Auriculares Bluetooth semi-abiertos de oído",
            "Earbuds rígidos inalámbricos sin silicón",
        ],
        "specs": {
            "freq_min_hz": 45,
            "freq_max_hz": 18500,
            "impedance_ohms": 32,
            "power_rms_watts": 0.015,
            "power_peak_watts": 0.03,
            "sensitivity_db": 100,
            "driver_type": "dynamic_headphone",
            "enclosure_type": "semi_in_ear",
            "form_factor": "tws_semi_in_ear",
        },
        "connections": ["bluetooth"],
        "channel_mode": "stereo",
        "bluetooth_keywords": ["Semi-In-Ear", "TWS Pro", "BT Earphone"],
        "base_eq_gains": [1.5, 3.0, 2.0, -1.5, -0.5, 0.5, -1.0, -1.5, -1.0, 0.5],
        "recommendedFit": "loose",
        "monoRecommended": False,
        "crossfeedDefault": True,
        "sibilanceGuardDefault": True,
        "sibilanceGuardHz": 6500,
        "notchHintsHz": [250, 3500],
        "notes": "Al no usar gomita de silicón existe fuga natural de graves por debajo de 125 Hz y resonancia nasal en 250 Hz / 3.5 kHz. El perfil compensa la pérdida de cuerpo sin forzar distorsión sub-sónica.",
    },
    {
        "id": "hp-gaming-headset-generic",
        "deviceClass": "headphone",
        "model_name": "Diadema Gaming Genérica USB / 3.5 mm con Micrófono",
        "brand": "Genérica (Categoría Audífonos)",
        "category": "gaming_headset",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación acústica comunitaria para auriculares de diadema gamer con drivers de 50 mm, micrófono boom y conexión USB o 3.5 mm.",
        "claimed_pmpo_label": None,
        "model_aliases": [
            "Diadema gamer económica USB/AUX (genérica)",
            "Headset gaming con micrófono 50 mm",
            "Cascos para videojuegos PC y consola",
        ],
        "specs": {
            "freq_min_hz": 28,
            "freq_max_hz": 19000,
            "impedance_ohms": 32,
            "power_rms_watts": 0.05,
            "power_peak_watts": 0.1,
            "sensitivity_db": 102,
            "driver_type": "dynamic_headphone",
            "enclosure_type": "closed_back_plastic",
            "form_factor": "gaming_headset",
        },
        "connections": ["usb", "aux"],
        "channel_mode": "stereo",
        "base_eq_gains": [-1.5, -2.5, -3.0, -2.0, 1.0, 1.5, 2.0, 1.5, -1.0, 1.0],
        "recommendedFit": "sealed",
        "monoRecommended": False,
        "crossfeedDefault": True,
        "sibilanceGuardDefault": False,
        "sibilanceGuardHz": 7200,
        "notchHintsHz": [160, 7200],
        "notes": "Las diademas gaming económicas exageran 100–250 Hz para explosiones, tapando pasos y voces de equipo. Limpiar el medio-grave y realzar 1–4 kHz mejora drásticamente la ubicación espacial.",
    },
    {
        "id": "hp-open-ear-bone-conduction",
        "deviceClass": "headphone",
        "model_name": "Audífonos Open-Ear / Clip Auricular / Conducción Ósea (genéricos)",
        "brand": "Genérica (Categoría Audífonos)",
        "category": "open_ear_bone",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación acústica comunitaria para auriculares deportivos abiertos de clip oreja o transductor de conducción ósea Bluetooth.",
        "claimed_pmpo_label": None,
        "model_aliases": [
            "Audífonos de conducción ósea deportivos (genéricos)",
            "Auriculares Open-Ear tipo clip OWS",
            "Diadema deportiva abierta sin tapar oído",
        ],
        "specs": {
            "freq_min_hz": 85,
            "freq_max_hz": 16000,
            "impedance_ohms": 16,
            "power_rms_watts": 0.03,
            "power_peak_watts": 0.06,
            "sensitivity_db": 88,
            "driver_type": "bone_conduction",
            "enclosure_type": "open_ear_acoustic",
            "form_factor": "open_ear",
        },
        "connections": ["bluetooth"],
        "channel_mode": "stereo",
        "bluetooth_keywords": ["OpenEar", "OWS", "Bone Conduction"],
        "base_eq_gains": [-4.0, -2.0, 2.5, -1.0, -0.5, 1.0, 1.5, 0.5, -1.5, 1.0],
        "recommendedFit": "fabric-open",
        "monoRecommended": False,
        "crossfeedDefault": False,
        "sibilanceGuardDefault": True,
        "sibilanceGuardHz": 6400,
        "notchHintsHz": [280, 6400],
        "notes": "Los transductores abiertos o de conducción ósea vibran molestosamente bajo 80 Hz y pierden calidez vocal. El filtro paso alto protege contra zumbido mecánico y refuerza 125 Hz y 1–2 kHz con claridad segura al aire libre.",
    },
    {
        "id": "hp-retro-mini-headband",
        "deviceClass": "headphone",
        "model_name": "Mini-Diadema Retro Ligera con Almohadillas de Esponja (genérica)",
        "brand": "Genérica (Categoría Audífonos)",
        "category": "on_ear_portable",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación acústica comunitaria para mini-diademas ligeras de aro metálico delgado con espuma abierta y drivers de 30 mm.",
        "claimed_pmpo_label": None,
        "model_aliases": [
            "Mini-diadema retro con esponja (genérica)",
            "Audífonos clásicos ligeros estilo ochentero",
            "Diadema fina de espuma abierta 3.5 mm / BT",
        ],
        "specs": {
            "freq_min_hz": 50,
            "freq_max_hz": 17500,
            "impedance_ohms": 32,
            "power_rms_watts": 0.03,
            "power_peak_watts": 0.06,
            "sensitivity_db": 98,
            "driver_type": "dynamic_headphone",
            "enclosure_type": "open_back_foam",
            "form_factor": "retro_headband",
        },
        "connections": ["aux", "bluetooth"],
        "channel_mode": "stereo",
        "base_eq_gains": [1.0, 2.5, 1.5, -1.0, 0.0, 0.5, 0.0, -1.5, -0.5, 1.5],
        "recommendedFit": "fabric-open",
        "monoRecommended": False,
        "crossfeedDefault": True,
        "sibilanceGuardDefault": False,
        "sibilanceGuardHz": 6800,
        "notchHintsHz": [4000, 6800],
        "notes": "Las esponjas abiertas brindan un sonido aireado y natural, pero pierden cuerpo por debajo de 90 Hz y pueden sonar metálicas cerca de 4 kHz. Ajustar a Tela/Abierto aporta calidez musical sin recargar la presión sonora.",
    },
    {
        "id": "hp-usbc-dac-flat-earbud",
        "deviceClass": "headphone",
        "model_name": "Audífonos USB-C con DAC Integrado / Monitoreo Económico (genéricos)",
        "brand": "Genérica (Categoría Audífonos)",
        "category": "iem_wired",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación acústica comunitaria para auriculares intrauditivos con chip DAC digital USB-C integrado sin ecualización de fábrica.",
        "claimed_pmpo_label": None,
        "model_aliases": [
            "Audífonos USB-C digitales genéricos",
            "In-Ear con conector Tipo-C para PC y móvil",
            "Auriculares de monitoreo plano económico USB-C",
        ],
        "specs": {
            "freq_min_hz": 24,
            "freq_max_hz": 20000,
            "impedance_ohms": 32,
            "power_rms_watts": 0.02,
            "power_peak_watts": 0.04,
            "sensitivity_db": 103,
            "driver_type": "iem_dynamic",
            "enclosure_type": "in_ear_sealed",
            "form_factor": "usb_c_iem",
        },
        "connections": ["usb"],
        "channel_mode": "stereo",
        "base_eq_gains": [1.0, 0.5, -0.5, -1.0, 0.5, 0.5, -0.5, -2.0, -2.5, 0.0],
        "recommendedFit": "sealed",
        "monoRecommended": False,
        "crossfeedDefault": True,
        "sibilanceGuardDefault": True,
        "sibilanceGuardHz": 7000,
        "notchHintsHz": [4000, 7000],
        "notes": "Los auriculares USB-C económicos suelen traer un chip DAC sin filtro pasobajos suave en 4–8 kHz, generando dureza digital en voces y platillos. Este perfil suaviza esa zona y recupera equilibrio tonal.",
    },
]

VALID_SPATIAL_MODES = ("dual_stereo", "dual_mono", "stereo_pair_lr")


def _normalize_search_text(text: str) -> str:
    raw = str(text or "").strip().lower()
    norm = unicodedata.normalize("NFD", raw)
    return "".join(ch for ch in norm if unicodedata.category(ch) != "Mn")


def _is_msix_packaged() -> bool:
    """Detecta si el ejecutable corre empaquetado como MSIX dentro de WindowsApps."""
    if sys.platform != "win32":
        return False
    exe_str = str(getattr(sys, "executable", "") or "")
    normalized = exe_str.replace("/", "\\").lower()
    if "\\windowsapps\\" in normalized:
        return True
    try:
        resolved = str(Path(exe_str).resolve()).replace("/", "\\").lower()
        return "\\windowsapps\\" in resolved
    except OSError:
        return False


def _ensure_writable_dir(candidate: Path) -> bool:
    """Verifica con un archivo temporal si un directorio se puede crear y escribir."""
    probe_file: Path | None = None
    try:
        candidate.mkdir(parents=True, exist_ok=True)
        fd, raw_path = tempfile.mkstemp(prefix=".openspeakereq_write_", dir=str(candidate))
        os.close(fd)
        probe_file = Path(raw_path)
        return True
    except OSError:
        return False
    finally:
        if probe_file is not None:
            try:
                probe_file.unlink(missing_ok=True)
            except OSError:
                pass


def get_app_data_dir() -> Path:
    """Devuelve %APPDATA%\\OpenSpeakerEQ (o %LOCALAPPDATA%\\OpenSpeakerEQ en MSIX/solo lectura) o ~/.config/OpenSpeakerEQ."""
    candidates: list[Path] = []
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        local_appdata = os.environ.get("LOCALAPPDATA")
        roaming_dir = (Path(appdata) if appdata else (Path.home() / "AppData" / "Roaming")) / "OpenSpeakerEQ"
        local_dir = (Path(local_appdata) if local_appdata else (Path.home() / "AppData" / "Local")) / "OpenSpeakerEQ"

        if _is_msix_packaged():
            candidates.extend([local_dir, roaming_dir])
        else:
            candidates.extend([roaming_dir, local_dir])
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        base = Path(xdg) if xdg else (Path.home() / ".config")
        candidates.append(base / "OpenSpeakerEQ")

    candidates.append(Path(tempfile.gettempdir()) / "OpenSpeakerEQ")

    for target in candidates:
        if _ensure_writable_dir(target):
            return target

    fallback = candidates[0]
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


def resolve_resource_path(relative_path: str) -> Path | None:
    """Resuelve rutas tanto en modo PyInstaller (_MEIPASS) como en código fuente."""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / relative_path)
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / relative_path)
        candidates.append(exe_dir / "_internal" / relative_path)

    src_dir = Path(__file__).resolve().parents[1]  # desktop-windows/src
    desktop_dir = src_dir.parent                     # desktop-windows
    repo_root = desktop_dir.parent                   # open-speaker-eq
    candidates.extend([
        desktop_dir / relative_path,
        repo_root / relative_path,
    ])

    for path in candidates:
        if path.exists():
            return path
    return None


def _infer_device_class_repo(raw: dict[str, Any]) -> str:
    raw_cls = str(raw.get("deviceClass") or raw.get("device_class") or "").strip().lower()
    if raw_cls in ("headphone", "headphones"):
        return "headphone"
    if raw_cls == "speaker":
        return "speaker"
    if str(raw.get("category") or "").strip() in HEADPHONE_CATEGORIES:
        return "headphone"
    specs = raw.get("specs") if isinstance(raw.get("specs"), dict) else {}
    form = str(specs.get("form_factor") or "").strip().lower()
    if any(
        k in form
        for k in ("headphone", "over_ear", "on_ear", "iem", "tws", "open_ear", "headset", "retro_headband", "earbud")
    ):
        return "headphone"
    return "speaker"


def sanitize_speaker(raw: Any) -> dict[str, Any] | None:
    """Valida y normaliza un perfil de bocina o audífono tolerando claves faltantes o nulas."""
    if not isinstance(raw, dict):
        return None

    model_name = str(raw.get("model_name") or raw.get("name") or "").strip()
    if len(model_name) < 2:
        return None

    sid = str(raw.get("id") or "").strip() or to_slug(model_name)
    raw_specs = raw.get("specs") if isinstance(raw.get("specs"), dict) else {}
    device_class = _infer_device_class_repo(raw)
    is_headphone = device_class == "headphone"

    if is_headphone:
        f_min = clamp(safe_float(raw_specs.get("freq_min_hz"), 24.0), 18.0, 300.0)
        f_max = clamp(safe_float(raw_specs.get("freq_max_hz"), 20000.0), 8000.0, 40000.0)
        p_rms = clamp(safe_float(raw_specs.get("power_rms_watts"), 0.03), 0.01, 500.0)
        impedance = clamp(safe_float(raw_specs.get("impedance_ohms"), 32.0), 2.0, 600.0)
        default_driver = "dynamic_headphone"
        default_enclosure = "closed_back_plastic"
    else:
        f_min = clamp(safe_float(raw_specs.get("freq_min_hz"), 100.0), 30.0, 300.0)
        f_max = clamp(safe_float(raw_specs.get("freq_max_hz"), 14000.0), 8000.0, 24000.0)
        p_rms = clamp(safe_float(raw_specs.get("power_rms_watts"), 6.0), 1.0, 500.0)
        impedance = clamp(safe_float(raw_specs.get("impedance_ohms"), 4.0), 2.0, 600.0)
        default_driver = "full_range"
        default_enclosure = "passive_radiator_compact"

    if f_min >= f_max:
        f_max = max(8000.0, f_min + 1000.0)

    driver_type = str(raw_specs.get("driver_type") or default_driver)
    if driver_type not in VALID_DRIVER_TYPES:
        driver_type = default_driver

    enclosure_type = str(raw_specs.get("enclosure_type") or default_enclosure)
    if enclosure_type not in VALID_ENCLOSURE_TYPES:
        enclosure_type = default_enclosure

    raw_placement = str(raw.get("recommendedPlacement") or "free").strip()
    recommended_placement = raw_placement if raw_placement in PLACEMENT_MODES else "free"

    raw_fit = str(raw.get("recommendedFit") or "sealed").strip()
    recommended_fit = raw_fit if raw_fit in FIT_MODES else "sealed"

    channel_mode = raw.get("channel_mode")
    if "monoRecommended" in raw and raw.get("monoRecommended") is not None:
        mono_recommended = bool(raw.get("monoRecommended"))
    else:
        mono_recommended = channel_mode == "mono"

    raw_hints = raw.get("notchHintsHz")
    notch_hints: list[float] = []
    if isinstance(raw_hints, list):
        for item in raw_hints[:6]:
            hz = safe_float(item, float("nan"))
            if 30.0 <= hz <= 16000.0 and hz not in notch_hints:
                notch_hints.append(round(hz, 1))

    specs_dict: dict[str, Any] = {
        "freq_min_hz": f_min,
        "freq_max_hz": f_max,
        "impedance_ohms": impedance,
        "power_rms_watts": p_rms,
        "power_peak_watts": raw_specs.get("power_peak_watts"),
        "sensitivity_db": raw_specs.get("sensitivity_db"),
        "driver_type": driver_type,
        "enclosure_type": enclosure_type,
    }
    if isinstance(raw_specs.get("form_factor"), str) and raw_specs["form_factor"].strip():
        specs_dict["form_factor"] = raw_specs["form_factor"].strip()

    sanitized: dict[str, Any] = {
        "id": sid,
        "deviceClass": device_class,
        "model_name": model_name,
        "brand": str(raw.get("brand") or ("Genérica (Categoría Audífonos)" if is_headphone else "Genérica")),
        "category": str(raw.get("category") or ("over_ear_closed" if is_headphone else "compact_portable")),
        "is_generic_category_profile": bool(raw.get("is_generic_category_profile", True)),
        "confidence_level": str(raw.get("confidence_level") or "estimado"),
        "data_source": str(
            raw.get("data_source")
            or "Estimación física acústica en OpenSpeaker EQ (sin ficha oficial verificada)."
        ),
        "claimed_pmpo_label": None if is_headphone else raw.get("claimed_pmpo_label"),
        "model_aliases": [
            str(a) for a in (raw.get("model_aliases") or []) if isinstance(a, str) and a.strip()
        ],
        "bluetooth_keywords": [
            str(k) for k in (raw.get("bluetooth_keywords") or []) if isinstance(k, str) and k.strip()
        ],
        "specs": specs_dict,
        "connections": [
            str(c) for c in (raw.get("connections") or ["bluetooth"]) if isinstance(c, str)
        ]
        or ["bluetooth"],
        "channel_mode": channel_mode,
        "recommendedPlacement": recommended_placement,
        "monoRecommended": mono_recommended,
        "notchHintsHz": notch_hints,
        "notes": str(raw.get("notes") or ""),
    }

    if is_headphone:
        sanitized["recommendedFit"] = recommended_fit
        sanitized["crossfeedDefault"] = bool(raw.get("crossfeedDefault", True))
        sanitized["sibilanceGuardDefault"] = bool(raw.get("sibilanceGuardDefault", False))
        sanitized["sibilanceGuardHz"] = clamp(safe_float(raw.get("sibilanceGuardHz"), 6800.0), 4500.0, 10000.0)

    raw_base_eq = raw.get("base_eq_gains")
    if isinstance(raw_base_eq, list) and len(raw_base_eq) == len(ISO_BANDS_HZ):
        sanitized["base_eq_gains"] = [
            clamp(safe_float(x, 0.0), -5.0, 4.5) for x in raw_base_eq
        ]

    return sanitized


def default_dual_output_settings() -> dict[str, Any]:
    return {
        "enabled": False,
        "secondary_device_name": "",
        "delay_ms": 0.0,
        "spatial_mode": "dual_stereo",
        "independent_eq": False,
        "speaker_b_id": "cat-compact-passive-radiator",
        "preset_b_id": "flat_target",
        "placement_b_mode": "free",
        "trim_a_db": 0.0,
        "trim_b_db": 0.0,
        "drift_lock_enabled": True,
    }


def default_settings() -> dict[str, Any]:
    return {
        "active_device_class": "speaker",
        "speaker_id": "cat-compact-passive-radiator",
        "headphone_id": "hp-over-ear-closed-generic",
        "compare_speaker_id": "",
        "preset_id": "flat_target",
        "headphone_preset_id": "harman_smooth",
        "placement_mode": "free",
        "fit_mode": "sealed",
        "crossfeed_enabled": True,
        "crossfeed_strength": 0.28,
        "sibilance_guard_enabled": False,
        "sibilance_guard_hz": 6800.0,
        "user_offsets_db": [0.0] * 10,
        "mic_offsets_db": [0.0] * 10,
        "notch_filters": [],
        "bass_boost_pct": 0,
        "vocal_clarity_pct": 0,
        "safe_loudness_pct": 0,
        "bass_db": 0.0,
        "treble_db": 0.0,
        "mono_mode": False,
        "balance_lr": 0.0,
        "swap_lr": False,
        "invert_left": False,
        "invert_right": False,
        "hpf_enabled": True,
        "limiter_enabled": True,
        "bypassed": False,
        "rta_enabled": True,
        "auto_device_profile": True,
        "loudness_matched_ab": True,
        "active_compare_slot": "A",
        "ab_slots": {},
        "minimize_to_tray": True,
        "audio_mode": "smart_global",
        "output_device_name": "",
        "input_device_name": "",
        "dual_output": default_dual_output_settings(),
        "saved_profiles": [],
        "custom_speakers": [],
    }


class SpeakerRepository:
    """Administra catálogo de bocinas, búsqueda, perfiles personalizados y configuración."""

    def __init__(self, app_dir: Path | None = None, speakers_path: Path | None = None) -> None:
        self.app_dir = app_dir or get_app_data_dir()
        self.app_dir.mkdir(parents=True, exist_ok=True)
        self.settings_path = self.app_dir / "settings.json"
        self.custom_speakers_path = speakers_path
        self.catalog_speakers: list[dict[str, Any]] = self._load_catalog()

    def _load_catalog(self) -> list[dict[str, Any]]:
        path = self.custom_speakers_path or resolve_resource_path("data/speakers.json")
        if path and path.is_file():
            try:
                raw = json.loads(path.read_text(encoding="utf-8-sig"))
                items = raw.get("speakers") if isinstance(raw, dict) else None
                if isinstance(items, list):
                    valid = [s for s in (sanitize_speaker(item) for item in items) if s is not None]
                    if valid:
                        return valid
            except Exception:
                pass
        return copy.deepcopy(EMBEDDED_SPEAKERS)

    def get_all_speakers(self, custom_speakers: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        merged: list[dict[str, Any]] = []
        seen: set[str] = set()
        for source in (custom_speakers or [], self.catalog_speakers):
            for spk in source:
                sanitized = sanitize_speaker(spk)
                if sanitized and sanitized["id"] not in seen:
                    seen.add(sanitized["id"])
                    merged.append(sanitized)
        return merged or copy.deepcopy(EMBEDDED_SPEAKERS)

    @staticmethod
    def get_device_class(speaker: dict[str, Any] | None) -> str:
        if not isinstance(speaker, dict):
            return "speaker"
        return _infer_device_class_repo(speaker)

    def get_speakers_by_class(
        self,
        device_class: str,
        custom_speakers: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        target = "headphone" if str(device_class).lower() in ("headphone", "headphones") else "speaker"
        return [
            spk
            for spk in self.get_all_speakers(custom_speakers)
            if self.get_device_class(spk) == target
        ]

    def find_speaker_by_id(
        self,
        speaker_id: str,
        custom_speakers: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        all_speakers = self.get_all_speakers(custom_speakers)
        for spk in all_speakers:
            if spk["id"] == speaker_id:
                return spk
        return all_speakers[0]

    def search_speakers(
        self,
        query: str,
        custom_speakers: list[dict[str, Any]] | None = None,
        device_class: str | None = None,
    ) -> list[dict[str, Any]]:
        if device_class in ("speaker", "headphone"):
            all_speakers = self.get_speakers_by_class(device_class, custom_speakers)
        else:
            all_speakers = self.get_all_speakers(custom_speakers)
        clean_q = _normalize_search_text(query)
        if not clean_q:
            return all_speakers

        matched: list[dict[str, Any]] = []
        for spk in all_speakers:
            haystack_parts = [
                spk.get("model_name", ""),
                spk.get("brand", ""),
                spk.get("category", ""),
                spk.get("claimed_pmpo_label") or "",
                *(spk.get("model_aliases") or []),
                *(spk.get("bluetooth_keywords") or []),
            ]
            haystack = _normalize_search_text(" ".join(str(x) for x in haystack_parts))
            if clean_q in haystack:
                matched.append(spk)
        return matched

    @staticmethod
    def _sanitize_dual_output(raw: Any) -> dict[str, Any]:
        base = default_dual_output_settings()
        if not isinstance(raw, dict):
            return base
        merged = {**base, **raw}
        merged["enabled"] = bool(merged.get("enabled", False))
        merged["secondary_device_name"] = str(merged.get("secondary_device_name") or "").strip()
        merged["delay_ms"] = round(clamp(safe_float(merged.get("delay_ms"), 0.0), 0.0, 400.0) * 2.0) / 2.0
        raw_spatial = str(merged.get("spatial_mode") or "dual_stereo").strip()
        merged["spatial_mode"] = raw_spatial if raw_spatial in VALID_SPATIAL_MODES else "dual_stereo"
        merged["independent_eq"] = bool(merged.get("independent_eq", False))
        merged["speaker_b_id"] = str(merged.get("speaker_b_id") or "cat-compact-passive-radiator").strip()
        merged["preset_b_id"] = str(merged.get("preset_b_id") or "flat_target").strip()
        raw_pb = str(merged.get("placement_b_mode") or "free").strip()
        merged["placement_b_mode"] = raw_pb if raw_pb in PLACEMENT_MODES else "free"
        merged["trim_a_db"] = round(clamp(safe_float(merged.get("trim_a_db"), 0.0), -12.0, 0.0) * 2.0) / 2.0
        merged["trim_b_db"] = round(clamp(safe_float(merged.get("trim_b_db"), 0.0), -12.0, 0.0) * 2.0) / 2.0
        merged["drift_lock_enabled"] = bool(merged.get("drift_lock_enabled", True))
        return merged

    @staticmethod
    def _sanitize_settings(raw: dict[str, Any]) -> dict[str, Any]:
        base = default_settings()
        merged = {**base, **raw}

        raw_offsets = merged.get("user_offsets_db")
        if isinstance(raw_offsets, list) and len(raw_offsets) == 10:
            merged["user_offsets_db"] = [
                clamp(safe_float(v, 0.0), -12.0, 12.0) for v in raw_offsets
            ]
        else:
            merged["user_offsets_db"] = [0.0] * 10

        raw_mic = merged.get("mic_offsets_db")
        if isinstance(raw_mic, list) and len(raw_mic) == 10:
            merged["mic_offsets_db"] = [
                clamp(safe_float(v, 0.0), -12.0, 12.0) for v in raw_mic
            ]
        else:
            merged["mic_offsets_db"] = [0.0] * 10

        raw_dev_cls = str(merged.get("active_device_class") or "speaker").strip().lower()
        merged["active_device_class"] = "headphone" if raw_dev_cls in ("headphone", "headphones") else "speaker"

        merged["speaker_id"] = str(merged.get("speaker_id") or "cat-compact-passive-radiator").strip()
        merged["headphone_id"] = str(merged.get("headphone_id") or "hp-over-ear-closed-generic").strip()

        raw_preset = str(merged.get("preset_id") or "flat_target").strip()
        merged["preset_id"] = raw_preset if raw_preset in ALL_PRESETS else "flat_target"

        raw_hp_preset = str(merged.get("headphone_preset_id") or "harman_smooth").strip()
        merged["headphone_preset_id"] = (
            raw_hp_preset if raw_hp_preset in HEADPHONE_PRESETS else "harman_smooth"
        )

        raw_place = str(merged.get("placement_mode") or "free").strip()
        merged["placement_mode"] = raw_place if raw_place in PLACEMENT_MODES else "free"

        raw_fit = str(merged.get("fit_mode") or "sealed").strip()
        merged["fit_mode"] = raw_fit if raw_fit in FIT_MODES else "sealed"

        merged["crossfeed_enabled"] = bool(merged.get("crossfeed_enabled", True))
        merged["crossfeed_strength"] = round(
            clamp(safe_float(merged.get("crossfeed_strength"), 0.28), 0.0, 0.45), 3
        )
        merged["sibilance_guard_enabled"] = bool(merged.get("sibilance_guard_enabled", False))
        merged["sibilance_guard_hz"] = round(
            clamp(safe_float(merged.get("sibilance_guard_hz"), 6800.0), 4500.0, 10000.0), 1
        )
        merged["notch_filters"] = normalize_notch_filters(merged.get("notch_filters"))

        merged["bass_boost_pct"] = int(clamp(safe_float(merged.get("bass_boost_pct"), 0.0), 0.0, 100.0))
        merged["vocal_clarity_pct"] = int(clamp(safe_float(merged.get("vocal_clarity_pct"), 0.0), 0.0, 100.0))
        merged["safe_loudness_pct"] = int(clamp(safe_float(merged.get("safe_loudness_pct"), 0.0), 0.0, 100.0))
        merged["bass_db"] = clamp(safe_float(merged.get("bass_db"), 0.0), -6.0, 6.0)
        merged["treble_db"] = clamp(safe_float(merged.get("treble_db"), 0.0), -6.0, 6.0)

        merged["mono_mode"] = bool(merged.get("mono_mode", False))
        merged["balance_lr"] = round(clamp(safe_float(merged.get("balance_lr"), 0.0), -1.0, 1.0), 3)
        merged["swap_lr"] = bool(merged.get("swap_lr", False))
        merged["invert_left"] = bool(merged.get("invert_left", False))
        merged["invert_right"] = bool(merged.get("invert_right", False))

        merged["hpf_enabled"] = bool(merged.get("hpf_enabled", True))
        merged["limiter_enabled"] = bool(merged.get("limiter_enabled", True))
        merged["bypassed"] = bool(merged.get("bypassed", False))
        merged["rta_enabled"] = bool(merged.get("rta_enabled", True))
        merged["auto_device_profile"] = bool(merged.get("auto_device_profile", True))
        merged["loudness_matched_ab"] = bool(merged.get("loudness_matched_ab", True))
        slot = str(merged.get("active_compare_slot") or "A").strip()
        merged["active_compare_slot"] = slot if slot in ("A", "B", "bypass") else "A"
        if not isinstance(merged.get("ab_slots"), dict):
            merged["ab_slots"] = {}

        merged["minimize_to_tray"] = bool(merged.get("minimize_to_tray", True))

        raw_mode = str(merged.get("audio_mode") or "smart_global").strip()
        merged["audio_mode"] = "device_bridge" if raw_mode == "device_bridge" else "smart_global"
        merged["output_device_name"] = str(merged.get("output_device_name") or "").strip()
        merged["input_device_name"] = str(merged.get("input_device_name") or "").strip()
        merged["dual_output"] = SpeakerRepository._sanitize_dual_output(merged.get("dual_output"))

        if not isinstance(merged.get("saved_profiles"), list):
            merged["saved_profiles"] = []
        if not isinstance(merged.get("custom_speakers"), list):
            merged["custom_speakers"] = []
        return merged

    def load_settings(self) -> dict[str, Any]:
        if not self.settings_path.is_file():
            return default_settings()
        try:
            raw = json.loads(self.settings_path.read_text(encoding="utf-8-sig"))
        except Exception:
            return default_settings()
        if not isinstance(raw, dict):
            return default_settings()
        return self._sanitize_settings(raw)

    def save_settings(self, settings: dict[str, Any]) -> None:
        payload = json.dumps(settings, ensure_ascii=False, indent=2)
        tmp_path = self.settings_path.with_suffix(".tmp")
        tmp_path.write_text(payload, encoding="utf-8", newline="\n")
        os.replace(tmp_path, self.settings_path)

    def export_backup_json(self, target_path: Path, settings: dict[str, Any]) -> None:
        backup = {
            "app": "OpenSpeaker EQ Desktop",
            "schema_version": "2.0.0",
            "settings": settings,
        }
        payload = json.dumps(backup, ensure_ascii=False, indent=2)
        tmp_path = target_path.with_suffix(".tmp")
        tmp_path.write_text(payload, encoding="utf-8", newline="\n")
        os.replace(tmp_path, target_path)

    def import_backup_json(self, source_path: Path) -> dict[str, Any]:
        raw = json.loads(source_path.read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict):
            raise ValueError("El archivo de respaldo no contiene un objeto JSON válido.")
        candidate = raw.get("settings") if isinstance(raw.get("settings"), dict) else raw
        if not isinstance(candidate, dict):
            raise ValueError("El archivo de respaldo no contiene configuraciones válidas.")
        merged = self._sanitize_settings(candidate)
        self.save_settings(merged)
        return merged
