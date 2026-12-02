# LabGPT reasoning experiment

A standalone oTree 6.0.15 project based on `../main.tex`. The project implements 25 reasoning questions, four session configurations, prerecorded AI responses, questionnaires, payments, and event exports.

## Run locally

From PowerShell in this folder, the prepared environment can be used directly:

```powershell
.\.venv\Scripts\python.exe run.py devserver 8765
```

Open **http://localhost:8765/** and select **LabGPT — Normal** (mixed-access baseline), **LabGPT — Baseline (no AI only)**, **LabGPT — Time pressure**, or **LabGPT — Tournament**. The tournament demo creates 18 participant links. Each other demo creates six. Open separate links to inspect different assignments in the mixed-access sessions. The first five questions are answered independently in every session. Tournament results appear once all remaining active participants finish.

For a fresh installation:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py devserver 8765
```

If using a shared system oTree installation, activate the environment before running the development reloader, or use `.\.venv\Scripts\python.exe run.py devserver_inner 8765` to run without the reloader. The latter uses the selected interpreter directly. Port 8765 is used because port 8000 was unavailable on the implementation machine.

For actual data collection, create a session through the oTree **Sessions** screen instead of using temporary demonstration links. Use oTree's production server for collection; automatic submission while a participant is disconnected is a production-server feature. This project has not been deployed.

## Session settings

Edit `SESSION_CONFIG_DEFAULTS` in `settings.py`, or override values in a particular session configuration before creating a session. These are **pilot defaults, not calibrated research parameters**:

| Setting | Default | Meaning |
|---|---:|---|
| `question_seconds` | 75 | Limit for each of all 25 questions in time-pressure sessions |
| `reward` | £2.50 | Reward for each selected correct answer |
| `ai_cost` | £0.25 | Charge for Ask or Delegate only if that question is one of the three payment selections |
| `pool_cost` | £0.50 | Charge to restrict the third draw to one pool |
| `participation_fee` | £5.00 | Participation payment |
| `endowment` | £2.00 | Additional endowment covering charges |
| `belief_max` | £2.00 | Maximum bonus for one randomly selected final accuracy estimate |

| Session configuration | Assignment and task |
|---|---|
| Normal (`normal`) | Untimed mixed-access baseline. Roughly one third each receive no AI, a positive AI start, or a negative AI start. |
| Baseline (no AI only) (`baseline_no_ai`) | Everyone follows the untimed no-AI flow. Use this pilot to measure question timing and accuracy. |
| Time pressure (`time_pressure`) | The same assignment as Normal, with a countdown on every question. |
| Tournament (`tournament`) | Untimed questions and rank-based rewards. Allocation depends on session size. |

Normal, time pressure, and tournaments with at least 18 participants split assignments into exact thirds when possible. When the session size is uneven, the three counts differ by at most one. For the calibration pilot, filter custom trial rows by `session_treatment = baseline_no_ai`. Use `correct` for accuracy and `ended_at - opened_at` for question-page duration.

Each AI participant independently draws reliability 40%, 60%, or 80% with equal probability, fixed for all three main blocks. Each five-question block has respectively 2, 3, or 4 correct potential AI answers. The six fixed 15-position patterns are defined in `labgpt/domain.py` and were drawn using `python scripts/draw_ai_patterns.py --seed 99`: for 40% and 60% the first two answers are both correct in good-start or both incorrect in bad-start; for 80% the first is correct or incorrect, respectively. Later block patterns are shared between starts at the same reliability. Patterns apply by position in the randomly ordered blocks, including questions on which AI is not used. Assignment, reliability, block order, and sequence are saved at session creation and do not change on refresh. Existing sessions retain their saved sequences; create a new session for the new patterns. The endowment must cover `3 * ai_cost + pool_cost`; the default remains £2.00.

### Tournament allocation and ranking

New tournament sessions require at least **12 participants**. For 12–17 participants, randomly assign exactly six to no AI and everyone else to AI. Split the AI participants evenly between positive and negative starts, randomly choosing which sequence gets the extra participant when the AI group is odd. For example, 12 participants split 6/3/3, 17 split 6/5/6 or 6/6/5, and 18 split 6/6/6 across no AI, positive start, and negative start.

At session creation, sample five distinct competitors for each participant from others in the same session with the same AI access. Positive and negative starts share the AI-access pool. Competitor lists are fixed and may overlap. At 12 participants, each participant competes against all five others in their access condition. Competition instructions appear only in tournaments and describe the five competitors. Only the AI-access instructions mention that those competitors also have LabGPT access.

Within each participant's comparison group, total correct answers across all 25 questions determine rank. The saved random tie order breaks ties. Ranks 1–3 qualify in a full group of six. After a withdrawal, remove the withdrawn competitor from each affected group and round its winning half up. A participant whose five competitors all withdraw qualifies at rank 1.

For a permanent withdrawal, open the session **Report** tab, enter the reason next to the participant code/label, tick **Permanent withdrawal**, and select **Mark withdrawn**. Temporary disconnections stay active: reopen the same participant link to resume. Withdrawn participants cannot continue submitting responses and never enter the ranking or its denominator.

When all remaining active participants finish, the waiting pages advance automatically. A withdrawal can trigger immediate finalization. The final membership, scores, ranking, winner count and payments then lock; later withdrawals cannot change them. Withdrawal is irreversible within the app. The **Payments** tab flags excluded participants as `withdrawn — manual payment decision`, displays no automatic total for them, and excludes them from automatic payment summaries. Arrange their payment separately; the flag is not an instruction to pay zero. Standard oTree exports still contain raw numeric payoff fields, so use `payment_status` and `total_payment` from the custom export for a payment list.

Withdrawal timestamps, reasons and actor identifiers are recorded in participant vars and events. Custom payment exports include `withdrawal`, `payment_status`, `total_payment`, `tournament_policy` and the frozen `tournament_finalization` snapshot. Tournament exports record the `same-access-v1` policy, each participant's original `tournament_competitor_ids`, and each active participant's remaining competitors, ranking, and cutoff in the snapshot. Start a new tournament if the session was created before competitor matching was introduced. Protect researcher controls with oTree admin authentication (`OTREE_AUTH_LEVEL=STUDY` and an admin password) for live sessions. The local development server uses the same access policy as the other admin pages.

## Participant flow and payments

1. An untimed seat-number screen accepts whole numbers from 1 to 32, followed by untimed treatment-specific instructions.
2. Five opening questions without AI.
3. Three randomly ordered five-question main blocks, preserving difficulty order within blocks. All treatments see an untimed block-end screen after each five questions. After question 20 only, AI participants estimate the number of correct LabGPT answers across all 15 main questions (0–15), including questions where they did not use it.
4. Five closing questions without AI.
5. A final block-end screen, then estimates of own correct answers with their bonus explained immediately before the inputs, followed by the questionnaire.
6. Optional choice of pool for the third paid question, when both remaining pools are nonempty; the pool definitions and fee are explained on that screen.
7. Tournament synchronization where applicable, then results and the full payment breakdown.

Questions start concealed. The A-D letters can be selected and submitted immediately, without revealing the question. Showing the question fills in its text and the option text while preserving any selected letter. Asking and delegating can be done before revealing it. Asking shows the heading “The correct answer: [letter]” and a progressively fading word animation. Delegation opens a Yes/Cancel confirmation; only Yes submits the prerecorded answer. Its AI fee is charged only if the question is selected for payment. Cancel or Escape leaves the question unchanged. Ask and Delegate are mutually exclusive on a question. The displayed answer is not automatically selected after asking.

Finish active sessions before deploying the seat-number screen, then create fresh sessions. The **Payments** tab lists the seat number alongside each payout. The wide export includes `participant.seat_number`, and the custom `payment` rows include `seat_number` in `data_json`. Historical sessions without a recorded seat have a blank or null value. Historical consent records remain available in exports and withdrawal handling.

The browser animation uses a 300 ms thinking period, 70 ms per word, and 140 ms fades. A submitted answer does not wait for the animation. Reduced-motion users still receive words progressively at the same pace, but without opacity fades or a blinking cursor. A completed response reappears immediately on refresh; refreshing a partly displayed response restarts that response's visual animation without repeating the charge. No external AI service or API key is involved.

The time-pressure deadline starts when each question page first opens, before any click, and equals `opened_at + question_seconds`. A single `clock_start` event records `trigger="question_open"` and the saved deadline. Show question, Ask, Delegate, letter selection, and refresh never extend it. All five block-end screens are untimed. The screens after questions 5, 10, 15, and 20 warn that continuing starts the next question’s countdown. In AI conditions, only the screens after questions 5, 10, and 15 announce LabGPT availability for the next block. At timeout the last selection received by the server before the deadline is used; otherwise the question is unanswered and incorrect. Normal and tournament question pages have no visible time counter. Server timestamps are still recorded in every treatment. Questionnaire and instruction pages are untimed, with entry and submission timestamps recorded.

The first two paid questions are drawn uniformly without replacement from all 25 and saved when the questionnaire is submitted. In both baselines and time pressure, each selected correct answer earns `reward`. Tournament top-half participants earn `2 * reward` for each selected correct answer. Participants outside the top half earn zero for these two questions.

The third selected question is different from both earlier selections and pays `reward` if correct, regardless of tournament rank. The AI fee applies once to each of the three selected questions on which Ask or Delegate was used. Unselected questions incur no AI fee. The fee applies even when a selected answer is incorrect or a tournament participant earns zero. The results ledger reports only these selected-question AI charges. Any Ask or Delegate puts that question in the AI pool, even when the participant rejects the advice. All other questions belong to the self pool. The pool-choice fee is charged only for choosing a pool when both remaining pools are nonempty; an unrestricted draw or an automatic single-pool draw is free.

Initial instructions explain question rewards, task mechanics, timing, and conditional AI fees; they do not explain own-performance belief bonuses or pool choice.

Own-performance estimates refer to **AI availability**, not actual use: AI participants give counts out of 15 and 10; no-AI participants give one count out of 25. One eligible estimate is selected uniformly for the quadratic reward `belief_max * (1 - ((estimate - actual) / n) ** 2)`, rounded to pennies. The single estimate of correct LabGPT answers across the 15 main questions and questionnaire responses are unpaid. All payment draws are saved; refreshing results does not redraw them or change payment.

## Content and exports

`labgpt/questions.json` is the runtime bank. It includes stable IDs, answer keys, response provenance, and per-question correction notes. `CONTENT_NOTES.md` explains the substantive corrections and lists the answer keys. If regenerating the bank, run `python scripts/build_question_bank.py` and review the resulting JSON; this script reads but does not edit `../main.tex`.

Use oTree's **Data** page for standard participant, round, and page-time exports. The app's custom export has three record types:

- `trial`: one row per question, with treatment, order, AI correctness/action, answers, scoring, deadlines, and timestamps.
- `event`: timestamped page entry/submission, reveal, answer changes, Ask/Delegate, response-display starts/completions, draws, and finalization. Client display events are server-receipt times and may be missing if navigation interrupts delivery.
- `payment`: final beliefs, questionnaire answers, selected rounds, charges, bonus, tournament rank, total payoff, configuration, random allocation seed, tie order, and source hash. oTree's participant total adds the participation fee to app payoff.

`condition` and `environment` are repeated on every round. The custom trial export includes `ai_reliability` (40, 60, or 80; null for no-AI participants and historical sessions). `ai_sequence` contains all 15 potential AI correctness values, whether or not consulted; no-AI participants have an empty sequence. `ai_correct` on unavailable rounds is false and must be interpreted together with `ai_available`. Correct-answer keys, full response variants, and assignment sequences remain on the server. Participant debug panels are omitted even in development mode.

## Validation

Answer-option text is independently shuffled for each participant and each of the 25 questions at session creation. Displayed labels remain A-D. The saved `option_orders` mapping in participant design data lists source-bank letters in displayed order. Scoring, Ask and Delegate answers, and letter references in prerecorded explanations all use this mapping. Custom trial exports include `option_order`, the displayed `correct_answer`, and `source_correct_answer`. Refreshes never redraw options. Sessions created before this change retain their original fixed order; create a new session to use randomization.

Competition items use integer sliders from 1 (strongly disagree) to 7 (strongly agree); stress uses 0 (no stress) to 10 (extreme stress). Each starts with no visible handle and no submitted value until interaction. Values retain the existing export fields and server-side bounds. The optional gender description is shown only when Self-describe is selected. Questionnaire presentation is in `labgpt/Questionnaire.html` and `_static/labgpt/questionnaire.js`.

Install test tools, then run:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe run.py test normal 6
.\.venv\Scripts\python.exe run.py test baseline_no_ai 6
.\.venv\Scripts\python.exe run.py test time_pressure 6 --export artifacts\bot_time_pressure
.\.venv\Scripts\python.exe run.py test tournament 12 --export artifacts\bot_tournament_12
.\.venv\Scripts\python.exe run.py test tournament 18 --export artifacts\bot_tournament
```

