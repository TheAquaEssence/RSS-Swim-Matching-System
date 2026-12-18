"""
Scoring configuration for the ranking-based compatibility system.

All tunable scoring parameters live here. Never hardcode weights elsewhere.
"""

# Bump when the scoring rules change. Older jobs have no version.
SCORING_RULES_VERSION = 1

# Primary:secondary weighting ratio (2:1)
SCORING_WEIGHTS = {
    'color_primary': 2.0,
    'color_secondary': 1.0,
    'style_primary': 2.0,
    'style_secondary': 1.0,
    'dia_universal_bonus': 3.0,      # Replaces rank-based primary style for DIA
    'dia_secondary_weight': 2.0,     # Enhanced secondary style weight for DIA
    'color_vs_style': 0.5,           # 50/50 balance (color weight = style weight)
}

# The scorer derives rank points and bounds from the size of each validated
# ranking table. With two or more options, regular bounds use distinct primary
# and secondary traits. DIA style bounds use the bonus and secondary rank.
