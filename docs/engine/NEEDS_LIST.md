# What Rise and the Fulcrum Engine need, by agent

A working list for engine and gameplay success. Rewritten 1 December 2026 so
that each agent has one section holding everything it owns. Brought up to date
on 2 December 2026, after WorldWard 3.5.9.1 was released to main, with the
user's decision to build regions first. Background:
`LIVING_WORLD_DESIGN.md`.

| Agent | Owns |
| --- | --- |
| **Claude** | The Fulcrum Engine and the local WorldWard app: everything that changes how the world behaves. |
| **Conductor** (a separate Claude chat) | Joining, versioning and releasing the four repositories into `KingSav3ge/WorldWard`, with the user's approval for every join and merge. |
| **Emergent** | The WorldWard web app: everything players see and touch in the browser, and everything that calls an AI model. |
| **ChatGPT** | Research and content: everything that needs reading, sourcing and writing rather than engine code. |
| **The user** | Decisions that set the game's character. |

**Priority**

| Priority | Meaning |
| --- | --- |
| P0 | Needed for Rise to be playable on the living world |
| P1 | Needed for Alpha (5.0) |
| P2 | Depth after Alpha |

**Ground rules for all agents**

- The engine alone decides outcomes. The app presents them, and AI may interpret
  words and write prose, never decide results.
- A player's words are an attempt, not an outcome; the world and other characters
  can intervene.
- Stock is conserved and every decision records its reason.
- No keys, passwords or `.env` files in any repository.
- Numbers live in data files so they can be tuned without code changes.

---

## 1. Claude: the Fulcrum Engine and the local app

**Done (1 Dec 2026, released in WorldWard 3.5.9 and 3.5.9.1):** bounded logs and
community work (C1.4, C4.1), stats, skills and traits (C2.1 to C2.3, stat list
waiting for U1), decimal precision (C1.1), a labour market (C3.2), and cooked meals
(C3.14).

**Order of work** (user, 2 Dec 2026: **regions first**). Every later question
(how many settlements to test, what each can produce, trade between them, titles
and the de-facto leader) needs a region for it to happen in. So the single
settlement stops being the base of the simulation: the region comes first, and
settlements are placed into it one at a time.

1. **R1. The region on its own, with no settlements (C1.8, C1.6, C1.7).** Region
   sizes and what each holds: land cover with real areas (arable land, pasture,
   woodland, heath and moor, marsh, water, rock), resources and how their presence
   varies (timber, stone, clay, iron, peat, salt, fish, game, wild food), wildlife
   with populations that grow and are limited by the land (C5.4), and seasons and
   weather driving growth. Generated from a seed and replayable. Run an empty
   region for years and show it stays stable.
2. **R2. What a region can support.** From its land and resources, work out how
   many people and settlements of each size every region size can sustain. This
   becomes the settlement cap (U7). Report it for every region size and a spread
   of seeds.
3. **R3. The first settlement, placed in the region.** It chooses a site (water,
   arable land, wood), and its fields, pasture and gathering draw on the region's
   land and stocks instead of unlimited ones. Check it over 1 and 3 years and
   in a bad year. Here the steady state (C3.13) and bad years (C3.15) are
   tested again: where the money goes, and an almshouse or its equivalent.
4. **R4. A second settlement, then more, up to the cap.** Distance and roads,
   different goods by site, trade between settlements (replacing the abstract
   trader where possible), migration, and the de-facto leader rule (2 size levels
   ahead). Check each addition the same way.
5. **R5. Rise in the region.** The player's grant within the cap; the people
   simulation inside the Core (C1.2); Rise starting around the authored
   characters behind a new opt-in profile such as `rise-world-1` (C6.1, C6.2);
   free text and contests (C6.3, C5.1, U2 first); per-character knowledge (C1.3);
   what happened while you were away (C6.6) and time controls (C6.7). Afterwards,
   the hand-over for Emergent, through the coordinator.
6. **Small fixes when convenient:** pies and cakes (C3.11) and the report bug (C1.10).

**No new systems unless the region stages need them.** Home plots and settlement
farms (`plots-1`, branch `project-thread-6oxmye`) were built before this order;
they join at R3 if they help the settlement's steady state in its region.

**Home plots depend on circumstances (user, 2 Dec 2026).** What a household keeps
on its home plot is no longer a fixed allowance by kind of home. The allowance in
`plots-1` becomes an upper limit, and what a household actually has depends on:

- **the household:** its affluence and its size (hands to do the chores, mouths
  to feed);
- **the settlement's size:** a crowded town has smaller plots than a hamlet;
- **the region's resources at the site:** soil, water, space, and wood for
  fencing and hives;
- **permission:** what the lord, council or custom allows, such as pigs on
  common land or the number of animals;
