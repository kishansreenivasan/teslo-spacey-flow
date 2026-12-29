# Derive V3 margin mix — feasibility notes

Question: since Derive V3 went live (6 Oct 2026), what do options traders post as
margin? Share of collateral in Derive's Ethereum contracts that is stablecoins
(USDC, USDT, USDe, sUSDe), ETH family, BTC family, XAUT tokenized gold, DRV.

Status: the Dune queries are still not run, but `derive_rpc.py` read the same data from an Ethereum RPC on 29 Dec 2026: see `../results.md` and `out/`. Earlier note:
This container cannot reach Dune, any Ethereum RPC, or api.derive.xyz (blocked by
network policy). There are no output numbers in this folder.

## What is established

### 1. Contracts and where the tokens probably sit

Mainnet addresses, same in the docs and in Derive's Python SDK
(`derive-py/derive_py/data/abis/ethereum/contracts.json`, commit 63ce31e, 21 Dec 2026):

| Name | Proxy | Implementation |
|---|---|---|
| ACTION_MANAGER (OnchainActionManager) | 0xE366CcA474968e33b777E13905829A3b800CFAD3 | 0x42Fd440db1b84E95B4Ab6A8Ec5fc3073B1c0A4E5 |
| VAPP (VerifiableApp) | 0xd330145C17fB6EF2a21ACf1275Ce683A305F58BB | 0x3d35cA539242a2b5f7a08340F8b96006EdEB91CB |
| WITHDRAWAL_OUTBOX | 0x7c743D79C9C595cE332314503d84cBBb4E85FA63 | 0xda213F6af45A7d6Dc728BAB03fA4a1d81ff2B418 |
| SPOT_VAULT | 0x2e7dF4fAf35a1599979C7E764444e112d936ec42 | 0x5D6d9D01a79625d5175D68A4B7Eb1fF390438245 |
| WITHDRAW_FACTORY | 0xFec48bBC648bd2284520d862Ec67fc68F709915e | — |

The docs never say which contract holds the tokens. The published ABIs point to
SPOT_VAULT:
- The WithdrawalOutbox has `registerAsset(asset, token, vault, tokenDecimals, staticPriceX6)`
  and `event AssetRegistered(address indexed asset, address indexed token, address indexed vault, uint8 decimals)`.
  Its `AssetConfig` struct stores `vault` as type `contract SpotVault`. So each
  protocol asset is tied on-chain to an ERC20 and to the SpotVault that holds it.
- SpotVault's only functions are `approveToken`, `disableToken` and ownership.
  It emits `TokenApproved(address indexed token)` and stores `OUTBOX`. That fits a
  passive custody contract that the outbox pays withdrawals from. The contracts
  page says the same in words: "SPOT_VAULT is where payouts come from".
- ActionManager: `deposit(address asset, uint256 amount, uint64 subaccountId, address fallbackRecipient)`
  and `depositToNewSubaccount(address asset, uint256 amount, uint32 managerId, address owner_)`.
  Both are nonpayable. The ABI has the error `NativeEthDirectDepositNotSupported`,
  so deposits are ERC20 only. The user approves the ActionManager, which pulls the
  tokens (depositing guide; `derive-ts/src/api/deposits.ts`). The ABI does not show
  where the ActionManager sends them next. **Unverified:** that it forwards them to
  SpotVault right away. Query 01 checks this by measuring balances in all five contracts.
- Core V3 contracts are closed source. Per Immunefi: "the reports are private",
  and the only public repo is derive-bridges. So the custody flow is inferred from
  the ABIs, not from source code.

### 2. Deposit events

- There is no dedicated deposit event with token and amount. A deposit emits
  `PublicActionQueued(uint256 indexed actionId, address indexed sender, uint64 indexed actionType, bytes data, bytes32 acc)`
  on the ActionManager. topic0 is `0xea5d2d4aa41b860cc464a7033c748b8a87630dac2abbd1ce7db29afd94154c76`.
  The asset and amount are inside the ABI-encoded `data`, and that encoding isn't documented.
- Practical route: count ERC20 `Transfer` events into and out of the custody
  contract per token. Use `AssetRegistered` (topic0 `0xff7417903c2cb5ebcca498edaad5a116d4b2e934bd25ccf5d79fdaff2dd2f22d`)
  to get the token list from the chain itself.
- Withdrawals emit `WithdrawalPaid(bytes32 indexed id, address indexed asset, address indexed recipient, uint128 paid, uint128 remaining)`.
  topic0 is `0xf2943ca98348eb40458ae53edc880f453b41be578afa1bdb8803c1de6d5565d9`.
