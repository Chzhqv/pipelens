"""Recorded runs (walkthrough stage 2): run the project once and record which of its functions were called.

This is the only place outside "Make runnable" code nodes that starts project code, and only through
`POST /api/imports/{id}/recordings` with `confirm_runs_code: true`. The importer never runs anything.
"""
