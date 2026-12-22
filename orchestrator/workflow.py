from __future__ import annotations

import sqlite3
from typing import Protocol

from agents.action.agent import ActionAgent
from agents.context.agent import ContextAgent
from agents.decision.agent import DecisionAgent
from agents.guardian.agent import GuardianAgent
from agents.triage.agent import TriageAgent
from schemas.models import (
    AgentStage,
    AgentWorkflowResponse,
    Citation,
    DecisionAnalysis,
    EmailMessage,
    MailBrief,
)


class WorkflowProvider(Protocol):
    def create_brief(self, email: EmailMessage) -> MailBrief: ...

    def create_decision(
        self,
        email: EmailMessage,
        triage: MailBrief,
        context: list[Citation],
    ) -> DecisionAnalysis: ...


class DecisionInboxWorkflow:
    def __init__(self, provider: WorkflowProvider) -> None:
        self.guardian = GuardianAgent()
        self.triage = TriageAgent(provider)
        self.context = ContextAgent()
        self.decision = DecisionAgent(provider)
        self.action = ActionAgent()

    def run(
        self,
        connection: sqlite3.Connection,
        email: EmailMessage,
    ) -> AgentWorkflowResponse:
        guardian_result = self.guardian.inspect_email(email)
        stages = [
            AgentStage(
                name="guardian",
                status="completed"
                if guardian_result.verdict == "clean"
                else "blocked",
            )
        ]
        if guardian_result.verdict == "blocked":
            return AgentWorkflowResponse(
                message_id=email.id,
                guardian=guardian_result,
                action=self.action.recommend(None, guardian_result),
                stages=stages,
            )

        triage_result = self.triage.analyze(email)
        stages.append(AgentStage(name="triage", status="completed"))

        context_result = self.context.retrieve_thread_context(connection, email)
        safe_context = [
            citation
            for citation in context_result
            if self.guardian.inspect_generated_text(citation.quote).verdict == "clean"
        ]
        stages.append(AgentStage(name="context", status="completed"))

        decision_result = self.decision.decide(email, triage_result, safe_context)
        stages.append(AgentStage(name="decision", status="completed"))
        output_guardian = self.guardian.inspect_generated_text(
            "\n".join(
                [
                    decision_result.recommendation,
                    *decision_result.options,
                ]
            )
        )
        if output_guardian.verdict == "blocked":
            stages[-1] = AgentStage(name="decision", status="blocked")
            return AgentWorkflowResponse(
                message_id=email.id,
                guardian=output_guardian,
                triage=triage_result,
                context=safe_context,
                action=self.action.recommend(None, output_guardian),
                stages=stages,
            )

        action_result = self.action.recommend(decision_result, output_guardian)
        stages.append(AgentStage(name="action", status="completed"))
        return AgentWorkflowResponse(
            message_id=email.id,
            guardian=output_guardian,
            triage=triage_result,
            context=safe_context,
            decision=decision_result,
            action=action_result,
            stages=stages,
        )
