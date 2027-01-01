from pydantic import BaseModel
from typing import Dict, List, Any, Optional
from datetime import datetime

class AgeRangeStats(BaseModel):
    """Statistics for an age range."""
    count: int
    deceased: int

class OverviewStats(BaseModel):
    """Overview statistics model."""
    total_players: int
    total_picks: int
    total_deceased: int
    average_pick_age: float
    most_popular_age_range: str
    most_successful_age_range: str
    pick_success_rate: float
    age_distribution: Dict[str, AgeRangeStats]
    updated_at: datetime
    year: int

class OverviewResponse(BaseModel):
    """Response model for overview statistics."""
    message: str
    data: OverviewStats

class TimeAnalytics(BaseModel):
    """Time-based analytics model."""
    period: str  # daily, weekly, monthly
    pick_count: int
    death_count: int
    success_rate: float
    average_age: float
    timestamp: datetime

class TimeAnalyticsResponse(BaseModel):
    """Response model for time-based analytics."""
    message: str
    data: List[TimeAnalytics]
    metadata: Dict[str, Any]

class AgeGroup(BaseModel):
    """Age group analysis model."""
    range: str
    pick_count: int
    death_count: int
    success_rate: float
    average_score: float

class DemographicResponse(BaseModel):
    """Response model for demographic analysis."""
    message: str
    data: List[AgeGroup]
    metadata: Dict[str, Any]

class CategoryStats(BaseModel):
    """Category statistics model."""
    category: str
    pick_count: int
    death_count: int
    success_rate: float
    average_age: float
    average_score: float
    trend: str  # increasing, decreasing, stable

class CategoryResponse(BaseModel):
    """Response model for category analysis."""
    message: str
    data: List[CategoryStats]
    metadata: Dict[str, Any]

class PlayerStrategy(BaseModel):
    """Player strategy analysis model."""
    player_id: str
    player_name: str
    preferred_age_ranges: List[str]
    pick_timing_pattern: str
    success_rate: float
    score_progression: List[Dict[str, Any]]  # Contains score and date
    points: Dict[str, float] = {
        "current": 0.0,
        "total_potential": 0.0,
        "remaining": 0.0
    }

class PlayerAnalyticsResponse(BaseModel):
    """Response model for player analytics."""
    message: str
    data: List[PlayerStrategy]
    metadata: Dict[str, Any]

class SeasonStanding(BaseModel):
    """A player's position in a season."""
    player_id: str
    player_name: str
    score: int
    hits: int
    rank: int

class SeasonDeath(BaseModel):
    """A scoring death and its effect on the player who picked them."""
    date: str
    person_id: str
    person_name: str
    age: Optional[int]
    points: int
    player_id: str
    player_name: str
    total: int
    rank: int
    previous_rank: int

class SeasonReport(BaseModel):
    """Standings and scoring deaths (oldest first) for a season."""
    year: int
    standings: List[SeasonStanding]
    deaths: List[SeasonDeath]
    updated_at: datetime

class SeasonResponse(BaseModel):
    """Response model for the season report."""
    message: str
    data: SeasonReport

class SeasonResult(BaseModel):
    """How a player did in one season."""
    year: int
    score: int
    rank: int

class PlayerHistory(BaseModel):
    """A player's record across every season. Wins and average leave out the current one."""
    player_id: str
    player_name: str
    points: int
    hits: int
    wins: int
    average: Optional[int]
    seasons: List[SeasonResult]

class AgeBand(BaseModel):
    """Finished-season results for picks of one age, and how many are picked now."""
    label: str
    picks: int
    deaths: int
    points: int
    current_picks: int

class History(BaseModel):
    """All-time standings and results by age."""
    years: List[int]
    current_year: int
    players: List[PlayerHistory]
    ages: List[AgeBand]
    unknown_age_picks: int

class HistoryResponse(BaseModel):
    """Response model for the history report."""
    message: str
    data: History

class ScoutedPick(BaseModel):
    """A living pick's odds for the rest of the season. Empty without a birth date."""
    person_id: str
    name: str
    age: Optional[int]
    chance: Optional[float]
    points: Optional[int]
    expected_points: Optional[float]

class ScoutedPlayer(BaseModel):
    """A player's points so far plus what their living picks should add."""
    player_id: str
    player_name: str
    score: int
    projected: float
    hit_chance: float
    average_age: Optional[float]
    picks: List[ScoutedPick]

class Scouting(BaseModel):
    """Every player's outlook for the current season, strongest first."""
    year: int
    players: List[ScoutedPlayer]

class ScoutingResponse(BaseModel):
    """Response model for the scouting report."""
    message: str
    data: Scouting
