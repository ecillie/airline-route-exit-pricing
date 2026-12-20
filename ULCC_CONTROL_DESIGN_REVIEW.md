# ULCC exit control-design review

## Thesis adaptation protocol (specified before new estimates)

The reference is `Papers/Evan_Cille_Thesis_Final.pdf`, especially methodology
pp. 19–22, Tables 5.1–5.3, and the robustness discussion pp. 25–29. Its
Albany–Syracuse case uses route–carrier–quarter observations around Frontier's
2022Q4 Albany exit. The present study fixes the 87 selected exit events and
the 280 positive-weight pretreatment control assignments in
`output/expanded_dataset/control_design_followup/final_sequential_main`.
No routes or pretreatment weights will be reselected. A selected control stops
contributing at its matched ULCC's first inactive quarter; surviving original
weights are renormalized within that event and quarter. A fare cell is usable
only when the treated fare and every surviving control fare are observed.

| Thesis element | Adapted definition and identification difference |
| --- | --- |
| Unit | Thesis: route × reporting carrier × quarter. Here: treated market–quarter minus its weighted selected-control markets, separately by exit event. The DB1B outcome is market aggregated, so carrier fare heterogeneity is unavailable. |
| Treatment and post | Thesis: Albany routes after Frontier's 2022Q4 exit. Here: first qualifying Frontier, Spirit, or Allegiant market exit, cohort-specific +0 through +4; -4 through -1 are pre-exit. |
| Outcome | Natural log of the market-quarter mean DB1B fare, aligned with the thesis's log of a mean fare. This is not the mean log ticket fare. |
| Fixed effects | Build from pooled differences to exit-stack fixed effects, then add calendar-quarter fixed effects. The thesis's carrier fixed effects cannot be formed from market-level fares; time-invariant route distance is absorbed by stack fixed effects. |
| Controls | Difference in log1p T-100 route passengers and route seats is available. These are contemporaneous outcomes of capacity/demand decisions, so columns including them are descriptive robustness checks, not preferred total-effect estimates. GDP growth and jet-fuel prices are absent from the repo inputs; official BEA/FRED GDP and EIA/FRED jet-fuel series are documented below. National quarter values cancel exactly in same-quarter treated-minus-control differences and are collinear with calendar-quarter fixed effects in the long representation. They will be marked nonidentified rather than fabricated or silently omitted. |
| Standard errors | Thesis clusters by route. Here use cluster-robust uncertainty by exit stack, the repeated treated unit; reuse of some controls across stacks means stack-only clustering may still understate dependence. The thesis's route-level clustering is not identical to this stacked dependence structure. |
| Estimand | Weighted mean within-event fare change after exit relative to its own pre-exit period, compared with currently surviving selected controls; exit-stack and calendar-quarter adjustments vary by column. It is a changing survivor comparison, not the thesis's Albany-versus-Syracuse effect or automatically a causal ATT. |

Before viewing estimates, the four checks are defined as follows. (1) Plot or
tabulate event-time mean log fares for treated and surviving weighted controls,
normalized to -1, and estimate individual -4 through +4 event coefficients
with -1 as reference and 95% confidence intervals. The pre-fare path was
explicitly balanced in matching; lead tests are descriptive. (2) Compare
T-100 passenger trends for airports at either endpoint of each treated route,
the selected control-route endpoints with survivor weights, and the national
T-100 total, each indexed to event time -1. Also compare passenger totals on
other routes sharing either endpoint, excluding the anchor route. The latter
can detect substitution to other routes *at the same airport*; the selected
controls are not generally nearby airports, so neither check faithfully tests
Albany-to-Syracuse or other cross-airport geographic substitution. (3) Fit the
same post model with event quarter 0 removed. (4) Build up fare regressions on
a **common complete-cell sample**: pooled post; plus stack fixed effects;
plus calendar-quarter fixed effects; plus contemporaneous passenger and seat
differences. Report route-distance and national macro columns as unavailable
under these fixed effects, rather than showing arbitrary coefficients. Fit the
same columns after excluding event quarter 0. No check will change the match.
Individual event-time indicators, exit-stack effects, and full calendar-quarter
effects have an exact linear dependency because calendar quarter equals cohort
plus event time. Thus the individual-coefficient event study will use exit-stack
effects without full calendar-quarter effects; a full set of both is marked
nonidentified rather than reported from a rank-deficient fit. The post-only
indicator in the buildup remains estimable with calendar-quarter effects.

