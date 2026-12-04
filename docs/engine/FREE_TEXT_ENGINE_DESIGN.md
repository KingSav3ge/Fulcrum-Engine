# Free text on the engine side: design (C6.3)

**Status:** design and opt-in prototype, 2 December 2026 (Claude). The user adopted option 1 for F1 to F4 on 2 December 2026. It builds
on the user's adopted free-text rules in `LIVING_WORLD_DESIGN.md` section 3. Nothing
changes current play: the prototype runs only when a cast selects
`rules: {"freetext": "freetext-1", "contests": "<profile>"}`. **Every number here and
in `FulcrumEngine/data/freetext.json` is Claude's, for the user to review.** Four
rule choices for the user are at the end (F1 to F4).

## The rules this follows (adopted 1 December 2026)

- Players write what their characters say and do in their own words.
- **Intent is not outcome.** What the player writes is what the character attempts.
  "I punch him in the mouth, sending his teeth flying" is an attempt to punch.
- Clear actions run immediately; an unclear one gets one question; a risky or
  irreversible one is confirmed first.
- Others can intervene. Distance and readiness matter: someone across the room can't
  stop a punch in time.
- The engine decides every outcome with replayable chance. AI may interpret words
  and write prose, never decide results.
- Characters act only on what they know.

## The pipeline

```
player's words
   │
   ▼
1. Interpret  ── the app's AI (E2.1), or the engine's rule-based parser as fallback
   │             → an interpretation: speech, attempts, hopes
   ▼
2. Review     ── the engine checks it against what the character can see and own
   │             → ready / one question / confirm with a warning / rejected
   ▼
3. Reactions  ── everyone present who notices may step in, strike first or flee,
   │             if they can reach in time
   ▼
4. Resolve    ── what survives is settled by contests.py and chance.py
   │
   ▼
5. Record     ── a what-happened record: speech as written, facts with odds and
                 draws, hopes kept as intentions; the app writes the scene from it
```

## 1. The interpretation format

The app's AI and the engine's parser both produce the same shape. The engine treats
it as a proposal and checks every part.

```json
{
  "schema": "fulcrum-interpretation-1",
  "actor": "oren",
  "text": "\"You thieving rat!\" I punch Jory in the mouth, sending his teeth flying",
  "speech":  [{"words": "You thieving rat!", "to": "jory"}],
  "actions": [{"verb": "strike", "target": "jory", "instrument": null,
               "intent": "hurt", "sneak": false, "confidence": 90}],
  "hopes":   ["sending his teeth flying"],
  "positions": {"elin": 2, "mira": 6}
}
```

- **speech**: the player's words, quoted exactly. Saying something always happens,
  even if nobody listens.
- **actions**: one per clause, in order. Each has a verb from the grammar below, a
  target (a person the character can see), an instrument (an item the household
  owns), the intent (`subdue`, `hurt` or `kill`; the character's aim, not a
  result), whether they try to go unseen, and the interpreter's confidence (0 to 100).
- **hopes**: everything the player wrote about the result. These are kept as the
  character's intention, which narration may voice, but they are **never recorded as
  fact** and never reach a resolver.
- **positions** (optional): distances in metres from the scene, used for who can
  step in. Until scenes have real layouts (with C1.3), everyone present counts as 2 m
  away.

## 2. The action grammar

| Verb | How the engine settles it | Wind-up | Risky (confirm) | In the prototype |
| --- | --- | --- | --- | --- |
| speak | always happens; heard by everyone present | 0 | no | yes |
| look | lists who the character can see | 0 | no | yes |
| strike | a blow (contests.py): lands, how bad, where | 0.7 s, +1.5 s to draw a weapon | yes | yes |
| shove | contest; success knocks the target down | 0.6 s | yes | yes |
| grapple | contest; success holds the target | 0.9 s | yes | yes |
| threaten | intimidation contest; they back down, refuse, or square up | 0 | no | yes |
| persuade / ask | persuasion contest; they agree or refuse | 0 | no | yes |
| deceive | deception contest; if believed, the claim enters their knowledge as unverified | 0 | no | yes |
| flee | chase contest against anyone hostile who gives chase | 0 | no | yes |
| move, take, give, trade, eat, make, gather, build, work, rest, promise | the existing resolvers (materials, people, construction, trade) | varies | some (giving away most of your food) | recorded as attempted, no effect yet |

A verb the engine can't simulate yet is **recorded as attempted, with no invented
effect**, as the adopted rules require. Joining the non-contest verbs to the existing
resolvers is the next step once Rise runs in the region (R5).

## 3. Review: ready, one question, confirm or rejected

