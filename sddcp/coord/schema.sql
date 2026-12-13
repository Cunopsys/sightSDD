-- Координационное состояние (контракт COORDINATION v0.5, см. docs/coordination-contract.md).
-- Истина об исполнении: lease'ы, завершения до merge, счётчики, события. Знание сюда не пишется.
-- Применяется ТОЛЬКО командой `sdd coord init`: идемпотентные миграции,
-- в конце — версия схемы в coord_meta. Клиенты при открытии лишь сверяют версию.
-- Версии схемы — по строке на каждую, текущая первой:
-- Версия схемы: 7 — coord_project_state: состояние проекта, которое пишет только сборщик; индексы events по
--   цели и по lease_id событий released.
-- Версия схемы: 6 — merge_requests: tested_sha/merged_sha — головы, на которых проверки ФАКТИЧЕСКИ шли и
--   которая ФАКТИЧЕСКИ влита.
-- Версия схемы: 5 — merge_requests: очередь влития с base_sha/head_sha и состоянием заявки.
-- Версия схемы: 4 — coord_meta, idempotency PK = project+key, TTL.

CREATE TABLE IF NOT EXISTS coord_meta (
    key         text PRIMARY KEY,
    value       text NOT NULL
);

CREATE TABLE IF NOT EXISTS coord_seq (
    namespace   text NOT NULL,
    kind        text NOT NULL,
    value       bigint NOT NULL DEFAULT 0,
    PRIMARY KEY (namespace, kind)
);

CREATE TABLE IF NOT EXISTS leases (
    project     text NOT NULL,                  -- цели project-scoped: один target в разных проектах — разные lease'ы
    target      text NOT NULL,                  -- task:<spec>#T-NN | resource:kind:name | spec:<id> | slug:<id>
    lease_id    uuid NOT NULL UNIQUE,
    holder      text NOT NULL,                  -- org/team/user/agent/session
    intent      text,
    resources   text[] NOT NULL DEFAULT '{}',   -- footprint для ready(): kind:name
    acquired_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    renewed_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at  timestamptz NOT NULL,
    PRIMARY KEY (project, target)
);
CREATE INDEX IF NOT EXISTS leases_holder_idx  ON leases (holder);
CREATE INDEX IF NOT EXISTS leases_expires_idx ON leases (expires_at);

-- Сделано, но ещё не отражено в файлах (release(done) до merge): ready() исключает такие цели.
CREATE TABLE IF NOT EXISTS completed (
    project     text NOT NULL,
    target      text NOT NULL,
    holder      text NOT NULL,
    at          timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (project, target)
);

