# ULCC exit control designs

Which control-market designs were compared for the ULCC exit study, what the
evidence showed and what it cannot identify.

Provenance: review of 20 October 2026 on the Phase 6 default panel and matching
exports, 2021Q1 to 2025Q4, run with the
[pre-restructure code](https://github.com/ecillie/airline-route-exit-pricing/blob/pre-restructure/ULCC_CONTROL_DESIGN_REVIEW.md).

- It used the retained Phase 6 default outputs, not the older 87-versus-76-event
  snapshots.
- All 87 first-treated events are eligible (61 Frontier, 16 Spirit, 10
  Allegiant).
- DB1B fares end in 2025Q2; operating outcomes continue through 2025Q4.
- [Follow-up evaluation](ulcc-followup.md) covers the later designs.
  [Reproduction](ulcc-reproduction.md) covers how to run them.

## Recommendation

**Retain the globally balanced one-control result as the historical benchmark,
not as an unqualified causal estimate.**

Why it is the benchmark:

- It retains 87 events, avoids control reuse and has the strongest observed
  pretreatment balance.
- The 1.5 distance caliper drops two exits for little balance gain.
- Reuse capped at two modestly reduces distance but worsens balance.
- Neither clearly improves the primary.
- Equal-weight three- and five-control matches have serious scale and fare-path
  imbalance.

Why it is not a causal estimate:

- It keeps only controls that stay active after the exit, which is a post-exit
  selection condition.
- Prospective selection removes that filter. Its pretrend and balance
  diagnostics do not support replacing the primary. It is now the matching
  default (`--prospective-controls`).
- A stronger causal specification still needs pre-exit selection together with a
  principled way to handle controls that later lose ULCC service.

## Screening criteria

Post-exit estimates were compared only after these:

- Retention, with a target of at least 85 of 87 events.
- Four-quarter pre-fare availability.
- Market-scale and fare-path balance: absolute SMD at most 0.10 as a screening
  benchmark, 0.05 preferred.
- Match distance and control reuse.
- Whether eligibility uses information observed after the exit.

Joint leads are a diagnostic, not a matching objective or proof of parallel
trends.

## Balance and lead tests

The historical designs use the same 87 treated events, except the caliper
design.

| Design | Events / pairs | Unique controls; max reuse | Mean distance | Max abs SMD | Passenger SMD | Last fare-change SMD | Fare lead p |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Primary, balanced 1:1 | 87 / 87 | 87; 1 | 0.794 | 0.052 | -0.051 | 0.052 | 0.9007 |
| Independent nearest 1:1 | 87 / 87 | 74; 3 | 0.660 | 0.508 | -0.491 | 0.239 | 0.0065 |
| Balanced 1:1, reuse cap 2, tolerance 0.10 | 87 / 87 | 69; 2 | 0.732 | 0.105 | -0.104 | 0.105 | 0.4957 |
| Balanced 1:1, distance caliper 1.5 | 85 / 85 | 85; 1 | 0.738 | 0.052 | -0.048 | 0.052 | 0.9080 |
| Independent nearest 3, equal weight | 87 / 261 | 161; 6 | 0.741 | 0.559 | -0.545 | 0.291 | 0.0009 |
| Independent nearest 5, equal weight | 87 / 435 | 200; 8 | 0.791 | 0.578 | -0.566 | 0.312 | 0.0005 |
| Pre-exit-only nearest 1:1 | 87 / 87 | 75; 5 | 0.524* | 0.287 | -0.173 | 0.225 | 0.0010 |
| Pre-exit-only nearest 3, equal weight | 87 / 261 | 186; 7 | 0.593* | 0.302 | -0.302 | 0.236 | 0.0002 |

- Distances marked * use a different, larger prospective risk set and its own
  standardization. Compare distances only within the historical risk set.
- SMD uses each design's selected controls and event weights.
- The joint fare test tests the three leads at -4, -3 and -2 against zero, with
  -1 as reference.

## Post-exit effects

| Design | Fare | Passengers | Departures |
| --- | ---: | ---: | ---: |
| Primary | +0.133 | -0.507 | -0.236 |
| Independent 1 | +0.129 | -0.478 | -0.190 |
| Reuse cap 2 | +0.127 | -0.513 | -0.233 |
| Caliper 1.5 | +0.128 | -0.518 | -0.238 |
| Independent 3 | +0.129 | -0.463 | -0.185 |
| Independent 5 | +0.129 | -0.456 | -0.183 |
| Pre-exit-only 1 | +0.095 | -0.341 | -0.145 |
| Pre-exit-only 3 | +0.103 | -0.373 | -0.147 |

- Effects are average coefficients from the event quarter through +4, in log
  fare, log1p T-100 passengers and log1p departures.
- Primary fare estimate: about +14.3% (95% log-point interval 0.102 to 0.165).
- Pre-exit-only one-control fare estimate: about +10.0% (interval 0.063 to
  0.128).
- A positive fare association survives the comparisons. Its size and the
  operating effects depend on control construction.

## Evidence

Scale and composition:

- The eligible continuing-control pool is much larger than the treated markets:
  mean log pre-passengers 11.806 versus 11.014.
- Independent matching selects larger routes despite shorter individual
  distances. Mean log pre-passengers is 11.552 with three controls (SMD -0.545)
  and 11.569 with five (SMD -0.566).
- The primary selects 11.066 (SMD -0.051).
- This is a selection/composition issue, not a change in treated events.

Fare path:

- Mean log-fare change from quarter -2 to -1: treated markets 0.105, primary
  controls 0.099, three-control 0.069, five-control 0.067. SMDs are 0.052
  (primary), 0.291 (three) and 0.312 (five).
- Average fare differences relative to quarter -1, at quarters -4, -3, -2:

| Controls | -4 | -3 | -2 |
| --- | ---: | ---: | ---: |
| Primary | -0.011 | -0.006 | -0.007 |
| Three | -0.038 | -0.032 | -0.036 |
| Five | -0.041 | -0.036 | -0.039 |

- Added controls get equal weights although mean distance for ranks two through
  five rises from 0.751 to 0.885 (rank one: 0.660).
- Independent one-control matching already fails the joint fare test (p=0.0065),
  so equal weighting alone is not the cause.

The shift is broad, not due to a single event:

- 63 of 87 three-control event-level mean lead gaps are negative.
- The mean remains -0.024 log point after excluding the five largest absolute
  gaps.
- Frontier, Spirit and Allegiant each have negative mean gaps.
- Some events are influential (for example ORD-SJU Frontier 2022Q3), but
  removing a few does not remove the pattern.

Missing fares:

- All selected treated and control markets have four observed pre-exit fares.
- The 28 missing fare cells in the 87-event nine-quarter study occur only at
  event times +3 and +4, because of DB1B coverage.
- The fare regression uses 755 rather than 783 matched cells in every
  full-retention historical design.

## Identification limits

Historical rule:

- Each control ULCC and another carrier must remain active for five quarters
  after treatment, with a complete nine-quarter market panel.
- That is a post-exit selection condition.

Prospective mode:

- Selects on same-carrier four-quarter pre-exit activity, minimum departures, no
  **prior** recorded market treatment, complete pre-fares and pre-exit distance
  features. Later service is not an eligibility filter.
- Its one-control match selects 30 of 87 controls whose matched ULCC is inactive
  in at least one follow-up quarter, including nine inactive at event quarter
  zero.
- Every selected market still has a nine-quarter panel because other carriers
  serve it. Missing market rows therefore do not expose this competing exit, and
  the estimate can be contaminated by control treatment.
- Its lead failures show that removing the future filter alone does not
  establish exchangeability.

What neither design can show:

- The two designs answer different conditional questions.
- The statistical evidence is the measured imbalance, lead tests and estimate
  variation above.
- Causal interpretation also assumes no unmeasured differences in market demand,
  capacity changes, airport substitution or simultaneous carrier decisions, and
  a well-defined untreated comparison trajectory.
- A high pretrend p-value cannot verify those assumptions.
- The historical filter and prospective control exits are distinct threats.
  Neither is resolved by picking the specification with the largest p-value.

## Replay check

A default-match replay at the time of the review produced primary pair and
covariate-balance files identical to the Phase 6 archive byte for byte. That
comparison has not been repeated for the current Parquet outputs.
