# ULCC follow-up comparison

Follow-up design: protocol, results, limits. See
[control designs](ulcc-control-designs.md),
[thesis checks](ulcc-thesis-checks.md), [reproduction](ulcc-reproduction.md).

## Protocol

Set before new post-exit estimates ([original wording](https://github.com/ecillie/airline-route-exit-pricing/blob/pre-restructure/ULCC_CONTROL_DESIGN_REVIEW.md#follow-up-evaluation-protocol-set-before-new-post-exit-estimates)).

- Select and weight controls on information through quarter -1 only.
- Eligible: same ULCC active all four prior quarters; 12+ ULCC departures, market
  observation and fare in each; no prior qualifying market exit recorded.
- Later ULCC inactivity: seen only after selection; censor from first inactive
  quarter, no re-entry.
- Compare a pretreatment-weighted pool with historical primary, prospective
  nearest-one and nearest-three.
- Screens: all 87 exits retained at selection; absolute SMD at most 0.10 for log
  passengers, log departures, pre-log-fare level, three adjacent-quarter fare
  changes (report other features); report effective control count and reuse.
- Retain 80%+ of source-available treated event-time cells each post quarter
  after censoring; fares judged against DB1B coverage ceiling, not 87 at +3/+4.
- Screens are design checks, not causal guarantees.
- Sensitivity: two fixed pretreatment weight-penalty settings.
- Main censoring renormalizes surviving pretreatment weights; secondary
  complete-set drops a stack-quarter if any positively weighted control lost
  service.
- Censor from first inactive quarter (main) or first of two consecutive; both
  absorbing.
- Both report retained events, active controls, complete cells by event time.
- Inspect leads and post estimates only after these diagnostics; neither is an
  optimization target.

Added after the first balance check:

- First two weight settings missed 0.10 on the last fare change (both about
  0.174 SMD).
- Before viewing their treatment estimates, added one sequential calibration
  variant: cohort order; cumulative mismatch in six screened features, prior and
  current events, penalized by factor 20; else 0.10 distance, 0.05
  concentration, five-control cap.
- Earlier selections cannot use later-event data.
- Adaptive pretreatment balance rule prompted by that diagnostic, not a lead-test
  or treatment-effect search.

Weights:

- Pool per event: 25 smallest pretreatment match distances.
- Nonnegative, sum to one; keep five largest and refit likewise.
- Loss: six screened scale/fare-path features weighted 5x each remaining feature;
  squared-distance penalty 0.10 (main) or 0.50 (sensitivity); weight
  concentration (sum of squares) penalty 0.05.
- Features use the risk set's pre-exit standard deviations.
- All values fixed before examining new treatment estimates.

## Recommendation

Use sequential calibration, exit censored, as a named sensitivity: meets all
screens, ignores future service. Keep the archived one-to-one
primary as historical benchmark, not unqualified causal primary; the limits
below do not justify replacing the primary specification.

Estimand: event-quarter average of treated log outcome minus a convex
combination of markets eligible before that exit that still have the matched
ULCC, weights chosen before each treated exit, then renormalized over surviving
controls. The stacked fixed-effects post coefficient pools +0 to +4: a changing
survivor-control comparison.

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

- SMD: absolute standardized mean difference. "Screened" means the six
  features above; the largest other differences are route distance, then departure
  trend (0.114).
- Sequential controls: mean effective count 2.34 (range 1.00–4.63); overlap with
  historical primary 26 of 87 assignments, with nearest-one 30 of 87; distinct
  markets include 60 of the primary's 87 and 45 of nearest-one's 75.

## Event-time counts

Main design. Controls: assignments / distinct markets; usable means complete
outcome cells. Passenger and departure usable controls coincide.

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

- Historical primary complete cells: 87 per post quarter for operating,
  87/87/87/76/70 for fares.
- Complete cells over -4 to +4: 765 operating and 741 fare, against 783 and 755
  for the historical primary.

## Censoring

- 81 assignments become inactive at least once from +0 to +4 (50 treated events,
  63 control markets); first censoring 36/18/12/8/7; absorbing even if service
  resumes.
- At +4, fare cells are 94% of those with a treated fare; operating 93% of 87.
- Dropping quarter zero (main): +.157 fare, -.583 passengers, -.327 departures.

## Limits

- Informative control exits and missing-fare follow-up remain possible.
- Stricter censoring loses most later cells: the complete-set rule has only 27
  fare cells at +4 and fails the retention screen; operating estimates are
  sensitive to the censoring rule.
- The two-quarter rule (69 fare cells at +4) leaves a control untreated for
  a quarter its ULCC is absent: a contamination stress test, not a recommended
  rule.
- A treatment effect on the treated needs control survival and observed
  follow-up unrelated, conditionally, to untreated potential outcomes: untested.
- That survivors approximate treated counterfactual fare and operations
  paths is a separate assumption.
- The .997 fare lead p-value is not independent validation: the algorithm
  balances the pre-fares the test uses. It did not set the algorithm
  or choose among variants.
- Evidence is improved observed pre-balance, measured attrition and estimate
  changes across censoring rules.
- Historical and prospective distances are standardized differently, not
  comparable.
- Maximum sequential distance is 2.293: aggregate balance can hide imperfect
  matches.

## Provenance

Review of 20 October 2026: 2021Q1 to 2025Q4, fares to 2025Q2, operating
outcomes to 2025Q4, 87 events (61 Frontier, 16 Spirit, 10 Allegiant), run with
the code before the restructure.
