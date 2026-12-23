# Trace a requirement in Git

[Русский](requirement-trace.md)

A favorites task references two requirements, but the journal contains a single test result. Start with one requirement and then look up the other requirements assigned to its task.

```sh
sdd trace feat-favorites#REQ-01 --ref main
sdd trace feat-favorites#T-01 --ref main --json
```

Use a spec ID and revision from your project. The command accepts numbered REQ, NFR and T keys. The default revision is HEAD. The local report reads a committed tree and its history without switching branches. It runs without graph or coordination servers and excludes uncommitted changes.

## Reading the result

- In JSON, `project`, `spec`, `uid`, `target`, `commit` and `tree` identify the scope. Some identifiers can be missing in older projects. `source` points to the main document and `origins` lists its declared origins.
- The task line links `requirements` and `tasks`. Looking up a task returns the requirements listed on it. Each task includes its local dependencies, completion mark and declared task or plan resources.
- `changes` lists reachable commits with an unambiguous spec trailer. This may include documentation changes. The trailer alone cannot attribute a commit to an individual requirement.
- `evidence` includes the recorded result, author and journal location, including earlier attempts. `recorded` holds the recorded abbreviation and `sha` is the full reachable commit ID or null. A `spec` scope describes an overall result. A journal entry alone cannot prove execution. A recorded `review ok` does not grant permission to start another task.
- `difference` compares the recorded commit to the requested revision. Values are `exact` for the same commit, `same_tree` for identical content, `journal_only` when only the spec journal changed, `changed` for other changes and `unknown` for insufficient evidence. Comparisons against a merge's second parent appear separately in `merge_tips`. These comparisons never transfer approval to a new SHA.
- `integrations` separates the integrator record, reachable merge parents and spec commits introduced by the second parent. The record supplies the branch name. Git cannot authenticate its name or destination. `status_transition` reports a recorded document status transition in Git without evaluating authority or gate validity.

Exit code 0 means the object was found. Check `gaps` first. For example, `no_explicit_test_link` means the records cannot identify an individual test for the requirement. Invalid keys, missing revisions and read errors return exit code 2 with an `error` field in JSON mode. Save the full SHA and use a full clone for reproducible results.

If a branch and tag share a name, use a full ref such as `refs/heads/main`. Use a clone without replacement refs. A shallow clone cannot establish a status transition.

### Which results belong to the target?

Check `evidence[].relation` in JSON. Start with failed `direct` results. A row marked `other` was verified for a different task and requirement pair (`other_task`, `other_req`). The value `spec` denotes a general record. The value `unresolved` means the label could not be verified. For compatibility the older `scope` field groups `other` and `unresolved` together. The journal size is not a test count for the selected requirement.

`status_transition.by` names the author of the status change commit. In local approvals mode, `local_approval.by` names the reviewer recorded in the latest matching gate entry if its document hash matches the selected revision. Without a verified record, `local_approval` is `null`. A mismatch raises `approval_mismatch`. Check authority and MR decisions separately.

If a graph answer has `coverage.complete=false`, check `coverage.reason` and `coverage.source`. Compare the working file fingerprint (`requested_fingerprint`) with the snapshot fingerprint (`read_fingerprint`). The `coverage.local_head` field gives the local commit when the hint was generated, or `null` if unavailable. The command in `hint` reads a committed revision. Check uncommitted changes separately. HEAD does not identify the commit used to build the graph. For `fingerprint_mismatch`, the hint shows the prefixes of the working copy and graph fingerprints. Even an empty result cannot rule out dependencies. Check source files in Git. The query leaves the shared graph unchanged.

### Finding incomplete results

A journal without explicit test labels can have six general 0/1 entries and an empty `latest_failures` list. The `incomplete_results` summary counts every K/N entry where K is less than N. Its `counts` separate direct matches (`direct`), general results for the specification (`spec`), other verified links (`other`) and links that could not be verified (`unresolved`). A zero count alone does not establish success.

To review a task and its linked requirement together, use their full keys from the same specification. In MCP, pass the second key as `also`.

```sh
sdd trace feat-favorites#T-01 --also feat-favorites#REQ-01 --compare main --json
```

The summary lists the selected keys in `targets`. A direct link to either target counts once, even when it matches both. Separate entries on the same SHA stay separate. Open the journal named by `source`. Each item in `rows` gives the `line`, `relation` and full `sha` or `null` if the commit could not be resolved. The text view marks line numbers with #.

Only the summary combines targets. Detailed `evidence`, latest runs, failures and the delta still refer to the first target. An unlinked pair in the current revision returns an error. The earlier summary in `comparison.previous.incomplete_results` uses that revision’s own journal. If the link did not exist then, `unavailable_target` identifies the second target and the summary covers the first one alone.

