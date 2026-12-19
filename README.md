# Reply in 5

An assistant for talent managers: it sorts brand emails, pulls out the deal terms and drafts a reply for a person to approve.
Built for OVO Hack 48, track "Reply in 5 minutes".

**Status:** work in progress. The pipeline runs from the command line; the manager screen and accuracy test come next.

## How it works

1. **Claude** reads the email and reports signals and terms, each with a quote from the email.
2. **Code** checks that the quotes are real, and inspects domains, attachments and pay.
3. **Code** applies fixed rules: `deal`, `spam` or `scam`. Same evidence, same answer.
4. **Code** locks risky actions (sign in, open a file, pay, share bank details), even on a deal.
5. **Claude** drafts a reply. Drafts with numbers or links that are not in the email are flagged.
6. **A person** approves. The app cannot send email, open links or open files.

If a scam signal cannot be proven, the email goes to a person. It never becomes a deal.

## Run it

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt      # macOS/Linux: .venv/bin/pip
copy .env.example .env                              # then add your ANTHROPIC_API_KEY
.venv\Scripts\python -m triage data/samples.jsonl
.venv\Scripts\python -m pytest
```

## Data

All people, brands and emails are made up and use `.example` domains. `data/samples.jsonl` is a small demo set written by hand with AI help. It is not an accuracy test.

## Prepared before the event

Research and planning only, as notes: the warning signs, the rule order, test scenarios and the text prompt for generating synthetic emails. All code in this repository was written after the build window opened. See [AI_USAGE.md](AI_USAGE.md).