Before anything changes, `review` checks each attempt:

- **Unclear:** confidence under 60, or a verb that needs a target without one. The
  engine returns one short question ("Who do you want to strike?"). The app asks it
  and sends a corrected interpretation.
- **Rejected:** the target isn't here ("They are not here."), or the household doesn't
  own the instrument ("You have no spear to hand."). Characters act only on what they
  can see and hold.
- **Risky:** striking, shoving or grappling. The engine returns a warning ("Striking
  with a knife can kill or maim, and can be stopped or turned against you.") and does
  nothing until the player confirms.
- **Ready:** everything else runs immediately.

A review never changes the world.

## 4. Reactions and interruption

Before an attempt resolves, everyone present gets a reaction, decided by their own
rules, not by the player or the AI.

**Can they reach in time?** Every physical attempt has a wind-up: the time from
starting to the moment it lands. A bystander can step in only if their reaction time
plus the time to cover the distance is shorter than the wind-up.

- Reaction time: 0.9 s, quicker with agility (4 ms a point) and perception (2 ms a
  point), never under 0.2 s.
- Running speed: 3 m/s plus 0.04 m/s per point of agility (an average person: 5 m/s).

So a punch (0.7 s) is over before anyone 2 m away can move, but drawing a knife first
(2.2 s in all) gives a quick neighbour time to grab the arm. In 200 tries in
Greywater Reach, where three of the people present care about Jory, Oren's punch was
never stopped (it landed 126 times), while his drawn knife was stopped 143 times.

**Who steps in?** A bystander who cares about the target (kin, affinity of 30 or more,
or the constable or steward) steps in if their courage is 40 or more, and shouts if
it's lower. Others watch. Stepping in is a "grab an arm" contest; if it succeeds, the
attempt is stopped.

**The target.** If the target notices (they always do unless the attacker tries to go
unseen and wins a stealth contest), and they can react before the blow lands:

- a hot temper (65 or more) strikes first. If that blow downs the attacker, the
  attempt never happens;
- low courage (under 30) tries to flee: a chase contest, and success means the blow
  finds nobody;
- everyone else defends normally.

A target who didn't notice is struck with surprise (+25% to land).

**After the blow**, the target responds by their own rules: a temper of 50 or more
hits back once, otherwise they back away. A longer fight is the next action, either
the player's or the other character's.

## 5. Resolution

What survives is settled by `contests.py` (see `CONTESTS_AND_INJURIES_OPTIONS.md`):
stats, skills, traits, hunger, illness, pain, weapon, reach, surprise and position set
the odds, and one draw from `chance.py` answers each question. Each draw is keyed to
the world state, the request id and a label naming the question, so:

- the same request at the same state always gives the same result;
- a request id can be resolved **once**: a retry returns the stored record and changes
  nothing (no repeated effects);
- nobody can reroll by rephrasing, because the review is free but the commit is
  final.

Effects are real and recorded: wounds (with pain, healing time, crisis and possible
lasting harm), deaths, practice, changes in affinity (−30 toward whoever struck you,
−10 from witnesses), and beliefs (a deception that works puts the claim into the
target's knowledge, marked unverified).

## 6. The what-happened record

`resolve` returns the record the app writes the scene from. It holds:

- **said**: the words exactly as written, who they were addressed to, and who heard;
- **attempts**: for each action, its status (`done`, `missed`, `failed`, `stopped`,
  `evaded`, `pre-empted`, `not_simulated`, `rejected`) and the facts in order: who
  stepped in, who struck first, who fled, every blow with its odds and draw, every
  wound with its severity and place, and deaths;
- **hopes**: each one marked "intended, not fact";
- **rules**: the profiles in force, for replay.

Narration may say what the character meant ("Oren swings for Jory's teeth") but must
say what actually happened ("Jory ducks and the blow glances off his shoulder").

## 7. The interpretation API for Emergent (E2.1)

Two calls, both against the engine:

1. **`review(interpretation)`**: free and changes nothing. It returns the status,
   any question, warnings and the attempts as the engine understood them. The app
   shows the question or the warning.
2. **`resolve(interpretation, request_id, confirmed)`**: commits once per request id
   and returns the what-happened record. `confirmed` must be true for risky attempts.

The app never decides outcomes. If it needs behaviour the engine lacks, the engine
builds it. The parser in `freetext.parse` is the fallback when no AI is available,
and a reference for the format.

## 8. What the prototype covers

`FulcrumEngine/runtime/freetext.py` with `data/freetext.json`, tested in
`tests/test_freetext.py` (18 tests):

- the rule-based parser: quoted speech, one action per clause, targets by name or
  pronoun, weapons, intent words, stealth words, and hopes split off at phrases like
  ", sending", ", so that" and "hoping";
- review with questions, rejections and warnings;
- reactions with timing and distance, stepping in, striking first and fleeing;
- strike, shove, grapple, threaten, persuade, deceive, flee and look;
- once-only, replayable resolution and the what-happened record.

Not yet: positions from real scene layouts, joining the other verbs to their
resolvers, the HTTP endpoint in the host, NPCs starting free-text actions of their own,
and per-character knowledge beyond told claims (C1.3).

## Rule choices for the user

### F1. What the player sees before confirming a risky attempt

1. **A warning in words only** ("Striking with a knife can kill or maim"). No odds.
   *Recommended:* it fits "warnings first" and keeps the player reading the
   situation, not a number.
2. **A rough band** ("you are likely / unlikely to land this"), from what the
   character can see of the other person.
3. **The exact odds**, as the engine computes them.

### F2. How many actions one turn can hold

1. **All clauses, in order.** If one is stopped or the character is downed, the rest
   don't happen. *Recommended:* it reads naturally and still lets the world interrupt.
2. **One physical action a turn**, with speech and looking free alongside it.
3. **One action of any kind a turn.**

### F3. What happens after a blow

1. **The other person responds once** (hits back, backs away, flees or calls for
   help), then it's the player's turn again. *Recommended:* the player keeps control,
   and each step is a fresh choice with its own warning.
2. **The fight runs to its end automatically** (yield, down, break apart, or death),
   then the scene is written.
3. **The player chooses each time** whether to keep fighting or stop, with the full
   fight running only if they agree.

### F4. Whether bystanders step in on their own

1. **Yes, by their own rules** (who they care about, their courage, how close they
   are). *Recommended:* the world reacts without being told, as the adopted rules say.
2. **Only the constable, steward and kin.**
3. **Nobody yet**, until per-character knowledge (C1.3) is built.

All of the reaction numbers (the 0.9 s reaction time, 5 m/s running, courage 40 to
step in, temper 65 to strike first, courage 30 to flee, temper 50 to hit back,
affinity 30 to care, confidence 60 to ask a question) are Claude's, for review.

## Adopted (user, 2 December 2026)

The user approved the recommended options on 2 December 2026: Grounded for U2,
and option 1 for each of F1 to F4. The section below records how they were built.

### Provisional choices built overnight (2 December 2026)

At the coordinator's request, the recommended option for each choice is built and
switched on provisionally, so the prototype can be tried as a whole. **The user has
not chosen yet.** Each is one line in `data/freetext.json` under `choices`, and the
other options are built too, so switching needs no code:

| Choice | Built as (provisional) | Other options, also built |
| --- | --- | --- |
| F1 what the player sees | `words`: a warning, no odds | `band` (unlikely, doubtful, even, likely, very likely), `odds` |
| F2 actions in a turn | `all_clauses`: in order; a stopped attempt or a downed character ends the turn (`not_reached`) | `one_physical`, `one_action` (the rest are `not_this_turn`) |
| F3 after a blow | `respond_once`: the other hits back once or backs away | `fight_to_end` (the full fight runs), `player_chooses` (they square up and a fight is offered) |
| F4 bystanders | `own_rules`: kin, friends (affinity 30+), the constable and steward | `officials_and_kin`, `nobody` |

A cast that selects `freetext-1` without naming a contests profile now uses the
provisional U2 choice, Grounded (`provisional_profile` in `data/contests.json`).
The what-happened record lists the choices in force under `rules`, for replay.

## Everyday verbs (`freetext-2`, PROVISIONAL, 3 December 2026)

The coordinator's check of 3.5.9.6 found that "I gather firewood at the edge of the woods" was
accepted and nothing happened. `freetext-2` is `freetext-1` with everyday verbs added. Each verb
is played by a household action the engine already has; none is a new mechanic. Code:
`runtime/everyday.py`, numbers: `data/everyday.json`, tests: `tests/test_everyday.py`. Rise uses it
through the new profile `rise-world-2` (`RISE_WORLD_API.md`); `freetext-1` and `rise-world-1` keep
their meaning for older saves.

| Verb | Existing action that plays it |
| --- | --- |
| gather (firewood, timber, wattle, thatch, earth, stone, wild food) | the gathering jobs in `data/materials.json` (tools, yields, the land's limits, tool wear) and foraging an area's wild food |
| fetch water | water is already drawn from the well when cooking uses it; fetching spends the time (E2) |
| build / work on a project | `construction.work_hour`, which gets materials first as every builder does |
| sow, tend, harvest; work the fields | `people._farm`, limited to that one job (or all of them, in the routine's order) |
| cook | the household meal, with the founder as the cook (`cooking.plan`) |
| eat | the household's next meal at home; a visitor's meal from what they carried |
| buy, sell | the carrier of `carrier-2`, at the published price and the trader's buying terms |
| rest | time passes, no work |

**Never a silent no-op.** Under `freetext-2`, review gives a question for a clause it cannot read
("I did not understand "juggle". What do you want to do?"), for an empty turn, and for a missing
detail ("How much (in kg) salt do you want to buy?", "What do you want to gather?"), and a reason
for anything it cannot play now ("You need a billhook to gather wattle", "Nothing is ripe yet; your
crop should be ripe in about 29 days", "The carrier is not here now. It calls every 7 days from
10:00 to 16:00; next on day 6"). The verbs `freetext-1` recorded with no effect (move, take, give,
make, promise) now get the reason "The world cannot play this yet".

**Time.** Everyday actions take hours, and the world lives through them. The parser reads "for 3
hours", "until noon", "until 4 pm", "all day" and "until it is done". Work stops at bedtime and is
not started at night without asking. The founder stops early if the household hears news that
would stop waiting.

**Carrier at the player's place.** Under `rise-world-1` the player's place, which lives hour by
hour, was skipped by its region carrier, and the old self-supplying trader (goods and coin from
nowhere) called there instead. Under `rise-world-2` the carrier calls at its arrival hour on its
visit day, once, and the founder can buy and sell with it while it is there (E4).

### Rule choices for the user (E1 to E4)

Built as option 1 each, provisionally, so the verbs can be played; each is one line in
`data/everyday.json`. The numbers are Claude's.

**E1. How long an everyday action lasts when the player does not say**
1. **Half a day, 4 hours** (built). *Recommended:* a turn moves the story on, and "all day" or
   "for an hour" still works.
2. Until the end of the working day (18:00).
3. One hour at a time.

**E2. Fetching water**
1. **As now** (built): the engine draws water when cooking uses it, so fetching spends an hour and
   nothing is stored. *Recommended for now:* it changes nothing for the rest of the world.
2. Water becomes a household stock: one trip takes 30 minutes and carries 20 litres, cooking uses
   stored water first, and households fetch when it runs low. A new rule for every household; not
   built.
3. The engine answers "Your household draws water as it needs it" and no time passes.

**E3. Eating**
1. **With the household at its next mealtime** (built); a visitor eats now from what they carried.
   *Recommended:* it keeps the adopted two meals a day.
2. An extra meal at once from the household's stores (more food used that day).

**E4. When the founder can deal with the carrier**
1. **On its visit day from its arrival at 10:00 until 16:00** (built; 16:00 is Claude's number).
   *Recommended:* time to walk over and bargain, and it leaves before dark.
2. Only in the hour it arrives (10:00 to 11:00).
3. All of its visit day, until bedtime.

### What playing the verbs showed (3 December 2026)

- The founder's household starts with no billhook, so the hovel stops for want of wattle
  ("the materials could not be got: short of 120 kg of wattle") until the founder buys one from
  the carrier (2d 1f). Worth knowing for the start; the start's stock is Claude's number.
- While the founder holds still or does an everyday action, the daily hunger check skips them
  (people.py skips every character marked as the player), so the founder never goes hungry unless
  they follow the household routine. This was already so in 3.5.9.6. To fix, not a rule.
- Harvesting the 1,000 m² field is 100 hours of work for one person under the current crop
  numbers, so "harvest until it is done" stops at bedtime and needs several days.

### Adopted (user, 3 December 2026)

- **E1: one hour at a time.** An everyday action the player gives no length for lasts one hour.
- **E2: water becomes a stored supply** (rule `water-1`, `data/cooking.json` 'water', used by
  `rise-world-2`). A trip takes 30 minutes and carries 20 litres, so an hour of fetching stores 40
  litres; cooking takes stored water first. Claude's numbers, for review: a household with under 10
  litres stored sends someone to fetch for an hour between 8:00 and 12:00, as it does for firewood;
  if the store still runs short, the rest is drawn at the pot as before and counted
  (`water_drawn_short_ml`). There is no drinking or washing water yet, only cooking water.
- **E4: the carrier from 10:00 to 16:00 on its visit day.** The 4 PM is Claude's number, on the
  card the user chose.
- **E3: eat at the next mealtime.** At home the founder eats with the household at its next
  mealtime; away from home they eat from what they carried, at once.
