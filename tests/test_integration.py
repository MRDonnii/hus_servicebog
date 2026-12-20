"""End-to-end integration tests for entities, tracking, services, and persistence."""

from datetime import timedelta

import pytest
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hus_servicebog.const import (
    ATTR_DAYS,
    ATTR_NOTE,
    ATTR_TASK_ID,
    CATEGORY_CLEANING,
    CATEGORY_HEATING,
    CATEGORY_VENTILATION,
    CONF_METRIC_TYPE,
    CONF_SOON_THRESHOLD_PCT,
    CONF_SOURCE_ENTITY,
    CONF_TARGET,
    CONF_TASK_CATEGORY,
    CONF_TASK_ID,
    CONF_TASK_NAME,
    CONF_TASKS,
    DOMAIN,
    METRIC_CYCLES,
    METRIC_DAYS,
    METRIC_RUNTIME_HOURS,
    NAME,
    SERVICE_COMPLETE_TASK,
    SERVICE_SNOOZE_TASK,
    STATUS_DUE,
    STATUS_OK,
    STATUS_SOON,
)


def _make_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title=NAME,
        data={
            CONF_SOON_THRESHOLD_PCT: 20,
            CONF_TASKS: [
                {
                    CONF_TASK_ID: "ventilationsfilter",
                    CONF_TASK_NAME: "Ventilationsfilter",
                    CONF_TASK_CATEGORY: CATEGORY_VENTILATION,
                    CONF_METRIC_TYPE: METRIC_DAYS,
                    CONF_TARGET: 10,
                },
                {
                    CONF_TASK_ID: "varmepumpefilter",
                    CONF_TASK_NAME: "Varmepumpefilter",
                    CONF_TASK_CATEGORY: CATEGORY_HEATING,
                    CONF_METRIC_TYPE: METRIC_RUNTIME_HOURS,
                    CONF_TARGET: 2,
                    CONF_SOURCE_ENTITY: "climate.living_room",
                },
                {
                    CONF_TASK_ID: "robotstoevsuger",
                    CONF_TASK_NAME: "Robotstøvsuger",
                    CONF_TASK_CATEGORY: CATEGORY_CLEANING,
                    CONF_METRIC_TYPE: METRIC_CYCLES,
                    CONF_TARGET: 2,
                    CONF_SOURCE_ENTITY: "vacuum.main_floor",
                },
            ],
        },
    )


