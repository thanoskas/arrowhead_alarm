"""The actions against a real Home Assistant core, with a fake panel."""
from pathlib import Path

import pytest
import yaml

from custom_components.arrowhead_alarm.const import DOMAIN

from .test_options import panel  # noqa: F401

COMMANDS = ("arm_away", "arm_stay", "disarm", "bypass_zone", "unbypass_zone")


@pytest.mark.parametrize(
    ("service", "data", "command"),
    [
        ("arm_away", {}, "arm_away"),
        ("arm_stay", {}, "arm_stay"),
        ("arm_home", {}, "arm_stay"),
        ("disarm", {}, "disarm"),
        ("bypass_zone", {"zone_number": 2}, "bypass_zone"),
        ("unbypass_zone", {"zone_number": 2}, "unbypass_zone"),
    ],
)
async def test_service_sends_only_its_own_command(hass, panel, service, data, command):  # noqa: F811
    client = panel[1][-1]

    await hass.services.async_call(DOMAIN, service, data, blocking=True)
    await hass.async_block_till_done()

    called = [name for name in COMMANDS if getattr(client, name).await_count]
    assert called == [command]


async def test_refresh_status_polls_the_panel(hass, panel):  # noqa: F811
    client = panel[1][-1]
    before = client.get_status.await_count

    await hass.services.async_call(DOMAIN, "refresh_status", {}, blocking=True)
    await hass.async_block_till_done()

    assert client.get_status.await_count > before


async def test_every_described_service_exists(hass, panel):  # noqa: F811
    path = Path(__file__).parents[1] / "custom_components" / DOMAIN / "services.yaml"
    described = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert set(described) <= set(hass.services.async_services()[DOMAIN])
