---
id: constitution
status: draft
owner: {{OWNER}}
---

# Project Constitution

> Неизменяемые принципы проекта. Заполняется агентом на Phase 1, одобряется на GATE 1.
> Изменение после одобрения: обоснование + ревью владельца + пере-approve (валидатор
> потребует его сам — хеш изменится). Значимые изменения фиксируются ADR.
> Команды build/test/lint живут ТОЛЬКО в AGENTS.md (здесь не дублируются).

## Article I: Technology Stack

- Language: {{LANGUAGE_AND_VERSION}}
- Framework: {{FRAMEWORK_AND_VERSION}}
- Database: {{DATABASE_AND_VERSION}}
- Package Manager: {{PACKAGE_MANAGER}}

## Article II: Architecture Principles

<!-- Технические принципы. Продуктовые принципы (AP-NN) — в prd/core.md, не дублировать. -->
- {{ARCH_PRINCIPLE_1}}
- {{ARCH_PRINCIPLE_2}}

## Article III: Testing

- Подход: {{TESTING_APPROACH}}
- Минимальное покрытие: {{COVERAGE_PERCENT}}%
- Стратегия: {{TESTING_STRATEGY}}

## Article IV: Code Standards

- Formatter: {{FORMATTER}}
- Linter: {{LINTER}}
- {{CODE_STANDARD_1}}
- {{CODE_STANDARD_2}}

## Article V: Security

- {{SECURITY_RULE_1}}
- Secrets никогда не хардкодятся
- OWASP Top 10 как baseline

## Article VI: Performance Budgets

<!-- Глобальные бюджеты. Метрики конкретных фич — в plan.md их спеков. -->
- {{PERF_BUDGET_1}}
