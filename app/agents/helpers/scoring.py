from app.agents.helpers.constants import (
    GRADE_TOP1_MIN_COSINE,
    GRADE_TOP1_MIN_RERANK,
    RERANK_SCORE_DOMAIN_MIN,
    COSINE_THRESHOLD_CAP,
    FOLLOWUP_PENALTY_COSINE,
    FOLLOWUP_PENALTY_RERANK,
)


def _compute_grade_threshold(
    top1_score: float,
    *,
    is_followup_initial: bool = False,
) -> tuple[float, str]:
    if top1_score > RERANK_SCORE_DOMAIN_MIN:
        base = GRADE_TOP1_MIN_RERANK
        penalty = FOLLOWUP_PENALTY_RERANK if is_followup_initial else 0.0
        return base + penalty, "rerank"

    base = GRADE_TOP1_MIN_COSINE
    penalty = FOLLOWUP_PENALTY_COSINE if is_followup_initial else 0.0
    return min(base + penalty, COSINE_THRESHOLD_CAP), "cosine"
