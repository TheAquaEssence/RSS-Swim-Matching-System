# Domain documentation

## Layout and reading rules

This repository uses a single-context layout:

- GLOSSARY.md at the repository root for domain vocabulary.
- docs/adr/ for architecture decision records.

Before exploring a domain area, read the glossary and relevant ADRs
when present. If absent, proceed silently; create them lazily through
domain modeling when terms or decisions are resolved.

Read docs/product-contract.md for confirmed requirements and pending
decisions, and docs/decisions.md for existing decision records.
Preserve these documents and their authority when adding domain docs.

## Vocabulary and decisions

Use glossary terms consistently in issues, proposals, code, and tests.
When a needed term is missing, check existing project terminology
before proposing a glossary addition.

Explicitly identify conflicts with existing ADRs or confirmed product
decisions. Distinguish proposed changes from approved requirements
and implemented behavior.
