---
schema_version: 1
name: probe-with-mutation
title: Acceptance with probes and mutations — numbers before and after
applies_to: [quick, dev, devops, analysis]
status: active
---

# Skill: a probe with a mutation

Reproduce the behavior to verify the change. Reading the diff alone is insufficient. Follow these steps:

1. **Before the fix**, reproduce the defect on a clone or fixture and record the numbers the command returned
   (“0 gates, 0 violations”, “FAILED (failures=N, errors=M)”). Without that baseline there is no evidence for the fix.
2. **After the fix**, repeat the same input and record the new numbers. Put both results on one line in the journal.
3. **Mutation**: temporarily break the exact behavior the specification addresses and verify that the regression test fails.
   Restore the code and verify that the test passes. Record both results in the journal. A surviving mutation means the test misses its target.
4. Take numbers from the **full log**. `tail` shows the end of the output and may omit the result.
   Read the summary line (`N/M`, `rc`) from the complete log file.
5. For timings, describe the sample, including the number of runs, the machine and other concurrent activity. Numbers alone
   say nothing without the conditions under which they were measured.
6. Write the run entry to the journal **as the last step** before `release(done)`, after the final code commit.
   Otherwise `@sha` can point to a tree the run never saw and `validate` will report that the run predates the code.
   If you wrote it earlier, avoid editing the entry by hand. `sdd task evidence <spec> --amend-sha` moves the token
   to the current HEAD without duplicating a run, provided the specification’s code has remained unchanged since the run.
   The entry carries a fingerprint of the code used by the run, which the command compares with HEAD. If the code changed,
   the command refuses to move the token. Run the tests again.
7. **Run each mutation with build caches disabled** to keep the environment from reusing an earlier artifact. The cache
   checks the source file’s size and modification time to the nearest second, so it cannot distinguish same-size mutations
   written in the same second. The test can appear to kill or survive the wrong mutation. In Python use `python -B` (or
   `PYTHONDONTWRITEBYTECODE=1`, or a fresh `PYTHONPYCACHEPREFIX` for each run). In other languages use the appropriate
   flag to disable build caching or start with a clean build directory.
