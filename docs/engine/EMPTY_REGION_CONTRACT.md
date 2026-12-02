# Empty-region contract (`empty-region-1`, proposed 2 December 2026)

Written for the regions-first R1 hand-off (Codex and Conductor, 2 December 2026). This
document defines how other components make, read, save and restore an empty region (stage
R1). Code: `FulcrumEngine/runtime/region_contract.py`. Data: `FulcrumEngine/data/region_contract.json`.
Tests: `FulcrumEngine/tests/test_region_contract.py`.

The contract wraps `region.generate` (profile `region-1`) and **changes no simulation
result**. Status: proposed. It joins a release only through Conductor, with the user's
approval. The exact Engine commit is the one that adds this file on branch
`claude/project-thread-1hz7z3`, reported in the thread.

## Research it stands beside

The research is `KingSav3ge/WorldWard-Catalog` at `eb2a5f32455eab3b14160a1333f4cfe69546f431`,
`catalog/research/regions_first_v1`. The data file pins the Git blob of each packet file, for
example `data/research_rows.json` = `9643d42ba6e489ec4ad76caed62384f05a295cdd`. The packet
says of itself that it is not an Engine loader format (`runtime_adoption: false`). Nothing
loads it at run time. The contract only cites its row ids.

## Making a region

```
initialize({'contract': 'empty-region-1', 'seed': 'text', 'size': 'dale|hundred|march|shire|duchy',
            'kind': 'vale|upland|forest|mixed' (optional), 'profile': 'region-1' (optional)})
```

The answer is either `{'status': 'initialized', 'region', 'digest'}` or
`{'status': 'rejected', 'code', 'reason'}`. A rejected request makes nothing.

| Rejection code | When |
| --- | --- |
| `unknown_contract` | the request names a contract version this engine does not serve |
| `unknown_field` | the request has a field the contract does not define |
| `bad_seed` | the seed is missing, not text, empty, or longer than 200 characters |
| `unknown_size` | the size is not one of `region.json` 'sizes' |
| `unknown_kind` | the kind is not vale, upland, forest or mixed |
| `unknown_profile` | the profile is not one of `region.json` 'profiles' |
| `corrupt_state` | a saved region fails the checks on restore |

**Retry and replay.** `initialize` is a pure function of the request. The same request
always gives the same state and the same digest (sha256 of the canonical JSON), so a retry
cannot duplicate anything. **Restore:** `restore(saved, expected_digest=None)` checks the
schema, that the land is one exact partition, that every stock is a whole non-negative
number, and the digest when one is given. A restored region advanced by N days gives exactly
the digest of the original advanced by the same N days (tested).

## Initial state and units

- At day 0 there are no settlements, people, crops, buildings or grants.
- Cover `arable` means open, well-drained ground fit for the plough. It is not a sown field.
- Before day 0 the land runs 30 settling years on its own draws. History and records are
  cleared at day 0.
- Units are whole base units:

| Quantity | Unit |
| --- | --- |
| Area | m² |
| Mass | g |
| Animals | heads (capacities in thousandths of a head) |
| Temperature | tenths of a °C |
| Rain and soil water | tenths of a mm |
| Rates | permille |
| Time | days, in a 365-day year |
| Growth index | percent of an ordinary year |

## What each value is based on

`describe(region)` returns the contract view. Every value carries one of five bases:

| Basis | Meaning |
| --- | --- |
| `state` | the simulated region's value now, produced by the engine's rules from the seed |
| `model_provisional` | a rule number Claude set so the model can run, listed for the user's review. **Not research evidence, and it does not fill the research gap it stands in for** |
| `research_window` | a seasonal window or comparator from the packet, used as a shape only |
| `unknown` | no value. Shown as `null`, never as zero |
| `absent` | modelled, and none found here: a true zero |

## The distinctions the hand-off asked for

- **Absent and unknown.** A deposit kind the model placed nowhere has occurrence 0 with basis
  `absent`. Every deposit's accessible stock is `null` with basis `unknown`.
- **Mineral occurrence and extractable stock.** `occurrence_g` is the mass the model's geology
  placed in the ground. It is not a reserve: grade, depth, exposure and recoverability are
  not modelled (research gap R1-064).
- **Authored wildlife limits and inferred numbers.** `capacity_milli` is an authored limit per
  kind of land, which is Claude's number (gap R1-061). `count` is state: the outcome of the
  model's births, deaths, predation and hunger. Survival rates are also Claude's (gap R1-062).
  The model places every species in every region; dated local presence is not modelled.
- **Seasonal eligibility and actual growth.** Wild food is eligible in the months where
  `month_share_permille` is above zero. What is actually offered is the yearly yield by
  cover, times the month's share, times this year's growth index. Eligibility alone offers
  nothing (tested: none in January, some by September). Daily weather comes from the model's
  monthly means and year kinds. It is not a historical series (gap R1-059).
- **Land-cover area accounting.** The seven covers of each cell add up exactly to the cell's
  area, and the cells add up to the region's area. No hectare is counted twice. River surface
  counts as `water`. Plant communities, soil, elevation and channel width are attributes,
  not area. The mix comes from the model's terrain rules and per-kind weights. No local
  proportions come from research (gap R1-065), and modern LCM classes are not used as shares.
- **One wood source.** Standing timber and loose deadwood are separate pools, not the same
  biomass counted twice.

## Research gaps stay gaps

| Gap | What the engine does instead |
| --- | --- |
| R1-059 daily rainfall and spells | its own monthly means and year kinds (`model_provisional`) |
| R1-060 unmanaged woodland growth | its own rate (`model_provisional`) |
| R1-061 wildlife carrying capacity | authored limits (`model_provisional`) |
| R1-062 wildlife survival | authored rates (`model_provisional`) |
| R1-063 wild food after wildlife | a share of the yield only; wildlife use not deducted (`unknown`) |
| R1-064 mineral accessible stock | not modelled (`unknown`) |
| R1-065 local land-cover mix | terrain rules (`model_provisional`) |
| R1-066 Roman Italian profile | not used |

None of the engine's provisional numbers is presented as evidence. The contract says
plainly which value stands beside which gap.

## For Emergent

Initialize on the same Engine commit and compare digests. Show each value with its basis,
show `null` as unknown and not as zero, show seasonal values from `seasons`, and on a
reload or retry call `restore` with the saved digest. A repeated `initialize` with the same
request returns the same region; nothing is added twice.
