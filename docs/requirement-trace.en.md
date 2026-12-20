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

If a graph answer has `coverage.complete=false`, inspect the branch files. Use `sdd trace` at the exact SHA for a task or requirement. The graph file fingerprint and the Git commit ID are distinct identifiers.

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
