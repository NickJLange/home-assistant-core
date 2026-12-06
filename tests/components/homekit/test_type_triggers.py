"""Test different accessory types: Triggers (Programmable Switches)."""

from unittest.mock import MagicMock

from pytest_homeassistant.common import MockConfigEntry, async_get_device_automations

from homeassistant.components.device_automation import DeviceAutomationType
from homeassistant.components.homekit.const import (
    CHAR_CONFIGURED_NAME,
    CHAR_PROGRAMMABLE_SWITCH_EVENT,
    CHAR_SERVICE_LABEL_INDEX,
    SERV_SERVICE_LABEL,
    SERV_STATELESS_PROGRAMMABLE_SWITCH,
)
from homeassistant.components.homekit.type_triggers import DeviceTriggerAccessory
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component


async def test_programmable_switch_button_fires_on_trigger(
    hass: HomeAssistant,
    hk_driver,
    demo_cleanup,
    entity_registry: er.EntityRegistry,
) -> None:
    """Test DeviceTriggerAccessory fires programmable switch event."""
    hk_driver.publish = MagicMock()

    demo_config_entry = MockConfigEntry(domain="domain")
    demo_config_entry.add_to_hass(hass)
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "demo", {"demo": {}})
    await hass.async_block_till_done()
    hass.states.async_set("light.ceiling_lights", STATE_OFF)
    await hass.async_block_till_done()

    entry = entity_registry.async_get("light.ceiling_lights")
    assert entry is not None
    device_id = entry.device_id

    device_triggers = await async_get_device_automations(
        hass, DeviceAutomationType.TRIGGER, device_id
    )
    acc = DeviceTriggerAccessory(
        hass,
        hk_driver,
        "DeviceTriggerAccessory",
        None,
        1,
        None,
        device_id=device_id,
        device_triggers=device_triggers,
    )
    acc.run()
    await acc.async_attach()
    await hass.async_block_till_done()

    assert acc.entity_id is None
    assert acc.device_id is device_id
    assert acc.available is True

    switch_service = acc.get_service(SERV_STATELESS_PROGRAMMABLE_SWITCH)
    configured_name_char = switch_service.get_characteristic(CHAR_CONFIGURED_NAME)
    assert configured_name_char.value == "ceiling lights Changed States"

    hk_driver.publish.reset_mock()
    hass.states.async_set("light.ceiling_lights", STATE_ON)
    await hass.async_block_till_done()
    assert len(hk_driver.publish.mock_calls) == 2  # one for on, one for toggle
    for call in hk_driver.publish.mock_calls:
        char = acc.get_characteristic(call.args[0]["aid"], call.args[0]["iid"])
        assert char.display_name == CHAR_PROGRAMMABLE_SWITCH_EVENT

    hk_driver.publish.reset_mock()
    hass.states.async_set("light.ceiling_lights", STATE_OFF)
    await hass.async_block_till_done()
    assert len(hk_driver.publish.mock_calls) == 2  # one for on, one for toggle
    for call in hk_driver.publish.mock_calls:
        char = acc.get_characteristic(call.args[0]["aid"], call.args[0]["iid"])
        assert char.display_name == CHAR_PROGRAMMABLE_SWITCH_EVENT
    await acc.stop()
    await hass.async_block_till_done()


