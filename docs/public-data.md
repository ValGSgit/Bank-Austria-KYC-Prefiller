# Accuracy on pictures made by others

Rules, sample documents and simulated wear all come from the same author. Numbers measured on them say little about real life. So the reading is also tested on public pictures that nobody in this project made.

## What was used

| Set | What it is | Licence | Used for |
| --- | --- | --- | --- |
| [DocXPand-25k](https://github.com/QuickSign/docxpand/releases), QuickSign | ID cards and passports in seven layouts, with invented people from invented countries, placed into real photos and scans | CC BY-NC-SA 4.0: **not for commercial use** | Reading names, dates and numbers |
| [SmartDoc 2015, challenge 1](https://github.com/jchazalon/smartdoc15-ch1-dataset/releases) | Real phone frames of paper pages on five tables | CC BY 4.0 | Finding the page in a photo |

Neither set is in this repository or in the product; no part of them was used to train anything. If the bank wants to repeat the first test as part of its own work, it has to check the licence.

Sets with real people's documents are not used, even where they can be downloaded. Two others were considered: MIDV-500 and MIDV-2020 could not be reached from the development environment. No public set of Austrian Meldezettel or payslips was found.

## How

Each set has a part for improving the code and a part that was opened **once, after the code was final**. Only the second counts.

```bash
python -m scripts.evaluate_public ids PATH/DocXPand-25k test 15
python -m scripts.evaluate_public pages PATH/frames test
```

## Reading ID documents, 23 Dec 2026

105 documents never used before, 15 of each layout. Name, date of birth, document number and expiry date, 340 values:

| Layout | Right, filled automatically | Right, person asked to check | Empty | Wrong, person warned | Wrong and not flagged |
| --- | --- | --- | --- | --- | --- |
| ID card, German style | 44.7% | 27.7% | 4.3% | 23.4% | 0.0% |
| ID card, English style | 47.2% | 30.2% | 13.2% | 9.4% | 0.0% |
| ID card, French style | 56.4% | 41.0% | 0.0% | 2.6% | 0.0% |
| ID card, Spanish style | 48.1% | 32.7% | 5.8% | 13.5% | 0.0% |
| Passport, French style | 59.6% | 23.1% | 7.7% | 9.6% | 0.0% |
| Passport, Portuguese style | 66.7% | 23.5% | 0.0% | 9.8% | 0.0% |
| Passport, Dutch style | 52.2% | 23.9% | 13.0% | 10.9% | 0.0% |
| **All** | **53.5%** | **28.5%** | **6.5%** | **11.5%** | **0.0%** |

The part used for improving gave 81% right (98 documents), the unseen part 82%, so the rules were not fitted to the examples.

### By field

The same run, split by field. (Repeated on 25 Dec 2026 to get this split. The reading had not changed, and neither did the totals.)

| Field | Values | Right, filled automatically | Right, person asked to check | Empty | Wrong, person warned | Wrong and not flagged |
| --- | --- | --- | --- | --- | --- | --- |
| Name | 105 | 0.0% | 66.7% | 5.7% | 27.6% | 0.0% |
| Date of birth | 68 | 89.7% | 5.9% | 4.4% | 0.0% | 0.0% |
| Document number | 105 | 65.7% | 16.2% | 8.6% | 9.5% | 0.0% |
| Expiry date | 62 | 83.9% | 9.7% | 6.5% | 0.0% | 0.0% |

Dates are safe: check digits prove them. Names from other countries are never filled in without a check, on purpose, and are the field to improve first.

In 65 more cases the document contradicts itself: its coded lines have day and month of a date swapped, a flaw of the set. All 65 were flagged.

Most wrong values are a lost accent in a name, or the letter O read as zero in a document number.

**What "0 of 340" means:** by the usual rule of thumb (three divided by the number of values), the true share can still be close to 1%. It is a good sign, not a guarantee.

### The same split for this project's own documents

`python -m scripts.measure_scans 10`, 25 Dec 2026: 80 made-up customers in eight kinds of files, from PDF to bad phone photo. Easier than real life, but the only numbers there are for addresses and employers.

| Field | Right, filled automatically | Right, person asked to check | Wrong or empty, person warned | Wrong and not flagged |
| --- | --- | --- | --- | --- |
| Name | 78.8% | 8.8% | 12.5% | 0.0% |
| Date of birth | 98.8% | 1.2% | 0.0% | 0.0% |
| Nationality | 98.8% | 0.0% | 1.2% | 0.0% |
| Document number | 96.2% | 1.2% | 2.5% | 0.0% |
| Expiry date | 96.2% | 3.8% | 0.0% | 0.0% |
| Address | 72.5% | 25.0% | 2.5% | 0.0% |
| Employer | 68.8% | 31.2% | 0.0% | 0.0% |
| Occupation | 68.8% | 31.2% | 0.0% | 0.0% |

Addresses, employers and occupations are mostly read correctly but often sent to a person, because they come from split boxes or letters. Real Meldezettel would show whether that caution can be reduced.

## Finding the page in a photo, 23 Dec 2026

120 frames of papers never used before. "Found" means that more than 90% of the area is right.

| Table | Page found | Wrong area | Left as it is |
| --- | --- | --- | --- |
| 1 | 91.7% | 0.0% | 8.3% |
| 2 | 95.8% | 0.0% | 4.2% |
| 3 | 100.0% | 0.0% | 0.0% |
| 4 | 58.3% | 4.2% | 37.5% |
| 5, cluttered with other papers | 0.0% | 25.0% | 70.8% |
| **All** | **69.2%** | **5.8%** | **24.2%** |

A photo that is left as it is can still be read, only less well. A wrong area is noticed later if text lies outside it, and then the whole photo is used. Advice for staff follows from this: photograph a document on an empty, darker surface.

## What this does not show

- The ID documents were made by computer and placed into photos. Real ones have laminate, holograms and reflections.
- There is nothing here about Meldezettel, payslips or letters.
- Only the bank's own (anonymised) samples can show how well its documents are read.
