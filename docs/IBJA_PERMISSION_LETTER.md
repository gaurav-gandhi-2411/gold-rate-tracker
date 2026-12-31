# The permission request to IBJA (a draft for GG to send, or not)

CC has sent nothing and will not. Read it, change what you like, and send it from your own address.

- **To:** `info@ibja.in`
- **Cc:** `nagaraj.iyer@ibja.in`
- **Where the addresses are from (read 2026-12-27):** both are on IBJA's contact page, https://ibja.co/Contact.aspx. IBJA's Terms and Conditions there give `info@ibja.in` for questions about the terms. IBJA names `nagaraj.iyer@ibja.in` for its rates and API, there and on its API site, https://www.indiagoldratesapi.com/.
- **You can send it now.** The silver rate it describes went live on 28 December 2026 (#5213). Point 4 also describes the silver chart: send it once /silver/ is live.

> **Subject:** Request for written permission to show IBJA gold and silver rates on a free website
>
> Dear IBJA team,
>
> My name is Gaurav Gandhi. I am an individual developer, and I run a free website that helps people in India understand the gold price before they buy jewellery:
>
> https://gaurav-gandhi-2411.github.io/gold-rate-tracker/
>
> The site is not a business. It is free, has no ads and no sign-up, and sells nothing.
>
> It uses the rates you publish on ibjarates.com. This is what it shows:
>
> 1. Gold: an estimated shop price per gram for 22K, 24K and 18K. It is worked out from your afternoon rate and adjusted to the level of shop prices. The page calls it an estimate and does not show your own rate figure. When Tanishq's listed price is available, the top of the page shows that price instead.
> 2. Gold history: a chart and a table of the same estimates, daily from 1 June 2026, and one point a month for most earlier months back to January 2022.
> 3. Gold, next rate: a range for your next rate, at the level of shop prices, and a chart comparing past estimates with the rate that followed.
> 4. Silver, on its own page: your latest silver 999 rate without GST, per kg, per 10 g and per gram, with its date and its change since the previous day, and a chart of your afternoon silver rates since 28 August 2026, one rate per publishing day. The numbers behind the chart are in a public file on the website. So your silver rate history is published now, without your permission so far. If you want it taken down, I will do so as soon as you tell me.
>
> Because the adjustment is a simple one, your gold rate could be worked out from the estimates.
>
> The site's program reads your public rates page about 8 to 12 times a day, twice each time. The page is updated when you publish a new rate.
>
> The foot of the page names IBJA as the source, with a link to ibjarates.com. I will gladly use any other wording or link you prefer.
>
> May I have your written permission:
>
> (a) to keep showing the above, and
> (b) to show a chart of your past gold rates too, with IBJA named as the source?
>
> If you allow this on certain conditions, please tell me what they are. If you would like anything changed or removed, tell me and I will do it promptly.
>
> Thank you for your time.
>
> Gaurav Gandhi
> [the email address or phone number you want them to reply to]

**How each statement was checked (2026-12-27):**

| Statement | Check |
|---|---|
| Free, no ads, no sign-up | The live page has none; README says the same. "Sells nothing" and "not a business" are yours to confirm |
| Shop-price estimate for 22K, 24K, 18K; IBJA's own figure not shown | Read the live page with every section open, and every line of How we know that names a rate, IBJA or a source. On 27 December the top price was Tanishq's listed rate |
| Daily from 1 June 2026, monthly back to January 2022 | `data/ibja_derived_prices.json`: 142 days, first 1 June, last 24 December. `data/long_history_monthly.json`: 41 of the 53 months from January 2022 to May 2026 |
| A range for the next rate, and a chart of past estimates | On the live page |
| Silver page: rate, change, chart since 28 August 2026, public file | `data/silver_history.json`: 80 days, first 28 August, last 28 December; `silver.js` draws it (2026-12-29) |
| 8 to 12 reads a day | Price runs on 21, 22, 23, 24 and 26 December: 12, 8, 8, 8, 12. Each reads the page once for gold, and once more for silver after #5213. A failed read is tried again |
| Source named and linked at the foot of the page | On the live page |

**One thing the letter leaves out, for you to decide:** IBJA's own gold rates are encrypted in the repository since 9 October 2026, but older copies are still in its public git history (ADR 060). If you want to tell IBJA, add: "The site's code is public. Older versions of it, from before 9 October 2026, still contain a file of your gold rates." CC's suggestion is to add it, because they can find it themselves.
