"""Home Assistant's test helpers, from whichever package provides them for the Home Assistant
installed: pytest-homeassistant (`pytest_homeassistant`), published by Home Assistant itself from
2026.11, or pytest-homeassistant-custom-component before that. Remove once the oldest supported
Home Assistant has the first, importing from `pytest_homeassistant` directly (same model as
supernotify, hq-private#85)."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # One declaration for type checkers, from the locked package: the fallback below would
    # otherwise redefine every name (as in autoarm's tests/ha_testing.py)
    from pytest_homeassistant.common import (
        MockConfigEntry,
        MockEntity,
        MockUser,
        async_fire_time_changed,
        mock_restore_cache_with_extra_data,
        setup_test_component_platform,
    )
    from pytest_homeassistant.components.recorder.common import async_wait_recording_done
else:
    try:
        from pytest_homeassistant.common import (
            MockConfigEntry,
            MockEntity,
            MockUser,
            async_fire_time_changed,
            mock_restore_cache_with_extra_data,
            setup_test_component_platform,
        )
        from pytest_homeassistant.components.recorder.common import async_wait_recording_done
    except ImportError:
        from pytest_homeassistant_custom_component.common import (
            MockConfigEntry,
            MockEntity,
            MockUser,
            async_fire_time_changed,
            mock_restore_cache_with_extra_data,
            setup_test_component_platform,
        )
        from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

__all__ = [
    "MockConfigEntry",
    "MockEntity",
    "MockUser",
    "async_fire_time_changed",
    "async_wait_recording_done",
    "mock_restore_cache_with_extra_data",
    "setup_test_component_platform",
]
