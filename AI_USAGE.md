# How AI was used

| Tool | Role |
| --- | --- |
| Claude Code (Opus 5.5) | Research, planning, and writing the code, tests and docs with me |
| Claude API (Opus 5.5) | Inside the app: finds signals and terms with quotes, drafts replies. All test scores are from it |
| Google Gemini API (free tier) | Optional replacement inside the app for new emails. Not scored |
| Adaption | Generates synthetic emails for testing. Its answers are suggestions that I check; a first batch of 20 had no spam and did not follow the signal codes |

## My decisions

- Chose the "Reply in 5 minutes" track.
- Asked for rules that are fixed and tested against many scenarios, because a wrong label is costly.
- Asked to think like a scammer first. That led to locking risky actions even when the label says "deal".
- Decided that asking for a passport or bank details is a scam from a stranger, but needs a check when there is a real earlier conversation.
- Tested it with my own emails and found that a "Samsung" offer from Gmail gave the wrong reason. A personal address now asks for a check, but is never a scam by itself.
- Pointed out that real companies also own similar addresses, so a similar address alone asks for a check and is not a scam.
- Asked for a way to check attachments, because a scam can hide inside a harmless-looking PDF.
- Brought a checklist written with another AI assistant. Five checks from it were missing and were added: reply address, real link address, shortened links, failed sender authentication, and "ignore the security warning".
- Focused the test emails on brand collaborations instead of general phishing.

## Reused code

None. Libraries are listed in `requirements.txt`.
