"""Single source for every view of the flow. Change a word here, then run: python3 src/build.py"""

LANES = [  # id, name, role line, decisive moment, short name
 ("teslo","Teslo","Acquirer","Confirms the shares and funds the cash on Day 36"),
 ("agent","Exchange agent","Teslo’s agent for the whole deal","Publishes the final proration on Day 33"),
 ("stablecoin","Stablecoin issuer","Mints the cash leg","Mints the stablecoin on Day 36"),
 ("securitize","Securitize","Issuer agent and transfer agent","Reconciles every record, then pays"),
 ("token","Token contracts","SpaceY and Teslo tokens (DSToken)","Pause on Day 35, then mint and burn on Day 36"),
 ("investor","Investor","Self-custody holder or venue customer","Elects cash for n, stock for m by noon on Day 30"),
 ("venues","Venues","Securitize Markets and the crypto exchange","Halt their books at 4 pm on Day 35"),
 ("defi","DeFi contracts","Lending pool, liquidity pool (AMM), bridge","Lending pool empty by Day 10, AMM’s SpaceY seized on Day 36"),
]

COLS = [  # day, phase, marked moment?
 ("Day 0","Announce",0),
 ("Day 0 to 10","Empty the pools",0),
 ("Day 10 to 30","Election window",0),
 ("Day 30, noon New York","Tokenized cutoff",1),
 ("Day 30 to 35","Trading continues",0),
 ("Day 35, 4 pm New York","Pause and snapshot",1),
 ("Day 36","Payout and retirement",1),
]

# The main route, numbered on the diagram. The first box of each step is where "next step" goes.
STEPS = [
 ("Teslo announces", "teslo.0"),
 ("Securitize sends the notice", "securitize.0 investor.0"),
 ("Investor elects", "investor.2"),
 ("Tokens lock", "securitize.2 token.2"),
 ("Cutoff and file", "securitize.3 agent.3"),
 ("Final proration", "agent.4 securitize.4"),
 ("Pause and snapshot", "securitize.5 token.5"),
 ("Teslo and the exchange agent confirm", "teslo.6 agent.6"),
 ("Mint, then burn", "securitize.6 token.6"),
 ("Investor is paid", "investor.6"),
]

# Headings in docs/description.md that "See the decision" can open.
ELECT, NOCHOICE, PAUSE, MATH, PAY, MODEL = "elect","nochoice","pause","math","pay","model"

def B(lane, c, label, short, full, why, ref=None, key=0, c1=None, time=None, mock=None):
    return dict(lane=lane, c=c, c1=c if c1 is None else c1, label=label, short=short, full=full,
                why=why, ref=ref, key=key, time=time, mock=mock)

