# Tasks: {{TITLE}} (AI feature)

> tasks.md заполняется из plan.md до gate3 (Phase 3 в SDD/AGENTS.md). Формат:
> `- [ ] T-NN [приоритет] описание → REQ-NN/AIQ-NN (deps: ...)`

## Phase A: Foundation

- [ ] T-01 [P0] Клиент модели + конфигурация (таймауты, ретраи) → REQ-01 (deps: —)
- [ ] T-02 [P0] Промпт-шаблоны (расположение — по plan.md) → REQ-01 (deps: —) [P]
- [ ] T-03 [P0] Парсинг/валидация ответов модели → REQ-01 (deps: T-01)

## Phase B: Core

- [ ] T-04 [P0] Основной пайплайн фичи → {{REQ}} (deps: T-03)
- [ ] T-05 [P0] Fallback-поведение → {{REQ}} (deps: T-04)

## Phase C: Quality

- [ ] T-06 [P0] Eval-набор + прогон, метрики качества → {{REQ}} (deps: T-04)
- [ ] T-07 [P1] Мониторинг: latency, fallback rate, стоимость (deps: —)
- [ ] T-08 [P1] Прогон DoD-профиля ai (deps: T-07)
