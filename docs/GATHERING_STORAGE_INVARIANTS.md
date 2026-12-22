# Gathering storage invariants

The gathering layer keeps logical legacy paths so filename and date selection,
source counts, and command arguments retain their original meaning. A managed
source is sought in validated Parquet first, then imported from a local ZIP, then
fetched from BTS. Conversion leaves a supplied ZIP in place. Before publishing
a source generation, conversion rereads the original stream and compares every
field, row, and row-group count with the new Parquet. A waiting writer rechecks
for an existing generation after acquiring the source lock.

The 5 GiB free-space reserve applies to managed temporary downloads and builds.
Conversion estimates room for twice the expanded text plus Parquet footer
overhead; an existing source size is a download preflight hint, and the stream
is checked again because the provider's response can differ. Typed projection
creation reserves room for the temporary CSV, physical copies, encoding, and
footers. It compares the parsed pandas frame with the typed Parquet reread
before using or publishing that projection. The CSV projection is temporary.
When a requested column set is empty, the reader yields an empty frame, matching
the original pandas `usecols=[]` behavior.

The lock order is lifecycle lease, global builder lock, then per-view lock.
Cache hits need no global builder lock. Eviction skips occupied view locks, and
readers share a view lock once preparation finishes. Oversize or pinned typed
views use temporary staging and do not increase the persistent 256 MiB budget.
An ephemeral view owns its staging directory and needs only the lifecycle lease
while its iterator is open.

Per-source summaries reuse only managed immutable generations with representable
settings and schemas. Settings identities preserve types; unknown values are not
guessed. The consumer still discovers its sources and performs public validation
and final exports. A source refresh during calculation prevents the older result
from being stored under the new generation. The producer lock is separate from
the view pin; calculation does not hold the global builder lock. Existing typed
views stay available, while new projections made only for summary production
use temporary storage so compact summaries and unsummarized consumers retain
capacity.

Summary Parquet retains pandas index and period metadata. Stored dtypes include
the object/string distinction. A round-trip check also distinguishes object
null kinds that pandas frame equality alone may consider equal. Corrupt cache
entries are misses; only known disposable views are removed, never unexpected
files or symlinks. A failed round trip, unsupported schema, or insufficient
capacity leaves the original computed value in use without persistent reuse.

Retention is invoked under the builder lock or an exclusive maintenance lease.
Compact summaries have priority over typed inputs, with least-recently-used
ordering within each class. Typed-input admission preserves summaries and uses
staging when capacity is insufficient; explicit maintenance and summary
admission can evict either class. An active reader's lock takes precedence.
Maintenance can remove rebuildable views and abandoned staging, but never
prunes source generations. Lock files remain to preserve their `flock` inodes.
Operational metadata is bounded and separate from research diagnostics.

Storage accounting visits regular files once, without following symlinks, and
offline verification reads retained source hashes. Recovery selects only an
explicit, fully verified, compatible source generation. It never guesses an
older revision or fetches a replacement; a supplied local ZIP must agree with
the selected revision.
