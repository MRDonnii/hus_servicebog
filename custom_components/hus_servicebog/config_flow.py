"""Config flow and menu-based options flow for Husets Servicebog."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import selector

from .const import (
    ALLOWED_SOURCE_DOMAINS,
    CATEGORIES,
    CATEGORY_OTHER,
    CONF_METRIC_TYPE,
    CONF_PRESETS,
    CONF_SOON_THRESHOLD_PCT,
    CONF_SOURCE_ENTITY,
    CONF_TARGET,
    CONF_TASK_CATEGORY,
    CONF_TASK_ID,
    CONF_TASK_NAME,
    CONF_TASK_NOTE,
    CONF_TASK_SOON_PCT,
    CONF_TASKS,
    DEFAULT_SOON_THRESHOLD_PCT,
    DEFAULT_TARGET_DAYS,
    DOMAIN,
    METRIC_CYCLES,
    METRIC_DAYS,
    METRIC_RUNTIME_HOURS,
    METRIC_TYPES,
    NAME,
    PRESET_TEMPLATES,
)
from .coordinator import get_entry_config
from .engine import slugify_task_id

CONF_SELECTED_TASK = "selected_task"


def _preset_selector() -> selector.SelectSelector:
    options = [
        selector.SelectOptionDict(value=key, label=str(tpl[CONF_TASK_NAME]))
        for key, tpl in PRESET_TEMPLATES.items()
    ]
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=options,
            multiple=True,
            mode=selector.SelectSelectorMode.LIST,
        )
    )


def _metric_selector() -> selector.SelectSelector:
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=list(METRIC_TYPES),
            translation_key="metric_type",
            mode=selector.SelectSelectorMode.DROPDOWN,
        )
    )


def _category_selector() -> selector.SelectSelector:
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=list(CATEGORIES),
            translation_key="category",
            mode=selector.SelectSelectorMode.DROPDOWN,
        )
    )


def _entity_selector() -> selector.EntitySelector:
    return selector.EntitySelector(
        selector.EntitySelectorConfig(domain=ALLOWED_SOURCE_DOMAINS)
    )


def _task_form_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    defaults = defaults or {}
    source_val = defaults.get(CONF_SOURCE_ENTITY)
    soon_val = defaults.get(CONF_TASK_SOON_PCT)

    fields: dict[Any, Any] = {
        vol.Required(
            CONF_TASK_NAME,
            default=defaults.get(CONF_TASK_NAME, ""),
        ): selector.TextSelector(),
        vol.Required(
            CONF_TASK_CATEGORY,
            default=defaults.get(CONF_TASK_CATEGORY, CATEGORY_OTHER),
        ): _category_selector(),
        vol.Required(
            CONF_METRIC_TYPE,
            default=defaults.get(CONF_METRIC_TYPE, METRIC_DAYS),
        ): _metric_selector(),
        vol.Required(
            CONF_TARGET,
            default=defaults.get(CONF_TARGET, DEFAULT_TARGET_DAYS),
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=1,
                max=100000,
                step=1,
                mode=selector.NumberSelectorMode.BOX,
            )
        ),
    }

    if source_val:
        fields[
            vol.Optional(
                CONF_SOURCE_ENTITY,
                description={"suggested_value": source_val},
            )
        ] = _entity_selector()
    else:
        fields[vol.Optional(CONF_SOURCE_ENTITY)] = _entity_selector()

    if soon_val is not None:
        fields[
            vol.Optional(
                CONF_TASK_SOON_PCT,
                description={"suggested_value": soon_val},
            )
        ] = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=1,
                max=90,
                step=1,
                unit_of_measurement="%",
                mode=selector.NumberSelectorMode.BOX,
            )
        )
    else:
        fields[vol.Optional(CONF_TASK_SOON_PCT)] = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=1,
                max=90,
                step=1,
                unit_of_measurement="%",
                mode=selector.NumberSelectorMode.BOX,
            )
        )

    fields[
        vol.Optional(
            CONF_TASK_NOTE,
            default=defaults.get(CONF_TASK_NOTE, ""),
        )
    ] = selector.TextSelector(selector.TextSelectorConfig(multiline=True))

    return vol.Schema(fields)


def _validate_task_input(user_input: dict[str, Any]) -> tuple[dict[str, str], dict[str, Any]]:
    errors: dict[str, str] = {}
    name = str(user_input.get(CONF_TASK_NAME, "")).strip()
    if not name:
        errors[CONF_TASK_NAME] = "empty_name"

    metric_type = str(user_input.get(CONF_METRIC_TYPE, METRIC_DAYS))
    target = float(user_input.get(CONF_TARGET, 0))
    if target <= 0:
        errors[CONF_TARGET] = "invalid_target"

    source_raw = user_input.get(CONF_SOURCE_ENTITY)
    source_entity = str(source_raw).strip() if source_raw else None
    if not source_entity:
        source_entity = None

    if metric_type in (METRIC_RUNTIME_HOURS, METRIC_CYCLES) and not source_entity:
        errors[CONF_SOURCE_ENTITY] = "source_entity_required"

    if metric_type == METRIC_DAYS:
        source_entity = None

    cleaned: dict[str, Any] = {
        CONF_TASK_NAME: name,
        CONF_TASK_CATEGORY: str(user_input.get(CONF_TASK_CATEGORY, CATEGORY_OTHER)),
        CONF_METRIC_TYPE: metric_type,
        CONF_TARGET: int(target) if target.is_integer() else round(target, 1),
        CONF_SOURCE_ENTITY: source_entity,
        CONF_TASK_NOTE: str(user_input.get(CONF_TASK_NOTE, "") or "").strip(),
    }

    soon_raw = user_input.get(CONF_TASK_SOON_PCT)
    if soon_raw is not None and soon_raw != "":
        cleaned[CONF_TASK_SOON_PCT] = float(soon_raw)

    return errors, cleaned


class HusServicebogConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle initial setup of Husets Servicebog."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Select optional starter templates and default warning threshold."""
        if self._async_current_entries():
            return self.async_abort(reason="already_configured")

        if user_input is not None:
            selected_presets: list[str] = list(user_input.get(CONF_PRESETS, []))
            tasks: list[dict[str, Any]] = [
                dict(PRESET_TEMPLATES[key])
                for key in selected_presets
                if key in PRESET_TEMPLATES
            ]
            data = {
                CONF_SOON_THRESHOLD_PCT: float(
                    user_input.get(CONF_SOON_THRESHOLD_PCT, DEFAULT_SOON_THRESHOLD_PCT)
                ),
                CONF_TASKS: tasks,
            }
            return self.async_create_entry(title=NAME, data=data)

        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_PRESETS,
                    default=list(PRESET_TEMPLATES.keys()),
                ): _preset_selector(),
                vol.Required(
                    CONF_SOON_THRESHOLD_PCT,
                    default=DEFAULT_SOON_THRESHOLD_PCT,
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1,
                        max=90,
                        step=1,
                        unit_of_measurement="%",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> HusServicebogOptionsFlow:
        """Return the options flow handler."""
        return HusServicebogOptionsFlow()


class HusServicebogOptionsFlow(config_entries.OptionsFlow):
    """Menu-based options flow for adding, editing, and deleting tasks."""

    def __init__(self) -> None:
        self._editing_task_id: str | None = None

    def _current(self) -> dict[str, Any]:
        return get_entry_config(self.config_entry)

    def _current_tasks(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._current().get(CONF_TASKS, [])]

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Show main options menu."""
        menu_options = ["add_task"]
        if self._current_tasks():
            menu_options.extend(["edit_task", "delete_task"])
        menu_options.append("settings")
        return self.async_show_menu(step_id="init", menu_options=menu_options)

    async def async_step_add_task(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Add a new maintenance task."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors, cleaned = _validate_task_input(user_input)
            if not errors:
                tasks = self._current_tasks()
                existing_ids = {str(item[CONF_TASK_ID]) for item in tasks}
                cleaned[CONF_TASK_ID] = slugify_task_id(cleaned[CONF_TASK_NAME], existing_ids)
                tasks.append(cleaned)
                updated = {**self._current(), CONF_TASKS: tasks}
                return self.async_create_entry(title="", data=updated)

        return self.async_show_form(
            step_id="add_task",
            data_schema=_task_form_schema(user_input),
            errors=errors,
        )

    async def async_step_edit_task(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Pick an existing task to edit."""
        tasks = self._current_tasks()
        if not tasks:
            return self.async_abort(reason="no_tasks")

        if user_input is not None:
            self._editing_task_id = str(user_input[CONF_SELECTED_TASK])
            return await self.async_step_edit_task_form()

        options = [
            selector.SelectOptionDict(
                value=str(item[CONF_TASK_ID]),
                label=str(item[CONF_TASK_NAME]),
            )
            for item in tasks
        ]
        schema = vol.Schema(
            {
                vol.Required(CONF_SELECTED_TASK): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=options,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )
        return self.async_show_form(step_id="edit_task", data_schema=schema)

    async def async_step_edit_task_form(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Edit the selected task."""
        tasks = self._current_tasks()
        current_task = next(
            (item for item in tasks if item[CONF_TASK_ID] == self._editing_task_id),
            None,
        )
        if current_task is None:
            return self.async_abort(reason="task_not_found")

        errors: dict[str, str] = {}
        if user_input is not None:
            errors, cleaned = _validate_task_input(user_input)
            if not errors:
                cleaned[CONF_TASK_ID] = current_task[CONF_TASK_ID]
                new_tasks = [
                    cleaned if item[CONF_TASK_ID] == current_task[CONF_TASK_ID] else item
                    for item in tasks
                ]
                updated = {**self._current(), CONF_TASKS: new_tasks}
                return self.async_create_entry(title="", data=updated)

        return self.async_show_form(
            step_id="edit_task_form",
            data_schema=_task_form_schema(user_input or current_task),
            errors=errors,
        )

    async def async_step_delete_task(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Select and delete an existing task."""
        tasks = self._current_tasks()
        if not tasks:
            return self.async_abort(reason="no_tasks")

        if user_input is not None:
            target_id = str(user_input[CONF_SELECTED_TASK])
            remaining = [item for item in tasks if item[CONF_TASK_ID] != target_id]
            updated = {**self._current(), CONF_TASKS: remaining}
            return self.async_create_entry(title="", data=updated)

        options = [
            selector.SelectOptionDict(
                value=str(item[CONF_TASK_ID]),
                label=str(item[CONF_TASK_NAME]),
            )
            for item in tasks
        ]
        schema = vol.Schema(
            {
                vol.Required(CONF_SELECTED_TASK): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=options,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )
        return self.async_show_form(step_id="delete_task", data_schema=schema)

    async def async_step_settings(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Edit global default settings."""
        current = self._current()
        if user_input is not None:
            updated = {
                **current,
                CONF_SOON_THRESHOLD_PCT: float(user_input[CONF_SOON_THRESHOLD_PCT]),
            }
            return self.async_create_entry(title="", data=updated)

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SOON_THRESHOLD_PCT,
                    default=current.get(CONF_SOON_THRESHOLD_PCT, DEFAULT_SOON_THRESHOLD_PCT),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1,
                        max=90,
                        step=1,
                        unit_of_measurement="%",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="settings", data_schema=schema)
