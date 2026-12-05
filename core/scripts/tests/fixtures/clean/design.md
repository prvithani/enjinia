# Design

```yaml
components:
  - name: ingress
    layer: infra
    owns: [webhook-request]
    depends_on: [inbox]
    realizes: [FR-1, INV-2]
    kind: glue
  - name: inbox
    layer: persistence
    owns: [inbox-row]
    depends_on: []
    realizes: [INV-2]
    kind: mechanism
    enforces: [INV-2]
  - name: applier
    layer: domain
    owns: [order]
    depends_on: [inbox]
    realizes: [INV-1]
    kind: policy
    enforces: [INV-1]
model_cases:
  - case: a crash between the inbox write and the acknowledgement
    model: models/ingest.tla:1
  - case: two partners send the same order
    model: none
    decision: (user 0001)
```
