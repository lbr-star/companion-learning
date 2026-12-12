"""Helpers shared by spreadsheet/CSV export views."""

_FORMULA_PREFIXES = {'=', '+', '-', '@', '\t', '\r'}


def safe_cell(value):
    """Neutralize spreadsheet formula injection for user-controllable text.

    Excel/Sheets treat a leading ``=``, ``+``, ``-``, ``@``, tab or carriage
    return as a formula or command. Prefixing with a single quote forces the
    cell to be read as literal text without changing the visible value.
    """
    if isinstance(value, str) and value[:1] in _FORMULA_PREFIXES:
        return "'" + value
    return value


def safe_row(values):
    return [safe_cell(value) for value in values]
