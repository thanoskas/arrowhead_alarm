"""The options flow against a real Home Assistant core, with a fake panel."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.arrowhead_alarm.const import DOMAIN

FORM = {
    "scan_interval": 30,
    "auto_detect_zones": True,
    "max_zones": 8,
    "areas": "1",
    "max_outputs": 2,
}


def make_client(*_args, **_kwargs):
    client = MagicMock()
    client.is_connected = True
    client.firmware_version = "10.3.51"
    client.protocol_mode = 4
    client.supports_mode_4 = client.mode_4_features_active = True
    client._status = {"armed": False, "alarm": False, "ready_to_arm": True}
    client.connect = AsyncMock(return_value=True)
    client.disconnect = AsyncMock()
    client.get_status = AsyncMock(side_effect=lambda: client._status)
    client.query_unsealed_zones = AsyncMock(return_value=[])
    for command in ("arm_away", "arm_stay", "disarm", "bypass_zone", "unbypass_zone"):
        setattr(client, command, AsyncMock(return_value=True))
    return client


@pytest.fixture
async def panel(hass):
    """Set up the integration; yields the entry and every client it created."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=3,
        data={
            "host": "192.168.1.50",
            "port": 9000,
            "user_pin": "1 123",
            "auto_detect_zones": True,
            "max_zones": 8,
            "areas": [1],
            "max_outputs": 2,
            "detected_zones": [1, 2, 3],
        },
        options={"zone_names": {"zone_1_name": "Front Door"}},
    )
    entry.add_to_hass(hass)
    clients = []

    def new_client(*args, **kwargs):
        clients.append(make_client())
        return clients[-1]

    with patch("custom_components.arrowhead_alarm.ArrowheadECiClient", side_effect=new_client):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        yield entry, clients
        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


async def save(hass, entry, **changes):
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {**FORM, **changes}
    )
    await hass.async_block_till_done()
    return result


def zones(hass, entry):
    return sorted(hass.data[DOMAIN][entry.entry_id]["coordinator"].data["zones"])


async def test_every_save_reloads_exactly_once(hass, panel):
    entry, clients = panel
    for count, interval in enumerate((40, 50, 60), start=2):
        await save(hass, entry, scan_interval=interval)
        assert len(clients) == count
    assert all(c.disconnect.await_count for c in clients[:-1])


async def test_saving_keeps_zone_names(hass, panel):
    entry, _ = panel
    await save(hass, entry, scan_interval=40)
    assert entry.options["zone_names"] == {"zone_1_name": "Front Door"}


async def test_zones_areas_and_outputs_take_effect(hass, panel):
    entry, clients = panel
    assert zones(hass, entry) == [1, 2, 3]

    await save(hass, entry, auto_detect_zones=False, max_zones=5, areas="1, 2", max_outputs=4)

    assert zones(hass, entry) == [1, 2, 3, 4, 5]
    assert sorted(clients[-1]._status["outputs"]) == [1, 2, 3, 4]
    assert hass.data[DOMAIN][entry.entry_id]["coordinator"].data["configured_areas_detected"] == [1, 2]


@pytest.mark.parametrize("areas", ["", "abc", "0", "33", "1,,2"])
async def test_invalid_areas_are_refused(hass, panel, areas):
    entry, clients = panel
    result = await save(hass, entry, areas=areas)
    assert result["errors"] == {"areas": "invalid_areas"}
    assert len(clients) == 1


async def test_services_reach_the_panel_after_a_reload(hass, panel):
    entry, clients = panel
    await save(hass, entry, scan_interval=40)
    clients[0].is_connected = False

    await hass.services.async_call(DOMAIN, "bypass_zone", {"zone_number": 2}, blocking=True)

    clients[1].bypass_zone.assert_awaited()
    clients[0].bypass_zone.assert_not_awaited()
