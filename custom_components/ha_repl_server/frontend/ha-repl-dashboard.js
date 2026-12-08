// Home Assistant REPL's dashboard: a dashboard strategy, so it is listed under
// "Community dashboards" when adding a dashboard. The integration serves this
// file and loads it into the frontend (see __init__.py's _async_register_dashboard).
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
                  state_content: ["command_type", "user", "session"],
                  grid_options: { rows: 1, columns: 12 },
                }),
              ),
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
