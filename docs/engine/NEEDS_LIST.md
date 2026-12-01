# What Rise and the Fulcrum Engine need

A working list for engine and gameplay success, written 1 December 2026 after the
living-world build (see `LIVING_WORLD_DESIGN.md`). It records what exists, what the
world and people simulation lack, and who takes each item.

**Owners**

| Owner | Takes |
| --- | --- |
| **Engine** (Claude) | Fulcrum Engine and the local WorldWard app |
| **App** (Emergent) | The web app: interface, narration, accounts, store |
| **Research** (ChatGPT) | Sourced figures and practices; see the brief at the end |
| **Decide** (the user) | Rules, tone and numbers that set the game's character |

**Priority**

| Priority | Meaning |
| --- | --- |
| P0 | Needed for Rise to be playable on the living world |
| P1 | Needed for Alpha (5.0) |
| P2 | Depth after Alpha |

---

## 1. Engine foundations

| # | Need | Now | Pri | Owner |
| --- | --- | --- | --- | --- |
| 1.1 | **Decimals and precision.** Keep whole base units underneath for exact conservation, but give each material a declared precision (g, mg, ml, piece) and show decimals everywhere ("0.715 kg"). Track wear and condition as fractions of whole items. | Grams and ml (3 decimals of kg and l). Tools and animals are whole; wear is a hidden counter. | P0 | Engine |
| 1.2 | **Living world inside the Core.** The people simulation as Core state, with events, receipts, replay and atomic rejection, and the player's household as player characters. | Separate state, not in the Core | P0 | Engine |
| 1.3 | **Per-character knowledge.** A player sees only what their character saw, was told or inferred. NPCs act on their own knowledge too, not on omniscient state. | Core has actor-scoped records; the simulation is omniscient | P0 | Engine |
| 1.4 | **Bounded logs and save size.** Rolling summaries for transfers, decisions and notices; full detail kept only for recent days and for what characters know. | A 120-household year leaves a 15 MB transfer log | P0 | Engine |
| 1.5 | **Simulation detail by distance.** Full hourly detail near the player; daily or weekly summaries for distant households and other settlements. | Every person every hour | P1 | Engine |
| 1.6 | **Geography and space.** A map with places, distances, terrain, rivers, fords, woods, fields and pasture with real areas, so travel times follow distance and road tier. | Named places with fixed walk times | P1 | Engine |
| 1.7 | **Seasons, weather and climate.** A calendar, daily weather, seasonal temperature and rain driving growth, grazing, spoilage, travel, illness and fuel use, and bad years. | Fixed grazing season; scenario harvest percent | P1 | Engine, Research |
| 1.8 | **Regions.** Several settlements, roads between them, migration, market towns and trade routes. | One settlement plus an abstract trader | P1 | Engine |
| 1.9 | **Speed.** A town of 1,200 for a simulated year in about 10 s. | About 60 s | P1 | Engine |
| 1.10 | **Data tools.** One validator for all data files, a balance report, and a scenario runner with saved baselines to compare. | Stress tool and per-file checks | P1 | Engine |
| 1.11 | **Module structure.** Split `people.py`, with clear public interfaces between modules. | About 1,000 lines; modules reach into internals | P1 | Engine |

## 2. People

