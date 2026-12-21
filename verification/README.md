# Verify post-deploy recovery

Run this check when changing locks, revision ordering, transactions or completion tracking. It runs focused Python tests, then uses TLC to check the [TLA+ model](Recovery.tla).

## Run locally

From the repository root, with uv, Java 21, curl and shasum installed, run

```sh
./verification/check
```

Only the model checker needs Java. To run the Python suite alone, use `uv run --locked pytest`.

The script downloads TLA+ 1.8.0 and verifies the JAR’s SHA-256. To use local tools, set `JAVA` to the Java executable and `TLA2TOOLS` to the pinned `tla2tools.jar`.

## Read the results

A successful run exits with code 0 and includes seven expected counterexamples.

- The default model checks two runners competing to execute a transactional parent step and a child with an independent commit. It must finish without deadlocks or invariant violations.
- Six deliberately broken variants must each violate the expected rule. They cover concurrent execution, stale history after downgrade, lost transactions, skipped dependencies, duplicate execution and premature commits.
- The final check demonstrates a real retry risk. If the child commits and the process dies before recording completion, the next run can repeat the change. Make independently committed operations safe to repeat.

For an unexpected failure, trace the reported steps and reproduce them in a Python test. The model assumes working session locks and serialized schema changes. It covers a fixed pair of revisions, so keep testing real migration graphs and database drivers.