# short = text on the diagram; full = text in the drawer and the walk.
# Investor boxes carry two versions: [self-custody, on a venue].
BOXES = [
 # ---------------------------------------------------------------- Investor
 B("investor",0,"Notice",["Gets the deal notice by portal, email, onchain","Same notice from the venue"],
   ["You get the deal notice and timeline in the Securitize portal, by email and as an onchain event. If you borrowed against SpaceY tokens, it warns you to repay by Day 10.",
    "Your venue sends you the same notice and timeline."],
   "Borrowers get ten days’ warning because a loan still open on Day 10 can be liquidated, with a penalty.",NOCHOICE,key=1,mock="notice"),
 B("investor",1,"Plan exits",["Repays loans, unwraps bridged tokens","No action needed"],
   ["Borrowers repay and withdraw their tokens from the lending pool. Holders of bridged tokens unwrap them. Liquidity providers who want cash plan to withdraw by noon on Day 30.",
    "Nothing to do yet. Tokens held at a venue are not in a pool."],
   "Tokens inside a contract cannot make an election. Holders who take them out can elect like anyone else.",NOCHOICE),
 B("investor",2,"Elect",["Signs “cash for n, stock for m”","Elects through the venue"],
   ["You sign “cash for n tokens, stock for m” in the portal. It confirms at once and shows your locked and tradeable balances. You can change or withdraw the election until noon on Day 30. The screen shows the formula, a calculator and the worst case, and says that anything not elected gets stock.",
    "You elect through your venue, which locks the elected tokens on its own ledger. You can change the election until the same cutoff, noon on Day 30."],
   "There is no live estimate of the proration. Tokenized elections are a small slice of all SpaceY shares, so a running total would mislead.",ELECT,key=1,mock="elect"),
 B("investor",3,"Reminders",["Final reminder, then “elections closed”","Same, from the venue"],
   ["You get reminders on Days 23 and 29 and on the morning of Day 30, each with the cutoff in New York and UTC time. After noon you see “elections closed”.",
    "Your venue sends the same reminders, then “elections closed”."],
   "Every token holder has the same cutoff. A later one for self-custody would push people off venues just to get more time.",ELECT,mock="remind"),
 B("investor",4,"Trade or hold",["Unelected tokens still trade. Sees final p on Day 33","Same, on the venue"],
   ["Unelected tokens can still be traded. Anyone who buys now cannot elect and gets stock. On Day 33 you see the final p. p is the share of each cash election that is paid in cash. The rest becomes stock.",
    "Unelected tokens still trade on the venue, labeled “elections closed, converts to 0.40 Teslo on Day 36”. On Day 33 you see the final p. p is the share of each cash election that is paid in cash. The rest becomes stock."],
   "Trading stays open until the deal closes, so holders can exit until the end.",PAUSE),
 B("investor",5,"Paused",["Sees “trading paused, payout tomorrow”","Same, from the venue"],
   ["You see “trading paused, payout tomorrow”. No SpaceY token can be transferred from here on.",
    "Your venue shows “trading paused, payout tomorrow”. Its order book is halted."],
   "The pause fixes who holds what, so the payout is computed once from a balance that cannot move.",PAUSE),
 B("investor",6,"Paid",["Gets Teslo and stablecoin, plus a statement","Venue credits the same split"],
   ["Teslo tokens and stablecoin arrive in your wallet. The statement shows the SpaceY burned, the Teslo and cash received, the fraction paid and the price used.",
    "Your venue receives one total payout and credits your share by the same per-investor rule. You get the same statement."],
   "Everything arrives in one run because the price for fractions is already known.",MATH,key=1,mock="statement"),
 # ---------------------------------------------------------------- Venues
 B("venues",0,"Pass on notice",["Pass the deal notice to customers"],
   ["Securitize Markets and the crypto exchange pass the deal notice and timeline to their customers."],
   "Venue customers do not deal with Securitize directly, so their venue is the only channel that reaches them."),
 B("venues",2,"Collect elections",["Collect elections and lock them on own ledger"],
   ["Each venue collects its customers’ elections and locks the elected balances on its own ledger."],
   "The venue holds the keys, so its customers cannot sign in the portal. The lock has to sit on the ledger that records them.",ELECT),
 B("venues",3,"Close and report",["Stop elections, freeze them, report totals by 5 pm"],
   ["At noon the venues stop taking elections and freeze the elected balances. They send their totals to the exchange agent by 5 pm New York time."],
   "5 pm is when the exchange agent must already have every election. The noon cutoff leaves the afternoon to deliver them.",ELECT),
 B("venues",4,"Keep trading",["Trade unelected tokens, labeled “elections closed”"],
   ["Unelected tokens keep trading. The venues label them “elections closed, converts to 0.40 Teslo on Day 36”."],
   "Buyers after the cutoff cannot elect, so they need to know that they are buying the stock outcome.",NOCHOICE),
 B("venues",5,"Halt books",["Halt books, cancel orders, freeze and send ledgers"],
   ["At 4 pm the venues halt their order books, cancel resting orders and freeze their internal ledgers. They send the final ledger to Securitize."],
   "Venues halt first, because a token pause cannot stop an exchange’s internal ledger.",PAUSE),
 B("venues",6,"Split payout",["Receive one total, split it per customer"],
   ["Each venue receives its total Teslo tokens and stablecoin in one omnibus wallet, then splits them by the same per-investor rule."],
   "One payout per venue keeps the run small. The shared rule means a venue customer gets the same result as a self-custody holder.",MATH),
 # ---------------------------------------------------------------- DeFi
 B("defi",0,"Freeze borrowing",["Lending pool freezes new deposits and borrows"],
   ["The lending protocol freezes new deposits and borrows. Repaying, withdrawing and liquidation stay open."],
   "Freezing on Day 0 stops new loans that would still be open when the election starts.",NOCHOICE),
 B("defi",1,"Empty the pool",["Pool empties. From Day 10, open loans can be liquidated"],
   ["Borrowers repay and the lending pool empties. On Day 10 the protocol lowers SpaceY’s liquidation threshold to zero, so loans still open are liquidated, to verified wallets only. The bridge is set to withdrawals only."],
   "Seizing collateral at the deadline would leave lenders with bad debt. This gives borrowers time to repay and then elect like any holder.",NOCHOICE),
 B("defi",2,"AMM trades on",["AMM keeps trading, with no deposit freeze. Providers who want cash withdraw by noon on Day 30."],
   ["The liquidity pool (AMM) keeps trading from Day 10 until the pause, with no deposit freeze. Liquidity providers who want cash must withdraw by noon on Day 30 and elect."],
   "To the token, adding liquidity and selling into the pool are the same transfer, so freezing deposits would block the market.",NOCHOICE,c1=4,time="Day 10 to 35"),
 B("defi",5,"Swaps stop",["AMM stops when the token pauses"],
   ["The liquidity pool stops as soon as the token is paused, because every swap is a token transfer."],
   "No one has to halt the pool itself. The token pause does it.",PAUSE),
 B("defi",6,"Pay providers",["AMM’s SpaceY seized, providers paid in Teslo"],
   ["The transfer agent seizes the pool’s SpaceY tokens and pays each provider their share in Teslo tokens, plus cash for fractions, at their verified wallet. The pool’s stablecoin stays there for providers to withdraw. Anything left in the lending pool or bridge is traced to its depositor and gets stock."],
   "A pool cannot elect or hold the proceeds for its providers, so the payout looks through it to the people behind it.",NOCHOICE),
 # ---------------------------------------------------------------- Token
 B("token",2,"Hold locks",["Block transfer of locked tokens. Reason reads “SpaceY election”"],
   ["The SpaceY token holds the election locks. A holder can transfer only their balance minus the locked amount. Locks count per verified investor, across all their wallets. The public reason reads only “SpaceY election”."],
   "Stock elections are locked too, so a lock never reveals the choice. Otherwise paper holders and arbitrage funds could see token holders’ choices, but not the reverse.",ELECT,key=1),
 B("token",4,"Trade freely",["Unelected balances transfer as normal"],
   ["Unelected balances transfer as normal. Elected balances stay locked."],
   "Only elected tokens need to stay still. Locking everything would end trading five days before the deal closes.",ELECT),
 B("token",5,"Pause",["SpaceY paused. Mint, burn and seize still work"],
   ["The SpaceY token is paused. Transfers are blocked, but minting, burning and seizing still work. Only the master role can unpause it."],
   "The payout needs to burn tokens that nobody can trade. DSToken’s pause already works this way, so no new contract is needed.",PAUSE,key=1),
 B("token",6,"Mint, then burn",["Teslo minted up to its cap, then SpaceY burned to zero"],
   ["The master role sets Teslo’s mint cap to the authorized amount, and Teslo tokens are minted (bulkIssuance). SpaceY tokens are then burned (bulkBurn). At zero supply SpaceY stays paused, its issuer roles are removed and it is marked retired."],
   "The cap means the token itself blocks over-minting. DSToken has no single burn-and-mint call, only batch tools.",PAY,key=1),
 # ---------------------------------------------------------------- Securitize
 B("securitize",0,"Publish notice",["Publish notice with the cutoff in UTC, ask lender to freeze"],
   ["Securitize publishes the notice, with the cutoff as a UTC timestamp, and asks the lending protocol to freeze new deposits and borrows."],
   "The token is the share itself, on SpaceY’s register with Securitize as transfer agent. That is why Securitize runs the notice, the locks and the payout.",MODEL,key=1),
 B("securitize",1,"Fallback limits",["If the protocol will not act, set pool to withdrawals only"],
   ["If the lending protocol will not act by Day 10, Securitize sets the pool to withdrawals only, so tokens can leave but not enter. It sets the bridge the same way."],
   "This fallback does not depend on lending governance, and it avoids seizing collateral.",NOCHOICE),
 B("securitize",2,"Place locks",["Open the portal and lock tokens on each signed election"],
   ["Securitize opens the election portal. On each signed election the transfer agent places the lock, and a change or withdrawal removes it. The cash-or-stock choice stays in Securitize’s records, not onchain."],
   "In DSToken only the transfer agent can place this lock. Holders cannot lock their own tokens, so the portal is the way in.",ELECT,key=1),
 B("securitize",3,"Close and reconcile",["Close portal, reconcile, send one file by 5 pm"],
   ["At noon the portal closes and no lock is placed or removed after that. Securitize checks that locked + venue-reported + unelected tokens equal the token supply, and that supply matches the tokenized part of SpaceY’s register. It sends one aggregate file to the exchange agent by 5 pm."],
   "The trade-off is five hours of election time. In return, every token election arrives before the exchange agent’s deadline.",ELECT,key=1),
 B("securitize",4,"Publish totals",["Publish election totals, take in final p on Day 33"],
   ["After the cutoff, Securitize publishes the election totals and labels the token “elections closed”. On Day 33 it receives the final p from the exchange agent. p is the share of each cash election that is paid in cash. The rest becomes stock."],
   "Totals come out only after the cutoff, so they cannot influence anyone’s choice.",ELECT,key=1),
 B("securitize",5,"Pause and snapshot",["Pause token, take snapshot, reconcile, compute payouts"],
   ["Once the venues have halted, the transfer agent pauses the token and takes the final snapshot. Securitize reconciles the chain, the venue ledgers and the exchange agent’s totals, then computes cash, whole Teslo and cash for fractions per investor."],
   "Any mismatch halts the whole payout, because most mismatches can change the proration for everyone.",PAUSE,key=1),
 B("securitize",6,"Run payout",["Mint Teslo, burn SpaceY, send cash, all in batches"],
   ["Once the exchange agent and Teslo have confirmed and the cash is funded, Securitize mints Teslo in batches, then burns SpaceY in batches, then sends the stablecoin in batches. It retries failures and sends the statements."],
   "Minting first means no one is ever left with nothing. The pause stops trading in the gap between mint and burn.",PAY,key=1),
 # ---------------------------------------------------------------- Stablecoin
 B("stablecoin",6,"Mint stablecoin",["Mint stablecoin against Teslo’s cash"],
   ["The stablecoin issuer mints the cash leg against the cash Teslo has funded, and sends it to Securitize’s payout wallet."],
   "A stablecoin settles the cash in the same run as the shares. The cost, compared with a wire, is the risk that it loses its peg.",PAY),
 # ---------------------------------------------------------------- Exchange agent
 B("agent",3,"Receive elections",["Receive token, venue and paper elections by the deadline"],
   ["Elections close for the whole deal at 5 pm New York time. The exchange agent receives Securitize’s file, each venue’s totals and the paper elections."],
   "One agent sees every election, tokenized or not, because the 30% cash cap applies to the whole deal.",MATH,key=1,time="Day 30, 5 pm New York"),
 B("agent",4,"Final proration",["Publish p = min(1, 0.30 × S ÷ C)"],
   ["The exchange agent computes and publishes the final proration factor, p, across all SpaceY shares. p is the share of each cash election that is paid in cash. The rest becomes stock. The formula is p = min(1, 0.30 × all shares ÷ cash-elected shares)."],
   "Assumed final on Day 33, because brokers using guaranteed delivery have two more business days to deliver shares.",MATH,key=1,time="Day 33"),
 B("agent",5,"Exchange shares",["Deal closes. Exchange SpaceY for Teslo and cash"],
   ["The deal closes. The exchange agent exchanges SpaceY shares for Teslo shares and cash."],
   "The token payout follows the real share exchange. It never runs ahead of it.",PAY,time="Day 35"),
 B("agent",6,"Confirm exchange",["Confirm the exchange and the Teslo total for tokens"],
   ["The exchange agent confirms the exchange and the number of Teslo shares authorized for token holders."],
   "This number becomes Teslo’s mint cap, so the tokens minted can never exceed the shares behind them.",PAY,key=1),
 # ---------------------------------------------------------------- Teslo
 B("teslo",0,"Announce deal",["Announce 0.40 Teslo or $180 per share, 30% cash cap"],
   ["Teslo announces the deal. Each SpaceY share gets 0.40 Teslo shares or $180 in cash, with cash capped at 30% of SpaceY shares. No choice means stock."],
   "These terms come from the brief. Everything else in the flow follows from them.",key=1),
 B("teslo",5,"Close deal",["Close the deal. SpaceY is delisted"],
   ["Teslo closes the deal. SpaceY shares stop trading and are delisted."],
   "The brief sets Day 35 but no time, so the flow uses 4 pm New York time, when the US market closes.",PAUSE),
 B("teslo",6,"Confirm and fund",["Confirm new Teslo shares and fund the cash"],
   ["Teslo and its transfer agent confirm the new Teslo shares to be issued as tokens. Teslo also funds the cash."],
   "Payout waits for both confirmations and the cash, so no holder is paid from a deal that is not complete.",PAY,key=1),
]

