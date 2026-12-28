# Technical test

**Status: 미측정 (not measured).** The tools work with made-up data. No real clip has been scored.

## What is counted

Set A has 40 clips with one step deleted from the manual and 20 clips with a complete manual. Every method gets the same clips and manuals.

- **Action hit:** a question asks about the deleted action, with the right object and condition.
- **Hit with evidence:** the hit also gives a time at which the video shows the action. The text-only method has no video, so this does not apply to it.
- **Needless question:** an action asked about although the manual already covers it. Two actions in one question count as two.
- A failed call is never counted as "no question". It must be repeated before there is a decision.
- "Nothing visible" is an answer, so it is scored as asking nothing. The report shows how often it happened.

## Pass marks

One method must meet all three:

1. at least 28 of 40 hits with evidence
2. at least 6 more action hits than the text-only method
3. at most 20 needless questions over the 20 complete manuals

The first matching line decides:

| Result | Decision |
|---|---|
| S and D both have fewer than 28 hits with evidence | `switch_project` |
| Only one method passes | that method |
| Both pass and D has at least 4 more hits with evidence | `D` |
| Both pass otherwise | `S` |
| None passes, but one has 28 or more | `retest_once` with set B |

If no method passes the second test either, the decision is `switch_project`. The test stops early only when both methods have 13 misses, because 28 is then out of reach. Until every case is judged, the decision is `미측정`.

## Rules that keep the test fair

- One original recording belongs to one set only. Another camera angle of it counts as the same recording.
- Set B is chosen and sealed before set A is scored. Its clips are not opened or edited before a retest.
- Only a visible action that no other step names is deleted. Waiting and heating are never deleted.
- A draft made by a tool is not used until a person confirms it.
- Prompts, rules, model and answers may not change during a test. The program refuses to mix results.
- The person who judges does not see which method asked. Times are shown only after all actions are judged, because the text-only method has none.
- Results are also shown for each dataset.

## Steps

Run these from the repository root. Clips and answers stay in `data/bench`, which git ignores.

| Step | Command after `uv run --project evals python -m evals.bench` |
|---|---|
| Try everything with made-up data | `mock` |
| Choose CaptainCook4D clips and write drafts | `select-cc4d <complete_step_annotations.json>` |
| Cut the clips | `cut <folder>`, with the originals in `<folder>/<dataset>/` |
| Confirm every answer | `annotate` |
| See what is missing | `check` |
| See the highest cost, without sending anything | `run` |
| Send the next 20 cases | `run --approve-cost` |
| Judge the questions | `judge` |
| See the counts and the decision | `report` |

`select-cc4d --deleted 20 --normal 10` leaves room for a second dataset, which is added by hand to `manifest.json`. Before a run, a person reads the terms of each dataset and sets `external_inference_ok` in that file.

## Datasets

| Dataset | License | State |
|---|---|---|
| CaptainCook4D | Apache-2.0 on the project page | Annotations read. 123 recordings have a usable clip of two minutes or less. Videos not downloaded |
| IMPACT | CC BY-NC-SA 4.0 | Undecided. Use of its clips in this contest has not been confirmed |

Selection aims for a random position, but the deleted step always has a step before and after it.
