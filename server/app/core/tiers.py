from app.config import ScoringConfig, get_settings


def weighted_aggregate(
    conceptual: float,
    cultural: float,
    visual: float,
    scoring: ScoringConfig | None = None,
) -> float:
    weights = scoring or get_settings().scoring
    raw = weights.conceptual * conceptual + weights.cultural * cultural + weights.visual * visual
    return round(raw + 1e-9, 1)


def tier_for(aggregate: float, scoring: ScoringConfig | None = None) -> str:
    del scoring
    if aggregate < 3.0:
        return "N"
    if aggregate < 5.0:
        return "R"
    if aggregate < 7.0:
        return "SR"
    if aggregate < 8.5:
        return "SSR"
    return "UR"
