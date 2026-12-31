# The gold page and the silver page, section by section

Read from `index.html` and `scripts/build_hi_page.py` on 2026-12-29; checked again on 2026-12-31. "Published data" means a file already in `data/`.

| Gold page | Silver page | Where its data comes from |
|---|---|---|
| Today's price, change, freshness | yes | `silver_rate.json` (IBJA; per kg, 10 g and gram) |
| Price in shops (the gold headline) | built, switched off: one jeweller's listed rate above IBJA's, flag `silver_shop_price` | `silver_shop.json`, `ml/silver_shop.py`, ADR 059 |
| Forecast and range | "being tested", no number and no direction | ADR 088's look decides |
| Buying verdict | no: it rests on the gold range model | none |
| Cards: 7-day average, 30-day average, 30-day floor | yes, without the green and amber tint | `silver_history.json` |
| Other purities (24K, 18K) | 925 is a choice in the cost sum | arithmetic on the 999 rate |
| How much would you pay? | yes: weight, purity, making charge, 3% GST | `silver_rate.json`, `docs/GST_ON_JEWELLERY.md` |
| Making charge by type of jewellery | no: no source for silver, so the reader types their own | none |
| Tools (bill checker, old gold) | no: both are built for gold carats | none |
| Weekly summary | yes: one computed line, no advice | `silver_history.json` |
| How today's price compares (range of 90 days) | no: the published history is short | later, from `silver_history.json` |
| What's moving the price? | yes: 30-day change of world silver in dollars, the rupee and IBJA's rate | `silver_movers.json`, `ml/silver_movers.py` |
| Price trend chart | yes | `silver_history.json` |
| History table | yes | `silver_history.json` |
| How we know | yes, "About this rate" (source, days covered, the 15% check). Accuracy tables have nothing to hold until ADR 088's look | none |
| Track record of the forecast | no: there is no silver forecast yet | ADR 088 |
| Share text | yes | what the page shows |
| Share picture | yes, `og-silver.png`: fixed text with no price, so it cannot go stale (the gold one is redrawn with the price) | none |
| Section bar, header, language, theme | yes | none |

`silver_history: false` in `flags.js` removes the chart, the table, the cards and the weekly line together.
