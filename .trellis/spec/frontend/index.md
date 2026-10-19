# Frontend Development Guidelines

> Best practices for frontend development in this project.

---

## Overview

ResearchPilot uses React 18, TypeScript, Vite and source-owned shadcn/Radix
components with Tailwind for a Chinese research workbench.
The project-specific contract below is authoritative; the older generic guides
remain bootstrap scaffolding.

## Pre-Development Checklist

Read [Workbench contracts](./workbench-contracts.md), the backend research
contract, and the shared cross-layer guide before changing API consumers.
Task settings and selected review stages are defined in
[Task settings](../backend/task-settings.md).

## Quality Check

Run `npm --prefix frontend run typecheck` and `npm --prefix frontend run build`.
Check changed interactions against the actual local backend at desktop/mobile widths.

---

## Guidelines Index

| Guide | Description | Status |
|-------|-------------|--------|
| [Workbench Contracts](./workbench-contracts.md) | API, SSE, controls and scientific display rules | Implemented |
| [Directory Structure](./directory-structure.md) | Module organization and file layout | To fill |
| [Component Guidelines](./component-guidelines.md) | Component patterns, props, composition | To fill |
| [Hook Guidelines](./hook-guidelines.md) | Custom hooks, data fetching patterns | To fill |
| [State Management](./state-management.md) | Local state, global state, server state | To fill |
| [Quality Guidelines](./quality-guidelines.md) | Code standards, forbidden patterns | To fill |
| [Type Safety](./type-safety.md) | Type patterns, validation | To fill |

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
