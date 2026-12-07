# Design: <feature label>

Status: draft | approved <date>

## Overview

<the shape of the solution in a few sentences; which concept it realizes>

## Components

<!-- trace_check reads this block. Fields:
     name, layer (pack layers.yaml), kind (mechanism | policy | glue),
     responsibility (one sentence), owns (data entities), exposes (contract),
     depends_on (component names), realizes (requirement and invariant ids),
     pattern (name and reason, or none), domain (pack), second_user
     (mechanism only), enforces (invariant ids; say how in responsibility).
     model_cases: with a formal invariant, each case the design changes that
     the model could break; model is file:line or none; a none case needs
     a cited decision of the human. -->

```yaml
components:
  - name: <name>
    layer: domain
    kind: policy
    responsibility: <one sentence>
    owns: []
    exposes: []
    depends_on: []
    realizes: [FR-1]
    pattern: none
    domain: backend
    enforces: []
model_cases:
  - case: <a case the design changes>
    model: <models/x.tla:line | none>
    decision: (user <id>)
```

## Flows

<one numbered sequence per main flow, naming components and contracts>

## Slices

<each slice usable on its own; the first is the walking skeleton>

| Slice | Delivers | Components | Usable because |
|---|---|---|---|

## Existing code

<existing mode: what is refactored first (as its own slice) and why>