async def test_programmable_switch_with_integer_subtype(
    hass: HomeAssistant,
    hk_driver,
    demo_cleanup,
    entity_registry: er.EntityRegistry,
) -> None:
    """Test DeviceTriggerAccessory handles a non-string (integer) trigger subtype.

    Integrations such as Hue provide the button number as an ``int`` subtype.
    This previously raised ``AttributeError: 'int' object has no attribute
    'replace'`` and aborted setup of the whole HomeKit bridge.

    Regression test for https://github.com/home-assistant/core/issues/93834
    """
    demo_config_entry = MockConfigEntry(domain="domain")
    demo_config_entry.add_to_hass(hass)
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "demo", {"demo": {}})
    await hass.async_block_till_done()
    hass.states.async_set("light.ceiling_lights", STATE_OFF)
    await hass.async_block_till_done()

    entry = entity_registry.async_get("light.ceiling_lights")
    assert entry is not None
    device_id = entry.device_id

    # An integration such as Hue uses the button number (an int) as the subtype.
    device_triggers = [
        {
            "platform": "device",
            "domain": "hue",
            "device_id": device_id,
            "type": "remote_button_short_release",
            "subtype": 1,
        }
    ]
    acc = DeviceTriggerAccessory(
        hass,
        hk_driver,
        "DeviceTriggerAccessory",
        None,
        1,
        None,
        device_id=device_id,
        device_triggers=device_triggers,
    )

    switch_service = acc.get_service(SERV_STATELESS_PROGRAMMABLE_SWITCH)
    configured_name_char = switch_service.get_characteristic(CHAR_CONFIGURED_NAME)
    assert configured_name_char.value == "Remote Button Short Release 1"


async def test_consolidated_multi_button_switch(
    hass: HomeAssistant,
    hk_driver,
) -> None:
    """Test consolidating single/double/long triggers across multiple buttons."""
    hk_driver.publish = MagicMock()
    device_triggers = [
        {
            "platform": "device",
            "domain": "zha",
            "device_id": "dev_ts0044",
            "type": "remote_button_short_press",
            "subtype": "button_2",
        },
        {
            "platform": "device",
            "domain": "zha",
            "device_id": "dev_ts0044",
            "type": "remote_button_double_press",
            "subtype": "button_2",
        },
        {
            "platform": "device",
            "domain": "zha",
            "device_id": "dev_ts0044",
            "type": "remote_button_long_press",
            "subtype": "button_2",
        },
        {
            "platform": "device",
            "domain": "zha",
            "device_id": "dev_ts0044",
            "type": "remote_button_short_press",
            "subtype": "button_1",
        },
        {
            "platform": "device",
            "domain": "zha",
            "device_id": "dev_ts0044",
            "type": "remote_button_double_press",
            "subtype": "button_1",
        },
        {
            "platform": "device",
            "domain": "zha",
            "device_id": "dev_ts0044",
            "type": "remote_button_long_press",
            "subtype": "button_1",
        },
        {
            "platform": "device",
            "domain": "zha",
            "device_id": "dev_ts0044",
            "type": "device_offline",
            "subtype": "device_offline",
        },
    ]
    acc = DeviceTriggerAccessory(
        hass,
        hk_driver,
        "4 Button Remote",
        None,
        1,
        None,
        device_id="dev_ts0044",
        device_triggers=device_triggers,
        consolidate_triggers=True,
    )

    switch_services = [
        service
        for service in acc.services
        if service.display_name == SERV_STATELESS_PROGRAMMABLE_SWITCH
    ]
    label_services = [
        service
        for service in acc.services
        if service.display_name == SERV_SERVICE_LABEL
    ]
    assert len(switch_services) == 2
    assert len(label_services) == 1

    # Buttons are sorted deterministically: Button 1 before Button 2
    for idx, service in enumerate(switch_services, start=1):
        assert service.get_characteristic(CHAR_CONFIGURED_NAME).value == f"Button {idx}"
        assert service.get_characteristic(CHAR_SERVICE_LABEL_INDEX).value == idx
        event_char = service.get_characteristic(CHAR_PROGRAMMABLE_SWITCH_EVENT)
        assert event_char.to_HAP()["valid-values"] == [0, 1, 2]

    # Firing Button 1 short (0), double (1), long (2) publishes exact HAP values
    for trigger_idx, expected_value in ((0, 0), (1, 1), (2, 2)):
        hk_driver.publish.reset_mock()
        await acc.async_trigger({"trigger": {"idx": str(trigger_idx)}})
        assert len(hk_driver.publish.mock_calls) == 1
        assert hk_driver.publish.mock_calls[0].args[0]["value"] == expected_value


