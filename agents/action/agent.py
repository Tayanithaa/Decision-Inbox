from __future__ import annotations

from schemas.models import (
    ActionRecommendation,
    DecisionAnalysis,
    GuardianAssessment,
)


class ActionAgent:
    def recommend(
        self,
        decision: DecisionAnalysis | None,
        guardian: GuardianAssessment,
    ) -> ActionRecommendation:
        if guardian.verdict == "blocked":
            return ActionRecommendation(
                type="none",
                rationale="Guardian blocked the workflow; no action is recommended.",
                approval_required=False,
            )
        if decision is None:
            return ActionRecommendation(
                type="none",
                rationale="No decision result is available; no action is recommended.",
                approval_required=False,
            )
        if decision.suggested_action == "none":
            return ActionRecommendation(
                type="none",
                rationale="The decision agent did not recommend an external action.",
                approval_required=False,
            )
        return ActionRecommendation(
            type=decision.suggested_action,
            rationale=decision.recommendation,
            approval_required=True,
        )