- I computed the topic hashes in /tmp with my own pure-Python keccak256. The same
  routine reproduces the standard ERC20 Transfer topic `0xddf252ad…b3ef`. Still,
  confirm each hash once on Etherscan (contract → Events tab) before relying on it.

### 3. Token addresses (Ethereum mainnet)

Derive's own mainnet list lives in `public/get_all_currencies` (`spot[].erc20.underlying_erc20`).
That endpoint was blocked from here, so I couldn't read it. Query 00 gets the
authoritative list from the `AssetRegistered` events instead. The table below is
only for labels and groups.

| Asset | Address | Source / cross-check |
|---|---|---|
| USDC | 0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48 | Derive: `derive-ts/src/config/networks.ts` mainnet `usdc`. Widely known Circle address. |
| USDT | 0xdAC17F958D2ee523a2206206994597C13D831ec7 | Not cross-checked this session (well-known address). Check on Etherscan. |
| USDe | 0x4c9EDD5852cd905f086C759E8383e09bff1E68B3 | Ethena docs, key-addresses page ✔ |
| sUSDe | 0x9D39A5DE30e57443BfF2A8307A4256c8797A3497 | Ethena docs, key-addresses page ✔ |
| WETH ("ETH") | 0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2 | Not cross-checked (well-known). The derive-bridges JSON says "WETH omitted". Not confirmed that Derive's ETH asset is canonical WETH. |
| wstETH | 0x7f39C581F595B53c5cb19bD0b3f8dA6c935E2Ca0 | Lido integration guide, only as the Aave wstETH `underlyingAsset`. Weak cross-check. |
| weETH | 0xCd5fE23C85820F7B72D0926FC9b05b43E359b7ee | Search hits only (Etherscan, CoinGecko). ether.fi docs not read. |
| WBTC ("BTC") | 0x2260FAC5E5542a773Aa44fBCfeDf7C193bc2C599 | Not cross-checked. The testnet list has a WBTC token, which suggests BTC = WBTC. Unconfirmed for mainnet. |
| cbBTC (native) | 0xcbB7C0000aB88B473b1f5aFd9ef808440eed33Bf | Derive custom-bridges page names a native `CBBTC` collateral separate from `CBBTC_B`. Address from Etherscan search hit (same address on Base per derive-bridges). |
| cbBTC_B (Derive LayerZero OFT, from Base) | 0x2e3023ca882Ee359EBfa69b740bE318dF1B5cD7c | Derive custom-bridges page ✔ and `derive-bridges/mainnet-bridges.json` ✔ |
| LBTC | 0x8236a87084f8B84306f72007F36F2618A5634494 | Etherscan and CoinGecko search hits. Lombard docs page did not show the address. |
| XAUT | 0x68749665FF8D2d112Fa859AA293F07A622782F38 | Tether news "XAUT update upgrade completed" (Nov 2021) ✔. The old 0x4922a015… contract is dead. |
| DRV | 0xB1D1eae60EEA9525032a6DCb4c1CE336a1dE71BE | Derive docs "DRV Token Launch" ✔ |
| HYPE / SOL / jitoSOL / FXRP (Derive OFTs) | 0x0762365e…13e2 / 0xb5EaD284…07D6 / 0xc2908Db3…fF4B / 0x13FD17b6…c9F9 | Derive custom-bridges page and mainnet-bridges.json ✔. Grouped as "Other". |

Testnet also has AUSD, FXUSDC, SFP and KHYPE tokens (`derive-ts/src/config/networks.ts`).
Any mainnet versions will show up in query 00 and land in "Other / unmapped" until
they are labelled.

## Queries (DuneSQL, free tables only, all NOT RUN)

- `00_asset_registry.sql`: decodes `AssetRegistered` from `ethereum.logs` to get
  each asset → token → vault. Also checks that the vault equals SPOT_VAULT and that
  the decimals match `tokens.erc20`.
- `01_current_balance_by_holder.sql`: current balance of every token in each of
  the five contracts, from all-time `erc20_ethereum.evt_Transfer`. Answers which
  contract holds the funds.
- `02_daily_balance.sql`: end-of-day running balance per token since 2026-10-06,
  in units and USD (`prices.day`), with a group label.
- `03_share_by_group.sql`: daily USD share by group. Reads 02 through a Dune
  query view (`query_<id>`). Paste 02 inline if views aren't available.
- `04_sanity_checks.sql`: exact uint256 balance at a block to compare with
  Etherscan `balanceOf`, the migration-day large inflows, PublicActionQueued
  counts by action type, and WithdrawalPaid.

Tables used: `ethereum.logs`, `erc20_ethereum.evt_Transfer`, `tokens.erc20`,
`prices.day`. No `rwa_*`, `hyperliquid` or other gated spells. The column names of
`prices.day` came from memory. Check them in the Dune data explorer before running.

