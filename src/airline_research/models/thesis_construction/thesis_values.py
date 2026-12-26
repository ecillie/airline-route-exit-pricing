"""Tables 3.1, 5.1, 5.2 and 5.3 of the thesis, typed as printed.

The source is ``papers/Evan_Cille_Thesis_Final.pdf``. Each value is text, so that it keeps
the printed precision and stars. Term names are those of the saved model tables.
"""

from collections.abc import Mapping

# The observation counts of Table 3.1, by panel.
OBSERVATIONS = {"Full Sample": "182", "Treatment Group": "78", "Control Group": "104"}

STATISTICS = ("n", "mean", "sd", "min", "max")


def _panel(n: str, rows: str) -> Mapping[str, tuple[str, ...]]:
    """One row per line: the variable's label, then mean, SD, min and max."""
    split = (line.rsplit(maxsplit=4) for line in rows.strip().splitlines())
    return {label.strip(): (n, *values) for label, *values in split}


# Table 3.1, page 18: panel, then variable, then the values in ``STATISTICS`` order.
TABLE_3_1: Mapping[str, Mapping[str, tuple[str, ...]]] = {
    "Full Sample": _panel(
        "182",
        """
        Log Average Fare            5.136     0.406     3.886     6.197
        Treatment Route             0.429     0.496     0.000     1.000
        Post Period                 0.544     0.499     0.000     1.000
        Treatment x Post (DiD)      0.203     0.404     0.000     1.000
        Log Passengers              7.866     2.228     0.000    10.080
        Seat Capacity            6874.187  5644.717     0.000     23850
        Route Distance (miles)   3267.896   946.273      1053      4830
        GDP Growth                  0.019     0.007     0.012     0.035
        Jet Fuel Price            318.693    56.372   233.440   420.601
        """,
    ),
    "Treatment Group": _panel(
        "78",
        """
        Log Average Fare            5.110     0.393     3.886     5.927
        Treatment Route             1.000     0.000     1.000     1.000
        Post Period                 0.474     0.503     0.000     1.000
        Treatment x Post (DiD)      0.474     0.503     0.000     1.000
        Log Passengers              7.899     2.557     0.000    10.080
        Seat Capacity            8084.295  6631.214     0.000     23850
        Route Distance (miles)   3267.590   979.299      1073      4830
        GDP Growth                  0.020     0.007     0.012     0.035
        Jet Fuel Price            320.496    59.745   233.440   420.601
        """,
    ),
    "Control Group": _panel(
        "104",
        """
        Log Average Fare            5.156     0.416     3.997     6.197
        Treatment Route             0.000     0.000     0.000     0.000
        Post Period                 0.596     0.493     0.000     1.000
        Treatment x Post (DiD)      0.000     0.000     0.000     0.000
        Log Passengers              7.842     1.958     0.000     9.563
        Seat Capacity            5966.606  4601.990     0.000     14230
        Route Distance (miles)   3268.125   925.518      1053      4476
        GDP Growth                  0.019     0.006     0.012     0.035
        Jet Fuel Price            317.341    53.959   233.440   420.601
        """,
    ),
}

# Tables 5.1 and 5.3: the columns (1) to (9) from left to right, "-" where the cell is blank.
# Each term has a line of coefficients and a line of standard errors.
_Term = tuple[str, str]

# Table 5.1, page 24. It prints no passenger capacity row.
TABLE_5_1_TERMS: Mapping[str, _Term] = {
    "treatment_post": (
        "0.251*** 0.243*** 0.276*** 0.076*** 0.072*** 0.062*** 0.069*** 0.069*** 0.069***",
        "0.040 0.042 0.044 0.019 0.019 0.017 0.020 0.020 0.020",
    ),
    "post": ("-0.090*** - - - - - - - -", "0.031 - - - - - - - -"),
    "treatment": ("-0.176 -0.168 - - - - - - -", "0.173 0.176 - - - - - - -"),
    "log_passengers": (
        "- - - - 0.011* -0.003 -0.022** -0.022** -0.022**",
        "- - - - 0.006 0.006 0.009 0.009 0.009",
    ),
    "distance": ("- - - - - - 0.000 0.000 0.000", "- - - - - - 0.000 0.000 0.000"),
    "gdp_growth": ("- - - - - - - 0.163*** 0.200***", "- - - - - - - 0.003 0.003"),
    "jet_fuel_price": ("- - - - - - - - 0.010***", "- - - - - - - - 0.000"),
    "Intercept": (
        "5.210*** 5.079*** 5.095*** 5.365*** 5.291*** 5.370*** 5.340*** 5.335*** 3.076***",
        "0.136 0.176 0.050 0.023 0.065 0.051 0.061 0.061 0.039",
    ),
}
TABLE_5_1_FOOT: Mapping[str, str] = {
    "Route Fixed Effects": "No No Yes Yes Yes Yes Yes Yes Yes",
    "Carrier Fixed Effects": "No No No Yes Yes Yes Yes Yes Yes",
    "Time Fixed Effects": "No Yes Yes Yes Yes Yes Yes Yes Yes",
    "Observations": "182 182 182 182 182 182 182 182 182",
    "R2": "0.027 0.057 0.301 0.896 0.898 0.901 0.905 0.905 0.905",
}