For macro provenance, the official [BEA real GDP series via FRED](https://fred.stlouisfed.org/data/GDPC1)
is quarterly and the [EIA Gulf Coast jet-fuel series via FRED](https://fred.stlouisfed.org/data/MJFUELUSGULF)
is monthly. Their precise thesis transformations and jet-fuel unit are not
documented sufficiently to claim an exact input replication. The adapted
same-quarter difference model gives either national series a zero contrast,
even if sourced. A separate macro-driven time-series coefficient would require
a different estimand and is outside this selected-route check.

### Thesis-check results on the fixed selected sample

| Thesis check | Adapted status | Main finding |
| --- | --- | --- |
| Treated/control fare path and individual event times | Complete, with stack fixed effects | All 87 events have four pre-fare cells. The weighted mean pre paths nearly coincide by construction. Post coefficients are positive from +0 through +4; see the full path below. |
| Airport demand and spillover | Partial geographic adaptation | Endpoint-airport demand and other routes at the *same* endpoints are observed. The selected controls are not a nearby-airport pair, so Albany–Syracuse type geographic substitution is untested. |
| Remove exit quarter zero | Complete | Stack-FE post coefficient rises from +0.146 to +0.157 log point; the calendar-adjusted post coefficient rises from +0.118 to +0.162. |
| Tables 5.1/5.3 buildup | Complete for available market-level terms | Every column uses 741 matched fare cells (656 without quarter zero), and all 87 events. The post coefficient stays positive with stack and calendar effects and passenger/seat contrasts. |
| Carrier FE; GDP/fuel coefficients; fully calendar-adjusted individual event path | Incomplete / nonidentified | Carrier-specific fares are absent. National macro values cancel within quarter. Individual event-time dummies plus stack and calendar effects are rank deficient. |

The fare path below gives the mean **within-event change from quarter -1** in
log fares for treated and surviving weighted controls; composition changes
after censoring. The final column is the individual event-study coefficient
relative to -1, with a 95% interval from the stack-fixed-effect model. The
pre-period similarity is partly imposed by the four-quarter matching rule.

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

The joint -4/-3/-2 lead test has p=.997 on this deliberately pre-balanced
sample. It is not independent evidence for parallel untreated trends. Fare
cell counts and usable control counts are copied to
`selected_sample_event_time_counts.csv` in the new output. In brief, usable
fare-control assignments / distinct markets at event times -4 through -1 are
280/195 each; then 244/170, 226/157, 214/152, 189/135, and 170/126 at
0 through +4. All 87 treated exits remain selected, while complete fare cells
fall to 66 by +4; source-treated fares are available for only 70 at +4.

This is the regression buildup on a common sample within each panel. All
coefficients are log points for `treated × post`, with exit-stack clustered
95% intervals. `Stack FE` is the event-specific route-level analog; `calendar
FE` are absolute-quarter indicators; the last column adds contemporaneous
log1p T-100 passengers and seats differences. The latter can respond to the
exit and should not be treated as innocuous pretreatment controls.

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

The selected-sample airport-demand panel has 765 complete event-quarter cells:
87 at each pre-quarter and 85/85/84/82/81 at +0/+1/+2/+3/+4. Indexed to
100 at each event's -1 quarter, the equal-event averages are:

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

The national column is event-aligned before averaging; each exit has its own
calendar quarter -1 baseline. Endpoint totals count all T-100 route passengers
at both airports. The other-route columns subtract the anchor route at both
endpoints.
An adjusted post comparison of log1p passenger totals on these other routes
is +.015 [95% CI -.021, +.052] across 765 cells. This does not show a large
average same-airport substitution relative to selected controls, but its
interval includes small declines and increases. It cannot detect switching
from a treated airport to a **different nearby airport**, nor does a broad
endpoint total isolate a particular alternate itinerary. The thesis's
Albany–Syracuse–national check therefore remains geographically incomplete.

These are associations on a changing control-survivor sample. Censoring a
control when its ULCC becomes inactive avoids counting its later outcomes as
untreated, but can select on economic shocks related to fares or demand.
Quarter +3/+4 fare coverage is also limited by the DB1B endpoint, and the
same selected control market can appear in multiple stacks. The thesis's
route–carrier outcome, nearby control airport, and macro coefficients are
not reproduced by these market-level data. A positive fare coefficient and
interval above zero in several specifications do not validate conditional
parallel trends or rule out airport substitution.

### Reproduce the thesis adaptation

Use an output path that does not exist. This reads the fixed selected weights,
censoring audit, and complete cells; it does not run matching.

```bash
INPUT=planning/phase6/validation/ulcc_full/baseline_exports/default
FOLLOWUP=output/expanded_dataset/control_design_followup/final_sequential_main
RISK=output/expanded_dataset/control_design_review/prospective_1
DEST=output/expanded_dataset/thesis_adaptation/fresh_run
uv run python -m airline_research.ulcc.thesis_adaptation.cli \
  --input-dir "$INPUT" --followup-dir "$FOLLOWUP" \
  --risk-set-dir "$RISK" --output-dir "$DEST"
uv run ruff check
uv run ruff format --check
uv run ty check
uv run pytest
uv run python verify_migration_interfaces.py
```

The new directory contains the analysis cells, treated/control fare trends,
individual fare event coefficients and joint leads, the common-sample buildup,
airport-demand cells and trends, the other-route demand comparison, and the
event-time sample audit. `fixed_sequential_main_final` is the evaluated run.

## Follow-up evaluation protocol (set before new post-exit estimates)

The next comparison uses only information through quarter -1 to select and
weight controls. Eligible markets have the same ULCC active in all four prior
quarters, at least 12 ULCC departures, a market observation and fare in each
of those quarters, and no prior recorded qualifying market exit. A control's
subsequent ULCC inactivity is observed only after selection and triggers
censoring from its first inactive quarter, with no later re-entry. I will
compare a pretreatment-weighted control pool against the historical primary
and the existing prospective nearest-one and nearest-three designs.

The screening criteria are: retain all 87 treated exits at selection; obtain
absolute standardized differences no larger than 0.10 for log passengers,
log departures, pre-log-fare level, and each of the three adjacent-quarter
fare changes (and report every other matching feature); report effective
control count and reuse; and retain at least 80% of source-available treated
event-time cells at each post-exit quarter after censoring. Fare availability
is judged against the DB1B coverage ceiling, not 87 at +3/+4. These are
design screens, not guarantees of causal validity. Two fixed pretreatment
weight-penalty settings will assess sensitivity. The main censoring rule
renormalizes the surviving pretreatment weights after a control loses ULCC
service. A secondary complete-set rule drops a stack-quarter if any
positively weighted control has lost service.
For censoring sensitivity, the main rule begins at the first inactive ULCC
quarter; a second rule begins at the first of two consecutive inactive
quarters. Both are absorbing once triggered.
Both rules will report retained events, active controls, and complete cells
by event time. Lead tests and post-exit estimates are inspected only after
these design diagnostics; neither is an optimization target.

The first two fixed per-event weight settings missed the 0.10 balance screen
on the last fare change (both about 0.174 SMD). Before viewing their treatment
estimates, I added one sequential calibration variant: process exits in cohort
order, penalize the cumulative mismatch in the six screened pretreatment
features from prior and current events by a factor of 20, and otherwise retain
the 0.10 distance and 0.05 concentration penalties and five-control cap.
Earlier-event selections cannot use later-event data. This is an adaptive
pretreatment balance rule prompted by the first balance diagnostic, not a
lead-test or treatment-effect search.

For each event, the candidate pool is the 25 smallest pretreatment match
distances. Nonnegative weights sum to one; the final pool retains the five
largest fitted weights and refits them under the same constraints. The loss
weights each of the six
screened scale/fare-path features five times as much as each remaining
matching feature, plus a squared-distance penalty of 0.10 (main) or 0.50
(sensitivity) and a fixed 0.05 sum-of-squared-weights penalty. Features use
the risk set's pre-exit standard deviations. These values are fixed here
before examining the new treatment estimates.

## Follow-up result and recommendation

**Use the sequentially calibrated, prospectively eligible, exit-censored
comparison as a named sensitivity. Keep the archived one-to-one primary as a
historical benchmark, not an unqualified causal primary.** The new comparison
meets the prespecified screens for all 87 exits, scale and four-quarter fare
balance, and at least 80% of source-available cells at every post-exit time.
It also avoids selecting controls based on future service and removes a
control once its matched ULCC becomes inactive. It does not solve possible
informative control exits or missing-fare follow-up. A stricter censoring rule
loses most later cells, and operating estimates are sensitive to that rule.
These limits do not justify replacing the primary causal specification.

The estimand computed by this sensitivity is an event-quarter average of the
treated market's log outcome minus a convex combination of markets that were
eligible before that treated exit **and still have the matched ULCC at that
event quarter**. Weights are chosen before each treated exit, then
renormalized over surviving controls. The post-period coefficient pools these
differences over available event quarters +0 through +4 with the study's
stacked fixed-effects estimator. It describes a changing survivor-control
comparison. Interpreting it as the average treatment effect on the treated
requires that control survival and observed follow-up be conditionally
unrelated to untreated potential outcomes. That assumption is untested.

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

SMD is the absolute standardized mean difference; the screened maximum
covers log passengers, log departures, pre-fare level, and three adjacent
pre-fare changes. The other features are also reported in `covariate_balance.csv`:
route distance has the largest remaining difference (0.170), followed by
departure trend (0.114). The selected sequential controls have mean effective
count 2.34 (range 1.00–4.63). They overlap the historical primary in 26 of
87 event-control assignments and the prospective nearest-one in 30 of 87;
their 195 distinct markets include 60 of the historical primary's 87 and 45
of the prospective nearest-one's 75. Distances between historical and
prospective risk sets have different standardization and are not directly
comparable. The sequential maximum selected distance is 2.293, so aggregate
balance can include imperfect individual matches.

Every design in the table retains 87 treated events at selection. For the
historical primary, post-event complete cells are 87 per quarter for operating
outcomes, and 87/87/87/76/70 for fares at +0 through +4. The new main design
uses 765 complete operating cells and 741 complete fare cells over -4 through
+4, compared with 783 and 755 for historical primary. Here are **all**
event-time counts for the new main design. Control counts are positive-weight
assignments / distinct markets. Usable counts restrict to complete outcome
cells; `event_time_counts.csv` also reports surviving counts before the
outcome-availability restriction. The passenger and departure usable-control
counts coincide in this panel.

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

At selection, 280 positive-weight assignments represent 195 distinct markets.
Of those assignments, 81 become inactive at least once from +0 to +4,
affecting 50 treated events and 63 distinct control markets. First censoring
occurs for 36/18/12/8/7 assignments at +0/+1/+2/+3/+4. Censoring is
absorbing, including if service resumes. The 66 fare cells at +4 are 94% of
the 70 for which the treated fare exists; the 81 operating cells are 93% of
87. The complete-set rule has only 27 fare cells at +4, failing the
prespecified retention screen. Allowing one inactive quarter before censoring
raises +4 fare cells to 69 and shifts the fare effect from .146 to .134; it
also leaves a control untreated for one quarter during which its ULCC is
absent, so it is a contamination stress test rather than a recommended rule.
Changing the distance penalty from 0.10 to 0.50 leaves balance, retention,
and effects nearly unchanged. Dropping event quarter zero yields +.157 fare,
-.583 passengers, and -.327 departures for the main design. The full
coefficient and lead paths are in the dedicated output directory.

The .997 fare lead p-value is **not independent validation**: the algorithm
deliberately balances all four pre-fare observations, and the lead test uses
those observations. It was not used to set the algorithm or choose among its
variants. The statistical evidence is improved observed pre-balance, measured
attrition, and changes in estimates across censoring rules. The assumption
that surviving control markets approximate treated markets' counterfactual
fare and operations paths remains separate.

### Reproduce the named sensitivity

Run from the repository root. Set `DEST` to a directory that does not already
exist; the follow-up CLI refuses to overwrite an output directory.

```bash
INPUT=planning/phase6/validation/ulcc_full/baseline_exports/default
DEST=output/expanded_dataset/control_design_followup/fresh_run
uv run python match_ulcc_controls.py --input-dir "$INPUT" \
  --output-dir "$DEST/risk_set" --prospective-controls \
  --disable-global-balance --allow-unlimited-control-reuse
uv run python -m airline_research.ulcc.control_followup.cli \
  --input-dir "$INPUT" --risk-set-dir "$DEST/risk_set" \
  --output-dir "$DEST/sequential_main"
uv run python -m airline_research.ulcc.control_followup.cli \
  --input-dir "$INPUT" --risk-set-dir "$DEST/risk_set" \
  --output-dir "$DEST/distance_050" --distance-penalty 0.50
uv run python -m airline_research.ulcc.control_followup.cli \
  --input-dir "$INPUT" --risk-set-dir "$DEST/risk_set" \
  --output-dir "$DEST/two_inactive" --censor-after-inactive-quarters 2
uv run python -m airline_research.ulcc.control_followup.cli \
  --input-dir "$INPUT" --risk-set-dir "$DEST/risk_set" \
  --output-dir "$DEST/complete_set" --censor-mode complete-set
uv run python -m airline_research.ulcc.control_followup.cli \
  --input-dir "$INPUT" --risk-set-dir "$DEST/risk_set" \
  --output-dir "$DEST/fixed_weights" --disable-sequential-calibration
```

The reproducible exports are `preselected_controls.csv`,
`covariate_balance.csv`, `control_censoring.csv`, `cell_audit.csv`,
`event_time_counts.csv`, the three event-study and robustness CSVs, and
per-outcome complete cells in each new run directory. None of these commands
changes the archived Phase 6 files or the historical primary default.

20 October 2026. This review uses the retained 2021Q1–2025Q4 Phase 6 default
panel and matching exports under `planning/phase6/validation`, not the older
87-versus-76-event snapshots in `output/expanded_dataset`. All 87 first-treated
events are eligible (61 Frontier, 16 Spirit, 10 Allegiant). DB1B fares end in
2025Q2, while operating outcomes continue through 2025Q4.

## Initial review and historical designs

Before comparing effects, I assessed retention (target at least 85 of 87
events), four-quarter pre-fare availability, market-scale and fare-path balance
(absolute SMD at most 0.10 as a screening benchmark, 0.05 preferred), match
distance, control reuse, and whether eligibility uses information observed
after the exit. Joint leads are a diagnostic, not a matching objective or proof
of parallel trends. Post-exit estimates were compared only after these criteria.

**Retain the existing globally balanced one-control result as the historical
benchmark, not as an unqualified causal estimate.** It retains 87 events,
avoids control reuse, and has the strongest observed pretreatment balance. The
1.5-distance caliper drops two exits for little balance gain; reuse capped at
two modestly reduces distance but worsens balance. Neither clearly improves
the primary. Equal-weight three- and five-control matches have serious scale
and fare-path imbalance. A new, explicit `--prospective-controls` sensitivity
removes future-service eligibility, but its pretrend and balance diagnostics do
not support replacing the primary. A stronger causal specification still needs
pre-exit selection together with a principled way to handle controls that later
lose ULCC service.

## Evidence

The historical designs use the same 87 treated events except the caliper
design. Their eligible continuing-control pool is much larger than the treated
markets: mean log pre-passengers 11.806 versus 11.014. Independent matching
selects larger routes despite shorter individual distances. The three-control
mean log pre-passengers is 11.552 (SMD -0.545); the five-control value is
11.569 (SMD -0.566). The globally balanced primary selects 11.066 (SMD
-0.051). This is a selection/composition issue, not a change in treated events.

The treated markets' mean log-fare change from quarter -2 to -1 is 0.105. The
primary controls average 0.099; three- and five-control averages are 0.069 and
0.067. Their respective SMDs are 0.052, 0.291, and 0.312. Fare differences
relative to quarter -1 average (-0.011, -0.006, -0.007) for the primary at
quarters -4, -3, -2; (-0.038, -0.032, -0.036) for three controls; and
(-0.041, -0.036, -0.039) for five controls. The added controls receive equal
weights although rank-two through rank-five mean distances rise from 0.751 to
0.885 (rank one: 0.660). Yet independent one-control matching already fails the
joint fare test (p=0.0065), so equal weighting alone is not the cause.

The shift is broad rather than attributable to a single event: 63 of 87
three-control event-level mean lead gaps are negative; the mean remains -0.024
log point after excluding the five largest absolute gaps. Frontier, Spirit,
and Allegiant each have negative mean gaps. Some events are influential (for
example ORD-SJU Frontier 2022Q3), but removing a few does not remove the
pattern. All selected treated and control markets have four observed pre-exit
fares. The 28 missing fare cells in the 87-event nine-quarter study occur only
at event times +3 and +4 because of DB1B coverage; the fare regression uses
755 rather than 783 matched cells in every full-retention historical design.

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

Distances marked * use a different, larger prospective risk set and its own
standardization; compare distances only within the historical risk set. SMD
uses each design's selected controls and event weights. The joint fare test
tests the three leads at -4, -3, and -2 against zero with -1 as reference.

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

Effects are average event-quarter-through-+4 coefficients in log fare,
log1p T-100 passengers, and log1p departures. For orientation, the primary
fare estimate is about +14.3% (95% log-point interval 0.102 to 0.165); the
pre-exit-only one-control fare estimate is about +10.0% (interval 0.063 to
0.128). A positive fare association survives the comparisons, but its size
and the operating effects depend on control construction.

## Identification limits

The historical matching rule requires each control ULCC and another carrier
to remain active for five quarters after treatment and requires a complete
nine-quarter market panel. That is a post-exit selection condition. The new
prospective mode selects by same-carrier four-quarter pre-exit activity,
minimum departures, no **prior** recorded market treatment, complete pre-fares,
and pre-exit distance features; later service is not an eligibility filter.
Its one-control match selects 30 of 87 controls whose matched ULCC is inactive
in at least one follow-up quarter, including nine inactive at event quarter
zero. Every selected market still has a nine-quarter market panel because
other carriers serve it. Thus missing market rows do not expose this competing
exit, and the prospective estimate can be contaminated by control treatment.
The two designs answer different conditional questions. The observed lead
failures in prospective matching show that removing the future filter by itself
does not establish exchangeability.

Statistical evidence is the measured imbalance, lead tests, and estimate
variation above. Causal interpretation additionally assumes no unmeasured
differences in market demand, capacity changes, airport substitution, or
simultaneous carrier decisions, and a well-defined untreated comparison
trajectory. A high pretrend p-value cannot verify those assumptions. The
historical filter and prospective control exits are distinct threats; neither
is resolved by selecting the specification with the largest p-value.

## Reproduce without overwriting historical outputs

Run from the repository root. The input below is the retained full-period
Phase 6 default panel. Use a new `DEST` to keep previous analysis artifacts.

```bash
INPUT=planning/phase6/validation/ulcc_full/baseline_exports/default
DEST=output/expanded_dataset/control_design_review/reproduction
uv run python match_ulcc_controls.py --input-dir "$INPUT" --output-dir "$DEST/primary"
uv run python match_ulcc_controls.py --input-dir "$INPUT" --output-dir "$DEST/independent" --disable-global-balance
uv run python match_ulcc_controls.py --input-dir "$INPUT" --output-dir "$DEST/reuse2" --max-control-reuse 2 --balance-tolerance 0.1
uv run python match_ulcc_controls.py --input-dir "$INPUT" --output-dir "$DEST/caliper" --max-distance 1.5
uv run python match_ulcc_controls.py --input-dir "$INPUT" --output-dir "$DEST/three" --controls-per-treated 3
uv run python match_ulcc_controls.py --input-dir "$INPUT" --output-dir "$DEST/five" --controls-per-treated 5
uv run python match_ulcc_controls.py --input-dir "$INPUT" --output-dir "$DEST/prospective_1" --prospective-controls --disable-global-balance --allow-unlimited-control-reuse
uv run python match_ulcc_controls.py --input-dir "$INPUT" --output-dir "$DEST/prospective_3" --prospective-controls --controls-per-treated 3 --allow-unlimited-control-reuse
for design in primary independent reuse2 caliper three five prospective_1 prospective_3; do
  uv run python run_ulcc_robustness_checks.py \
    --checks event-study parallel-trends drop-event \
    --outcomes log_average_fare log1p_t100_passengers log1p_departures \
    --stacked-panel "$DEST/$design/stacked_event_study_panel.csv" \
    --output-dir "$DEST/$design/robustness"
done
uv run ruff check
uv run ruff format --check
uv run ty check
uv run pytest
uv run python verify_migration_interfaces.py
```

The archived Phase 6 matching files are in
`planning/phase6/validation/matching/baseline_exports`, and this review's
regression exports are under `output/expanded_dataset/control_design_review`.
The new prospective behavior and regression test are in the ULCC matching
package; the original primary defaults and archived outputs are preserved. A
fresh default-match replay produced primary pair and covariate-balance CSVs
identical to the Phase 6 archive byte for byte.
