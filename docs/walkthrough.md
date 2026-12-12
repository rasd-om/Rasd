# A guided tour

Thirty minutes, in the order that makes the ideas land. Sign in at **http://localhost:8080**. Every
account uses the password `scripts/setup.sh` printed; if you have lost it, run `grep
RASD_BOOTSTRAP_PASSWORD .env` in the project folder.

Use the **globe button** in the top bar at any point to switch between العربية and English. The
whole interface mirrors.

---

## 1. Command center — sign in as `manager1`

The first thing to notice is the amber bar across the top: **this is a synthetic environment**. It
never goes away, so nobody can mistake generated data for a real customer.

Four figures matter:

- **50,000 customers analysed**
- **~1,400 need human review** — about 3%
- **~4,000 need verification** — information is missing, not suspicious
- **~44,500 monitor** — nothing to do

That split is the whole argument. A conventional system would push far more at the compliance team,
and most of it would be information gaps rather than risk. RASD separates "ask the branch a
question" from "open an investigation", because they cost very different amounts.

Below, the charts break down routing, case status and alert categories. The line under the routing
chart is deliberate: *scores rank evidence for human review. They are not findings of wrongdoing.*

## 2. Cases — see the queue

Click **Cases**. Sorted by SLA deadline, so the most urgent sits at the top. Each row carries a
priority with **both an icon and a word** — risk is never communicated by colour alone, which
matters for colour-blind analysts and for printing.

Open the first case.

## 3. Inside a case — the evidence, not just a score

This is the screen an analyst lives in. Note what it does **not** do: it does not say "this customer
is suspicious, score 85". It says *which* agent found *what*, and lets you click through to the
record underneath.

- **Current assessment** — the score, the data-quality score, how sufficient the evidence is, and
  the recommended next action
- **A1 Identity / A2 Relationship & network / A3 Adaptive behaviour** — each lists its findings, or
  says plainly that it found nothing
- Every finding carries **evidence chips**. Click one: you get the source table, the record id, when
  it was observed and whether it has been verified

The buttons at the top are the only actions *you* are allowed to take right now. A manager sees
Triage and Assign; the assigned analyst sees Start review. Nothing is shown greyed-out or fake.

## 4. Behaviour — the idea the whole product rests on

Open the customer from the case, then the **Behaviour** tab. Find a business like *Al Shidi Green
Foods*, and you will see something like this:

> Eleven months of steady activity around 80,000–90,000 OMR. Then November: **810,120**.
>
> The agent reports: *Unexplained deviation from own baseline* — `ratio: 9.36`, `z: 55.73`,
> `expected: 86,561`, `months: 12`, `seasonal adjusted: true`.

Three things are happening there:

1. **The comparison is to this customer's own history**, not a fixed threshold. A 500,000 OMR month
   is unremarkable for a large importer and extraordinary for this one. A threshold cannot tell
   those apart; a baseline can.
2. **It is seasonally adjusted.** Date farming and tourism have predictable annual swings. The
   engine divides them out using peer data from the same industry, so a normal harvest peak does not
   generate an alert.
3. **It is explainable.** Every number that drove the decision is on screen.

Now the important half. If that customer had a **verified context event** on file — a declared
property sale, a confirmed new contract — the same spike would be reported as *deviation explained
by verified context* and routed to monitor instead. Verified facts suppress alerts. That is why the
branch workflow exists.

## 5. Relationships — the network

The **Relationships** tab draws ownership links, payment counterparties, trade partners and identity
candidates around the customer. Click any node or edge for the detail behind it.

Dashed lines mean **unverified**. An ownership edge with no percentage is drawn as *unknown* rather
than assumed — the system distinguishes "we know this is 40%" from "we do not know", and treats the
second as a data-quality problem rather than silently guessing.

## 6. The branch officer — sign out, sign in as `branch1`

This is the most important two minutes of the tour.

The entire left-hand navigation is **one item**: the branch inbox. No customers, no cases, no
alerts, no scores. Open a request and you see the customer's name and ID, the specific fields being
asked about, and the instructions. Nothing else exists for this user.

That is not the interface hiding things. The server refuses to send them — the response contains
exactly ten fields, and a test asserts that by comparing the exact key set. A branch officer
confirming a source of funds has no business knowing a case is open.

Answer one request. It goes back to the analyst for review — and the person who answers can never be
the person who approves.

## 7. Audit log — sign in as `auditor1`

Again, **one item** in the navigation. An auditor reads the record; they do not work cases.

Every significant action is here: who, what, when, from which address, with the reason they typed.
Filter by `pii.reveal` to see every time someone looked at an unmasked identifier, and why.

Now press **Verify chain integrity**. Each entry is hash-chained to the one before it, so altering
or deleting a past entry breaks the chain and the check reports exactly where. The database refuses
`UPDATE` and `DELETE` on this table outright — that is enforced by PostgreSQL, not by application
code that could be bypassed.

## 8. Simulation lab — sign in as `simop1`

Press **Run benchmark**. It scores RASD against a documented baseline rule set on a held-out test
split the thresholds were never tuned against.

Read the amber disclaimer before the numbers, and
[benchmark-report.md](benchmark-report.md) after them. The generator and the detection rules were
written by the same hand, so these figures measure whether the engine finds the scenarios it was
designed to find. They are an implementation check, not evidence of real-world performance.

---

## What to look for if you are evaluating this seriously

| Question | Where to look |
| --- | --- |
| Can it explain a decision months later? | Any case → evidence chips → each has a source record and a policy version |
| Can an analyst be overruled safely? | Propose a closure as `analyst1`, then try to approve it as the same user |
| What happens when data is missing? | Quality center — 4,500 open issues, each with an owner and a due date |
| Can thresholds be changed safely? | Policies → propose a change → the replay shows exactly which customers would move, before anyone approves |
| What does it refuse to do? | `docs/known-issues.md` and `docs/security-limitations.md` |
