// Home Assistant REPL's dashboard: a dashboard strategy, so it is listed under
// "Community dashboards" when adding a dashboard. The integration serves this
// file and loads it into the frontend (see __init__.py's _async_register_dashboard).
//
// With it, the custom:ha-repl-clients-card card: who is connected, from where,
// and who last sent a command and last left. The sensors count these, but leave
// who out of their attributes, which every user can read: the card asks for it
// with ha_repl_server/clients, which only an admin may send.
//
// The views are built each time the dashboard opens, from the Live Server's own
// entities as the entity registry has them, so renamed entities still show.
// The same layout, as YAML to paste, is docs/assets/dashboards/homeassistant_default.yaml:
// a change to one belongs in the other.

const DOMAIN = "ha_repl_server";
const REPO = "https://github.com/rhizomatics/homeassistant-repl";
const DOCS = "https://homeassistant-repl.rhizomatics.org.uk";
const TYPE = "ha-repl";

/** entity ids of the Live Server's entities, by translation key (its `key` in entity.py) */
function liveServerEntities(hass) {
  const ids = {};
  for (const entity of Object.values(hass.entities || {})) {
    if (entity.platform === DOMAIN && entity.translation_key) ids[entity.translation_key] = entity.entity_id;
  }
  return ids;
}

/** Marketplace's update entity for this repository, if it was installed from there */
function updateEntity(hass) {
  return Object.keys(hass.states).find((id) => {
    const url = (id.startsWith("update.") && hass.states[id].attributes.release_url) || "";
    return url === REPO || url.startsWith(`${REPO}/`);
  });
}

const usageGraph = (title) => (entity) => ({
  type: "statistics-graph",
  title,
  entities: [entity],
  days_to_show: 7,
  period: "day",
  chart_type: "bar",
  stat_types: ["change"],
});

const tile = (entity, extra = {}) => ({
  type: "tile",
  entity,
  name: { type: "entity" },
  vertical: false,
  features_position: "bottom",
  ...extra,
});

const section = (heading, cards) => ({
  type: "grid",
  cards: [{ type: "heading", heading, heading_style: "title" }, ...cards],
});

const header = {
  card: {
    type: "markdown",
    text_only: true,
    content:
      `<a href="${DOCS}" target="_blank"><img src="${DOCS}/assets/icon.png" width="96" height="96" ` +
      `style="object-fit: contain; vertical-align: middle; margin-right: 10px;"/></a> ` +
      `<span style="font-size: 2em; font-weight: bold; vertical-align: middle;">` +
      "Monitor and control usage of the Live Server for the `ha-repl` developer shell.</span>",
  },
  layout: "center",
  badges_position: "bottom",
  badges_wrap: "scroll",
};

const helpBadge = {
  type: "shortcut",
  text: "Help",
  icon: "mdi:help-box",
  tap_action: { action: "url", url_path: `${DOCS}/help/` },
};

function notSetUp() {
  return {
    type: "sections",
    title: "REPL Control",
    icon: "mdi:console",
    header,
    badges: [helpBadge],
    sections: [
      {
        type: "grid",
        cards: [
          {
            type: "markdown",
            content:
              "The Home Assistant REPL Live Server isn't set up here, or its entities are disabled. " +
              `See [Server Installation](${DOCS}/configuration/server_install/).`,
          },
        ],
      },
    ],
  };
}

const CLIENTS_CARD = "ha-repl-clients-card";

/** The clients card, refreshed when any of `entities` (the activity sensors) changes */
const clientsCard = (entities) => ({
  type: `custom:${CLIENTS_CARD}`,
  entities,
  grid_options: { columns: 12 },
});

function kib(bytes) {
  return `${(bytes / 1024).toFixed(1)} KiB`;
}

class HaReplClientsCard extends HTMLElement {
  setConfig(config) {
    this._config = { entities: [], ...config };
    this._watched = undefined;
  }