| # | Need | Now | Pri | Owner |
| --- | --- | --- | --- | --- |
| 2.1 | **Stats.** Strength, endurance, agility, dexterity, health, wits, perception and presence, each with a 0 to 100 range. They are set by age, sex, heredity, nutrition and work, change slowly, and drive work rates, carrying, contests and recovery. | None | P0 | Engine, Decide |
| 2.2 | **Skills.** Farming, herding, woodcraft, building, smithing, carpentry, milling and baking, brewing, dairying, weaving, tanning, trade, healing, teaching, leadership, persuasion, brawling, weapons, riding, foraging, cooking. Each has a 0 to 100 level gained through practice, teaching and apprenticeship and lost through disuse. They set output, quality, speed and odds. | None: every worker is equally able | P0 | Engine, Research |
| 2.3 | **More traits.** Add courage, honesty, temper, ambition, piety, loyalty, curiosity and patience to the existing five. Inherited loosely, shaped by upbringing, fixed in adulthood. | 5 traits | P0 | Engine, Decide |
| 2.4 | **Needs beyond food.** Rest and sleep, warmth and shelter, safety, company, faith and status, each with consequences. | Food and fatigue (Rise only), home condition | P1 | Engine |
| 2.5 | **Health.** Injuries (with location, severity and healing time), illness and contagion, chronic conditions, pregnancy and childbirth risk, nutrition beyond energy (protein, vitamins: scurvy, rickets), ageing effects. The healer gives real care. | Hunger, illness from starvation, death by age | P1 | Engine, Research |
| 2.6 | **Mood and stress.** A daily mood from needs, events and relationships that affects work, decisions, quarrels and health. | None | P1 | Engine |
| 2.7 | **Memory and beliefs.** What each person knows, believes, suspects and remembers about others, including rumours that may be false. | Affinity numbers only | P1 | Engine |
| 2.8 | **Relationship kinds.** Friend, rival, lover, mentor and apprentice, employer, creditor, patron, feud; histories of favours and wrongs. | Kin and one affinity number | P1 | Engine |
| 2.9 | **Reputation and gossip.** What the community thinks of a person, spread by talk, feeding choices, trade and elections. | None | P1 | Engine |
| 2.10 | **Goals and plans.** Life goals (land, marriage, a trade, office, revenge) and plans of several steps that NPCs pursue. | Only reactive rules | P1 | Engine, Decide |
| 2.11 | **Class and status.** Free, tenant, servant, craftsman, clergy, gentry; legal and social differences between them. | Wealth class only | P1 | Engine, Research |
| 2.12 | **Culture, faith and custom.** Holy days, feasts, rites of passage (weddings, funerals, naming), taboos, festivals, and how a setting's culture shapes them. | None | P2 | Engine, Research |
| 2.13 | **Education and apprenticeship.** Literacy, schooling, masters and apprentices, guild entry. | The teacher has no effect | P1 | Engine, Research |
| 2.14 | **Courtship and family.** Courtship before marriage, matchmaking, dowries, widowhood, remarriage, fostering, adoption, illegitimacy. | Monthly marriage chance | P2 | Engine |
| 2.15 | **Speech that fits the person.** NPC responses shaped by traits, mood, relationship and knowledge (engine content), voiced by narration (app). | Authored lines for Elin and Oren | P1 | Engine, App |

## 3. World and economy

| # | Need | Now | Pri | Owner |
| --- | --- | --- | --- | --- |
| 3.1 | **Prices that move.** Prices follow supply and demand, seasons and scarcity; market memory; haggling. | Fixed from the value table | P1 | Engine |
| 3.2 | **A labour market.** Wage work offered and taken; day labourers and servants; seasonal hiring at harvest. | Desperate-only hiring; council pay | P0 | Engine |
| 3.3 | **Land.** Ownership, tenancy, rent, strips and common fields, enclosure; land as wealth; clearing new land. | Fields belong to households, no tenure | P1 | Engine, Research |
| 3.4 | **Soil and farming practice.** Fertility, fallow and crop rotation, manure from livestock, ploughing with oxen, sowing seasons, weeds and pests. | Fixed yields; any time of year | P1 | Engine, Research |
| 3.5 | **Storage.** Capacity limits (granary, barn, cellar), pests, theft risk, and better preservation in good stores. | Unlimited stock; spoilage by food | P1 | Engine |
| 3.6 | **Transport.** Carrying limits, carts and pack animals, haulage costs, roads affecting loads. | Carry limit in data, unused | P1 | Engine |
| 3.7 | **Fuel and warmth.** Firewood or peat for heating and cooking all year, more in winter; cold harms health. | Fuel only for ovens and brewing | P1 | Engine |
| 3.8 | **Clothing.** Clothes and shoes wear out and need replacing (from the weaver, tanner and cobbler); cold without them. | Cloth is made but not worn | P1 | Engine |
| 3.9 | **Water and sanitation.** Wells and streams, water carrying, contamination, disease. | The well exists, unused | P2 | Engine |
| 3.10 | **Hunting, fishing, mining.** Game, fish and ores with seasons, permissions and limits. | None | P2 | Engine, Research |
| 3.11 | **Finer goods.** Household goods, furniture, pottery, iron goods, cloth grades, luxuries; production quality. | Basic goods only | P2 | Engine |
| 3.12 | **General contracts and debt.** Loans between people, interest where the setting allows, pledges and sureties, default and seizure. | Oren's deals, trader credit | P1 | Engine |
| 3.13 | **A working steady state.** The economy holds households above subsistence in ordinary years. | Forage days and bad debts are high | P0 | Engine |

## 4. Community, law and power

