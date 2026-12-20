"""Constants for Husets Servicebog."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "hus_servicebog"
NAME = "Husets Servicebog"

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
]

STORAGE_VERSION = 1
UPDATE_INTERVAL_MINUTES = 5
MAX_HISTORY_ENTRIES = 50

# Configuration keys
CONF_TASKS = "tasks"
CONF_PRESETS = "presets"
CONF_SOON_THRESHOLD_PCT = "soon_threshold_pct"

# Per-task keys
CONF_TASK_ID = "task_id"
CONF_TASK_NAME = "name"
CONF_TASK_CATEGORY = "category"
CONF_METRIC_TYPE = "metric_type"
CONF_TARGET = "target"
CONF_SOURCE_ENTITY = "source_entity"
CONF_TASK_SOON_PCT = "soon_threshold_pct"
CONF_TASK_NOTE = "note"

# Metric types
METRIC_DAYS = "days"
METRIC_RUNTIME_HOURS = "runtime_hours"
METRIC_CYCLES = "cycles"

METRIC_TYPES: tuple[str, ...] = (
    METRIC_DAYS,
    METRIC_RUNTIME_HOURS,
    METRIC_CYCLES,
)

METRIC_UNITS: dict[str, str] = {
    METRIC_DAYS: "dage",
    METRIC_RUNTIME_HOURS: "timer",
    METRIC_CYCLES: "cyklusser",
}

# Task categories
CATEGORY_VENTILATION = "ventilation"
CATEGORY_HEATING = "heating"
CATEGORY_CLEANING = "cleaning"
CATEGORY_SAFETY = "safety"
CATEGORY_WATER = "water"
CATEGORY_VEHICLE = "vehicle"
CATEGORY_OTHER = "other"

CATEGORIES: tuple[str, ...] = (
    CATEGORY_VENTILATION,
    CATEGORY_HEATING,
    CATEGORY_CLEANING,
    CATEGORY_SAFETY,
    CATEGORY_WATER,
    CATEGORY_VEHICLE,
    CATEGORY_OTHER,
)

# Status values
STATUS_OK = "ok"
STATUS_SOON = "soon"
STATUS_DUE = "due"
STATUS_OVERDUE = "overdue"

# Defaults
DEFAULT_SOON_THRESHOLD_PCT = 20
DEFAULT_TARGET_DAYS = 90
DEFAULT_SNOOZE_DAYS = 7

# Entity domains allowed for runtime_hours and cycles tracking
ALLOWED_SOURCE_DOMAINS: list[str] = [
    "binary_sensor",
    "switch",
    "climate",
    "fan",
    "vacuum",
]

# States considered inactive when tracking runtime_hours / cycles
INACTIVE_STATES: frozenset[str] = frozenset(
    {
        "",
        "off",
        "idle",
        "docked",
        "standby",
        "paused",
        "unavailable",
        "unknown",
        "none",
    }
)

INACTIVE_HVAC_ACTIONS: frozenset[str] = frozenset(
    {
        "off",
        "idle",
    }
)

# Services
SERVICE_COMPLETE_TASK = "complete_task"
SERVICE_SNOOZE_TASK = "snooze_task"
ATTR_TASK_ID = "task_id"
ATTR_NOTE = "note"
ATTR_DAYS = "days"

# Predefined starter templates selectable in Config Flow
PRESET_TEMPLATES: dict[str, dict[str, object]] = {
    "ventilation_filter": {
        CONF_TASK_ID: "ventilationsfilter",
        CONF_TASK_NAME: "Ventilationsfilter",
        CONF_TASK_CATEGORY: CATEGORY_VENTILATION,
        CONF_METRIC_TYPE: METRIC_DAYS,
        CONF_TARGET: 180,
        CONF_SOURCE_ENTITY: None,
        CONF_TASK_NOTE: "Skift eller støvsug filtre i ventilationsanlægget.",
    },
    "heatpump_filter": {
        CONF_TASK_ID: "varmepumpefilter",
        CONF_TASK_NAME: "Varmepumpefilter",
        CONF_TASK_CATEGORY: CATEGORY_HEATING,
        CONF_METRIC_TYPE: METRIC_DAYS,
        CONF_TARGET: 30,
        CONF_SOURCE_ENTITY: None,
        CONF_TASK_NOTE: "Rengør indedelens støvfiltre.",
    },
    "robot_vacuum": {
        CONF_TASK_ID: "robotstoevsuger",
        CONF_TASK_NAME: "Robotstøvsuger",
        CONF_TASK_CATEGORY: CATEGORY_CLEANING,
        CONF_METRIC_TYPE: METRIC_DAYS,
        CONF_TARGET: 60,
        CONF_SOURCE_ENTITY: None,
        CONF_TASK_NOTE: "Tjek børster, filter, sensorer og støvpose.",
    },
    "smoke_alarm": {
        CONF_TASK_ID: "roegalarm_test",
        CONF_TASK_NAME: "Røgalarm-test",
        CONF_TASK_CATEGORY: CATEGORY_SAFETY,
        CONF_METRIC_TYPE: METRIC_DAYS,
        CONF_TARGET: 90,
        CONF_SOURCE_ENTITY: None,
        CONF_TASK_NOTE: "Tryk på testknappen på alle røgalarmer og tjek batteri.",
    },
}
