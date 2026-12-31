"""Tests for the config flow's risk-acknowledgment gate (see config_flow.py's
own docstring for why) and the separate options flow that holds
expose_hass/expose_sql - editable after setup, not part of that gate.
"""

from __future__ import annotations

from datetime import timedelta

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util

from custom_components.ha_repl_server.const import DOMAIN
from custom_components.ha_repl_server.session import SessionManager
from tests.ha_testing import MockConfigEntry, async_fire_time_changed


def _loaded(hass: HomeAssistant) -> SessionManager:
    """The loaded entry's SessionManager."""
    (entry,) = hass.config_entries.async_loaded_entries(DOMAIN)
    return entry.runtime_data


_ALL_ACKS = {
    "ack_stability": True,
    "ack_sql_not_guaranteed": True,
    "ack_secrets": True,
    "ack_token": True,
}

# What the options form saves for completion's limits, left as they were.
COMPLETE_DEFAULTS = {"complete_limit": 500, "complete_budget_ms": 500}


async def test_user_flow_shows_a_form_first(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    # The feature toggles live in the options flow, not here.
    assert result["data_schema"] is not None
    assert "expose_hass" not in result["data_schema"].schema
    assert "expose_sql" not in result["data_schema"].schema


async def test_user_flow_rejects_submission_missing_an_acknowledgment(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    incomplete = {**_ALL_ACKS, "ack_token": False}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], incomplete)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "ack_required"}


async def test_user_flow_creates_entry_once_every_ack_is_checked(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], _ALL_ACKS)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    # The acknowledgments themselves aren't persisted - they're a one-time
    # gate, not runtime state. Both toggles default on in entry.options.
    assert result["data"] == {}
    assert result["options"] == {"expose_hass": True, "expose_sql": True}


async def test_import_flow_defaults_both_toggles_on_with_no_form(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_IMPORT}, data={}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {}
    assert result["options"] == {"expose_hass": True, "expose_sql": True}


async def test_options_flow_shows_current_values_as_defaults(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={"expose_hass": False, "expose_sql": True})
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    assert result["data_schema"] is not None
    defaults = {
        k.schema: k.default()
        for k in result["data_schema"].schema
        if not k.schema.endswith("_minutes") and k.schema not in ("limits", "shield")
    }
    assert defaults == {"expose_hass": False, "expose_sql": True, "command_log_level": "info"}
    # Completion's limits are in a section of their own, folded away.
    (limits,) = (v for k, v in result["data_schema"].schema.items() if k == "limits")
    assert limits.options == {"collapsed": True}
    assert {k.schema: k.default() for k in limits.schema.schema} == COMPLETE_DEFAULTS


async def test_options_flow_updates_entry_options_and_reloads(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _loaded(hass).has_feature("sql")

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"expose_hass": True, "expose_sql": False}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {
        "expose_hass": True,
        "expose_sql": False,
        "command_log_level": "info",
        **COMPLETE_DEFAULTS,
    }
    # OptionsFlowWithReload reloaded the entry - the session manager was
    # rebuilt with the new settings, not the old ones.
    assert not _loaded(hass).has_feature("sql")


async def _configure(hass: HomeAssistant, entry: MockConfigEntry, **user_input):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    form = result
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "expose_hass": True,
            "expose_sql": True,
            "limits": COMPLETE_DEFAULTS,
            **user_input,
        },
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    return form


async def test_a_time_limit_switches_just_that_capability_off_when_it_runs_out(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)

    await _configure(hass, entry, expose_sql_minutes=30)

    until = dt_util.parse_datetime(entry.options["expose_sql_until"])
    assert until is not None
    assert timedelta(minutes=29) < until - dt_util.utcnow() <= timedelta(minutes=30)
    assert "expose_hass_until" not in entry.options
    assert _loaded(hass).has_feature("sql")

    async_fire_time_changed(hass, until - timedelta(seconds=30))
    await hass.async_block_till_done()
    assert _loaded(hass).has_feature("sql")

    async_fire_time_changed(hass, until + timedelta(seconds=1))
    await hass.async_block_till_done()
    assert not _loaded(hass).has_feature("sql")
    assert "hass" in _loaded(hass).get("default").globals_
    # as if it had been switched off from Configure
    assert entry.options == {
        "expose_hass": True,
        "expose_sql": False,
        "command_log_level": "info",
        **COMPLETE_DEFAULTS,
    }