- **being able to build it:** a sty, hen-house, fence, beds or hives need
  materials and labour through construction, so an empty plot stays empty until
  they are built;
- **being able to support it:** feed, fodder and the hours of care. A household
  that can't keep animals fed and tended reduces its stock, sells it or slaughters
  it.

A plot grows or shrinks over time as these change. Every number is Claude's, for
review.


**Speed becomes part of the work.** A region of several settlements simulated
hourly will be too slow (one town takes about 60 s a year), so detail by
distance (C1.5) and speed (C1.9) come in at R4.

**Balancing comes after the features are in** (user, 1 Dec 2026). Balance targets
(U3), the threshold review (U4, G3.1), the review of Claude's provisional numbers
(U6) and tuning (C6.11) wait until the features are built. Until then the
provisional numbers stay as they are, flagged in `LIVING_WORLD_DESIGN.md`. The
targets for a working steady state (C3.13) and for bad years (C3.15) are the
exception: they decide whether villages work at all, so options come to the user
now.

**What the results describe** (user note, 1 Dec 2026): every result in this list
and in the stress runs so far simulates **one settlement on its own**, with
unlimited land and an abstract trader. From R1 on, results come from regions.

### C1. Foundations

| # | Need | Now | Pri |
| --- | --- | --- | --- |
| C1.1 | **Decimals and precision.** Keep whole base units underneath for exact conservation, give each material a declared precision (g, mg, ml, piece), and show decimals everywhere ("0.715 kg"). Track wear and condition as fractions of whole items. | **Done on the engine side 1 Dec 2026:** declared precision per material (g, ml, piece), exact decimals in every view, tool wear and building condition as fractions; player-local units with presets, renaming, custom and mixed units (user decision, 1 Dec). Open: milligrams wait until gram recipes are converted; the web settings screen is Emergent's (E1.8) | P0 |
| C1.2 | **The living world inside the Core.** The people simulation as Core state, with events, receipts, replay and atomic rejection; the player's household as player characters. | Separate state | P0 |
| C1.3 | **Per-character knowledge.** Players and NPCs act only on what they saw, were told or inferred. | Core has actor-scoped records; the simulation is omniscient | P0 |
| C1.4 | **Bounded logs and save size.** Rolling summaries for transfers, decisions and notices; full detail only for recent days and for what characters know. | **Done 1 Dec 2026 (`logs-1`):** last 7 days in full, then monthly summaries; a 120-household year saves at about 1 MB, or 1.7 MB with the labour and cooking profiles on (measured 1 Dec) | P0 |
| C1.5 | **Simulation detail by distance.** Hourly detail near the player, daily or weekly summaries elsewhere. | 2 Dec 2026, daily summary adopted by the user: built beyond 10 km (`region_settlement.set_focus`); about 1.5 to 1.8 times faster, results close to full detail. Weekly summaries not built | P0 |
| C1.6 | **Geography and space.** A map with places, distances, terrain, rivers, woods, fields and pasture with real areas; travel by distance and road tier. | Named places with fixed walk times. **R1 built (profile `region-1`, 2 Dec 2026):** a region of 1 km² cells with terrain, rivers, meres and seven land covers with real areas; distances and travel come at R4 | P0 |
| C1.7 | **Seasons, weather and climate.** A calendar and daily weather driving growth, grazing, spoilage, travel, illness and fuel; bad years. Figures come from ChatGPT (G1.17). | Fixed grazing season; scenario harvest percent. **R1 built (`region-1`):** a calendar, daily temperature, rain and soil water, six kinds of year from good to drought, and a growth index driving regrowth and wildlife; placeholder figures until G1.17. Crops, spoilage, travel, illness and fuel join at R3 | P0 |
| C1.8 | **Regions.** Several settlements, roads, migration, market towns and trade routes. Adopted rules (user, 2 Dec 2026): each region has a cap on settlements set by its size; the map starts under the cap, leaving room for the player's grant; other people or the player may found more settlements over time; settlements produce different goods and trade with each other; the first settlement to be 2 size levels bigger than every other becomes the region's de-facto leader. Needs from the user: the caps by region size and the size levels (U7). | One settlement and an abstract trader. **R1 built (`region-1`):** the empty region in four candidate sizes, waiting for the user's choice (U7); settlements join at R3. **R2 built** (what each size supports, the founding rule). **The first duchy built (2 Dec 2026, `data/duchies/first-duchy.json`, `duchy.py`):** mixed country, rivers and meres, plants, animals, resources, animal trails, 2 towns, 3 large villages, 5 small villages, 12 hamlets and a central city site. **R3 built, provisional (`region-settle-1`, 2 Dec 2026):** a settlement lives on the land within 3 km; wood, stone, reed, hay and wild food come from the region; harvests follow its weather (adopted by the user 2 Dec 2026: fully, 40% to 140%); the plots-2 farm pays only from its own purse (adopted the same day). **R4 begun, provisional (2 Dec 2026):** the whole duchy runs at once (a year in about 7 minutes); roads by the easiest ground; the leader rule; trade by carriers on the roads (`carrier-1`, adopted by the user 2 Dec 2026). **Detail by distance and the player's grant built (2 Dec 2026), both adopted by the user:** daily summary when far away (`set_focus`, C1.5); any lawful site for the grant (`region_grant.py`). **Adopted and built 2 Dec 2026 (`region-settle-2`):** straw as thatch, moving wood prices with need-based felling, migration of hungry households and young adults; seasonal farm hiring in `plots-2`. Empty-region contract proposed (`EMPTY_REGION_CONTRACT.md`). Not yet: travel time, new settlements during play | P0 |
| C1.9 | **Speed.** A town of 1,200 people for a simulated year in about 10 s. | About 60 s for one town on its own. 2 Dec 2026: duchy settlements run side by side (about 2.3x faster), field look-up 32% faster for a town; results identical. Next: detail by distance (C1.5) | P0 |
| C1.10 | **Data tools.** One validator for all data files, a balance report, a scenario runner with saved baselines. Used to check and merge ChatGPT's data. | Stress tool and per-file checks. The decision-kind bug was fixed in 3.5.9.2 (explicit kinds); `plots-1`'s decisions now name their kinds too (2 Dec 2026). Region tools: `stress_region_settlement.py`, `stress_duchy.py` | P1 |
| C1.11 | **Module structure.** Split `people.py`, with clear interfaces between modules. | About 1,000 lines; modules reach into internals | P1 |

