# How deadly contests are: options for decision U2

**Status:** decided. The user adopted Option 2, Grounded, on 2 December 2026. The options below are kept for the record. Needs C5.1
(contests) and C5.2 (injuries). Nothing here changes current play: the prototype runs
only when a cast opts in with `rules: {"contests": "<profile>"}`.

**Every number in this document and in `FulcrumEngine/data/contests.json` is
Claude's, for the user to review.** Research from ChatGPT (G1.11 health, G1.20 fights
and coroners' rolls) should check them later.

## What is already decided

- Death and lasting harm are possible, with warnings first (user, 1 Dec 2026).
- Contests use weighted, replayable chance: condition, skill, size, reach, equipment,
  position and surprise set the odds, and one draw decides each question, so nobody
  can reroll (user, 1 Dec 2026).
- A player's words are only an attempt. The engine decides what happens.

What is still open is **how deadly**: how often a fight ends in a death, a maiming or
a wound that takes weeks to heal. That sets the character of the whole game, so it is
the user's choice.

## How a fight works in the prototype

A fight is a series of blows. In each exchange, each side strikes once, the quicker
first (agility and perception), and a surprised side loses its first blow.

For every blow the engine asks three questions, each settled by one draw:

1. **Does it land?** The odds start at 55%. They move 1% for every point the
   attacker's score beats the defender's:
   - **attacker:** agility (counted twice), dexterity and strength, plus half their
     brawling skill;
   - **defender:** agility (counted twice) and perception, plus half their brawling.

   Hunger (−5 points), starving (−15), illness (−20) and pain from earlier wounds (half
   the pain, at most −30) lower a score. Surprise adds 25% to the odds, striking from
   behind 15%, a target on the ground 30%. Reach adds 4% per step: fists 0, knife 1,
   axe 2, spear 3. Odds always stay between 5% and 95%.
2. **How bad?** A bruise, a minor wound (a cut, a split lip), a serious wound (a deep
   cut, a broken bone) or a critical one (a skull fracture, a gut wound). The weapon
   sets the spread, and the option chosen below sets how heavy it is. A stronger
   attacker against a less hardy defender shifts it toward serious. How hard the
   fighter means it matters too: someone who only wants to win pulls their blows (half
   the serious and critical share), someone meaning to kill strikes harder (one and a
   half times).
3. **Where?** Head, body, arm or leg. This decides which stats lasting harm takes:
   head (perception and wits), body (endurance and health), arm (dexterity and
   strength), leg (agility and endurance).

**A fight ends when:**

- someone yields: their pain passes a limit set by courage and temper;
- someone goes down: a critical wound, or pain of 80 or more;
- someone is killed outright; or
- 12 exchanges pass and they break apart.

A fighter who wants to win stops when the other yields or goes down. Someone who wants
to hurt keeps going until the other is down. Someone meaning to kill keeps striking a
person who is down.

**After the fight**, each wound has pain, a healing time and a share of normal work
the wounded person can still do. A serious or critical wound has a **crisis on the
third day**: one draw decides whether it kills (bleeding, fever, festering), and
another whether it leaves lasting harm (stats lost for good). The day before, a
warning goes out that the wound is grave. A healer who is alive and well in the
settlement lowers the odds of dying and speeds healing with skill.

Closed injuries from fists and blunt blows kill less often than open wounds: a
quarter of the odds for fists, 70% for blunt weapons, and all of it for blades and
spears.

## The four options

Each option was measured with `tools/contest_deadliness.py`: 4,000 fights per
situation between adults aged 16 to 50 from a generated 120-household settlement
(seed 7). A second settlement (seed 11, 2,000 fights) gave figures within about one
point. The figures show what share of fights end with someone dead, counting deaths
on the spot and deaths from wounds by the third day.

### Option 1: Rough but forgiving (`contest-1-forgiving`)

Fists almost never kill. Weapons wound often, but most wounds heal.