For browser checks, keep the server running and use a second terminal:

```powershell
.\.venv\Scripts\python.exe scripts\browser_check.py
.\.venv\Scripts\python.exe scripts\browser_timeout_check.py
.\.venv\Scripts\python.exe scripts\check_export.py artifacts\bot_time_pressure\labgpt_custom.csv
```

The browser suite uses installed Google Chrome in headless mode, creates separate demonstration sessions, and questions full participant flows, asks, delegation before reveal, duplicate requests, refresh recovery, desktop/mobile screenshots, reduced motion, and tournament release. Outputs are placed in ignored `artifacts/`. The oTree bot suite additionally tests blank and selected-answer timeouts, timeout during response display, no-AI access restrictions, payment idempotence, and charging exactly once.

The separate browser timeout check creates a three-person test session through the local admin interface, overriding its question limit to five seconds without changing the default configuration. It verifies actual countdown submissions and refresh behavior, then stops after question 6. This intentionally unfinished session and other demonstration data are test records. The export checker independently reconstructs every payment component from a completed custom CSV.

See `VERIFICATION.md` for the completed implementation checks.

The questionnaire consists of pilot items, not a validated psychometric instrument. Missing AI explanations were drafted for this implementation; the intended correct and deliberately incorrect variants are identified in the researcher-facing bank only.

