import re


PHONE_REGEX = re.compile(r"^\+?[0-9]{10,15}$")


def normalize_phone(value: str) -> str:
    cleaned = value.replace(" ", "").replace("-", "")
    return cleaned


def is_valid_phone(value: str) -> bool:
    return bool(PHONE_REGEX.match(value))