| Situation | Killed on the spot | Dead in days, untended | Dead in days, with a healer | Lasting harm | Serious wound |
| --- | --- | --- | --- | --- | --- |
| Fist fight, both want to win | 0.0% | 0.0% | 0.0% | 0.2% | 2.3% |
| Angry brawl, both want to hurt | 0.0% | 0.0% | 0.0% | 0.4% | 4.8% |
| Knife against bare hands | 0.2% | 1.4% | 0.6% | 2.5% | 34% |
| Knife against knife | 0.3% | 2.6% | 1.1% | 3.5% | 47% |
| Axe against bare hands | 0.5% | 2.5% | 1.3% | 4.0% | 52% |
| Ambush meaning to kill, knife | 0.5% | 3.4% | 1.4% | 5.0% | 51% |

### Option 2: Grounded (`contest-1-grounded`), recommended

Fists rarely kill, an angry brawl sometimes does, and weapons are genuinely dangerous.
A healer saves about a third of those who would otherwise die.

| Situation | Killed on the spot | Dead in days, untended | Dead in days, with a healer | Lasting harm | Serious wound |
| --- | --- | --- | --- | --- | --- |
| Fist fight, both want to win | 0.0% | 0.2% (1 in 500) | 0.1% | 1.8% | 5.8% |
| Angry brawl, both want to hurt | 0.2% | 0.9% (1 in 110) | 0.5% | 2.9% | 13% |
| Knife against bare hands | 3.0% | 12.5% (1 in 8) | 7.6% (1 in 13) | 9.3% | 46% |
| Knife against knife | 4.0% | 16.8% | 10.3% | 11.5% | 60% |
| Axe against bare hands | 4.5% | 17.7% | 11.4% | 11.8% | 59% |
| Ambush meaning to kill, knife | 7.5% | 22.5% | 16.7% | 16.6% | 63% |

### Option 3: Harsh (`contest-1-harsh`)

Every blow matters. Wounds fester, and lasting harm is common.

| Situation | Killed on the spot | Dead in days, untended | Dead in days, with a healer | Lasting harm | Serious wound |
| --- | --- | --- | --- | --- | --- |
| Fist fight, both want to win | 0.8% | 2.4% | 1.5% | 5.1% | 9.4% |
| Angry brawl, both want to hurt | 1.1% | 3.4% (1 in 30) | 2.2% | 8.1% | 19% |
| Knife against bare hands | 6.9% | 28% (1 in 3.5) | 18.9% | 15.3% | 50% |
| Knife against knife | 8.6% | 35.8% | 24.6% | 18.7% | 65% |
| Axe against bare hands | 10.8% | 37.5% | 27.0% | 17.8% | 60% |
| Ambush meaning to kill, knife | 17.9% | 43.6% | 33.4% | 22.2% | 64% |

### Option 4: Grounded, but killing takes intent (`contest-1-intent`)

The same wounds as Grounded, but nobody is killed on the spot unless the attacker means
to kill. Wounds kill less often too. Deaths in an ordinary fight come only from
untended wounds.

| Situation | Killed on the spot | Dead in days, untended | Dead in days, with a healer | Lasting harm | Serious wound |
| --- | --- | --- | --- | --- | --- |
| Fist fight, both want to win | 0.0% | 0.1% | 0.1% | 1.9% | 5.8% |
| Angry brawl, both want to hurt | 0.0% | 0.4% | 0.1% | 3.1% | 13% |
| Knife against bare hands | 0.0% | 6.2% (1 in 16) | 2.0% | 11.6% | 49% |
| Knife against knife | 0.0% | 8.5% | 3.0% | 14.3% | 64% |
| Axe against bare hands | 0.0% | 9.4% | 3.2% | 15.2% | 64% |
| Ambush meaning to kill, knife | 7.5% | 17.8% | 11.9% | 17.2% | 63% |

### Recommendation: Option 2, Grounded