async def test_entities_cycles_button_services_and_persistence(hass):
    hass.states.async_set("climate.living_room", "heat", {"hvac_action": "idle"})
    hass.states.async_set("vacuum.main_floor", "docked")

    entry = _make_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Verify global entities
    forfaldne = hass.states.get("sensor.hus_servicebog_forfaldne")
    assert forfaldne is not None
    assert forfaldne.state == "0"
    assert forfaldne.attributes["total_tasks"] == 3
    assert len(forfaldne.attributes["tasks"]) == 3

    naeste = hass.states.get("sensor.hus_servicebog_naeste_opgave")
    assert naeste is not None
    assert naeste.state != "Ingen opgaver"

    service_req = hass.states.get("binary_sensor.hus_servicebog_service_paakraevet")
    assert service_req is not None
    assert service_req.state == "off"

    # Verify per-task entities exist
    assert hass.states.get("sensor.hus_servicebog_robotstoevsuger") is not None
    assert hass.states.get("binary_sensor.hus_servicebog_robotstoevsuger_forfalden").state == "off"
    assert hass.states.get("button.hus_servicebog_robotstoevsuger_marker_udfoert") is not None

    # Trigger 2 vacuum cleaning cycles -> reaches target (2) -> due
    hass.states.async_set("vacuum.main_floor", "cleaning")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.hus_servicebog_robotstoevsuger").state == "50.0"

    hass.states.async_set("vacuum.main_floor", "docked")
    await hass.async_block_till_done()
    hass.states.async_set("vacuum.main_floor", "cleaning")
    await hass.async_block_till_done()

    vac_sensor = hass.states.get("sensor.hus_servicebog_robotstoevsuger")
    assert vac_sensor.state == "0.0"
    assert vac_sensor.attributes["status"] == STATUS_DUE
    assert hass.states.get("binary_sensor.hus_servicebog_robotstoevsuger_forfalden").state == "on"
    assert hass.states.get("binary_sensor.hus_servicebog_service_paakraevet").state == "on"
    assert hass.states.get("sensor.hus_servicebog_forfaldne").state == "1"
    assert hass.states.get("sensor.hus_servicebog_naeste_opgave").state == "Robotstøvsuger"

    # Snooze via service -> suppresses due state
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SNOOZE_TASK,
        {ATTR_TASK_ID: "robotstoevsuger", ATTR_DAYS: 5},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.hus_servicebog_robotstoevsuger_forfalden").state == "off"
    assert hass.states.get("binary_sensor.hus_servicebog_service_paakraevet").state == "off"
    assert hass.states.get("sensor.hus_servicebog_robotstoevsuger").attributes["status"] == STATUS_SOON

    # Complete via service with note -> resets counter & logs history
    await hass.services.async_call(
        DOMAIN,
        SERVICE_COMPLETE_TASK,
        {ATTR_TASK_ID: "robotstoevsuger", ATTR_NOTE: "Ny støvpose og filter"},
        blocking=True,
    )
    await hass.async_block_till_done()
    vac_after = hass.states.get("sensor.hus_servicebog_robotstoevsuger")
    assert vac_after.state == "100.0"
    assert vac_after.attributes["status"] == STATUS_OK
    assert vac_after.attributes["completed_count"] == 1
    assert vac_after.attributes["last_note"] == "Ny støvpose og filter"

    # Press button on ventilationsfilter -> increments completed_count
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": "button.hus_servicebog_ventilationsfilter_marker_udfoert"},
        blocking=True,
    )
    await hass.async_block_till_done()
    vent_sensor = hass.states.get("sensor.hus_servicebog_ventilationsfilter")
    assert vent_sensor.attributes["completed_count"] == 1

    # Invalid task_id raises ServiceValidationError
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_COMPLETE_TASK,
            {ATTR_TASK_ID: "findes_ikke"},
            blocking=True,
        )

    # Simulate runtime_hours accumulation via coordinator flush & persistence across reload
    coordinator = hass.data[DOMAIN][entry.entry_id]
    hass.states.async_set("climate.living_room", "heat", {"hvac_action": "heating"})
    await hass.async_block_till_done()
    # Pretend it started heating 1.5 hours ago
    coordinator._runtime["varmepumpefilter"].active_since = dt_util.utcnow() - timedelta(hours=1.5)
    hass.states.async_set("climate.living_room", "heat", {"hvac_action": "idle"})
    await hass.async_block_till_done()

    hp_sensor = hass.states.get("sensor.hus_servicebog_varmepumpefilter")
    assert hp_sensor.attributes["used"] == pytest.approx(1.5, abs=0.1)
    assert hp_sensor.state == "25.0"

    # Reload entry -> persisted runtime_hours and completed_count must survive
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    reloaded_hp = hass.states.get("sensor.hus_servicebog_varmepumpefilter")
    assert reloaded_hp.attributes["used"] == pytest.approx(1.5, abs=0.1)

    reloaded_vac = hass.states.get("sensor.hus_servicebog_robotstoevsuger")
    assert reloaded_vac.attributes["completed_count"] == 1
    assert reloaded_vac.attributes["last_note"] == "Ny støvpose og filter"

    # Unload cleans up services
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not hass.services.has_service(DOMAIN, SERVICE_COMPLETE_TASK)
    assert not hass.services.has_service(DOMAIN, SERVICE_SNOOZE_TASK)