### Wording and calibration update (17 October 2026)

The welcome and question-page brand header has been removed. Participant-facing terminology uses “question.” No-AI instructions avoid references to AI or LabGPT, including the performance-estimate instructions and results. The existing post-task questionnaire is unchanged, including its question about general AI-use frequency. AI-condition wording retains the researcher's welcome-page edits, apart from the requested clarifications. Requested responses have no close/hide control and remain displayed until submission or page timeout.

The maximum quadratic belief bonus is £2.00 and the pool-choice fee is £0.50. AI use costs £0.25 per selected question, and the endowment remains £2.00. Under the 20 October protocol the maximum possible charges are 3 × £0.25 + £0.50 = £1.25. Existing sessions retain their saved payment settings; create a new session to use the new defaults. Tournament instructions explicitly say that an incorrect selected answer pays nothing, even for a top-half participant; this was already the implemented payment rule.

For full browser checks using Microsoft Edge instead of Chrome, run `python scripts/browser_check.py --browser msedge` with the test dependencies installed. For the focused timer and assistant checks, set `$env:LABGPT_BROWSER = "msedge"` before running their scripts; they otherwise default to Firefox.

AI reliability is stored as `block_correct_estimate`, an integer from 0 to 15 collected only at round 20, in standard exports, custom trial rows, and submission events. Earlier sessions used the same field for counts out of five after rounds 10, 15, and 20; these historical values are not converted. The legacy `failure_rate` field retains earlier percentage responses; it is no longer collected and is not converted into the new measure.

For answers submitted without revealing the question, `revealed_at` remains 0. Use `ended_at - opened_at` for page-to-submission duration; calculate reveal-to-submission duration only when `revealed_at > 0`. Unrevealed selections and submissions use the same event records and scoring as revealed answers.

### Protocol version and existing data (20 October 2026)

New sessions save `protocol_version = "2026-10-20"` in session vars. Custom trial and payment payloads include that marker. Sessions without a marker export `"legacy"`; earlier exports without the key are also treated as legacy by the export checker. Ask/Delegate event payloads now use `fee_if_selected` instead of `charge`.

Use fresh sessions for this protocol. Existing records and finalized payoffs are preserved, and no database reset or schema migration is needed. In-progress older sessions should not be continued under the revised flow: the version marker identifies their creation protocol, rather than selecting an old implementation. Historical `block_correct_estimate` values retain their original five-question meaning.

Current verification artifacts are under `artifacts/protocol_20261020/`. Tests run against a separate project copy and database there, leaving the main `db.sqlite3` untouched.
