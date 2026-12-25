# ULCC exit control designs

Control designs for the ULCC exit study.

Review of 20 October 2026: 2021Q1 to 2025Q4, fares to 2025Q2, operating
outcomes to 2025Q4, 87 events (61 Frontier, 16 Spirit, 10 Allegiant), run with
the
[code before the restructure](https://github.com/ecillie/airline-route-exit-pricing/blob/pre-restructure/ULCC_CONTROL_DESIGN_REVIEW.md).
See [follow-up](ulcc-followup.md), [reproduction](ulcc-reproduction.md).
A default-match replay at review time reproduced Phase 6 primary pair and
covariate-balance files (CSV) byte for byte; not repeated for the current
Parquet outputs.

## Recommendation

**Keep the globally balanced 1:1 result as historical benchmark, not an
unqualified causal estimate.**

- All events, no reuse, best pretreatment balance.
- Caliper: little balance gain for lost exits. Reuse cap: slightly shorter
  distance, worse balance. Neither clearly better.
- Equal-weight three/five: serious scale and fare-path imbalance.
- Prospective (`--prospective-controls`, now default): pretrend and balance
  diagnostics do not support replacing the primary.

## Screens before post-exit estimates

- Target: retain at least 85 of 87 events. Four quarters of pre-fares.
- Scale and fare-path absolute SMD at most 0.10, preferably 0.05.
- Match distance, control reuse, post-exit information in eligibility.
- Joint leads: diagnostic only, neither matching objective nor proof of parallel
  trends.

## Balance and lead tests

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

- \* Larger prospective risk set, own standardization; compare distances only
  within the historical set.
- SMD: each design's selected controls and event weights.
- Fare lead test: -4, -3, -2 jointly zero, reference -1.

## Post-exit effects

Mean coefficients, +0 to +4: log fare, log1p T-100 passengers and departures.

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

- Fare, primary: about +14.3% (95% log-point interval 0.102 to 0.165);
  pre-exit-only 1:1: about +10.0% (0.063 to 0.128).
- Positive fare association survives; its size and operating effects depend on
  control construction.

## Evidence

- Mean log pre-passengers: treated 11.014, eligible controls 11.806 (much
  larger markets), primary 11.066, three 11.552, five 11.569.
- Independent matching picks larger routes despite shorter distances:
  composition, not different treated events.

| Fare measure | Treated | Primary | Three | Five |
| --- | ---: | ---: | ---: | ---: |
| Mean log-fare change, -2 to -1 | 0.105 | 0.099 | 0.069 | 0.067 |
| Difference from -1, at -4 | | -0.011 | -0.038 | -0.041 |
| At -3 | | -0.006 | -0.032 | -0.036 |
| At -2 | | -0.007 | -0.036 | -0.039 |

- Mean distance: rank one 0.660; ranks two to five 0.751 to 0.885, yet equal
  weights. Independent 1:1 already fails the joint fare test, so equal weighting alone
  is not the cause.
- Broad: 63 of 87 three-control lead gaps negative; mean -0.024 log point even
  without the five largest absolute gaps; every carrier's mean negative.
  Some events are
  influential (ORD-SJU Frontier 2022Q3); removing a few keeps the pattern.
- All selected markets have four pre-fares. The 28 missing cells (87-event,
  nine-quarter study) are at +3/+4 (DB1B coverage): 755 of 783 matched cells in
  every full-retention historical design.

## Identification limits

- Historical: control ULCC and another carrier stay active five quarters after
  treatment, complete nine-quarter panel. Post-exit selection.
- Prospective: same-carrier four-quarter pre-exit activity, minimum departures,
  no **prior** recorded market treatment, complete pre-fares, pre-exit distance
  features; later service not filtered.
- Prospective 1:1: 30 of 87 controls' ULCC inactive in some follow-up quarter,
  nine at quarter zero. Other carriers keep panels complete, hiding this;
  control treatment can contaminate estimates.
- Its lead failures: removing the future filter alone does not establish
  exchangeability. Stronger causal design needs pre-exit selection and
  principled handling of later ULCC loss.
- The designs answer different conditional questions.
- Statistical evidence: measured imbalance, lead tests, estimate variation.
  Causality also assumes no unmeasured differences in demand, capacity, airport
  substitution or simultaneous carrier decisions, and a well-defined untreated
  trajectory.
- A high pretrend p-value cannot verify these assumptions. The historical filter
  and prospective control exits are distinct threats; picking the design with
  the largest p-value resolves neither.
