"""Английские тексты по ключам места вызова."""

MESSAGES = {
    "batch.hidden": "the journal reader cannot see the batch, check the Markdown in journal.md",
    "graph.mismatch_hint": "Fingerprints differ. Working copy {local}, graph {graph}. An empty result cannot rule out links. Check changes in Git.",
    "graph.check_files": "Check the working files.",
    "graph.trace_hint": "To inspect a task or requirement in the commit, run sdd trace <spec>#<id> --ref {sha}. Local HEAD does not identify the graph snapshot.",
    "trace.test_recheck": "Recheck",
    "trace.earlier_failures": "Other incomplete results in the history by suite and extent",
    "trace.full": "Full",
    "trace.partial": "Partial",
    "trace.extent_unknown": "Unknown extent",
    "trace.runs": "Latest direct checks from {source} in journal order. A partial run does not clear earlier failures.",
    "trace.transitions": "Transitions",
    "trace.added": "Added",
    "trace.removed": "Removed",
    "trace.other": "    Other link {task} → {req}",
    "trace.approval_mismatch": "approval record does not match the current document",
    "trace.author": "Commit author {gate} @{sha} · {who}",
    "trace.approver": "Approval {gate} · {who} · {source}",
    "batch.input": "provide a spec ID, a nonempty batch and an author via --who",
    "batch.invalid": "line {number}: check the result, label and task-to-requirement link at HEAD",
    "batch.revision": "could not confirm one revision and fingerprint for the batch",
    "batch.flags": "[ERROR] --batch requires --who and cannot be combined with a single result or --amend-sha",
    "batch.read": "[ERROR] could not read the batch file as UTF-8",
    "batch.help": "UTF-8 file with one result and trace label per line. Supply --who",
    "trace.scope_unknown": "    Scope not established for this query",
    "trace.recheck_decision": "review the decision for the selected revision",
    "trace.earlier_decisions": "Earlier decisions",
    "trace.events": "include live coordination observations",
    "trace.events_incomplete": "incomplete event stream",
    "trace.events_resync": "event cursor expired",
    "trace.events_unavailable": "coordination unavailable",
    "trace.event_scope": "unverified event scope",
    "trace.retention_unknown": "retention limits history",
    "trace.review_revision": "decision revision and lease not verified",
    "trace.orphan_remark": "missing opening remark",
    "trace.observed": "Coordination observed at",
    "trace.expired": "expired",
    "trace.observation_only": "This report does not grant permission to start.",
    "trace.unverified_dependency": "task link at the given SHA was not verified",
    "trace.unverified_label": "unverified test label",
    "trace.select_related": "use --related-ref to check a dependency",
    "trace.remark_revision": "missing verified revision for a remark",
    "trace.same": "same revision",
    "trace.descendant": "current revision descends from earlier revision",
    "trace.ancestor": "current revision precedes earlier revision",
    "trace.diverged": "diverged history",
    "trace.remark": "Remark decision",
    "trace.duplicate_remark": "multiple decisions recorded for a remark",
    "trace.related": "look up links in another Git tree",
    "trace.compare": "compare to an earlier revision",
    "trace.dependents": "  Dependent tasks",
    "trace.other_tree": "Related tree",
    "trace.dependencies": "Task links",
    "trace.resource_links": "Resource links",
    "trace.before": "Earlier revision",
    "trace.changed_files": "Changed files",
    "trace.recheck": "Check again",
    "trace.no_transfer": "Decisions on an earlier SHA do not transfer.",
    "trace.comparison_incomplete": "target unavailable in the earlier tree",
    "trace.comparison_identity": "project or spec UID could not be matched",
    "trace.related_project": "related project unknown or mismatched",
    "trace.related_identity": "related spec identity not established",
    "trace.related_incomplete": "incomplete related documents",
    "trace.related_registry": "related resource registry missing or incomplete",
    "trace.mcp": "Trace a qualified requirement or task key at a Git revision and optionally compare two trees. The also parameter adds a linked target only to the incomplete results summary.",
    "trace.parents": "  Git merge parents",
    "trace.linked": "  Spec commits introduced by the second parent",
    "trace.reason.replacement_refs": "Git replacement refs detected, use a clone without replacements",
    "trace.reason.invalid_ref": "unknown or invalid revision",
    "trace.reason.invalid_target": "spec and requirement or task ID required",
    "trace.reason.unknown_requirement": "requirement not found",
    "trace.reason.unknown_task": "task not found",
    "trace.reason.unknown_spec": "spec not found",
    "trace.reason.ambiguous_requirement": "duplicate requirement ID",
    "trace.reason.ambiguous_task": "duplicate task ID",
    "trace.reason.no_explicit_test_link": "no explicit link to an individual test",
    "trace.reason.no_integration_record": "no integrator record",
    "trace.reason.unverified_merge": "unverified merge for this spec",
    "trace.reason.integration_mark_conflict": "task mark conflicts with journal",
    "trace.reason.unresolved_evidence_commit": "unresolved run revision",
    "trace.reason.no_evidence": "no check records",
    "trace.reason.unknown_project": "unknown project",
    "trace.reason.unknown_uid": "missing spec UID",
    "trace.reason.shallow_history": "shallow Git history",
    "trace.reason.no_spec_commits": "no commits with a spec trailer",
    "trace.reason.no_journal": "missing journal",
    "trace.reason.no_gate4_transition": "Gate 4 transition not found",
    "trace.reason.no_origin": "missing spec origin",
    "trace.reason.missing_requirement": "missing linked requirement",
    "trace.reason.missing_dependency": "missing task dependency",
    "trace.reason.no_resources": "no declared resources",
    "trace.reason.no_linked_task": "no linked task",
    "trace.reason.task_markup": "incomplete task markup",
    "trace.reason.git_error": "Git read error",
    "trace.reason.unreadable_tree": "cannot read tree",
    "trace.reason.git_history": "cannot read history",
    "trace.reason.exact": "same commit",
    "trace.reason.journal_only": "only journal changed",
    "trace.reason.changed": "different trees",
    "trace.reason.same_tree": "identical content",
    "trace.reason.unknown": "unknown",
    "trace.origins": "Origins",
    "trace.resources": "  Resources",
    "trace.deps": "  Depends on",
    "trace.changes": "Spec commits",
    "trace.evidence": "Spec journal. A record alone does not establish that a test ran.",
    "trace.integration": "Integrator record",
    "trace.gaps": "Limitations",
    "trace.error": "Trace error",
    "trace.help": "trace a requirement or task at a Git revision",
    "trace.also": "include a linked target only in the incomplete results summary",
    "trace.unlinked_target": "expected a linked task and requirement from the same specification",
    "trace.unavailable_target": "  No verified link to {target} in this snapshot",
    "trace.kind_single": "single check",
    "trace.kind_group": "group of checks",
    "trace.kind_unknown": "kind unspecified",
    "trace.series_passed": "passed",
    "trace.series_incomplete": "incomplete",
    "trace.series_unknown": "unknown",
    "trace.series_counts": "Only {targets} · Series with incomplete results — {count} · incomplete rows for other links {other}",
    "trace.series_outcomes": "Latest outcomes — {passed} passed, {incomplete} incomplete, {unknown} unknown",
    "trace.series_row": "  {task} → {req}  {suite} · {test}  {extent} · {kind}  incomplete {refs}  latest {result} #{line}  snapshot @{snapshot} · check @{sha}",
    "trace.incomplete_counts": "Incomplete journal results: direct {direct}, general {spec}, other links {other}, unverified {unresolved}",
    "trace.target": "qualified key, e.g. feat-math#REQ-01 or feat-math#T-01",
    "trace.ref": "Git revision (default HEAD)",
    "trace.json": "output the report as JSON",
    "coord.conformance.c58": "C58 independent review and one start of B across GC, replay and replacement of A's lease",
    "coord.cli.review": "inspect or change permission to start a task once",
    "coord.mcp.review.description": "Review for starting task B. show reads the decision. Changes need cursor (initially 0). require sets after=A, executor, branch, ttl_s. accept, return and grant need the full sha. revoke blocks starting, disable turns off the rule.",
    "language.project": "sdd.toml must define [project] as a table",
    "language.config": "sdd.toml [project] lang must be ru or en",
    "language.flag": "use ru or en for --lang",
    "language.conflict": "the project language is {language}. To change it, edit [project] lang in sdd.toml",
    "language.personal": "SDD_LANG must be ru or en. Using {language}.",
    "language.toml": "Cannot read {path} ({reason})",
    # cli
    "cli.build_parser.1": "package version, location, platform revision, lag and project pin",
    "cli.build_parser.2": "return the same information as JSON",
    "cli.build_parser.3": "save the external checkout revision in [platform] rev in sdd.toml",
    "cli.module.1": "external checkout",
    "cli.module.2": "project repository with a local platform checkout or vendored sddcp/",
    "cli.module.3": "outside Git",
    "cli._pin_text.1": "pin not set ([platform] rev)",
    "cli._pin_text.2": "invalid pin {pin} (expected a SHA with 7–40 hexadecimal digits)",
    "cli._pin_text.3": "pin {pin} unchecked ({value2})",
    "cli._pin_text.4": "matches the current revision",
    "cli._pin_text.5": "current revision is {dist} commits behind",
    "cli._pin_text.6": "current revision is {dist} commits ahead",
    "cli._pin_text.7": "diverged by {dist} commits ({value2} unique to this checkout and {value3} to the pin)",
    "cli._pin_text.8": "unknown to this checkout, run git fetch",
    "cli._pin_text.9": "unchecked",
    "cli._pin_text.10": "pin {pin} — {detail}",
    "cli._write_pin.1": "the package is in the project repository (local platform checkout or vendored sddcp/), so no pin applies",
    "cli._write_pin.2": "unknown platform revision (package outside Git)",
    "cli._write_pin.3": "the package has uncommitted changes, so the revision does not describe this code",
    "cli._write_pin.4": "project sdd.toml missing ({CONFIG_FILE})",
    "cli._write_pin.5": "[ERROR] sdd version --pin: could not update {CONFIG_FILE} ({exc})",
    "cli._write_pin.6": "OK. Saved [platform] rev = {rev} in {CONFIG_FILE}",
    "cli.version_cmd.1": "[warn] Could not check the platform. Check that sdd.toml is valid ({exc})",
    "cli.version_cmd.2": "Location: {where}",
    "cli.version_cmd.3": "Revision: {value1}",
    "cli.version_cmd.4": " (uncommitted package changes)",
    "cli.version_cmd.5": "{behind} commits",
    "cli.version_cmd.6": "unavailable in CI",
    "cli.version_cmd.7": "Upstream: {value1}, lag: {lag} (local refs, no fetch)",
    "cli.version_cmd.8": "No remote refs available to determine upstream lag",
    "cli.version_cmd.9": "Configuration: {problem}",
    "cli.version_cmd.10": "No response from Git in {PLATFORM_GIT_BUDGET_S:g} s. Checkout information is incomplete",
    "cli.version_cmd.11": "Platform checks before commands are disabled (SDD_PLATFORM_CHECK=0)",
    "cli.platform_guard.1": "[warn] Platform check failed ({exc})",
    "cli.platform_guard.2": "[warn] Platform: {line}",
    "cli.platform_guard.3": "no [platform] rev pin",
    "cli.platform_guard.4": "[ERROR] Platform: [platform] enforce = true prevented hook {which} from running ({reason})",
    "cli._dispatch.1": (
        "[ERROR] Missing dependency ({exc})\n        pip install '.[graph,coord]'  (the sdd core works without extras)"
    ),
    # ci_local
    "ci_local.cleanup_project.1": "[warn] Could not clean up coordination ({exc})",
    "ci_local.cleanup_project.2": "[warn] Could not clean up the graph ({exc})",
    "ci_local.main.1": "Docker was not found. ci-local requires Docker Compose",
    "ci_local.main.2": "[warn] Working tree has uncommitted changes ({len} files). ci-local tests a clone of HEAD",
    "ci_local.run_clone.1": "ci-local: commit {CI_COMMIT_SHA}",
    "ci_local.run_clone.2": "Could not read .gitlab-ci.yml from the clone as UTF-8",
    "ci_local.run_clone.3": "Unknown jobs ({value1}). Available jobs: {value2}",
    "ci_local.run_clone.4": "ci-local: image {image}, network {NETWORK}, project {project}, clone {work}",
    "ci_local.run_clone.5": "[SKIP] {name}: rules: exists matched nothing in the clone ({value2})",
    "ci_local.run_clone.6": "empty range",
    "ci_local.run_clone.7": "unable to determine the merge base",
    "ci_local.run_clone.8": "[{status}] {name}: {reason} with branch {target}",
    "ci_local.run_clone.11": "{dt:.0f} s",
    "ci_local.run_clone.12": "[{value1}] {name} ({dt:.0f} s)",
    "ci_local.run_clone.13": (
        "    [warn] The job did no work. Its GitLab rules require a variable such as SDD_GATES_MODE=mr. This does not "
        "count as a pass"
    ),
    "ci_local.run_clone.14": ("\n| job | status | time |\n|---|---|---|"),
    "ci_local.summary_line.1": "{value1}/{len} jobs passed",
    # tests
    "tests._refuse_before_run.1": "Spec {spec_id} not found at {d}",
    "tests._refuse_before_run.2": "Spec {spec_id} has no passed: conditions to report on",
    "tests._refuse_before_run.3": (
        "The tree has uncommitted changes outside SDD/. The report refers to HEAD before the run, but the code on "
        "disk differs ({value1})"
    ),
    "tests._refuse_before_run.4": " and {value1} more",
    "tests._read_statuses.1": (
        "The child runner produced no results file. The run did not finish, possibly due to a signal. Its report "
        "cannot be trusted"
    ),
    "tests._read_statuses.2": "Cannot read the results file ({value1}). The run is unreliable",
    "tests._read_statuses.3": "Incomplete run. The runner stopped before it finished writing the results",
    "tests._read_statuses.4": "Missing results for {len} collected tests (first missing test: {value2}). The run is unreliable",
    "tests.tree_state.1": "Git could not start ({value1}: {exc})",
    "tests.tree_changes.2": "  (before the run: {value1})",
    "tests.tree_changes.3": "{value1}  {rel}  (already modified before the run, then rewritten during the run)",
    "tests.tree_verdict.1": (
        "Project tree outside Git ({skipped}). Skipping the before and after comparison. The test process still "
        "cannot write to the project tree"
    ),
    "tests.tree_verdict.2": "Cannot determine tree state after the run ({why}). Skipping comparison",
    "tests.tree_verdict.3": "[ERROR] The test run changed the project working tree ({len} paths). `sdd test unit` must leave it untouched:",
    "tests.tree_verdict.4": "the test process blocked writes (",
    "tests.tree_verdict.5": "), so ",
    "tests.tree_verdict.6": (
        "  {where}another process wrote these files. If a test subprocess wrote them, restore each file with `git "
        "checkout -- <path>` (remove newly created files) and use `--pattern` to isolate the test one module at a "
        "time. If an editor or commit changed the tree, rerun with no concurrent changes"
    ),
    "tests.zero_tests_message.1": " (default, no --pattern)",
    "tests.zero_tests_message.2": (
        "Pattern '{mask}' matched no files in tests/unit{note}. Zero tests cannot count as a pass. No report was "
        "written"
    ),
    "tests.write_report.1": "Spec {spec_id} not found at {d}",
    "tests.write_report.2": "Spec {spec_id} has no passed: conditions to report on",
    "tests.run_suite.1": (
        "Nested sdd test unit invocation. A parent process is already running the suite. Mock sddcp.tests.run_suite "
        "in your test"
    ),
    "tests._run.1": "No unit tests found. Missing directory {tests}. Put test_*.py files and an empty __init__.py in tests/unit/",
    "tests._run.2": "Cannot collect unit tests. Add an empty __init__.py to make {tests} a Python package",
    "tests._run.3": "--report: cannot read HEAD. Reports without a SHA cannot satisfy a condition",
    "tests._run.4": "Could not create the run directory: ",
    "tests._run.5": ". The run did not start because its temporary directory could not be isolated",
    "tests._run.6": "Could not remove the run directory: ",
    "tests._run.7": "Write to project tree denied",
    "tests._run.8": "No report written: ",
    "tests._run.9": "The previous report remains unchanged",
    "tests._run.10": "No report written. The run changed the project working tree",
    "tests._run.11": "No report written. HEAD changed during the run ({sha_at_start} → {value2}), so no single revision covers it",
    "tests._run.12": "[warn] Could not write the test report (",
    "tests._run.13": "No report written. Module import failed for ",
    "tests._run.14": ", so none of its tests ran",
    "tests._run.15": "No report written. This run is missing {len} named tests:",
    "tests._run.16": "  … and {value1} more",
    "tests._run.17": "Test report: ",
    "tests._run.18": "Cannot find {script}. This scenario is only available in the platform repository",
    "tests.register.1": (
        "unit (standard library, no services) | conformance (live database contract) | e2e (two agents) | ci-local "
        "(CI jobs in Docker)"
    ),
    "tests.register.2": "ci-local: job names (default is all)",
    "tests.register.3": "unit: file pattern (test_*.py)",
    "tests.register.4": (
        "unit: write a report for this spec (SDD/specs/<id>/test-report.json). Without this flag the run leaves "
        "tracked files untouched"
    ),
    # testrun
    "testrun.__init__.1": "<test collection>",
    "testrun.__call__.1": (
        "Test tried to write to {rel} in the project tree. sdd test unit requires a clean working tree. Write to a "
        "temporary test directory"
    ),
    "testrun.main.1": "Collected zero tests (pattern {pattern}, directory {start})",
    "testrun.main.2": (
        "\n"
        "Writes denied in the project tree ({len}). sdd test unit must leave the tree untouched. Write to a temporary "
        "test directory"
    ),
    # core.adr
    "core.adr.adr_change_violations.1": "duplicate section headings",
    "core.adr.adr_change_violations.2": "header changed (title, date or author). Only Status and Superseded by may change",
    "core.adr.adr_change_violations.3": "Supersedes changed. Declare supersession in the new ADR and set only Superseded by in the old one",
    "core.adr.adr_change_violations.4": "Status: Superseded requires a value in Superseded by",
    "core.adr.adr_change_violations.5": "sections reordered in an append-only ADR",
    "core.adr.adr_change_violations.6": "removed section {h}",
    "core.adr.adr_change_violations.7": "previous content in {h} was edited or removed. Append new content at the end",
    "core.adr.adr_change_violations.8": "changed section {h}",
    "core.adr.adr_change_violations.9": "added section {h}. Only Clarifications and Related may be added",
    "core.adr.amend.1": "provide a non-empty --title and clarification text (--text or stdin)",
    "core.adr.amend.2": "{what} contains unfilled placeholders ({value2})",
    "core.adr.amend.3": "This ADR is Superseded. Amend its successor (Superseded by)",
    "core.adr.amend_file.1": "Cannot find ADR {name} in {value2}/",
    "core.adr.emit_decision.1": "Coordination is not configured. No decision event was published",
    "core.adr.emit_decision.2": "Could not publish decision event ({value1})",
    "core.adr.run.1": "[ERROR] Spec specs/{spec} not found",
    "core.adr.run.2": "Published decision event (cursor {value1}, resources: {value2}).",
    "core.adr.run.3": "[warn] {warn}. Retry with {retry}",
    "core.adr.register.1": "ADR: amend <stem> --spec <id> --title … [--text …] adds a dated clarification and a decision event",
    "core.adr.register.2": "spec for this clarification (event resources come from its plan.md)",
    "core.adr.register.3": "subsection heading in the form ### <date> — <spec>: <title>",
    "core.adr.register.4": "clarification text (defaults to stdin)",
    "core.adr.register.5": "comma-separated event resources (default from the spec's plan.md)",
    "core.adr.register.6": "do not publish a decision event",
    # core.common
    "core.common.platform_config_problems.1": "[platform] in sdd.toml is not a table. Could not read the pin or enforce setting",
    "core.common.platform_config_problems.2": (
        "unknown [platform] enforce = {enforce!r} (expected unquoted true or false). Strict mode is disabled"
    ),
    "core.common.platform_warnings.1": "No response from the platform checkout's Git in {PLATFORM_GIT_BUDGET_S:g} s. Check incomplete",
    "core.common.platform_warnings.2": "unknown platform revision (package outside Git). Cannot verify the pin",
    "core.common.platform_warnings.3": (
        "unknown platform pin “{pin}”. [platform] rev must be a SHA string of 7–40 hexadecimal digits. Check skipped"
    ),
    "core.common.platform_warnings.4": "revision {rev7} is {dist} commits behind pin {pin7}. Run git -C {top} pull or sdd version --pin",
    "core.common.platform_warnings.5": "revision {rev7} is {dist} commits ahead of pin {pin7}. If intended, run sdd version --pin",
    "core.common.platform_warnings.6": (
        "revision {rev7} and pin {pin7} diverged by {dist} commits ({value4} unique to this checkout and {value5} to "
        "the pin). Run git -C {top} pull or sdd version --pin"
    ),
    "core.common.platform_warnings.7": "checkout {top} does not know pin {pin7}. Run git -C {top} fetch",
    "core.common.platform_warnings.8": "local refs show checkout {top} is {behind} commits behind {upstream}. Run git -C {top} pull",
    "core.common.platform_warnings.9": "uncommitted changes in {value1}. Revision {rev7} does not describe the running code",
    "core.common.set_platform_pin.1": "platform is a dotted key or inline table. Set [platform] rev manually",
    "core.common.set_platform_pin.2": (
        "sdd.toml does not provide a readable [platform] rev after the proposed edit ({unreadable}). Set the pin "
        "manually"
    ),
    "core.common.full_sha_problem.1": (
        "{key} = {value!r} requires a full commit SHA (40 hexadecimal digits, or 64 for SHA-256 repositories). A "
        "short prefix could match another commit"
    ),
    "core.common.coord_dsn.1": (
        "[warn] Coordination is not configured. Set {value1} for [coord] dsn in the shell environment. To load .env, "
        "run set -a; . ./.env; set +a"
    ),
    "core.common.announce_contour.1": "coordination",
    "core.common.module.1": (
        "Set the address in [graph] in your sdd.toml. Omit password for the local stack. For a server, set password "
        "to ${FALKOR_PASSWORD} and provide the password in the session environment (.env). Run sdd graph enable in "
        "the checkout that writes to the graph"
    ),
    "core.common._graph_from_config.1": "missing [graph] host or port in sdd.toml",
    "core.common._graph_from_config.2": "unset variable {value1} in [graph] password",
    "core.common._graph_answer.2": "graph endpoint not configured",
    "core.common.graph_contour.2": "[warn] Graph not configured ({reason}). {GRAPH_HINT}",
    "core.common.graph_refusal.2": "graph endpoint not configured",
    "core.common.graph_unconfigured_reason.1": "graph endpoint not configured",
    "core.common.stand_key_port.1": "sdd.toml [{STAND_SECTION}] {key} = {value!r} is not a valid port (expected an integer from 1 to 65535)",
    "core.common._graph_write_refusal.1": "Graph writes are disabled in this checkout. Run sdd graph enable",
    "core.common._graph_write_refusal.2": "The graph write marker belongs to another checkout ({value1}). Run sdd graph enable here",
    "core.common._graph_write_refusal.3": "The graph write marker belongs to another machine ({value1}). Run sdd graph enable on this machine",
    "core.common.enable_graph.1": "Graph writes are already enabled for {root} on {host}",
    "core.common.enable_graph.2": (
        "[warn] Git does not ignore {GRAPH_MARKER}. Add .sdd/ to .gitignore. A committed marker will point to a "
        "different root in a clone and block graph writes"
    ),
    "core.common.enable_graph.3": "Enabled graph writes for {root} on {host} with marker {GRAPH_MARKER}. Run sdd graph disable to turn them off",
    "core.common.disable_graph.1": "Graph writes were already disabled. No marker to remove",
    "core.common.disable_graph.2": "Disabled graph writes and removed marker {GRAPH_MARKER}",
    "core.common.module.2": "Git Bash provides it on Windows (for example C:/Program Files/Git/usr/bin/bash.exe)",
    "core.common.gnu_bash_found.1": "Cannot find GNU Bash. {GIT_BASH_HINT}. Run the script manually",
    "core.common.gnu_bash_found.2": (
        "{found} did not respond to --version within {BASH_VERSION_BUDGET_S:g} s. Cannot verify GNU Bash. "
        "{GIT_BASH_HINT}. Run the script manually"
    ),
    "core.common.gnu_bash_found.3": "Cannot start {found} ({value2}). Cannot verify GNU Bash. {GIT_BASH_HINT}. Run the script manually",
    "core.common.gnu_bash_found.4": "Found {found}, but it is not GNU Bash ({value2}). {GIT_BASH_HINT}. Run the script manually",
    "core.common.ask.1": "Batch read request exceeds {INDEX_BATCH_WRITE} bytes. Writing it could wait indefinitely for Git",
    "core.common._send.1": "git cat-file --batch did not accept the request ({exc}){value2}",
    "core.common._receive.1": "git cat-file --batch did not respond within {INDEX_GIT_TIMEOUT_S:g} s",
    "core.common._receive.2": "Truncated response from git cat-file --batch{value1}",
    "core.common._receive.3": "Invalid response from git cat-file --batch ({body!r})",
    "core.common._list.1": "Could not start git ls-files ({exc})",
    "core.common._list.2": "git ls-files did not respond within {INDEX_GIT_TIMEOUT_S:g} s",
    "core.common._list.3": "git ls-files exited with code {returncode} ({text})",
    "core.common._list.4": "Expected mode id stage<TAB>path in git ls-files result, got {value1!r}",
    "core.common._list.5": (
        "Index path {path} is at merge stage {value2}. A file with an unresolved conflict cannot be read as a "
        "committed file"
    ),
    "core.common._in_head.1": "Cannot read HEAD tree {value1}. git cat-file --batch returned “{kind}”",
    "core.common._tree_entries.1": "HEAD tree {value1} is not a valid Git tree object",
    "core.common._check.1": (
        "Index paths differ only in case ({names}). Case-insensitive path comparison cannot determine which path the "
        "commit contains"
    ),
    "core.common._follow.1": "Link {value1} exceeds {INDEX_LINK_HOPS} hops. Check for a cycle or an overly long chain",
    "core.common._follow.2": "Link {value1} → {text} points outside the commit tree",
    "core.common._follow.3": "Link {value1} → {text} has no target in the commit tree",
    "core.common._pardir.1": " in the text of link {owner}",
    "core.common._pardir.2": "Link {value1} is followed by “..”{where}. Resolving the link before or after “..” gives different paths",
    "core.common._ask.1": "Could not start git cat-file --batch ({exc})",
    "core.common._ask.2": "Interrupted git cat-file --batch read ({exc!r})",
    "core.common._blob.1": "Cannot read blob {name}. git cat-file --batch returned “{kind}”",
    "core.common._plain.1": "The index tree only accepts single-level filename patterns, got {pattern!r}",
    "core.common.journal_record.1": "timestamp",
    "core.common.journal_record.2": "author",
    "core.common.journal_record.3": "kind",
    "core.common.journal_record.4": "is empty",
    "core.common.journal_record.5": "contains a pipe (|)",
    "core.common.journal_record.6": "contains markup “{mark}” that the journal reader interprets across fields",
    "core.common.journal_record.8": "does not match <date> <time>",
    "core.common.journal_record.9": (
        "Cannot write journal entry. Header field “{name}” = “{value}” {problem}. Provide non-empty fields without "
        "pipes, backticks or comment markers <!-- -->. Use <date> <time> for the timestamp. Correct {name} and retry "
        "(author from git user.name, .sdd/agent or --by)"
    ),
    "core.common.journal_commit_line.1": "Cannot create commit entry. Invalid timestamp “{stamp}” or SHA “{sha}”",
    "core.common.label.1": "working tree",
    "core.common.spec_dir_names.1": (
        "Revision '{rev}' is unreachable. The object is missing. Check for a shallow clone, an unfetched branch or an "
        "invalid ref"
    ),
    "core.common.label.2": "revision {value1}",
    "core.common.unparsed_tasks.1": "incomplete task ({value1}). Cannot parse the line",
    "core.common._task_markup_errors.1": "missing deps. Specify (deps: —) or list the dependencies",
    "core.common._task_markup_errors.2": "duplicate marker {name}",
    "core.common._task_markup_errors.3": "invalid deps value '{group}'. Use — or a comma-separated list of task numbers",
    "core.common._task_markup_errors.4": "invalid requirement ID {ref}",
    "core.common.__str__.1": "{value1}:{line}: row has {cells} cells but the header has {header}. Row skipped",
    "core.common.__str__.2": "{value1}:{line}: unknown status '{value}' (expected one of {value4})",
    "core.common.module.5": (
        "# Specs Index\n"
        "\n"
        "> Generated by `sdd validate --fix`. Do not edit by hand.\n"
        "\n"
        "| ID | Seq | Type | Class | Status | Owner | Origin | Resources |\n"
        "|----|-----|------|-------|--------|-------|--------|-----------|\n"
    ),
    "core.common.module.6": ("\n_No specs yet. Create one with `sdd new feat <slug> --owner <name>`_\n"),
    "core.common.module.7": (
        "# ADR Index\n"
        "\n"
        "> Generated by `sdd validate --fix`. Do not edit by hand.\n"
        "\n"
        "| ADR | Title | Status |\n"
        "|-----|-------|--------|\n"
    ),
    "core.common.module.8": ("\n_No ADRs yet. Use `adr/TEMPLATE.md` to record significant architectural decisions._\n"),
    # core.init
    "core.init.module.1": "# Host ports for this project's stack in docker-compose.yml. Init writes the same values to sdd.toml.\n",
    "core.init._port_value.1": (
        "{var} in {where} is empty. Compose will use the default port. Remove the line or set a number from 1 to "
        "65535 before running init"
    ),
    "core.init._port_value.2": "{var} in {where} must be a port number from 1 to 65535, got {value3!r}",
    "core.init._env_ports.1": "Could not read ports from .env. Save it as UTF-8 and retry init.",
    "core.init._stand_key_ports.1": "{var} in sdd.toml [{STAND_SECTION}] {key} must be an unquoted integer from 1 to 65535.",
    "core.init._stand_key_ports.2": "[warn] --force skipped a file with an invalid port. {message}",
    "core.init._committed_ports.1": (
        "{var} differs between committed files. sdd.toml [{STAND_SECTION}] has {value3} = {value4}, but "
        "docker-compose.yml defaults to {value5}. Fix one of them or set {var} in .env and retry"
    ),
    "core.init._skipped_port_drift.1": "{var} differs from the result ({where} = {n}, expected {value4})",
    "core.init._sub_once.1": (
        "{rel_posix} has {n} matches for port slot “{what}”. Expected exactly one. Check the template against "
        "_with_ports in core/init.py"
    ),
    "core.init._with_ports.1": "The .env template already contains {value1}, which would create two sources of port settings",
    "core.init._with_ports.3": "Getting started: [coord] dsn port",
    "core.init._with_ports.4": "Getting started: local stack ports",
    "core.init.edits_at_risk.1": "(could not preview changes, {value1}: {exc})",
    "core.init.init_project.1": "Invalid name '{name}'. Use lowercase ASCII letters, digits and hyphens",
    "core.init.init_project.2": (
        "Missing owner. Specify the name you commit with using sdd init <name> --owner <name>. The constitution, "
        "architecture and registry need an owner so reviewers cannot approve their own documents"
    ),
    "core.init.flat": "Found specs/ and profiles/ alongside AGENTS.md in {dst}. Adding SDD/ would hide the current specifications. Keep working without init or choose a different --target.",
    "core.init.incomplete": "Incomplete installation. The {lang} template for {rel} is missing. Reinstall the package.",
    "core.init.init_project.3": "Template missing at {TEMPLATE}. The package does not include template/",
    "core.init.init_project.4": "{dst} is not empty. Use --force to add missing files or --overwrite to replace existing ones",
    "core.init.init_project.5": "[warn] --overwrite will discard edits in {len} files ({value2})",
    "core.init.init_project.6": (
        "[warn] --overwrite kept {len} files outside Git because they cannot be restored ({value2}). To use a "
        "template value, remove the file and retry"
    ),
    "core.init.init_project.7": (
        "[warn] Ports in {len} skipped files differ from the reported values ({value2}). From the project directory, "
        "rerun init with --target . --overwrite to use the ports in .env"
    ),
    "core.init.gate_step_hint.1": "Use a merged MR for approval. See SDD/skills/gate-in-mr.md",
    "core.init.gate_step_hint.2": "sdd approve prd --by <name> (add --self when working solo)",
    "core.init.run.1": "  skipped existing file {f}",
    "core.init.run.2": "  replaced {f}",
    "core.init.run.3": (
        "  .mcp.json uses interpreter path {mcp_command} because python is missing from PATH. On another machine, "
        "update command to the local path"
    ),
    "core.init.run.4": "Created project '{project}' in {dir} ({files} files{value4})",
    "core.init.run.5": (
        'pip install -e ".[all]"   # Use a separate venv to avoid replacing the platform installation. See README.md. '
        "Without installation, use python -m sddcp …"
    ),
    "core.init.run.6": (
        "Next steps\n"
        "  cd {dir}\n"
        "  git init -b main && {HOOKS_PATH_FIX} && git config merge.ours.driver true\n"
        "  git add --chmod=+x githooks/*     # Set the executable bit in the index, including on Windows\n"
        "  {install}\n"
        "  # Use a separate shell for each project. Changing directories does not reset environment variables.\n"
        "  # Choose one way to start coordination and the graph. The CLI gets its variables from the shell.\n"
        "  # (a) For a team server, set COORD_PASSWORD and FALKOR_PASSWORD in .env, then run\n"
        "  set -a; . ./.env; set +a && {cmd} coord init\n"
        "  # (b) For a local stack, the supplied .env and sdd.toml already match docker-compose.yml\n"
        "  #     ([coord] dsn port {COORD_PORT}, [graph] port = {GRAPH_PORT}, no password entry).\n"
        "  # Set host ports in .env with COORD_PORT={COORD_PORT}, GRAPH_PORT={GRAPH_PORT}, "
        "GRAPH_UI_PORT={GRAPH_UI_PORT}. After changing them, rerun init with --target . --overwrite from this project "
        "directory to update sdd.toml, docker-compose.yml and README.md. See README.md for the full command.\n"
        "  set -a; . ./.env; set +a && docker compose up -d && {cmd} coord init --wait 60 && {cmd} test conformance\n"
        "  # In PowerShell, load the same file with this command in place of the set -a sequence\n"
        "  #   Get-Content .env | ForEach-Object {{ if ($_ -match '^ *([^#=]+)=(.*)$') {{ Set-Item "
        '"Env:$($Matches[1].Trim())" $Matches[2].Trim() }} }}\n'
        "  # Enable graph writes in this checkout (.sdd/graph-enabled, ignored by Git). To revoke, run {cmd} graph "
        "disable\n"
        "  {cmd} graph enable\n"
        "  # MCP servers (sdd-graph, sdd-coord) need COORD_PASSWORD in their environment. An IDE may not inherit "
        "shell exports.\n"
        "  # Configure the client environment, for example in .claude/settings.local.json (ignored by Git).\n"
        "  # In CODEOWNERS, replace the default account with the product owner's and technical lead's GitLab usernames.\n"
        "  # These usernames are separate from document ownership. Check both.\n"
        "  {cmd} validate\n"
        "  # Follow README.md to make the first commit with the spec: none trailer.\n"
        "  Complete the core PRD → {gate_step}. Then give SDD/PROMPT.md to the agent → GATE 1."
    ),
    "core.init.lang": "document language (en for new projects, the current language for existing projects)",
    "core.init.register.1": "create a project from a clean template with sdd init <name> [--target DIR]",
    "core.init.register.2": "project name (a-z, 0-9, hyphens), also the namespace for the graph and coordination",
    "core.init.register.3": (
        "required owner of the constitution, architecture and registry. Use the name you commit with (git user.name "
        "or the local part of your email) so approvals can distinguish the author from the reviewer"
    ),
    "core.init.register.4": "directory (default ./<name>)",
    "core.init.register.5": "use the installed sdd instead of copying sddcp",
    "core.init.register.6": "add only missing files to a non-empty directory",
    "core.init.register.7": "replace existing template files and list them",
    # core.metrics
    "core.metrics.module.1": "no data",
    "core.metrics.module.2": (
        "The denominator counts every graph_call in this checkout's local trace, including unsuccessful calls. The "
        "numerator is self-reported. It counts influenced flags on decision events in the shared stream. The ratio "
        "compares this checkout's local calls with reports from all participants"
    ),
    "core.metrics.line.1": "{name}: {NO_DATA} ({value3}){note}",
    "core.metrics.line.2": "{name}: {pct} ({numerator} of {denominator}){note}",
    "core.metrics.first_pass_gate4.1": "First-pass acceptance",
    "core.metrics.first_pass_gate4.2": "{value1} returned for revision {len} time(s)",
    "core.metrics.first_pass_gate4.3": "No spec reached done in this range",
    "core.metrics.edits_after_done.1": "Changes after acceptance",
    "core.metrics.edits_after_done.2": "Git unavailable ({exc})",
    "core.metrics.edits_after_done.3": "No spec reached done in this range",
    "core.metrics.fix_specs_after_done.1": "Accepted specs requiring fixes",
    "core.metrics.fix_specs_after_done.2": "Git unavailable ({exc})",
    "core.metrics.fix_specs_after_done.3": "No spec reached done in this range",
    "core.metrics.fix_specs_after_done.4": "{spec} merge reverted",
    "core.metrics.fix_specs_after_done.5": "{spec} fixed by {fix_id}",
    "core.metrics.graph_usefulness.1": "Graph usefulness",
    "core.metrics.graph_usefulness.2": "No graph calls in this checkout. The trace has no graph_call entries",
    "core.metrics.graph_usefulness.3": (
        "More reports than calls ({numerator} shared reports versus {denominator} local calls). The sources differ, "
        "so no ratio is shown"
    ),
    "core.metrics.coordination_events.1": "Coordination is not configured. Set SDD_COORD_DSN or [coord].dsn in sdd.toml",
    "core.metrics.coordination_events.2": "Event retention truncated the stream (resync). Counts reflect only the available portion",
    "core.metrics.coordination_events.3": "Cursor stopped advancing at {cursor}. Counts reflect only events already read",
    "core.metrics.coordination_events.4": "Coordination unavailable ({value1})",
    "core.metrics.since_cutoff.1": "Range starts at metric introduction ({value1}). The denominator excludes specs accepted earlier",
    "core.metrics.default_range.1": (
        "No remote in this checkout has a default branch ref ({want}). Add a remote and run git fetch, or specify "
        "--base <revision> --head <revision>"
    ),
    "core.metrics.collect.1": "History is shorter than the default window ({DEFAULT_SPAN} commits). Counting from the root commit {value2}",
    "core.metrics.collect.2": "Cannot find {METRICS_SINCE_KEY}={value2} in the clone. Keeping the full range",
    "core.metrics.collect.4": "Git unavailable ({exc})",
    "core.metrics.collect.5": (
        "Cannot resolve {effective_base}..{head}. Git responded, but this checkout lacks the revision. Check the ref "
        "and run git fetch. {exc}"
    ),
    "core.metrics.collect.9": "events read",
    "core.metrics.run.1": "Range: {base}..{head}",
    "core.metrics.run.2": "  {note}. Excluded specs: {value2} (requested start {value3})",
    "core.metrics.run.3": "Sources: Git {git}, coordination {coordination}",
    "core.metrics.run.4": "See the project's process documentation for step durations and the sets of steps measured",
    "core.metrics.register.1": "process metrics from main history and coordination events",
    "core.metrics.register.2": "start of the history range (default <remote default branch>~50)",
    "core.metrics.register.3": "end of the history range (default remote default branch)",
    "core.metrics.register.4": "return the same information as JSON",
    # core.newspec
    "core.newspec.create_spec.1": "unknown type '{spec_type}'. Choose from {SPEC_TYPES}",
    "core.newspec.create_spec.2": "invalid slug '{slug}'. Use a-z, digits and hyphens",
    "core.newspec.create_spec.3": "Template not found at {template_dir}",
    "core.newspec.create_spec.4": "specs/{spec_id} already exists",
    "core.newspec.create_spec.5": "slug '{slug}' is already in use by {name}",
    "core.newspec.create_spec.6": "slug '{spec_id}' is reserved by {value2} until {value3}. Choose another slug or contact the holder",
    "core.newspec.create_spec.7": (
        "Coordination reserved the slug with holder={holder} lease_id={value2} (TTL 7 days). The post-merge job "
        "sdd-integrate, sdd integrate or the local hook releases it when the spec reaches main. To abandon the spec, "
        "run sdd coord release <lease_id> --outcome abandoned. seq={value3}"
    ),
    "core.newspec.create_spec.8": (
        "No seq allocated or slug reserved ({value1}). Add a remote with a default branch and run git fetch, or "
        "create a spec without coordination using sdd new ... --no-coord"
    ),
    "core.newspec.create_spec.9": "INDEX.md unchanged. In mr mode the post-merge job sdd-integrate adds the entry",
    "core.newspec.run.1": "[ERROR] Specify the spec owner with --owner <name>.",
    "core.newspec.run.2": "Created spec {display_dir}/  (class: {value2}, seq: {value3})",
    "core.newspec.run.3": "requirements.md (keep plan.md in draft until gate2)",
    "core.newspec.run.4": (
        "The main document starts in-review. Fill in {doc}, commit it and open an MR for gate2. The pre-push hook "
        "rejects empty branches."
    ),
    "core.newspec.run.5": "Next steps: spec.md → gate2 → implementation.",
    "core.newspec.run.6": (
        "Next steps: requirements.md → gate2 → plan.md (resources:) → tasks.md → gate3 → sdd coord ready/claim → "
        "implementation."
    ),
    "core.newspec.register.1": "new <type>-<slug> spec",
    "core.newspec.register.2": "spec owner (defaults to the OS username)",
    "core.newspec.register.3": "work without coordination",
    # core.remark
    "core.remark.add.1": "Review comment cannot be empty",
    "core.remark.add.2": "Cannot find '{spec_id}' as a spec in specs/{spec_id} or as a project document",
    "core.remark.add.3": "Use <type>-<slug> for a spec or prd|constitution|architecture|resources|agents for a project document",
    "core.remark.add.4": "Unknown doc '{doc}'. Choose from {value2}",
    "core.remark.add.5": "Spec {spec_id} has no {value2} document",
    "core.remark.add.6": "A quick spec uses only spec.md. Specify --doc spec",
    "core.remark.add.7": "Invalid requirement '{req}'. Expected REQ-NN, NFR-NN or AIQ-NN",
    "core.remark.add.8": "{value1} in spec {spec_id}",
    "core.remark.add.9": "Cannot find {req} in {where}",
    "core.remark.add.10": "Check the requirement number. A comment must refer to an existing requirement",
    "core.remark.add.11": "Coordination unavailable ({value1}). Comment not created",
    "core.remark.add.12": "Run docker compose up -d coord-db and retry. The idempotency key prevents duplicates",
    "core.remark.add.13": "event not found",
    "core.remark.add.14": "Comment not created. This key is already associated with a different comment ({lying})",
    "core.remark.add.15": (
        "If the texts differ, please report the issue. Distinct texts require distinct keys. Repeating the same "
        "command should return the same record without error"
    ),
    "core.remark.listing.1": "Coordination unavailable ({value1})",
    "core.remark.resolve.1": "Unknown state '{state}'. Choose accepted or rejected",
    "core.remark.resolve.2": "--accepted or --rejected --why '…'",
    "core.remark.resolve.3": "--rejected requires --why",
    "core.remark.resolve.4": "Provide a reason when rejecting a comment",
    "core.remark.resolve.5": "Invalid ID '{rid}'. Expected <spec>#<n>",
    "core.remark.resolve.6": "Coordination unavailable ({value1}). Decision not recorded",
    "core.remark.resolve.7": "Cannot find comment {rid}",
    "core.remark.resolve.8": "Comment {rid} is already closed ({state})",
    "core.remark.resolve.9": "Only open → accepted|rejected is allowed. Discuss a disputed decision in a new spec",
    "core.remark.resolve.10": "Coordination unavailable ({value1}). Decision not recorded",
    "core.remark.journal_place.1": (
        "{spec_id} is a project document. Project documents have no journal for a decision entry. View the decision "
        "with sdd remark list --spec {spec_id}"
    ),
    "core.remark.journal_place.2": "Spec directory missing from the working tree ({value1})",
    "core.remark.journal_place.3": "HEAD is detached",
    "core.remark.journal_place.4": "Git unavailable or HEAD unreadable ({value1}: {exc})",
    "core.remark.journal_place.5": "in a separate documentation branch for the spec (docs/{spec_id}-…)",
    "core.remark.journal_place.6": (
        "In mr mode, the entry was written to the default branch {default}, where agents cannot commit. Move it "
        "{docs} and open an MR"
    ),
    "core.remark.journal_place.7": "Branch {branch} belongs to neither spec {spec_id} nor the default branch {default}",
    "core.remark.journal_place.8": "Task branch {branch} will carry the entry to {default} with its code. Record a decision without code {docs}",
    "core.remark.format_journal_line.1": "{id} {state} (author {by}, {doc}{value5}): {first}{tail}",
    "core.remark.journal_line.1": "Cannot find specs/{spec}. Entry not written",
    "core.remark.run_list.1": (
        "[warn] Missing add events for comments {value1}. The decisions remain visible, but garbage collection "
        "removed the original text"
    ),
    "core.remark.run_list.2": (
        "[info] State reconstructed from cursor {since_cursor}. The client cannot verify full history. Only "
        "orphan_resolves identifies confirmed losses"
    ),
    "core.remark.run_list.3": "Comments: {len}",
    "core.remark.run_resolve.1": (
        "Rewrite the quotation in journal_line (escape pipes as \\| or remove the leading hyphen), then append it to "
        "{journal} on the spec branch"
    ),
    "core.remark.run_resolve.2": (
        "The header has an empty field or a pipe in the author (git user.name or .sdd/agent), kind or timestamp. "
        "Correct the author and append the entry manually to {journal} as - <date> <time> | <who> | remark | …"
    ),
    "core.remark.run_resolve.3": "Missing entry header. Use - <date> <time> | <who> | remark | … and append it to {journal} on the spec branch",
    "core.remark.run_resolve.4": (
        "Append journal_line to {journal} on the spec branch and commit it. For a decision without task code, use a "
        "separate documentation branch (docs/{spec}-…)"
    ),
    "core.remark.run_resolve.5": "[ERROR] Decision {id} → {state} was published but the journal entry failed ({journal_error}). {advice}",
    "core.remark.run_resolve.6": "{id} {state}. Entry recorded in the journal for spec {spec}",
    "core.remark.register.1": "structured review comments: add | list | resolve",
    "core.remark.register.2": "add a comment to a spec or project document",
    "core.remark.register.3": "<spec-id> or a project document (prd|constitution|architecture|resources|agents)",
    "core.remark.register.4": "spec document (omit for project documents)",
    "core.remark.register.5": "related REQ-NN or NFR-NN",
    "core.remark.register.6": "comment text",
    "core.remark.register.7": "recipient (defaults to the spec owner)",
    "core.remark.register.8": "show comments as structured data",
    "core.remark.register.9": "limit to this spec",
    "core.remark.register.10": "addressed to me (identity from SDD_HOLDER, .sdd/agent, SDD_AGENT or git config)",
    "core.remark.register.11": "only open comments",
    "core.remark.register.12": "addressed to this agent",
    "core.remark.register.13": "resolve a comment",
    "core.remark.register.14": "accepted",
    "core.remark.register.15": "rejected (requires --why)",
    "core.remark.register.16": "reason (required with --rejected)",
    # core.taskcmd
    "core.taskcmd.module.1": "--force with a journal entry",
    "core.taskcmd.module.2": (
        "# Journal — {ref}\n"
        "\n"
        "> The integrator appends spec commits with sdd task done, sdd approve gate4 or sdd task journal.\n"
        "> Format: date | author | hash | message\n"
        "\n"
    ),
    "core.taskcmd._blobs.1": "hash-object returned {len} hashes for {len_2} paths",
    "core.taskcmd.code_fingerprint.1": "Cannot compute the spec code fingerprint ({value1})",
    "core.taskcmd.evidence_transfers.1": "entry has no code fingerprint",
    "core.taskcmd.transfer_line.1": "code fingerprint unchanged",
    "core.taskcmd.transfer_line.2": "code fingerprint changed",
    "core.taskcmd.transfer_line.3": "code fingerprint not checked ({detail})",
    "core.taskcmd.transfer_line.4": "Carried the {suite} run over from @{origin} to @{stamp}, {verdict}",
    "core.taskcmd.__init__.1": "rev-parse {head} returned an invalid response ({value2!r})",
    "core.taskcmd.__init__.2": "Invalid history record ({value1!r})",
    "core.taskcmd.__init__.3": "No HEAD entry for {value1} in history",
    "core.taskcmd._git.1": "Cannot find Git on PATH",
    "core.taskcmd._git.2": "git {value1} did not respond within {timeout:g} s",
    "core.taskcmd._git.3": "git {value1} exited with code {returncode} ({err})",
    "core.taskcmd.resolve.1": "cat-file --batch-check returned {len} lines for {value2} requests",
    "core.taskcmd._fetch.1": "log --name-only -z returned an invalid record ({value1!r})",
    "core.taskcmd._fetch.2": "log --name-only -z has no entry for {value1}",
    "core.taskcmd._next_portion.1": "HistoryIndex: {key} has no commits without files, but no result was returned",
    "core.taskcmd.journal_sync.1": "Cannot find spec specs/{spec_id}",
    "core.taskcmd.amend_evidence_sha.1": "No run recorded in specs/{spec_id}/journal.md. Run sdd task evidence first",
    "core.taskcmd.amend_evidence_sha.2": "No run recorded in specs/{spec_id}/journal.md. Run sdd task evidence first",
    "core.taskcmd.amend_evidence_sha.3": "Git unavailable. No @sha recorded",
    "core.taskcmd.amend_evidence_sha.4": "already up to date",
    "core.taskcmd.amend_evidence_sha.5": 'rerun the suite and record it with sdd task evidence {spec_id} "<suite> N/N"',
    "core.taskcmd.amend_evidence_sha.6": "Cannot verify a transfer without a code fingerprint. Please {hint}",
    "core.taskcmd.amend_evidence_sha.7": "{error}. Transfer not verified",
    "core.taskcmd.amend_evidence_sha.8": ". Spec code commits outside the run: {value1}",
    "core.taskcmd.amend_evidence_sha.9": " and {value1} more",
    "core.taskcmd.amend_evidence_sha.10": "Spec code changed after the run (entry fingerprint {value1}, HEAD {fp}). Please {hint}{outside}",
    "core.taskcmd.amend_evidence_sha.11": "(carried over from @{origin}) @{sha}",
    "core.taskcmd.write_evidence.1": "Provide run details, for example e2e 101/101",
    "core.taskcmd.write_evidence.2": "Cannot parse '{run}'. Expected <suite> <result> with suite in {value2} (for example e2e 101/101)",
    "core.taskcmd.write_evidence.3": "Cannot compute a code fingerprint because Git is unavailable",
    "core.taskcmd.write_evidence.4": " code:{fp}",
    "core.taskcmd.write_evidence.5": "Cannot find spec specs/{spec_id}",
    "core.taskcmd.write_evidence.6": "{error}. An entry without a fingerprint cannot be transferred",
    "core.taskcmd._red_run_warning.1": (
        "{suite} {killed}/{total}: inconsistent counts. Acceptance always rejects this entry, even with accepted-by"
    ),
    "core.taskcmd._red_run_warning.2": (
        "{suite} {killed}/{total}: failed run. Gate4 and evidence:{suite} require either a passing run or an entry "
        "with accepted-by <who>: <why> from a third party other than the author or gate reviewer"
    ),
    "core.taskcmd.module.3": "run details",
    "core.taskcmd.run_evidence.1": (
        "[ERROR] Incompatible flags ({value1}). --amend-sha rewrites the latest run's @sha and accepts neither run "
        "details nor --who"
    ),
    "core.taskcmd.run_evidence.2": "[ERROR] Provide run details, for example e2e 101/101, or use --amend-sha to update the last entry",
    "core.taskcmd.run_evidence.3": "[info] Spec code fingerprint code:{fp}, files {files}, uncommitted {len}{extra}",
    "core.taskcmd.release_check.1": "{target} and {spec_target}",
    "core.taskcmd.release_check.2": "Coordination unavailable ({value1}) — cannot verify release(done). {HINT}",
    "core.taskcmd.release_check.3": (
        "No released(done) event or completed record for {both} — the task was not claimed and completed through "
        "coordination. {HINT}"
    ),
    "core.taskcmd.release_check.4": "Git unavailable ({exc}) — cannot match commit Lease: trailers to release(done). {HINT}",
    "core.taskcmd.release_check.5": (
        "Missing lease trailer. {both} has a completed record but no released(done) events — those events expired (sdd "
        "coord gc --days) or were removed. Cannot verify Lease: trailers. {HINT}"
    ),
    "core.taskcmd.release_check.6": (
        "Lease chain confirmed. A commit carries prev_lease_id {value1}, and the released lease for {both} names it "
        "as its predecessor"
    ),
    "core.taskcmd.release_check.7": (
        "Missing lease trailer. None of the {commits} spec commits from {ref} carries a Lease: from released(done) "
        "for {both} — neither a task nor a spec lease matches (release_leases={release_leases} "
        "commit_leases={commit_leases}). {HINT}"
    ),
    "core.taskcmd.release_check.8": "Confirmed by the task lease for {target}",
    "core.taskcmd.release_check.9": (
        "No commit for task {task_id} under the spec lease. The released(done) lease for {spec_target} occurs in spec "
        "commits, but none names {task_id} — a spec lease covers multiple tasks, so a commit must name this one. Tasks "
        "named in commits: {value4}. {HINT}"
    ),
    "core.taskcmd.release_check.10": "Confirmed by the spec lease for {spec_target} (task commits: {value2})",
    "core.taskcmd.mark.1": "Expected <spec-id>#T-NN",
    "core.taskcmd.mark.2": "Cannot find spec specs/{spec_id}",
    "core.taskcmd.mark.3": "{spec_id} has no tasks.md. Is it a quick spec?",
    "core.taskcmd.mark.4": "Could not update journal ({exc}). Run sdd task journal {spec_id}",
    "core.taskcmd.mark.5": "{spec_id}#{task_id} is already {value3} ({box_to})",
    "core.taskcmd.mark.6": "Cannot find {spec_id}#{task_id} in tasks.md",
    "core.taskcmd.mark.7": "task done {task_id}: confirmed by spec lease spec:{spec_id}, task commits: {where}",
    "core.taskcmd.mark.8": "Could not mark {spec_id}#{task_id} — {exc}",
    "core.taskcmd.run.1": "[ERROR] Incompatible flags ({value1}). --undo clears the mark without verification. --check only verifies it",
    "core.taskcmd.run.2": "  Lease: trailers in spec commits: {commit_leases}",
    "core.taskcmd.run.3": (
        "OK {target}: spec commit from {ref} carries Lease: {matched} (spec commits: {commits}, release(done): "
        "{release_leases})"
    ),
    "core.taskcmd.run_journal.1": "{file}: += {added} {hashes}  (integrator documentation commit)",
    "core.taskcmd.register.1": (
        "tasks: done <spec-id>#T-NN [--undo|--force|--check] marks [x] on main (integrator). journal <spec-id> "
        "appends spec commits to journal.md"
    ),
    "core.taskcmd.register.2": "start searching for spec commits here (default HEAD)",
    "core.taskcmd.register.3": "'<suite> <result> [details]', for example \"e2e 101/101 (T-03)\"",
    "core.taskcmd.register.4": "person or agent that ran the suite (defaults to session agent or git user.name)",
    "core.taskcmd.register.5": "update the most recent run's @sha to the current HEAD after the final code commit",
    "core.taskcmd.register.6": "<spec-id>#T-NN (or task:<spec-id>#T-NN)",
    "core.taskcmd.register.7": "clear the mark without verification",
    "core.taskcmd.register.8": "skip matching Lease: to release(done) and leave a note in journal.md",
    "core.taskcmd.register.9": "verify only, leave tasks.md unchanged",
    "core.taskcmd.register.10": (
        "start searching for spec commits here (defaults to the integrator's HEAD on main). An explicit --ref is "
        "incompatible with --undo"
    ),
    "core.taskcmd.register.11": (
        "integrator: merge <branch> into main → validate --fix → verify Lease: and mark task done → one documentation "
        "commit → merged event"
    ),
    "core.taskcmd.register.12": "task branch, for example spec/<id>/T-NN (inferred from the merge commit with --post-merge)",
    "core.taskcmd.register.13": (
        "follow up on a merge in CI with lease verification, task completion, journal, documentation commit and "
        "merged event. Exit 2 if the SHA is not a merge commit"
    ),
    "core.taskcmd.register.14": "preview commits, leases, targets, checks and warnings without merging",
    "core.taskcmd.register.15": "merge, validate --fix and commit without coordination, task completion or an event",
    "core.taskcmd.register.16": "only publish a missing merged event for an already merged branch using the pending file or Git history",
    "core.taskcmd.register.17": (
        "agent: git fetch + git merge --ff-only <remote>/<default> at the same tip as integrate, then changes() from "
        "the saved cursor (exit 3 if action is required)"
    ),
    "core.taskcmd.register.18": "page size and initial tail length. The client follows multiple pages and respects the server limit",
    "core.taskcmd.register.19": "read events only, without fetch or merge",
    "core.taskcmd.register.20": "start at this cursor (overwrites .sdd/cursor)",
    "core.taskcmd.register.21": "show spec acceptance status, DONE items, conditions and results (exit 1 for blockers)",
    "core.taskcmd.register.22": "stdout always contains a single JSON object. Human-readable messages go to stderr",
    "core.taskcmd.dod.1": "Cannot find spec specs/{spec_id}",
    "core.taskcmd.run_dod.1": (
        "[info] {spec}: no DoD check. The {value2} template has no DONE section. See the class criteria in "
        "specs/definition-of-done.md"
    ),
    "core.taskcmd.run_dod.2": "[info] {spec}: DoD satisfied ({len} items)",
    "core.taskcmd.run_dod.3": "[warn] Unchecked items: {len}",
    "core.taskcmd.run_dod.4": "[warn] Failed conditions: {len}. A check mark cannot replace verification",
    "core.taskcmd.classify_events.1": "default branch tip",
    "core.taskcmd.classify_events.2": "Merged {value1}: {named}. Rebase your next task branch onto {onto}",
    "core.taskcmd.classify_events.3": "approved, tasks available through ready",
    "core.taskcmd.classify_events.4": "returned for changes. Update the document and request a new review",
    "core.taskcmd.classify_events.5": "closed",
    "core.taskcmd.classify_events.6": "dropped",
    "core.taskcmd.classify_events.7": "status: {status}",
    "core.taskcmd.classify_events.8": "Your spec {spec_id} is {what} ({value3})",
    "core.taskcmd.classify_events.9": "{kind} affects your resources ({value2}). Read the ADR and update the plan if necessary",
    "core.taskcmd.open_remark_signals.1": (
        "Comment {rid} on {where} by {value3}: {first}. Resolve with sdd remark resolve {rid} --accepted|--rejected "
        "--why '…'"
    ),
    "core.taskcmd.lost_targets.1": "Stop. Your lease expired. Claim again and use the new Lease: trailer on your next commit",
    "core.taskcmd.lost_targets.2": "Stop. Another holder ({value1}) owns this target. Coordinate with them or choose another task",
    "core.taskcmd.rebase_hint.1": (
        "Task branches still awaiting merge into {main_name}: {value2}. Measure lag separately with git rev-list "
        "--left-right --count {main_name}...<branch>"
    ),
    "core.taskcmd.name_what_is_left.1": "{remaining} events remain after reading {SYNC_MAX_PAGES} pages. Run sdd sync again",
    "core.taskcmd.name_what_is_left.2": "{detail}. Events still available within the retention window: {available}",
    "core.taskcmd.name_what_is_left.3": (
        "The first run reads the tail and intentionally skips {skipped_before} earlier events. Use sdd sync --cursor "
        "<n> to retrieve them"
    ),
    "core.taskcmd.sync.1": "Git unavailable ({exc})",
    "core.taskcmd.sync.2": "The working tree has uncommitted changes. Commit or stash them",
    "core.taskcmd.sync.3": "Run git status, then sdd sync",
    "core.taskcmd.sync.4": "Cannot determine the default branch tip ({value1}: {value2}). No fast-forward performed",
    "core.taskcmd.sync.5": "{head} and {ref} have no common ancestor",
    "core.taskcmd.sync.6": "Cannot find ref '{ref}' in the repository",
    "core.taskcmd.sync.7": "{why}. No fast-forward performed",
    "core.taskcmd.sync.8": (
        "{head} is {behind} commits behind {ref} and {ahead} ahead. Cannot fast-forward. Run git rebase {ref_2}, "
        "resolve conflicts as the branch holder, then run sdd sync"
    ),
    "core.taskcmd.sync.9": "Could not fast-forward to {ref}",
    "core.taskcmd.sync.10": "Run git status, then sdd sync",
    "core.taskcmd.run_sync.1": "[warn] Coordination unavailable ({value1}). Events were not read",
    "core.taskcmd.run_sync.2": ", merge completed",
    "core.taskcmd.module.4": "Quote the entry safely by escaping pipes as \\| or removing the leading hyphen",
    "core.taskcmd.journal_line_checked.1": (
        "Journal entry not written. Missing header - <date> <time> | <who> | <kind> | at the start of “{value1}”. Use "
        "common.journal_record(who, kind, body)"
    ),
    "core.taskcmd.journal_line_checked.2": (
        "Journal entry not written. Another entry header “{sample}” follows “{value1}”. Any line break before it "
        "would create a {value3} entry. {SAFE_QUOTE_FORM}"
    ),
    "core.taskcmd.journal_append.1": "No line {at} in spec {spec_id}'s journal.md ({len} lines)",
    "core.taskcmd._warnings_for.1": (
        "released(done) events remain but the completed record was cleared by a merge, another local-only ready call seeing a "
        "checked task, or abandonment or failure. The mark will use an old lease"
    ),
    "core.taskcmd._warnings_for.2": "completed record exists, but released(done) events expired. Cannot verify Lease: trailers",
    "core.taskcmd.default_tip.1": (
        "No remote. Using local branch '{local}' as the base. Commit, lease and target counts may be too high if "
        "'{local}' is behind the server"
    ),
    "core.taskcmd.default_tip.2": "Fetch failed. Cached remote refs used for the base may be stale",
    "core.taskcmd.default_tip.3": "No fetch performed. Cached remote refs used for the base may be stale",
    "core.taskcmd.default_tip.4": (
        "Remote is behind. Local branch '{local_name}' leads {value2} by {ahead} commits and contains it. Using the "
        "local base to exclude its own commits from the range"
    ),
    "core.taskcmd.default_tip.5": (
        "Local branch '{local_name}' and {value2} have diverged (+{ahead}/-{behind}). Using the remote and counting "
        "from the merge base"
    ),
    "core.taskcmd.resolve_base.1": "Invalid range base ({exc})",
    "core.taskcmd.resolve_base.2": "Base {value1} is ahead of the branch. Counting from the merge base {value2}",
    "core.taskcmd.gate_stale_warnings.1": (
        "{gate} recorded by {by} at {at}. The branch changes this document, which will need approval again after merge"
    ),
    "core.taskcmd.gate_stale_warnings.2": (
        "This branch recorded {gate} ({by}, {at}), but the document on {main_name} has since changed. Run git merge "
        "{main_name} and request a new review"
    ),
    "core.taskcmd._stale_error.1": (
        "gate_stale check failed ({value1}: {value2}). The gate record and document for {target} could not be compared"
    ),
    "core.taskcmd.emit_only.1": "'{branch}' is not yet merged into HEAD. Run sdd integrate first",
    "core.taskcmd.emit_only.2": "Coordination unavailable ({value1})",
    "core.taskcmd.emit_only.3": "Coordination unavailable ({value1}). Kept the pending file. Retry later",
    "core.taskcmd._rebuild_failed.1": "[warn] Graph rebuild failed ({reason}). The merge is unaffected. Run sdd graph ingest later",
    "core.taskcmd._rebuild_graph.1": "graph not configured",
    "core.taskcmd._rebuild_graph.2": "sdd graph ingest exited with code {rc}",
    "core.taskcmd.integrate.1": "Cannot find branch '{branch}' ({exc})",
    "core.taskcmd.integrate.2": "Run integrate on {main_name} (currently on {head})",
    "core.taskcmd.integrate.3": "The working tree has uncommitted changes. Commit or stash them",
    "core.taskcmd.integrate.4": "already merged: '{branch}' is already an ancestor of {main_name}",
    "core.taskcmd.integrate.5": (
        "Coordination unavailable ({value1}). Cannot determine branch targets. With --no-coord, merge, validate and "
        "commit without marking tasks or emitting an event"
    ),
    "core.taskcmd.expand_targets.1": "Target is neither task: nor spec:. Nothing to mark",
    "core.taskcmd.expand_targets.2": "quick spec: run sdd approve <id> gate4 manually",
    "core.taskcmd.expand_targets.3": "no open tasks",
    "core.taskcmd._gc_line.1": "Pending merge records: {value1}, oldest age: ",
    "core.taskcmd._gc_line.2": "none",
    "core.taskcmd._gc_line.3": "{oldest} s",
    "core.taskcmd._gc_line.4": "[info] gc: complete — removed {value1} events and {value2} marked records; {tail}",
    "core.taskcmd._gc_line.5": "[info] gc: skipped — daily sweep already ran ({value1}); {tail}",
    "core.taskcmd._finish.1": "[warn] the merge changed sddcp/ — validate --fix runs in a subprocess (merged code executed)",
    "core.taskcmd._finish.2": (
        "git reset --hard ORIG_HEAD undoes the merge and --fix changes (INDEX); alternatively, fix the problem and "
        "run sdd task done manually"
    ),
    "core.taskcmd._finish.3": "NOT marked when merging {branch} → {main_name} (merge {value3}): {value4}",
    "core.taskcmd._finish.4": "Resolve the issue and run git commit for the task marks and journal. With a remote, run sdd integrate --post-merge <SHA> with the merge SHA after a successful push. Without a remote, run sdd integrate --emit-only {branch}.",
    "core.taskcmd._finish.5": "already done: {value1} marked earlier (merge {value2})",
    "core.taskcmd._finish.6": "no targets: no branch commits have a Lease: trailer with release(done)",
    "core.taskcmd._finish.7": "no targets marked (see skipped)",
    "core.taskcmd._finish.8": (
        "[warn] slug leases still held ({slug_release_error}) — the next post-merge run or TTL expiry will release them"
    ),
    "core.taskcmd._finish.9": "Skipped settle_completed and the merged event. Slug reservations expire at integration or at TTL.",
    "core.taskcmd._finish.10": "[warn] completed entries retained ({value1}). With a remote, retry sdd integrate --post-merge <SHA> with the merge SHA after a successful push.",
    "core.taskcmd._finish.11": "Skipped the merged event.",
    "core.taskcmd._finish.12": "[warn] gc: daily sweep failed ({error}) — no timestamp recorded; the next integrate will retry",
    "core.taskcmd._finish.13": "daily sweep and merged event skipped",
    "core.taskcmd._post_merge_internal_error.1": "[ERROR] post-merge: internal error ({value1}: {value2}), unrelated to coordination. With a remote, run sdd integrate --post-merge <SHA> with the merge SHA after a successful push. Without a remote, run sdd integrate --emit-only {branch}.",
    "core.taskcmd._post_merge_internal_error.2": (
        "[warn] could not save the pending merged event (.sdd/pending-merged-<sha>.json) — see the original error above"
    ),
    "core.taskcmd._would_mark.1": "{spec_id}: missing tasks.md (quick spec?)",
    "core.taskcmd.post_merge.1": "commit '{merge_commit}' not found ({exc})",
    "core.taskcmd.post_merge.2": (
        "{value1} has only one parent — a merge commit is required (project settings: merge_method=merge, "
        "squash_option=never)"
    ),
    "core.taskcmd.post_merge.3": (
        "run --post-merge on the merge commit or a descendant: HEAD {value1} does not contain {value2} (git checkout "
        "{value3} or check out a later main tip)"
    ),
    "core.taskcmd.post_merge.4": "working tree has changes — commit or stash them",
    "core.taskcmd.post_merge.5": "coordination unavailable ({value1}) — cannot determine merge targets",
    "core.taskcmd.unpublished": "The shared branch does not confirm HEAD. Check the push and retry.",
    "core.taskcmd.unverified_pending": "No verified event for this revision. Run sdd integrate --post-merge <SHA>.",
    "core.taskcmd.stale_pending": "HEAD does not contain the pending merge.",
    "core.taskcmd.run_integrate.1": "incompatible flags: {value1}",
    "core.taskcmd.run_integrate.2": "branch required: sdd integrate <branch> or sdd integrate --post-merge <sha> after merging in GitLab",
    "core.taskcmd.run_integrate.3": "[warn] could not publish the merged event: {value1} — retry with {value2}",
    # core.template
    "core.template.build.1": "run sync in the platform repository (requires SDD/AGENTS.TEMPLATE.md)",
    "core.template.sync.1": "Rebuilt template: {TEMPLATE} ({n} files)",
    "core.template._diff.1": "only in template: {rel}{x}",
    "core.template._diff.2": "missing from template: {rel}{x}",
    "core.template._diff.3": "differs: {rel}{x}",
    "core.template.check.1": "missing template — run sdd template sync",
    "core.template.check.2": "Template is out of sync with process files. Run sdd template sync:",
    "core.template.check.3": "Template is up to date.",
    "core.template.register.1": "new project template: sync (rebuild) | check (verify it is up to date in CI)",
    # core.tracelog
    "core.tracelog.read.1": "no trace: {value1} has not been created (no rejections, exceptions or graph calls)",
    "core.tracelog.read.2": " matching the filters (since={value1}, kind={value2})",
    "core.tracelog.read.3": "no records{what} in the existing file: {p}",
    "core.tracelog.run.1": "trace: {path}  records: {value2}",
    "core.tracelog.run.9": " ({value1} distinct)",
    "core.tracelog.register.1": "summarize the local trace of rejections, exceptions and graph calls by kind and rule",
    "core.tracelog.register.2": "include entries from this ISO date or time onward (YYYY-MM-DD)",
    "core.tracelog.register.3": "show only this kind of entry",
    "core.tracelog.register.4": "output as a JSON object",
    # tests
    "tests.tree_changes.clean": "clean",
    # core
    "core.common.unknown_version": "version not reported",
    "core.init.vendored": ", vendored sddcp",
    "core.metrics.empty_period": "empty period",
    "core.taskcmd.none": "none",
    "core.taskcmd.undone": "unmarked",
    "core.taskcmd.marked": "marked",
    "core.taskcmd.reviewer": "reviewer",
    "core.taskcmd.reviewer_by": "reviewer",
    # core.validate
    "core.validate.check_spec_dirs.1": "specs/{name}: expected <type>-<slug> (types: {value2})",
    "core.validate.check_spec_dirs.2": "specs/{name}: missing {name_2}",
    "core.validate.check_spec_dirs.3": "specs/{name}: seq {seq} already in use ({value3})",
    "core.validate.check_spec_dirs.4": "specs/{name}: uid duplicates {value2}",
    "core.validate.check_front_matter.1": "{rel}: missing front matter (---)",
    "core.validate.check_front_matter.2": "{rel}: id '{value2}' != directory name '{name}'",
    "core.validate.check_front_matter.3": "{rel}: type '{value2}' != type from name '{type}'",
    "core.validate.check_front_matter.4": "{rel}: invalid status '{value2}' (allowed: {value3})",
    "core.validate.check_front_matter.5": "{rel}: owner is empty",
    "core.validate.check_front_matter.6": "{rel}: missing uid — create specifications with `sdd new`",
    "core.validate.check_front_matter.7": "{rel}: missing front matter (---)",
    "core.validate.check_front_matter.8": "{rel}: id '{value2}' != directory name '{name}'",
    "core.validate.check_front_matter.9": "{rel}: invalid status '{value2}'",
    "core.validate.check_placeholders.1": "{rel}: unfilled placeholders with status {status}: {sample}",
    "core.validate.check_placeholders.2": "{rel}: unfilled placeholders: {sample}",
    "core.validate.check_origin.1": "{rel}: origin is empty — specify a core ID, the path to a charter or none",
    "core.validate.check_origin.2": "{rel}: origin '{token}' refers to a missing prd/core.md",
    "core.validate.check_origin.3": "{rel}: origin '{token}' missing from prd/core.md",
    "core.validate.check_origin.4": "{rel}: origin '{token}' marked deprecated in the core",
    "core.validate.check_origin.5": "{rel}: origin file '{token}' does not exist",
    "core.validate.check_origin.6": "{rel}: origin '{token}' must be a core ID, a path or none",
    "core.validate.check_links.1": "{rel}:{value2}: broken link: {target}",
    "core.validate.requirement_ids.1": "invalid requirement ID {value1}",
    "core.validate.check_requirement_home.1": "{rel}: requirement row outside {name} — requirements belong only in {name_2}",
    "core.validate._resource_kind_problem.1": "resource '{token}' (kind {kind}) disallowed by class profile (resource_kinds: {value3})",
    "core.validate.check_resource_token.1": "{rel}: resources '{token}' must use kind:name (kind ∈ {value3})",
    "core.validate.check_resource_token.2": "{rel}: resources '{token}' missing from the resource registry ({rel_2})",
    "core.validate.check_resource_token.3": "{rel}: resources '{token}' marked deprecated",
    "core.validate.check_resource_token.4": "{rel}: resources '{token}' marked planned — implementation pending",
    "core.validate.check_resources.1": "{rel}: resources is empty — impact analysis and coordination will miss the specification",
    "core.validate.check_tasks.1": "{rel}: line {n} — {reason}",
    "core.validate.check_tasks.2": "{rel}: could not parse {id} (line {line}) — {reason}. It will be absent from ready()",
    "core.validate.check_tasks.3": "{rel}: duplicate task {t}",
    "core.validate.check_tasks.4": "{rel}: {id} deps references missing task {dep}",
    "core.validate.check_tasks.5": "{rel}: {id} depends on itself",
    "core.validate.check_tasks.6": "{rel}: {id} resources '{token}' must use kind:name",
    "core.validate.check_tasks.7": "{rel}: {id} resources '{token}' missing from the registry",
    "core.validate.check_tasks.8": "{rel}: {id} references {q}, missing from {name}",
    "core.validate.check_tasks.9": "Markup errors in completed specifications: ",
    "core.validate.check_adr_refs.1": "{rel}: link to missing ADR adr/{value2}.md",
    "core.validate.check_profiles.1": "profiles/{c}.md is missing — task class has no profile",
    "core.validate.check_profiles.2": "{rel}: resource_kinds '{kind}' must be one of {value3}",
    "core.validate.check_profiles.3": "{rel}: dod '{dod}' has no `## + {dod}` section in specs/definition-of-done.md",
    "core.validate.check_selfcheck.1": " and {value1} more",
    "core.validate.check_selfcheck.2": (
        "specs/{name}: DoD condition passes before work starts ({len}: {shown}) — status {status}. Check that the "
        "condition distinguishes before from after"
    ),
    "core.validate.check_selfcheck.3": (
        "specs/{name}: {value2} — code on a hook path requires `evidence:e2e` in DONE. Add “- [ ] … <!-- check: "
        "evidence:e2e -->” or the line “e2e not required: <reason>” to {name_2}"
    ),
    "core.validate.check_selfcheck.4": (
        "specs/{name}: APPROVED {value2} differs from the side_effect_prod step in the plan ({value3}) — approval for "
        "the irreversible step will be rejected"
    ),
    "core.validate.check_selfcheck.5": "specs/{name}: the text mentions step {value2}, missing from the plan’s step table",
    "core.validate.check_approval_steps.1": (
        "specs/{name}: class {value2} has status done but plan.md lacks a table with a risk class column — "
        "side_effect_prod steps are unmarked and the approval gate was skipped"
    ),
    "core.validate.check_approval_steps.2": (
        "specs/{name}: status done but side_effect_prod steps lack approval in journal.md: {value2} (line `APPROVED "
        "<step> by <name> <ISO-ts>`)"
    ),
    "core.validate.index_problem.1": "lines with no document: {value1}",
    "core.validate.index_problem.2": "duplicate keys: {value1}",
    "core.validate.check_indexes.1": "[fix] regenerated {label}",
    "core.validate.check_indexes.2": "{label} edited by hand ({what}) — the generator never produces these lines. Run sdd validate --fix",
    "core.validate.check_indexes.3": (
        "{label} is stale — sdd-integrate will rebuild the index after merge (locally: sdd validate --fix). The "
        "status commit can leave it unchanged"
    ),
    "core.validate.merge_aware_ref.1": (
        "could not read both sides of the merge: {value1}. Resolve conflicts (`git add`) or abort the merge (`git "
        "merge --abort`) and retry"
    ),
    "core.validate.check_gate_drift.1": "{kind}: could not check for gate drift — {exc}",
    "core.validate.check_gate_drift.2": (
        "{doc}: {gate} recorded ({by}, {at}{note}), document changed since then — reapproval required after merge "
        "(current status: {status})"
    ),
    "core.validate.check_orphan_gate4.1": (
        "specs/{name}: gate4 recorded ({by}, {at}{note}) but specification status is {status}: acceptance revoked or "
        "lost"
    ),
    "core.validate.drift_message.1": (
        "{key}: changed after approval ({gate}) — reapproval required. Owner `{owner}` restores `status: in-review` "
        "in {key} and asks the reviewer to run `{approve_command}`. The reviewer leaves the document unchanged"
    ),
    "core.validate.require_approval.1": "{key}: status approved/done without a {gate} record in approvals/{name} — {approve_command}",
    "core.validate.check_gated_doc_owners.1": (
        "{rel}: neither this document nor the main specification document names an owner — `owner_of` falls back to "
        "the first commit author, so the self-approval rule will check the wrong person. Set `owner:` (for a new "
        "project: `sdd init --owner`)"
    ),
    "core.validate.check_hooks_exec_bit.1": "githooks missing the executable bit in the index ({value1}): git add --chmod=+x githooks/*",
    "core.validate.check_conflict_markers.1": "{rel}: Git conflict markers ({value2})",
    "core.validate.check_merge_driver.1": (
        "`.gitattributes` uses merge=ours (INDEX.md) without a configured driver — merging will cause a conflict. Run "
        "git config merge.ours.driver true"
    ),
    "core.validate.git_history_state.1": "git missing from PATH",
    "core.validate.adr_immutability_violations.1": "ADR deleted — keep the file and mark the decision Superseded",
    "core.validate.check_adr_immutability.1": (
        "ADR-guard: could not verify ADR immutability ({exc}) — pre-commit fails closed like commit-range. Fix Git "
        "and retry the commit"
    ),
    "core.validate.check_adr_immutability.2": (
        "ADR-guard: could not verify ADR immutability ({exc}) — CI treats this as an error. The job requires Git "
        "(extends: .with-git in .gitlab-ci.yml)"
    ),
    "core.validate.check_adr_immutability.3": "CHECK SKIPPED: could not verify ADR immutability ({exc})",
    "core.validate.check_adr_immutability.4": (
        "{path}: ADRs are immutable ({value2}) — to clarify, run sdd adr amend {stem} --spec <id> --title … . For a "
        "new decision, create an ADR (Supersedes) and add Superseded by to the previous one"
    ),
    "core.validate.check_registry_duplicates.1": "{rel}: duplicate resource {rid} (lines {value3}) after a union merge — keep one row",
    "core.validate.check_front_matter_duplicates.1": (
        "{rel}: duplicate front matter key '{key}' (lines {value3}) after a union merge — keep one value"
    ),
    "core.validate.check_registry_migration.1": (
        "{rel}: the registry table remains in the architecture document but its source is {rel_2}. Move the rows or "
        "remove the table, retaining the link"
    ),
    "core.validate.check_table_rows.1": (
        "{rel}:{line}: {cells} cells, header has {header} — document status {status}. Escape “|” inside a cell as "
        "“\\|” to match the header"
    ),
    "core.validate._build_history_index.1": "git rev-parse HEAD: no response in {timeout:g} s",
    "core.validate._build_history_index.2": "git {value1}: no response in {timeout:g} s",
    "core.validate.acceptance_bases.1": "could not read MR base {value1} — checking acceptance against the working tree",
    "core.validate.acceptance_bases.2": "MR base missing (no refs for branch {default}) — checking acceptance against the working tree",
    "core.validate.acceptance_range_commits.1": "could not calculate the MR range ({exc}) — checking acceptance against the working tree",
    "core.validate.acceptance_range_commits.2": "could not calculate the MR range ({exc}) — checking acceptance against the working tree",
    "core.validate.check_acceptance_record.1": " at gate commit {value1}",
    "core.validate.check_acceptance_record.2": " (gate4 {value1} in MR range — checking acceptance against the working tree{in_range_advice})",
    "core.validate.check_acceptance_record.3": (
        "{key}: acceptance bypassed via trailer Gate-Bypass: {why} in gate commit {value3} ({by}) — bypass visible in "
        "history"
    ),
    "core.validate.check_acceptance_record.4": "{key}: status done but acceptance failed{at} — {text}{approvals_transition_hint}",
    "core.validate.in_range_advice.1": ": gate4 in the same MR",
    "core.validate.in_range_advice.2": ". Already merged gate4? Update the default branch refs with git fetch",
    "core.validate.in_range_advice.3": ". The base is local branch {default}. It lacks a remote ref and does not include gate4",
    "core.validate._transition_hint.1": ". Treat gates before the transition as historical: `{LEGACY_UNTIL_KEY} = <full sha>`",
    "core.validate._transition_hint.2": (
        "{head}. Only SDD_GATES_MODE sets mr mode, while sdd.toml says “{value2}”. The sdd.toml history has no "
        "transition commit. Specify one explicitly"
    ),
    "core.validate._transition_hint.3": "{head}. Check the commit that switched to mr mode: `{TRANSITION_COMMAND}`",
    "core.validate.check_legacy_until.1": "{value1} — could not read the history boundary. Checking every gate",
    "core.validate.check_legacy_until.2": "{key} = {value2} missing from this clone’s history",
    "core.validate.check_legacy_until.3": (
        "{where} — pre-commit cannot determine which gates are historical. Provide the full history (`git fetch "
        "--unshallow`) or correct the value"
    ),
    "core.validate.check_legacy_until.4": "{where} — CI treats this as an error. The job requires full history (GIT_DEPTH: 0)",
    "core.validate.check_legacy_until.5": (
        "CHECK SKIPPED: {where} — skipping acceptance checks for done specifications (shallow clone or copy without "
        "history)"
    ),
    "core.validate.check_metrics_since.1": "{problem} — could not read the metrics boundary. `sdd metrics` keeps the full range",
    "core.validate.check_approvals.1": (
        "could not check gate records in mr mode ({exc}) — pre-commit fails closed like commit-range. Fix Git and "
        "retry the commit"
    ),
    "core.validate.check_approvals.2": (
        "could not check gate records in mr mode ({exc}) — CI treats this as an error. The job requires Git (extends: "
        ".with-git in .gitlab-ci.yml)"
    ),
    "core.validate.check_approvals.3": "CHECK SKIPPED: could not check gate records in mr mode ({exc})",
    "core.validate.check_approvals.4": "{kind}: could not check gate records — {exc}",
    "core.validate.check_approvals.5": "{key}: could not read status at HEAD — {exc}",
    "core.validate.check_approvals.6": (
        "{key}: status approved/done but no commit set it in history — in mr mode the reviewer sets status in a "
        "separate MR commit (sdd gates check). The owner restores in-review"
    ),
    "core.validate.check_approvals.7": (
        "{key}: changed after gate commit {value2} ({by}, {at}) — owner `{doc_owner}` restores `status: in-review` "
        "and asks the reviewer to set the status again in an MR commit. The reviewer leaves the document unchanged"
    ),
    "core.validate.check_approvals.8": (
        "approvals mode: approvals/ directory missing for {len} approved/done documents (first: {rel}). Use sdd "
        'approve … or [gates] mode = "mr"'
    ),
    "core.validate.check_core_coverage.1": "core items uncovered by specifications: {value1}",
    "core.validate.check_done_specs.1": "specs/{name}: status done with open tasks in tasks.md: {value2}",
    "core.validate.check_done_specs.2": "{id} (line {line})",
    "core.validate.check_done_specs.3": "specs/{name}: status done but task rows with placeholders failed to parse and count as open: {value2}",
    "core.validate.check_done_specs.4": "specs/{name}: status done but journal.md missing",
    "core.validate.evidence_freshness.1": "{spec_id}: journal.md lacks a run record for '{suite}' — after running it, use {hint}",
    "core.validate.evidence_freshness.2": (
        "{spec_id}: run record for '{suite}' ({result} on {date}) lacks a commit @sha — no revision to compare. Run "
        "the suite and record it with {hint} (the command adds @sha)"
    ),
    "core.validate.evidence_freshness.3": (
        "{spec_id}: run @{sha} missing from the history of {value3} — unmerged branch or different tree. The evidence "
        "cites a commit outside this history"
    ),
    "core.validate.evidence_freshness.4": (
        "{spec_id}: no code commit with trailer `spec: {spec_id}` to compare with the run. Remove the evidence "
        "condition from DONE if the specification changes no code"
    ),
    "core.validate.evidence_freshness.5": (
        "{spec_id}: run @{sha} predates the code — missing latest code commit {value3} ({date}). Run again: {hint}"
    ),
    "core.validate.evidence_freshness.6": " and {value1} more",
    "core.validate.evidence_freshness.7": (
        "{spec_id}: run @{sha} predates the code — missing {len} code commits for this specification: {shown}{tail}. "
        "Run again: {hint}"
    ),
    "core.validate.evidence_freshness.8": "{spec_id}: could not compare run @{sha} with the code — {error}",
    "core.validate.evidence_freshness.9": (
        "{spec_id}: run @{sha} used code that differs from its recorded revision — record fingerprint {value3}, code "
        "at @{sha} {fp}. Run again: {hint}"
    ),
    "core.validate.evidence_freshness.10": "{spec_id}: could not check run freshness — {exc}",
    "core.validate.evidence_freshness.11": "{spec_id}: could not check run freshness — unable to read run history: {exc}",
    "core.validate.evidence_freshness.12": "{spec_id}: could not check run freshness — {exc}",
    "core.validate.evidence_freshness.13": (
        "{spec_id}: could not check run freshness — unable to read both sides of the merge: {exc}. Resolve conflicts "
        "(`git add`) or abort the merge (`git merge --abort`) and retry"
    ),
    "core.validate.check_condition.1": "evidence condition missing suite",
    "core.validate.check_condition.2": "unknown suite '{arg}' in evidence condition: suite ∈ {value3} (defined by common.RUN_SUITES)",
    "core.validate.check_condition.3": ". Freshness unchecked: {kind}",
    "core.validate.check_condition.4": "passed condition expects <test-file-path>:<test-name> (one colon), got: {arg!r}",
    "core.validate.check_condition.5": "{rel} is empty — regenerate the report with sdd test unit --report {name}",
    "core.validate.check_condition.6": (
        "{rel} missing — generate a run report with sdd test unit --report {name} (covers tests named in this "
        "specification’s conditions). When reading a revision, a Git failure can give the same result"
    ),
    "core.validate.check_condition.7": "tests field must be an object",
    "core.validate.check_condition.8": "could not read {rel} ({value2}: {exc}) — corrupt run report",
    "core.validate.check_condition.9": "{rel}: report lacks a sha field linking it to a run",
    "core.validate.check_condition.10": (
        "{rel}: journal lacks a `unit` run with @sha for comparison with the report sha. Use sdd task evidence {name} "
        '"unit N/N"'
    ),
    "core.validate.check_condition.11": (
        "{rel}: report and run record disagree — report sha {got!r}, unit run @sha {want!r} (comparison requires at "
        "least {value4} hexadecimal digits on each side)"
    ),
    "core.validate.check_condition.12": "{rel}: report lacks test {name} (key {key}) — the condition names a test that did not run",
    "core.validate.check_condition.13": "{rel}: expected passed for test {name}, got {value3}",
    "core.validate.check_condition.14": "{name}: passed (report @{got})",
    "core.validate.check_condition.15": "path missing: {rel}",
    "core.validate.check_condition.16": "file exists: {rel}",
    "core.validate.check_condition.17": "{ctype} condition missing a regular expression",
    "core.validate.check_condition.18": (
        "condition matches remark text instead of a measurement: all matches for /{pattern}/ in {rel} ({len}) are in "
        "remark rows. The journal condition must match a measurement row (evidence, note, mutation) outside the text "
        "or reason of a remark"
    ),
    "core.validate.check_condition.19": "match found in {rel}",
    "core.validate.check_condition.20": "no matches for /{pattern}/ in {rel}",
    "core.validate.check_condition.21": "no matches in {rel}",
    "core.validate.check_condition.22": "forbidden match for /{pattern}/ found in {rel}",
    "core.validate.check_condition.23": "unknown condition type '{ctype}' (allowed: {value2})",
    "core.validate._dod_problems.1": "DONE section present but no items parsed — use `- [ ] …` for criteria",
    "core.validate._orphan_messages.1": (
        "{rel}: line {line} — DoD condition on a CONTINUATION line ({text}). Only the first line is parsed, so the "
        "condition is ignored and the item counts as `manual`. Move the condition to the first line"
    ),
    "core.validate.legacy_boundary_reason.1": "acceptance unchecked: {LEGACY_UNTIL_KEY} = {value} missing from this clone’s history",
    "core.validate.legacy_boundary_reason.2": "accepted before the project switched to mr mode ({LEGACY_UNTIL_KEY} = {value})",
    "core.validate.shown_names.1": " and {value1} more",
    "core.validate._done_text_base.1": "expected a full commit SHA, start or off",
    "core.validate._done_text_base.2": "{since} must be the SHA of an ancestor commit of HEAD",
    "core.validate._done_text_base.3": "could not read {rel} in snapshot",
    "core.validate._done_text_drift.1": (
        "[gates] done_text_since: drift check incomplete ({exc}). Check the SHA, history availability and "
        "reachability of the base from HEAD."
    ),
    "core.validate._done_text_drift.2": "{link} — condition replaced in {value2}",
    "core.validate._done_text_drift.3": "{link} — drift since acceptance: {type}:{arg} — {detail}",
    "core.validate.check_dod.1": "{name} (section present, no items parsed)",
    "core.validate.check_dod.2": (
        "{legacy_boundary_reason}. The gate4 record protects the document from changes. Repeat acceptance to clear "
        "this warning"
    ),
    "core.validate.check_dod.3": (
        "retroactive checks are forbidden. The gate4 record protects the document from changes. Repeat acceptance to "
        "clear this warning"
    ),
    "core.validate.check_dod.4": "done specifications with unchecked DONE items: {len} ({shown_names}) — {value3}",
    "core.validate.check_skills.1": "profile {cls}: missing skill '{name}': {rel}",
    "core.validate.check_skills.2": "{rel}: name field '{value2}' differs from file name '{name}'",
    "core.validate.check_skills.3": "profile {cls}: skill '{name}' declares {value3} — class {cls} missing from applies_to",
    "core.validate.check_skills.4": "profile {cls}: references deprecated skill '{name}' ({rel})",
    "core.validate.check_skills.5": "skills unreferenced by profiles: {len} ({value2}) — the recipe directory has no links from task classes",
    "core.validate.check_done_evidence.1": "{legacy_boundary_reason}. Run records cannot be added retroactively",
    "core.validate.check_done_evidence.2": "run records cannot be added retroactively (sdd task evidence preserves history)",
    "core.validate.check_done_evidence.3": (
        "done specifications missing a journal.md run record for a suite named in DONE: {len} ({shown_names}) — "
        "{value3}"
    ),
    "core.validate.run.1": "[ERROR] SDD root missing (cwd={value1}). Set SDD_ROOT",
    "core.validate.run.2": "Git did not respond within {timeout:g} s. Check aborted.",
    "core.validate.run.3": ("\nViolations: {len}. Warnings: {len_2}."),
    "core.validate.run.4": "OK. Checks passed. Warnings: {len}.",
    "core.validate.register.1": "workflow checks. --fix regenerates indexes",
    # core.hooks
    "core.hooks.git.1": "git missing from PATH (the python:*-slim CI image lacks Git — see .with-git in .gitlab-ci.yml)",
    "core.hooks.git.2": "git {value1}… exited with code {returncode}: {value3}",
    "core.hooks.ensure_range.1": "base '{base}' missing from repository (shallow clone? GIT_DEPTH? incorrect ref?)",
    "core.hooks.ensure_range.2": "base '{base}' must be an ancestor of '{head}' — invalid range (force push? reversed range?)",
    "core.hooks.range_base.1": "base '{base}' missing from repository (shallow clone? GIT_DEPTH? incorrect ref?)",
    "core.hooks.range_base.2": "reversed range: '{head}' is an ancestor of base '{base}'. Nothing to check (base and head swapped?)",
    "core.hooks.range_base.3": (
        "'{base}' and '{head}' have no common ancestor — cannot reconstruct range (unrelated histories? shallow clone?)"
    ),
    "core.hooks.index_in_branch_commit_warnings.1": (
        "INDEX.md in branch commit: {f} — the server merges without merge=ours, creating a conflict once another MR "
        "merges. Run git restore --staged {f} && git checkout -- {f}"
    ),
    "core.hooks.git_failure.1": " within {timeout:g} s",
    "core.hooks.git_failure.2": "{command} did not respond{limit}",
    "core.hooks.staged_answer.1": "could not read staged changes: {git_failure}",
    "core.hooks.staged_answer.2": "expected staged changes as status/path pairs, got an odd number of fields: {len}",
    "core.hooks.staged_answer.3": "expected staged changes as status/path pairs, got {value1!r}, {value2!r}",
    "core.hooks.top_answer.1": "git rev-parse --show-toplevel returned an empty response",
    "core.hooks.top_answer.2": "could not determine the Git root for this commit: {cause}. Cannot map committed paths to the SDD root",
    "core.hooks.refusal_line.1": "pre-commit: {problem} — commit rejected ({rule})",
    "core.hooks.pre_commit.1": "SDD root {value1} outside the commit repository {value2}: the commit lacks the files checked by the hook",
    "core.hooks.pre_commit.2": "could not read the index as a commit tree: {error}",
    "core.hooks.pre_commit.3": "could not read the index as a commit tree: {failure}",
    "core.hooks._judge_commit.1": "pre-commit: skipped validate — sdd integrate already ran validate --fix on this tree",
    "core.hooks._judge_commit.2": "pre-commit: marker ignored: {outside} outside the integrator’s file list",
    "core.hooks._judge_commit.3": "could not determine whether a merge is in progress: {git_failure}",
    "core.hooks._judge_commit.4": ("\nSDD validate failed — commit rejected (sdd validate --fix for indexes)."),
    "core.hooks._judge_commit.5": "Graph parsing failed (sdd graph ingest --dry-run) — commit rejected.",
    "core.hooks.template_drift_blocks.1": "pre-commit: could not check the template ({value1}: {exc}) — commit rejected",
    "core.hooks.template_drift_blocks.2": (
        "pre-commit: template behind workflow files in the index ({value1}) — run sdd template sync && git add "
        "sddcp/template, then retry the commit"
    ),
    "core.hooks.exempt_reason.1": "subject {value1}",
    "core.hooks.exempt_reason.2": "fixup/squash before rebase",
    "core.hooks.merge_revision.1": "sdd: both sides of the merge",
    "core.hooks.stale_base_hint.1": (
        "commit-range: base {value1} predates merge-base with {name} ({value3}) — stale base. Run git fetch and retry "
        "with the new base"
    ),
    "core.hooks.config_at.1": "project sdd.toml ({CONFIG_FILE}) outside repository {top} — cannot read [hooks] rules from the base",
    "core.hooks.check_message.1": "a code commit must reference a specification via a `spec: <type>-<slug>` trailer (opt out: `spec: none`)",
    "core.hooks.check_message.2": "specification specs/{ref} does not exist (create it with sdd new ...)",
    "core.hooks.check_message.3": "a code commit requires a `Lease: <uuid>` trailer ([hooks] require_lease = true)",
    "core.hooks.lease_liveness_problem.1": (
        "[warn] could NOT verify lease {value1}: no free coordination connection ({retries} retries in {waited_s:g} "
        "s) — committing without verifying the lease. Mutual exclusion is currently unconfirmed"
    ),
    "core.hooks.lease_liveness_problem.2": (
        "[warn] could NOT verify lease {value1}: coordination unavailable ({unavailable}) — proceeding with commit"
    ),
    "core.hooks.lease_liveness_problem.3": (
        "lease {lease_id} inactive: coordination has no active record for this ID (released, expired or never "
        "issued). The trailer is well formed but the work has no lease — reclaim the target (`sdd coord claim "
        "<target>`) and use its ID, or mark the step as outside a task with the `spec: none` trailer"
    ),
    "core.hooks.lease_liveness_problem.4": (
        "lease {lease_id} belongs to '{lease_holder}', while the commit comes from checkout '{holder}' — use your own "
        "lease. Claim your own target or ask the holder to release this one (`sdd coord release`). "
        "Check the checkout (`git rev-parse --show-toplevel`) and the current holder "
        "(`sdd coord status`, holder field)"
    ),
    "core.hooks.lease_liveness_problem.5": (
        "lease {lease_id} covers `{target}` for specification {lease_spec} but the commit references {ref}. An active "
        "lease alone is insufficient. Claim a target for this specification (`sdd coord ready` → `sdd coord claim "
        "<target>`) or correct the `spec:` trailer"
    ),
    "core.hooks.lease_kind_remark.1": (
        "lease `{target}` is a SLUG lease issued by `sdd new` for specification documents. Work on a task requires a "
        "`task:<specification>#T-NN` lease"
    ),
    "core.hooks.lease_kind_remark.2": (
        "lease `{target}` is a TASK lease. Tasks are available only for approved specifications, so this target was "
        "claimed before approval or the status changed afterwards"
    ),
    "core.hooks.lease_kind_remark.3": "lease `{target}` covers the entire quick specification. Its document still requires gate2",
    "core.hooks.code_before_gate_problem.1": (
        "code for specification {spec_ref}: status `dropped` — the abandoned specification will never pass a gate"
    ),
    "core.hooks.code_before_gate_problem.2": (
        "next step: reference the replacement specification or mark the step as outside a task with the `spec: none` "
        "trailer"
    ),
    "core.hooks.code_before_gate_problem.3": (
        "code for specification {spec_ref}: the document previously passed a gate and is now `{status}` — valid "
        "reopening (approved document changed or code added after gate4)"
    ),
    "core.hooks.code_before_gate_problem.4": (
        "next step: the reviewer must restore `status: approved` on this branch after the code changes. This order "
        "follows the workflow, so the commit is allowed"
    ),
    "core.hooks.code_before_gate_problem.5": "code for specification {spec_ref}: status `{status}`, gate2 never granted",
    "core.hooks.code_before_gate_problem.6": "gate before code: a reviewer approves the requirements. The scope may change until then",
    "core.hooks.code_before_gate_problem.7": (
        "next step: the reviewer must approve the requirements for {spec_ref} on this branch (`status: approved`), or "
        "mark the step as outside a task with the `spec: none` trailer"
    ),
    "core.hooks.code_before_gate_problem.8": (
        "next step: request gate2 for the requirements. For work outside a task (failing test before a fix, tooling "
        "change), add the `spec: none` trailer. This warning allows the commit to proceed"
    ),
    "core.hooks.gate_commit_problem.1": (
        "gate commit includes a path outside the set of gated documents: {f} — unstage it (`git restore --staged "
        "{f}`) and commit the gate separately. A gate changes only the `status:` line"
    ),
    "core.hooks.gate_commit_problem.2": (
        "subject indicates a gate but the status of {f} is unchanged (currently `{value2}`). Editing a `status:` line "
        "in the document BODY leaves the status unchanged"
    ),
    "core.hooks.gate_commit_problem.3": (
        "gate commit changes more than the `status:` line in {f} ({value2} → {new}) — only the owner edits document "
        "content, in a separate commit. The reviewer sets status"
    ),
    "core.hooks.commit_range.1": "[warn] commit-range: range {value1}..HEAD is empty — nothing to check",
    "core.hooks.commit_range.2": "{value1}: merge commit with its own files ({value2}{value3}): {problem}",
    "core.hooks.commit_range.3": "{value1}: {p}: ADRs are immutable ({value3}) — clarification: sdd adr amend. New decision: supersede",
    "core.hooks.commit_range.4": "commit-range {value1}..HEAD: commits {len}, violations {len_2}",
    "core.hooks.registry_owner_warnings.1": "resource row {rid} edited by {value3} instead of owner {owner}",
    "core.hooks.registry_owner_warnings.2": (
        "resource row {rid} created by {value3} instead of owner {owner} — allowed. The named owner confirms consent "
        "at the registry gate"
    ),
    "core.hooks.adr_violations_in_commit.1": "ADR deleted — keep the file and mark the decision Superseded",
    "core.hooks.release_slug_leases.1": "slug lease released: slug:{sid}",
    "core.hooks.hook_refusal.1": (
        "SDD root missing: searched for SDD/AGENTS.md upwards from {value1} (or via SDD_ROOT) — check skipped. Create "
        "a project with sdd init or set SDD_ROOT"
    ),
    "core.hooks.run.1": "hook commit-msg: commit message path missing",
    "core.hooks.run.2": "version unknown",
    "core.hooks.register.1": "Git hooks: pre-commit | commit-msg <file> | post-commit | commit-range <base> (CI)",
    "core.hooks.register.2": "commit-msg: message file. commit-range: base commit/branch",
    # core.gates
    "core.gates.spec_id_of.1": (
        "event target missing: {path} is outside the gated documents (GATE_DOC_RE, also used by "
        "validate.gated_doc_candidates())"
    ),
    "core.gates.owner_of.1": (
        "[warn] {path}: owner: missing from this document — using owner from the main specification document {source} "
        "({normalize_person}) as expected"
    ),
    "core.gates.owner_of.2": " (from main document {fresh_source})",
    "core.gates.owner_of.3": (
        "[warn] {path}: document absent from range base — new specification, reading owner at gate revision{where}: "
        "{normalize_person}"
    ),
    "core.gates.owner_of.4": (
        "[warn] {path}: NO OWNER DECLARED — checking gate against first commit author {scope} ({value3}) as a "
        "fallback because no declared owner was found"
    ),
    "core.gates.bypasses.1": "{tag}: unknown bypass Gate-Bypass: {why} (allowed: {value3})",
    "core.gates.acceptance_problems.1": "[warn] bypass: {why}, commit {value2}, author {author_name}",
    "core.gates.check_change.1": "{tag}: a gate commit may change only the status: line (extra: {value2})",
    "core.gates.check_change.2": "{tag}: gate commit contains agent trailers Lease:/Session: — the reviewer sets the status",
    "core.gates.check_change.3": "{tag}: commit author ({author_name} <{author_email}>) matches owner '{owner}'",
    "core.gates.check_change.4": "{tag}: invalid transition — {new} requires {want} (previous status {old})",
    "core.gates.order_problems.1": "{tag}: could not read class profile at base revision ({exc}) — gate order unchecked",
    "core.gates.violations.1": (
        "{path} {value2}→{new}: document changed in range with final status {new} but no valid gate commit (merge "
        "commit, squash, conflict resolution or edit after gate) — the reviewer must make a separate status-only "
        "commit"
    ),
    "core.gates.violations.2": "commit {value1} ({value2})",
    "core.gates.violations.3": "change outside non-merge history (merge/squash)",
    "core.gates.violations.4": (
        "{path} {value2}→{new}: document edited AFTER gate commit {value4} — {who}. The approved version differs from "
        "the current branch"
    ),
    "core.gates.gate4_reset_problems.1": "code commit {value1}",
    "core.gates.gate4_reset_problems.2": "merge commit {value1} with its own files",
    "core.gates.gate4_reset_problems.3": (
        "{value1} {path} {value3}→done: gate invalidated by subsequent {what} ({value5}{value6}). The owner restores "
        "`status: in-review` and the reviewer sets `approved` and `done` again in commits after the code"
    ),
    "core.gates.check.1": (
        "[info] gates check: base '{value1}' is no longer an ancestor of '{head}' (default branch advanced, no sign "
        "of a force push) — calculating range from common ancestor {value3}"
    ),
    "core.gates.check.2": "[warn] gates check: range {value1}..{head} is empty — nothing to check (shallow clone? incorrect base?)",
    "core.gates.check.3": (
        "gates check {value1}..{head}: commits {n}, status changes {len}, changed documents {len_2}, gates {len_2_2}, "
        "violations {len_2_2_2}"
    ),
    "core.gates.emit.1": (
        "[info] gates emit: base '{value1}' is no longer an ancestor of '{head}' — calculating events from common "
        "ancestor {value3}"
    ),
    "core.gates.emit.2": "[warn] gates emit: skipped status change ({exc}) — publishing remaining targets",
    "core.gates.emit.3": "gates emit: no status changes",
    "core.gates.emit.4": "gates emit: SDD_COORD_DSN unset — no events published",
    "core.gates.emit.5": "[warn] failed to publish spec_status events ({value1})",
    "core.gates._range_mode.1": "expected a [gates] table",
    "core.gates.run.1": "[ERROR] gates: could not determine the Git root of the working copy",
    "core.gates.run.2": "[ERROR] gates: mr mode requires the project at the Git root",
    "core.gates.run.3": "[ERROR] gates: could not determine the mode from sdd.toml ({value1})",
    "core.gates.run.4": "sdd approve records gates (SDD/approvals/) and publishes spec_status events. Git check skipped",
    "core.gates.run.5": "gates: range base required (--base <ref> | CI_MERGE_REQUEST_DIFF_BASE_SHA | CI_COMMIT_BEFORE_SHA)",
    "core.gates.register.1": "gates in mr mode from Git history: check (MR) | emit (main → spec_status)",
    "core.gates.register.2": "range base, defaults to CI_MERGE_REQUEST_DIFF_BASE_SHA / CI_COMMIT_BEFORE_SHA",
    "core.gates.register.3": "use CI_MERGE_REQUEST_SOURCE_BRANCH_SHA in merged results pipelines",
    # core.approve
    "core.approve.resolve_targets.1": "specification specs/{target} missing",
    "core.approve.resolve_targets.2": "specify a gate for the specification: gate2, gate3 or gate4",
    "core.approve.passed.1": "cannot grant {gate}: missing {earlier} gate document ({key}) — no document to compare with the record",
    "core.approve.passed.2": "cannot grant {gate}: latest {earlier} record in approvals/{name} lacks the hash of {key} — `{value5}`",
    "core.approve.passed.3": "cannot grant {gate}: {value2}",
    "core.approve.resolve_targets.3": "{rel}/plan.md does not exist",
    "core.approve.profile_gates.1": "{spec_id} has no task class (unrecognized specification type) — cannot determine gate order",
    "core.approve.profile_gates.2": "class profile {cls} missing ({shown}) — cannot determine gate order",
    "core.approve.profile_gates.3": "{shown}: profile lacks a gates list — gate order undefined",
    "core.approve.gate_order_problem.1": "{shown}: {gate} absent from the class gates list ({value3}) — cannot grant gate",
    "core.approve.gate_order_problem.2": "could not read {earlier} gate document for {spec_id} — gate order unchecked",
    "core.approve.gate_order_problem.3": (
        "{spec_id} lacks a record for {earlier} — the specification has yet to pass {earlier} review, which precedes "
        "{gate} in the class gates list ({shown})"
    ),
    "core.approve.gate_order_problem.4": "could not read plan.md status for {spec_id} — gate order unchecked",
    "core.approve.gate_order_problem.5": (
        "plan.md for {spec_id} lacks approval ({value2}) — gate4 in a class with gate3 requires a plan with status "
        "approved/done"
    ),
    "core.approve._acceptance_clash.1": "specification owner '{owner}'",
    "core.approve._acceptance_clash.2": "gate reviewer ('{by}')",
    "core.approve._acceptance_clash.3": "gate commit author ({author_name})",
    "core.approve.run_verdict.1": '{name}: mutations row lacks K/N counts — record `sdd task evidence {name_2} "mutations K/N (…)"`',
    "core.approve.run_verdict.2": "{name}: mutations {killed}/{total} — inconsistent counts",
    "core.approve.run_verdict.3": "{name}: run {suite} {killed}/{total} — inconsistent counts",
    "core.approve.run_verdict.4": (
        "{name}: killed {killed} of {total} mutations. Name the survivors and explain their acceptance with "
        "`accepted-by <who>: <why>` in the evidence row, or kill them"
    ),
    "core.approve.run_verdict.5": (
        "{name}: run {suite} {killed}/{total} — some tests failed. Specify what was accepted and why with "
        "`accepted-by <who>: <why>` in the evidence row, or fix the failures"
    ),
    "core.approve.run_verdict.6": (
        "{name}: cannot accept your own surviving mutation — accepted-by '{who}' matches {clash}. Acceptance requires "
        "a third party independent of the author and gate reviewer"
    ),
    "core.approve.run_verdict.7": (
        "{name}: cannot accept your own failed run — accepted-by '{who}' matches {clash}. Acceptance requires a third "
        "party independent of the author and gate reviewer"
    ),
    "core.approve.mutation_acceptance_note.1": ", accepted by {who} — {why}",
    "core.approve.review_verdict.1": (
        "{name}: review missing an author — independence requires a named reviewer. Use `sdd task evidence {name_2} "
        '"review ok (<checklist>, report <path>)" --who <reviewer>`'
    ),
    "core.approve.review_verdict.2": (
        "{name}: review lacks independence — '{who}' matches {clash}. A third party independent of the author and "
        "gate reviewer must follow SDD/skills/independent-review.md"
    ),
    "core.approve.bypass_advice.1": "`Gate-Bypass: {kind}` trailer in gate commit",
    "core.approve.bypass_advice.2": "--{kind} with a note in approvals",
    "core.approve.evidence_problem.1": "{mut} — GATE 4 (bypass: {bypass_advice})",
    "core.approve.evidence_problem.2": "{rev} — GATE 4 (bypass: {bypass_advice})",
    "core.approve.evidence_problem.3": "{bad} — GATE 4 (bypass: {bypass_advice})",
    "core.approve.evidence_problem.4": "{msg} — GATE 4 requires a fresh run (or {bypass_advice})",
    "core.approve._shown.1": " and {value1} more",
    "core.approve.dod_problem.1": "unchecked — {len} ({value2})",
    "core.approve.dod_problem.2": "condition failed — {len} ({value2})",
    "core.approve.dod_problem.3": "unknown condition type — {len} ({value2})",
    "core.approve.dod_problem.4": (
        "{spec_id}: DoD failed — {value2}. GATE 4 evaluates the specification against its own criteria. Check off "
        "completed items in the main document and satisfy their conditions (`sdd dod {spec_id}`), or use "
        "{bypass_advice}"
    ),
    "core.approve.failure.1": (
        "{spec_id}: DoD failed in the Git index ({value2}) — {reason}. Check the project index and stage the required "
        "changes with git add or use {bypass_advice}"
    ),
    "core.approve.index_dod_problem.1": "run the check from repository {REPO}",
    "core.approve.index_dod_problem.2": "path outside the commit tree: {path}",
    "core.approve.open_remarks_note.1": "specification remarks unchecked: coordination unavailable ({value1})",
    "core.approve.open_remarks_note.2": ". gc removed some events — decisions without text: {value1}",
    "core.approve.open_remarks_note.3": "no open remarks{horizon}",
    "core.approve.open_remarks_note.4": " and {value1} more",
    "core.approve.open_remarks_note.5": (
        "open remarks: {len} — {listed}{more}{horizon}. Acceptance can proceed. Resolve them with sdd remark resolve "
        "<id> --accepted|--rejected --why '…'"
    ),
    "core.approve.line_problem.1": "--{flag}: one line of up to {limit} characters without control characters",
    "core.approve.line_problem.2": " or “|”",
    "core.approve.run.1": (
        "[ERROR] sdd.toml [gates].mode = mr: a gate is a merged MR approved by CODEOWNERS. The reviewer sets "
        "approved/done in the MR, with no records in approvals/. For local records switch to mode = approvals."
    ),
    "core.approve.run.2": (
        "[ERROR] self-approval: --by '{by}' matches document owner '{owner}'. Another person or agent grants the "
        "gate. For solo work, pass --self explicitly (marked self-approved and excluded from independent review)"
    ),
    "core.approve.run.3": "[ERROR] {rel} does not exist",
    "core.approve.run.4": "[ERROR] {rel}: writing status requires a closed front matter block (---)",
    "core.approve.run.5": (
        " — the status of {name} follows {name_2}, so {gate} would mark both approved. Fill in {name_2_2} before {gate}"
    ),
    "core.approve.run.6": "[ERROR] {rel}: unfilled placeholders: {value2}{why}",
    "core.approve.run.7": "[warn] journal sync failed ({exc}) — sdd task journal {target}",
    "core.approve.run.8": "[ERROR] could not update status in {rel}",
    "core.approve.run.9": "[warn] could not record the bypass in the journal ({exc})",
    "core.approve.run.10": "OK. Recorded {gate} ({by}{value3}, {stamp}):",
    "core.approve.resync_graph.3": "skipped graph rebuild: {reason}",
    "core.approve.resync_graph.4": "[warn] skipped auto-ingest: graph unconfigured ({reason}) — {value2}",
    "core.approve.resync_graph.5": "Rebuilt knowledge graph '{value1}' ({value2}:{value3}).",
    "core.approve.resync_graph.6": (
        "[warn] auto-ingest failed (code {rc}). See the reason above. Only the default branch can rebuild the shared "
        "graph. Retry from that branch or build your own with sdd graph ingest --graph <name>"
    ),
    "core.approve.resync_graph.7": "[warn] auto-ingest failed ({value1}) — rebuild with sdd graph ingest",
    "core.approve.emit_status.1": "spec_status event",
    "core.approve.emit_status.2": "completed spec:{spec_id}: {value2}",
    "core.approve.emit_status.3": "[warn] failed to publish spec_status event ({value1})",
    "core.approve.register.1": "record a gate (run by a person)",
    "core.approve.register.2": "gate2 | gate3 | gate4 (for a specification)",
    "core.approve.register.3": "approver, distinct from the document owner unless using --self",
    "core.approve.register.4": "solo mode: explicit self-approval marked in approvals",
    "core.approve.register.5": (
        "source of approval — note: <text> below the record header (one line, up to 300 characters. For leading "
        "hyphens, use --note=--- …)"
    ),
    "core.approve.register.6": "gate4 without a run record: marked no-evidence in approvals and recorded in journal.md",
    "core.approve.register.7": "gate4 with unchecked DONE items: marked no-dod in approvals and recorded in journal.md",
    # core.prereq
    "core.prereq.git_feature_problem.1": (
        "`{GIT_FEATURE}` (commit-msg and commit-range hooks) requires Git ≥ {value1}. Found {found}. Upgrade Git"
    ),
    "core.prereq.problem.1": (
        "Python ≥ {value1} required by the package (requires-python). Found {value2}. Run sdd with Python {value3} or "
        "later"
    ),
    "core.prereq.hooks_path_problem.1": "git rev-parse did not respond ({exc}) — cannot tell whether SDD hooks are enabled: {HOOKS_PATH_FIX}",
    "core.prereq.hooks_path_problem.2": "git rev-parse failed ({value1}) — cannot tell whether SDD hooks are enabled",
    "core.prereq.hooks_path_problem.3": "core.hooksPath unset — Git skips the SDD hooks in {shown}/: {fix}",
    "core.prereq.hooks_path_problem.4": "could not read core.hooksPath ({value1}): {fix}",
    "core.prereq.hooks_path_problem.5": "core.hooksPath = “{value}” but directory {value2} is missing — Git silently skips all hooks: {fix}",
    "core.prereq.hooks_path_problem.6": "core.hooksPath = “{value}” instead of {shown} — SDD hooks disabled: {fix}",
    # core.gates
    "core.gates.check_change.contents": "document content",
    # core.approve
    "core.approve.gate_order_problem.empty": "empty",
    "core.approve.gate_order_problem.missing": "file missing",
    "core.approve.emit_status.cleared": "cleared",
    "core.approve.emit_status.kept": "retained",
    # coord.cli
    "coord.cli.long_run_s.1": 'long_run_s "{raw}" is not a number of seconds. Using a threshold of {LONG_RUN_S_DEFAULT} s',
    "coord.cli.claim_hints.1": (
        "For long runs (full unit + e2e ≈ {value1} min), run sdd coord keepalive {value2} in the background. "
        "Otherwise the lease expires at {value3}"
    ),
    "coord.cli.claim_hints.2": "TTL of {ttl} s is shorter than a full run ({threshold} s). Start keepalive before unit and e2e",
    "coord.cli.lost_hint.1": (
        "Lease {lease_id} expired. If you finished and committed the work under this Lease: trailer, claim <target> "
        "again (sdd coord claim <target>) and immediately run sdd coord release <new lease> --outcome done --note "
        '"work completed under lost lease {lease_id} …, commits …". If the work is unfinished, claim again and put '
        "the new Lease: trailer in your next commit. Find <target> in the spec: trailer of commits for this lease "
        "with git log --all --grep 'Lease: {lease_id}' --format=%B"
    ),
    "coord.cli.init_schema_waiting.1": "Migrate the database manually as described and run sdd coord init again",
    "coord.cli.init_schema_waiting.2": "Coordination unavailable: {redact_dsn}",
    "coord.cli.init_schema_waiting.3": "Coordination unavailable: {redact_dsn}",
    "coord.cli.init_schema_waiting.4": " — timed out after {wait_s:g} s, attempts: {attempts}",
    "coord.cli._unavailable.1": "All coordination slots are in use: {redact_dsn}",
    "coord.cli._unavailable.2": "Coordination unavailable: {redact_dsn}",
    "coord.cli.run.1": "abandon-completed requires --by <person's name>",
    "coord.cli.run.2": "purge: specify --prefix a,b",
    "coord.cli.run.3": "purge: a prefix without the '-' separator ({value1}) would match other projects too. Confirm with --yes",
    "coord.cli._announce.1": "[contour] coordination: {contour}",
    "coord.cli._seconds.1": '{source}="{raw}": expected a finite number of seconds greater than 0',
    "coord.cli.heartbeat_max_s.1": "--max-s {value1}: exceeds {HEARTBEAT_CEIL_S} s (one week). Check for a typo",
    "coord.cli.heartbeat_max_s.2": (
        "heartbeat: {source}={raw} exceeds {HEARTBEAT_MAX_S} s. Capped at {HEARTBEAT_MAX_S} s (only --max-s can raise "
        "this limit)"
    ),
    "coord.cli.select_heartbeat_leases.1": "--lease {value1}: heartbeat cannot renew another holder's lease or a resource:/slug: lease",
    "coord.cli.select_heartbeat_leases.2": "no active lease found",
    "coord.cli.start.1": "{target}={value2} s",
    "coord.cli.start.2": "heartbeat: {len} leases ({names}), renewing every {value3} s until {until} at the latest",
    "coord.cli._loop.1": "time limit reached",
    "coord.cli._loop.2": "heartbeat: reached the {value1} s limit. Lease renewal has stopped",
    "coord.cli._loop.3": "no leases left",
    "coord.cli._renew_failed.1": "heartbeat: renew failed ({redact_dsn}). Retrying until the time limit",
    "coord.cli._renew_all.1": "heartbeat: lease {lease_id} ({target}) — {reason}. Renewal has stopped",
    "coord.cli.stop.1": "command finished",
    "coord.cli.stop.2": (
        "heartbeat: renew did not finish in {value1} s. Cancellation requested. The thread will close the connection "
        "on exit. Exiting without waiting for cancellation"
    ),
    "coord.cli.stop.3": "heartbeat: renewals: {renewed}, stopped: {reason}",
    "coord.cli.prepare_heartbeat.1": (
        "[info] heartbeat: already running in the parent command ({HEARTBEAT_ACTIVE_ENV}). Skipping the second "
        "heartbeat"
    ),
    "coord.cli.prepare_heartbeat.2": "heartbeat: coordination is not configured. Running the command without renewal",
    "coord.cli.prepare_heartbeat.3": "--interval {value1}: less than {value2} s would make renew spin in a tight loop",
    "coord.cli.prepare_heartbeat.4": "heartbeat: coordination unavailable ({redact_dsn}). Running the command without renewal",
    "coord.cli.prepare_heartbeat.5": "[info] heartbeat: {holder} has no active task:/spec: leases. Running the command without renewal",
    "coord.cli.prepare_heartbeat.6": (
        "heartbeat: nothing to renew for {holder}, but other holders have {len} active task:/spec: leases ({who}). If "
        "you started this work in another checkout, the identities differ. Set SDD_AGENT or check the agent name file"
    ),
    "coord.cli.prepare_heartbeat.7": "TTL of {value1} s is below the renewal minimum of {value2} s",
    "coord.cli.prepare_heartbeat.8": "interval of {value1} s exceeds half the TTL of {value2} s. The lease will expire between renewals",
    "coord.cli.prepare_heartbeat.9": "maximum duration of {value1} s is shorter than the interval of {value2} s. No renewal is possible",
    "coord.cli.prepare_heartbeat.10": "heartbeat: coordination unavailable ({redact_dsn}). Running the command without renewal",
    "coord.cli._start.1": "heartbeat: could not start ({redact_dsn}). Running the command without renewal",
    "coord.cli.run_under_heartbeat.1": "heartbeat: could not start ({redact_dsn}). Continuing the run without renewal",
    "coord.cli.run_command.1": '[ERROR] sdd coord run: supply the command after "--", for example: {RUN_EXAMPLE}',
    "coord.cli.run_command.2": "[ERROR] sdd coord run: could not start the command — {exc}",
    "coord.cli.register.1": (
        "coordination: ready | review | claim | renew | release | keepalive | run | list | changes | allocate | emit | status "
        "| init | gc | purge | abandon-completed"
    ),
    "coord.cli.register.2": "apply the database schema (the only command that runs DDL, required after a package upgrade)",
    "coord.cli.register.3": "SECONDS",
    "coord.cli.register.4": (
        "retry until the database responds or this many seconds elapse (on first setup, docker compose up -d returns "
        "before Postgres accepts connections). Without this flag, try once"
    ),
    "coord.cli.register.5": (
        "run a command with heartbeat to renew the holder's active task:/spec: leases while it runs (up to 4 h): sdd "
        "coord run -- <cmd>"
    ),
    "coord.cli.register.6": "renewal TTL for all leases (each uses its own TTL by default)",
    "coord.cli.register.7": "seconds between renewals (default: min(ttl)/3)",
    "coord.cli.register.8": "renew only this lease (repeatable)",
    "coord.cli.register.9": "hard limit in seconds (default: 14400, SDD_HEARTBEAT_MAX_S and [coord] heartbeat_max_s can only lower it)",
    "coord.cli.register.10": "-- <command and arguments>",
    "coord.cli.register.11": "renew leases every ttl/3 until Ctrl-C or lost (for long tasks)",
    "coord.cli.register.12": "seconds between renewals (default: ttl/3)",
    "coord.cli.register.13": "number of rounds (0 for unlimited)",
    "coord.cli.register.14": "delete project data by name prefix (e2e-, conformance-, ci-local-)",
    "coord.cli.register.15": "prefix without a trailing '-'",
    "coord.cli.register.16": (
        "clean up expired leases, events older than N days, expired keys and queue requests abandoned by a dead "
        "worker. Keep events for targets with a completion record or lease, and for open remarks. Completion records "
        "never expire by age"
    ),
    "coord.cli.register.17": "event retention in days (default: [coord] events_retention_days or 30)",
    "coord.cli.register.18": "all projects",
    "coord.cli.register.19": "return a request that has been idle in tested for longer than this to enqueued for another run (attempts +1)",
    "coord.cli.register.20": (
        "remove a target's completed record on behalf of a person (requires --by). Completion records never expire by "
        "age"
    ),
    "coord.cli.register.21": "name of the person making the decision",
    "coord.cli.register.22": "omit excluded[]",
    "coord.cli.register.23": "comma-separated kind:name entries (default: read from files)",
    "coord.cli.register.24": "release another holder's lease on behalf of a person (requires --by)",
    "coord.cli.register.25": "name of the person authorizing the handoff",
    "coord.cli.register.26": "return a value strictly greater than floor",
    "coord.cli.register.27": "graph tool called: impact | why | trace",
    "coord.cli.register.28": "the tool call influenced the decision (requires --tool)",
    # coord.conformance
    "coord.conformance.c1.1": "C1 50 concurrent claims → exactly one succeeds",
    "coord.conformance.c1.2": "successes: {wins}",
    "coord.conformance.c2.1": (
        "C2 another holder can claim an expired lease. The first gets lost on renew. Claim reaps only its own target "
        "(one expired event), leaving other expired rows for gc"
    ),
    "coord.conformance.c3.1": "C3 crash without release → lease disappears after TTL. Exactly one expired event after gc",
    "coord.conformance.c4.1": (
        "C4 200 concurrent allocate calls → unique IDs and strictly increasing seq. With floor=1000, seq > 1000 and "
        "keeps increasing"
    ),
    "coord.conformance.c5.1": "C5 cursor increases monotonically and paging loses no events",
    "coord.conformance.c5.2": "pages={pages} events={len}",
    "coord.conformance.c6.1": "C6 ready() filters by dependencies. A holds cmp:x → B (cmp:y ← x) excluded, C available",
    "coord.conformance.c7.1": "C7 two service instances sharing one backend → one success",
    "coord.conformance.c8.1": "C8 repeating claim with the same idempotency_key → same lease_id",
    "coord.conformance.c9.1": "C9 unavailable store → explicit client error (advisory mode)",
    "coord.conformance.c9.2": "C9 unavailable store → explicit client error (advisory mode)",
    "coord.conformance.c10.1": "C10 renew keeps the task. Without it another holder takes over and the first receives lost",
    "coord.conformance.c11.1": (
        "C11 completed excludes the target before [x]. Once [x] appears in the file, the normal completion rule applies"
    ),
    "coord.conformance.c12.1": "C12 concurrent writers: cursor order matches commit order. Events after the cursor are never lost",
    "coord.conformance.c13.1": "C13 a lease on resource:cmp:x excludes tasks on dependent resources",
    "coord.conformance.c14.1": "C14 a quick spec is a spec:<id> candidate, excluded while leased",
    "coord.conformance.c15.1": "C15 store reconnects after pg_terminate_backend",
    "coord.conformance.c16.1": "C16 same holder in different processes: either can renew or release",
    "coord.conformance.c17.1": (
        "C17 release --force --by releases another holder's lease as handed_off. Missing by is rejected. Without "
        "force the response is unknown+hint"
    ),
    "coord.conformance.c19.1": "C19 footprint modes: dependents blocks, direct does not, none ignores overlaps",
    "coord.conformance.c20.1": "C20 without a remote: the author's own [x] keeps the record, another holder's [x] clears it",
    "coord.conformance.c21.1": "C21 releasing an expired or reclaimed lease → lost, no completed record",
    "coord.conformance.c22.1": (
        "C22 schema_version: v3 → error suggesting sdd coord init. Init restores v{SCHEMA_VERSION}. "
        "stats.schema_version comes from the database"
    ),
    "coord.conformance.c23.1": (
        "C23 release/emit idempotency: retry → same response, no key → lost, same key for another operation → "
        "client_error"
    ),
    "coord.conformance.c24.1": "skip (FalkorDB unavailable)",
    "coord.conformance.c24.2": "FAIL: RO_QUERY executed CREATE",
    "coord.conformance.c24.3": "FAIL: FALKOR_HOST is set but the graph is unavailable",
    "coord.conformance.c24.4": "server rejected the request: {value1}",
    "coord.conformance.c24.5": "FAIL: unexpected error {value1}",
    "coord.conformance.c24.6": (
        "C24 graph_query: LOAD CSV / CALL {} / INDEX / FOREACH rejected. RO_QUERY rejects CREATE with a read-only error"
    ),
    "coord.conformance.c25.1": "C25 held_by_me is separate from excluded. explain_limit truncates excluded",
    "coord.conformance.c26.1": (
        "C26 schema shape: missing PK → SchemaError in open_store, init restores the PK. Incorrect PK → SchemaError "
        "in init"
    ),
    "coord.conformance.c27.1": "C27 gc --all: reap another project's expired lease (expired), return oldest_cursor in changes",
    "coord.conformance.c28.1": "C28 cross-project release/renew → client_error. Release in the same project succeeds",
    "coord.conformance.c29.1": (
        "C29 done_lease_ids: two release(done) calls → both lease_id values, excluding abandoned. The holder's "
        "abandoned after done clears completed but keeps the done events (abandon ≠ undo). With no events the list is "
        "empty even when has_release=true"
    ),
    "coord.conformance.c30.1": "upgrade the sddcp package",
    "coord.conformance.c30.2": "run `sdd coord init`",
    "coord.conformance.c30.3": (
        "C30 database newer than code: open_store → SchemaError(newer) suggesting a package upgrade without "
        "recommending init. Init → SchemaError without downgrading the version"
    ),
    "coord.conformance.c31.1": (
        "C31 holder chain: only the completed author gets chain_ready (others get deps_open). claimed/blocked_by "
        "filters, unchanged compute_ready, < 500 ms for 200 tasks. release(abandoned) clears only the holder's own "
        "completed record"
    ),
    "coord.conformance.c32.1": (
        "C32 merged: check_emit requires branch:<name>. emit(merged) is idempotent and appears in changes() with its "
        "payload. targets_for_leases includes only released(done) and ignores invalid data"
    ),
    "coord.conformance.c33.1": (
        "C33 emit trust boundary: lifecycle kinds → client_error at the store, forged released(done) ignored by "
        "reconciliation. decision accepted"
    ),
    "coord.conformance.c34.1": (
        "C34 read_state leaves another holder's completed record intact and filters expired leases in the query "
        "without reaping them. completed_by names the owner"
    ),
    "coord.conformance.c35.2": "rejected without why",
    "coord.conformance.c35.3": "unrelated id",
    "coord.conformance.c35.6": (
        "C35 remark: a complete record is required (doc/state/text/to/why/id), allocate gives a unique number, and "
        "another agent sees the event. The open → accepted result survives repeated resolution. The response includes "
        "since_cursor/orphan_resolves and no completeness flag"
    ),
    "coord.conformance.c36.1": (
        "C36 completed: spec_status done clears the spec: target's completed record in the same transaction (source: "
        "ci or another holder). approved and the same holder leave it intact. Reusing the key returns the saved "
        "response without a second event"
    ),
    "coord.conformance.c37.1": (
        "C37 completed: settle_completed clears exactly the named task targets ([x] after merge). Reusing the key "
        "returns the saved response. Unnamed targets remain. An empty list changes nothing"
    ),
    "coord.conformance.stand_dsn.1": "test default",
    "coord.conformance.stand_dsn.2": "from [stand] in sdd.toml",
    "coord.conformance.c38.2": "wrote data",
    "coord.conformance.c38.3": (
        "C38 reads make no changes: 11 reads with an expired lease and key leave rows, keys and events intact. Lease "
        "hidden, active_leases 0. Writes in _read() rejected. First gc emits one expired event, second gc emits none"
    ),
    "coord.conformance.c38.4": (
        "before={before} after={after} (last read: {name}) seen={seen} active={active} _read={refused} "
        "gc={value7}/{value8} after_gc={after_gc}"
    ),
    "coord.conformance.c39.1": (
        "C39 renewing an expired lease before takeover: holder and others get lost. Release by another holder also "
        "returns lost. The row waits for gc, which emits expired"
    ),
    "coord.conformance.c40.1": (
        "C40 an expired idempotency key is overwritten: one new event. Repeating with a live key returns the same "
        "response"
    ),
    "coord.conformance.c41.1": "C41 10 concurrent enqueued→tested transitions for one request → exactly one succeeds, the rest get bad_edge",
    "coord.conformance.c41.2": "successes: {wins} state={state} reasons={sorted}",
    "coord.conformance.c42.1": "C42 queue order is FIFO by created_at, independent of insertion order or id",
    "coord.conformance.c42.2": "expected {want}, got {got}",
    "coord.conformance.c43.1": "C43 an abandoned request (idle in tested) returns to enqueued with attempts +1. A recent request stays intact",
    "coord.conformance.c43.2": "stale={state} attempts={before}→{attempts} fresh={state_2} reclaimed={value5} events={kinds}",
    "coord.conformance.c44.1": "C44 refusal kind: payload checked at the boundary, idempotency key suppresses duplicates",
    "coord.conformance.c44.2": "refusal events={len} (expected 1), rejected forms={refused}/{len_2}, payload={value4}",
    "coord.conformance.c45.1": "C45 flush trace into the real feed: coalescing, count, ts and duplicate suppression",
    "coord.conformance.c45.2": (
        "flushed {first} (expected 2), repeated {again} (expected 0), events {len}, coalesced pair count {value4} "
        "(expected 2), single count {value5} (expected 1), ts {value6!r}"
    ),
    "coord.conformance.c46.1": (
        "C46 footprint overlap resolved in the claim transaction: direct overlap rejected with details, dependency "
        "overlap granted with a warning"
    ),
    "coord.conformance.c46.2": (
        "first {value1}, direct {value2} blocked_by={value3}, dependency {value4} warning={value5!r}, unrelated "
        "{value6}, leases {sorted}"
    ),
    "coord.conformance.c47.1": (
        "C47 when the same holder claims the same target again, prev_lease_id is recorded. Another holder's expired "
        "lease cannot be its predecessor"
    ),
    "coord.conformance.c47.2": "response prev={value1}, first {value2}, claimed events with prev {len}, other holder's prev={value4}",
    "coord.conformance.c48.2": (
        "C48 lookup by lease_id distinguishes release from expiry. For force, from_holder identifies the owner "
        "separately from the emitter"
    ),
    "coord.conformance.c48.3": "own={f_own}, expired={f_gone}, released by another holder={f_taken}",
    "coord.conformance.c49.1": (
        "C49 detect a gap in renewals for an active lease, staying silent for a fresh or just renewed lease "
        "(threshold based on the lease's own ttl)"
    ),
    "coord.conformance.c49.2": (
        "fresh: stalled={value1} age={value2}, after a pause: stalled={value3} age={value4}, after renew: "
        "stalled={value5} age={value6}"
    ),
    "coord.conformance.c50.1": (
        "C50 excluded explains gate exclusions with two reasons, omits accepted specs, and stays complete with "
        "explain_limit=None"
    ),
    "coord.conformance.c51.1": (
        "C51 attempt keys distinguish workers in a single run: 10 concurrent transitions → one succeeds, the others "
        "get their own rejection based on state instead of someone else's cached response"
    ),
    "coord.conformance.c51.2": "keys {len}/10 successes={wins} reasons={sorted} state={state}",
    "coord.conformance.c51.3": (
        "C51b expected_state returns state_moved on a valid edge if the row has moved. The same transition succeeds "
        "without it"
    ),
    "coord.conformance.c51.4": "rejected={value1} state after rejection={after} control={value3}",
    "coord.conformance.c52.2": (
        "C52 gc keeps events for leased and completed targets and open remarks regardless of age, and removes closed "
        "remarks in full. The feed horizon follows deleted cursors and never drops when older protected cursors are "
        "removed. Scanning from 0 below the horizon avoids false resync"
    ),
    "coord.conformance.c53.1": "missing key",
    "coord.conformance.c53.2": (
        "C53 gc preserves completed records for unmerged targets regardless of age. Reconciliation clears them. "
        "Status reports the oldest record's age as an integer, or null if none exist"
    ),
    "coord.conformance.c54.2": (
        "C54 daily gc: a second run on the same day is skipped, concurrent runs execute once, failures leave no "
        "marker. Run again after a day. Manual gc leaves the marker intact. Only named targets are cleared"
    ),
    "coord.conformance.c55.8": (
        "C55 a person clears another holder's completed record with by and the event appears in the feed. Missing by "
        "is rejected. Missing record → cleared false and no event"
    ),
    "coord.conformance.c57.1": (
        "C57 release_fact uses the partial lease index. On data where ordering by cursor directly scans almost the "
        "entire table, the method reads rows for just one lease"
    ),
    "coord.conformance.c56.1": (
        "C56 schema 7 migration seeds the feed horizon with the previous value: resync below the old min(cursor), "
        "rollback residue replaced, horizon 0 for a project with no events. Repeating init changes nothing"
    ),
    "coord.conformance.run.1": "test environment: {exc}",
    "coord.conformance.run.2": "test environment: SDD_CONFORMANCE_DSN is unset — {value1} {source}",
    "coord.conformance.run.3": "could not create isolated schema {schema}: {value2}",
    "coord.conformance.run.4": "project: {project}  schema: {schema}",
    "coord.conformance.run.5": "C{i} (exception)",
    "coord.conformance.run.6": "[warn] cleaning up schema {schema}: {exc}",
    "coord.conformance.run.7": ("\n{value1}/{len} passed"),
    # coord.mcp
    "coord.mcp.svc.1": "svc() is only available during a tool call",
    "coord.mcp.wrapper.1": (
        'Database schema version or structure mismatch. Run "sdd coord init" with a role that can run DDL, then '
        "restart MCP"
    ),
    "coord.mcp.wrapper.2": "Check the arguments (lease_id must be a UUID, ttl_s > 0, outcome must be one of the listed values)",
    "coord.mcp.wrapper.3": "All coordination slots are in use: {redact_dsn}",
    "coord.mcp.wrapper.4": "Internal error: {value1}: {redact_dsn}",
    "coord.mcp.wrapper.5": (
        "Server error with the store still available. See the traceback in sdd-coord stderr and report it in the "
        "journal"
    ),
    "coord.mcp.wrapper.6": "Coordination unavailable: {redact_dsn}",
    "coord.mcp.wrapper.7": (
        "Store unavailable after retry. Work only on targets you already hold, mark ADVISORY in the journal and check "
        "SDD_COORD_DSN / docker compose up -d"
    ),
    # coord.queue_cli
    "coord.queue_cli._foreign_cwd.1": (
        "--cwd {want} differs from the process root {root}. Both restamping steps need the same worktree to edit and "
        "commit the same run entry. Start sdd queue work from the intended worktree."
    ),
    "coord.queue_cli.run.1": "Coordination unavailable: {redact_dsn}",
    "coord.queue_cli.run.2": "Coordination unavailable: {redact_dsn}",
    "coord.queue_cli.register.1": "merge queue: enqueue | status (track requests by ID and SHA)",
    "coord.queue_cli.register.2": "submit a merge request: sdd queue enqueue <spec> --head <sha> --base <sha>",
    "coord.queue_cli.register.3": "ID of the spec whose branch is being merged",
    "coord.queue_cli.register.4": "SHA of the branch head that was tested",
    "coord.queue_cli.register.5": "SHA of the base used for testing",
    "coord.queue_cli.register.6": "lease_id for work on the spec (must be active)",
    "coord.queue_cli.register.7": "request ID (assigned by coordination by default)",
    "coord.queue_cli.register.8": "idempotency key",
    "coord.queue_cli.register.9": "check request status: sdd queue status <id>",
    "coord.queue_cli.register.10": "request ID, for example q-17",
    "coord.queue_cli.register.11": "show who submitted the request, the tested SHA, the gate and any retries",
    "coord.queue_cli.register.12": "request ID, for example q-17",
    "coord.queue_cli.register.13": "list all queue requests or filter by state, oldest first",
    "coord.queue_cli.register.14": "return only requests in this state (default: all)",
    "coord.queue_cli.register.15": "maximum number of requests to return (default: 50)",
    "coord.queue_cli.register.16": "process the request: rebase → gates → fast-forward (idempotent by ID)",
    "coord.queue_cli.register.17": "request ID, for example q-17",
    "coord.queue_cli.register.18": "target branch (default: repository's default branch)",
    "coord.queue_cli.register.19": "source branch: verify its head against the request's head_sha before merging",
    "coord.queue_cli.register.20": (
        "worktree for Git operations. Use the process root to keep both run restamping steps in the same worktree, as "
        "the shared handler has no cwd parameter"
    ),
    # coord.service
    "coord.service.check_emit.1": "kind '{kind}' must be one of {value2}",
    "coord.service.check_emit.2": "kind 'merged' requires a target of the form branch:<name>",
    "coord.service.check_emit.3": "kind '{kind}' requires a target of the form mr:<id>",
    "coord.service.check_emit.4": (
        "Only kind 'decision' accepts tool. The graph usefulness metric counts decision events in its denominator and "
        "ignores tool on '{kind}'"
    ),
    "coord.service.check_emit.5": "tool '{tool}' must be one of {value2}",
    "coord.service.check_emit.6": (
        "influenced requires tool. Without a named tool call, this indicator cannot count towards either part of the "
        "graph usefulness metric"
    ),
    "coord.service.check_emit.7": (
        "kind 'refusal' requires a target of the form rule:<slug>. Readers group events by rule and cannot use a "
        "refusal without a rule"
    ),
    "coord.service.check_emit.8": (
        "refusal: payload must include a nonempty command identifying what failed (commit-msg | pre-commit | validate "
        "| task evidence | coord ready)"
    ),
    "coord.service.check_emit.9": (
        "refusal: payload must include ts in the form 2026-10-09T15:53:10Z, the timestamp of the FIRST trace entry "
        "combined into this event, so its origin can be traced"
    ),
    "coord.service.check_emit.10": (
        "refusal: payload must include count ≥ 1, the number of trace entries combined into the event. Otherwise the "
        "event count would understate the number of refusals"
    ),
    "coord.service.check_remark.1": "kind 'remark' requires a target of the form spec:<id>",
    "coord.service.check_remark.2": "remark: id must have the form <spec>#<n> (number assigned by allocate)",
    "coord.service.check_remark.3": "remark: id '{id}' does not belong to spec '{spec}'",
    "coord.service.check_remark.4": "remark: doc '{value1}' must be one of {value2}",
    "coord.service.check_remark.5": "remark: state '{value1}' must be one of {value2}",
    "coord.service.check_remark.6": "remark: text is empty. Provide a remark to resolve",
    "coord.service.check_remark.7": "remark: to is empty. Every remark needs a recipient",
    "coord.service.check_remark.8": "remark: rejected requires why. Explain the rejection so it can be discussed",
    "coord.service.events_retention_days.1": "[coord] events_retention_days = {raw!r}: expected a whole number of days, at least 1",
    "coord.service._name_text.1": "Could not read the agent name from {path}. Save the name in UTF-8 and retry.",
    "coord.service.identity_warnings.1": "Using the identity from git config (user.name={name}). Set SDD_AGENT",
    "coord.service.identity_warnings.2": "Identity unknown: no SDD_HOLDER, agent name file, SDD_AGENT or git config user.name",
    "coord.service.identity_warnings.3": (
        "Identity {name} differs from git config user.name {git}. Commits and coordination records carry different "
        "names"
    ),
    "coord.service.identity_warnings.4": ".sdd/agent contains the placeholder {AGENT_PLACEHOLDER}. New leases default to {name} from SDD_AGENT.",
    "coord.service._refuse_unresolvable_target.1": (
        "Invalid target syntax: '{target}'. Expected task:<spec>#T-NN, spec:<spec>, slug:<spec> or "
        "resource:<kind>:<name>. Check for a colon instead of # before the task number. Lease denied because an empty "
        "footprint blocks nobody and disagrees with other participants' ready() results. The same rule applies "
        "without shared history. The model for this project checks whether the spec exists"
    ),
    "coord.service._refuse_bad_resource_tokens.1": (
        "Invalid resource token: {token!r}. Expected kind:name with kind from {value2} and a name containing "
        "lowercase letters, digits and hyphens. Lease denied because unrecognized resources cannot prevent "
        "overlapping claims"
    ),
    "coord.service._refuse_indeterminate_identity.1": "the repository has multiple names ({value1}) and this worktree has none of its own",
    "coord.service._refuse_indeterminate_identity.2": "agent name unknown: no worktree name file or SDD_AGENT",
    "coord.service._refuse_indeterminate_identity.3": (
        "{op}: identity unknown — {why}. The last writer's name cannot be used implicitly. Set this checkout's name "
        "in .sdd/agent or set --holder <holder> or SDD_HOLDER explicitly. A lease under the placeholder "
        "'{AGENT_PLACEHOLDER}' would be impossible to release under your own name"
    ),
    "coord.service.module.1": (
        "Another holder owns this lease. Check SDD_HOLDER / .sdd/session (one holder per checkout). A person can hand "
        "it off with sdd coord release <lease_id> --force --by <name>"
    ),
    "coord.service._task_claim_warning.1": "Target '{target}': could not read local SDD/specs/{spec_id}/tasks.md",
    "coord.service._task_claim_warning.2": (
        "Target '{target}' exists in <remote>/<default> but is missing from this checkout. Update the checkout and "
        "retry claim"
    ),
    "coord.service._task_claim_warning.3": "known task numbers: {value1}",
    "coord.service._task_claim_warning.4": "no tasks",
    "coord.service._task_claim_warning.5": "Could not resolve target '{target}': task missing from spec '{spec_id}', {detail}",
    "coord.service._task_claim_warning.6": "Target '{target}' exists in this checkout but is missing from <remote>/<default>",
    "coord.service._task_claim_warning.7": "{problem}. Merge the task into the default branch or specify its resources with --resources",
    "coord.service._task_claim_warning.8": "{problem}. Using the explicit --resources list",
    "coord.service.shared_history_state.1": (
        "The claim footprint requires shared history, but <remote>/<default> is missing from this checkout. Check "
        "whether a remote is configured and fetched. Claim refused because an empty footprint would block nobody and "
        "disagree with other participants' ready() results. Specify it explicitly with sdd coord claim <target> "
        "--resources kind:name[,…]. The lease will include footprint_source: declared and a footprint_unjudged reason "
        "to tell others that shared history was unavailable. Alternatively, add a remote and run git fetch"
    ),
    "coord.service.shared_history_state.2": (
        "Shared history unavailable: ref '{ref}' exists but its object is missing from the repository. Check for a "
        "shallow clone or an unfetched branch. Claim refused to avoid an empty footprint. Use --resources "
        "kind:name[,…] to declare resources independently of shared history. The lease will include footprint_unjudged"
    ),
    "coord.service.consider.1": "deps done. footprint({mode}) covers {len} resources and overlaps none of the {len_2} leases",
    "coord.service.from_env.1": "Coordination is not configured. Set SDD_COORD_DSN or sdd.toml [coord].dsn",
    "coord.service._foreign_project.1": (
        "The model comes from a checkout for project '{mine}', but the lease is for '{project}'. This model cannot "
        "verify another project's specs, so the footprint could not be derived"
    ),
    "coord.service._refuse_if_spec_is_unknown.1": (
        "Cannot resolve target '{target}': spec '{spec_id}' is missing from both <remote>/<default> and this "
        "checkout. Lease denied because an empty footprint would block nobody and disagree with other participants' "
        "ready() results. Check the spec ID or create the spec (sdd new)"
    ),
    "coord.service._refuse_if_tree_diverges.1": (
        "Worktree and shared history differ: spec '{spec_id}' exists in <remote>/<default> but its directory is "
        "missing from this checkout. An empty footprint would misrepresent its resources. Update the checkout (git "
        "fetch && git merge) and retry claim"
    ),
    "coord.service._refuse_if_tree_diverges.2": (
        "[warn] Spec '{spec_id}' exists in this checkout but is missing from <remote>/<default>. Shared history "
        "cannot supply a footprint, so the DECLARED list was accepted. Push the spec (git push) so others can see its "
        "resources"
    ),
    "coord.service._refuse_if_tree_diverges.3": (
        "Worktree and shared history differ: spec '{spec_id}' exists in this checkout but is missing from "
        "<remote>/<default>. Its resources are unknown to shared history and an empty footprint would block nobody. "
        "Push the spec (git push) and retry claim, or specify the footprint explicitly with --resources"
    ),
    "coord.service.claim.1": (
        "[warn] Could not verify checkout freshness ({unjudged}). Using --resources as supplied, without deriving a "
        "footprint from dependencies"
    ),
    "coord.service.claim.2": (
        "[warn] Cannot read shared history ({value1}…). Using --resources as supplied and marking the lease "
        "footprint_unjudged"
    ),
    "coord.service.claim.3": (
        "--resources includes extra resources beyond those declared by the spec: {value1} (declared: {value2}). A "
        "narrower list is allowed silently. A broader list is reported so others can see it"
    ),
    "coord.service.claim.unregistered": (
        "Missing from the shared registry: {names}. Check the spelling in SDD/specs/resources.md. "
        "This branch may be introducing these resources."
    ),
    "coord.service.release.1": "release --force requires --by <person's name>",
    "coord.service.abandon_completed.1": "abandon-completed requires --by <person's name>",
    "coord.service.mr_enqueue.1": (
        "Lease {lease_id} is inactive in project '{project}'. A queue request needs an active lease. Claim again from "
        "this checkout"
    ),
    "coord.service.tree_ground.1": "unknown",
    "coord.service.tree_ground.2": "unknown: <remote>/<default> is missing from this checkout (run git fetch)",
    "coord.service.tree_ground.3": "unknown: Git is unavailable in this environment",
    "coord.service.tree_ground.4": "unknown: object {ref} is missing from the repository. Check for a shallow clone or an unfetched branch",
    "coord.service.tree_ground.5": (
        "{raw} commits behind {ref} — WARNING: the model uses this worktree's files and cannot see completion marks "
        "merged since this revision"
    ),
    "coord.service.tree_ground.6": "Worktree is up to date with {ref}",
    "coord.service.ready.1": "SDD root not found (SDD_ROOT). ready() reads candidates from SDD files",
    "coord.service.ready.2": "footprint '{mode}' must be one of {value2}",
    "coord.service.ready.3": (
        "You hold {len} targets. Work on one task at a time (claim → work → release). The claim command does not "
        "enforce this rule. Release the other targets as abandoned"
    ),
    "coord.service._why_empty.1": "No candidates. Excluded: {len}",
    "coord.service._why_empty.2": " — no open targets in the model",
    "coord.service._why_empty.3": ". Targets leased to you: {len}",
    "coord.service._why_empty.4": ". Waiting for [x] on the default branch: {len}",
    "coord.service._why_empty.5": ". Worktree is {lag_commits} commits behind {ref}. Fetch and ask again",
    "coord.service._why_empty.6": ". Worktree lag is UNKNOWN, so the empty result may be specific to this checkout",
    # coord.store
    "coord.store.module.1": "Coordination is up but all slots are in use. Retry in a few seconds",
    "coord.store.newer_error.1": (
        "Coordination schema v{found} is newer than the code (v{SCHEMA_VERSION}). Please upgrade the sddcp package. "
        "Avoid sdd coord init with older code because it would downgrade the schema"
    ),
    "coord.store.schema_hint.1": (
        "The database is newer than the code. Please upgrade the sddcp package to a version with schema{found} (pip "
        "install -U / git pull) and restart the process (the server for MCP). Avoid running DDL from older code"
    ),
    "coord.store.overlap_problem.1": (
        "The DECLARED resources ({names}) overlap an active lease on {target} held by {holder}. Wait for release (sdd "
        "coord list) or choose another target. Narrow --resources only if the declaration includes resources you will "
        "leave untouched. Excluding a resource you change removes its protection against concurrent edits."
    ),
    "coord.store.overlap_problem.2": (
        "DEPENDENCY overlap ({names}) with an active lease on {target} held by {holder}. Lease granted. Coordinate "
        "edits to shared dependent resources"
    ),
    "coord.store.check_shape.2": (
        "Coordination schema structure differs from v{SCHEMA_VERSION}: {value2}. The database is older. Migrate "
        "manually (recreate the primary keys) or provision a new database, then run sdd coord init"
    ),
    "coord.store.check_schema.1": "missing",
    "coord.store.check_schema.2": (
        "Coordination schema {have}, expected v{SCHEMA_VERSION}: run `sdd coord init` (the only command that applies "
        "DDL)"
    ),
    "coord.store._idem.1": "idempotency_key '{key}' was already used for {op} and cannot be reused for {op_2}",
    "coord.store._reclaim_mrs.1": "reclaim: worker did not finish the request within {stale_minutes} min",
    "coord.store._require_project.1": "Lease belongs to project '{project}' instead of '{project_2}'",
    "coord.store._uuid.1": "{what}: expected a UUID, got '{value}'",
    "coord.store.allocate.1": "floor: expected a number, got '{floor}'",
    "coord.store.allocate.2": "floor must be >= 0 (got {floor})",
    "coord.store.claim.1": "ttl_s must be > 0 (got {ttl_s})",
    "coord.store.renew.1": "ttl_s must be > 0 (got {ttl_s})",
    "coord.store.release.1": "outcome '{outcome}' must be one of done|abandoned|failed|handed_off",
    "coord.store.release.2": "force requires by (person's name)",
    "coord.store.changes.1": "Cursor predates the retention window. Events have been lost. Resync from files and list()",
    "coord.store.mr_enqueue.1": "mr_enqueue: {name} is required",
    "coord.store.mr_transition.1": "state '{state}' must be one of {value2}",
    "coord.store.mr_transition.2": "expected_state '{expected_state}' must be one of {value2}",
    "coord.store.mr_list.1": "state '{state}' must be one of {value2}",
    "coord.store.emit.1": "Lifecycle event '{kind}' can only be written by the backend (claim/release/reap/allocate). emit rejects it",
    "coord.store.abandon_completed.1": "abandon_completed requires by (person's name)",
    "coord.store.gc.1": "gc: a daily run requires a single project",
    "coord.store.gc.2": "gc: settle_targets is only supported for daily runs (daily)",
    "coord.store.purge_projects.1": "purge: prefix '{p}' is empty or contains the wildcard %/_",
    "coord.store.stale_projects.1": "stale_projects: prefix '{prefix}' is empty or contains the wildcard %/_",
    "coord.store.stale_projects.2": (
        "stale_projects: prefix '{prefix}' must end with '-' to avoid matching unrelated names ('e2e' would also "
        "match 'e2eprod')"
    ),
    "coord.store.stale_projects.3": (
        "stale_projects: threshold {hours} h must be positive. Cleanup without a threshold could delete data from a "
        "running test"
    ),
    "coord.store.open_store.1": (
        "Connection string missing: [coord] dsn is absent from sdd.toml or contains an unresolved variable. Set the "
        "key or export the variable in your shell and retry"
    ),
    "coord.store.open_store.2": "Connection string has no scheme (expected postgresql://…). Check [coord] dsn in sdd.toml",
    "coord.store.open_store.3": (
        "Unsupported DSN (scheme '{scheme}'). The available backend is PostgreSQL. See docs/coordination-contract.md "
        "and run conformance for other backends"
    ),
    # coord.worker
    "coord.worker.restamp_evidence.1": "docs({spec}): evidence — restamp run records after the merge queue rebase",
    "coord.worker.ready_to_merge.1": "Lease {value1} is inactive. Nobody holds the work behind this request",
    "coord.worker.ready_to_merge.2": "Cannot read branch {source_branch}: rc {returncode}. Unable to confirm the request head",
    "coord.worker.ready_to_merge.3": (
        "Branch {source_branch} is at {value2}, request is at {value3}. The tested tree differs from the one being "
        "merged"
    ),
    "coord.worker.process.1": "Lease {value1} is inactive. Nobody holds the work behind this request",
    "coord.worker.process.2": "No remote branch ref to use as the range base",
    "coord.worker.process.3": "{value1} → {value2} during the run",
    # graph.cli
    "graph.cli.cmd_gc.3": "[ERROR] Graphs unchanged: {reason}",
    "graph.cli.cmd_gc.4": "[ERROR] Graph not configured ({reason}) — {GRAPH_HINT}",
    "graph.cli.cmd_gc.5": "[ERROR] Prefix contains a wildcard %/_ ({value1}). Use a literal prefix",
    "graph.cli.cmd_gc.6": "[ERROR] A prefix without a trailing '-' ({value1}) would match other graphs. Confirm with --yes",
    "graph.cli.query": "relationships at a commit or in the working tree",
    "graph.cli.ref": "commit, branch, tag or HEAD",
    "graph.cli.worktree": "files on disk including local changes",
    "graph.cli.register.1": "knowledge graph: ingest | enable | disable | status | gc | snapshot | impact | why",
    "graph.cli.register.2": "rebuild the graph from SDD files",
    "graph.cli.register.3": "parse and summarize without a database",
    "graph.cli.register.4": "enable graph writes from this checkout (.sdd/graph-enabled marker)",
    "graph.cli.register.5": "disable graph writes from this checkout",
    "graph.cli.register.6": "graph freshness and counts",
    "graph.cli.register.7": "delete graphs by prefix (e2e-, conformance-, ci-local-)",
    "graph.cli.register.8": "prefix without a trailing '-'",
    "graph.cli.register.9": "self-contained HTML graph snapshot",
    # graph.ingest
    "graph.ingest.add.1": "duplicate ID '{node_id}' ({value2} and {label})",
    "graph.ingest.core.1": "prd/core.md missing. Core nodes were skipped",
    "graph.ingest.core.2": "{shown} — graph node skipped",
    "graph.ingest.specs.1": "specs/{name}: invalid name, skipped",
    "graph.ingest.build.1": "Reference to missing requirement {dst} from {source}",
    "graph.ingest.build.2": "Broken link: ({src})-[:{rel}]->({dst}) — missing node: {value4}",
    "graph.ingest.summary.1": "SDD root: {root}",
    "graph.ingest.summary.2": "Nodes: {len}  ",
    "graph.ingest.summary.3": "Edges: {len}  ",
    "graph.ingest._branch_write_refusal.1": "branch '{branch}' differs from the default ('{default}')",
    "graph.ingest._branch_write_refusal.2": "HEAD is off the default branch ('{value1}')",
    "graph.ingest._no_project_name_refusal.1": (
        "Project name missing (SDD_PROJECT or [project] name in sdd.toml). Refusing to write a shared graph under a "
        "fallback name. For a separate graph, run sdd graph ingest --graph <name>"
    ),
    "graph.ingest.ingest.1": "ingest: scope (files in a commit) requires dry_run. A partial set of edges cannot be written to the graph",
    "graph.ingest.ingest.2": "SDD root not found (SDD_ROOT).",
    "graph.ingest.ingest.3": "[ERROR] broken links: {len}, first: {value2}",
    "graph.ingest.ingest.6": "Graph unchanged: {reason}",
    "graph.ingest.ingest.7": "Graph not configured ({reason}). Graph unchanged. {GRAPH_HINT}",
    "graph.ingest.ingest.8": (
        "{refusal} — rebuild the shared graph only from the default branch to avoid presenting another branch's data "
        "as main. For a separate graph, run sdd graph ingest --graph <name>"
    ),
    "graph.ingest.ingest.9": "FalkorDB unavailable ({host}:{port}): {exc} — docker compose up -d",
    "graph.ingest.ingest.10": "Graph '{name}' rebuilt ({host}:{port}).",
    "graph.ingest.files_changed": "SDD files changed during parsing. The graph was left untouched.",
    # graph.mcp
    "graph.mcp.graph.1": "Graph not configured ({value1}): {GRAPH_HINT}",
    "graph.mcp.graph.2": "FalkorDB unavailable ({host}:{port}): {exc}. Run docker compose up -d, then sdd graph ingest",
    "graph.mcp.freshness.1": "Could not read graph metadata",
    "graph.mcp.freshness.2": "Graph snapshot metadata missing. Run sdd graph ingest",
    "graph.mcp.unknown": "Links in this checkout are unknown ({reason}). Check the files or build an isolated graph.",
    "graph.mcp.snapshot_only": "Links in this checkout are unknown. Snapshot only — {message}",
    "graph.mcp.query_failed": "Could not read the full graph response.",
    "graph.mcp.freshness.3": "The graph predates the SDD files. Results may differ from main. Run sdd graph ingest",
    "graph.mcp._down.1": "FalkorDB unavailable ({value1}: {exc}). Run docker compose up -d, then sdd graph ingest",
    "graph.mcp.impact.1": "Resource '{resource_id}' not found",
    "graph.mcp.why.1": "ADR '{node_id}' not found",
    "graph.mcp.why.2": "No spec uses '{node_id}', or the resource does not exist",
    "graph.mcp.why.3": "Spec '{sid}' not found",
    "graph.mcp.trace.1": "Node '{core_id}' not found",
    "graph.mcp.graph_status.1": "Empty graph. Run sdd graph ingest",
    "graph.mcp.graph_status.2": "SDD files changed after the graph was built. Run sdd graph ingest",
    "graph.mcp.query_rejection.1": "Only read-only queries (MATCH/RETURN) are supported. LOAD CSV, FOREACH, INDEX and CALL {} are unavailable",
    "graph.mcp.query_rejection.2": "CALL requires a procedure name",
    "graph.mcp.query_rejection.3": "CALL {value1} is outside the allowlist ({value2})",
    # graph.snapshot
    "graph.snapshot.snapshot.1": "Snapshot: {out} ({len} nodes, {len_2} edges)",
    # mcp
    "mcp.register.1": "MCP server: graph | coord (stdio)",
    # coord.mcp
    "coord.mcp.coord_status.description": (
        "Check coordination status: project, session holder, active leases, work completed before merge, latest "
        "cursor, reconnections and default TTL."
    ),
    "coord.mcp.emit.description": (
        "Publish an event: decision (after an ADR, target=ADR-<stem>), spec_status, resource_changed "
        "(target=kind:name) or merged (integrator, target=branch:<name>, usually via sdd integrate). Separate "
        "resources with commas.\n"
        "For decision, tool and influenced record a graph tool call (impact | why | trace). These markers provide the "
        "denominator for the graph usefulness metric. This uses the same service.with_marks logic as the CLI so both "
        "interfaces count calls consistently."
    ),
    "coord.mcp.allocate.description": (
        "Allocate a monotonically increasing sequence number (seq) in the project namespace, strictly above floor. "
        "The identity is slug+uid. seq is an alias."
    ),
    "coord.mcp.changes.description": (
        "Read events after the cursor in commit order without gaps. Save next_cursor between turns. For "
        "decision/resource_changed events overlapping your resources, STOP and reread the ADR. Kinds include claimed, "
        "released, expired, decision, spec_status, resource_changed, merged and allocated.\n"
        "merged (target branch:<name>, payload.targets/commits/merge_commit) means the integrator merged the branch "
        "into main. If payload.targets contains your spec or target, run git merge --ff-only main in your checkout or "
        "rebase the next task branch.\n"
        "oldest_cursor is the feed horizon. Earlier events may have been collected. A cursor below the horizon "
        "receives resync. Rebuild your state from files and list_leases."
    ),
    "coord.mcp.list_leases.description": "List active project leases. prefix: task: | resource: | spec: | slug:",
    "coord.mcp.release.description": (
        "Release a lease with done | abandoned | failed | handed_off. done records completion before merge. The "
        "target stays out of other holders' ready() results until [x] appears in the file. The integrator marks [x] "
        "in tasks.md on main after merge (sdd task done <spec-id>#T-NN). Agents must leave tasks.md untouched on task "
        "branches to avoid merge conflicts and clearing completed based on their own files.\n"
        "Use force=true with by=<name> to release another holder's lease ONLY on explicit instructions from a person. "
        "This emits handed_off with from_holder. For reason:lost, follow the hint. If work was completed under an "
        "expired lease, claim a new lease and release it as done with a note. Find the target in the spec: trailer of "
        "those commits."
    ),
    "coord.mcp.renew.description": (
        "Renew a lease. reason:lost means the lease expired and may have been claimed. Stop, read changes() and claim "
        "again. reason:unknown means another holder owns the lease."
    ),
    "coord.mcp.claim.description": (
        "Atomically claim task:<spec>#T-NN, spec:<id> (quick) or resource:kind:name. The footprint comes from files "
        "or a comma-separated resources list. The spec class profile sets the TTL unless overridden by ttl_s. On "
        "ok:false with held_by, choose the next candidate. Claiming your own target again renews it. Call renew() "
        "every ttl/3. For task:/spec: the response includes ttl_s and a hint to use sdd coord keepalive for long "
        "runs, plus a warning when TTL is shorter than [coord] long_run_s."
    ),
    "coord.mcp.ready.description": (
        "Find tasks from approved specs with satisfied dependencies and approved quick specs (spec:<id>) whose "
        "footprints do not overlap other holders' leases.\n"
        "excluded[] explains exclusions. Reasons include claimed, blocked_by, deps_open, completed_pending, "
        "not_approved (requirements pending) and plan_not_approved (requirements accepted, plan needs gate3). Future "
        "versions may add reasons. An unfamiliar value is valid. excluded_total gives the count before explain_limit. "
        "Compare it with the length of excluded[] to detect truncation.\n"
        "tree reports the worktree revision, <remote>/<default> and lag. lag_commits: null means unknown (missing Git "
        "or ref). Lag is advisory and does not measure risk directly. When there are no candidates, why explains the "
        "result.\n"
        "footprint: dependents (default) | direct | none. If only excluded targets remain, wait for release or "
        "coordinate with the holder in blocked_by.\n"
        "chain_ready[] contains targets whose dependencies you finished before merge (release(done), pending [x]). "
        "Branch from your own previous task branch and include the new task's Lease: trailer in every commit. Other "
        "holders see deps_open.\n"
        "Candidates are still available to others. Always follow up with claim(target)."
    ),
    # graph.mcp
    "graph.mcp.graph_query.description": (
        "Run a read-only Cypher query through GRAPH.RO_QUERY with a 5-second timeout and a limit of 200 rows "
        "(truncated). Writes are rejected. See docs/graph-schema.md for the schema."
    ),
    "graph.mcp.graph_status.description": (
        "Check the graph against SDD file fingerprints, the schema version and counts. If stale=true, run sdd graph "
        "ingest first."
    ),
    "graph.mcp.lessons.description": (
        "Search project lessons (memory/lessons.md) by substring in the title, keywords or body. Leave query empty to "
        "list all lessons. Includes links to specs and resources."
    ),
    "graph.mcp.orphans.description": (
        "Find specs with only deprecated origins, specs using deprecated resources, active KPIs or personas with no "
        "specs, and approved specs with no resources."
    ),
    "graph.mcp.trace.description": (
        "Trace a core item (KPI-NN, PS-NN, …), charter or incident back to the specs that reference it and count "
        "their requirements."
    ),
    "graph.mcp.history.description": (
        "Find decisions by topic in the ADR title or decision text. Show SUPERSEDES chains and the affected resources."
    ),
    "graph.mcp.why.description": (
        "Explain the design. For a spec (<type>-<slug>), show ADRs and origin. For a resource (kind:name), follow the "
        "specs that use it and the ADRs about it. For local reads, specify ref (commit, HEAD) or worktree=true."
    ),
    "graph.mcp.impact.description": (
        "Analyze a resource (kind:name from specs/resources.md, registry gate). List transitive dependents, specs and "
        "open tasks that use it (USES), and relevant ADRs (CONCERNS). Run before planning and before claiming tasks "
        "that touch this resource. For local reads, specify ref (commit, HEAD) or worktree=true."
    ),
    # coord.store
    "coord.store.check_shape.missing": "missing",
    # coord.worker
    "coord.worker.read_head.empty": "empty output with no error",
    # graph
    "graph.snapshot.title": "SDD knowledge graph — snapshot",
    "graph.snapshot.heading": "SDD knowledge graph",
    "graph.snapshot.summary": "snapshot: {time} · nodes: {nodes} · edges: {edges}",
}
