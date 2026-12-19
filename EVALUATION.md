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