### How many distinct checks were affected?

Suppose ten incomplete direct results belong to six series. Four series passed on their latest run and two still have incomplete results. The summary shows `counts.direct = 10`, `series_count = 6` and `latest_counts` with four `passed` and two `incomplete`.

Only direct checks with at least one incomplete result appear in `series`. Runs belong to the same series when the task, requirement, test name, suite, extent and kind match. Each series lists the incomplete journal lines in `lines`. The last entry in journal order appears in `latest` with its line number, SHA, result and `outcome`. Check the original label and coverage. One name can represent a group of tests, especially when the extent is unknown.

Check `targets` first. A selected task with zero series can still have 16 incomplete rows for other links in `counts.other`. Several rows can describe the same problem. In each `incomplete_results`, `snapshot_sha` identifies the revision of the journal. Each `series[].latest.sha` identifies the commit of the latest observation, which can predate the snapshot.

`OK` and equal positive counts give `passed`. Fewer passes than the declared total give `incomplete`. Values such as 0/0, 2/1 or fractions with unreadable numbers give `unknown`. A later pass preserves the history. Reviewers decide when to close an issue.

## Comparing revisions and following dependencies

```sh
sdd trace feat-favorites#T-01 --ref feature/favorites --compare main
sdd trace feat-favorites#REQ-01 --ref main --related-ref feature/catalog --json
```

The first query uses `main` as the earlier revision. The `comparison` section contains the relationship between commits, changed paths and earlier records. When code, tests or shared inputs change, `recheck_tasks` lists tasks to review, including direct dependents. This is conservative because journals do not capture every test input. Even with identical trees, an earlier permission remains bound to its original SHA. Missing targets and identity mismatches limit the comparison.

The second query reads another tree in `related`. Its `dependencies` list shows explicit local task dependencies in both directions and the revision declaring each link. Matching a spec across revisions requires the same project and UID. The `resource_links` section lists adjacent resource edges in the other tree's registry. A shared library alone cannot establish a task dependency.

The `remarks` list references recorded decisions. Multiple outcomes for the same remark trigger a warning. The report omits the text of remarks and their rationale. Accepting a fix does not authorize the next task.

Legacy journals separate a remark from its resolution with ` — `. If the author used that separator before a SHA label inside the remark, the line alone cannot establish who supplied the label. Check the original review record.

### For agents

Use `requirement_trace` on the `sdd mcp graph` server with `target`, `ref`, `related_ref` and `compare`. Only `target` is required. This tool reads Git and returns the same structure as the CLI with `--json`. The existing `trace(core_id)` still queries the graph for spec origins.

To check the running tool, inspect the `initialize` response from `sdd-graph` or `sdd-coord`. The `serverInfo.version` field reports the loaded sightSDD package version. Restart both processes after an upgrade. Older servers may leave this field empty or report the SDK version.

## Record a test link

Run the test on committed code and record the actual result. For a single requirement and task, place a label immediately after the result. The command appends the current commit ID. Commit the journal entry on your branch so others can read it.

```sh
sdd task evidence feat-favorites "unit 1/1 trace[task=T-01 req=REQ-01 test=test_add_favorite]"
```

If a catalog test uses that result, add `needs` with the qualified task key and full **tested commit** ID from its record. Replace the sample SHA. Run this example on the catalog branch after its test.

```sh
sdd task evidence feat-catalog "unit 1/1 trace[task=T-02 req=REQ-02 test=test_badge needs=feat-favorites#T-01@1234567890123456789012345678901234567890]"
```

Commit the catalog journal on `feature/catalog`. Run the following queries in a clone where both branch names resolve to the commits that include the journal entries.

```sh
sdd trace feat-catalog#T-02 --ref feature/catalog --related-ref feature/favorites
sdd trace feat-favorites#REQ-01 --ref feature/favorites --related-ref feature/catalog
```

Both directions require committed journals, a matching project and stable spec UIDs. Keep the fields in the order shown. Use 1 to 256 ASCII letters, digits or characters from `_:/.-` for the test name. Start with a letter, digit or underscore. The report checks that the task and requirement were linked at the recorded SHA. The `related.explicit_links` section contains links to matching records on the other task. Also check the result and tree differences. A link can point to a failed or outdated attempt. Older entries without a label retain spec scope.

### What did the run cover?

Use `kind=single` for one test or `kind=group` for a group. Omitting this optional field gives `unknown`, even for 1/1. Kind and extent are independent. A successful group run does not count as a recheck of an individual test. Older readers cannot verify labels with this field. Upgrade readers before using it.