| # | Need | Now | Pri | Owner |
| --- | --- | --- | --- | --- |
| 4.1 | **Getting community work done.** Communal work days and paid labourers, so community buildings are kept up and projects finish. | Community buildings decay to 0%; projects stall | P0 | Engine |
| 4.2 | **Law and courts.** Laws and customs, accusation, evidence, the manor or village court, fines, stocks, outlawry; the constable's role. | Fines for caught thieves | P1 | Engine, Research |
| 4.3 | **Taxes and dues.** Rents, tithes, labour service, tolls, and lords' or crown taxes, set by setting. | Tithe and market toll | P1 | Engine, Research |
| 4.4 | **Outside authority.** A lord, a church and a crown with interests, demands and visits; charters (markets, fairs). | None | P1 | Engine, Research |
| 4.5 | **Factions and politics.** Factions, alliances and rivalries in the council, petitions, disputes over choices, deposition. | Choosing by standing; monthly proposals | P1 | Engine |
| 4.6 | **Defence.** Watch, militia, walls, alarms, and the response to threats. | None | P2 | Engine |
| 4.7 | **Relations between settlements.** Trade, marriage, feuds and war. | None | P2 | Engine |

## 5. Risk, conflict and danger

| # | Need | Now | Pri | Owner |
| --- | --- | --- | --- | --- |
| 5.1 | **Contests.** Physical and social contests (fights, grabs, chases, persuasion, intimidation, deception) resolved by stats, skills, condition, equipment, position and surprise, with weighted replayable chance and interruption. | Theft only; chance module ready | P0 | Engine, Decide |
| 5.2 | **Injuries and their effects.** Real consequences from contests and accidents, healing time, lasting harm, death. | None | P0 | Engine |
| 5.3 | **Weapons and armour.** Stats, wear and their effect on contests. | Item recipes only | P1 | Engine, Research |
| 5.4 | **Wildlife.** Wolves, boar and foxes threatening animals and travellers; hunting. | None | P2 | Engine |
| 5.5 | **Outlaws and raids.** Bandits on roads and raids on settlements. | None | P2 | Engine |
| 5.6 | **Disasters.** Fire, flood, drought, blight, livestock disease, with warnings and recovery. | Harvest percent only | P1 | Engine, Research |
| 5.7 | **Accidents.** Falls, tool injuries, drowning at fords, work hazards scaled by skill and condition. | Ford crossing in Rise | P1 | Engine |

## 6. Rise gameplay

| # | Need | Now | Pri | Owner |
| --- | --- | --- | --- | --- |
| 6.1 | **Rise on the living world.** The founder household arrives at a generated Greywater Reach (60 to 150 people), with real stock, recipes, neighbours with lives, a market and a headman. | Rise uses the older settlement rules | P0 | Engine |
| 6.2 | **Larger starting casts.** The four households are replaced by generated hamlets and villages with authored notable characters. | 11 people | P0 | Engine |
| 6.3 | **Free text.** Write speech and actions; interpret them; separate attempt from hoped-for outcome; ask when unclear; confirm risky actions; others react; resolve; write the scene. | Listed actions only | P0 | Engine (grammar, resolvers, parser, API), App (AI interpreter, prose) |
| 6.4 | **Verbs.** Move, look, take, give, trade, buy, sell, barter, eat, cook, make, gather, sow, harvest, build, repair, work, hire, rest, speak, ask, promise, threaten, push, strike, grapple, flee, steal, hide. | About 20 Rise actions | P0 | Engine |
| 6.5 | **Goals and progression.** A founding arc (permission, shelter, first harvest, neighbours, a hamlet, then a village with a council), with milestones, and the player able to stand for office. | Shelter and invitation only | P1 | Engine, Decide |
| 6.6 | **What happened while you were away.** A summary of what changed while time passed (births, deaths, prices, gossip, council decisions), limited to what the character knows. | Receipts per action | P0 | Engine, App |
| 6.7 | **Time controls.** Wait an hour, a day, until something happens, until a goal; interruptions for important events. | Wait an hour | P0 | Engine, App |
| 6.8 | **Household management.** Assign family members' work, set the meal policy, manage the stores, ledger and animals. | Founder only acts | P1 | Engine, App |
| 6.9 | **Story hooks.** Emergent situations surfaced as hooks: a neighbour in debt, a dispute, a courtship, a theft, a council vacancy. | None | P1 | Engine |
| 6.10 | **Difficulty and pacing.** Choices for scarcity, risk, mortality and simulation speed; a gentle opening. | None | P1 | Engine, Decide |
| 6.11 | **Onboarding.** A guided first day. | None | P1 | App |
| 6.12 | **Balance targets.** Agreed measures: a player can feed a household with sensible play, famine is survivable with help, and a hamlet grows into a village in about N years. | None | P0 | Decide, Engine |

