"""Alembic exporter for Maya 2025 and standalone PySide6."""


def show():
    """Open the exporter inside Maya."""
    from .window import show as show_window
    return show_window()
