"""Constants for Home Assistant REPL."""

DOMAIN = "ha_repl_server"
DEFAULT_SESSION = "default"

# What the integration's options can switch on and off: `expose_<name>`,
# with `expose_<name>_until` (an ISO time) when it is on only for a while.
CAPABILITIES = ("hass", "sql")

# The options listing entities kept from shells (see shield.py).
HIDDEN_ENTITIES = "hidden_entities"
READ_ONLY_ENTITIES = "read_only_entities"

# Rows a query gives back unless it says otherwise.
DEFAULT_MAX_ROWS = 1000

# Completion's limits, as the integration's options give them.
DEFAULT_COMPLETE_LIMIT = 500
DEFAULT_COMPLETE_BUDGET_MS = 500

# The level commands are logged at, as the integration's options give it (see activity.py)
DEFAULT_COMMAND_LOG_LEVEL = "info"
