import json

from foresightai.personas.report import load_persona_report
from foresightai.simulation.change_analysis import analyze_change
from foresightai.simulation.evidence import EvidenceCoverage
from foresightai.simulation.orchestrator import simulate_reactions
from test_persona_report_loader import PILOT_PATH


def test_two_rounds_preserve_initial_reactions_and_only_share_initial_peers():
    configuration = load_persona_report(PILOT_PATH).configuration()
    change = analyze_change("Reduce startup time from eight seconds to three.")
    coverage = EvidenceCoverage("cohort-aspect-terms-v1", "none", 20, 0, 0, (), ())
    calls = []

    def generate(prompt):
        context = json.loads(prompt.split("\nContext:\n", 1)[1])
        calls.append(context)
        is_revision = context["initial_reaction"] is not None
        return json.dumps({
            "stance": "neutral" if is_revision else "accept",
            "strength": 2,
            "reasoning": f"Reasoning for persona {context['persona']['cluster']}.",
            "benefits": ["Faster startup"],
            "concerns": [],
            "evidence_review_ids": [],
            "revision_reason": "Peers raised uncertainty." if is_revision else None,
        })

    results = simulate_reactions(generate, configuration, change, coverage)
    assert len(calls) == 6
    assert all(not call["peer_initial_reactions"] for call in calls[:3])
    assert all(call["initial_reaction"] is None for call in calls[:3])
    for result, call in zip(results, calls[3:], strict=True):
        assert result.initial.stance == "accept"
        assert result.revised.stance == "neutral"
        assert result.revised.revision_reason == "Peers raised uncertainty."
        assert set(result.peers_seen) == {0, 1, 2} - {result.cluster}
        assert all(peer["reaction"]["stance"] == "accept" for peer in call["peer_initial_reactions"])


def test_checkpoint_reuses_validated_rounds_without_provider_calls(tmp_path):
    from foresightai.simulation.checkpoint import ReactionCheckpoint

    configuration = load_persona_report(PILOT_PATH).configuration()
    change = analyze_change("Reduce startup time.")
    coverage = EvidenceCoverage("cohort-aspect-terms-v1", "none", 20, 0, 0, (), ())
    checkpoint = ReactionCheckpoint(tmp_path / "pilot.sqlite3", "test")

    def generate(prompt):
        context = json.loads(prompt.split("\nContext:\n", 1)[1])
        return json.dumps({
            "stance": "neutral",
            "strength": 2,
            "reasoning": "More evidence is needed.",
            "benefits": [],
            "concerns": ["Evidence is limited."],
            "evidence_review_ids": [],
            "revision_reason": "No new evidence." if context["initial_reaction"] else None,
        })

    initial = simulate_reactions(generate, configuration, change, coverage, checkpoint=checkpoint)

    def unavailable(prompt):
        raise AssertionError("A resumed simulation should reuse all completed reactions.")

    reloaded = ReactionCheckpoint(tmp_path / "pilot.sqlite3", "test")
    assert simulate_reactions(unavailable, configuration, change, coverage, checkpoint=reloaded) == initial


def test_agent_retries_a_reaction_that_cites_unseen_evidence():
    from foresightai.simulation.agents import react

    persona = load_persona_report(PILOT_PATH).configuration().personas[0]
    change = analyze_change("Reduce startup time.")
    coverage = EvidenceCoverage("cohort-aspect-terms-v1", "none", 20, 0, 0, (), ())
    replies = [
        {"evidence_review_ids": [99999]},
        {"evidence_review_ids": []},
    ]
    prompts = []

    def generate(prompt):
        prompts.append(prompt)
        return json.dumps({
            "stance": "neutral",
            "strength": 2,
            "reasoning": "There is no direct evidence for this change.",
            "benefits": [],
            "concerns": [],
            "revision_reason": None,
            **replies.pop(0),
        })

    reaction = react(generate, persona, change, coverage)

    assert reaction.evidence_review_ids == []
    assert len(prompts) == 2
    assert prompts[0] == prompts[1]
