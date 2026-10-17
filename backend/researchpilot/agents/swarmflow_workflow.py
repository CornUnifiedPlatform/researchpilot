"""One-stage Swarmflow script used by the ResearchPilot runtime bridge."""

META = {
    "name": "researchpilot_research_stage",
    "description": "A bounded, evidence-aware research stage.",
    "phases": ["Research stage", "Guided human checkpoint"],
}


async def run(args):
    from swarmflow import agent, human, phase

    if args["task"] == "human_review":
        phase("Guided human checkpoint")
        reply = await human(
            args["prompt"],
            label="researcher_review",
            phase="Experiment plan review",
        )
        return {"instruction": reply or ""}

    phase(args["phase"])
    return await agent(
        args["prompt"],
        schema=args["schema"],
        label=args["label"],
        phase=args["phase"],
    )
