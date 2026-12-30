# Part 2: weekend stock perps, price discovery or noise?

An on-chain dashboard built on Hyperliquid data for trade.xyz's stock, index and gold perps.

Dashboard https://kishansreenivasan.github.io/teslo-spacey-flow/part2/weekend/site/

## Conclusion

**Weekend perp prices are real information.** For the US 100, S&P 500 and gold perps, the weekend move was not undone when real prices returned on Sunday evening. Their scores are −0.08, −0.08 and 0.06, close to 0 and far from the −1 that noise would give. So on a Saturday the perp price is a better estimate of where the market will reopen than Friday's close.

**It is an estimate, not the answer.** The reopen hour still moves the price about as much again, in a direction the weekend did not predict. On the US 100 a typical weekend move is 0.23% and a typical reopen move 0.22%.

**The single stock is the weak spot.** NVIDIA gives back about a fifth of its weekend move in the first hour (−0.22, range −0.46 to −0.05). The index and gold perps behave like price discovery, and the one single-stock perp, the product the court halted, is the noisiest of the four. One stock and 46 weekends cannot settle it, but it is where I would look first if US venues bring single-stock perps back.

**Next.** I would turn the question around and ask whether the real market follows the perps, so that the Sunday futures open moves toward the weekend perp price. That needs the CME price beside the chain data, and more single stocks.

- Page: `weekend/site/index.html` (one self-contained file)
- Results, conclusion and checks: `results.md`
- Code and run instructions: `weekend/README.md` (Python 3.9+, standard library only)
- AI log: `ai-log.md`

Part 1 lives at the repository root and is not changed by anything in this folder.
`explored/derive/` holds an idea that was explored and dropped (collateral in Derive's Ethereum vault). It is not part of the submission.