async def test_a_time_limit_that_ran_out_while_stopped_is_applied_at_setup(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    past = (dt_util.utcnow() - timedelta(minutes=1)).isoformat()
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={"expose_hass": True, "expose_hass_until": past, "expose_sql": True},
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert "hass" not in _loaded(hass).get("default").globals_
    assert _loaded(hass).has_feature("sql")
    assert entry.options == {"expose_hass": False, "expose_sql": True}


async def test_options_form_shows_a_running_limit_and_keeps_or_clears_it(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await _configure(hass, entry, expose_hass_minutes=30)
    until = entry.options["expose_hass_until"]

    # sent back as the form showed it, the limit carries on, not restarts
    form = await _configure(hass, entry, expose_hass_minutes=30)
    suggested = {
        k.schema: k.description["suggested_value"] for k in form["data_schema"].schema if k.schema.endswith("_minutes")
    }
    assert suggested == {"expose_hass_minutes": 30, "expose_sql_minutes": None}
    assert entry.options["expose_hass_until"] == until

    # with no value entered, it stays on
    await _configure(hass, entry)
    assert entry.options == {
        "expose_hass": True,
        "expose_sql": True,
        "command_log_level": "info",
        **COMPLETE_DEFAULTS,
    }

    # and a limit on something switched off is not kept
    await _configure(hass, entry, expose_sql=False, expose_sql_minutes=5)
    assert entry.options == {
        "expose_hass": True,
        "expose_sql": False,
        "command_log_level": "info",
        **COMPLETE_DEFAULTS,
    }


async def test_completion_limits_are_options_the_session_manager_uses(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert (_loaded(hass).complete_limit, _loaded(hass).complete_budget) == (
        500,
        0.5,
    )
    await _configure(hass, entry, limits={"complete_limit": 50, "complete_budget_ms": 200})
    assert entry.options["complete_limit"] == 50
    assert (_loaded(hass).complete_limit, _loaded(hass).complete_budget) == (
        50,
        0.2,
    )


async def test_shielded_entities_are_kept_until_cleared(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)

    chosen = {"hidden_entities": ["switch.vault"], "read_only_entities": ["switch.firewall"]}
    form = await _configure(hass, entry, shield=chosen)
    # Folded away with nothing in it
    (section,) = (v for k, v in form["data_schema"].schema.items() if k == "shield")
    assert section.options == {"collapsed": True}
    assert chosen.items() <= entry.options.items()
    assert _loaded(hass).shield.hidden == {"switch.vault"}

    # A save that says nothing of them changes nothing; it opens showing them
    form = await _configure(hass, entry)
    (section,) = (v for k, v in form["data_schema"].schema.items() if k == "shield")
    assert section.options == {"collapsed": False}
    assert {k.schema: k.description["suggested_value"] for k in section.schema.schema} == chosen
    assert chosen.items() <= entry.options.items()

    await _configure(hass, entry, shield={"read_only_entities": ["switch.firewall"]})
    assert "hidden_entities" not in entry.options
    assert entry.options["read_only_entities"] == ["switch.firewall"]
    await _configure(hass, entry, shield={})
    assert not _loaded(hass).shield


async def test_the_form_can_be_submitted_with_its_limits_left_folded_away(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    """Home Assistant's frontend fills a section from the section's default
    alone, then won't submit while a required field in it is empty."""
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={"complete_limit": 50})
    entry.add_to_hass(hass)

    form = await hass.config_entries.options.async_init(entry.entry_id)

    assert form["data_schema"] is not None
    ((key, limits),) = ((k, v) for k, v in form["data_schema"].schema.items() if k == "limits")
    assert key.default() == {"complete_limit": 50, "complete_budget_ms": 500}
    assert set(key.default()) == {k.schema for k in limits.schema.schema}
