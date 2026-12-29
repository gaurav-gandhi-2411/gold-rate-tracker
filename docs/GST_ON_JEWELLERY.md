# GST on a jewellery bill: what the official texts say

Read on 2026-12-26 for the bill checker (`computeBillCheck` in `tools.js`). The page states only what is
confirmed here. This is a reading of the texts, not tax advice.

## What the page uses

| Point | What the page does | Source |
|---|---|---|
| Rate on finished jewellery | 3% (1.5% central + 1.5% state) | 1, 2 |
| Making charge, bundled or shown separately | taxed with the gold, 3% on the total | 1 |
| Stones set in the piece | part of the jewellery's value, 3% on the total | our reading of 1 ("total transaction value of jewellery", in a question that covers diamond jewellery) and 3 |
| Hallmarking and other charges | the reader chooses: 3% with the rest, or GST already in the amount | 3, 4 |
| Loose stones; making on the buyer's own gold | not covered, and the page says so | see "Not confirmed" |

## The texts

1. **CBIC, "Gems and jewellery" sectoral FAQ, Question 7** (hosted by the
   [GST Council](https://www.gstcouncil.gov.in/sites/default/files/2024-02/sectoral-fq-gems-jewellery.pdf), page 4).
   A seller asks about a gold chain with a gold value of Rs 28,000 and making charges of Rs 2,000: 3% on the
   total, or 3% on the gold and 5% on making?
   > Answer: GST is payable at the rate of 3% of the total transaction value of jewellery, whether the making
   > charge is shown separately or not.

   The question covers "Gold, Diamond or Silver Jewellery to the end consumer". The 5% rate in the same FAQ is
   for a job worker, who "if registered, would be required to pay GST at the rate of 5% on job charges only".

2. **Notification 9/2025-Central Tax (Rate), 17 September 2025**
   ([copy on the Karnataka GST site](https://gst.karnataka.gov.in/Documents/NOTIFICATIONS/CTR0918925.pdf)).
   > (iv) 1.5 per cent. in respect of goods specified in Schedule IV

   Schedule IV, S. No. 10: "7113 Articles of jewellery and parts thereof, of precious metal or of metal clad with
   precious metal". The state tax is the same again, so 3%.

   Later amendments: [01/2026](https://gst.karnataka.gov.in/Documents/NOTIFICATIONS/CTR014426.pdf) and
   [02/2026](https://gst.karnataka.gov.in/Documents/NOTIFICATIONS/CTR0231126.pdf) were read and do not touch heading
   7113. 19/2025 (31 December 2025) was read only through official summaries, which describe tobacco and pan masala.

3. **CGST Act 2017** ([text as amended to 1 January 2022](https://cbic-gst.gov.in/pdf/CGST-Act-2017-amended-01012022.pdf)).
   - Section 15(2)(c): the value of a supply includes "incidental expenses, including commission and packing, charged
     by the supplier to the recipient of a supply and any amount charged for anything done by the supplier in
     respect of the supply of goods or services or both at the time of, or before" delivery.
   - Section 8(a): a composite supply "shall be treated as a supply of such principal supply".

   Our reading: hallmarking charged by the jeweller before delivery is part of the jewellery's value, so 3%. No
   official text naming hallmarking on a consumer's bill was found, and bills differ. That is why the page asks
   instead of stating a rate.

4. **BIS, guidelines for jewellers**
   ([2026 copy](https://www.bis.gov.in/wp-content/uploads/2026/07/Guidelines-for-Jewellers.pdf), 7.3): a bill for hallmarked
   articles must show a separate description of each article, net weight, purity in carat and fineness, and the
   hallmarking charge.

## Silver (read again on 2026-12-29, for the silver page's cost sum)

The silver page adds 3% GST on the silver and the making charge together. Both texts above cover it:

- Text 1: Question 7 names "Gold, Diamond or Silver Jewellery to the end consumer", so its answer (3% of the total,
  whether or not making is shown separately) is about silver jewellery too.
- Text 2, Schedule IV (1.5% central, so 3% in all) also lists heading 7106 (silver, unwrought, semi-manufactured or
  powder), 7114 (silversmiths' wares) and 7118 (coin), next to 7113 (jewellery).

The rate for the metal is IBJA's for 999 silver. For 925 the page takes 925/999 of it; that is arithmetic, not a
rate IBJA publishes.

## Not confirmed, so not stated on the page

- The GST rate a buyer pays when they bring their own gold and pay only for making. The 5% job-work answer above is
  about a jewellery manufacturer's job worker.
- Fineness numbers next to the purity choice: BIS lists 24K as 995, shops often print 999, so the page shows only the carat.
- The rate a hallmarking centre charges the jeweller. Only non-official sites were found for it.

## When to re-read this

After any GST Council meeting that changes Schedule IV, and before changing `CALC_GST_PCT` or `JOB_WORK_GST_PCT`.
