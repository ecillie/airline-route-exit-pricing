"""Internal shapes for the gathering lifecycle."""

from contextlib import AbstractContextManager
from typing import Literal, NotRequired, TypedDict, cast

from pydantic import BaseModel, ConfigDict, Field


class LeaseRecord(TypedDict):
    count: int
    lock: AbstractContextManager[object]
    pid: int


class PreparedSummary(TypedDict):
    name: str
    path: str
    bytes: int


class SourceMember(TypedDict):
    file: str
    bytes: int
    mtime_ns: int
    sha256: str
    rows: int
    columns: list[str]


class SourceManifest(TypedDict):
    version: int
    source_path: str
    source_bytes: NotRequired[int]
    source_verified: bool
    source_sha256: str
    logical_source_sha256: NotRequired[str | None]
    members: list[SourceMember]


class CurrentPointer(TypedDict):
    generation: str
    source_path: str


class ViewPart(TypedDict):
    file: str
    rows: int
    dtypes: dict[str, str]
    sha256: str


class ViewManifest(TypedDict):
    view_key: str
    source_sha256: str
    parts: list[ViewPart]


class SummaryPart(TypedDict):
    file: str
    rows: int
    dtypes: dict[str, str]
    object_nulls: dict[str, dict[str, str]]
    sha256: str


class SummaryManifest(TypedDict):
    summary_identity: dict[str, object]
    parts: list[SummaryPart]
    value: dict[str, object]


class OperationRecord(TypedDict):
    max_temporary_peak_bytes: NotRequired[int]
    last_finished_ns: NotRequired[int | None]
    last_temporary_peak_bytes: NotRequired[int | None]
    last_preflight_additional_bytes: NotRequired[int | None]


class SourceMemberModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow", frozen=True)

    file: str
    bytes: int
    mtime_ns: int
    sha256: str
    rows: int
    columns: list[str]


class SourceManifestModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow", frozen=True)

    version: int
    source_path: str
    source_verified: bool
    source_sha256: str
    logical_source_sha256: str | None = None
    members: list[SourceMemberModel]


class CurrentPointerModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow", frozen=True)

    generation: str
    source_path: str


class ViewPartModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow", frozen=True)

    file: str
    rows: int
    dtypes: dict[str, str]
    sha256: str


class ViewManifestModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow", frozen=True)

    view_key: str
    source_sha256: str
    parts: list[ViewPartModel]


class SummaryReaderModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow", frozen=True)

    version: int
    pandas: str
    arrow: str
    numpy: str
    pydantic: str
    reader_code: str


class SummaryIdentityModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow", frozen=True)

    summary_version: int
    name: str
    settings: list[object]
    source_sha256: str
    code: str
    reader: SummaryReaderModel


class SummaryPartModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow", frozen=True)

    file: str
    rows: int
    dtypes: dict[str, str]
    object_nulls: dict[str, dict[str, Literal["NA", "None", "NaT", "nan"]]]
    sha256: str


class SummaryManifestModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow", frozen=True)

    summary_identity: SummaryIdentityModel
    parts: list[SummaryPartModel]
    value: dict[str, object]


class SummaryFrameModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow", frozen=True)

    frame: int


class SummaryTupleModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow", frozen=True)

    items: list[object] = Field(alias="tuple")


class SummaryListModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow", frozen=True)

    items: list[object] = Field(alias="list")


class SummaryScalarModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow", frozen=True)

    scalar: int | str | float | bool | None


class ReaderViewPolicyModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow", frozen=True)

    version: int | float | bool
    view_budget_bytes: int = Field(ge=0)


class OperationRecordModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow", frozen=True)

    max_temporary_peak_bytes: int = 0
    last_finished_ns: int | None = None
    last_temporary_peak_bytes: int | None = None
    last_preflight_additional_bytes: int | None = None


def validate_summary_value(value: object, part_count: int) -> None:
    if not isinstance(value, dict):
        raise ValueError("Invalid summary value")
    if "frame" in value:
        if SummaryFrameModel.model_validate(value).frame not in range(part_count):
            raise ValueError("Invalid summary frame reference")
        return
    if "tuple" in value:
        for item in SummaryTupleModel.model_validate(value).items:
            validate_summary_value(item, part_count)
        return
    if "list" in value:
        for item in SummaryListModel.model_validate(value).items:
            validate_summary_value(item, part_count)
        return
    SummaryScalarModel.model_validate(value)


def parse_source_manifest(value: object) -> SourceManifest:
    SourceManifestModel.model_validate(value)
    return cast(SourceManifest, value)


def parse_current_pointer(value: object) -> CurrentPointer:
    CurrentPointerModel.model_validate(value)
    return cast(CurrentPointer, value)


def parse_view_manifest(value: object) -> ViewManifest:
    ViewManifestModel.model_validate(value)
    return cast(ViewManifest, value)


def parse_summary_manifest(value: object) -> SummaryManifest:
    manifest = SummaryManifestModel.model_validate(value)
    validate_summary_value(manifest.value, len(manifest.parts))
    return cast(SummaryManifest, value)


def parse_reader_view_policy(value: object) -> int:
    policy = ReaderViewPolicyModel.model_validate(value)
    if policy.version != 1:
        raise ValueError("Invalid reader-view policy version")
    return policy.view_budget_bytes


def parse_operation_records(value: object) -> dict[str, OperationRecord]:
    if not isinstance(value, dict):
        raise ValueError("Invalid operational records")
    records: dict[str, OperationRecord] = {}
    for kind, record in value.items():
        if not isinstance(kind, str):
            continue
        try:
            OperationRecordModel.model_validate(record)
        except ValueError:
            continue
        records[kind] = cast(OperationRecord, record)
    return records
