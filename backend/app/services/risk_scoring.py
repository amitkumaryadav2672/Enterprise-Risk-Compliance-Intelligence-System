from dataclasses import dataclass
from fastapi import HTTPException, status

from app.config import get_settings


RESIDUAL_CALCULATION_DOCUMENTATION = {
    "explicit_override": (
        "Reviewer-supplied residual likelihood and impact (1-5 scale); "
        "residual_score = residual_likelihood * residual_impact."
    ),
    "documented_effectiveness_reduction": (
        "Deterministic inherent-likelihood reduction by verified control effectiveness "
        "(ineffective=1.00x, partially_effective=0.65x, effective=0.35x, verified_effective=0.25x, "
        "rounded and clamped to [min_scale, max_scale]) with inherent_impact held constant."
    ),
}


@dataclass(frozen=True)
class SeverityBand:
    """Configurable score range mapped to a standardized enterprise risk severity."""

    label: str
    min_score: int
    max_score: int
    color_token: str


@dataclass(frozen=True)
class RiskScoringConfig:
    """Centralized, configurable Python risk scoring rules (1-5 Likelihood x 1-5 Impact)."""

    min_scale: int = 1
    max_scale: int = 5
    severity_bands: tuple[SeverityBand, ...] = (
        SeverityBand(label="Low", min_score=1, max_score=4, color_token="low"),
        SeverityBand(label="Medium", min_score=5, max_score=9, color_token="medium"),
        SeverityBand(label="High", min_score=10, max_score=16, color_token="high"),
        SeverityBand(label="Critical", min_score=17, max_score=25, color_token="critical"),
    )
    residual_multiplier_by_effectiveness: dict[str, float] | None = None


def _default_config() -> RiskScoringConfig:
    settings = get_settings()
    return RiskScoringConfig(
        min_scale=settings.risk_min_scale,
        max_scale=settings.risk_max_scale,
        residual_multiplier_by_effectiveness={
            "ineffective": 1.0,
            "partially_effective": 0.65,
            "effective": 0.35,
            "verified_effective": 0.25,
        },
    )


DEFAULT_RISK_SCORING_CONFIG = _default_config()


def validate_likelihood_and_impact(
    likelihood: int,
    impact: int,
    config: RiskScoringConfig = DEFAULT_RISK_SCORING_CONFIG,
) -> tuple[int, int]:
    """Validate Likelihood and Impact bounds against configured 1-5 scale."""
    if not (config.min_scale <= likelihood <= config.max_scale):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Likelihood must be between {config.min_scale} and {config.max_scale}.",
        )
    if not (config.min_scale <= impact <= config.max_scale):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Impact must be between {config.min_scale} and {config.max_scale}.",
        )
    return likelihood, impact


def calculate_risk_score(
    likelihood: int,
    impact: int,
    config: RiskScoringConfig = DEFAULT_RISK_SCORING_CONFIG,
) -> int:
    """Compute Risk Score = Likelihood x Impact."""
    l_val, i_val = validate_likelihood_and_impact(likelihood, impact, config=config)
    return l_val * i_val


def compute_risk_level(
    score: int,
    config: RiskScoringConfig = DEFAULT_RISK_SCORING_CONFIG,
) -> str:
    """Classify numeric Risk Score (1-25) using configurable severity bands."""
    for band in config.severity_bands:
        if band.min_score <= score <= band.max_score:
            return band.label
    if score < config.severity_bands[0].min_score:
        return config.severity_bands[0].label
    return config.severity_bands[-1].label


def score_risk_pair(
    likelihood: int,
    impact: int,
    config: RiskScoringConfig = DEFAULT_RISK_SCORING_CONFIG,
) -> tuple[int, str]:
    """Return (score, severity_label) for a validated Likelihood x Impact pair."""
    score = calculate_risk_score(likelihood, impact, config=config)
    return score, compute_risk_level(score, config=config)


def calculate_residual_risk_detailed(
    inherent_likelihood: int,
    inherent_impact: int,
    control_effectiveness: str,
    explicit_residual_likelihood: int | None = None,
    explicit_residual_impact: int | None = None,
    config: RiskScoringConfig = DEFAULT_RISK_SCORING_CONFIG,
) -> tuple[int, int, int, str, str]:
    """Compute residual risk ONLY after controls are evaluated, returning exact method used."""
    if control_effectiveness == "not_evaluated":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Evaluate control effectiveness before calculating residual risk.",
        )

    if explicit_residual_likelihood is not None or explicit_residual_impact is not None:
        res_l = explicit_residual_likelihood or inherent_likelihood
        res_i = explicit_residual_impact or inherent_impact
        score, level = score_risk_pair(res_l, res_i, config=config)
        return res_l, res_i, score, level, "explicit_override"

    multipliers = config.residual_multiplier_by_effectiveness or {}
    factor = multipliers.get(control_effectiveness, 1.0)
    res_l = max(config.min_scale, min(config.max_scale, round(inherent_likelihood * factor)))
    res_i = inherent_impact
    score, level = score_risk_pair(res_l, res_i, config=config)
    return res_l, res_i, score, level, "documented_effectiveness_reduction"


def calculate_residual_risk(
    inherent_likelihood: int,
    inherent_impact: int,
    control_effectiveness: str,
    explicit_residual_likelihood: int | None = None,
    explicit_residual_impact: int | None = None,
    config: RiskScoringConfig = DEFAULT_RISK_SCORING_CONFIG,
) -> tuple[int, int, int, str]:
    """Compute residual risk ONLY after existing control effectiveness has been evaluated."""
    res_l, res_i, score, level, _method = calculate_residual_risk_detailed(
        inherent_likelihood=inherent_likelihood,
        inherent_impact=inherent_impact,
        control_effectiveness=control_effectiveness,
        explicit_residual_likelihood=explicit_residual_likelihood,
        explicit_residual_impact=explicit_residual_impact,
        config=config,
    )
    return res_l, res_i, score, level
