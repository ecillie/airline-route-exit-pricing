"""Per-source cleaners: one period of ingested data under one snake_case vocabulary.

Each column is the BTS name in snake_case (lowercased; a CamelCase name is split into words
first, so ``OriginAirportID`` is ``origin_airport_id``), except where a source's cleaner renames it
so that ``carrier`` means the same thing everywhere:

- T-100 ``UNIQUE_CARRIER`` -> ``carrier``
- T-100 ``UNIQUE_CARRIER_NAME`` -> ``carrier_name``
- T-100 ``CARRIER`` -> ``bts_carrier``
- T-100 ``CARRIER_NAME`` -> ``bts_carrier_name``
- DB1B ``TkCarrier`` -> ``carrier``
- DB1B ``OpCarrier`` -> ``operating_carrier``
- DB1B ``RPCarrier`` -> ``reporting_carrier``

Cleaners read ingested files only: they write nothing and keep every row.
"""
