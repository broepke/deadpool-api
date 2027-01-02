"""What a death scores. Each season's rule is fixed, so past results never change."""
from typing import NamedTuple, Tuple


class ScoringRule(NamedTuple):
    name: str
    # Points by age at death, from age 0. The last entry covers anyone older.
    points: Tuple[int, ...]


ORIGINAL = ScoringRule("original", tuple(150 - age for age in range(126)))

# The less likely the death, the more it pays: 50 * sqrt(risk at 80 / risk at
# their age), at most 150. Written out, not calculated from mortality.py, so
# that updating the life table can't rewrite a finished season.
ODDS_CAPPED = ScoringRule("odds-capped", (150,) * 54 + (
    145, 139, 134, 128, 122, 117,  # 54-59
    112, 108, 104, 101, 98, 94, 91, 88, 85, 82,  # 60-69
    79, 76, 73, 70, 67, 64, 62, 58, 56, 53,  # 70-79
    50, 47, 45, 42, 40, 38, 36, 34, 32, 30,  # 80-89
    29, 27, 26, 25, 24, 23, 22, 21, 20, 19,  # 90-99
    18,  # 100 and over
))

# First season each rule applies to. It stays in force until the next one
# starts. Don't change the rule of a season that is being played or is over:
# add a line for the next season instead.
RULES = {
    2023: ORIGINAL,
    2027: ODDS_CAPPED,
}


def rule_for(year: int) -> ScoringRule:
    starts = [start for start in RULES if start <= year]
    return RULES[max(starts) if starts else min(RULES)]


def points_for(age: int, year: int) -> int:
    """Points for a death at this age in this season."""
    points = rule_for(year).points
    return points[min(max(int(age), 0), len(points) - 1)]