# from, to (lane.column), label, key path?, then drawing hints:
# side V = straight up/down, L/R = runs in the gutter left/right of the column, U = under the lane, past one step.
# at = where the label sits: 1.5 is the gap under lane 1, 5 is the middle of lane 5.
def A(frm, to, label, side, at, key=0, off=16, y=None, tap=0, dx=0, short=None):
    return dict(frm=frm.split(), to=to.split(), label=label, side=side, at=at, key=key, off=off, y=y or {}, tap=tap, dx=dx, short=short)

ARROWS = [
 A("teslo.0","securitize.0","deal terms","V",1,key=1),
 A("securitize.0","investor.0","notice","V",4,key=1),
 A("securitize.0","venues.0","notice","R",4,off=18),
 A("securitize.0","defi.0","freeze request","L",6.5,off=18),
 A("investor.0","investor.2","reads the terms","U",5.5,key=1),
 A("investor.2","securitize.2","signed election","L",4.5,key=1,off=16),
 A("securitize.2","token.2","place lock","V",3.5,key=1),
 A("investor.2","venues.2","election","V",5.5,dx=84),
 A("venues.3","agent.3","totals by 5 pm","R",5.5,off=16,y={"agent.3":.25}),
 A("securitize.3","agent.3","file by 5 pm","V",2,key=1),
 A("agent.4","securitize.4","final p, Day 33","V",2,key=1),
 A("agent.4","venues.4","final p","R",5.5,off=13),
 A("venues.5","securitize.5","halted, ledger","R",5.5,off=16,y={"securitize.5":.2}),
 A("securitize.5","token.5","pause","V",3.5,key=1),
 A("teslo.6 agent.6","securitize.6","confirmed","L",.5,key=1,off=18,y={"securitize.6":.25}),
 A("teslo.6","stablecoin.6","cash","R",.5,off=20),
 A("stablecoin.6","securitize.6","stablecoin","V",2.5),
 A("securitize.6","token.6","mint, then burn","V",3.5,key=1),
 A("token.6 securitize.6","investor.6","Teslo + stablecoin","R",4.5,key=1,off=20),
 A("token.6 securitize.6","venues.6","omnibus payout","R",5.5,off=20,tap=1),
]
# Key-path links between two steps of the same lane.
LINKS = [("securitize.2","securitize.3"),("agent.3","agent.4"),("securitize.4","securitize.5"),("securitize.5","securitize.6")]

WRONG = [
 ("Closing slips","The master role unpauses the token. Unelected tokens trade until the new date. Elected ones stay locked, but holders may withdraw."),
 ("Deal terminated","Every lock is released and trading resumes."),
 ("Records do not match","The whole payout halts. A partial payout runs only if the mismatch cannot change the cash total."),
 ("Error after payout","Overpaid Teslo is seized and given to the underpaid holder. If already sold, Securitize buys it back. Overpaid stablecoin can only be asked back."),
 ("A batch fails","Mint runs before burn, so no one is left empty. Failures are retried, then go to the issuer’s standard recovery process."),
 ("A key is stolen","The transfer agent pauses the token and cancels over-cap mints. The mint cap limits a stolen issuer key until it is replaced."),
]
PAUSES = [
 ("Lending pool","Borrows Day 0, empty by Day 10","The protocol","Freeze, then liquidation"),
 ("Securitize Markets","Day 35, 4 pm","Securitize Markets","Halts its order book, cancels orders"),
 ("Crypto exchange","Day 35, 4 pm","The exchange","Halts its order book and internal ledger"),
 ("Liquidity pool (AMM)","Day 35, 4 pm","Securitize, as transfer agent","Token pause stops every swap"),
]
