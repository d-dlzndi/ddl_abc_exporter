"""DDL Abc Exporter: batch Alembic export for Maya 2025 and standalone."""

__version__ = "0.1.0"


def show():
    """Open the exporter inside Maya."""
    from .window import show as show_window
    return show_window()
