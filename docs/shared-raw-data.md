# Shared raw data format

This is the format of the raw BTS data that `airline-route-exit-pricing` and
`flight-delay-prediction` share. Both repositories follow this document.

- `airline-route-exit-pricing` is the only writer.
- `flight-delay-prediction` only reads.

## Location and layout

The data lives in the Databricks volume `workspace.raw.bts`. Each month of
On-Time data is one Parquet file, compressed with zstd, with its record beside
it:

```text
on_time/
  year=YYYY/
    month=MM/
      data.parquet
      record.json
```

`MM` has two digits, for example `month=08`.

This repository's `ingest` publishes the months from 2021-01 to the newest one
BTS has published, one at a time. It skips a month that is already in the volume
unless it is run with `--force`, so a later BTS revision is not picked up on its
own.

## Other sources

This repository also saves its other sources in the volume, one folder per
period:

```text
<source>/
  period=<p>/
    data.parquet
    record.json
```

`<source>` is the source's folder name under `data/raw/`, such as `db1b`. `<p>`
is the period as the source names it: a year (`2023`) or a quarter (`2023Q1`),
and for the one-file sources `master` (`airports`), `gdp`, `jet_fuel` or
`airport_cbd_distances` (`custom`).

## Publishing and reading

- The writer writes `record.json` last, after reading `data.parquet` back and
  checking it. A period without `record.json` is not published.
- A reader must reject data whose SHA-256 differs from the `sha256` in its
  record.

## record.json

`record.json` is one JSON object that describes the `data.parquet` beside it.
Its fields are those of `PeriodRecord` in
[`ingestion/common/manifest.py`](../src/airline_research/ingestion/common/manifest.py).

| Field | Type | Holds |
| --- | --- | --- |
| `period` | string | The month, as `YYYY-MM`; for other sources, `<p>` above |
| `file` | string | The data file's name, `data.parquet` |
| `rows` | integer | The number of rows in the data file |
| `sha256` | string | SHA-256 of the data file, in hex |
| `url` | string | The URL the data was downloaded from; for `custom`, the CSV's file name |
| `downloaded_at` | string | When it was downloaded, in UTC, ISO 8601 to the second, such as `2024-11-02T14:03:05+00:00` |
| `source_sha256` | string | SHA-256 of the downloaded zip or response, or of the CSV for `custom`, in hex. It may be empty for files downloaded before these hashes were recorded |

## Source

The source is the BTS Marketing Carrier On-Time Performance monthly zip:

```text
https://www.transtats.bts.gov/PREZIP/On_Time_Marketing_Carrier_On_Time_Performance_Beginning_January_2018_{year}_{month}.zip
```

`{month}` has no leading zero. December 2023 is the one known exception: its
name has parentheses, `..._(Beginning_January_2018)_2023_12.zip`. This follows
`create_archive_url` in `flight-delay-prediction`.

The zip holds one CSV and a `readme.html` that defines the columns.

## Columns

`data.parquet` has all 119 columns of the CSV, in the file's order, with the
file's names. The writer changes the header in two ways:

- Spaces around a name are stripped. The August 2024 file has
  `Operating_Airline ` with a trailing space.
- The trailing column with no name is dropped. A comma at the end of every row
  creates it.

The names and types are `MARKETING_SCHEMA` in
[`ingestion/on_time/schema.py`](../src/airline_research/ingestion/on_time/schema.py).

**int64 (25):**
`Year`, `Quarter`, `Month`, `DayofMonth`, `DayOfWeek`,
`DOT_ID_Marketing_Airline`, `Flight_Number_Marketing_Airline`,
`DOT_ID_Originally_Scheduled_Code_Share_Airline`,
`Flight_Num_Originally_Scheduled_Code_Share_Airline`,
`DOT_ID_Operating_Airline`, `Flight_Number_Operating_Airline`,
`OriginAirportID`, `OriginAirportSeqID`, `OriginCityMarketID`,
`OriginStateFips`, `OriginWac`, `DestAirportID`, `DestAirportSeqID`,
`DestCityMarketID`, `DestStateFips`, `DestWac`, `CRSDepTime`, `CRSArrTime`,
`DistanceGroup`, `DivAirportLandings`.

**string (31):**
`FlightDate`, `Marketing_Airline_Network`,
`Operated_or_Branded_Code_Share_Partners`, `IATA_Code_Marketing_Airline`,
`Originally_Scheduled_Code_Share_Airline`,
`IATA_Code_Originally_Scheduled_Code_Share_Airline`, `Operating_Airline`,
`IATA_Code_Operating_Airline`, `Tail_Number`, `Origin`, `OriginCityName`,
`OriginState`, `OriginStateName`, `Dest`, `DestCityName`, `DestState`,
`DestStateName`, `DepTimeBlk`, `ArrTimeBlk`, `CancellationCode`,
`Div1Airport`, `Div1TailNum`, `Div2Airport`, `Div2TailNum`, `Div3Airport`,
`Div3TailNum`, `Div4Airport`, `Div4TailNum`, `Div5Airport`, `Div5TailNum`,
`Duplicate`.

