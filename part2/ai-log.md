# **Part 2 AI log**

## Links to my conversations

I used Claude, one agent per job, on Opus 5.5, with a session on my own laptop for the data pulls. Claude project threads have no share link, so the [chat history](https://kishansreenivasan.github.io/teslo-spacey-flow/part2/chat-history/) shows the main prompts and how the agents worked.

## The context I gave it

I pasted Part 2 of the brief as it was, with my interests, onchain options on Derive and Paradex and stock perps on trade.xyz. Later I added the 29 December court halt, which became the question. My rules were ideas on their merits, no recommendation, and Part 1 left untouched. Each reviewer saw only the brief, the code and the results.

## Where AI got it wrong and how I noticed

- It ranked ideas by how well they fit Securitize. I rejected that and asked for ideas on merit.
- It read correlation and hit rate as evidence. The reviewer showed both are built in, about 0.5 by chance against 0.49 observed.
- It said a fifth of the move was priced in by Sunday. The reviewer showed that number is a share of variance.
- It wrote that the weekend price was right by Sunday. A second reviewer showed the test only proves it was not undone.
- It assumed Dune's Hyperliquid tables were free. Dune's docs say they are paid.
- It expected about 50 weekends of hourly data. The endpoint keeps 5,000 candles, about 30 weekends.
- It typed a price-feed address from memory. The script's onchain name check stopped the run.
- In the Derive study I dropped, it read empty node replies as zero, a fake $30M drop. The crash exposed it.

## What I decided myself

- The question, prompted by the court halt.
- The weekend study over Derive margin, after seeing first results for both.
- Independent reviews against the brief before calling it done.
- Perps, not tokenized shares, because they are what the court ruled on.
- One repository and one link for both parts, without touching Part 1.

## Time spent and what I would do differently

About 2 hours. Next time I would write down the test that separates the two answers before looking at any numbers.
