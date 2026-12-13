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

<!-- ADRs are append-only. If the decision changes, create an ADR with a Supersedes link
     and add Superseded by to the previous ADR. Leave Y-Statement/Options/Decision/Consequences unchanged.
     `sdd validate` and CI (commit-range) reject changes to those sections. To clarify the existing decision, run
     `sdd adr amend <stem> --spec <id> --title … --text …` to add a dated Clarifications section and emit a decision event. -->
