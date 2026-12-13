---
id: {{ID}}
doc: plan
status: draft
resources: []        # kind:name from the resource registry (specs/resources.md)
---

# Plan: {{TITLE}} (AI feature)

## Approach

{{APPROACH}}

## Model Selection

<!-- Model selection is an architectural decision → an ADR comparing alternatives. -->

| Parameter | Value |
|----------|----------|
| Primary model | {{MODEL}} ({{HOSTING}}: API / self-hosted) |
| Fallback model | {{FALLBACK_MODEL}} or degrade to {{DEGRADED_MODE}} |
| Context / limits | {{CONTEXT_BUDGET}} |
| ADR | adr/{{YYYYMMDD}}-model-selection.md |

## Prompt Strategy

- Prompt structure: {{PROMPT_STRUCTURE}}
- Prompt storage: {{PROMPT_LOCATION}} (versioned with the code)
- Response parsing: {{OUTPUT_FORMAT}} (structured output / JSON schema / text)

## Evaluation

<!-- An AI feature requires evaluation to qualify as done (ai DoD profile). -->

- Evaluation dataset: {{DATASET}} ({{SIZE}} examples, location: {{DATASET_LOCATION}})
- Metrics: match the quality criteria (AIQ) in requirements
- Run: {{EVAL_COMMAND}}
- Baseline for comparison: {{BASELINE}}

## Data & Privacy

- Data sent to the model: {{DATA_SENT}}
- PII: {{PII_HANDLING}}

## Testing Strategy

- Unit: response parsing, fallback logic (with recorded model responses, offline)
- Integration: {{INTEGRATION_SCOPE}}
- Evaluation: run the suite on each prompt/model change

## Rollback

- Trigger: {{ROLLBACK_TRIGGER}} (for example, AIQ-01 below threshold / cost above budget)
- Steps: {{ROLLBACK_STEPS}} (feature flag → degraded mode)

## Observability

| Metric | Type | Alert threshold |
|---------|-----|--------------|
| p95 model call latency | histogram | {{THRESHOLD}} |
| share of fallback responses | gauge | {{THRESHOLD}} |
| cost / hour | counter | {{THRESHOLD}} |

## Dependencies

- {{DEPENDENCY_1}}
