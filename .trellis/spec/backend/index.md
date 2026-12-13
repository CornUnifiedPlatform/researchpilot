# Backend Development Guidelines

> Best practices for backend development in this project.

---

## Overview

ResearchPilot is a Python/FastAPI application with SQLite persistence and real
openJiuwen Swarmflow execution. The project-specific contract below is authoritative;
the older generic layer guides remain bootstrap scaffolding.

## Pre-Development Checklist

Read [Research contracts](./research-contracts.md), the shared cross-layer guide,
and `backend/researchpilot/tools/README.md` when changing scientific tools.
For the approved 23-stage redesign also read [Versioned workflow contracts](./workflow-v2.md),
which supersede the legacy stage/checkpoint/publication restrictions.
Read [Task settings](./task-settings.md) for mode changes, selected review stages
and budget mutation contracts.

## Quality Check

Run `.venv/bin/ruff check backend tests scripts` and `.venv/bin/pytest -q`.
Changes crossing the API also require the frontend build and a real flow check.

---

## Guidelines Index

| Guide | Description | Status |
|-------|-------------|--------|
| [Research Contracts](./research-contracts.md) | Executable API, state, evidence and runtime rules | Implemented |
| [Service Deployment](./service-deployment.md) | Persistent frontend/API services, ports and independent restarts | Implemented |
| [Task Settings](./task-settings.md) | Mode switching, selected review stages and versioned resource limits | Implemented |
| [Directory Structure](./directory-structure.md) | Module organization and file layout | To fill |
| [Database Guidelines](./database-guidelines.md) | ORM patterns, queries, migrations | To fill |
| [Error Handling](./error-handling.md) | Error types, handling strategies | To fill |
| [Quality Guidelines](./quality-guidelines.md) | Code standards, forbidden patterns | To fill |
| [Logging Guidelines](./logging-guidelines.md) | Structured logging, log levels | To fill |

---

## How to Fill These Guidelines

For each guideline file:

1. Document your project's **actual conventions** (not ideals)
2. Include **code examples** from your codebase
3. List **forbidden patterns** and why
4. Add **common mistakes** your team has made

The goal is to help AI assistants and new team members understand how YOUR project works.

---

**Language**: All documentation should be written in **English**.