After `test`, use `extent=full` for the entire declared suite or `extent=partial` for a subset. After `test`, keep the optional fields in order — `extent`, `kind`, `needs`. Batch files use the same order. For example, a developer runs the whole suite, changes the code and then checks only the add action. Record each result at its own tested commit.

```sh
sdd task evidence feat-favorites "unit 18/20 trace[task=T-01 req=REQ-01 test=favorites extent=full kind=group]"
sdd task evidence feat-favorites "unit 3/3 trace[task=T-01 req=REQ-01 test=add_item extent=partial kind=single]"
```

The 3/3 result leaves the two earlier failures unresolved. The author declares the extent. Without a marker the extent is unknown, even if the name contains `Full`. For the selected target, `latest_runs` shows the last direct record in journal order for each extent (`full`, `partial`, `unknown`). Missing entries are `null`. The summary groups records by target across suites. All results remain in `evidence`.

When two suites run on subsets, one can replace the other in `latest_runs.partial`. For each `suite` and `extent` pair, `latest_failures` keeps the last direct result where fewer checks passed than the total. For example, a `ci-local 0/1` coverage failure remains visible alongside a partial `unit 0/4` and a full `unit 385/389`. A later success does not erase the earlier failure. To assess the current state, check `sha`, `source` and `line` against subsequent records. When comparing snapshots, see `comparison.previous.latest_failures` for the earlier list.

If a test ran again, the failure includes a “Recheck” reference. For example, 0/4 on line 12 followed by 4/4 on line 19 gives “Recheck #19”. If the result already appears above, the reference points to it without repeating it. In JSON, the optional `recheck` object in `latest_failures` gives the `source`, `line`, `sha`, `result` and `extent` of the most recent direct check after the failure in that snapshot’s journal. The task, requirement, test, suite, extent and kind must match. The field is absent if there is no match. Two `unknown` labels match. Check what actually ran and whether the result applies to the current code before closing an issue.

With `--compare`, inspect `comparison.evidence_delta`. The `transitions` list shows existing records whose difference from the tree changed (`before` → `after`). The `added` and `removed` lists show which records entered or left the set of direct links. For example, after a code change and a rerun, an older record may move from `journal_only` to `changed` while the new record appears in `added`.

The `key` includes the task, requirement, test, code SHA, suite, result, extent, kind, author, timestamp and explicit dependency. Changing a key produces a removal and an addition. Repeated entries count separately. Use `previous_line` and `line` to find records in the old and current journals, for example to check whether a task edit broke a link.

### Record several results

Run the tests on one committed revision. Save the actual results in a UTF-8 file with one result per line. In this example, the shell variable `RESULTS` holds the path to the file you created with a pass and a failure.

```text
unit 1/1 trace[task=T-01 req=REQ-01 test=test_add_favorite]
unit 0/1 trace[task=T-01 req=REQ-01 test=test_retry_favorite]
```

```bash
sdd task evidence feat-favorites --batch "$RESULTS" --who tester
```

Keep the input file outside the repository so it does not affect the code fingerprint. Gate checks use the latest entry for each suite. Inspect all failures and record the actual full-suite result separately if you ran it.

Supply the actual author via `--who`. HEAD must contain the project name, the spec UID and the task-to-requirement pairs. The command checks all lines before writing, uses one code fingerprint and records failures with a warning. If a line is invalid, fix the file and retry. A batch cannot be combined with a single result or `--amend-sha`. Commit the journal to see the results in the next report.

## Remarks and reviews

With coordination enabled, prefix the remark text with the original SHA. When closing it, prefix the rationale with the verified fix SHA. Use your actual remark ID.

```sh
sdd remark add feat-favorites --doc requirements --req REQ-01 --text "trace[sha=1234567890123456789012345678901234567890] Second click creates a duplicate"
sdd remark resolve feat-favorites#1 --accepted --why "trace[sha=abcdef1234567890abcdef1234567890abcdef12] Checked a second click"
sdd trace feat-favorites#REQ-01 --events --json
```

For optional live observations, set `SDD_COORD_DSN` in the environment and use `--events` or MCP `events=true`. Keep this secret out of the repository. Historical documents cannot select a server. Git results remain available during an outage. Project scope and retention limit the event history. The `coordination` section shows read boundaries, remarks, reviews, stored rules and task activity. Reading events through a cursor and reading a stored rule are separate observations. Observation time may be later than commit time. A SHA match alone cannot establish eligibility. Only the normal claim checks all conditions together.
