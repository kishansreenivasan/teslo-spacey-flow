### Teslo acquires SpaceY, the tokenized flow

My first assumption, which frames the whole flow, is that the SpaceY token is the share itself, not a one-for-one tokenized copy of a share held by a custodian.[^1] It sits on SpaceY’s register with Securitize as transfer agent, the model Securitize has announced for issuer-sponsored shares.[^2] I rejected Securitize’s other model, used for stocks the issuer has not sponsored, where a broker holds the share and the token is a security entitlement to it.[^3] It adds a custodian and a second reconciliation at payout. Wherever possible I use what Securitize’s public token code (DSToken) already supports, so there are no new contracts to audit.[^4] I assume Teslo’s token is on the same chain and SpaceY verification covers Teslo. I decided to leave out the tax treatment of the merger.

### How a holder elects, and whether the token still trades

Self-custody holders sign “cash for n tokens, stock for m” in the Securitize portal, and venue customers elect through their venue. I lock elected tokens, because DSToken already has locks, set by the transfer agent and counted across all of an investor’s wallets. Unelected tokens keep trading.

I weighed full onchain transparency against privacy and chose privacy. The lock reads only “SpaceY election”, and stock elections are locked too. If choices were public, paper holders and arbitrage funds would see every token holder’s choice, while token holders would see none of theirs.

The brief’s 5 pm deadline on Day 30 is when the exchange agent must have every election. So I chose an earlier cutoff, noon on Day 30, for every token holder, in self-custody or on a venue. A later cutoff for self-custody holders only would push people off venues just to get more time. The trade-off is five hours, though brokers ask paper holders for instructions at least three business days before the deadline.[^5]

### Holders who make no choice, and tokens in pools or on venues

The election screen makes it clear that no choice means stock, and venues label the token “elections closed”.

For the lending pool I considered seizing collateral at the deadline, but that leaves lenders with bad debt. I chose to freeze borrows on Day 0 and give borrowers until Day 10 to repay, so they can elect like any holder. After that, open loans can be liquidated. If the protocol will not act, Securitize sets the pool and the bridge to withdrawals only.

For the liquidity pool I considered freezing deposits, but to the token adding liquidity and selling into the pool are the same transfer, so a freeze would block the market. The pool trades until the pause, when Securitize seizes its SpaceY tokens and pays each provider in Teslo. Providers who want cash must withdraw by noon on Day 30.

### When trading pauses, who pauses it and how

I chose Day 35 as the close date for trading, so that holders can trade until the deal closes. The brief gives no time, so I use 4 pm New York time, when the US market closes. Venues halt first, because a token pause cannot stop an exchange’s internal ledger. Then the transfer agent pauses the token, which blocks transfers but still allows minting and burning.

### Proration and fractions

The exchange agent computes one factor across all SpaceY shares, because the cap applies to the whole deal. The factor is p = min(1, 0.30 × all shares ÷ cash-elected shares). I assume it is final on Day 33, since brokers using guaranteed delivery have two more business days to deliver shares.[^6] Cash is rounded down to the cent and stock to whole tokens.

For fractions I considered the paper method, which sells pooled fractions and pays later. I chose Teslo’s 5-trading-day average price ending Day 35 instead, because it is known before payout, so holders are paid once. Fractions are computed per investor, so splitting wallets cannot turn shares into cash.

### How each holder is paid, and how SpaceY disappears

Payout waits until the exchange agent and Teslo confirm and the cash is funded. Securitize caps Teslo minting at the authorized amount, so the token itself blocks over-minting. I wanted one atomic burn-and-mint per holder, but DSToken has no such call, only batch tools. So on Day 36 Securitize mints Teslo in batches, then burns SpaceY, then sends the stablecoin. Minting first means no one is left with nothing, and the pause stops trading in the gap. Stablecoin rather than wire settles the cash in the same run, at the cost of depeg risk. Any record mismatch halts the whole payout, since most can change the factor.

### Questions before building

- **Teslo.** If Securitize’s onchain register counted as delivery, could the token cutoff move to 5 pm? What price does the merger agreement set for fractions?
- **Venues.** Can you lock elected tokens, send totals to the exchange agent by 5 pm on Day 30 and halt at 4 pm on Day 35? Will lending governance freeze borrows on Day 0?
- **Legal.** Can a stablecoin legally count as the cash payment, and who pays if it loses its peg? Do the token terms let us take back tokens paid by mistake?
- **Engineering.** Can the whole payout finish between the Day 35 close and Day 36 morning?

[^1]: Daniel Kuhn, “Securitize to Launch ‘Real,’ Not ‘Synthetic’ Stocks Onchain as Tokenization Sector Blooms,” *The Block*, December 16, 2025.

[^2]: Securitize, “Securitize and Computershare Announce an Agreement to Enable Tokenized Shares for U.S. Issuers,” press release, PR Newswire, April 29, 2026.

[^3]: Securitize, “Securitize Stocks,” accessed December 29, 2026.

[^4]: Securitize, *dstoken*, GitHub repository, commit fcdf62f, October 29, 2026.

[^5]: Dell Technologies Inc., Class V election materials, Exhibit 99.2 to Form S-4/A (US Securities and Exchange Commission, 2018).

[^6]: Dell Technologies, Class V election materials.