  getCardSize() {
    return 3;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  set hass(hass) {
    this._hass = hass;
    // Asked again only when an activity sensor has changed, not on every state change
    const watched = this._config.entities.map((id) => hass.states[id]);
    if (this._watched && watched.every((state, i) => state === this._watched[i])) return;
    this._watched = watched;
    this._load();
  }

  async _load() {
    const asked = (this._asked = (this._asked || 0) + 1);
    let found;
    let problem;
    if (!this._hass.user || !this._hass.user.is_admin) {
      problem = "Only administrators can see who is connected.";
    } else {
      try {
        found = await this._hass.callWS({ type: "ha_repl_server/clients" });
      } catch (err) {
        problem = (err && err.message) || String(err);
      }
    }
    if (asked === this._asked) this._render(found, problem);
  }

  _when(iso) {
    if (!iso) return "-";
    const language = (this._hass.locale && this._hass.locale.language) || this._hass.language;
    return new Date(iso).toLocaleString(language);
  }

  _render(found, problem) {
    const el = (tag, text, attrs = {}) => {
      const node = document.createElement(tag);
      if (text !== undefined) node.textContent = text; // never as HTML: user names are anyone's to choose
      Object.assign(node, attrs);
      return node;
    };
    const card = el("ha-card", undefined, { header: this._config.title || "Who is connected" });
    const body = el("div", undefined, { className: "card-content" });
    card.append(body);
    if (problem) {
      body.append(el("p", problem));
    } else if (!found.clients.length) {
      body.append(el("p", "Nobody is connected."));
    } else {
      const table = el("table");
      const head = el("tr");
      for (const name of ["User", "Address", "Connected", "Commands", "Last command", "Sessions", "In / out"]) {
        head.append(el("th", name));
      }
      table.append(head);
      for (const c of found.clients) {
        const row = el("tr");
        for (const text of [
          c.user,
          c.address || "-",
          this._when(c.connected),
          String(c.commands),
          this._when(c.last_command),
          c.sessions.join(", ") || "-",
          `${kib(c.bytes_in)} / ${kib(c.bytes_out)}`,
        ]) {
          row.append(el("td", text));
        }
        table.append(row);
      }
      const scroll = el("div", undefined, { className: "scroll" });
      scroll.append(table);
      body.append(scroll);
    }
    if (found && found.last_command) {
      const last = found.last_command;
      const where = last.session ? ` in session ${last.session}` : "";
      body.append(el("p", `Last command: ${last.command_type} by ${last.user}${where}, ${this._when(last.at)}`));
    }
    if (found && found.last_disconnected) {
      const left = found.last_disconnected;
      body.append(el("p", `Last disconnected: ${left.user || "-"}, ${this._when(left.at)}`));
    }
    const style = el(
      "style",
      "table { width: 100%; border-collapse: collapse; }" +
        ".scroll { overflow-x: auto; }" +
        "th, td { text-align: left; padding: 4px 12px 4px 0; vertical-align: top; white-space: nowrap; }" +
        "th { color: var(--secondary-text-color); font-weight: 500; }" +
        "p { margin: 8px 0 0; color: var(--secondary-text-color); }",
    );
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this.shadowRoot.replaceChildren(style, card);
  }
}

if (!customElements.get(CLIENTS_CARD)) customElements.define(CLIENTS_CARD, HaReplClientsCard);
window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c && c.type === CLIENTS_CARD)) {
  window.customCards.push({
    type: CLIENTS_CARD,
    name: "Home Assistant REPL clients",
    description: "Who is connected to the Live Server, from where, and who last sent a command. Admins only.",
    documentationURL: `${DOCS}/usage/dashboard/`,
  });
}

class HaReplDashboardStrategy extends HTMLElement {
  // Filled in for the new dashboard when it is picked from Community dashboards
  // (a frontend from Home Assistant 2026.12 on asks for these; older ones don't)
  static getCreateSuggestions() {
    return { title: "Home Assistant REPL", icon: "mdi:console" };
  }

  static async generate(config, hass) {
    const e = liveServerEntities(hass);
    const title = config.title || "Home Assistant REPL";
    if (!Object.keys(e).length) return { title, views: [notSetUp()] };

    // Entities a user has disabled aren't in the registry the frontend has: leave their cards out.
    const when = (key, card) => (e[key] ? [card(e[key])] : []);
    const update = updateEntity(hass);
    // Who is connected is for admins only: the card says so to anyone else, so leave it out for them
    const activity = ["clients", "last_command", "last_disconnected", "data_received"].filter((k) => e[k]);
    const clients = hass.user && hass.user.is_admin ? [clientsCard(activity.map((k) => e[k]))] : [];

    return {
      title,
      views: [
        {
          type: "sections",
          title: "REPL Control",
          path: "control",
          icon: "mdi:console",
          show_icon_and_title: true,
          header,
          badges: [
            ...(update ? [{ type: "entity", entity: update, show_name: true }] : []),
            ...when("clients", (entity) => ({ type: "entity", entity })),
            ...when("last_disconnected", (entity) => ({
              type: "entity",
              entity,
              show_name: true,
              show_state: true,
              show_icon: true,
              name: { type: "entity" },
            })),
            helpBadge,
          ],
          sections: [
            section("Usage - Past Week", [
              ...when("commands", usageGraph("Commands")),
              ...when("data_received", usageGraph("Data received")),
              ...when("data_sent", usageGraph("Data sent")),
            ]),
            section("Controls", [
              ...when("stop", (entity) =>
                tile(entity, { show_entity_picture: true, hide_state: true, features: [{ type: "button" }] }),
              ),
              ...when("expose_hass", (entity) => tile(entity, { features: [{ type: "toggle" }] })),
              ...when("expose_sql", (entity) => tile(entity, { features: [{ type: "toggle" }] })),
            ]),
            section("Sessions", [
              ...when("running", (entity) => ({ type: "alert", entity, name: { type: "entity" }, vertical: false })),
              ...when("sessions", (entity) => tile(entity)),
              ...when("connected_since", (entity) => tile(entity)),
              ...when("last_command", (entity) => tile(entity)),
              ...when("last_command", (entity) =>
                tile(entity, {
                  state_content: ["command_type", "session"],
                  grid_options: { rows: 1, columns: 12 },
                }),
              ),
              ...clients,
            ]),
          ],
        },
      ],
    };
  }
}

if (!customElements.get(`ll-strategy-dashboard-${TYPE}`)) {
  customElements.define(`ll-strategy-dashboard-${TYPE}`, HaReplDashboardStrategy);
}
window.customStrategies = window.customStrategies || [];
if (!window.customStrategies.some((s) => s && s.type === TYPE)) {
  window.customStrategies.push({
    type: TYPE,
    strategyType: "dashboard",
    name: "Home Assistant REPL",
    description: "Who is using the Live Server for the ha-repl shell, and its controls.",
    documentationURL: `${DOCS}/usage/dashboard/`,
  });
}
