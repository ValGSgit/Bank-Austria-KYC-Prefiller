# Roadmap

Four phases. What is marked **bank** needs people, documents or systems of the bank and cannot be done from here.

## Phase 1: measure with real conditions

| Step | State |
| --- | --- |
| Test with representative, anonymised Austrian documents | **bank**. Until then: public pictures and made-up documents ([accuracy](public-data.md)) |
| Measure the time with employees | **bank**. Method and tool are ready ([time study](time-study.md)) |
| Private or company customers? | **bank**. Only private customers are covered |

## Phase 2: improve extraction

| Step | State |
| --- | --- |
| Accuracy per field | Done ([results](public-data.md#by-field)); shows where to work next |
| Accents in names, letters and digits that look alike in numbers | Open. The largest group of wrong values |
| Addresses put together from several boxes | Read, but always sent to a person. Can be relaxed once real Meldezettel show how reliable it is |
| Documents in other languages | Passport labels in several EU languages; other documents only in German |
| A larger test set | Open. The bank's anonymised documents first |

## Phase 3: fit into the bank

| Step | State |
| --- | --- |
| Single sign-on | Built and tested with a certified server; **bank**: connect the real one |
| Roles | Reviewer, approver, auditor; four-eyes rule can be switched on. **bank**: decide |
| Deletion | Built; **bank**: set the periods |
| Virus scan | Built, tested with ClamAV and ICAP; **bank**: connect the real scanner |
| The bank's questionnaire | Import tool is ready; **bank**: send the form |
| Existing KYC workflow | Open. A REST API exists; the target (workflow tool, Power Automate) has to be chosen first |

## Phase 4: ready for production

| Step | State |
| --- | --- |
| Reader in its own container | Built and tested: no network, no key, limited memory and processor |
| Checkpoints of the audit log outside the application | Built and tested; **bank**: collect them in its log system |
| Backup and restore | Scripts and a drill are ready ([operations](operations.md#backup-and-restore)); **bank**: do the drill in its environment |
| Penetration test and security review | **bank**, or a company it chooses. [Prepared](security-review.md) |
| KYC reporting | The other half of the bank's KYC topic; the audit log already holds the data |