## 7. App and interface (Emergent)

| # | Need | Pri |
| --- | --- | --- |
| 7.1 | Household view: people, needs, health, stats and skills, work, stores and ledger (with decimals), animals | P0 |
| 7.2 | People panel: who someone is, relationship, what you know of them | P0 |
| 7.3 | Map of the settlement and region: buildings, fields, roads, condition | P1 |
| 7.4 | Market view: prices, stalls, barter by value | P1 |
| 7.5 | Council view: offices, minutes, petitions | P1 |
| 7.6 | Free-text composer with clarifying questions and risky-action confirmation | P0 |
| 7.7 | Alpha-grade narration: grounded, budgeted, failure-safe (work order already issued) | P0 |
| 7.8 | What-happened summary and time controls | P0 |
| 7.9 | Settings for difficulty and pacing; accessibility | P1 |
| 7.10 | The six open billing and sharing issues | P1 |

---

## Claims (agreed 1 December 2026)

### Claude: Fulcrum Engine and the local app

Everything that changes how the world behaves, so the rules stay consistent,
conserved and tested in one place.

- **Section 1, all foundations:**
  - decimals and precision;
  - the living world inside the Core;
  - per-character knowledge;
  - bounded logs and save size;
  - simulation detail by distance;
  - geography, seasons and weather, regions;
  - speed, data tools, module structure.
- **Section 2, the people engine:** stats, skills, traits, needs, health, mood,
  memory and beliefs, relationships, reputation and gossip, goals, class,
  apprenticeship, courtship. Also the engine side of speech (2.15): choosing what
  an NPC says or does from their state. Culture and faith (2.12) as engine rules,
  with content from ChatGPT.
- **Section 3, the whole economy.**
- **Section 4:** law, taxes, outside authority, factions, defence, relations
  between settlements, and getting community work done.
- **Section 5:** contests, injuries, weapons, wildlife, outlaws, disasters,
  accidents.
- **Section 6, the engine side of Rise:**
  - Rise on the living world, with larger generated casts;
  - the verbs;
  - free text: the action grammar, splitting the attempt from the hoped-for
    outcome, reactions and interruption, contest resolution, the rule-based parser
    and the interpretation API;
  - what happened while you were away, as data limited to the character's knowledge;
  - time controls, household management rules, story hooks, difficulty settings.
- **The local WorldWard app** (`WorldWard/`): keep it playable and in step with each
  engine release.
- **Joining, versioning, testing and releasing** all four repositories.

**Order:**
1. Bounded logs, and community work that gets done (4.1).
2. Stats, skills and traits.
3. Decimal precision.
4. A labour market and an economy with a margin.
5. Rise on the living world, with per-character knowledge.
6. Free text with contests and injuries.
7. Then the rest by priority.

### Emergent: the WorldWard web app

Everything players see and touch in the browser, and everything that calls an AI
model.

- **Section 7, all of it:**
  - household, people, map, market and council views;
  - the free-text composer with clarifying questions and risky-action confirmation;
  - Alpha-grade narration;
  - the what-happened summary and time controls in the interface;
  - settings and accessibility;
  - the six open billing and sharing issues.
- **6.3, the AI interpreter:** turning a player's words into the engine's
  interpretation format, and writing the scene from the engine's results.
- **2.15, voicing NPC speech:** prose and voice for what the engine decides an NPC
  says.
- **6.11:** onboarding and the guided first day.
- **Playtesting the web app** with its test agent after each engine release,
  reporting broken flows and confusing moments.

Emergent never decides outcomes. It calls the engine and presents what it
returns.

### ChatGPT: research and content

Everything that needs reading, sourcing and writing rather than engine code.

- **The research brief:** all 21 topics.
- **Turning research into data:** proposed values for `materials.json`,
  `animals.json`, `production.json`, `buildings.json` and `currencies.json`, in those
  files' existing formats, each value with its source and confidence. Claude checks
  and merges them.
- **Content:**
  - name lists by setting and region;
  - notable authored characters for Greywater Reach and other starts, with history,
    family, job and personality, in the cast format;
  - banks of NPC lines and reactions by trait, mood and situation;
  - descriptions of buildings, goods, animals and trades;
  - culture and faith content: holy days, feasts and rites, by setting.
- **Other campaigns:** opening designs for the eight held Rise families (H01 to
  N01, F01) and the historical starts, in the catalogue's formats.