**float64 (63):** every other column:
`DepTime`, `DepDelay`, `DepDelayMinutes`, `DepDel15`, `DepartureDelayGroups`,
`TaxiOut`, `WheelsOff`, `WheelsOn`, `TaxiIn`, `ArrTime`, `ArrDelay`,
`ArrDelayMinutes`, `ArrDel15`, `ArrivalDelayGroups`, `Cancelled`, `Diverted`,
`CRSElapsedTime`, `ActualElapsedTime`, `AirTime`, `Flights`, `Distance`,
`CarrierDelay`, `WeatherDelay`, `NASDelay`, `SecurityDelay`,
`LateAircraftDelay`, `FirstDepTime`, `TotalAddGTime`, `LongestAddGTime`,
`DivReachedDest`, `DivActualElapsedTime`, `DivArrDelay`, `DivDistance`,
`Div1AirportID`, `Div1AirportSeqID`, `Div1WheelsOn`, `Div1TotalGTime`,
`Div1LongestGTime`, `Div1WheelsOff`, `Div2AirportID`, `Div2AirportSeqID`,
`Div2WheelsOn`, `Div2TotalGTime`, `Div2LongestGTime`, `Div2WheelsOff`,
`Div3AirportID`, `Div3AirportSeqID`, `Div3WheelsOn`, `Div3TotalGTime`,
`Div3LongestGTime`, `Div3WheelsOff`, `Div4AirportID`, `Div4AirportSeqID`,
`Div4WheelsOn`, `Div4TotalGTime`, `Div4LongestGTime`, `Div4WheelsOff`,
`Div5AirportID`, `Div5AirportSeqID`, `Div5WheelsOn`, `Div5TotalGTime`,
`Div5LongestGTime`, `Div5WheelsOff`.

## Reporting_Airline columns in flight-delay-prediction

`flight-delay-prediction` uses four columns of the BTS Reporting Carrier file
that the shared file does not have. It derives each one from its
`Operating_Airline` equivalent:

| Column it needs | Derived from |
| --- | --- |
| `Reporting_Airline` | `Operating_Airline` |
| `DOT_ID_Reporting_Airline` | `DOT_ID_Operating_Airline` |
| `IATA_CODE_Reporting_Airline` | `IATA_Code_Operating_Airline` |
| `Flight_Number_Reporting_Airline` | `Flight_Number_Operating_Airline` |

The values are filled for operating airlines that filed with BTS as reporting
carriers that year. For every other airline all four are left empty.

## The 12 columns this repository uses

The cleaners here read 12 On-Time columns under these names:

| Cleaned name | Shared file | Cleaned type | Type in shared file |
| --- | --- | --- | --- |
| `year` | `Year` | int32 | int64 |
| `month` | `Month` | int32 | int64 |
| `marketing_carrier` | `Marketing_Airline_Network` | string | string |
| `operating_carrier` | `Operating_Airline` | string | string |
| `origin` | `Origin` | string | string |
| `dest` | `Dest` | string | string |
| `dep_delay_new` | `DepDelayMinutes` | float64 | float64 |
| `dep_del15` | `DepDel15` | float64 | float64 |
| `arr_delay_new` | `ArrDelayMinutes` | float64 | float64 |
| `arr_del15` | `ArrDel15` | float64 | float64 |
| `cancelled` | `Cancelled` | float64 | float64 |
| `diverted` | `Diverted` | float64 | float64 |

`dep_delay_new` and `arr_delay_new` count an early flight as zero, so they are
`DepDelayMinutes` and `ArrDelayMinutes`, not the signed `DepDelay` and
`ArrDelay`.

`Marketing_Airline_Network` and `Operating_Airline` are the unique carrier codes,
as the file's `readme.html` defines them. They stay unique across years, while an
IATA code can be reused by different carriers.

### Measured comparison

The web-form download of August 2024 was compared with the full file for the
same month. The web-form download was made on 2026-12-28 UTC. The full file's
CSV is dated 2024-10-21 inside its zip, and its zip has SHA-256
`1ca5f66b20a55ab993e10f51ce8c652abd4f56336dc77e8c6b6e86e7c33c6b8e`.

The web form gave no row key, so rows cannot be paired one to one. The
comparison counts each distinct 12-value row on both sides, with empty values
kept as empty.

| Measure | Web form | Full file |
| --- | --- | --- |
| Rows | 660,639 | 660,639 |
| Distinct 12-value rows | 290,938 | 290,938 |
| Rows with no match on the other side | 0 | 0 |
| Empty `DEP_DELAY_NEW` and `DEP_DEL15`, each | 12,756 | 12,756 |
| Empty `ARR_DELAY_NEW` and `ARR_DEL15`, each | 15,608 | 15,608 |

There is no difference in any column. For comparison, the signed delay columns
do not match: 366,074 values differ with `DepDelay` in place of
`DepDelayMinutes`, and 385,357 with `ArrDelay` in place of `ArrDelayMinutes`.

The data cannot choose between the two carrier code columns in this month:
`Marketing_Airline_Network` equals `IATA_Code_Marketing_Airline`, and
`Operating_Airline` equals `IATA_Code_Operating_Airline`, on all 660,639 rows.
The mapping follows the file's `readme.html`: `Marketing_Airline_Network` and
`Operating_Airline` are the unique carrier codes, which stay unique across
years, while an IATA code can be reused by different carriers.

These results cover August 2024 only.
