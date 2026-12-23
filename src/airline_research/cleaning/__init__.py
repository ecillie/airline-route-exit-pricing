"""Per-source cleaners: one period of ingested data under one snake_case vocabulary.

Each column is the BTS name lowercased, except where a source's cleaner renames it so that
``carrier`` means the same thing everywhere:

- ``UNIQUE_CARRIER`` -> ``carrier``
- ``UNIQUE_CARRIER_NAME`` -> ``carrier_name``
- ``CARRIER`` -> ``bts_carrier``
- ``CARRIER_NAME`` -> ``bts_carrier_name``

Cleaners read ingested files only: they write nothing and keep every row.
"""
