---
icon: material/view-dashboard-outline
description: "The Home Assistant REPL dashboard: who is using the Live Server, its usage over the past week, and its controls, added from Home Assistant's Community dashboards or pasted as YAML."
---

# Dashboard

The [Live Server](../configuration/server_install.md) comes with a dashboard for its own entities: usage over the past week, the **Stop running code** button, the **Expose hass** and **Expose sql** switches, and who is connected and what they last ran.

Who is connected - each client's user, address, commands, sessions and data - is on its **Who is connected** card, shown to admins only. The card is `custom:ha-repl-clients-card`, which the integration loads into the frontend along with the dashboard, so it can go on any dashboard too. Other users get no card on this dashboard, and the card itself only says it is for administrators, as the sensors' attributes leave who out.

![The Home Assistant REPL dashboard](../assets/screenshots/dashboard.png)

## Adding It

With the Live Server installed and set up:

1. Go to **Settings → Dashboards** and choose **Add dashboard**
2. Under **Community dashboards**, choose **Home Assistant REPL**
3. Choose **Create**. The title *Home Assistant REPL* and a console icon are filled in, to change first if you like

![Home Assistant REPL under Community dashboards](../assets/screenshots/dashboard_add.png)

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

```yaml title="homeassistant_default.yaml"
--8<-- "homeassistant_default.yaml"
```

[Download it](../assets/dashboards/homeassistant_default.yaml){ download }

## See Also

- [Watching Who Uses It](../configuration/server_install.md#watching-who-uses-it): what each sensor shows
- [Stopping Code and the Log](../configuration/server_install.md#stopping-code-and-the-log)
- [Limiting What Is Exposed](../configuration/server_install.md#limiting-what-is-exposed): the **Expose hass** and **Expose sql** switches, and their time limits
