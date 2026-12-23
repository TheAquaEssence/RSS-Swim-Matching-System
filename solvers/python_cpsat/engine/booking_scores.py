"""Fixed booking scoring shared by generation, review and reporting."""

from core.scoring.compatibility_scorer import aggregate_pair_score
from core.swimmer_types import find_non_response_swimmer_type_id
from .config import CPSAT


def combine(scores):
    """Average only measured members. A missing score is never a zero."""
    known = [score for score in scores if score is not None]
    if not known:
        return dict(score=None, assessed_count=0)
    score = known[0] if len(known) == 1 else aggregate_pair_score(*known)
    return dict(score=score, assessed_count=len(known))


def traits_complete(instructor):
    """Compatibility needs all four colour and style picks."""
    return all((instructor.primary_color_id, instructor.secondary_color_id,
                instructor.primary_style_id, instructor.secondary_style_id))


def score_members(members, instructor, scorer, loader):
    if not traits_complete(instructor):
        return None, [None] * len(members)
    types = {k: v.swimmer_type_name for k, v in loader.swimmer_types.items()}
    unknown = find_non_response_swimmer_type_id(types)
    scores = [
        None
        if s.swimmer_type_id == unknown
        else scorer.score_match_value(s, instructor, loader.get_style_code)
        for s in members
    ]
    return combine(scores)["score"], scores


def individual_scores(match):
    if match["type"] == "pair":
        return [
            match.get(f"swimmer_{i}_score", match.get("compatibility_score"))
            for i in (1, 2)
        ]
    return [match.get("compatibility_score")]


def score_summary(matches):
    scale = CPSAT["score_scale_factor"]
    count = 0
    total = 0
    missing = 0
    for match in matches:
        scores = individual_scores(match)
        weight = sum(s is not None for s in scores)
        count += weight
        missing += len(scores) - weight
        if weight:
            total += round(match["compatibility_score"] * scale) * weight
    return dict(
        assessed_swimmers=count,
        unassessed_swimmers=missing,
        average_compatibility=total / (scale * count) if count else None,
    )


def display_score(score):
    return "Insufficient information" if score is None else f"{score:.1f}%"


def average_confidence(matches):
    values = [m["confidence"] for m in matches if m.get("confidence") is not None]
    return round(sum(values) / len(values), 2) if values else None


def member_review(match):
    """Keep individual scores and missing assessments independent of pair fit."""
    result = []
    for index, score in enumerate(individual_scores(match), 1):
        key = "swimmer" if match["type"] == "individual" else f"swimmer_{index}"
        sid = match.get(key + "_id")
        if score is None and match.get("traits_missing"):
            label, action = "Insufficient information", "Complete the instructor's colours and styles"
        elif score is None:
            label, action = "Insufficient information", "Check the personality assessment"
        elif score < 50:
            label, action = "Priority review", "Preview another instructor or acknowledge this fit"
        elif score < 70:
            label, action = "Review suggested", "Check teaching preferences"
        else:
            label, action = "Good match", ""
        result.append(dict(swimmer_id=sid, score=score, label=label, action=action))
    return result


def review_label(members):
    labels = {m["label"] for m in members}
    return next(label for label in ("Priority review", "Review suggested",
                                    "Insufficient information", "Good match") if label in labels)