It keeps the adopted rule that death and lasting harm are possible, it makes drawing a
weapon a serious choice, and it makes the healer matter. Fist fights stay mostly
survivable, which suits a village where quarrels happen often. Option 4 is a good
alternative if the user wants deaths to come only from someone meaning to kill or from
neglect, though it makes a weapon in a fight much less frightening.

Whatever is chosen, the warnings stay: a player is always told before a risky attempt
(see the free-text design), and a grave wound is announced the day before its crisis.

## Smaller numbers for review (all Claude's)

These sit under every option and can be changed separately:

| Number | Value | What it does |
| --- | --- | --- |
| Base odds to land a blow | 55% | Equal fighters land a little over half their blows |
| Odds per point of difference | 1% | How much stats and skill matter |
| Odds limits | 5% to 95% | Nothing is ever certain |
| Surprise / from behind / target down | +25% / +15% / +30% | Position |
| Reach | +4% per step | Spear over axe over knife over fists |
| Yield limit | 6 + 30% of courage + 10% of temper (in pain) | About 25 pain for an average person: four bruises, or a cut and a bruise |
| Down | 80 pain, or any critical wound | Out of the fight |
| Crisis day | Day 3 | When a grave wound kills or leaves lasting harm |
| Warning | 1 day before the crisis | The adopted "warnings first" rule |
| Healer speed | each day heals 1 day plus a quarter of the healer's skill as a percent | A healer with skill 60 heals 15% faster |
| Closed wounds | fists 25%, blunt 70% of the death odds | Bruising kills less than bleeding |
| Practice | 30 minutes of brawling practice per fight | Fighters learn |
| Ill will | −30 toward whoever wounded you, −10 from witnesses toward anyone who drew a weapon or meant harm | Consequences last |

## Other contests

The same machinery settles contests that aren't fights. Each is one draw: base odds,
plus 1% per point of difference.

| Contest | Base | Attempt uses | Resisted by |
| --- | --- | --- | --- |
| Shove | 55% | strength, agility, a little brawling | strength, agility, a little brawling |
| Grapple | 50% | strength, agility, endurance, brawling | the same |
| Grab an arm (stepping in) | 45% | agility, strength, a little brawling | the same |
| Chase / flee | 50% | agility, endurance | agility, endurance |
| Sneak up / go unseen | 50% | agility, perception, stealth | perception |
| Persuade | 40% | presence, wits, persuasion | wits, presence, caution |
| Intimidate | 40% | presence, strength, some persuasion, temper | presence, wits, courage |
| Deceive | 45% | wits, presence, some persuasion, less honest is better | perception, wits, caution |

## Not built yet

- Weapons and armour as real items with wear (C5.3). The prototype only checks that
  the household owns the weapon.
- No weapon skills: brawling stands in for all fighting until the stat list (U1) is
  settled.
- The healer doesn't travel or use supplies yet, and wounds don't yet reduce the
  hours people work in the settlement. `contests.work_percent` gives the figure, but
  joining it to daily work waits until the region stages are done.
- Animals (wolves and boar) don't fight yet (C5.4 at R3).
- Illness and accidents (C2.5, C5.7) will reuse the same injury records.

## Files

- `FulcrumEngine/data/contests.json`: all the numbers and the four profiles.
- `FulcrumEngine/runtime/contests.py`: blows, fights, wounds, crises and healing.
- `FulcrumEngine/tests/test_contests.py`: the tests.
- `tools/contest_deadliness.py`: the measurement behind the tables above.

## Adopted (user, 2 December 2026)

The user approved the recommended options on 2 December 2026: Grounded for U2,
and option 1 for each of F1 to F4. The section below records how they were built.

### Provisional choice built overnight (2 December 2026)

At the coordinator's request, Grounded is set as the provisional choice:
`provisional_profile` in `data/contests.json`. It is used only when a cast selects
free text (`freetext-1`) without naming a contests profile; every other cast is
unchanged. **The user has not chosen yet.** Switching is that one line.
