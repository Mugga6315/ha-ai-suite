"""Whether a cover is a shade or may be a door."""

from typing import TypeGuard

from ..languages import pattern
from .decision import Candidate, Target
from .domains import SHADING

DOORS = pattern(lambda language: language.covers.doors)
SHADES = pattern(lambda language: language.covers.shades)


def is_a_shade(device: Candidate) -> bool:
    """Whether Home Assistant knows the cover as one that only shades."""
    return device.domain == "cover" and device.measures in SHADING


def may_be_a_door(target: Target) -> TypeGuard[Candidate]:
    """Whether the target is a cover that may close a way in: Home Assistant does not know it as a shade."""
    return isinstance(target, Candidate) and target.domain == "cover" and not is_a_shade(target)
