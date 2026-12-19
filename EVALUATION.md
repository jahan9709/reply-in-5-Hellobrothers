# Accuracy tests

## Test 1: new scams and spam, 19 December

- Code under test: commit `60a2f8f`, not changed after seeing these emails.
- Emails: 30 scams and 15 spam emails generated with Adaption. The spam was drawn at random from 983.
- One "spam" email carried an executable file, so its label was corrected to scam before scoring.
- Two emails contained their own answer ("Completion: ..."). That line was removed before scoring.
- No genuine deals yet, so this test says nothing about deals thrown away.

| Expected | Deal | Spam | Scam | Total |
| --- | --- | --- | --- | --- |
| Spam | 4 | 10 | 0 | 14 |
| Scam | 2 | 0 | 29 | 31 |

39 of 45 correct. 29 of 31 scams caught; the true miss rate could be up to 19% (95% limit).
All emails are synthetic. Performance on a real inbox has not been measured.

After this test the assistant was changed: it now flags two nearly identical domains in one email and emails that announce a new address.
Three of the four "spam" emails offer a commission or a free course for promotion. By our rules those are small deals, but the original labels and score above are kept.

## Test 2: new deals, 19 December

- Code under test: after the changes above. These emails had not been seen before scoring.
- Emails: 30 genuine offers from Adaption, written to look slightly risky (personal addresses, crypto, short deadlines).

| Expected | Deal | Spam | Scam | Total |
| --- | --- | --- | --- | --- |
| Deal | 28 | 2 | 0 | 30 |

28 of 30 kept. The true rate of lost deals could be up to 20% (95% limit). No deal was called a scam.
16 of 30 were sent to a person first, mostly for a personal address (8) or crypto pay (5). That is expected here, because the emails were made to look risky.

After this test: a thin offer from a named brand is now shown to a person, and an exchange without money counts as a collaboration.
All emails above are now known to us, so the next score needs new ones.

Later the same day, a similar address alone was changed from "scam" to "check first", and attachments can be checked. Rerunning the known emails kept 29 of 30 scams and 28 of 30 deals. These are not new test results.
