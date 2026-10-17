# ResearchPilot implementation coordination contract

This contract refines the approved design so parallel implementation has a shared boundary. Changes must be coordinated between owners; do not silently invent incompatible wire formats.

## File ownership

- Backend/runtime worker: root pyproject.toml, .gitignore, .env.example, backend/researchpilot/{__init__,config,schemas,storage,api,service,cli}.py, backend/researchpilot/agents/**, tests/test_api.py, tests/test_storage.py, tests/test_runtime.py. Own dependency declaration; main installs them and may generate uv.lock.
- Science worker: backend/researchpilot/tools/**, tests/test_science.py and science fixture data. Do not edit shared schemas or pyproject; request needed deps from backend/main.
- Frontend worker: frontend/** exclusively, including package files and frontend tests. Main may capture browser screenshots.
- Coordinator: docs, scripts, deliverables, task/spec updates, integration checks, lock generation, git and final review. A later worker will generate competition documents/PPT from actual results.

## Public REST contract

Run creation: POST /api/runs with {topic: string, dataset: "wine"|"digits"|"upload:<dataset_id>", mode: "auto"|"guided", language: "en"|"zh", model?: string, budgets?: {max_calls:int,max_tokens:int,cpu_seconds:int}}. Defaults: wine,auto,en,gpt-6-astra; budgets24/80000/1200. Returns full RunSnapshot. POST does not block for completion.

GET /api/runs -> {runs: RunSnapshot[]} (newest first). GET /api/runs/{id} -> RunSnapshot. Pause/resume/cancel POST -> snapshot. POST /api/runs/{id}/interventions body {instruction:string,restart_from?:"literature"|"plan"|"writing"} -> snapshot, increments revision and records effects; if active, queue/apply at safe boundary. Guided resume accepts {instruction?:string}; no-body resume is also valid.

GET /api/health -> {status, framework, version}. GET /api/config/public -> {configured:boolean,default_model:string,fallback_models:string[],datasets:[{id,name,description}],default_budgets:...} with no secrets.

GET /api/runs/{id}/events?after=N: SSE default message frames, id = event seq, data = Event JSON, heartbeat comments. RunSnapshot contains recent events for initial rendering. UI can refresh GET snapshot on events; don't create its own state-machine truth.

GET /api/runs/{id}/artifacts -> {artifacts:Artifact[]}. GET /api/artifacts/{artifact_id} serves safe file based on stored ID. GET /api/runs/{id}/export returns ZIP of valid artifacts (including unaffected earlier revisions). POST /api/datasets uses multipart file plus target_column string; returns {id,name,rows,columns:string[],target_column}; upload dataset key = upload:<id>.

Errors: {error:{code,message,recoverable}} with suitable HTTP status; no raw credentials/tracebacks.

## RunSnapshot fields

id,topic,status,current_stage,active_revision:int,mode,language,dataset,requested_model,actual_models:string[],created_at,updated_at,budgets,usage:{calls,tokens,cpu_seconds},last_event_seq,error:null|{code,message,recoverable}.

stages:[{key,title,status,detail?}]. Keys/order: brief,literature,plan,experiment,analysis,writing,review,export. Stage status: pending,running,completed,failed,stale,waiting_for_user.

brief: object|null, plan: object|null, sources: Source[], experiments: object|null, analysis: object|null, paper_markdown:string|null, review: object|null, artifacts:Artifact[], interventions:[{id,instruction,revision_id,restart_from,created_at}], events:Event[].

Status: queued,running,waiting_for_user,pausing,paused,completed,failed,cancelled. No misleading fake completed/demo state.

Event: {schema_version:1,run_id,revision_id:string,attempt_id,seq,kind,timestamp,stage,payload:object}; event revision strings use <run-id>:r<number>.
Artifact: {id,run_id,revision_id:int,stage,kind,name,relative_path,sha256,state:"valid"|"stale"|"failed",created_at,download_url:string}. Intervention revision_id is also an integer. Kinds include paper_markdown,paper_pdf,latex,bibtex,figure,results_csv,experiment_code,plan_json,evidence_json,source_json,other.
Source: {id,title,authors:string[],year:int|null,doi:string|null,url,abstract:string|null,verification_status,available_text_scope,provider,retrieved_at}. Additional scientific/provenance fields are allowed.

## Science tools callable boundary

Implement normal Python functions, independent of HTTP/run storage. Use JSON-compatible dicts plus pathlib paths. They are called from backend orchestration; use official Swarmflow agents for planning/writing/review and tool invocations. Narrow tools can also be registered as framework ToolCards. The library must not read .env.

- `researchpilot.tools.literature.search_literature(query: str, limit: int = 6) -> list[dict]` (async). Public scholarly metadata search with real IDs, deduplication, retrieved abstracts when available, bounded HTTP timeouts, explicit unavailable error. No canned papers presented as live search.
- `researchpilot.tools.experiments.ExperimentPlan`: validated model for dataset,models,sample_fractions,missing_rates,imputations,seeds. Models logistic_regression/random_forest, imputations median/knn, bounded grids; optional CSV path/target for uploaded data. Backend may ask this model for JSON schema then validate LLM plan. Science worker defines exact fields/defaults and informs backend immediately.
- `researchpilot.tools.experiments.run_experiments(plan:dict, output_dir:Path, *, deadline_seconds:int=1200, cancelled:Callable[[],bool]|None=None) -> dict`. Produce real raw/aggregated measurements, fixed splits and reproducible code/config. CLI `python -m researchpilot.tools.experiments --plan <json> --output <dir> --deadline-seconds N` writes results.json. Backend runs CLI in a process with clean environment and can terminate it. Use no network/data downloads in CPU experiments.
- `researchpilot.tools.analysis.analyze_results(results:dict, output_dir:Path) -> dict`. Save figures and summary/claim records, return relative artifact paths and measured summaries.
- `researchpilot.tools.manuscript.render_manuscript(sections:dict, results:dict, sources:list[dict], analysis:dict, output_dir:Path, language:str="en") -> dict`. Sections: title,abstract,introduction,related_work,methods,results,discussion,conclusion,limitations (strings). Add authoritative measured tables/figures and bibliography; reference syntax [@source_id]. Save paper.md/paper.tex/references.bib and PDF when compilation succeeds. Return {paper_markdown,files:[{path,kind,name}],verification:dict,pdf_error?:string}. Never execute shell/code from model output. Escape LaTeX. Keep visible distinction between citation existence and claim support.

The worker may refine science return dicts as needed but document them in tools/README.md and notify backend before its call sites are finalized. Experiments are immutable per revision and expose exact metric rows for UI.

## Implementation quality expectations

Prefer cohesive modules and useful tests: train-only preprocessing, comparable deterministic splits, no unsupported values/false metrics, cancellation semantics, input invalidation, path safety, no secrets in bundles, actual framework execution evidence. Test fixtures must be labelled, never replace the real demo. Existing backend/frontend spec files are templates; follow substantive shared guides and task research rather than inventing pre-existing conventions.
