# Arena output

No official starter kit, Arena inputs or answer format were available to us by the deadline, so this is our own format. It is not an official Arena score.

`answers.json` holds the assistant's answers to 100 synthetic emails it had not seen before. The emails are in `../data/test_final.jsonl`.

- Claude (`claude-opus-5-5`) read the emails on 19 December 2026. The code under test was `d2b4ded`.
- The answers are not corrected: 93 labels are right and 7 are wrong. All 7 were marked `needs_review`. See `../EVALUATION.md`.
- Two rules were improved after that run, and new emails are now read by Gemini. Neither is reflected here.
- The test skipped reply drafting. `reply` is the fixed reply the app prepares without AI. It is `null` for scams and spam.

| Field | Meaning |
| --- | --- |
| `label` | `deal`, `spam` or `scam` |
| `needs_review`, `review_reasons` | whether a person should check it, and why |
| `evidence` | each warning sign with the exact quote from the email |
| `locked_actions` | what the manager must not do before checking the sender |
| `terms` | brand, pay, work, deadline, usage rights, exclusivity, payment terms. `null` if not stated |
| `reply` | reply for the manager to approve |

To write the file again: `python -m triage.arena`
