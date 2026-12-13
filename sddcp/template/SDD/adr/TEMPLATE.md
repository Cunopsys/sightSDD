# ADR-{{YYYYMMDD}}-{{SLUG}}: {{TITLE}}

> **Status:** Proposed | Accepted | Superseded
> **Date:** {{DATE}} · **Author:** {{AUTHOR}}
> **Supersedes:** — · **Superseded by:** —

## Y-Statement

> In the context of {{SITUATION}},
> facing {{CONCERN}},
> we decided {{DECISION}}
> to achieve {{GOAL}},
> accepting {{TRADEOFF}}.

## Options Considered

| Option | Pros | Cons |
|--------|------|------|
| {{OPTION_1}} | {{PROS}} | {{CONS}} |
| {{OPTION_2}} | {{PROS}} | {{CONS}} |
| Do nothing | {{PROS}} | {{CONS}} |

## Decision

{{DECISION_DETAIL}}

## Consequences

**Positive:** {{POSITIVE}}
**Negative:** {{NEGATIVE}}

## Related

- Spec: {{SPEC_LINK}}

<!-- ADR append-only: решение изменилось → новый ADR со ссылкой Supersedes,
     в старом проставить Superseded by. Y-Statement/Options/Decision/Consequences не меняются —
     `sdd validate` и CI (commit-range) отвергают такие правки. Уточнение без смены решения —
     `sdd adr amend <stem> --spec <id> --title … --text …`: датированный раздел «Уточнения» + событие decision. -->