async def test_consolidated_single_button_subtype_equals_type(
    hass: HomeAssistant,
    hk_driver,
) -> None:
    """Test single-button remotes where subtype matches type consolidate to one switch."""
    hk_driver.publish = MagicMock()
    device_triggers = [
        {
            "platform": "device",
            "domain": "zha",
            "device_id": "dev_single",
            "type": "remote_button_double_press",
            "subtype": "remote_button_double_press",
        },
        {
            "platform": "device",
            "domain": "zha",
            "device_id": "dev_single",
            "type": "remote_button_short_press",
            "subtype": "remote_button_short_press",
        },
        {
            "platform": "device",
            "domain": "zha",
            "device_id": "dev_single",
            "type": "remote_button_long_press",
            "subtype": "remote_button_long_press",
        },
        {
            "platform": "device",
            "domain": "zha",
            "device_id": "dev_single",
            "type": "remote_button_long_release",
            "subtype": "remote_button_long_release",
        },
    ]
    acc = DeviceTriggerAccessory(
        hass,
        hk_driver,
        "Single Button",
        None,
        1,
        None,
        device_id="dev_single",
        device_triggers=device_triggers,
        consolidate_triggers=True,
    )

    switch_services = [
        service
        for service in acc.services
        if service.display_name == SERV_STATELESS_PROGRAMMABLE_SWITCH
    ]
    label_services = [
        service
        for service in acc.services
        if service.display_name == SERV_SERVICE_LABEL
    ]
    assert len(switch_services) == 1
    assert len(label_services) == 0
    assert (
        switch_services[0].get_characteristic(CHAR_CONFIGURED_NAME).value == "Button 1"
    )
    event_char = switch_services[0].get_characteristic(CHAR_PROGRAMMABLE_SWITCH_EVENT)
    assert event_char.to_HAP()["valid-values"] == [0, 1, 2]

    for trigger_idx, expected_value in ((0, 1), (1, 0), (2, 2)):
        hk_driver.publish.reset_mock()
        await acc.async_trigger({"trigger": {"idx": trigger_idx}})
        assert hk_driver.publish.mock_calls[0].args[0]["value"] == expected_value


async def test_consolidated_hue_tier_priority_and_unmapped_fallback(
    hass: HomeAssistant,
    hk_driver,
) -> None:
    """Test short_release wins over initial_press and unmapped triggers are preserved."""
    device_triggers = [
        {
            "platform": "device",
            "domain": "hue",
            "device_id": "dev_hue",
            "type": "initial_press",
            "subtype": 1,
        },
        {
            "platform": "device",
            "domain": "hue",
            "device_id": "dev_hue",
            "type": "short_release",
            "subtype": 1,
        },
        {
            "platform": "device",
            "domain": "hue",
            "device_id": "dev_hue",
            "type": "long_press",
            "subtype": 1,
        },
        {
            "platform": "device",
            "domain": "hue",
            "device_id": "dev_hue",
            "type": "long_release",
            "subtype": 1,
        },
        {
            "platform": "device",
            "domain": "hue",
            "device_id": "dev_hue",
            "type": "remote_button_triple_press",
            "subtype": 1,
        },
    ]
    acc = DeviceTriggerAccessory(
        hass,
        hk_driver,
        "Hue Remote",
        None,
        1,
        None,
        device_id="dev_hue",
        device_triggers=device_triggers,
        consolidate_triggers=True,
    )

    switch_services = [
        service
        for service in acc.services
        if service.display_name == SERV_STATELESS_PROGRAMMABLE_SWITCH
    ]
    assert len(switch_services) == 2
    assert (
        switch_services[0].get_characteristic(CHAR_CONFIGURED_NAME).value == "Button 1"
    )
    assert switch_services[0].get_characteristic(
        CHAR_PROGRAMMABLE_SWITCH_EVENT
    ).to_HAP()["valid-values"] == [0, 2]
    assert (
        switch_services[1].get_characteristic(CHAR_CONFIGURED_NAME).value
        == "Remote Button Triple Press 1"
    )
    assert switch_services[1].get_characteristic(
        CHAR_PROGRAMMABLE_SWITCH_EVENT
    ).to_HAP()["valid-values"] == [0]
