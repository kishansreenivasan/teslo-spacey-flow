# Securitize Product Intern take-home

By Kishan Sreenivasan. Both parts start at https://kishansreenivasan.github.io/teslo-spacey-flow/

- **Part 1** [Teslo acquires SpaceY](https://kishansreenivasan.github.io/teslo-spacey-flow/part1/), an interactive flow of a cash-or-stock acquisition for holders of a tokenized share. Teslo, SpaceY and the deal are fictional.
- **Part 2** [Weekend stock perps, price discovery or noise?](https://kishansreenivasan.github.io/teslo-spacey-flow/part2/weekend/site/), a dashboard with its own [notes](part2/README.md).

## Part 1 files

- [One-page diagram (A3)](flow-diagram.pdf)
- [Description](docs/description.pdf)
- [AI log](docs/ai-log.pdf)

To change it, edit the flow in `src/data.py` or the documents in `docs/`, then run `python3 src/build.py` (Python 3.9 or later, nothing to install). It rewrites the landing page and `part1/index.html`, and stops if an arrow has a missing end or the main route is broken. For the PDF, open the full flow in Chrome and print to PDF.

Token roles come from Securitize's public [DSToken code](https://github.com/securitize-io/dstoken). Other sources are in the description's footnotes. The fonts are Geist and Geist Mono, under the SIL Open Font License (`src/fonts/OFL.txt`).
