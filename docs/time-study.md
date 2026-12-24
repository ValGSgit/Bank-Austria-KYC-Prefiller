# Measuring the time saved

Nobody has measured this with bank staff yet. The business case needs a real number, so this is how to get one in an hour.

## Tool

The demo page has a tab "Time it" (`npm run build:demo`). It times the same eight fields twice, once typed by hand and once pre-filled, for two different made-up customers, and counts wrong values. The order is random so that practice does not favour one side. Results stay on the device and can be copied as a table.

## Who and how

1. At least five people who fill in KYC forms today. Ten is better.
2. One practice run each, not counted. Then three counted runs.
3. Same kind of screen and keyboard as at work. No help, no interruptions.
4. Note for each run: role, years of experience, and anything that confused them.

## What to report

- Median time by hand and pre-filled, and the range. Not the average: one phone call would distort it.
- Wrong values on both sides. Faster but less accurate is not a success.
- What the test leaves out: collecting documents, asking the customer, entering data in other systems.

Annual saving = (median by hand − median pre-filled) × forms per year. The bank has to supply the number of forms and a typical case for comparison.

## Before relying on it

The documents here are made up and tidy. Repeat the study with the bank's own form and anonymised documents once they are available.
