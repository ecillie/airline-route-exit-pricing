# ULCC thesis checks

Thesis checks on selected ULCC exits. Coefficients are log points.

Review of 20 October 2026: 2021Q1 to 2025Q4, fares to 2025Q2, operating outcomes
to 2025Q4, 87 eligible events (61 Frontier, 16 Spirit, 10 Allegiant),
pre-restructure code.

## Protocol (set before the new estimates)

Shortened from the [original wording](https://github.com/ecillie/airline-route-exit-pricing/blob/pre-restructure/ULCC_CONTROL_DESIGN_REVIEW.md#thesis-adaptation-protocol-specified-before-new-estimates).
The reference is [the thesis](../papers/Evan_Cille_Thesis_Final.pdf) (methodology
pp. 19–22, Tables 5.1–5.3, robustness pp. 25–29). Its Albany–Syracuse case uses
route–carrier–quarter data around Frontier's 2022Q4 Albany exit.

- Fix the 87 selected exits and 280 positive-weight pretreatment control
  assignments of the sequential main follow-up.
- Reselect no routes or pretreatment weights.
- Stop a selected control at its matched ULCC's first inactive quarter, and
  renormalize surviving original weights within event and quarter.
- Use a fare cell only when the treated fare and every surviving control fare
  are observed.

| Thesis element | Adapted definition and identification difference |
| --- | --- |
| Unit | Thesis: route × reporting carrier × quarter. Here: treated market–quarter minus weighted selected controls, by exit event. The DB1B outcome is market aggregated, so carrier fare heterogeneity is unavailable. |
| Treatment and post | Thesis: Albany routes after Frontier's 2022Q4 exit. Here: first qualifying Frontier, Spirit or Allegiant market exit; cohort-specific +0 to +4, pre-exit -4 to -1. |
| Outcome | Log of market-quarter mean DB1B fare, like the thesis's log of a mean fare; not mean log ticket fare. |
| Fixed effects | Pooled differences, then exit-stack effects, then calendar-quarter effects. No carrier effects from market fares; stack effects absorb route distance. |
| Controls | log1p T-100 passenger and seat differences. They are contemporaneous capacity/demand outcomes, so these columns are descriptive robustness checks, not preferred total-effect estimates. GDP growth and jet-fuel prices are not repository inputs; see [Macro series](#macro-series). |
| Standard errors | Thesis clusters by route. Here: cluster-robust by exit stack, the repeated treated unit. Some controls are reused across stacks, so stack-only clustering may still understate dependence; the two structures differ. |
| Estimand | Weighted mean within-event fare change from pre-exit, against surviving selected controls; adjustments vary by column. A changing survivor comparison, not the thesis's Albany-versus-Syracuse effect or automatically a causal ATT. |

### Checks

| Check | Rule |
| --- | --- |
| 1. Fare paths | Plot or tabulate mean log fares by event time, treated and surviving weighted controls, normalized to -1. Estimate -4 to +4 coefficients (reference -1, 95% CI). Matching balanced the pre path, so lead tests are descriptive. |
| 2. Airport demand | Compare T-100 passenger trends at treated-route endpoint airports, survivor-weighted control endpoints and the national total, indexed to -1. Also compare other routes sharing either endpoint, excluding the anchor. That can detect substitution to other routes at the *same airport*. Controls are not generally nearby, so neither tests Albany-to-Syracuse or other cross-airport substitution. |
| 3. No exit quarter | Fit the same post model without event quarter 0. |
| 4. Buildup | On a common complete-cell sample, fit pooled post, then add stack effects, calendar-quarter effects, and contemporaneous passenger and seat differences. Repeat without quarter 0. Report route-distance and national macro columns as unavailable, not as arbitrary coefficients. |

No check changes the match. Calendar quarter is cohort plus event time, so
event-time indicators, stack effects and full calendar effects are exactly
linearly dependent. The event study therefore uses stack effects without full
calendar effects; the full set is marked nonidentified, not reported from a
rank-deficient fit. The buildup's post-only indicator remains estimable with
calendar effects.

### Macro series

[BEA real GDP](https://fred.stlouisfed.org/data/GDPC1) is quarterly and
[EIA Gulf Coast jet fuel](https://fred.stlouisfed.org/data/MJFUELUSGULF) is
monthly, both via FRED. The thesis's transformations and fuel unit are too thinly
documented to claim exact replication. Same-quarter differences give either
series a zero contrast, even if sourced; in long form it is collinear with
calendar effects. Mark it nonidentified, never fabricated or silently omitted. A
macro time-series coefficient needs another estimand, outside this check.

## Status

| Thesis check | Adapted status | Main finding |
| --- | --- | --- |
| Treated/control fare path and individual event times | Complete, with stack fixed effects | All 87 events have four pre-fare cells. The weighted mean pre paths nearly coincide by construction. Post coefficients are positive from +0 through +4; see the full path below. |
| Airport demand and spillover | Partial geographic adaptation | Endpoint-airport demand and other routes at the *same* endpoints are observed. The selected controls are not a nearby-airport pair, so Albany–Syracuse type geographic substitution is untested. |
| Remove exit quarter zero | Complete | Stack-FE post coefficient rises from +0.146 to +0.157 log point; the calendar-adjusted post coefficient rises from +0.118 to +0.162. |
| Tables 5.1/5.3 buildup | Complete for available market-level terms | Every column uses 741 matched fare cells (656 without quarter zero), and all 87 events. The post coefficient stays positive with stack and calendar effects and passenger/seat contrasts. |
| Carrier FE; GDP/fuel coefficients; fully calendar-adjusted individual event path | Incomplete / nonidentified | Carrier-specific fares are absent. National macro values cancel within quarter. Individual event-time dummies plus stack and calendar effects are rank deficient. |

## Fare path

Mean within-event log-fare changes from quarter -1; composition changes after
censoring. Coefficients (reference -1, 95% interval) come from the
stack-effect model. The four-quarter matching rule partly imposes pre-period
similarity.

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

- Joint -4/-3/-2 lead test: p=.997 on this pre-balanced sample, not independent
  evidence of parallel untreated trends.
- Usable fare-control assignments / distinct markets: 280/195 at each of -4 to
  -1, then 244/170, 226/157, 214/152, 189/135 and 170/126 at 0 to +4. Runs write
  `selected_sample_event_time_counts.parquet`.
- All 87 exits remain, but complete fare cells fall to 66 by +4; source-treated
  fares exist for only 70 at +4.

## Regression buildup

Common sample per panel; `treated × post`, exit-stack clustered 95% intervals.
`Stack FE` is the event-specific route-level analog; `calendar FE` are
absolute-quarter indicators. The last column of each panel adds log1p T-100
passenger and seat differences, which can respond to the exit and should not be
treated as innocuous pretreatment controls.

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

765 complete event-quarter cells: 87 at each pre-quarter, then 85/85/84/82/81 at
+0 to +4. Equal-event averages, 100 at each event's -1.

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

- National values are event-aligned before averaging: each exit has its own -1
  baseline.
- Endpoint totals count all T-100 route passengers at both airports; other-route
  columns subtract the anchor at both.
- Adjusted post comparison of other-route log1p passengers: +.015
  [95% CI -.021, +.052], 765 cells. No large average same-airport substitution
  relative to controls; small declines and increases remain possible.

## Not reproduced

- Route–carrier outcome: fares are market level.
- Nearby control airport (Albany–Syracuse–national check): geographically
  incomplete. A switch to a different nearby airport goes undetected, and broad
  endpoint totals isolate no alternate itinerary.
- Macro, carrier and calendar-adjusted path: see Status and Macro series.

## Limits

- Associations on a changing control-survivor sample.
- Censoring inactive-ULCC controls keeps later outcomes from counting as
  untreated, but can select on economic shocks related to fares or demand.
- The DB1B endpoint also limits +3/+4 fare coverage.
- One control market can appear in several stacks.
- Positive coefficients with intervals above zero in several specifications do
  not validate conditional parallel trends or rule out airport substitution.
