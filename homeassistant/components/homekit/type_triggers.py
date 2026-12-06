"""Class to hold all sensor accessories."""

import logging
import re
from typing import Any, override

from pyhap.const import CATEGORY_SENSOR
from pyhap.util import callback as pyhap_callback

from homeassistant.core import CALLBACK_TYPE, Context, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.trigger import async_initialize_triggers

from .accessories import TYPES, HomeAccessory
from .aidmanager import get_system_unique_id
from .const import (
    CHAR_CONFIGURED_NAME,
    CHAR_NAME,
    CHAR_PROGRAMMABLE_SWITCH_EVENT,
    CHAR_SERVICE_LABEL_INDEX,
    CHAR_SERVICE_LABEL_NAMESPACE,
    SERV_SERVICE_LABEL,
    SERV_STATELESS_PROGRAMMABLE_SWITCH,
)
from .util import cleanup_name_for_homekit

_LOGGER = logging.getLogger(__name__)

# Single-press tiers: only the highest-priority tier present on a button is
# bound so devices emitting both initial_press and short_release do not double-fire.
_SINGLE_PRESS_TIER_1 = frozenset(
    {
        "remote_button_short_press",
        "button_short_press",
        "short_press",
        "single",
        "single_press",
        "pressed",
    }
)
_SINGLE_PRESS_TIER_2 = frozenset(
    {
        "remote_button_short_release",
        "button_short_release",
        "short_release",
    }
)
_SINGLE_PRESS_TIER_3 = frozenset({"initial_press", "btn_down"})
_DOUBLE_PRESS_TYPES = frozenset(
    {
        "remote_button_double_press",
        "button_double_press",
        "double_press",
        "double",
        "multi_press_2",
    }
)
_LONG_PRESS_TYPES = frozenset(
    {
        "remote_button_long_press",
        "button_long_press",
        "long_press",
        "hold",
        "held_down",
        "long",
    }
)
_LONG_RELEASE_TYPES = frozenset(
    {
        "remote_button_long_release",
        "button_long_release",
        "long_release",
    }
)
_IGNORED_AUXILIARY_TYPES = frozenset({"device_offline", "repeat", "continuous_press"})
_ALL_CONSOLIDATED_PRESS_TYPES = (
    _SINGLE_PRESS_TIER_1
    | _SINGLE_PRESS_TIER_2
    | _SINGLE_PRESS_TIER_3
    | _DOUBLE_PRESS_TYPES
    | _LONG_PRESS_TYPES
)
_HAP_EVENT_NAMES = {
    0: "SinglePress",
    1: "DoublePress",
    2: "LongPress",
}


def _natural_sort_key(value: str) -> list[int | str]:
    """Sort button identifiers naturally (e.g. button_2 before button_10)."""
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", value)]


def _format_button_label(subtype: str) -> str:
    """Format a button subtype into a HomeKit button label."""
    if subtype.isdigit():
        return f"Button {subtype}"
    return subtype.replace("_", " ").title()


