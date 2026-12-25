# ULCC follow-up comparison

A second control design for the ULCC exit study: eligibility set before each
exit, weighted controls, and censoring when a control loses ULCC service. Below
are its protocol, results, recommendation and limits.

Related: [control designs](ulcc-control-designs.md),
[thesis checks](ulcc-thesis-checks.md),
[reproduction](ulcc-reproduction.md).

## Protocol

Set before new post-exit estimates. Shortened from the
[original wording](https://github.com/ecillie/airline-route-exit-pricing/blob/pre-restructure/ULCC_CONTROL_DESIGN_REVIEW.md#follow-up-evaluation-protocol-set-before-new-post-exit-estimates).

Selection and censoring:

- Select and weight controls using only information through quarter -1.
- An eligible market has the same ULCC active in all four prior quarters, at
  least 12 ULCC departures, a market observation and fare in each of those
  quarters, and no prior recorded qualifying market exit.
- Observe a control's later ULCC inactivity only after selection. Censor it from
  its first inactive quarter, with no later re-entry.
- Compare a pretreatment-weighted control pool with the historical primary and
  the existing prospective nearest-one and nearest-three designs.

Screens:

- Retain all 87 treated exits at selection.
- Reach an absolute standardized difference of at most 0.10 for log passengers,
  log departures, pre-log-fare level and each of the three adjacent-quarter fare
  changes. Report every other matching feature too.
- Report effective control count and reuse.
- After censoring, retain at least 80% of source-available treated event-time
  cells at each post-exit quarter.
- Judge fare availability against the DB1B coverage ceiling, not 87 at +3/+4.
- These are design screens, not guarantees of causal validity.

Sensitivity and reporting:

- Assess sensitivity with two fixed pretreatment weight-penalty settings.
- Main censoring rule: renormalize the surviving pretreatment weights after a
  control loses ULCC service.
- Secondary complete-set rule: drop a stack-quarter if any positively weighted
  control has lost service.
- Censoring sensitivity: the main rule begins at the first inactive ULCC
  quarter, a second at the first of two consecutive inactive quarters.
- Both of those rules are absorbing once triggered.
- Both report retained events, active controls and complete cells by event time.
- Inspect lead tests and post-exit estimates only after these design
  diagnostics. Neither is an optimization target.

Calibration variant, added after the first balance check:

- The first two fixed per-event weight settings missed the 0.10 screen on the
  last fare change (both about 0.174 SMD).
- One sequential calibration variant was then added, before the treatment
  estimates of those two settings were viewed, so also before its own. It
  processes exits in cohort order, penalizes the cumulative mismatch in the six
  screened pretreatment features from prior and current events by a factor of
  20, and otherwise keeps the 0.10 distance and 0.05 concentration penalties and
  the five-control cap.
- Earlier-event selections cannot use later-event data.
- It is an adaptive pretreatment balance rule prompted by the first balance
  diagnostic, not a lead-test or treatment-effect search.

Weights:

- For each event, the candidate pool is the 25 smallest pretreatment match
  distances.
- Weights are nonnegative and sum to one. The final pool keeps the five largest
  fitted weights and refits them under the same constraints.
- The loss weights each of the six screened scale/fare-path features five times
  as much as each remaining matching feature, plus a squared-distance penalty of
  0.10 (main) or 0.50 (sensitivity) and a fixed 0.05 sum-of-squared-weights
  penalty.
- Features use the risk set's pre-exit standard deviations.
- These values were fixed before the new treatment estimates were examined.

## Recommendation

- Use the sequentially calibrated, prospectively eligible, exit-censored
  comparison as a named sensitivity.
- Keep the archived one-to-one primary as a historical benchmark, not an
  unqualified causal primary.
- The new comparison meets the prespecified screens for all 87 exits, scale and
  four-quarter fare balance, and at least 80% of source-available cells at every
  post-exit time.
- It avoids selecting controls on future service and removes a control once its
  matched ULCC becomes inactive.
- Its limits (below) do not justify replacing the primary causal specification.

## Estimand

- An event-quarter average of the treated market's log outcome minus a convex
  combination of markets that were eligible before that exit and still have the
  matched ULCC at that event quarter.
- Weights are chosen before each treated exit, then renormalized over surviving
  controls.
- The post-period coefficient pools these differences over available event
  quarters +0 through +4 with the study's stacked fixed-effects estimator.
- It describes a changing survivor-control comparison.

## Results

| Design | Events | Controls: assignments / unique; max reuse | Mean distance | Max screened SMD | Max all-feature SMD | Joint lead p: fare / pax / dep | Post log effect: fare / pax / dep |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Historical primary 1:1 | 87 | 87 / 87; 1 | 0.794 | 0.052 | 0.052 | .901 / .097 / .096 | +.133 / -.507 / -.236 |
| Prospective nearest 1 | 87 | 87 / 75; 5 | 0.524 | 0.287 | 0.287 | .001 / .012 / .039 | +.095 / -.341 / -.145 |
| Prospective nearest 3 | 87 | 261 / 186; 7 | 0.593 | 0.302 | 0.302 | <.001 / .013 / .008 | +.103 / -.373 / -.147 |
| Prospective fixed convex weights | 87 | 388 / 240; 7 | 0.714 | 0.174 | 0.174 | .005 / .136 / .041 | +.138 / -.494 / -.232 |
| **Prospective sequential calibration, exit censored** | **87** | **280 / 195; 5** | **0.713** | **0.009** | **0.170** | **.997 / .742 / .378** | **+.146 / -.585 / -.310** |
| Sequential, distance penalty 0.50 | 87 | 279 / 194; 5 | 0.713 | 0.009 | 0.170 | .997 / .742 / .378 | +.146 / -.585 / -.310 |
| Sequential, censor after 2 inactive quarters | 87 | 280 / 195; 5 | 0.713 | 0.009 | 0.170 | .997 / .742 / .378 | +.134 / -.517 / -.291 |
| Sequential, complete-set censoring | 87 | 280 / 195; 5 | 0.713 | 0.009 | 0.170 | .997 / .742 / .378 | +.136 / -.412 / -.180 |

- SMD is the absolute standardized mean difference. The screened maximum covers
  log passengers, log departures, pre-fare level and three adjacent pre-fare
  changes.
- Of the other features in the archived covariate balance table, route distance
  has the largest remaining difference (0.170), then departure trend (0.114).
- Selected sequential controls have mean effective count 2.34 (range
  1.00–4.63).
- They overlap the historical primary in 26 of 87 event-control assignments and
  the prospective nearest-one in 30 of 87.
- Their 195 distinct markets include 60 of the historical primary's 87 and 45 of
  the prospective nearest-one's 75.

## Event-time counts

All event-time counts for the new main design:

- Every design above retains 87 treated events at selection.
- Historical primary post-event complete cells: 87 per quarter for operating
  outcomes, and 87/87/87/76/70 for fares at +0 through +4.
- Over -4 through +4 the main design uses 765 complete operating cells and 741
  complete fare cells, against 783 and 755 for the historical primary.
- Control counts are positive-weight assignments / distinct markets. Usable
  counts are restricted to complete outcome cells. The event-time counts table
  also reports surviving counts before that restriction.
- Passenger and departure usable-control counts coincide in this panel.

| Event time | Selected treated events | Fare source / complete cells | Fare usable controls | Passenger cells | Departure cells | Operating usable controls |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| -4 | 87 | 87 / 87 | 280 / 195 | 87 | 87 | 280 / 195 |
| -3 | 87 | 87 / 87 | 280 / 195 | 87 | 87 | 280 / 195 |
| -2 | 87 | 87 / 87 | 280 / 195 | 87 | 87 | 280 / 195 |
| -1 | 87 | 87 / 87 | 280 / 195 | 87 | 87 | 280 / 195 |
| 0 | 87 | 87 / 85 | 244 / 170 | 85 | 85 | 244 / 170 |
| +1 | 87 | 87 / 85 | 226 / 157 | 85 | 85 | 226 / 157 |
| +2 | 87 | 87 / 84 | 214 / 152 | 84 | 84 | 214 / 152 |
| +3 | 87 | 76 / 73 | 189 / 135 | 82 | 82 | 206 / 145 |
| +4 | 87 | 70 / 66 | 170 / 126 | 81 | 81 | 199 / 141 |

## Censoring and sensitivity

- At selection, 280 positive-weight assignments represent 195 distinct markets.
- 81 of those assignments become inactive at least once from +0 to +4,
  affecting 50 treated events and 63 distinct control markets.
- First censoring occurs for 36/18/12/8/7 assignments at +0/+1/+2/+3/+4.
  Censoring is absorbing, including if service resumes.
- At +4, the 66 fare cells are 94% of the 70 where the treated fare exists, and
  the 81 operating cells are 93% of 87.
- The complete-set rule has only 27 fare cells at +4 and fails the prespecified
  retention screen.
- Allowing one inactive quarter before censoring raises +4 fare cells to 69 and
  shifts the fare effect from .146 to .134.
- Changing the distance penalty from 0.10 to 0.50 leaves balance, retention and
  effects nearly unchanged.
- Dropping event quarter zero yields +.157 fare, -.583 passengers and -.327
  departures for the main design.

## Limits

- Possible informative control exits and missing-fare follow-up are not solved.
- A stricter censoring rule loses most later cells, and operating estimates are
  sensitive to that rule.
- Reading the estimate as the average treatment effect on the treated requires
  control survival and observed follow-up to be conditionally unrelated to
  untreated potential outcomes. That assumption is untested.
- That surviving control markets approximate the treated markets' counterfactual
  fare and operations paths is a separate assumption.
- The .997 fare lead p-value is not independent validation: the algorithm
  balances all four pre-fare observations, and the lead test uses them. It was
  not used to set the algorithm or choose among its variants.
- The statistical evidence is improved observed pre-balance, measured attrition
  and changes in estimates across censoring rules.
- The one-inactive-quarter allowance leaves a control untreated for a quarter in
  which its ULCC is absent. Treat it as a contamination stress test, not a
  recommended rule.
- Distances in historical and prospective risk sets are standardized
  differently and are not directly comparable.
- The sequential maximum selected distance is 2.293, so aggregate balance can
  include imperfect individual matches.

## Provenance

Historical record, 20 October 2026: run on the retained 2021Q1–2025Q4 Phase 6
default panel and matching exports (not in this repository), not the older
87-versus-76-event snapshots; all 87 first-treated events eligible (61 Frontier,
16 Spirit, 10 Allegiant); DB1B fares end 2025Q2, operating outcomes 2025Q4.
