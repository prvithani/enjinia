# Triage: <feature label>

- Ticket: <tracker id and link, or source>
- Problem: <at most 5 lines>
- Mode: new | existing
- Entry stage: <n> because <reason>
- Size: small | medium | large because <reason>
- Packs: backend[, ...]
- Feature folder: <path>, because <reason if not docs/specs/<feature>/>
- Ownership: <other sessions or branches on this code; read-only if any>
- Horizon: target | stopgap until <design>, expected life <estimate>
- Overloaded terms: <term>: <meaning A> vs <meaning B>
- Autonomy: L1 | L2 | L3 because <reason>

## Check

<!-- The adapter reads this block. One entry per repo and branch:
     repo (path to its working tree, relative to this folder, or absolute),
     branch, tests (test dirs relative to the repo), test_names (the
     language of the tests; the pack's verification.md names it), layers
     (optional, relative to the repo; default the backend pack's
     layers.yaml). -->

```yaml
check:
  - repo: ../../..
    branch: <branch>
    tests: [test]
    test_names: <language>
```

## Blast radius

- <namespace or file>: <why it is affected> (<file:line>)
