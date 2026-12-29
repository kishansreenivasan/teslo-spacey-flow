# Part 2 AI log (draft, Kishan to edit)

## Links to my conversations
[Link to the Part 2 chat history: to add.]

## The context I gave it
The brief's Part 2 text pasted as it was, and my interests: on-chain options (Derive, Paradex) and stock perps on trade.xyz. Later, the news of the 29 Dec court ruling on single-stock perps. I asked for ideas on their merits, with no recommendation and no angle chosen to please the company. I ran the data pulls on my own laptop, because the cloud workspace blocked the data hosts.

## Where AI got it wrong and how I noticed
- **The headline was wrong.** The first write-up said the weekend price was "a weak but real hint, right 6 times in 10, with a fifth of Monday's move priced in". An independent reviewer agent I asked for showed that the Friday-to-Monday move contains the weekend move, so a correlation near 0.49 appears even if the weekend knows nothing. The hit rates were not better than chance, except NVDA, and "a fifth priced in" was a variance share, not foresight. The study now tests whether the weekend move is undone at the reopen.
- **The first idea list ranked ideas by how well they tied to Securitize** and picked one for me. I rejected that and asked for ideas on their merits.
- **It assumed Dune's ready-made Hyperliquid and RWA tables were free.** Dune's docs say they are gated, which changed which ideas were feasible.
- **It said about 50 weekends of data.** The endpoint serves only the latest 5,000 candles, so it is about 30 at 1 hour.
- **It typed a Chainlink price-feed address from memory and got it wrong** (Derive exploration). The script's on-chain name check stopped the run.
- **It read empty answers from one free node as zero balances,** producing a fake one-day drop of about $31M. A crash exposed it; empty answers are now retried on another node.

## What I decided myself
- No Securitize angle, and no recommendation: ideas on their merits.
- Shortlisted Derive margin mix and the weekend study, then chose the weekend study, framed by the court ruling as "price discovery or retail noise".
- Asked for an independent review against the brief before calling it done.
- Kept Part 2 in the same repo as Part 1 so there is one link, without touching any Part 1 file.
- Dropped Derive from the submission (it is kept under `explored/` for reference).

## Time spent and what I would do differently
About [X] hours (the chat ran from about 21:15 to 23:30 UTC on 29 Dec). Next time I would write down the test that separates the two answers (noise vs information) before looking at any numbers, and set up a machine that can reach the data first.
