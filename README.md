# Reply in 5

An assistant for talent managers: it sorts brand emails, pulls out the deal terms and drafts a reply for a person to approve.
Built for OVO Hack 48, track "Reply in 5 minutes".

**Try it online:** https://jahan9709.github.io/reply-in-5-Hellobrothers/ (made-up emails with saved results, no AI and no sign-in)

**Test result:** in test 4, 93 of 100 unseen synthetic emails were labelled correctly, and all 7 mistakes were marked for a person to check. Two rules changed after that test and are not scored yet. See [EVALUATION.md](EVALUATION.md).

## How it works

1. **The AI** (Gemini or Claude) reads the email and reports signals and terms, each with a quote from the email.
2. **Code** checks that the quotes are real, and inspects domains, attachments and pay.
3. **Code** applies fixed rules: `deal`, `spam` or `scam`. Same evidence, same answer.
4. **Code** locks risky actions (sign in, open a file, pay, share bank details), even on a deal.
5. **The manager** says yes or no to a deal. Nothing is written before that. Yes leads to go ahead, more info, negotiate pay or change the date, and **the AI** drafts that reply. It can also lead to a video meeting or a phone call, in fixed text. The manager types the pay or date, and the AI may not change it. No leads to a polite no or "maybe later", both fixed text. Drafts with numbers or links that are not in the email are flagged.
6. **A person** approves. The app cannot send email, open links or run files.

If a scam signal cannot be proven, the email goes to a person. It never becomes a deal.

## Run it

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt      # macOS/Linux: .venv/bin/pip
copy .env.example .env                              # then add ANTHROPIC_API_KEY or GEMINI_API_KEY
.venv\Scripts\python -m uvicorn triage.server:app    # then open http://localhost:8000
.venv\Scripts\python -m pytest
```

To run a file from the command line instead: `python -m triage data/samples.jsonl`

## The manager screen

- **Green** is ready to reply, **orange** needs a check first, **red** is a scam, **gray** is spam.
- In a narrow window it is just a small list, made to sit next to an email app. Click an email and a side panel opens with the reasons and the reply. **Show email** puts the email in the middle.
- Every decision shows the sentence that caused it. Click it to find it in the email.
- Locked actions open only after the manager records who they contacted. A contact copied from the same email is refused.
- **Start** makes a new practice email arrive every 8 seconds until **Stop**. Open the page with `?demo` for a **Start over** button that resets everything.
- **Earlier messages** can be added to a new email. They matter: a passport request from a stranger is a scam, but in a real conversation it is locked and checked first.
- Several unanswered emails from one sender are shown as **one conversation**. Each message in it has its own **Reply to this one** button, and the answer appears in the conversation.
- **Remind me later** puts an email aside and brings it back to the top at the chosen time.
- **Video meeting** and **Phone call** propose a time and share a link or number, or ask for theirs. No AI writes these, so the time, link and number stay exact. They are not shared while something is locked. The proposed time can be saved as a calendar file.
- **Said no** keeps every refusal. When that sender writes again, the old offer and the refusal are shown above the new email.
- **Conversations continue.** When a sender we said yes to writes again, the email stays a deal, the conversation so far is shown above it, and the reply picks up from there. The address must be exactly the same, and scam signs still win: a known sender can be hacked.
- **Original email file (.eml)** checks the most: the reply address, where each link really goes, hidden text, attachments and the SPF, DKIM and DMARC results. Typed-in text has none of that, so those checks are skipped. Try `data/files/Copperpan_original.eml`.
- **Check a file safely** takes the text and links out of a PDF, Word or text file in a separate process and reads them with the email. Programs, macros and scripts are flagged. Locked archives and pictures are reported as not checked, never as fine. Try it with `data/files/Nordlane_brief.pdf`.
- Approving copies the reply. Nothing is sent. Edits that add new numbers, links or contacts need a second confirmation.

## Gmail (optional)

**Connect Gmail** reads new emails from a real inbox. It asks for read-only permission and only reads conversations with the label `Reply in 5`, including the messages before and after the labelled one. Nothing is sent, changed or deleted.

1. In a Google Cloud project, switch on the Gmail API and create an OAuth client of the type "Desktop app". Add your address as a test user.
2. Save the downloaded file as `out/gmail_client.json`. The folder `out/` is never committed. The button appears.
3. In Gmail, make a label called `Reply in 5` and put it on the emails the assistant may read.

Use a separate account with made-up emails: what is read is also sent to the AI service.

## The online demo

`docs/` is the same screen without a server. `python -m triage.demo` builds it: the real code works out every decision and reply in advance from the saved results. It cannot read new emails or connect to Gmail.

## Which AI reads the emails

New emails are read by Google Gemini when `GEMINI_API_KEY` is in `.env`. Without it, Claude is used with `ANTHROPIC_API_KEY`. Gemini has a free tier, but Google may use what is sent there, so use made-up emails only. If one free model is busy, the next one is tried. The rules, locks and checks are the same code for both. **All scores in EVALUATION.md are Claude's. Gemini has not been scored.**

## Without an API key

The app opens and the demo works without a key or credit. The sample and practice emails come with the results Claude gave in earlier runs (`data/saved_results.jsonl`), and the screen says so. The practice results are from test 4, mistakes included.

- **Needs an AI:** reading an email you add yourself, and writing a tailored reply. A new email is shown as "could not be read", never as safe or spam.
- **Works without it:** the rules, locks, approvals, file inspection, and a check for account sign-in requests hidden in a file. Deals get a basic reply written without AI that only asks for missing terms.

## Arena output

[arena/answers.json](arena/answers.json) holds the unedited answers to the 100 emails of test 4. No official Arena inputs or format were available, so the format is our own. See [arena/README.md](arena/README.md).

## Data

All people, brands and emails are made up and use `.example` domains. `data/samples.jsonl` is a small demo set written by hand with AI help. It is not an accuracy test.

## Prepared before the event

Research and planning only, as notes: the warning signs, the rule order, test scenarios and the text prompt for generating synthetic emails. All code in this repository was written after the build window opened. See [AI_USAGE.md](AI_USAGE.md).
