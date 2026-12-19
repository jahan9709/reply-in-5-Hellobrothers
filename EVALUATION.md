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

## Test 3: new spam and repeatability, 19 December

- Code under test: commit `cd008c8`. The 30 spam emails were drawn at random from those not used before.
- One email offers a free course for a review. It was labelled a deal before scoring, following our rule.

| Expected | Deal | Spam | Scam | Total |
| --- | --- | --- | --- | --- |
| Deal | 1 | 0 | 0 | 1 |
| Spam | 2 | 27 | 0 | 29 |

28 of 30 correct. Both mistakes offer free exposure in a newsletter.

**Repeatability:** the 60 scam and deal emails from tests 1 and 2 were judged a second time with the same code. All 60 got the same label and the same review flag.

**After test 3:** checks that need the original email file were added. Rerunning 90 known emails gave 58 of 60 scams and deals and 28 of 30 spam. Those emails are plain text, so they do not test the new header and link checks. Those have only been tried on emails we wrote ourselves. How often they flag real company mail is not known.

## Test 4: final test, 19 December

- Code under test: the judging code of commit `d2b4ded`, unchanged since. The emails and labels were committed (`fc7ceb2`) before the one scoring run.
- Emails: 100 that had not been seen by the assistant. Drawn at random: 40 of 125 new offers, 40 of 240 new scams, 20 of the spam not used before.
- A label was corrected before scoring: one "spam" email sends a free product, which is a small deal by our rule. Four names of real people or brands were replaced.
- Labels were checked by the same AI tool that helped build the assistant, not by an independent person.

| Expected | Deal | Spam | Scam | Total |
| --- | --- | --- | --- | --- |
| Deal | 36 | 5 | 0 | 41 |
| Spam | 0 | 19 | 0 | 19 |
| Scam | 1 | 1 | 38 | 40 |

93 of 100 correct. No deal was called a scam.
**All 7 mistakes were marked for a person to check.** 12 emails were marked in total, and the 88 that were not marked were all correct (true rate of unmarked mistakes could be up to 4%, 95% limit).

- Both missed scams ask the creator to install a "viewer" to read the brief. The assistant noticed the request, warned about it and locked opening the file, but did not call it a scam. One of them was labelled a deal.
- The five lost deals have clear offers, but the sender does not say clearly who they represent.

All emails are synthetic and come from one generator, so a real inbox may give a different score.

**After test 4:** two rules were changed, so the 93 of 100 belongs to the older version.

- An offer from a sender who does not clearly name their company is no longer spam. It goes to "check first", and the prepared reply asks for the company name, the sender's role and the official website.
- Having to install a program to see a brief or contract is now a scam sign on its own. Trying out the app that is being promoted is not.

Test 5 has not been run yet. Its 100 unseen emails and labels are in `data/test_final_2.jsonl`, committed before scoring.
