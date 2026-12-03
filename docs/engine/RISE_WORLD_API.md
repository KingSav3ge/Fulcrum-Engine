# Rise on the living duchy: engine API (`rise-world-1`, PROVISIONAL, 2 December 2026)

Module: `FulcrumEngine/runtime/rise_world.py`. Numbers: `FulcrumEngine/data/rise_world.json`.
Design and status: `docs/engine/LIVING_WORLD_DESIGN.md`, section "The Rise of... You on the living duchy".

The engine decides every outcome. The app sends commands and shows the views; it never changes the game
dictionary itself.

## Starting a game

`new_game(options) -> game`

| Option | Meaning | Default |
| --- | --- | --- |
| `profile` | the rise-world profile | `rise-world-1` |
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
| `act` | `text`, optional `interpretation` (an interpreter's reading), `confirmed` | free text, read by the interpreter or the rule-based parser and played by the engine (`freetext-1`) |
| `go` | `to` (a settlement id, or the player's own) | the founder walks by road; the trip takes the road's walking time |
| `ask_help` | none | while visiting a settlement, ask its council to sponsor the founder's place; the council votes (result: `asked`, `helped`, `given`); refused at home or within 30 days of the last ask |
| `routine` | `follow` (true or false) | whether the founder follows the household routine while time passes, or holds still |

A receipt has `request_id`, `verb`, `args`, `committed`, `result`, `day` and `digest`.

- **Played once:** sending the same `request_id` again returns the same receipt and changes nothing.
- **Atomic:** a command that fails returns `committed: false` with a `reason`, and the game is exactly as it
  was before.
- **Replay:** `replay(options, game['log'])` rebuilds the same game; each step must give the same digest.
- **Saves:** `save(game, path)` and `load(path)` use gzipped JSON. The duchy's region map is written once and
  shared again on loading (3 December 2026): a new game's save is about 2.4 MB instead of 26 MB, and loads in a
  fraction of a second. Older saves load to the same game.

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
