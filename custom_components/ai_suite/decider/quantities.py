"""The quantities a question may name, and the devices that measure them."""

import re

from ..languages import alternatives, pattern
from .decision import Candidate
from .domains import TEMPERATURE

# A question naming one of these quantities is answered only from a device that measures it: asked for the
# temperature of a room without a sensor, any other device there would give a made-up answer.
QUANTITIES = {
    "temperature": re.compile(
        rf"{alternatives(lambda language: language.reads.temperature)}"
        rf"|\b{alternatives(lambda language: language.reads.degrees)}\b",
        re.IGNORECASE,
    ),
    "humidity": pattern(lambda language: language.reads.humidity),
}
AIR_QUALITY = "air quality"
_AIR = pattern(lambda language: language.reads.air_quality)
# Home Assistant's sensor device classes for what is in the air.
_AIR_CLASSES = frozenset({
    "aqi", "carbon_dioxide", "carbon_monoxide", "nitrogen_dioxide", "nitrogen_monoxide", "nitrous_oxide", "ozone", "pm1",
    "pm10", "pm25", "pm4", "sulphur_dioxide", "volatile_organic_compounds", "volatile_organic_compounds_parts",
})


def quantities_in(text: str) -> list[str]:
    """The quantities the question names; the air's quality only without another, which is then what is asked of it."""
    named = [quantity for quantity, words in QUANTITIES.items() if words.search(text)]
    return named or ([AIR_QUALITY] if _AIR.search(text) else [])


def quantity_in(text: str) -> str | None:
    """The one quantity the question names; None for none or several."""
    named = quantities_in(text)
    return named[0] if len(named) == 1 else None


def measures(device: Candidate, quantity: str) -> bool:
    """Whether the device's reading holds the quantity."""
    if quantity == "temperature" and device.domain in TEMPERATURE:
        return True
    if quantity == AIR_QUALITY:
        # A sensor of its own making may have no device class; its name then tells.
        named = any(_AIR.search(name) for name in (device.name, *device.aliases))
        return named or (device.measures or "").split(" ")[0] in _AIR_CLASSES
    return quantity in (device.measures or "")