### C2. People

| # | Need | Now | Pri |
| --- | --- | --- | --- |
| C2.1 | **Stats.** For example strength, endurance, agility, dexterity, health, wits, perception and presence, 0 to 100. Set by age, sex, heredity, nutrition and work; they change slowly and drive work, carrying, contests and recovery. The final list is the user's decision (U1); ChatGPT drafts options (G3.3). | Built with 8 placeholder stats (`abilities-1`); the list waits for U1 (user chose to wait for G3.3, 1 Dec); all figures provisional | P0 |
| C2.2 | **Skills.** About 20, from farming and smithing to persuasion and brawling, 0 to 100. Gained by practice, teaching and apprenticeship, lost by disuse; they set output, quality, speed and odds. Training figures come from ChatGPT (G1.19). | Built: 22 skills with practice, teaching and disuse; figures provisional (`abilities-1`) | P0 |
| C2.3 | **More traits.** Courage, honesty, temper, ambition, piety, loyalty, curiosity and patience, alongside generosity, diligence, caution, sociability and pride. Inherited loosely and shaped by upbringing. | Built: 13 traits, inherited and shaped by upbringing (`abilities-1`) | P0 |
| C2.4 | **Needs beyond food.** Rest, warmth and shelter, safety, company, faith, status. | Food, fatigue (Rise only), home condition | P1 |
| C2.5 | **Health.** Injuries (location, severity, healing time), illness and contagion, chronic conditions, childbirth risk, nutrition beyond energy, ageing. The healer gives real care. | Hunger, illness from starvation, death by age | P1 |
| C2.6 | **Mood and stress**, affecting work, choices, quarrels and health. | None | P1 |
| C2.7 | **Memory and beliefs**, including rumours that may be false. | Affinity numbers only | P1 |
| C2.8 | **Relationship kinds**: friend, rival, lover, mentor and apprentice, employer, creditor, patron, feud; histories of favours and wrongs. | Kin and one affinity number | P1 |
| C2.9 | **Reputation and gossip**, feeding choices, trade and elections. | None | P1 |
| C2.10 | **Goals and plans**: land, marriage, a trade, office, revenge, pursued over several steps. | Reactive rules only | P1 |
| C2.11 | **Class and status** with legal and social differences. | Wealth class only | P1 |
| C2.12 | **Culture and faith rules**: holy days, feasts, rites of passage, by setting. Content comes from ChatGPT (G2.5). | A fixed list of 8 English feast days in `feast-1` (adopted with `feast-1` 2 Dec 2026, Claude's dates) for pie and cake orders only | P2 |
| C2.13 | **Education and apprenticeship**: literacy, schooling, masters and apprentices; the teacher has real effects. | Partly built (`abilities-1`): the teacher teaches letters to children 6 to 12, and children 8 to 15 learn the household trade; no apprenticeships with other masters yet | P1 |
| C2.14 | **Courtship and family**: courtship, matchmaking, dowries, widowhood, remarriage, fostering. | A monthly marriage chance | P2 |
| C2.15 | **What NPCs say and do**, chosen from their traits, mood, relationship and knowledge. Line banks come from ChatGPT (G2.3); Emergent writes the prose and voice (E3.2). | Authored lines for Elin and Oren | P1 |

### C3. World and economy

| # | Need | Now | Pri |
| --- | --- | --- | --- |
| C3.1 | **Prices that move** with supply, demand, season and scarcity; haggling. | Fixed from the value table | P1 |
| C3.2 | **A labour market**: day labourers, servants, seasonal hiring. | **Built as opt-in profile `labour-1` (1 Dec 2026):** a daily hiring call, servants, and care for those who cannot work. Adopted by the user: wages in money, never food (6 kg of barley's worth a day, 8 kg at harvest; servants their meals plus 1.5 kg); care by kin, then the steward's stores, then an almshouse | P0 |
| C3.3 | **Land**: ownership, tenancy, rent, strips and common fields, clearing new land. | Household fields, no tenure | P1 |
| C3.4 | **Soil and farming practice**: fertility, fallow, rotation, manure, ploughing with oxen, sowing seasons, pests. | Fixed yields, any time of year | P1 |
| C3.5 | **Storage**: capacity limits, pests, theft risk, better keeping in good stores. | Unlimited stock | P1 |
| C3.6 | **Transport**: carrying limits, carts, pack animals, haulage costs. | Carry limit scaled by strength and endurance (`abilities-1`), not yet used | P1 |
| C3.7 | **Fuel and warmth** all year, more in winter; cold harms health. | Fuel for ovens, brewing and every cooked meal (1.5 kg of brushwood, `cook-split-1`); no heating or cold yet | P1 |
| C3.8 | **Clothing** that wears out and is replaced; cold without it. | Cloth made but not worn | P1 |
| C3.9 | **Water and sanitation**: wells, carrying, contamination, disease. | The well exists, unused | P2 |
| C3.10 | **Hunting, fishing and mining** with seasons and limits. | None. Hunting, fishing and mining draw on the region from R3 | P0 |
| C3.11 | **Finer goods and quality**: furniture, pottery, cloth grades, luxuries. | Basic goods. **Pies and cakes, 2 Dec 2026 (`feast-1`, adopted by the user 2 Dec 2026):** baked to order for weekly treats and 8 feast days; the trader brings butter, honey, eggs and autumn apples; 90% of orders delivered in a village year (633 kg meat pie, 557 kg honey cake, 73 kg apple pie). Dairy, orchards and bees not built | P2 |
| C3.12 | **Loans and contracts** between people: interest where allowed, pledges, sureties, default and seizure. | Oren's deals, trader credit | P1 |
| C3.13 | **A working steady state**: households above bare survival in ordinary years, lasting years. | With `labour-1`, poor households' short days fall from 17.5% to 2.7% in year one (124 households), but over 3 years coin drains and poor households' short days climb to 24.8%. **2 Dec 2026, `trade-1` (thrifty buying and heirless coin to the treasury adopted by the user; target adopted: coin never falls over 10% in a year, poor short under 12% of days every year of 3, which `trade-1` meets):** the drain was hungry households buying cheese first at the trader; with thrifty buying, coin grows and poor households stay under 8% short in every year of 3. Comfortable households still lose coin; famine is worse (265 deaths vs 244). 3-year runs and a yearly money report are now the standard check. Released in 3.5.9.2. **Open point (coordinator's check after 3.5.9.2, not to fix now):** coin now piles up: the trader pays the village about 40,000 to 45,000 net a year, so coin reaches about 3.5 times its start in three years, while comfortable households still fall from 29,352 to 14,800. It matters for moving prices (C3.1) and trade between settlements (R4). Re-tested inside a region at R3 | P0 |
| C3.14 | **Cooked meals**: staples cooked at the hearth with fuel and a cook. | **Built 1 Dec 2026 (`cook-split-1`, adopted):** grain, flour and pulses eaten uncooked count half; raw meat, salt pork, dried fish and eggs count nothing; dishes named by the pot. Ordinary-year deaths unchanged | P1 |
| C3.15 | **Bad years hard, not fatal**: hungry spells in a bad year, with relationships deciding who gets through, but not collapse. How deadly a 40% harvest is goes to the user as options. | **Not met. Second priority.** A 40% harvest with no trader and `cook-split-1` kills 244 of 318 people in a year (coordinator's check). In the region (2 Dec 2026, Henmere, 457 people): the region's drought year (61% growth, no trader) kills 7; the 40% check kills 374 without plots and 97 with `plots-2`. Which check and how deadly: card to the user, 2 Dec 2026. People were turned away from the almshouse 251 times because generated villages have none | P0 |
| C3.16 | **Home plots by circumstance**: gardens, home animals, trees and hives set by household affluence and size, settlement size, the resources at the site, permission, the ability to build them, and the ability to feed and tend them (user, 2 Dec 2026). | `plots-1` (branch `project-thread-6oxmye`) gives a fixed allowance by kind of home. **Built, provisional (`plots-2`, 2 Dec 2026, merged with `plots-1`):** the allowance is the upper limit, cut by affluence, hands, settlement size, woods at the site, permission and being able to feed the animals, reviewed monthly; the farm pays only from its own purse (rule waiting for the user). Building sties, hen-houses and hives is not yet modelled | P0 |

### C4. Community, law and power

| # | Need | Now | Pri |
| --- | --- | --- | --- |
| C4.1 | **Community work gets done**: work days and paid labourers, so community buildings are kept up and projects finish. | **Done 1 Dec 2026 (`workday-1`, `labour-hire-1`):** monthly work day and paid labourers keep community buildings up (all above 50% over 3 years) and projects finish; lime and gravel made locally, lead from the trader. Construction is still slow: in three years two community buildings were finished (the moot hall and a sheepfold), and the treasury only starts to fill in year two | P0 |
| C4.2 | **Law and courts**: customs, accusation, evidence, the village court, fines, stocks, outlawry; the constable's role. | Fines for caught thieves | P1 |
| C4.3 | **Taxes and dues**: rents, tithes, labour service, tolls, lords' and crown taxes, by setting. | Tithe and market toll. The treasury (tolls and fines only) is too small: councils defer building projects for want of money | P1 |
| C4.4 | **Outside authority**: lord, church and crown, with demands, visits and charters. | None | P1 |
| C4.5 | **Factions and politics**: alliances, petitions, disputes, deposition. | Choosing by standing; monthly proposals | P1 |
| C4.6 | **Defence**: watch, militia, walls, alarms. | None | P2 |
| C4.7 | **Relations between settlements**: trade, marriage, feuds, war. | None | P2 |

### C5. Risk, conflict and danger

| # | Need | Now | Pri |
| --- | --- | --- | --- |
| C5.1 | **Contests**: fights, grabs, chases, persuasion, intimidation and deception, decided by stats, skills, condition, equipment, position and surprise, with weighted replayable chance and interruption. How deadly is the user's decision (U2). | Theft only, now using honesty, stealth and perception; chance module ready; courage and temper wait for contests | P0 |
| C5.2 | **Injuries and their effects**: healing time, lasting harm, death. | None | P0 |
| C5.3 | **Weapons and armour**: stats, wear, effect on contests. | Item recipes only | P1 |
| C5.4 | **Wildlife**: predators, game, hunting. | **R1 built (`region-1`):** red and roe deer, boar, hares, wildfowl, wolves and foxes breed, die, hunt and are held by the land; fish regrow in the water. Hunting by people at R3 | P0 |
| C5.5 | **Outlaws and raids**. | None | P2 |
| C5.6 | **Disasters**: fire, flood, drought, blight, livestock disease, with warnings and recovery. | Harvest percent only | P1 |
| C5.7 | **Accidents**: falls, tool injuries, drowning, scaled by skill and condition. | The Rise ford only | P1 |

### C6. Rise: the engine side

| # | Need | Now | Pri |
| --- | --- | --- | --- |
| C6.1 | **Rise on the living world**: the founder household arrives at a generated Greywater Reach (60 to 150 people) with real stock, recipes, neighbours with lives, a market and a headman. | Older settlement rules | P0 |
| C6.2 | **Larger starting casts**: generated hamlets and villages around authored notable characters from ChatGPT (G2.2). | 11 people | P0 |
| C6.3 | **Free text, engine side**: the action grammar, splitting the attempt from the hoped-for outcome, reactions and interruption, resolution, the rule-based parser, and the interpretation API Emergent calls (E2.1). | Listed actions only | P0 |
| C6.4 | **Verbs**: move, look, take, give, trade, buy, sell, barter, eat, cook, make, gather, sow, harvest, build, repair, work, hire, rest, speak, ask, promise, threaten, push, strike, grapple, flee, steal, hide. | About 20 Rise actions | P0 |
| C6.5 | **Goals and progression**: a founding arc (permission, shelter, first harvest, neighbours, a hamlet, then a village with a council), milestones, and standing for office. | Shelter and invitation only | P1 |
| C6.6 | **What happened while you were away**, as data limited to the character's knowledge, for Emergent to show (E1.6). | Receipts per action | P0 |
| C6.7 | **Time controls**: wait an hour, a day, until something happens, until a goal; interruptions for important events. | Wait an hour | P0 |
| C6.8 | **Household management rules**: assign family work, set the meal policy, manage stores and animals. | The founder alone acts | P1 |
| C6.9 | **Story hooks**: debts, disputes, courtships, thefts and council vacancies surfaced as hooks. | None | P1 |
| C6.10 | **Difficulty and pacing settings**: scarcity, risk, mortality, simulation speed, a gentle opening. | None | P1 |
| C6.11 | **Balance**: tune to the user's targets (U3) with the scenario runner. | No targets. After features are in (user, 1 Dec 2026) | P1 |

### C7. The local app and releases

| # | Need | Pri |
| --- | --- | --- |
| C7.1 | Keep the local WorldWard app (`WorldWard/`) playable and in step with each engine release. | P0 |
| C7.2 | Hand finished work to the conductor chat for joining and release (the conductor joins, versions and releases all four repositories, with the user's approval). Released so far: the living-world engine in 3.5.9, cooked meals and the adopted wages in 3.5.9.1 (on main). The next release is 3.5.9.2, or 3.6.0 for a bigger step; the coordinator decides. Each thread works on its own branch from the latest `main`, pushes only that branch, and doesn't change `VERSION.json` or open pull requests. Before a branch is called ready: the whole suite passes, release pins are refreshed and verified, and stress results are reported for 1 and 3 years and for the famine case (`--harvest 40 --no-trader`). | P0 |
| C7.3 | Publish the engine APIs Emergent needs: interpretation, what-happened, household, people, map, market and council data. Started: people's stats, skills and traits (`abilities.describe`) and unit settings (`measures.py`); none published as a stable API yet. | P0 |
| C7.4 | Check and merge ChatGPT's data and content into the engine and catalogue. | P1 |

---

## 2. Emergent: the WorldWard web app

Emergent works on the `Emergent` branch and never decides outcomes: it calls the
engine and presents what the engine returns. Its current detailed tasks are in
`Emergent/plan/WORLDWARD_ALPHA_WORK_ORDER.md`.

### E1. Views and interface

| # | Need | Pri |
| --- | --- | --- |
| E1.1 | **Household view**: people, needs, health, stats and skills, work, stores and ledger (with decimals), animals. | P0 |
| E1.2 | **People panel**: who someone is, your relationship, what you know of them. | P0 |
| E1.3 | **Map** of the settlement and region: buildings, fields, roads, condition. | P1 |
| E1.4 | **Market view**: prices, stalls, barter by value. | P1 |
| E1.5 | **Council view**: offices, minutes, petitions. | P1 |
| E1.6 | **What happened while you were away**, from the engine's summary (C6.6). | P0 |
| E1.7 | **Time controls** in the interface (C6.7). | P0 |
| E1.8 | **Settings**: difficulty, pacing (C6.10), accessibility, and measurement units (presets, units per kind, renamed and custom units; engine side in `runtime/measures.py`). | P1 |
| E1.9 | **Onboarding**: a guided first day. | P1 |
| E1.10 | **Rise rules `rise-needs-3`** in setup, with Oren's offers and the new actions (from the current work order). | P0 |

### E2. Free text, app side

| # | Need | Pri |
| --- | --- | --- |
| E2.1 | **The AI interpreter.** Turn the player's words into the engine's interpretation format (C6.3). Keep speech, the attempt and the hoped-for outcome separate. | P0 |
| E2.2 | **The composer.** Ask one short question when unclear, confirm risky or irreversible actions, and send only the attempt. | P0 |
| E2.3 | **Writing the scene** from the engine's result, including interruptions and failures, keeping the player's spoken words as written. | P0 |

### E3. Narration and voice

| # | Need | Pri |
| --- | --- | --- |
| E3.1 | **Alpha-grade narration**: per-user and overall daily caps, cost logging, a grounding check, a fallback to engine text, and a 30-case evaluation set (from the current work order). | P0 |
| E3.2 | **NPC speech**: prose and voice for what the engine decides an NPC says (C2.15). | P1 |
| E3.3 | **Remove unused AI decision helpers** (`npc_turn`, `jev_decide`). | P0 |

### E4. Business, quality and playtesting

| # | Need | Pri |
| --- | --- | --- |
| E4.1 | **Six open billing and sharing issues**: gift-time rounding, Narrator Plan refunds, repeat partial refunds, shared links after Trash, simulated and Stripe checkout clashing, engine updates that interrupt play. | P1 |
| E4.2 | **A sustained play journey** test through the engine API after each engine refresh (from the current work order). | P0 |
| E4.3 | **Playtesting** the web app with its test agent after each engine release; a short report of broken flows and confusing moments. | P1 |
| E4.4 | **Keep the workspace clean**: never re-add `codex_332/` or `branches/`, and no secrets in commits. | P0 |

---

## 3. ChatGPT: research and content

ChatGPT's work arrives as documents or data files. Data follows the engine's
existing formats, and each value carries its source and confidence; Claude checks
and merges it (C7.4). Content and catalogue data may go to the WorldWard-Catalog
repository.

### G1. Research

**Purpose:** sourced, plausible numbers and practices for the engine to use as
tunable data. Ranges and confidence matter more than one precise figure.

**Settings, in order:**
1. Late medieval England and northern France, about 1300–1450, peasant and small-town life.
2. The Roman Republic and early Empire (Italy), rural and small-town life.
3. Generic fantasy analogues: reuse the medieval figures and note what differs.

**Deliverable for each topic:** a table with:
- the quantity and unit;
- low, typical and high values;
- region and period;
- sources (author, title, year; a page or table where possible);
- confidence (high, medium, low);
- notes on variation by class, season and region.

Follow it with a short paragraph on how it was actually done. Mark where evidence is
thin or a figure is a modern estimate. Use Markdown, tables first.

**Topics:**

| # | Topic | Feeds |
| --- | --- | --- |
| G1.1 | **Diet**: daily food by class, season and labour; calories; bread, pottage, ale; meat, dairy and fish; fasting days; children's and elders' diets; deficiency diseases. | materials, C2.5 |
| G1.2 | **Food storage and spoilage**: grain losses by store; how long salted, smoked and dried food keeps; cellars; cheese and butter. | materials, C3.5 |
| G1.3 | **Crops**: seed rates, yields per acre and ratios, the farming calendar, fallow and rotation, manure, harvest failure frequency. | materials, C3.4 |
| G1.4 | **Labour**: hours for ploughing, sowing, weeding, reaping, threshing, haymaking, hedging, felling, digging and building tasks; working days and holidays. | production, buildings |
| G1.5 | **Livestock**: milk yields, fleece and carcass weights, fertility, mortality, pasture per head, winter fodder, pannage, egg yields. | animals |
| G1.6 | **Buildings**: materials and labour for cruck houses, longhouses, timber-framed and stone houses, barns, mills, smithies, churches and bridges; maintenance and lifespans; village and town layouts. | buildings |
| G1.7 | **Tools and clothing**: iron per tool, lifespans, repair, prices; clothes owned per person, how long they lasted, cloth needed. | materials, C3.8 |
| G1.8 | **Prices and wages**: grain, livestock, tools, cloth, materials, rents; wages by skill (Phelps Brown and Hopkins, Clark, Farmer, Dyer); Roman equivalents. | currencies, materials |
| G1.9 | **Money**: coins in circulation, how much cash peasants held, credit and barter. | currencies, C3.12 |
| G1.10 | **Population**: birth rates, mortality by age, infant mortality, marriage ages, household size, migration, life expectancy. | demography |
| G1.11 | **Health**: seasonal illness, epidemics, childbirth mortality, injuries and healing times, what healers could do. | C2.5, C5.2 |
| G1.12 | **Village government**: reeve, hayward, beadle, constable; manor courts and juries; byelaws; choosing and terms; borough councils; Roman equivalents. | governance, C4 |
| G1.13 | **Law and crime**: common offences, fines and punishments, rates of theft and violence, settling disputes. | C4.2 |
| G1.14 | **Taxes and dues**: tithes, rents, labour services, heriot, merchet, subsidies, tolls; the share of output taken. | C4.3 |
| G1.15 | **Markets and trade**: market and fair frequency, distances, goods, merchants and pedlars, guilds. | C3.1, C1.8 |
| G1.16 | **Transport**: walking and cart speeds by road and season, loads, haulage costs. | buildings (roads), C3.6 |
| G1.17 | **Seasons and weather**: the farming calendar, weather patterns, bad winters, floods and droughts. | C1.7, C5.6 |
| G1.18 | **Fuel**: firewood or peat per household per year, charcoal yields, gathering rights. | C3.7 |
| G1.19 | **Skills and training**: apprenticeship lengths, how skill changed output, literacy. | C2.2, C2.13 |
| G1.20 | **Fights and contests**: brawls, injuries from blows, weapon carrying, deaths (coroners' rolls). | C5.1, C5.2 |
| G1.21 | **Social life**: feasts, holy days, church attendance, rites of passage, ranks and what they allowed. | C2.11, C2.12 |

### G2. Content

| # | Need | Pri |
| --- | --- | --- |
| G2.1 | **Name lists** by setting and region (given names and surnames, by sex and era). | P1 |
| G2.2 | **Notable characters** for Greywater Reach and other starts: history, family, job and personality, in the cast format (for C6.2). | P0 |
| G2.3 | **Line banks**: NPC lines and reactions by trait, mood and situation (for C2.15). | P1 |
| G2.4 | **Descriptions** of buildings, goods, animals and trades. | P1 |
| G2.5 | **Culture and faith content**: holy days, feasts, rites and customs by setting (for C2.12). | P2 |
| G2.6 | **Other campaigns**: opening designs for the eight held Rise families (H01 to H06, N01, F01) and the historical starts, in the catalogue's formats. | P1 |

### G3. Review and options for the user

| # | Need | Pri |
| --- | --- | --- |
| G3.1 | **Threshold review**: check every threshold in `LIVING_WORLD_DESIGN.md` against the research, and flag the implausible ones with better values. Include the new 1 Dec figures (U6), especially the wage of 6 kg a day against G1.8 and the cooking recipes and fuel against G1.1 and G1.18. After features are in. | P1 |
| G3.2 | **Turn research into data**: proposed values for `materials.json`, `animals.json`, `production.json`, `buildings.json`, `currencies.json` and the demography rates, in their formats, with sources. | P1 |
| G3.3 | **Stat options**: two or three candidate stat lists with ranges and what each stat affects, for U1. | P0 |
| G3.4 | **Balance target options**: for example how long a hamlet takes to become a village, how often famine strikes, how survivable it is, for U3. After features are in. | P1 |

---

## 4. The user: decisions

| # | Decision | Prepared by | Pri |
| --- | --- | --- | --- |
| U1 | The stat list and ranges | ChatGPT (G3.3) | P0 |
| U2 | How deadly contests are | Claude proposes options when C5.1 begins | P0 |
| U3 | Balance targets, after features are in | ChatGPT (G3.4) | P1 |
| U4 | Review of the thresholds Claude set, after features are in | ChatGPT (G3.1) | P1 |
| U5 | Tone, and anything that sets the game's character | Any agent asks | Ongoing |
| U6 | Review of Claude's provisional numbers from 1 Dec 2026, after features are in: community work (day 20, 8 to 16, 5 days' food, 4 labourers, 50% line); lime, gravel and lead figures; the labour market's thresholds (3 idle hours, 20 days, 3 days of work, 4 labourers, servant quota, quarter day, 12 days of care, 5 days for the almshouse); every abilities figure; cooking recipes, fuel, cook's hour and woodpile; the log window and decimals shown; the four unit presets | Claude (in `LIVING_WORLD_DESIGN.md`); ChatGPT checks against research (G3.1) | P1 |
| U7 | Region numbers: the region sizes, the settlement cap for each (from R2), and the size levels used for the de-facto leader (for example hamlet, village, town, city) | Region sizes **adopted (user, 2 Dec 2026): dale 25 km², hundred 100 km², march 400 km²**. Adopted later that day: a region can be as large as a duchy; size levels hamlet, small village, large village, town, city; settlements at least 4 km apart, further from larger ones (raised to 5 km the same evening, with starting settlements 10 km apart where the land allows). R2 built 2 Dec 2026 (`region_support.py`). The duchy is 120 by 120 km (14,400 km²) and a settlement claims half again the land it needs (user, 2 Dec 2026). R2 complete | P0 |

**Decided so far (all 1 Dec 2026, details in `LIVING_WORLD_DESIGN.md`):** U1 waits
for G3.3; monthly work day plus paid labourers; gravel and lime made locally, lead
from the trader; player-local measurement units; hiring by day labour plus
servants; wages in money (6 kg, 8 kg at harvest, servants meals plus 1.5 kg); care
by kin, then steward, then almshouse; hunger in bad years is acceptable; staples
cooked, with uncooked grain at half (`cook-split-1`); balancing comes after the
features are in. Home plots (2 Dec 2026): set by circumstance, with the old allowance as the upper limit. Regions (2 Dec 2026): a settlement cap by region size, the
player's grant within it, new settlements over time, trade between specialised
settlements, and a de-facto leader at 2 size levels ahead; regions come first
(user, 2 Dec 2026): the region before any settlement, then settlements one at a
time, then Rise.

---

## How the agents connect

| From | To | Hand-off |
| --- | --- | --- |
| ChatGPT | Claude | Research tables and proposed data (G1, G3.2) feed the engine's data files (C7.4). |
| ChatGPT | Claude | Notable characters and line banks (G2.2, G2.3) feed casts and NPC speech (C6.2, C2.15). |
| ChatGPT | The user | Options for stats, balance and thresholds (G3) prepare decisions U1, U3, U4. |
| Claude | Emergent | Engine APIs (C7.3) for interpretation, summaries and the new views. |
| Emergent | Claude | Interpreted player actions arrive through the interpretation API (E2.1 to C6.3). |
| Emergent | Claude | Playtest reports (E4.3) go to Claude for engine fixes; reviewed web-app work goes into `main` (C7.2). |
