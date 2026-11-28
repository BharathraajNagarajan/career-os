# ADR-018: Home built on attention providers

- Status: Accepted
- Date: 2026-09-29
- Source: docs/spec/phase-0-spec.md

## Context

Home must be useful early and grow without a redesign.

## Decision

Modules publish typed attention items; Home ranks them deterministically and serves them from one aggregated endpoint.

## Alternatives considered

A bespoke dashboard per phase.

## Consequences

The early Home is the final Home; Gmail and future modules plug in.

## Implementation note (Task 10)

Built as specified, with no new tables. `app/home/` holds the provider protocol, the registry and the aggregated `GET /api/v1/home` endpoint; each owning module registers its own provider (`actions`, `applications`, `opportunities`, `review`, `interactions`) in `app/home_registry.py`, so Gmail and Evaluation add providers without touching Home. Ranking is deterministic, a failing provider marks only its own group, and Home never calls the model gateway or writes a row. Details, measured latency and the choices that translate the spec are in [docs/architecture/home.md](../architecture/home.md).
