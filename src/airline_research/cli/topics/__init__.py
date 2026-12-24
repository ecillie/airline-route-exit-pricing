"""Per-topic command options, one module per topic, found by name.

``<stage>_<topic>`` (hyphens written as underscores) holds one topic's options and ``<stage>``
the options shared by every topic of a stage. Each exposes ``add_arguments(parser)`` and
``run(args)``.

A topic's own ``run`` is used when it has a module. Otherwise the stage module's ``run`` is,
and without either the stage's ``run_all``.
"""
