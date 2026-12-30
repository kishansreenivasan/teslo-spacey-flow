# **Part 1 AI log**

## Links to my conversations

I used Claude, one agent per job, on Opus 5.5 and on Opus 5.6 for the diagram. Claude project threads have no share link, so the [chat history](https://kishansreenivasan.github.io/teslo-spacey-flow/chat-history/) shows the main prompts and how the agents worked.

## The context I gave it

I pasted the brief as it was, aiming for a flow that works end to end. My rules were one question at a time, lettered options with trade-offs, holes in my answers pointed out, and later, follow Securitize’s public code. The reviewer saw only the brief, the log and the draft diagram.

## Where AI got it wrong and how I noticed

- It made the token a custody receipt. The reviewer found that Securitize’s is the share.
- It took Day 34 as the last trading day. The reviewer saw the brief says Day 35 but advised keeping 34. I followed the brief.
- It left overpaid Teslo with holders, though it can be seized. The reviewer caught it.
- It believed a code comment over the code. Checking Securitize’s repository caught it.
- It said 4 pm was in the brief and left a claim unsourced. I asked, and both were fixed.
- It added two steps I never decided. The build agent flagged them and I kept both.

## What I decided myself

I made all 36 decisions. These ideas were mine, not the AI’s.

- One deadline for every holder, so nobody moves to self custody to buy time.
- Loans repaid by Day 10 instead of the AI’s Day 25, while trading still sets a price.
- Trading until Day 35 as the brief says, so holders can trade until the deal closes.
- “Cash for n, stock for m”, so no holder needs to know the default.
- No over-mint should ever go out, which became a cap on total Teslo minted.

## Time spent and what I would do differently

About 4.5 hours, 1 understanding the brief, 2 drafting, 1 revising and 30 minutes on the diagram. Next time I would run the review and code check early, since they changed 19 of 36.