## How to check each number

1. **Token list and vault:** each row of query 00 links a tx_hash. Open it on
   Etherscan → Logs and read the decoded `AssetRegistered`. Also call
   `assetConfig(asset)` on the WithdrawalOutbox (Read as Proxy) for one asset and
   compare the vault, token and decimals.
2. **Per-token balance:** run block (1) of query 04 at block N. On Etherscan, open
   the token → Read Contract → `balanceOf(0x2e7dF4fA…ec42)`, or open the SpotVault's
   Token Holdings at block N. The two must match exactly.
3. **USD value:** spot-check one token-day against the `prices.day` row and an
   outside price such as CoinGecko history. Report how many tokens had no price
   (the `unpriced_tokens` column in 03).
4. **Shares:** recompute the latest-day shares by hand from the 02 output
   (sum per group ÷ total). They should add up to 100% of the priced USD.
5. **Flows vs actions:** the daily count of `PublicActionQueued` deposit-type
   events (04 block 4) should roughly track the daily count of inflow transfers
   into custody.

## Risks and open items (honest list)

- **Custody contract not confirmed.** Inferred from ABIs and docs wording.
  Query 01 settles it. If tokens sit in the ActionManager or in more than one
  vault, change the custody set in 02.
- **Off-chain collateral is invisible.** FalconX balances "are represented onchain
  as fxUSDC" and "FalconX uses a custodial off-chain collateral system" (Derive
  insights, 9 Oct 2025). Any institutional margin held at FalconX won't appear in
  Ethereum balances. Say so in the conclusion: the dashboard measures on-chain
  custody, not all margin.
- **Balance ≠ margin.** The vault balance covers all user spot balances: options
  margin, perps margin, idle cash, and Derive vault products. Per-subaccount state
  lives in the ZK state root and Celestia blobs, not in Ethereum contract storage.
  The honest framing is "what users keep at Derive", not "what options traders post".
- **Migration lump.** V2/Derive Chain balances were moved over at launch. Expect
  one-off large inflows around 6 Oct (04 block 3). Mark them on the chart as
  migrated balances, not new deposits.
- **XAUT is probably tiny.** The RWA universe lists XAUT as a market and
  collateral. The rwa-assets page lists US500, US100, NVDA and WTI perps, which
  are markets, not collateral tokens. So XAUT is the only RWA *collateral* token.
  A near-zero share is itself a finding.
- **Prices.** XAUT, DRV and the Derive OFTs (cbBTC_B, HYPE, SOL…) may be missing
  from `prices.day` on Ethereum. cbBTC_B is priced with cbBTC. Report unpriced
  rows rather than guessing.
- **Pending deposits.** "Standard" deposits go to a per-user deterministic address
  and a keeper sweeps them in. Funds waiting there are not counted (small, short-lived).
- **SDK discrepancy found.** `derive-rs/src/constants.rs` sets
  `MAINNET_SPOT_VAULT = 0x7c743D79…FA63`, which is the WITHDRAWAL_OUTBOX address.
  The docs and derive-py both give SpotVault as 0x2e7dF4fA…ec42. That looks like a
  bug in the Rust SDK. Query 01 measures both addresses anyway.
- **Things I couldn't read:** the `get_all_currencies` mainnet output
  (api.derive.xyz blocked here), the Immunefi Scope tab with the full contract list,
  and audit reports (private).

## Sources

- Derive contracts: https://docs.derive.xyz/getting-started/contracts.md
- Depositing: https://docs.derive.xyz/getting-started/depositing.md
- Breaking changes (V3): https://docs.derive.xyz/migrating/breaking-changes.md
- get_all_currencies schema: https://docs.derive.xyz/api-reference/market-data/publicget_all_currencies.md
- Risk universes: https://docs.derive.xyz/risk-universes.md ; RWA assets: https://docs.derive.xyz/rwa-assets.md
- Custom bridges: https://docs.derive.xyz/getting-started/custom-bridges.md
- DRV address: https://docs.derive.xyz/docs/drv-token-launch
- Immunefi Derive V3: https://immunefi.com/bug-bounty/derive-v3/
- SDK ABIs and addresses: https://github.com/derivexyz/derive-py (commit 63ce31e), https://github.com/derivexyz/derive-ts (3db9585), https://github.com/derivexyz/derive-rs (c48c91e), https://github.com/derivexyz/derive-bridges
- FalconX / fxUSDC: https://insights.derive.xyz/falconx-brings-institutional-liquidity-onchain/
- Ethena addresses: https://docs.ethena.fi/solution-design/key-addresses
- XAUT address: https://tether.io/news/xaut-update-upgrade-completed
- wstETH (weak): https://docs.lido.fi/guides/lido-tokens-integration-guide/
