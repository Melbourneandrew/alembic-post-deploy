---
name: verify-post-deploy
description: Check recovery and completion history after changes to post-deploy locking, planning, execution, transaction boundaries, ledger writes or downgrade hooks.
---

# Verify post-deploy recovery

A recorded step must have taken effect, and only one runner may act on pending steps at a time. A false completion silently skips required work. A second runner can duplicate it.

## Run

From the repository root, with uv, Java 21, curl and shasum installed, run `./verification/check`. Set `JAVA` to a Java executable if needed. The command runs focused Python tests and checks `verification/Recovery.tla` with TLC from TLA+ 1.8.0. It verifies the JAR's SHA-256 whether downloaded or supplied via `TLA2TOOLS`. Generated states stay in temporary storage.

Read every TLC result with pstack's `/statechart` skill. It charts the passing transitions and explains shortest failing paths. Use its bundled tool selection for visualization. The chart parser in some releases expects older TLC output. Keep the CI checker pinned.

A successful run has three parts.

1. The Python tests pass, including real SQLite process death, lock contention, interrupted commits, callback rollback and retry.
2. TLC explores the normal configuration without violating any invariant or finding deadlock. At the sync commit it visits 54 distinct states.
3. Six deliberately broken configurations fail their named rules. The final unmodified replay check **must** refute `NoCompletedReplay`. The child commits its effect, the process dies before recording it, and a later invocation repeats the effect and commits its marker. Write independently committed operations to tolerate replay.

## Coverage and synchronization

Last checked against implementation commit `90cc0f6d5ee7d3f51fcc142fda2ecbf864fe7fc3`. Compare with `git diff 90cc0f6 -- src/alembic_post_deploy tests verification`, including local changes. Inspect new untracked files too.

| Rule | Production code in src/alembic_post_deploy | Expected fault and harm |
| --- | --- | --- |
| Exclusive | locking.py `exclusive`, runtime.py `run` | `unlocked` admits both sessions. They can race before either marker exists. |
| CurrentHistory | environment.py `configure.applied`, ledger.py `invalidate` | `staleMarker` keeps the child's marker after downgrade. A later upgrade could skip it. |
| MarkerHasEffect | runtime.py `_execute_step`, ledger.py `record` | `lostTransaction` lets a callback roll back, open another transaction and stage a marker for erased work before the idle check can reject it. |
| ParentFirst | planner.py `plan`, runtime.py `run` | `skipParent` commits the child before its dependency is ready. |
| OnlyPending | ledger.py `recorded`, planner.py `plan` | `rerun` schedules an already completed parent again. |
| TransactionalPair | runtime.py `_execute_step`, ledger.py `record` | `earlyCommit` makes the transactional parent durable before its marker. A retry could duplicate it. |

TLC checks the design under all modeled interleavings. Two sessions compete over one ledger with one transactional parent and one child containing one autocommit effect. Planning advances in fixed dependency order under a session lock. Crashes discard staged work and release the lock after teardown. Repetition is represented by a Boolean. The child can undergo an externally serialized, successful transactional downgrade and upgrade. Its downgrade reverses its effect.

This does not prove the Python program correct. It assumes functioning database locks, transactional semantics for the parent, noninterfering observers and eventual session cleanup. It excludes arbitrary revision graphs, concurrent schema migration, partial downgrade DDL, stamps, baselines, imports, external side effects, database driver behavior and eventual progress. A caller must retry.

## When a check fails

Read the shortest trace, identify the corresponding functions above and replay the sequence in a focused test. An unexpected failure with reachable production steps is a finding. Keep the invariant intact and report the shortest steps, affected history and user impact. A missing mutation failure means the control or checker is broken. A tool error is never a successful control.

If a trace has no real counterpart, establish which production guard excludes it before correcting the abstraction. For an intentional semantics change, update the test, transition, rule and negative control together. In an isolated scratch copy, remove the managed transaction guard immediately before `ledger.record` in `_execute_step`. The command must fail the manual transaction test. Discard that copy and rerun on clean code. Advance both sync references only after checking every affected transition against the new commit and rerunning all checks. Use `/maintain-formal-verification-skill` to reconcile drift.
