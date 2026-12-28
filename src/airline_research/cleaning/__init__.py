"""Per-source cleaners: one period of ingested data under one snake_case vocabulary.

Each column is the BTS name in snake_case (lowercased; a CamelCase name is split into words
first, so ``OriginAirportID`` is ``origin_airport_id``), except where a source's cleaner renames it
so that one name means the same thing everywhere:

- T-100, P-12, P-6, P-10 and B-43 ``UNIQUE_CARRIER`` -> ``carrier``
- T-100, P-12, P-6, P-10 and B-43 ``UNIQUE_CARRIER_NAME`` -> ``carrier_name``
- T-100 ``CARRIER`` -> ``bts_carrier``
- T-100 ``CARRIER_NAME`` -> ``bts_carrier_name``
- DB1B ``TkCarrier`` -> ``carrier``
- DB1B ``OpCarrier`` -> ``operating_carrier``
- DB1B ``RPCarrier`` -> ``reporting_carrier``
- DB1B ``OriginState`` -> ``origin_state_abr``, as in T-100
- DB1B ``OriginStateName`` -> ``origin_state_nm``, as in T-100
- DB1B ``DestState`` -> ``dest_state_abr``, as in T-100
- DB1B ``DestStateName`` -> ``dest_state_nm``, as in T-100
- On-Time ``Marketing_Airline_Network`` -> ``marketing_carrier``
- On-Time ``Operating_Airline`` -> ``operating_carrier``
- On-Time ``DepDelayMinutes`` -> ``dep_delay_new``
- On-Time ``ArrDelayMinutes`` -> ``arr_delay_new``

Cleaners read ingested files only: they write nothing and keep every row. On-Time comes from a
given folder, or from a temporary copy of the months published in the shared volume.
"""
