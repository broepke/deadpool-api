"""How likely someone is to die in a period, going only by their age."""
import math
from datetime import date, timedelta
from typing import Tuple

from .scoring import points_for

# Chance of dying within a year at each age, 0 to 99, for the whole US
# population. From the CDC's United States Life Tables, 2023, Table 1:
# https://ftp.cdc.gov/pub/Health_Statistics/NCHS/Publications/NVSR/74-06/Table01.xlsx
_ANNUAL_RISK = (
    0.00559, 0.00044, 0.00028, 0.00021, 0.00016, 0.00015, 0.00014, 0.00012, 0.00011, 0.00010,
    0.00009, 0.00010, 0.00014, 0.00021, 0.00030, 0.00040, 0.00050, 0.00059, 0.00067, 0.00074,
    0.00082, 0.00090, 0.00097, 0.00103, 0.00108, 0.00113, 0.00118, 0.00124, 0.00133, 0.00142,
    0.00152, 0.00161, 0.00169, 0.00177, 0.00183, 0.00190, 0.00198, 0.00207, 0.00218, 0.00229,
    0.00242, 0.00256, 0.00268, 0.00278, 0.00289, 0.00301, 0.00316, 0.00336, 0.00359, 0.00384,
    0.00412, 0.00442, 0.00475, 0.00513, 0.00556, 0.00602, 0.00652, 0.00711, 0.00777, 0.00848,
    0.00920, 0.00993, 0.01066, 0.01140, 0.01220, 0.01305, 0.01409, 0.01508, 0.01615, 0.01732,
    0.01846, 0.01992, 0.02154, 0.02348, 0.02568, 0.02822, 0.03055, 0.03452, 0.03766, 0.04221,
    0.04654, 0.05231, 0.05834, 0.06464, 0.07196, 0.07968, 0.08958, 0.10050, 0.11250, 0.12561,
    0.13986, 0.15526, 0.17181, 0.18947, 0.20818, 0.22785, 0.24838, 0.26961, 0.29141, 0.31357,
)
# The table stops at 100, giving 2.209 more years on average from there
_RISK_FROM_100 = 1 - math.exp(-1 / 2.209)


def annual_risk(age: int) -> float:
    return _ANNUAL_RISK[max(0, age)] if age < len(_ANNUAL_RISK) else _RISK_FROM_100


def _birthday(born: date, year: int) -> date:
    try:
        return born.replace(year=year)
    except ValueError:  # February 29th
        return date(year, 3, 1)


def outlook(born: date, start: date, end: date) -> Tuple[float, float]:
    """Chance of dying from start up to (not including) end, and the average
    points that is worth. Both allow for a birthday in between."""
    alive, points, day = 1.0, 0.0, start
    while day < end:
        age = day.year - born.year - (day < _birthday(born, day.year))
        until = min(end, _birthday(born, born.year + age + 1))
        survives = (1 - annual_risk(age)) ** ((until - day) / timedelta(days=365.25))
        points += alive * (1 - survives) * points_for(age, day.year)
        alive *= survives
        day = until
    return 1 - alive, points
