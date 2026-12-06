"""video-understanding: turn educational videos + transcripts + slides into a learning package.

Layer B (deterministic local processing) lives in adapters/processing/storage.
Layer C (AI analysis) is performed by Claude Code itself; this package only defines
the data contracts (analysis/schemas.py) and validates what Claude writes.
Layer D (outputs) lives in learning/ and output/.
"""
__version__ = "1.0.0"
