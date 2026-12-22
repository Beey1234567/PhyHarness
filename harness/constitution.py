"""Deterministic Constitutional Priority Arbiter.

Resolves cross-lane engineering conflicts without multi-agent LLM debate by
evaluating article priority weights, veto power, and pre-registered playbooks.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from schemas.constitution import (
    ArbitrationDecision,
    ConflictProposal,
    ConstitutionArticle,
    ConstitutionPolicy,
    HardRule,
)


class ConstitutionalArbiter:
    """Stateless deterministic judge over a loaded ConstitutionPolicy."""

    def __init__(self, policy: ConstitutionPolicy) -> None:
        self.policy = policy
        self.articles_by_id: dict[str, ConstitutionArticle] = {a.id: a for a in policy.articles}
        self.policies_by_type = {p.conflict_type: p for p in policy.arbitration_policies}
        self.lane_to_article: dict[str, ConstitutionArticle] = {}
        for art in sorted(policy.articles, key=lambda a: a.priority):
            for lane in art.owner_lanes:
                self.lane_to_article[lane] = art

    @classmethod
    def from_yaml(cls, path: Path) -> "ConstitutionalArbiter":
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        return cls(ConstitutionPolicy.model_validate(raw))

    def _article_for_lane(self, lane: str) -> ConstitutionArticle:
        if lane in self.lane_to_article:
            return self.lane_to_article[lane]
        # Fallback to lowest-priority article if lane is unmapped
        return min(self.policy.articles, key=lambda a: a.priority)

    @staticmethod
    def evaluate_rule(rule: HardRule, measured_value: Any) -> bool:
        if rule.operator == "<=":
            return float(measured_value) <= float(rule.limit)
        if rule.operator == ">=":
            return float(measured_value) >= float(rule.limit)
        if rule.operator == "==":
            return measured_value == rule.limit
        if rule.operator == "within":
            if not isinstance(rule.limit, list) or len(rule.limit) != 2:
                raise ValueError(f"Rule {rule.rule_id} 'within' limit must be [low, high].")
            low, high = float(rule.limit[0]), float(rule.limit[1])
            return low <= float(measured_value) <= high
        raise ValueError(f"Unsupported operator: {rule.operator}")

    def audit_metrics(self, measured_metrics: dict[str, Any], *, allow_missing: bool = False) -> list[str]:
        """Return violated rules. A rule whose metric was not measured counts as a violation
        unless `allow_missing=True` (use that only for partial, non-sign-off audits)."""
        violations: list[str] = []
        for art in sorted(self.policy.articles, key=lambda a: -a.priority):
            for rule in art.hard_rules:
                if rule.metric not in measured_metrics:
                    if not allow_missing:
                        violations.append(f"{art.id}/{rule.rule_id}: {rule.metric} NOT MEASURED")
                else:
                    val = measured_metrics[rule.metric]
                    if not self.evaluate_rule(rule, val):
                        veto_tag = " [VETO]" if art.veto_power else ""
                        violations.append(
                            f"{art.id}/{rule.rule_id}{veto_tag}: {rule.metric}={val} violates {rule.operator} {rule.limit} {rule.unit}".strip()
                        )
        return violations

    def arbitrate(self, proposal: ConflictProposal) -> ArbitrationDecision:
        """Produce a deterministic ruling between proposing_lane and opposing_lane."""
        prop_art = self._article_for_lane(proposal.proposing_lane)
        opp_art = self._article_for_lane(proposal.opposing_lane)
        playbook = self.policies_by_type.get(proposal.conflict_type)

        if opp_art.veto_power and not prop_art.veto_power:
            return ArbitrationDecision(
                conflict_id=proposal.conflict_id,
                winning_article_id=opp_art.id,
                winning_article_title=opp_art.title,
                winning_priority=opp_art.priority,
                losing_priority=prop_art.priority,
                veto_triggered=True,
                ruling="DENY",
                locked_constraints={proposal.proposed_parameter: proposal.baseline_value},
                mandated_actions=[
                    f"VETO: {opp_art.id} ({opp_art.title}) holds absolute veto power over {prop_art.id}.",
                    f"Maintain {proposal.proposed_parameter}={proposal.baseline_value}.",
                ],
                rationale=f"Regulatory/safety veto enforced for {proposal.conflict_type}.",
            )

        if playbook is not None:
            winner = self.articles_by_id[playbook.winning_article]
            loser_priority = prop_art.priority if winner.id == opp_art.id else opp_art.priority
            if playbook.resolution_strategy == "DENY":
                ruling = "DENY"
                locked = {proposal.proposed_parameter: proposal.baseline_value}
                conds: list[str] = []
            elif playbook.resolution_strategy == "APPROVE":
                ruling = "APPROVE"
                locked = {proposal.proposed_parameter: proposal.proposed_value}
                conds = []
            else:
                ruling = "CONDITIONAL_COMPENSATION"
                locked = {
                    f"{proposal.proposed_parameter}_requested": proposal.proposed_value,
                    f"{proposal.proposed_parameter}_baseline": proposal.baseline_value,
                    "compensation_strategy": playbook.resolution_strategy,
                }
                conds = [
                    f"Conditional compensation active for {proposal.conflict_type}: verify coupled physics before TR3 sign-off."
                ]
            return ArbitrationDecision(
                conflict_id=proposal.conflict_id,
                winning_article_id=winner.id,
                winning_article_title=winner.title,
                winning_priority=winner.priority,
                losing_priority=loser_priority,
                veto_triggered=winner.veto_power,
                ruling=ruling,
                locked_constraints=locked,
                mandated_actions=playbook.mandated_actions or [playbook.description],
                operating_conditions_added=conds,
                rationale=playbook.description,
            )

        if opp_art.priority >= prop_art.priority:
            return ArbitrationDecision(
                conflict_id=proposal.conflict_id,
                winning_article_id=opp_art.id,
                winning_article_title=opp_art.title,
                winning_priority=opp_art.priority,
                losing_priority=prop_art.priority,
                ruling="DENY",
                locked_constraints={proposal.proposed_parameter: proposal.baseline_value},
                mandated_actions=[
                    f"Preserve {opp_art.id} (priority {opp_art.priority} >= {prop_art.priority})."
                ],
                rationale=f"Deterministic priority ruling: {opp_art.id} outweighs {prop_art.id}.",
            )

        return ArbitrationDecision(
            conflict_id=proposal.conflict_id,
            winning_article_id=prop_art.id,
            winning_article_title=prop_art.title,
            winning_priority=prop_art.priority,
            losing_priority=opp_art.priority,
            ruling="APPROVE",
            locked_constraints={proposal.proposed_parameter: proposal.proposed_value},
            mandated_actions=[f"Approve change proposed by {proposal.proposing_lane}."],
            rationale=f"Deterministic priority ruling: {prop_art.id} outweighs {opp_art.id}.",
        )
