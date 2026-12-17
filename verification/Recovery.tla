----------------------------- MODULE Recovery -----------------------------
EXTENDS Naturals, FiniteSets

\* Two competing sessions. Revision 1 is transactional. Its child, revision 2,
\* has an independently committed effect. Faults are exercised one at a time.
CONSTANT Fault
Runners == {1, 2}
VARIABLES pc, applied, effects, recorded, repeated
vars == <<pc, applied, effects, recorded, repeated>>
Active == {r \in Runners : pc[r] # "idle"}
Steps == 1..applied

Init ==
    /\ pc = [r \in Runners |-> "idle"]
    /\ applied = 2
    /\ effects = {}
    /\ recorded = {}
    /\ repeated = FALSE

\* locking.exclusive. Failed acquisitions have no visible effect.
Acquire(r) ==
    /\ pc[r] = "idle"
    /\ (Active = {} \/ Fault = "unlocked")
    /\ pc' = [pc EXCEPT ![r] = "plan"]
    /\ UNCHANGED <<applied, effects, recorded, repeated>>

\* runtime.run takes its snapshot under the lock. Advance through this same
\* immutable ordered list after each successful commit (other writers excluded).
SelectStep(r) ==
    /\ pc[r] = "plan"
    /\ pc' = [pc EXCEPT ![r] =
        CASE Fault = "rerun" /\ 1 \in recorded -> "parent"
          [] Fault = "skipParent" /\ applied = 2 /\ 2 \notin recorded -> "child"
          [] 1 \notin recorded -> "parent"
          [] applied = 2 /\ 2 \notin recorded -> "child"
          [] OTHER -> "idle"]
    /\ UNCHANGED <<applied, effects, recorded, repeated>>

\* runtime._execute_step. Uncommitted changes are represented by pc alone.
WriteParent(r) ==
    /\ pc[r] = "parent"
    /\ pc' = [pc EXCEPT ![r] = "staged"]
    /\ effects' = IF Fault = "earlyCommit" THEN effects \cup {1} ELSE effects
    /\ UNCHANGED <<applied, recorded, repeated>>

\* A callback rolls back then starts a replacement transaction.
ReplaceTransaction(r) ==
    /\ pc[r] = "staged"
    /\ pc' = [pc EXCEPT ![r] = "replaced"]
    /\ UNCHANGED <<applied, effects, recorded, repeated>>

RecordParent(r) ==
    /\ pc[r] = "staged" \/ (pc[r] = "replaced" /\ Fault = "lostTransaction")
    /\ pc' = [pc EXCEPT ![r] = IF pc[r] = "staged" THEN "marked" ELSE "orphan"]
    /\ UNCHANGED <<applied, effects, recorded, repeated>>

CommitParent(r) ==
    /\ pc[r] = "marked"
    /\ pc' = [pc EXCEPT ![r] = "plan"]
    /\ effects' = effects \cup {1}
    /\ recorded' = recorded \cup {1}
    /\ UNCHANGED <<applied, repeated>>

\* A crash after autocommit_block can leave an effect without a marker.
AutocommitChild(r) ==
    /\ pc[r] = "child"
    /\ pc' = [pc EXCEPT ![r] = "durable"]
    /\ effects' = effects \cup {2}
    /\ repeated' = (2 \in effects)
    /\ UNCHANGED <<applied, recorded>>

RecordChild(r) ==
    /\ pc[r] = "durable"
    /\ pc' = [pc EXCEPT ![r] = "pendingCommit"]
    /\ UNCHANGED <<applied, effects, recorded, repeated>>

CommitChild(r) ==
    /\ pc[r] = "pendingCommit"
    /\ pc' = [pc EXCEPT ![r] = "plan"]
    /\ recorded' = recorded \cup {2}
    /\ UNCHANGED <<applied, effects, repeated>>

\* Exception or process death. Observe after rollback and session teardown.
\* The two sides of a lost commit acknowledgement are crashes before/after commit.
Abort(r) ==
    /\ r \in Active
    /\ pc' = [pc EXCEPT ![r] = "idle"]
    /\ UNCHANGED <<applied, effects, recorded, repeated>>

\* Externally serialized, successful transactional schema changes only.
\* The child downgrade reverses the effect and the hook clears its marker.
Downgrade ==
    /\ Active = {} /\ applied = 2
    /\ applied' = 1
    /\ recorded' = IF Fault = "staleMarker" THEN recorded ELSE recorded \ {2}
    /\ effects' = effects \ {2}
    /\ repeated' = FALSE
    /\ UNCHANGED pc

Upgrade ==
    /\ Active = {} /\ applied = 1
    /\ applied' = 2
    /\ UNCHANGED <<pc, effects, recorded, repeated>>

Next ==
    \/ \E r \in Runners :
       \/ Acquire(r)
       \/ SelectStep(r)
       \/ WriteParent(r)
       \/ ReplaceTransaction(r)
       \/ RecordParent(r)
       \/ CommitParent(r)
       \/ AutocommitChild(r)
       \/ RecordChild(r)
       \/ CommitChild(r)
       \/ Abort(r)
    \/ Downgrade
    \/ Upgrade

Exclusive == Cardinality(Active) <= 1
CurrentHistory == recorded \subseteq Steps
\* Also reject staging an orphan marker. Cleanup may roll it back, but a
\* completion observer could already have seen a false success.
MarkerHasEffect ==
    /\ recorded \subseteq effects
    /\ \A r \in Runners : pc[r] # "orphan"
OnlyPending == \A r \in Runners :
    /\ (pc[r] = "parent" => 1 \notin recorded)
    /\ (pc[r] = "child" => 2 \notin recorded)
TransactionalPair == 1 \in effects => 1 \in recorded
ParentFirst == 2 \in effects => 1 \in recorded

\* Deliberately false witness. A retried autocommit step can run twice
\* and finish. Reaching this state guards against a vacuous recovery model.
NoCompletedReplay == ~(repeated /\ 2 \in recorded)
=============================================================================
