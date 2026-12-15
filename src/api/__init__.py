"""Thin HTTP adapter over the existing compliance backend.

Nothing in this package decides anything about a circular. It starts the existing
``scripts.run_pipeline.run_end_to_end`` in a worker process, reads the artefacts and the
C6 audit log that the backend writes, and turns them into plain-language read models.
"""
