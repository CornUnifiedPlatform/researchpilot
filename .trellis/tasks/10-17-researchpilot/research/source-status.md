# Source and runtime verification status

Verified on 2026-10-17 UTC. The earlier approval-service/DNS blocker was resolved after the user requested a retry.

## Remote source inspection

Downloaded public default-branch source archives to `/tmp/researchpilot-upstream/` for AutoResearchClaw, AI-Scientist-v3, Dr. Claw, JiuwenSwarm, agent-core and DeepSearch. Reports in this directory record source-backed capability and license findings. `source-revisions.json` records the default-branch SHAs observed through GitHub immediately after download; implementation should fetch/pin a specific SHA before copying source rather than assuming future default branches match.

## Official published packages

- `workswarm==0.2.7`: the published JiuwenSwarm product; pins openjiuwen 0.1.19. Wheel SHA256: 723e8373d2288d60cad09f1aaf813f65bb2b245769c17808e0090b81ae3fb13e.
- `openjiuwen==0.1.19`: chosen core version, containing the actual Swarmflow runtime and model factory. Wheel SHA256: cfe93af9642325adaabbac1b09630527d181a3af14b4d9e7b91fe1f777f7bf53.
- Full WorkSwarm/core dependency resolution succeeded on Python 3.12 (233 packages); core-only install succeeded in `/tmp/researchpilot-preflight312` (158 packages).
- Successfully imported `run_swarmflow`, `preprocess_swarmflow`, `WorkflowObserver` and `init_model`; then executed one real structured-output Swarmflow agent with gpt-6-astra. The result matched the requested schema/value, five official progress events were emitted, and the budget ledger recorded 452 tokens in approximately 2.01 s. See `swarmflow-probe.json`. This is a minimal integration check, not a complete research run or HITL test.
- The standalone `jiuwenswarm-process-sdk` was not found on PyPI and is not a first-release dependency.
- Latest PyPI openjiuwen at lookup was 0.1.19.post2, whereas WorkSwarm 0.2.7 pins 0.1.19; keep a coherent tested version set.

## Authorized provider checks

Used OPENAI_API/API_KEY privately from `.env`. No secret or provider address is stored in these reports.

- `/models` succeeded and returned 20 model identifiers.
- `gpt-6-astra`: real short chat generation succeeded, exact requested marker returned, 29 reported total tokens, approximately 1.66 s. It is the user's explicit first choice.
- `gpt-5.6-sol`: the same short generation succeeded, 29 reported total tokens, approximately 1.29 s; available tested fallback.
- `gpt-5.4-mini`: the probe returned HTTP 400. This does not establish a general capability claim or exact cause; do not select it as a verified fallback.

These checks establish endpoint connectivity and basic generation, not full research quality, tool-calling compatibility, long-context behavior or price.

## Local environment and competition evidence

The system interpreter `/usr/bin/python3` is 3.12.3; explicit selection is necessary because `uv --python python3` selected 3.14.7. Four logical CPUs, Node/npm, uv, pdflatex and xelatex are available. Original root Python dependencies were sparse; all preflight installation was isolated under `/tmp`.

The local Chinese competition PPT template has seven slides; slides 2–4 specify submission content, and slide 6 requires a real prototype. Saved deadline information conflicts (October 30 vs 31), so target October 30 for the initial submission.
