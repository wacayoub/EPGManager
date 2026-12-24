# Arryadia HD Smart EPG with Botola Pro

The user requested enabling Smart EPG on **Arryadia HD**, including published Botola Pro match dates. HD2/HD3 keep the separately authorized hourly Grand Format schedule. TNT and HD1 are unchanged.

Priority is: current official SNRT programmes, exact genuine LKG, published Botola matches, then the usual day of the channel. Matches with the same kick-off share one row; a match that starts during another one is left out. Estimated matches removed by a later extraction are not replayed from the previous guide.

## The usual day

SNRT stopped updating the Arryadia grid on 26 September 2026. `data/arryadia-grid-history.json` holds the real dated rows of 42 days between 7 January and 26 September 2026: the grid still online, the copies of the same page in the Internet Archive, and our own feed for 18-20 September. New official rows are added at every refresh and rows older than 400 days leave.

- A programme with a regular start time (seen on at least a third of the days, within 20 minutes) has its own title: the news at 04:00, 13:00 and 22:00, the youth football at 07:05 and 08:30, the Friday prayer.
- The other hours change from day to day. They name the three programmes seen most often at that time, and the description gives the number of days.
- One-off events (CAN, World Cup, Mediterranean Games, tournaments) are not a habit. Opponents and episodes of the past are never reused. Generated rows never teach the model.

Measured by leaving out one week at a time: regular programmes were right 60 % of the time and the three-programme hours 37 %. One precise title in those hours was right only 10 % of the time.

The titles carry no `[Auto]` or `[Estimé]` (asked by the user). The description and the XMLTV category still say that the row is an estimate.

## Botola Pro

Only published fixtures from the Botola Pro first-division calendar are considered. SofaScore's unique tournament ID 937 is checked; LiveScore is an independent public fallback. Cancelled, postponed and finished fixtures, unrelated leagues and second-division fixtures are excluded. Denied hosts are not retried or bypassed; requests have a shared time budget.

Kickoff comes from the published fixture timestamp. The title starts with `Live:`. HD channel assignment and the two-hour slot duration are estimates, explained in the description. This does not claim confirmed broadcast rights or a live SNRT announcement. No upcoming match is invented when providers return no valid fixture.

The official Facebook and Instagram pages of Arryadia were checked on 24 December 2026. They show one post without an account and the programme is in pictures, so they are not used. That post confirmed Raja - Wydad on Arryadia at the time given by the fixture calendar.

XMLTV categories distinguish Smart estimates, estimated Botola broadcasts and viewer-reported Grand Format. They survive packing, LKG loading and MENA aggregation. Quality reports count them separately and prevent an official-quality PASS. The resulting Morocco source can have 12/15 channels with future data: nine source guides, HD Smart and HD2/HD3 recurrence. This is not a claim of twelve official verified schedules.

Regression tests cover template evidence, model persistence, published kickoff preservation, collisions, official priority, removal of stale estimated matches, competition/status filters, producer defaults, and provenance through final packing/aggregation. Vu+ remains **NO_GO**; no receiver or frozen canonical release is modified.
