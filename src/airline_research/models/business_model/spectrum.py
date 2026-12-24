"""Definitions for the Lohmann-Koo airline business-model spectrum."""

from types import MappingProxyType

from ...cleaning.business_model import METRIC_SPECS

INDEX_NAMES = (
    "revenue",
    "connectivity",
    "convenience",
    "comfort",
    "aircraft",
    "labor",
)


METRIC_BY_NAME = MappingProxyType({metric.name: metric for metric in METRIC_SPECS})
METRICS_BY_INDEX = MappingProxyType(
    {
        index: tuple(metric.name for metric in METRIC_SPECS if metric.index == index)
        for index in INDEX_NAMES
    }
)
