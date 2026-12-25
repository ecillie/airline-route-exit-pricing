# ULCC thesis checks

The thesis checks applied to the selected ULCC exit sample: protocol, results,
and what could not be reproduced. Coefficients are log points.

The reference is [the thesis](../papers/Evan_Cille_Thesis_Final.pdf),
especially methodology pp. 19–22, Tables 5.1–5.3, and the robustness discussion
pp. 25–29. Its Albany–Syracuse case uses route–carrier–quarter observations
around Frontier's 2022Q4 Albany exit.

Historical record, 20 October 2026. The results use the retained 2021Q1–2025Q4
Phase 6 default panel and matching exports, not the older 87-versus-76-event
snapshots. All 87 first-treated events are eligible (61 Frontier, 16 Spirit,
10 Allegiant). DB1B fares end in 2025Q2, while operating outcomes continue
through 2025Q4.

## Protocol (set before the new estimates)

The protocol was specified before the new estimates, and the four checks were
defined before viewing them. This is a shortened form of the
[original wording](https://github.com/ecillie/airline-route-exit-pricing/blob/pre-restructure/ULCC_CONTROL_DESIGN_REVIEW.md#thesis-adaptation-protocol-specified-before-new-estimates).

### Sample

- Fix the 87 selected exit events and the 280 positive-weight pretreatment
  control assignments of the sequential main follow-up run.
- Reselect no routes or pretreatment weights.
- A selected control stops contributing at its matched ULCC's first inactive
  quarter. Surviving original weights are renormalized within that event and
  quarter.
- A fare cell is usable only when the treated fare and every surviving control
  fare are observed.

| Thesis element | Adapted definition and identification difference |
| --- | --- |
| Unit | Thesis: route × reporting carrier × quarter. Here: treated market–quarter minus its weighted selected-control markets, separately by exit event. The DB1B outcome is market aggregated, so carrier fare heterogeneity is unavailable. |
| Treatment and post | Thesis: Albany routes after Frontier's 2022Q4 exit. Here: first qualifying Frontier, Spirit, or Allegiant market exit, cohort-specific +0 through +4; -4 through -1 are pre-exit. |
| Outcome | Natural log of the market-quarter mean DB1B fare, matching the thesis's log of a mean fare. It is not the mean log ticket fare. |
| Fixed effects | Build from pooled differences to exit-stack effects, then add calendar-quarter effects. The thesis's carrier effects cannot be formed from market-level fares; time-invariant route distance is absorbed by stack effects. |
| Controls | Differences in log1p T-100 route passengers and route seats are available. They are contemporaneous outcomes of capacity and demand decisions, so columns with them are descriptive robustness checks, not preferred total-effect estimates. GDP growth and jet-fuel prices are absent from the repository inputs (official series under [Macro series](#macro-series)). National quarter values cancel exactly in same-quarter treated-minus-control differences and are collinear with calendar-quarter effects in the long representation. Mark them nonidentified; do not fabricate or silently omit them. |
| Standard errors | Thesis clusters by route. Here: cluster by exit stack, the repeated treated unit. Some controls are reused across stacks, so stack-only clustering may still understate dependence. Route-level clustering is not identical to this stacked dependence structure. |
| Estimand | Weighted mean within-event fare change after exit relative to its own pre-exit period, compared with currently surviving selected controls; stack and calendar adjustments vary by column. A changing survivor comparison, not the thesis's Albany-versus-Syracuse effect or automatically a causal ATT. |

### Check 1: fare paths and event coefficients

- Plot or tabulate event-time mean log fares for treated and surviving weighted
  controls, normalized to -1.
- Estimate individual -4 through +4 event coefficients with -1 as reference and
  95% confidence intervals.
- The pre-fare path was explicitly balanced in matching, so lead tests are
  descriptive.

### Check 2: airport demand

- Compare T-100 passenger trends for airports at either endpoint of each treated
  route, the selected control-route endpoints with survivor weights, and the
  national T-100 total, each indexed to event time -1.
- Also compare passenger totals on other routes sharing either endpoint,
  excluding the anchor route.
- The other-route comparison can detect substitution to other routes at the
  *same airport*. The selected controls are not generally nearby airports, so
  neither comparison faithfully tests Albany-to-Syracuse or other cross-airport
  substitution.

### Check 3: remove the exit quarter

- Fit the same post model with event quarter 0 removed.

### Check 4: regression buildup

- Use a common complete-cell sample: pooled post; plus stack fixed effects; plus
  calendar-quarter fixed effects; plus contemporaneous passenger and seat
  differences.
- Report route-distance and national macro columns as unavailable under these
  fixed effects, not as arbitrary coefficients.
- Fit the same columns after excluding event quarter 0.

### Rules across checks

- No check changes the match.
- Event-time indicators, stack effects and full calendar-quarter effects are
  exactly linearly dependent, because calendar quarter equals cohort plus event
  time.
- So the individual-coefficient event study uses stack effects without full
  calendar-quarter effects. A full set of both is marked nonidentified, not
  reported from a rank-deficient fit.
- The post-only indicator in the buildup remains estimable with calendar-quarter
  effects.

### Macro series

- Official sources:
  [BEA real GDP via FRED](https://fred.stlouisfed.org/data/GDPC1) (quarterly)
  and
  [EIA Gulf Coast jet fuel via FRED](https://fred.stlouisfed.org/data/MJFUELUSGULF)
  (monthly).
- The thesis's transformations and jet-fuel unit are not documented well enough
  to claim an exact input replication.
- The same-quarter difference model gives either national series a zero
  contrast, even if sourced.
- A separate macro-driven time-series coefficient would need a different
  estimand and is outside this selected-route check.

## Status

| Thesis check | Adapted status | Main finding |
| --- | --- | --- |
| Treated/control fare path and individual event times | Complete, with stack fixed effects | All 87 events have four pre-fare cells. The weighted mean pre paths nearly coincide by construction. Post coefficients are positive from +0 through +4; see the full path below. |
| Airport demand and spillover | Partial geographic adaptation | Endpoint-airport demand and other routes at the *same* endpoints are observed. The selected controls are not a nearby-airport pair, so Albany–Syracuse type geographic substitution is untested. |
| Remove exit quarter zero | Complete | Stack-FE post coefficient rises from +0.146 to +0.157 log point; the calendar-adjusted post coefficient rises from +0.118 to +0.162. |
| Tables 5.1/5.3 buildup | Complete for available market-level terms | Every column uses 741 matched fare cells (656 without quarter zero), and all 87 events. The post coefficient stays positive with stack and calendar effects and passenger/seat contrasts. |
| Carrier FE; GDP/fuel coefficients; fully calendar-adjusted individual event path | Incomplete / nonidentified | Carrier-specific fares are absent. National macro values cancel within quarter. Individual event-time dummies plus stack and calendar effects are rank deficient. |

## Fare path

Changes are the mean within-event change from quarter -1 in log fares;
composition changes after censoring. The last column is the event-study
coefficient relative to -1, with a 95% interval from the stack-fixed-effect
model. The pre-period similarity is partly imposed by the four-quarter matching
rule.

| Event time | Complete fare cells | Treated change | Weighted-control change | Event coefficient [95% CI] |
| ---: | ---: | ---: | ---: | ---: |
| -4 | 87 | -.133 | -.131 | -.002 [-.026, +.022] |
| -3 | 87 | -.108 | -.107 | -.001 [-.018, +.016] |
| -2 | 87 | -.105 | -.105 | -.000 [-.015, +.015] |
| -1 | 87 | 0 | 0 | reference |
| 0 | 85 | +.073 | -.033 | +.107 [+.072, +.142] |
| +1 | 85 | +.088 | -.065 | +.154 [+.115, +.192] |
| +2 | 84 | +.109 | -.066 | +.174 [+.130, +.219] |
| +3 | 73 | +.094 | -.053 | +.151 [+.106, +.197] |
| +4 | 66 | +.063 | -.078 | +.142 [+.093, +.190] |

- The joint -4/-3/-2 lead test has p=.997 on this deliberately pre-balanced
  sample. It is not independent evidence for parallel untreated trends.
- Usable fare-control assignments / distinct markets: 280/195 at each of -4
  through -1; then 244/170, 226/157, 214/152, 189/135 and 170/126 at 0 through
  +4. A run writes these counts to `selected_sample_event_time_counts.parquet`.
- All 87 treated exits remain selected, but complete fare cells fall to 66 by
  +4. Source-treated fares are available for only 70 at +4.

## Regression buildup

Each panel uses a common sample. Coefficients are for `treated × post`, with
exit-stack clustered 95% intervals. `Stack FE` is the event-specific route-level
analog; `calendar FE` are absolute-quarter indicators. The last column of the
buildup adds contemporaneous log1p T-100 passenger and seat differences. These
can respond to the exit and are not innocuous pretreatment controls.

| Exit quarter | Model | Post coefficient [95% CI] | Matched cells / events | R² |
| --- | --- | ---: | ---: | ---: |
| Included | Pooled difference | +.148 [+.117, +.180] | 741 / 87 | .151 |
| Included | + stack FE | +.146 [+.113, +.180] | 741 / 87 | .665 |
| Included | + calendar FE | +.118 [+.075, +.161] | 741 / 87 | .675 |
| Included | + passenger and seat contrasts | +.097 [+.053, +.142] | 741 / 87 | .695 |
| Removed | Pooled difference | +.160 [+.126, +.193] | 656 / 87 | .178 |
| Removed | + stack FE | +.157 [+.121, +.193] | 656 / 87 | .670 |
| Removed | + calendar FE | +.162 [+.109, +.214] | 656 / 87 | .679 |
| Removed | + passenger and seat contrasts | +.146 [+.091, +.200] | 656 / 87 | .692 |

## Airport demand

The selected-sample panel has 765 complete event-quarter cells: 87 at each
pre-quarter and 85/85/84/82/81 at +0/+1/+2/+3/+4. Values are equal-event
averages, indexed to 100 at each event's -1 quarter.

| Event time | Demand cells | Treated endpoints | Selected-control endpoints | National | Other routes at treated endpoints | Other routes at control endpoints |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| -4 | 87 | 94.9 | 95.5 | 94.5 | 94.8 | 95.5 |
| -3 | 87 | 97.2 | 96.7 | 96.5 | 97.2 | 96.7 |
| -2 | 87 | 98.7 | 97.8 | 97.8 | 98.6 | 97.8 |
| -1 | 87 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| 0 | 85 | 102.5 | 103.4 | 103.1 | 102.6 | 103.3 |
| +1 | 85 | 101.9 | 102.8 | 102.3 | 102.0 | 102.7 |
| +2 | 84 | 101.6 | 103.1 | 102.4 | 101.7 | 102.9 |
| +3 | 82 | 103.3 | 106.1 | 104.3 | 103.3 | 106.0 |
| +4 | 81 | 104.4 | 108.8 | 106.4 | 104.5 | 108.7 |

- The national column is event-aligned before averaging: each exit has its own
  calendar quarter -1 baseline.
- Endpoint totals count all T-100 route passengers at both airports. The
  other-route columns subtract the anchor route at both endpoints.
- The adjusted post comparison of log1p passenger totals on the other routes is
  +.015 [95% CI -.021, +.052] across 765 cells. It shows no large average
  same-airport substitution relative to selected controls, but the interval
  includes small declines and increases.

## What could not be reproduced

| Not reproduced | Why |
| --- | --- |
| Route–carrier outcome and carrier fixed effects | DB1B fares here are market level. |
| Nearby control airport (Albany–Syracuse–national check) | Selected controls are not generally nearby airports. A switch to a different nearby airport cannot be detected, and a broad endpoint total does not isolate an alternate itinerary. |
| GDP and jet-fuel coefficients | National values cancel within quarter, and the thesis's transformations are not documented well enough to replicate. |
| Route-distance coefficient | Absorbed by stack fixed effects. |
| Fully calendar-adjusted individual event path | Rank deficient. |

## Limits

- These are associations on a changing control-survivor sample.
- Censoring a control when its ULCC becomes inactive avoids counting its later
  outcomes as untreated, but can select on economic shocks related to fares or
  demand.
- Quarter +3/+4 fare coverage is also limited by the DB1B endpoint.
- The same selected control market can appear in multiple stacks.
- A positive fare coefficient and an interval above zero in several
  specifications do not validate conditional parallel trends or rule out airport
  substitution.
