# Ordinary needs, steward relief and the quay deadline

Adopted by the user on 24 November 2026 for gate A4-G04 (with bounded A4-G05
obligation and A4-G06 institution behaviour). These are authored, uncalibrated
fictional rules. They are not historical measurements or a universal needs model.
Existing Core, the nine K owners, the six Directors, actor-scoped information,
conserved stock and atomic rejection are unchanged.

Both rules are **opt-in reviewed setup choices**. Saves and fixtures created
without them behave exactly as before, and their review digests are unchanged.

## R00 profile `rise-needs-1`

Selected at Rise setup with `needs_profile: "rise-needs-1"`. The review shows
the rule text before the campaign is created.

### Hunger

- At each existing 6-hour provision boundary, the portions a household delivers
  go to its local members in membership order (founder first).
- A member who receives no portion becomes **hungry**. A member who receives a
  portion stops being hungry.
- A hungry person cannot start or resume settlement work. An active project
  whose worker is hungry is held at that boundary; completed work is kept.
- **Feed your household** (`feed_household`): at the household's stores, each
  hungry co-located member eats one free grain portion (never the protected
  seed), in membership order, while free grain lasts. At least one person must
  be fed. This rule assigns eating no elapsed time.
- No injury, illness or death is inferred.

### Fatigue

- Each person accumulates seconds of settlement work since their last rest,
  across projects.
- At **4 hours (14,400 seconds)** they are **tired**: their active project is
  held at that boundary and they cannot start or resume work.
- **Rest** (`rest`): the founder and any idle household members at the same
  place rest together. It takes **2 hours** where the household has a completed
  shelter at that place, otherwise **4 hours**. Time passes through the normal
  scheduler, so provision can occur during rest. Rest resets the count and
  clears fatigue for those who rested. Resting when not tired is allowed.

### Steward relief and its obligation

- Steward Elin holds a finite commons store of **8 grain portions**, a real
  conserved stock account (`steward-store`), not new stock.
- **Ask Elin for relief** (`request_relief`): at the commons with Elin. Elin
  decides by this authored rule:
  - She declines unless the household's most recent provision assessment
    recorded a shortfall.
  - She declines while any earlier relief obligation of that household is open.
  - She declines when her store is empty.
  - Otherwise she lends **2 portions per household member**, limited by her
    store. The founder carries them to the household stores.
- Each relief creates an obligation of **1 hour of footpath upkeep per 2
  portions** (rounded up), owed to the steward.
- **Work on the footpath** (`path_upkeep`): at the clearing, while relief is
  owed, the founder starts upkeep work of up to one hour. It needs no materials
  or tools. It is ordinary work, so hunger and fatigue apply. Completed upkeep
  reduces what is owed; the obligation is discharged when nothing remains.
- An open obligation changes later choices: Elin refuses further relief until
  it is discharged.

## R00 profile `rise-needs-2` (adopted 28 November 2026)

Everything in `rise-needs-1`, plus the two rules below. `rise-needs-1` stays
available unchanged, so games created with it keep their original rules.

### Steward inspection (A4-G06)

- Every **24 hours** of settlement time, Steward Elin checks her own relief
  records. She acts only on what she holds: her obligations and her grant.
- If a household's footpath upkeep has been owed for **more than 48 hours**,
  she suspends the grant's **temporary-dwelling** right. The camp right stays.
  Shelter work at the clearing cannot start or resume, and active shelter work
  holds. The founder receives her notice.
- The right returns as soon as the owed upkeep is discharged, and the founder
  is told. A suspension never touches goods, labour or the seasonal-path duty.

### Ford crossing (A4-G07)

- **Carry timber across the ford** (`ford_timber`): from the clearing, while
  relief is owed and the household has a free timber bundle. It takes **30
  minutes** and ends at the commons. Elin accepts one delivered bundle in place
  of **1 hour** of footpath upkeep.
- The outcome depends only on the founder's condition when they set out:
  - **Fed and rested:** the bundle reaches Elin's store (conserved, not
    created) and 1 hour of upkeep is credited.
  - **Hungry or tired:** the bundle is swept away (a recorded, lasting loss),
    nothing is credited, and the founder arrives **soaked**: no work can start
    for **1 hour** of elapsed time.
- Withdrawing means cancelling at review: nothing is spent or lost.
- No dice, injury or death.

## R00 profile `rise-needs-3` (adopted 1 December 2026)

Everything in `rise-needs-2`, plus the rules below. Earlier profiles stay
available unchanged. The user chose the three rules; the numbers marked *set
for the build* were chosen when implementing them and are shown on the setup
review.

### Foraging (breaks the hunger and debt deadlock; A4-G04)

- **Forage at the clearing** (`forage`): with the household stores at the
  clearing, 1 hour of work finds **1 portion** from a finite wild store of
  **6 portions** (`wild-store`, a conserved account, not new grain).
- Foraging is allowed while **hungry**; it is not allowed while tired or soaked.
  It counts as work toward fatigue.
- When the wild store is empty, the woods are foraged out.

### Oren's own day (A4-G06)

- Oren starts with **24 grain portions** (*set for the build*: with fewer he runs
  short as early as the founder and could never spare any).
- He eats from his own stock under the shared provision and hunger rule.
- He works on his repair **4 hours a day**, starting **8 hours into each day**
  (*set for the build*), and rests overnight. His repair takes **12 hours**, so he
  finishes it on the third day if he stays fed. Hunger holds his work like
  anyone's.
- **His offer:** at the start of his working day, if your household's most
  recent provision recorded a shortfall, he has no live deal with you, and after
  giving 2 portions he would still have more than a day of food, he offers
  **2 portions for 2 hours of work on his repair**. You hear the offer when you
  are at the commons with him.
  - **Accept Oren's offer** (`accept_deal`): the grain moves from his stores to
    yours. The work is **due within 24 hours** (*set for the build*).
  - **Decline Oren's offer** (`decline_deal`): nothing changes hands; he may
    offer again later.
  - **Work on Oren's repair** (`oren_work`): at the commons, up to 1 hour at a
    time. It credits the deal and advances his repair. Hunger and fatigue apply.

### Oren remembers (A4-G07)

- If the owed work is not done when it falls due, the deal **lapses**. Oren
  keeps the debt on record, makes **no further offers**, and **declines to move
  to your camp** until the work is done.
- Working it off afterwards settles the deal, and he stops holding it against you.
- Nothing else is inferred: no theft, violence, gossip or price.

## Quay opening `quay-deadline-v1`

A fourth 1415 quay variant, *A dispatch against the hour*. The three existing
variants are unchanged.

- The clerk accepts the dispatch only if the hand-over **completes within 180
  authored seconds** of the opening. The review and map state this deadline.
- A hand-over that would complete later fails. It still takes its 10 seconds,
  and the courier keeps the dispatch.
- The closure persists: every later delivery attempt also fails.
- The fastest route (passage, desk, hand-over) takes 100 seconds. Looks, a
  failed gate attempt and backtracking can exhaust the time.
- No payment, punishment, office or historical consequence is inferred.

## Not covered

- Crops, general trade, illness, injury or death; rest or needs for the
  steward or Mira beyond the shared provision and hunger rule; any Oren
  behaviour beyond `rise-needs-3`.
- Needs at quay timescales beyond the single deadline.
- Native Windows, live-provider and Alpha qualification remain open.