- **Review and options:**
  - check every threshold in `LIVING_WORLD_DESIGN.md` against the research and
    flag implausible ones;
  - draft balance-target options for the user to choose from (6.12);
  - draft the stat list and ranges for the user's decision (2.1).

ChatGPT's work arrives as documents or data files. Content and catalogue data may go
to the WorldWard-Catalog repository.

### The user: decisions

- The stat list and ranges.
- How deadly contests are.
- Balance targets.
- A review pass on the thresholds Claude set.
- Tone, and anything that sets the game's character.

---

## Research brief for ChatGPT

**Purpose:** give the Fulcrum Engine sourced, plausible numbers and practices. The
engine uses them as tunable data, so ranges and confidence matter more than one
precise figure.

**Settings, in order:**
1. Late medieval England and northern France, about 1300–1450, peasant and small-town life.
2. The Roman Republic and early Empire (Italy), rural and small-town life.
3. Generic fantasy analogues: reuse the medieval figures; note anything that differs.

**Deliverable for each topic:** a table with:
- the quantity and unit;
- low, typical and high values;
- region and period;
- sources (author, title, year; a page or table number where possible);
- confidence (high, medium, low);
- notes on variation (class, season, region).

Also a short paragraph on practice (how it was actually done). Mark clearly where
evidence is thin or where a figure is a modern estimate.

**Topics:**

1. **Diet:** daily food by class, season and labour; calories; bread, pottage, ale;
   meat, dairy and fish frequency; fasting days; children's and elders' diets;
   deficiency diseases and when they appear.
2. **Food storage and spoilage:** grain losses by storage type; how long salted,
   smoked and dried foods last; root cellars; cheese and butter keeping.
3. **Crops:** seed rates, yields per acre and yield ratios, growing seasons and the
   farming calendar, fallow and rotation systems, effects of manure, harvest failure
   frequency and severity.
4. **Labour:** hours per task: ploughing an acre with oxen; sowing, weeding, reaping
   and threshing; haymaking; hedging; felling and dressing timber; digging; building
   tasks. Typical working days and holidays.
5. **Livestock:** milk yields of medieval cows, ewes and goats; fleece weights;
   carcass weights; fertility and lambing or calving rates; herd mortality; pasture
   per head; winter fodder; pannage for pigs; poultry and egg yields.
6. **Buildings:** materials and labour for cruck houses, longhouses, timber-framed
   houses, stone houses, barns, mills, smithies, churches and bridges; maintenance
   cycles (rethatching intervals); lifespans; village and town layouts.
7. **Tools and goods:** iron per tool, tool lifespans and repair, prices; clothing:
   items owned per person, how long they lasted, cloth needed.
8. **Prices and wages:** grain, livestock, tools, cloth, building materials, land
   rents; daily wages by skill; sources such as Phelps Brown and Hopkins, Gregory
   Clark, Farmer, Dyer. Roman equivalents (the Edict of Diocletian is late, but say
   how to use it).
9. **Money:** coins in circulation, how much cash peasants held, the share of credit
   and barter.
10. **Population:** birth rates, age-specific mortality, infant and child
    mortality, marriage ages, household size and structure, migration, life
    expectancy at birth and at 20.
11. **Health:** common illnesses by season, epidemics, childbirth mortality,
    injuries and healing times, what healers could do.
12. **Village government:** reeve, hayward, beadle, constable; manor courts and
    juries; byelaws; how officers were chosen; terms; duties; village and borough
    councils; Roman equivalents (magistri pagi, decuriones).
13. **Law and crime:** common offences, fines and punishments, rates of theft and
    violence, how disputes were settled.
14. **Taxes and dues:** tithes, rents, labour services, heriot, merchet, lay
    subsidies, tolls; what share of output they took.
15. **Markets and trade:** market and fair frequency, distances travelled, what was
    traded, merchants and pedlars, guild rules.
16. **Transport:** walking and cart speeds by road type and season, loads per
    person, horse, ox and cart, haulage costs.
17. **Seasons and weather:** the agricultural calendar, typical weather patterns,
    frequency of bad winters, floods and droughts in the period.
18. **Fuel:** firewood or peat used per household per year; charcoal yields; who
    gathered it and the rights to gather.
19. **Skills and training:** apprenticeship lengths by trade, how skill affected
    output, the share of literacy.
20. **Fights and contests:** what is known of brawls, injuries from blows, weapon
    carrying, and how often fights led to death (coroners' rolls).
21. **Social life:** feasts, holy days, church attendance, rites of passage, social
    ranks and what they allowed.

**Format note:** one document per topic, or one long document with these headings,
in Markdown, with tables first and prose after.
