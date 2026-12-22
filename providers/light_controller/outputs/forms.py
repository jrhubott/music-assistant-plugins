"""Helpers for the setup screens of outputs."""

from __future__ import annotations

from music_assistant_models.config_entries import ConfigEntry
from music_assistant_models.enums import ConfigEntryType


class FieldError(ValueError):
    """A value that makes no sense."""

    def __init__(self, field: str, message: str) -> None:
        """
        Initialize the error.

        :param field: The key of the form field.
        :param message: What is wrong with it.
        """
        super().__init__(message)
        self.field = field


def number(
    key: str, value: int, *, advanced: bool = False, translation_key: str | None = None
) -> ConfigEntry:
    """
    Return a field for a whole number.

    :param key: The key of the field.
    :param value: The number that is filled in.
    :param advanced: Show it only with the advanced settings.
    :param translation_key: The key of its texts, when that is another one.
    """
    return ConfigEntry(
        key=key,
        type=ConfigEntryType.INTEGER,
        value=value,
        advanced=advanced,
        translation_key=translation_key,
    )


def whole(value: object) -> int:
    """
    Return a number of a form.

    :param value: What the form returned.
    """
    return int(str(value))


def check_range(field: str, value: int, low: int, high: int) -> None:
    """
    Refuse a number that is out of range.

    :param field: The key of the form field, which also names it in the message.
    :param value: The number.
    :param low: The lowest that is allowed.
    :param high: The highest that is allowed.
    :raises FieldError: When it is out of range.
    """
    if not low <= value <= high:
        raise FieldError(field, f"The {field} must be {low} to {high}")