CREATE TABLE IF NOT EXISTS events (
    cursor      bigserial PRIMARY KEY,          -- монотонный курсор changes(); порядок = порядок коммитов (advisory lock проекта)
    project     text NOT NULL,
    ts          timestamptz NOT NULL DEFAULT clock_timestamp(),
    kind        text NOT NULL,                  -- claimed | released | expired | decision | spec_status | resource_changed | merged | allocated
    target      text,
    holder      text,
    payload     jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS events_project_cursor_idx ON events (project, cursor);
CREATE INDEX IF NOT EXISTS events_ts_idx ON events (ts);
-- Чтения событий одной цели и поиск снятия лизы (`has_release`, `done_lease_ids`, `lease_predecessors`,
-- `release_fact`, `targets_for_leases`, `mr_events`) идут по индексу, а не проходом по всем событиям проекта.
-- Второй индекс частичный: его предикат совпадает с литералом `kind = 'released'` этих запросов.
CREATE INDEX IF NOT EXISTS events_project_target_kind_idx ON events (project, target, kind);
CREATE INDEX IF NOT EXISTS events_released_lease_idx ON events (project, (payload->>'lease_id'))
    WHERE kind = 'released';

-- Состояние проекта, которое пишет только сборщик (`gc`): ключ `events_horizon` — наибольший курсор, снятый
-- сборщиком (горизонт ленты, `oldest_cursor` ответа `changes`, — следующий за ним), — и метка суточного
-- прохода. Клиентской операции записи нет. Значение — текст, как в coord_meta: `events_horizon` читается
-- приведением к bigint и при записи не уменьшается (GREATEST).
CREATE TABLE IF NOT EXISTS coord_project_state (
    project     text NOT NULL,
    key         text NOT NULL,
    value       text NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (project, key)
);

-- Идемпотентность всех мутаций: ключ project-scoped, живёт 24 ч (снимается в реапе / gc).
CREATE TABLE IF NOT EXISTS idempotency (
    project     text NOT NULL,
    key         text NOT NULL,
    op          text NOT NULL,                  -- claim | renew | release | emit | allocate
    response    jsonb NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at  timestamptz NOT NULL DEFAULT clock_timestamp() + interval '24 hours',
    PRIMARY KEY (project, key)
);

-- Очередь влития: заявка — запись, а не сообщение. `base_sha` — ревизия,
-- против которой шли проверки; `head_sha` — предъявленная голова. Расхождение головы и заявки
-- останавливает влитие, поэтому оба поля обязательны и хранятся рядом с состоянием.
CREATE TABLE IF NOT EXISTS merge_requests (
    project     text NOT NULL,
    id          text NOT NULL,                  -- короткий человекочитаемый идентификатор заявки
    spec        text NOT NULL,                  -- спека, чью ветку вливаем
    lease_id    uuid,                           -- лиза работы; мертва → заявка не переходит в merged
    base_sha    text NOT NULL,                  -- <remote>/main, против которого гонялись гейты
    head_sha    text NOT NULL,                  -- голова ветки на момент постановки заявки
    state       text NOT NULL,                  -- enqueued | tested | merged | rejected
    tested_sha  text,                            -- голова, на которой ФАКТИЧЕСКИ шли гейты (после rebase и штампа)
    merged_sha  text,                            -- голова, которая ФАКТИЧЕСКИ влита (ответ fast-forward)
    gate_result jsonb NOT NULL DEFAULT '{}'::jsonb,   -- вердикт гейтов как данные, а не текст лога
    attempts    int  NOT NULL DEFAULT 0,        -- сколько раз заявка возвращалась
    created_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (project, id)
);
CREATE INDEX IF NOT EXISTS merge_requests_project_state_idx ON merge_requests (project, state);

-- Миграция 3 → 4: старая idempotency имела PK (key) без project/expires_at.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_schema = current_schema() AND table_name = 'idempotency' AND column_name = 'project') THEN
        ALTER TABLE idempotency ADD COLUMN project text NOT NULL DEFAULT '';
        ALTER TABLE idempotency ADD COLUMN expires_at timestamptz NOT NULL
            DEFAULT clock_timestamp() + interval '24 hours';
        ALTER TABLE idempotency DROP CONSTRAINT IF EXISTS idempotency_pkey;
        ALTER TABLE idempotency ADD PRIMARY KEY (project, key);
    END IF;
END $$;

-- Миграция 5 → 6: поля для ПРОВЕРЕННОЙ и ВЛИТОЙ головы в merge_requests; без них заявка, дошедшая
-- до merged, называла бы голову, которой уже нет. Колонки nullable без
-- DEFAULT: для заявок, закрытых до миграции, этих сведений не существует, и выдумывать их подстановкой
-- `head_sha` нельзя — ровно то расхождение, из-за которого поля и заводятся.
-- Условие стоит У КАЖДОЙ колонки, а не одно на две: проверка наличия только `tested_sha` с добавлением обеих
-- оставила бы без второй колонки базу, где по любой причине появилась только первая, — и молча: это тот же
-- класс «проверили одно, сделали другое», от которого эти колонки и защищают.
-- `ADD COLUMN IF NOT EXISTS` снимает и сам DO-блок: условие больше не
-- нужно выражать прозой, его выражает оператор.
ALTER TABLE merge_requests ADD COLUMN IF NOT EXISTS tested_sha text;
ALTER TABLE merge_requests ADD COLUMN IF NOT EXISTS merged_sha text;

-- Версия штампуется кодом (`init_schema`) ТОЛЬКО после проверки формы таблиц (check_shape): PK таблиц из EXPECTED_PKS.
