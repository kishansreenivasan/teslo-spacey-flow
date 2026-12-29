# Teslo acquires SpaceY, a tokenized share flow

An interactive flow diagram of a cash-or-stock acquisition for holders of a tokenized share, from the announcement until the tokens are retired. Teslo, SpaceY and the deal are fictional.

- **Interactive page** https://kishansreenivasan.github.io/teslo-spacey-flow/
- **One-page diagram (A3)** [flow-diagram.pdf](flow-diagram.pdf)

The homepage has the ten-step route, the actors and the documents. Behind it are a full view with one lane per actor, a step-by-step walk for each actor with a payout calculator for the investor, the written description and the AI log. It is one HTML file that loads nothing from outside.

## Change it

1. Edit the flow in `src/data.py`, or the documents in `docs/`.
2. Run `python3 src/build.py` (Python 3.9 or later, nothing to install). It rewrites `index.html` and stops if an arrow has a missing end or the main route is broken.
3. For the PDF, open the full flow in Chrome and print to PDF.

Token roles come from Securitize's public [DSToken code](https://github.com/securitize-io/dstoken). Other sources are in the description's footnotes.

The fonts are Geist and Geist Mono, under the SIL Open Font License (`src/fonts/OFL.txt`).
