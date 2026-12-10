# XAMI Research Note: Gold Market Structure and Data Limits

**Status:** foundational literature note  
**Instrument focus:** XAUUSD  
**Purpose:** define what market information XAMI can and cannot infer from a retail spot/CFD quote feed.

## 1. Market structure

The World Gold Council describes two primary forms of wholesale gold trading: over-the-counter (OTC) and exchange-traded markets. OTC transactions are bilateral, while exchanges centralise trading and typically provide a central order book. These venues are linked but are not the same market microstructure.

The World Gold Council also identifies London OTC, US futures (COMEX) and Shanghai Gold Exchange as major global gold trading centres. COMEX is an important venue for price discovery and its active-month futures contract is often used as a proxy for spot.

## 2. Implications for XAMI

- A broker's XAUUSD bid/ask stream is a provider-specific quote stream, not a consolidated view of every OTC gold transaction.
- Broker/platform tick activity must be labelled as feed-specific activity; it must not be presented as total global traded volume.
- A broker's depth-of-market view, where supplied, is provider-specific and must not be represented as the entire global spot-gold order book.
- Exchange-traded gold futures data may provide complementary information about centralised futures trading, but it is a distinct instrument with basis, contract, expiry and session differences. It must not be silently substituted for XAUUSD.
- Any future multi-source model must preserve source identity, timestamp alignment, contract metadata and the distinction between spot quotes and futures transactions.

## 3. Research requirements

1. Record the exact broker/feed/provider for each XAUUSD observation.
2. Store bid and ask separately; retain midpoint only as a derived field.
3. Measure observed spread and quote update frequency by provider and session.
4. If futures data is evaluated, maintain a separate dataset and explicitly model contract roll and spot/futures basis.
5. Test whether any supplementary futures features add out-of-sample value after latency and alignment costs.
6. Do not claim access to hidden liquidity, institutional positions or a complete global order book.

## 4. Sources

1. World Gold Council, “Gold Trading in the Wholesale Market” — explains OTC bilateral trading and exchange centralisation: https://www.gold.org/about-us/what-we-do/market-infrastructure/gold-trading-wholesale-market
2. World Gold Council, “Gold Trading and the Global Gold Market” — describes major gold trading centres and the role of COMEX futures in price discovery: https://www.gold.org/gold-market-structure/global-gold-market

## 5. Open research questions

- Which data sources can legally and reliably provide timestamped XAUUSD bid/ask history at the resolution needed for the chosen holding periods?
- Is a separate COMEX GC/MGC futures feed useful as a supplementary feature source, after basis and timing effects are modelled?
- How stable are provider-specific spread and quote-update patterns across sessions, news events and abnormal market conditions?
