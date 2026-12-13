# AutoResearchClaw core for ResearchPilot

This local distribution contains the pinned MIT scientific core and explicit
ResearchPilot runtime ports. It is installed through the root project's `uv sync`
and is not a standalone AutoResearchClaw command-line installation.

The public application entry is
`researchpilot.integrations.autoresearchclaw.AutoResearchClawAdapter.run_stage`.
Each call starts a fresh trusted subprocess, materializes only hash-verified current
inputs and brokers model, isolated execution, compilation and publication requests.
All persistent workflow state and every manual decision remain backend-owned.

Supported experiments use bounded isolated local CPU execution, supplied local
data or reproducible simulations, and the installed NumPy/SciPy/pandas/sklearn/
matplotlib environment. Unsupported resource/domain requirements are reported;
there is no fallback to an unrelated classifier or fabricated study.

See [PATCHES.md](PATCHES.md) for preserved algorithms, exclusions, corrections and
validation limits; [UPSTREAM.json](UPSTREAM.json) for original source identity;
and [LICENSE](LICENSE) for the upstream MIT license.
