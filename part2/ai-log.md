# **Part 2 AI log**

## Links to my conversations

I used Claude, one agent per job, on Opus 5.5, with a session on my own laptop for the data pulls. [Chat history link to add]

## The context I gave it

I pasted Part 2 of the brief as it was, with my interests, onchain options (Derive, Paradex) and stock perps on trade.xyz. Later I added the news of the 29 December court halt on single-stock perps, which became the question. My rules were ideas on their merits, no recommendation, and Part 1 left untouched. The reviewer saw only the brief, the code and the results.

## Where AI got it wrong and how I noticed

- It ranked ideas by how well they flattered Securitize. I rejected that and asked for ideas on merit.
- It read correlation and hit rate as evidence. The reviewer showed both are built in, 0.48 by chance against 0.49 observed.
- It told me "a fifth of the move is priced in by Sunday". The reviewer showed that number is a variance share.
- It assumed Dune's ready-made Hyperliquid tables were free. Dune's docs say they are paid.
- It expected about 50 weekends of data. The endpoint keeps only 5,000 candles, so about 30 per hour.
- It typed a price-feed address from memory. The script's onchain name check stopped the run.
- It read empty answers from a node as zero, a fake $31M drop. The crash exposed it.

## What I decided myself

- The question, prompted by the court halt, of price discovery or retail noise.
- The weekend study over Derive margin, after seeing first results for both.
- An independent review against the brief before calling it done.
- Perps, not tokenized shares, a choice I defend as the ruling's own subject.
- One repo and one link for both parts, without touching Part 1.

## Time spent and what I would do differently

About [X] hours. Next time I would write down the test that separates the two answers before looking at any numbers.
