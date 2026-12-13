---
id: constitution
status: draft
owner: {{OWNER}}
---

# Project Constitution

> Immutable project principles. The agent fills this in during Phase 1 for approval at GATE 1.
> Changes after approval require a rationale, owner review and reapproval (the validator will
> require it when the hash changes). Record significant changes in an ADR.
> Keep build/test/lint commands ONLY in AGENTS.md. Do not duplicate them here.

## Article I: Technology Stack

- Language: {{LANGUAGE_AND_VERSION}}
- Framework: {{FRAMEWORK_AND_VERSION}}
- Database: {{DATABASE_AND_VERSION}}
- Package Manager: {{PACKAGE_MANAGER}}

## Article II: Architecture Principles

<!-- Technical principles. Keep product principles (AP-NN) in prd/core.md only. -->
- {{ARCH_PRINCIPLE_1}}
- {{ARCH_PRINCIPLE_2}}

## Article III: Testing

- Approach: {{TESTING_APPROACH}}
- Minimum coverage: {{COVERAGE_PERCENT}}%
- Strategy: {{TESTING_STRATEGY}}

## Article IV: Code Standards

- Formatter: {{FORMATTER}}
- Linter: {{LINTER}}
- {{CODE_STANDARD_1}}
- {{CODE_STANDARD_2}}

## Article V: Security

- {{SECURITY_RULE_1}}
- Never hardcode secrets
- Use OWASP Top 10 as a baseline

## Article VI: Performance Budgets

<!-- Global budgets. Put feature-specific metrics in the corresponding specification’s plan.md. -->
- {{PERF_BUDGET_1}}
