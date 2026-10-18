# Third-party components and provenance

ResearchPilot incorporates a curated AutoResearchClaw scientific core and uses the
actual official openJiuwen Swarmflow runtime. Dr. Claw and AI-Scientist-v3 remain
product/workflow references; their code and UI resources are not distributed here.

## Incorporated AutoResearchClaw source

- Upstream: <https://github.com/aiming-lab/AutoResearchClaw>
- Commit: `be4ba4755bf1b52220f25e13b2293b5956590070`
- Tree: `06deee20510ad5a2f9b9e82718882ea3723c383f`
- Downloaded archive SHA-256: `d09e6654177273a4f9dca208b2787c04c6d0b77a703b953ea7e7e11206b3e9fd`
- Local distribution: `researchclaw-core==0.5.0+researchpilot.1`
- Source: `vendor/autoresearchclaw-core/`
- Copyright/license: Aiming Lab, MIT. Preserve its LICENSE and individual
  template/style notices when redistributing sources or publication resources.

This is a curated, modified incorporation, not an unmodified upstream CLI release.
ResearchPilot owns persistent scheduling and exact-result manual approvals. Local
ports replace direct provider calls and generated-code host execution. Publication
requires a compiled current PDF and read-only final verification; citation repairs
return through versioned writing/export instead of modifying a previously compiled
candidate. The vendor provenance/patch record describes the incorporated files.

## Runtime and development dependencies

| Component | Use | Upstream license |
| --- | --- | --- |
| openjiuwen 0.1.19 | Official Swarmflow workers/model runtime | Apache-2.0 |
| FastAPI, Starlette, Uvicorn | HTTP API | MIT / BSD-3-Clause |
| Pydantic | Typed API/data validation | MIT |
| HTTPX, arxiv | Public literature retrieval and HTTP | BSD-3-Clause / MIT |
| PyYAML | Upstream configuration/research plans | MIT |
| python-dotenv | Private backend configuration | BSD-3-Clause |
| python-multipart | Upload parsing | Apache-2.0 |
| NumPy, SciPy, pandas, scikit-learn | Scientific CPU computation | BSD-3-Clause |
| Matplotlib | Scientific figures | PSF-based |
| React, React DOM | Workbench | MIT |
| lucide-react | Icons | ISC |
| react-markdown, remark-gfm | Source/process document views | MIT |
| TypeScript, Vite, React Vite plugin | Frontend build | Apache-2.0 / MIT |
| pytest, pytest-asyncio, Ruff | Development validation | MIT / MIT / MIT |
| python-pptx, Pillow, Playwright | Presentation and artifact/browser validation | MIT / HPND / Apache-2.0 |

Exact versions and transitive dependencies are in `uv.lock`,
`frontend/package-lock.json` and `deploy/containers/requirements.lock`. The execution
image also distributes Debian/TeX Live, fonts and Poppler under their respective
licenses; preserve package notices. This table is not a complete transitive
software bill of materials.

ResearchPilot uses the Apache-2.0 `openjiuwen==0.1.19` library underlying
JiuwenSwarm/WorkSwarm, not the independent WorkSwarm desktop application or IM
connectors. Retain the installed openJiuwen distribution's LICENSE and NOTICE.
Dr. Claw's GPL/AGPL implementation is not incorporated. AI-Scientist-v3's
Apache-2.0 implementation is not incorporated.
