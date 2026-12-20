"""Config flow and menu-based options flow tests for Husets Servicebog."""

import voluptuous_serialize
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er

from custom_components.hus_servicebog.const import (
    CATEGORY_CLEANING,
    CATEGORY_HEATING,
    CONF_METRIC_TYPE,
    CONF_PRESETS,
    CONF_SOON_THRESHOLD_PCT,
    CONF_SOURCE_ENTITY,
    CONF_TARGET,
    CONF_TASK_CATEGORY,
    CONF_TASK_ID,
    CONF_TASK_NAME,
    CONF_TASK_NOTE,
    CONF_TASKS,
    DOMAIN,
    METRIC_CYCLES,
    METRIC_RUNTIME_HOURS,
)


def _assert_serializable(flow_result):
    voluptuous_serialize.convert(
        flow_result["data_schema"],
        custom_serializer=cv.custom_serializer,
    )


async def test_config_flow_presets_and_single_instance(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    _assert_serializable(result)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_PRESETS: ["ventilation_filter", "smoke_alarm"],
            CONF_SOON_THRESHOLD_PCT: 25,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_SOON_THRESHOLD_PCT] == 25.0
    task_ids = [t[CONF_TASK_ID] for t in result["data"][CONF_TASKS]]
    assert task_ids == ["ventilationsfilter", "roegalarm_test"]

    # Second setup must abort as single_config_entry
    second = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
    )
    assert second["type"] is FlowResultType.ABORT
    assert second["reason"] == "single_instance_allowed"


async def test_options_flow_add_edit_delete_and_settings(hass):
    hass.states.async_set("climate.living_room", "heat", {"hvac_action": "idle"})
    hass.states.async_set("vacuum.main_floor", "docked")

    # Initial setup with 1 preset
    init_res = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
    )
    created = await hass.config_entries.flow.async_configure(
        init_res["flow_id"],
        {CONF_PRESETS: ["ventilation_filter"], CONF_SOON_THRESHOLD_PCT: 20},
    )
    entry = created["result"]
    await hass.async_block_till_done()

    # 1. Open options menu -> add_task
    opt = await hass.config_entries.options.async_init(entry.entry_id)
    assert opt["type"] is FlowResultType.MENU
    assert opt["step_id"] == "init"
    assert set(opt["menu_options"]) == {"add_task", "edit_task", "delete_task", "settings"}

    add_form = await hass.config_entries.options.async_configure(
        opt["flow_id"],
        {"next_step_id": "add_task"},
    )
    assert add_form["type"] is FlowResultType.FORM
    assert add_form["step_id"] == "add_task"
    _assert_serializable(add_form)

    # Missing source_entity for runtime_hours must produce validation error
    bad_add = await hass.config_entries.options.async_configure(
        add_form["flow_id"],
        {
            CONF_TASK_NAME: "Varmepumpe rens",
            CONF_TASK_CATEGORY: CATEGORY_HEATING,
            CONF_METRIC_TYPE: METRIC_RUNTIME_HOURS,
            CONF_TARGET: 200,
        },
    )
    assert bad_add["type"] is FlowResultType.FORM
    assert bad_add["errors"] == {CONF_SOURCE_ENTITY: "source_entity_required"}

    # Valid runtime_hours task
    good_add = await hass.config_entries.options.async_configure(
        add_form["flow_id"],
        {
            CONF_TASK_NAME: "Varmepumpe rens",
            CONF_TASK_CATEGORY: CATEGORY_HEATING,
            CONF_METRIC_TYPE: METRIC_RUNTIME_HOURS,
            CONF_TARGET: 200,
            CONF_SOURCE_ENTITY: "climate.living_room",
            CONF_TASK_NOTE: "Støvsug filter",
        },
    )
    assert good_add["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert hass.states.get("sensor.hus_servicebog_varmepumpe_rens") is not None

    # 2. Edit the newly added task -> change to cycles on vacuum
    opt2 = await hass.config_entries.options.async_init(entry.entry_id)
    edit_pick = await hass.config_entries.options.async_configure(
        opt2["flow_id"],
        {"next_step_id": "edit_task"},
    )
    assert edit_pick["step_id"] == "edit_task"
    _assert_serializable(edit_pick)

    edit_form = await hass.config_entries.options.async_configure(
        edit_pick["flow_id"],
        {"selected_task": "varmepumpe_rens"},
    )
    assert edit_form["step_id"] == "edit_task_form"
    _assert_serializable(edit_form)

    edited = await hass.config_entries.options.async_configure(
        edit_form["flow_id"],
        {
            CONF_TASK_NAME: "Robotstøvsuger børster",
            CONF_TASK_CATEGORY: CATEGORY_CLEANING,
            CONF_METRIC_TYPE: METRIC_CYCLES,
            CONF_TARGET: 25,
            CONF_SOURCE_ENTITY: "vacuum.main_floor",
            CONF_TASK_NOTE: "Rens hovedbørste",
        },
    )
    assert edited["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    state = hass.states.get("sensor.hus_servicebog_varmepumpe_rens")
    assert state is not None
    assert state.attributes["metric_type"] == METRIC_CYCLES
    assert state.attributes["target"] == 25

    # 3. Delete the task -> entity should be cleaned up from entity registry
    opt3 = await hass.config_entries.options.async_init(entry.entry_id)
    del_pick = await hass.config_entries.options.async_configure(
        opt3["flow_id"],
        {"next_step_id": "delete_task"},
    )
    assert del_pick["step_id"] == "delete_task"
    _assert_serializable(del_pick)

    deleted = await hass.config_entries.options.async_configure(
        del_pick["flow_id"],
        {"selected_task": "varmepumpe_rens"},
    )
    assert deleted["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    assert registry.async_get("sensor.hus_servicebog_varmepumpe_rens") is None
    assert registry.async_get("binary_sensor.hus_servicebog_varmepumpe_rens_forfalden") is None
    assert registry.async_get("button.hus_servicebog_varmepumpe_rens_marker_udfoert") is None

    # 4. Update global settings
    opt4 = await hass.config_entries.options.async_init(entry.entry_id)
    settings_form = await hass.config_entries.options.async_configure(
        opt4["flow_id"],
        {"next_step_id": "settings"},
    )
    assert settings_form["step_id"] == "settings"
    _assert_serializable(settings_form)

    saved_settings = await hass.config_entries.options.async_configure(
        settings_form["flow_id"],
        {CONF_SOON_THRESHOLD_PCT: 30},
    )
    assert saved_settings["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_SOON_THRESHOLD_PCT] == 30.0
