# Dashboard

The [Live Server](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/index.md) comes with a dashboard for its own entities: usage over the past week, the **Stop running code** button, the **Expose hass** and **Expose sql** switches, and who is connected and what they last ran.

Who is connected - each client's user, address, commands, sessions and data - is on its **Who is connected** card, shown to admins only. The card is `custom:ha-repl-clients-card`, which the integration loads into the frontend along with the dashboard, so it can go on any dashboard too. Other users get no card on this dashboard, and the card itself only says it is for administrators, as the sensors' attributes leave who out.

## Adding It

With the Live Server installed and set up:

1. Go to **Settings → Dashboards** and choose **Add dashboard**
1. Under **Community dashboards**, choose **Home Assistant REPL**
1. Choose **Create**. The title *Home Assistant REPL* and a console icon are filled in, to change first if you like

The integration adds the dashboard to that list itself: nothing else needs installing. Its cards are worked out each time it opens, from the Live Server's entities as Home Assistant has them, so entities that have been renamed still show, and any that have been disabled are left out. A badge for the Marketplace's update entity is shown when Home Assistant REPL was installed from the Marketplace.

The usage graphs come from Home Assistant's long-term statistics, which are compiled every hour, so on a new install they show *No statistics found* until the first hour is out.

Since it shows who uses a shell that can run any Python in Home Assistant, think about choosing **Admin only** for it in its settings.

## Changing It

Until it is changed, the dashboard is drawn from the integration's own layout each time it opens, so an upgrade that changes the layout shows at once.

To change it, open it, choose the pencil icon, then **Take control** from the ⋮ menu of the *Edit dashboard* dialog. Home Assistant replaces it with an ordinary dashboard holding the same cards, to edit like any other. From then on it is yours: the integration never writes to a dashboard, so neither an upgrade nor a restart overwrites what you have changed, and it no longer follows changes to the integration's layout.

To go back to the integration's layout, or to pick up a newer one after taking control, add the dashboard again from **Community dashboards**, and delete the old one once you have what you wanted from it.

## As YAML

The same dashboard, to paste in rather than add from the list: for a dashboard in YAML mode, or to start from a copy.

Add an empty dashboard, open it, choose **Edit dashboard → Raw configuration editor** from the pencil icon, and paste this in place of what is there. The entity ids are those Home Assistant gives the Live Server's entities, so change any that have been renamed. The first badge is the Marketplace's update entity: change it to yours, or take it out.

homeassistant_default.yaml

```yaml
views:
  - type: sections
    sections:
      - type: grid
        cards:
          - type: heading
            heading_style: title
            heading: Usage - Past Week
          - type: statistics-graph
            title: Commands
            entities:
              - sensor.home_assistant_repl_live_server_commands
            days_to_show: 7
            period: day
            chart_type: bar
            stat_types:
              - change
          - type: statistics-graph
            title: Data received
            entities:
              - sensor.home_assistant_repl_live_server_data_received
            days_to_show: 7
            period: day
            chart_type: bar
            stat_types:
              - change
          - type: statistics-graph
            title: Data sent
            entities:
              - sensor.home_assistant_repl_live_server_data_sent
            days_to_show: 7
            period: day
            chart_type: bar
            stat_types:
              - change
      - type: grid
        cards:
          - type: heading
            heading: Controls
            heading_style: title
          - type: tile
            entity: button.home_assistant_repl_live_server_stop_running_code
            name:
              type: entity
            show_entity_picture: true
            hide_state: true
            vertical: false
            features:
              - type: button
            features_position: bottom
          - type: tile
            entity: switch.home_assistant_repl_live_server_expose_hass
            name:
              type: entity
            vertical: false
            features:
              - type: toggle
            features_position: bottom
          - type: tile
            entity: switch.home_assistant_repl_live_server_expose_sql
            name:
              type: entity
            vertical: false
            features:
              - type: toggle
            features_position: bottom
      - type: grid
        cards:
          - type: heading
            heading: Sessions
            heading_style: title
          - type: alert
            entity: binary_sensor.home_assistant_repl_live_server_running_code
            name:
              type: entity
            vertical: false
          - type: tile
            entity: sensor.home_assistant_repl_live_server_sessions
            name:
              type: entity
            vertical: false
            features_position: bottom
          - type: tile
            entity: sensor.home_assistant_repl_live_server_connected_since
            name:
              type: entity
            vertical: false
            features_position: bottom
          - type: tile
            entity: sensor.home_assistant_repl_live_server_last_command
            name:
              type: entity
            vertical: false
            features_position: bottom
          - type: tile
            entity: sensor.home_assistant_repl_live_server_last_command
            name:
              type: entity
            state_content:
              - command_type
              - session
            vertical: false
            features_position: bottom
            grid_options:
              rows: 1
              columns: 12
          - type: custom:ha-repl-clients-card
            entities:
              - sensor.home_assistant_repl_live_server_connected_clients
              - sensor.home_assistant_repl_live_server_last_command
              - sensor.home_assistant_repl_live_server_last_disconnected
              - sensor.home_assistant_repl_live_server_data_received
            grid_options:
              columns: 12
    badges:
      - type: entity
        entity: update.home_assistant_shell_update
        show_name: true
      - type: entity
        entity: sensor.home_assistant_repl_live_server_connected_clients
      - type: entity
        show_name: true
        show_state: true
        show_icon: true
        entity: sensor.home_assistant_repl_live_server_last_disconnected
        name:
          type: entity
      - type: shortcut
        text: Help
        icon: mdi:help-box
        tap_action:
          action: url
          name: Help
          url_path: https://homeassistant-repl.rhizomatics.org.uk/help/
    header:
      card:
        type: markdown
        text_only: true
        content: >-
          <a href="https://homeassistant-repl.rhizomatics.org.uk"
          target="_blank">
            <img src="https://homeassistant-repl.rhizomatics.org.uk/assets/icon.png" width="96" height="96" style="object-fit: contain; vertical-align: middle; margin-right: 10px;"/>
          </a> <span style="font-size: 2em; font-weight: bold; vertical-align:
          middle;">Monitor and control usage of the Live Server for the
          `ha-repl` developer shell.</span>
        title: Home Assistant REPL
      layout: center
      badges_position: bottom
      badges_wrap: scroll
    title: REPL Control
    icon: mdi:console
    cards: []
    show_icon_and_title: true
```

[Download it](https://homeassistant-repl.rhizomatics.org.uk/assets/dashboards/homeassistant_default.yaml)

## See Also

- [Watching Who Uses It](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#watching-who-uses-it): what each sensor shows
- [Stopping Code and the Log](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#stopping-code-and-the-log)
- [Limiting What Is Exposed](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#limiting-what-is-exposed): the **Expose hass** and **Expose sql** switches, and their time limits
