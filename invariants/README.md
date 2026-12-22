# Invariants

A property of the product that always holds. One file per invariant, named by the property in
the form the checks use (`a_runs_record_holds_no_value_of_the_store.md`).

A file holds, in this order and nothing else: the statement in one sentence, who decided it and
when, its check by name and where the check runs, what a hit does, and what the check covers and
what it does not. A check that is a run on a trial machine adds, last, the records of its runs.

The operator decides an invariant. An agent reads them and works to them; where a change would
break one, or one seems wrong, it asks the operator and does not edit the file. What the code
does today is in the code and the pages under `doc/`; a file here says what must stay true.
