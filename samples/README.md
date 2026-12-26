# Sample proposals

Made-up PDFs only. The made-up test set is in `proposals/`, with the answers in `expected/`. See `proposals/READ_ME.txt`. Files about real events are never saved in Git, and PDFs anywhere else are blocked.

**Never use a real proposal**, also not Chip Mong, SSEAYP or YFE, unless the owner gave permission.

Include: complete, missing details, no amount, no money needed, packages, a package without a price, another ride app as a sponsor, too expensive, a small event (no warning), a city outside Cambodia, an event type that is not on our list, no parking or ages, a brand risk such as beer with students, a 12-month deal, a scanned PDF, a damaged PDF, a PDF that gives orders to the AI, and files that are not proposals.

**One sample must score 75: Night Run.** Mostly working professionals, ages 15 to 45 and over, limited parking, reach 9,000, rides 900, and booth, stage, logo and pickup point.

Put the correct answers in `expected/` as JSON with the same file name, in the `ProposalRead` shape.

## Is Jev right?
1. Two people read each PDF and choose approve, counter offer, ask for info or decline. **They do this before they see Jev's answer.**
2. If they disagree, they talk and choose one.
3. Write it in `expected/decisions.csv`: `file,person_1,person_2,agreed`.
4. Compare with Jev. Target: 8 of 10 the same.
