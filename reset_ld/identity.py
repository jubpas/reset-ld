"""Pure random generators for device identity values.

Only fields that ldconsole cannot randomize with `auto` live here:
manufacturer/model and phone number. IMEI/IMSI/SIM serial/Android ID/MAC
are handled by ldconsole's own `auto`.
"""
from __future__ import annotations

import random

DEVICES: list[tuple[str, str]] = [
    ("samsung", "SM-G973F"),
    ("samsung", "SM-G991B"),
    ("Xiaomi", "Redmi Note 8"),
    ("Xiaomi", "M2101K6G"),
    ("OPPO", "CPH1911"),
    ("vivo", "V2027"),
    ("asus", "ASUS_Z01QD"),
    ("google", "Pixel 4"),
    ("google", "Pixel 6"),
    ("HUAWEI", "ELE-L29"),
]


def random_device(rng: random.Random | None = None) -> tuple[str, str]:
    """Return a random (manufacturer, model) pair from DEVICES."""
    rng = rng or random.Random()
    return rng.choice(DEVICES)


def random_phone_number(rng: random.Random | None = None) -> str:
    """Return a plausible 10-digit Thai-style mobile number as a string."""
    rng = rng or random.Random()
    prefix = rng.choice(["06", "08", "09"])
    rest = "".join(str(rng.randint(0, 9)) for _ in range(8))
    return prefix + rest
