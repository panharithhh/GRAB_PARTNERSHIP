GRAB TEST SET
26 December 2026. 198 PDFs of 66 cases. Each case is in English, Khmer, and Khmer + English.

FOLDERS
The first folder is the language, or real_events. The second folder is the label: what the app should do.

  send_to_staff     The bot has every detail, so staff get the request.
  ask_for_details   The bot must ask the organizer first.
  say_no            Not a proposal, a long deal, or many events.
  bad_file          The PDF is damaged. The bot asks for a new file.

ANSWERS
  expected/labels.csv   One line for each PDF: label, score, cost, fair or not, warnings, missing details, common mistakes.
  expected/*.json       The facts of each PDF in the ProposalRead shape, with the same file name.
  The damaged PDFs have no JSON, because the read must fail.

HOW TO TEST
1. Start with run_first = yes in labels.csv. That is 73 PDFs.
   To find one kind of file, look in the column tag, for example "asks too much" or "brand risk".
2. Send one PDF at a time. Never give this zip or the expected folder to the AI that you test.
3. Use the date in the column "today" as the current date. With another date, the 28-day rule can change.
4. Name, venue and support_note: accept the same meaning, in Khmer or English. For type, also accept type_also_ok.
5. For say_no files, compare only is_proposal and is_single_event.

FAIR OR TOO MUCH
fair_ask is our own rule of thumb, not Grab's. An ask is fair when it costs Grab:
  - at most $5 for each expected ride, or
  - at most $2 for each person Grab can reach, when the file gives no ride number, and
  - never more than the $25,000 budget.
11 cases have no fair_ask, because the ask or the crowd is missing, or the bot says no.

GOOD TO KNOW
- Events 01 to 51 are made up. R01 to R15 are real events. We wrote those files from public pages.
  The organizers did not write or send them.
- In R01 to R10 and R12 to R14, the request to Grab is a made-up example. Some numbers are too high on purpose.
  Do not show these files as real requests. In R11 and R15 the sponsor offer is real.
- R08 and R12 are the same event, and so are R09 and R13. One asks for too much, and one is fair.
- Claude wrote the labels. Two people in the team should check them.
- "suggestion" is only an idea. Two people decide first, as samples/README.md says.
