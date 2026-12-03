# Rise on the living duchy: engine API (`rise-world-2`, PROVISIONAL, 2 and 3 December 2026)

Module: `FulcrumEngine/runtime/rise_world.py`. Numbers: `FulcrumEngine/data/rise_world.json`.
Design and status: `docs/engine/LIVING_WORLD_DESIGN.md`, section "The Rise of... You on the living duchy".

The engine decides every outcome. The app sends commands and shows the views; it never changes the game
dictionary itself.

## Profiles

| Profile | What it is |
| --- | --- |
| `rise-world-2` (default from 3 December 2026) | `rise-world-1` with everyday play: free text also reads the everyday verbs (`freetext-2`, below), every household stores the water it fetches (`water-1`), and the region's carrier really calls at the player's place and at the place the founder is visiting, so the household can buy and sell with it |
| `rise-world-1` | as released in 3.5.9.6; keeps its meaning for saves and logs made then (free text is `freetext-1`, and the player's place is served by the old self-supplying trader) |

A saved game keeps its own profile. To replay a log made under 3.5.9.6, pass `profile: 'rise-world-1'` in
the options.

## Starting a game

`new_game(options) -> game`

| Option | Meaning | Default |
| --- | --- | --- |
| `profile` | the rise-world profile | `rise-world-2` |
| `seed` | the seed for every generated person and chance draw | `rise-world-1` |
| `founder_name`, `household_name`, `settlement_name` | names the player chose | "You", "your household", "the clearing" |
| `founder_age`, `founder_sex`, `founder_traits` | the founder as the player made them | from the data file |
| `company` | `solo`, `sibling` or `family` | `solo` |
| `grant_cell` | a cell index for the grant; refused with `ValueError` if the site is not lawful | the best lawful site within 30 km of Greywater Reach |
| `settlement_profiles` | `{'settle', 'carrier', 'economy'}` | `region-settle-4`, `carrier-2`, `trade-2` (adopted 2 December 2026) |
| `city_people` | people in the city; 0 leaves the city site empty | 2,500 |

Settlement ids: the player's place is `rise_world.PLAYER_SID`, Greywater Reach is `rise_world.REACH_SID`,
and the duchy's own ids come from `map_view`.

## Commands

`command(game, request_id, verb, **args) -> receipt`

| Verb | Arguments | What happens |
| --- | --- | --- |
| `wait` | `hours`, `days`, or `until='event'` with `max_days` (at most 30) | time passes; stops early when the household hears of something in `interrupt_on` |
| `act` | `text`, optional `interpretation` (an interpreter's reading), `confirmed` | free text, read by the interpreter or the rule-based parser and played by the engine (`freetext-2`; see "Free text" below) |
| `go` | `to` (a settlement id, or the player's own) | the founder walks by road; the trip takes the road's walking time |
| `ask_help` | none | while visiting a settlement, ask its council to sponsor the founder's place; the council votes (result: `asked`, `helped`, `given`); refused at home or within 30 days of the last ask |
| `routine` | `follow` (true or false) | whether the founder follows the household routine while time passes, or holds still |

A receipt has `request_id`, `verb`, `args`, `committed`, `result`, `day` and `digest`.

- **Played once:** sending the same `request_id` again returns the same receipt and changes nothing.
- **Atomic:** a command that fails returns `committed: false` with a `reason`, and the game is exactly as it
  was before.
- **Replay:** `replay(options, game['log'])` rebuilds the same game; each step must give the same digest.
- **Saves:** `save(game, path)` and `load(path)` use gzipped JSON.

## Free text (`act`)

The player's words are an attempt. The app may send its interpreter's reading as `interpretation`
(format `fulcrum-interpretation-1`, `docs/engine/FREE_TEXT_ENGINE_DESIGN.md`); without one the engine's
rule-based parser reads the text. The engine reviews the reading against what the founder can see and own,
then plays it.

`receipt['result']` for `act`:

| `status` | `committed` | Meaning | What the app shows |
| --- | --- | --- | --- |
| `clarify` | false | the engine needs an answer first; nothing happened | `question` (and `questions`, all of them); the player writes again |
| `confirm` | false | a risky attempt (a blow); nothing happened yet | `warnings`; send the same text again with `confirmed: true` to go ahead |
| `rejected` | false | nothing in it can be done now; nothing happened | `reason` (and each action's `reason`) |
| absent | true | played | `attempts` (below), `said`, `hopes`; the new entries of `what_happened` |

An action the engine cannot read or play never vanishes: it is a question or a reason.

### Everyday verbs (`freetext-2`, PROVISIONAL, 3 December 2026)

Each is played by a household action the engine already has. Everyday actions take time: the whole duchy
lives hour by hour while the founder works, and the founder stops early if the household hears of
something in `interrupt_on`.

| Verb | Say, for example | Interpretation fields | What the engine does |
| --- | --- | --- | --- |
| `gather` | "I gather firewood", "I chop timber for 3 hours", "I go foraging in the reeds" | `what`: `brush`, `timber`, `wattle`, `thatch`, `earth`, `stone` or `forage`; `area` for forage (`woods`, `reedbed`, `fields`) | the gathering job for that material, with its tools and the land's limits; the gain goes to the household |
| `fetch_water` | "I fetch water" | none | carries water home and stores it: 40 litres an hour (two trips of 20 litres); cooking uses stored water first (water-1, adopted) |
| `build` | "I work on the hovel until it is done" | `project`: a project id or building type (default: the household's open project) | an hour of building at a time, getting materials first as everyone does |
| `sow`, `tend`, `harvest` | "I sow the field", "I weed the barley", "I reap" | none | that field job on the household's fields |
| `farm` | "I work the fields" | none | whatever field work is due: harvest, then tending, then sowing |
| `cook` | "I cook supper" | none | the founder cooks the household's next meal (needs firewood); time passes until it is eaten |
| `eat` | "I eat" | none | at home, the household's next mealtime; away, a meal now from the food the founder carried |
| `buy` | "I buy 20 kg of barley", "I buy an axe" | `what` (a material), `quantity` (grams, or pieces for items) | from the carrier, while it is at the founder's place, at the published price |
| `sell` | "I sell 50 kg of timber", "I sell all the thatch" | `what`, `quantity` or `all: true` | to the carrier, for what it buys, at its buying price, up to the coin it carries |
| `rest` | "I rest until morning" | none | time passes; no work |

Time: every everyday action may carry `hours` (whole hours) or `until` (an hour of the day, 0 to 23, or
`'done'`). The parser reads "for 3 hours", "until noon", "until 4 pm", "all day", "until it is done".
Without either, an action lasts one hour (adopted, E1), and resting 2 hours.
Work stops at bedtime (22:00); asked for at night, work gets the question "It is dark. Wait until
morning first?". Buying and selling take 1 hour.

Each played everyday action is one entry in `attempts`:

```
{"verb": "gather", "what": "brush", "status": "done", "facts": [{"fact": "gathered", "material": "brush",
 "grams": 68800, "hours": 4}]}
```

`status` is `done`, `finished` (the building or the field job is complete), `stopped` (with
`facts[0]['stopped_because']`), `interrupted` (news came), `rejected` (with `reason`), or `could_not`.
Facts: `gathered` (material, grams, hours), `fetched_water` (hours, stored millilitres), `built` (project, type,
labour_left_hours, project_status), `farmed` (hours), `meal` (cooked_by, dish), `ate` (kcal), `bought` and
`sold` (material, quantity, coins), `rested` (hours). The founder also learns a plain sentence for each in
`what_happened` (kind `attempt`).

`carrier_context(game)` says whether the carrier is at the founder's place now (`here`) and when it calls
(`when`, a sentence for the player).

Adopted 3 December 2026: one hour at a time (E1), stored water (E2, `water-1`), and the carrier from 10:00
to 16:00 on its visit day (E4), and "I eat" at the next mealtime (E3).
`household(game)['stock']` shows the stored water.

## Views (only what the founder can know)

| Call | Returns |
| --- | --- |
| `what_happened(game, since_day=None, who=None)` | what the founder saw, was told or inferred since a day, newest last: each item has `kind`, `how` (`saw`, `told`), `text`, and sometimes `where` |
| `household(game)` | the household's members (age, job, health, away), days of food, stock, seed, fields, projects, home, routine, where the founder is, the day and hour |
| `people(game)` | the people the founder can see where they are now |
| `map_view(game)` | the duchy's settlements (id, name, level, position, road hours from the founder) and roads |
| `market(game)` | what the carrier serving the founder's present place carries, at published prices |
| `council(game)` | the leader, council and treasury of the place where the founder is |

All quantities are whole base units (grams, pieces, farthings); the app shows decimals.
