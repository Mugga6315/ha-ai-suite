"""Learned rules that say much the same, as a proposal for the user: nothing is merged by it."""

from collections import Counter
from itertools import combinations
from math import log
import re

MOST_RULES = 200  # beyond, comparing them takes seconds
ALIKE = 0.25  # of two rules' words, weighted by how rare they are; a wrong group costs the user a glance


def similar_rules(rules: list[str]) -> list[list[str]]:
    """The groups of two or more similar rules, the largest first, each in the order given."""
    if len(rules) > MOST_RULES:
        return []
    words = [set(re.findall(r"\w+", rule.casefold())) for rule in rules]
    in_rules = Counter(word for found in words for word in found)
    # A word most rules hold ("for", "the") says nothing about their being alike.
    weight = {word: log((len(rules) + 1) / count) for word, count in in_rules.items()}

    def alike(one: int, other: int) -> float:
        every = sum(weight[word] for word in words[one] | words[other])
        return sum(weight[word] for word in words[one] & words[other]) / every if every else 0.0

    likeness = {pair: alike(*pair) for pair in combinations(range(len(rules)), 2)}

    def between(one: list[int], other: list[int]) -> float:
        """The average over all pairs, so that one rule in between does not chain two different groups."""
        pairs = [likeness[min(a, b), max(a, b)] for a in one for b in other]
        return sum(pairs) / len(pairs)

    groups = [[number] for number in range(len(rules))]
    while len(groups) > 1:
        closest = max(combinations(range(len(groups)), 2), key=lambda pair: between(groups[pair[0]], groups[pair[1]]))
        one, other = closest
        if between(groups[one], groups[other]) < ALIKE:
            break
        groups[one] += groups.pop(other)
    several = sorted((sorted(group) for group in groups if len(group) > 1), key=lambda group: (-len(group), group))
    return [[rules[number] for number in group] for group in several]