@TYPES.register("DeviceTriggerAccessory")
class DeviceTriggerAccessory(HomeAccessory):
    """Generate a Programmable switch."""

    def __init__(
        self,
        *args: Any,
        device_triggers: list[dict[str, Any]] | None = None,
        device_id: str | None = None,
        consolidate_triggers: bool = False,
    ) -> None:
        """Initialize a Programmable switch accessory object."""
        super().__init__(*args, category=CATEGORY_SENSOR, device_id=device_id)
        assert device_triggers is not None
        self._device_triggers = device_triggers
        self._remove_triggers: CALLBACK_TYPE | None = None
        self.triggers = []
        self._trigger_values: list[int] = []
        ent_reg = er.async_get(self.hass)
        if consolidate_triggers and self._init_consolidated_triggers(
            device_triggers, ent_reg
        ):
            return
        for idx, trigger in enumerate(device_triggers):
            self._add_legacy_trigger_service(trigger, ent_reg, idx + 1)

    def _add_legacy_trigger_service(
        self,
        trigger: dict[str, Any],
        ent_reg: er.EntityRegistry,
        service_label_index: int,
    ) -> None:
        """Create a single-press programmable switch service for one trigger."""
        type_: str = trigger["type"]
        subtype: str | int | None = trigger.get("subtype")
        unique_id = f"{type_}-{subtype or ''}"
        entity_id: str | None = None
        if (entity_id_or_uuid := trigger.get("entity_id")) and (
            entry := ent_reg.async_get(entity_id_or_uuid)
        ):
            unique_id += (
                f"-entity_unique_id:{get_system_unique_id(entry, entry.unique_id)}"
            )
            entity_id = entry.entity_id
        trigger_name_parts = []
        if entity_id and (state := self.hass.states.get(entity_id)):
            trigger_name_parts.append(state.name)
        trigger_name_parts.append(type_.replace("_", " ").title())
        if subtype:
            trigger_name_parts.append(str(subtype).replace("_", " ").title())
        trigger_name = cleanup_name_for_homekit(" ".join(trigger_name_parts))
        serv_stateless_switch = self.add_preload_service(
            SERV_STATELESS_PROGRAMMABLE_SWITCH,
            [CHAR_NAME, CHAR_CONFIGURED_NAME, CHAR_SERVICE_LABEL_INDEX],
            unique_id=unique_id,
        )
        self.triggers.append(
            serv_stateless_switch.configure_char(
                CHAR_PROGRAMMABLE_SWITCH_EVENT,
                value=0,
                valid_values={"Trigger": 0},
            )
        )
        self._trigger_values.append(0)
        serv_stateless_switch.configure_char(CHAR_NAME, value=trigger_name)
        serv_stateless_switch.configure_char(CHAR_CONFIGURED_NAME, value=trigger_name)
        serv_stateless_switch.configure_char(
            CHAR_SERVICE_LABEL_INDEX, value=service_label_index
        )
        serv_service_label = self.add_preload_service(
            SERV_SERVICE_LABEL, unique_id=unique_id
        )
        serv_service_label.configure_char(CHAR_SERVICE_LABEL_NAMESPACE, value=1)
        serv_stateless_switch.add_linked_service(serv_service_label)

    def _init_consolidated_triggers(
        self,
        device_triggers: list[dict[str, Any]],
        ent_reg: er.EntityRegistry,
    ) -> bool:
        """Consolidate mapped button presses per button into Single/Double/Long."""
        press_groups: dict[str, list[dict[str, Any]]] = {}
        fallback_triggers: list[dict[str, Any]] = []
        long_release_triggers: list[tuple[str, dict[str, Any]]] = []

        for trigger in device_triggers:
            type_: str = trigger["type"]
            if trigger.get("entity_id"):
                fallback_triggers.append(trigger)
                continue
            if type_ in _IGNORED_AUXILIARY_TYPES:
                continue
            raw_subtype = trigger.get("subtype")
            subtype = str(raw_subtype) if raw_subtype is not None else "button_1"
            if (
                not subtype
                or subtype == type_
                or subtype in _ALL_CONSOLIDATED_PRESS_TYPES
                or subtype in _LONG_RELEASE_TYPES
            ):
                subtype = "button_1"
            if type_ in _ALL_CONSOLIDATED_PRESS_TYPES:
                press_groups.setdefault(subtype, []).append(trigger)
            elif type_ in _LONG_RELEASE_TYPES:
                long_release_triggers.append((subtype, trigger))
            else:
                fallback_triggers.append(trigger)

        if not press_groups:
            return False

        # Only keep a long_release trigger if its button has no long_press trigger
        for subtype, trigger in long_release_triggers:
            group_types = {t["type"] for t in press_groups.get(subtype, ())}
            if not (group_types & _LONG_PRESS_TYPES):
                fallback_triggers.append(trigger)

        consolidated_buttons: list[
            tuple[str, str, list[tuple[dict[str, Any], int]]]
        ] = []
        for subtype, triggers in sorted(
            press_groups.items(), key=lambda item: _natural_sort_key(item[0])
        ):
            types_present = {t["type"] for t in triggers}
            if types_present & _SINGLE_PRESS_TIER_1:
                single_types = _SINGLE_PRESS_TIER_1
            elif types_present & _SINGLE_PRESS_TIER_2:
                single_types = _SINGLE_PRESS_TIER_2
            else:
                single_types = _SINGLE_PRESS_TIER_3

            entries: list[tuple[dict[str, Any], int]] = []
            for trigger in triggers:
                t_type = trigger["type"]
                if t_type in single_types:
                    entries.append((trigger, 0))
                elif t_type in _DOUBLE_PRESS_TYPES:
                    entries.append((trigger, 1))
                elif t_type in _LONG_PRESS_TYPES:
                    entries.append((trigger, 2))
            if entries:
                consolidated_buttons.append(
                    (
                        f"consolidated-{subtype}",
                        _format_button_label(subtype),
                        entries,
                    )
                )

        if not consolidated_buttons:
            return False

        total_services = len(consolidated_buttons) + len(fallback_triggers)
        multi_service = total_services > 1
        serv_service_label = None
        if multi_service:
            serv_service_label = self.add_preload_service(
                SERV_SERVICE_LABEL, unique_id="consolidated_service_label"
            )
            serv_service_label.configure_char(CHAR_SERVICE_LABEL_NAMESPACE, value=1)

        active_triggers: list[dict[str, Any]] = []
        next_index = 1
        for unique_id, raw_name, entries in consolidated_buttons:
            button_name = cleanup_name_for_homekit(raw_name)
            chars = [CHAR_NAME, CHAR_CONFIGURED_NAME]
            if multi_service:
                chars.append(CHAR_SERVICE_LABEL_INDEX)
            serv_stateless_switch = self.add_preload_service(
                SERV_STATELESS_PROGRAMMABLE_SWITCH,
                chars,
                unique_id=unique_id,
            )
            valid_hap_values = sorted({hap_val for _, hap_val in entries})
            char_event = serv_stateless_switch.configure_char(
                CHAR_PROGRAMMABLE_SWITCH_EVENT,
                valid_values={_HAP_EVENT_NAMES[v]: v for v in valid_hap_values},
            )
            serv_stateless_switch.configure_char(CHAR_NAME, value=button_name)
            serv_stateless_switch.configure_char(
                CHAR_CONFIGURED_NAME, value=button_name
            )
            if serv_service_label is not None:
                serv_stateless_switch.configure_char(
                    CHAR_SERVICE_LABEL_INDEX, value=next_index
                )
                serv_stateless_switch.add_linked_service(serv_service_label)
            next_index += 1
            for trigger, hap_val in entries:
                active_triggers.append(trigger)
                self.triggers.append(char_event)
                self._trigger_values.append(hap_val)

        for trigger in fallback_triggers:
            self._add_legacy_trigger_service(trigger, ent_reg, next_index)
            active_triggers.append(trigger)
            next_index += 1

        self._device_triggers = active_triggers
        return True

    @callback
    def _remove_triggers_if_configured(self) -> None:
        if self._remove_triggers:
            self._remove_triggers()
            self._remove_triggers = None

    async def async_attach(self) -> None:
        """Start the accessory."""
        self._remove_triggers_if_configured()
        self._remove_triggers = await async_initialize_triggers(
            self.hass,
            self._device_triggers,
            self.async_trigger,
            "homekit",
            self.display_name,
            _LOGGER.log,
        )

    @pyhap_callback  # type: ignore[untyped-decorator]
    @callback
    @override
    def run(self) -> None:
        """Run the accessory."""
        # Triggers have not entities so we do not call super().run()

    async def async_trigger(
        self,
        run_variables: dict[str, Any],
        context: Context | None = None,
        skip_condition: bool = False,
    ) -> None:
        """Trigger button press.

        This method is a coroutine.
        """
        reason = ""
        if "trigger" in run_variables and "description" in run_variables["trigger"]:
            reason = f" by {run_variables['trigger']['description']}"
        _LOGGER.debug("Button triggered%s - %s", reason, run_variables)
        idx = int(run_variables["trigger"]["idx"])
        self.triggers[idx].set_value(self._trigger_values[idx])

    @callback
    @override
    def async_stop(self) -> None:
        """Handle accessory driver stop event."""
        self._remove_triggers_if_configured()
        super().async_stop()

    @property
    @override
    def available(self) -> bool:
        """Return available."""
        return True