# Table 5.3, page 29: Table 5.1 without the event quarter.
TABLE_5_3_TERMS: Mapping[str, _Term] = {
    "treatment_post": (
        "0.382*** 0.368*** 0.400*** 0.149*** 0.145*** 0.131*** 0.132*** 0.132*** 0.132***",
        "0.043 0.046 0.050 0.017 0.016 0.015 0.015 0.015 0.015",
    ),
    "post": ("-0.122*** - - - - - - - -", "0.040 - - - - - - - -"),
    "treatment": ("-0.176 -0.168 - - - - - - -", "0.173 0.176 - - - - - - -"),
    "log_passengers": (
        "- - - - 0.005* -0.007*** -0.021*** -0.021*** -0.021***",
        "- - - - 0.003 0.003 0.008 0.008 0.008",
    ),
    "supply_passengers": (
        "- - - - - 0.000** 0.000** 0.000** 0.000**",
        "- - - - - 0.000 0.000 0.000 0.000",
    ),
    "distance": ("- - - - - - 0.000* 0.000* 0.000*", "- - - - - - 0.000 0.000 0.000"),
    "gdp_growth": ("- - - - - - - 0.171*** 0.190***", "- - - - - - - 0.003 0.003"),
    "jet_fuel_price": ("- - - - - - - - 0.010***", "- - - - - - - - 0.000"),
    "Intercept": (
        "5.210*** 5.079*** 5.119*** 5.398*** 5.364*** 5.435*** 5.408*** 5.402*** 2.951***",
        "0.136 0.176 0.047 0.034 0.053 0.026 0.034 0.034 0.041",
    ),
}
TABLE_5_3_FOOT: Mapping[str, str] = {
    "Route Fixed Effects": "No No Yes Yes Yes Yes Yes Yes Yes",
    "Carrier Fixed Effects": "No No No Yes Yes Yes Yes Yes Yes",
    "Time Fixed Effects": "No Yes Yes Yes Yes Yes Yes Yes Yes",
    "Observations": "160 160 160 160 160 160 160 160 160",
    "R2": "0.060 0.094 0.367 0.902 0.902 0.905 0.908 0.908 0.908",
    "Adjusted R2": "0.042 0.039 0.301 0.887 0.887 0.889 0.891 0.891 0.891",
}

# Table 5.2, page 28: event quarters counted from 2022Q3, as coefficient, error, t-stat.
TABLE_5_2_EVENTS: Mapping[int, tuple[str, str, str]] = {
    -3: ("-0.1261", "0.1653", "-0.76"),
    -2: ("-0.0591", "0.1138", "-0.52"),
    -1: ("0.0394", "0.0516", "0.76"),
    1: ("-0.1205", "0.1158", "-1.04"),
    2: ("0.2449***", "0.0405", "6.05"),
    3: ("0.2735***", "0.0684", "4.00"),
    4: ("0.2508**", "0.1204", "2.08"),
    5: ("0.3220***", "0.1090", "2.95"),
}
TABLE_5_2_CONTROLS: Mapping[str, tuple[str, str, str]] = {
    "log_passengers": ("-0.0927***", "0.0277", "-3.35"),
    "supply_passengers": ("3.47e-05***", "1.29e-05", "2.70"),
    "distance": ("5.90e-05", "6.69e-05", "0.88"),
}
TABLE_5_2_FOOT: Mapping[str, str] = {
    "Observations": "182",
    "R-squared (Within)": "0.142",
    "Entity FE": "Yes",
    "Time FE": "Yes",
}
