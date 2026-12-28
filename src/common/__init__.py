"""What every ats-strike pipeline and :mod:`shared` are built on, and nothing about HTTP.

A library, as the pipelines are: it takes its inputs in memory and returns its
outputs, reads no configuration but the files it is handed, and writes nothing
outside the scratch directory it is handed.

- ``models`` — one long-lived chat model per role, from the ``models.toml`` a
  pipeline passes in.
- ``observability`` — what a run says about itself (every log line, every
  model call) and where it goes: :class:`Run`, set up by the caller.
- ``pipeline`` — :class:`Pipeline`, the base class of every pipeline: write a CV,
  render one.
- ``sink`` — :class:`Sink`, the base class of what a pipeline reports to, and the
  :class:`Output` it is handed.
- ``files`` — a request's files and settings, read.
- ``defaults`` — :class:`Defaults`: a package's shipped files, or a deployment's
  copies of them.
- ``errors`` — the failures a pipeline raises, each with a kind and a stage.
- ``parsing`` — a rejected reply, logged short.
- ``highlight`` — :class:`Highlighter`: a CV's keywords marked bold, its
  stacks italic, with the prompt the calling pipeline ships.
- ``cv_renderer`` — structured CV data in, a compiled PDF out, in a sandbox.

It ships no prompt: each package brings its own.
"""
