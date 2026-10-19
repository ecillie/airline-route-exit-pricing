"""Resolve airport identities and build the BTS location dimension."""

import pandas as pd

from .master_download import BTS_FORM_URL

BTS_MASTER_URL = f"{BTS_FORM_URL}?gnoyr_VQ=FLL"


def _latest_master(master: pd.DataFrame) -> pd.DataFrame:
    latest = master[master["AIRPORT_IS_LATEST"].eq(1)].copy()
    fallback = (
        master.sort_values("AIRPORT_SEQ_ID")
        .dropna(subset=["AIRPORT_ID"])
        .drop_duplicates("AIRPORT_ID", keep="last")
    )
    missing_ids = fallback[~fallback["AIRPORT_ID"].isin(latest["AIRPORT_ID"])]
    latest = pd.concat([latest, missing_ids], ignore_index=True)
    return (
        latest.sort_values("AIRPORT_SEQ_ID")
        .drop_duplicates("AIRPORT_ID", keep="last")
        .reset_index(drop=True)
    )


def _unique_code_map(latest: pd.DataFrame) -> dict[str, int]:
    candidates = latest.dropna(subset=["AIRPORT", "AIRPORT_ID"])
    return {
        str(code): int(ids.iloc[0])
        for code, ids in candidates.groupby("AIRPORT", observed=True)["AIRPORT_ID"]
        if ids.nunique() == 1
    }


def _join_values(values: pd.Series) -> object:
    clean = sorted(
        {
            str(value).strip()
            for value in values.dropna()
            if str(value).strip() not in ("", "<NA>")
        }
    )
    return "|".join(clean) if clean else pd.NA


def _join_integer_values(values: pd.Series) -> object:
    clean = sorted({int(value) for value in values.dropna()})
    return "|".join(str(value) for value in clean) if clean else pd.NA


def airport_key_from_id(value: int | float) -> object:
    return f"id:{int(value)}" if pd.notna(value) else pd.NA


def build_airport_dimension(
    observed: pd.DataFrame, master: pd.DataFrame, *, retrieved_at: str
) -> pd.DataFrame:
    latest = _latest_master(master)
    code_map = _unique_code_map(latest)
    observed = observed.copy()
    resolved_from_code = observed["input_airport_code"].map(code_map).astype("Int64")
    observed["resolved_airport_id"] = observed["input_airport_id"].fillna(
        resolved_from_code
    )
    observed["airport_key"] = observed["resolved_airport_id"].map(airport_key_from_id)
    missing_key = observed["airport_key"].isna()
    observed.loc[missing_key, "airport_key"] = "code:" + observed.loc[
        missing_key, "input_airport_code"
    ].astype("string")

    summary_rows: list[dict[str, object]] = []
    for key, group in observed.groupby("airport_key", observed=True, sort=True):
        resolved_id = group["resolved_airport_id"].dropna()
        airport_id = int(resolved_id.iloc[0]) if not resolved_id.empty else pd.NA
        years = group["year"].dropna()
        summary_rows.append(
            {
                "airport_key": key,
                "AIRPORT_ID": airport_id,
                "input_airport_codes": _join_values(group["input_airport_code"]),
                "input_airport_seq_ids": _join_integer_values(
                    group["input_airport_seq_id"]
                ),
                "input_city_market_ids": _join_integer_values(
                    group["input_city_market_id"]
                ),
                "input_city_names": _join_values(group["input_city_name"]),
                "input_state_codes": _join_values(group["input_state_code"]),
                "input_country_codes": _join_values(group["input_country_code"]),
                "first_year_observed": int(years.min()) if not years.empty else pd.NA,
                "last_year_observed": int(years.max()) if not years.empty else pd.NA,
                "source_datasets": _join_values(group["source_dataset"]),
                "source_files": _join_values(group["source_file"]),
                "source_record_count": int(group["source_record_count"].sum()),
                "location_match_method": (
                    "bts_airport_id"
                    if group["input_airport_id"].notna().any()
                    else (
                        "unique_airport_code"
                        if pd.notna(airport_id)
                        else "unmatched_code"
                    )
                ),
            }
        )

    summary = pd.DataFrame(summary_rows)
    result = summary.merge(
        latest,
        on="AIRPORT_ID",
        how="left",
        validate="many_to_one",
        indicator=True,
    )
    result["airport_code"] = result["AIRPORT"].fillna(
        result["input_airport_codes"].str.split("|").str[0]
    )
    valid_coordinates = result["LATITUDE"].between(-90, 90, inclusive="both") & result[
        "LONGITUDE"
    ].between(-180, 180, inclusive="both")
    result["location_status"] = "matched_missing_coordinates"
    result.loc[result["_merge"].eq("left_only"), "location_status"] = "unmatched"
    result.loc[valid_coordinates, "location_status"] = "matched"
    result["coordinate_source"] = "BTS Master Coordinate"
    result["coordinate_source_url"] = BTS_MASTER_URL
    result["source_retrieved_at_utc"] = retrieved_at

    renamed = result.drop(columns="_merge").rename(
        columns={
            "AIRPORT_ID": "bts_airport_id",
            "AIRPORT_SEQ_ID": "bts_airport_seq_id",
            "DISPLAY_AIRPORT_NAME": "airport_name",
            "DISPLAY_AIRPORT_CITY_NAME_FULL": "airport_city_name",
            "AIRPORT_WAC": "world_area_code",
            "AIRPORT_COUNTRY_NAME": "country_name",
            "AIRPORT_COUNTRY_CODE_ISO": "country_iso",
            "AIRPORT_STATE_NAME": "state_name",
            "AIRPORT_STATE_CODE": "state_code",
            "AIRPORT_STATE_FIPS": "state_fips",
            "CITY_MARKET_ID": "bts_city_market_id",
            "DISPLAY_CITY_MARKET_NAME_FULL": "city_market_name",
            "LATITUDE": "latitude",
            "LONGITUDE": "longitude",
            "UTC_LOCAL_TIME_VARIATION": "utc_offset",
            "AIRPORT_START_DATE": "airport_start_date",
            "AIRPORT_THRU_DATE": "airport_end_date",
            "AIRPORT_IS_CLOSED": "is_closed",
            "AIRPORT_IS_LATEST": "is_latest",
        }
    )
    columns = [
        "bts_airport_id",
        "bts_airport_seq_id",
        "airport_code",
        "airport_name",
        "airport_city_name",
        "bts_city_market_id",
        "city_market_name",
        "state_code",
        "state_name",
        "state_fips",
        "country_iso",
        "country_name",
        "world_area_code",
        "latitude",
        "longitude",
        "utc_offset",
        "airport_start_date",
        "airport_end_date",
        "is_closed",
        "is_latest",
        "location_match_method",
        "location_status",
        "input_airport_codes",
        "input_airport_seq_ids",
        "input_city_market_ids",
        "input_city_names",
        "input_state_codes",
        "input_country_codes",
        "first_year_observed",
        "last_year_observed",
        "source_datasets",
        "source_files",
        "source_record_count",
        "coordinate_source",
        "coordinate_source_url",
        "source_retrieved_at_utc",
    ]
    return (
        renamed[columns]
        .sort_values(["location_status", "airport_code"], na_position="last")
        .reset_index(drop=True)
    )
