"""Run independent and peer-informed rounds over the same persona cohort."""

from dataclasses import dataclass

from foresightai.feature_extraction.llm_extractor import LLMGenerateFunction
from foresightai.personas.report import PersonaConfiguration
from foresightai.simulation.agents import Reaction, react
from foresightai.simulation.change_analysis import ChangeAnalysis
from foresightai.simulation.checkpoint import ReactionCheckpoint
from foresightai.simulation.evidence import EvidenceCoverage


@dataclass(frozen=True)
class PersonaInteraction:
    cluster: int
    review_share: float
    initial: Reaction
    peers_seen: tuple[int, ...]
    revised: Reaction


def simulate_reactions(
    generate: LLMGenerateFunction,
    configuration: PersonaConfiguration,
    change: ChangeAnalysis,
    evidence: EvidenceCoverage,
    *,
    checkpoint: ReactionCheckpoint | None = None,
) -> list[PersonaInteraction]:
    personas = sorted(configuration.personas, key=lambda persona: persona.cluster)
    initial = {
        persona.cluster: react(generate, persona, change, evidence, checkpoint=checkpoint)
        for persona in personas
    }
    reactions = []
    for persona in personas:
        peers = tuple(
            (cluster, reaction)
            for cluster, reaction in initial.items()
            if cluster != persona.cluster
        )
        revised = react(
            generate, persona, change, evidence, initial=initial[persona.cluster], peers=peers,
            checkpoint=checkpoint,
        )
        reactions.append(PersonaInteraction(
            cluster=persona.cluster,
            review_share=persona.review_share,
            initial=initial[persona.cluster],
            peers_seen=tuple(cluster for cluster, _ in peers),
            revised=revised,
        ))
    return reactions
