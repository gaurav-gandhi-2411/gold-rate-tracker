# Contested lines (ta)

LLM consensus, not native review. Every line that at least one kept judge scored below 4 on a question. Scores are in the order natural, correct, glossary, grammar.

| Line | English | Text | Flagged by |
|---|---|---|---|
| `accSummaryLinkText` | See the numbers behind this → | இதற்கான எண்களைப் பாருங்கள் (ஆங்கிலத்தில்) → | gemma2:9b [3, 4, 5, 5]: Good, but could be more natural; qwen2.5:14b [3, 4, 5, 5]: Avoids literal translation, keeps placeholders; claude-sonnet [5, 3, 5, 5]: adds claim (ஆங்கிலத்தில்) not in English source |
| `pwaHelpBtnTitle` | About auto-refresh | தானாகப் புதுப்பிப்பது பற்றி | gemma2:9b [3, 1, 5, 5]: Missing 'gold rate' context; qwen2.5:14b [2, 1, 5, 3]: Improve clarity and context |
| `calcPresetCustom` | Custom | வேறு செய்கூலி | gemma2:9b [1, 1, 1, 5]: Too short, doesn't convey meaning; qwen2.5:14b [2, 1, 1, 3]: Incorrect, lacks context |
| `calcRowGoldValue` | Gold value | தங்கத்தின் மதிப்பு | gemma2:9b [3, 5, 5, 5]: Good, but could be more natural; qwen2.5:14b [2, 3, 1, 4]: uses wrong glossary term, not natural |
| `billMakingUnitLabel` | How making is charged | செய்கூலி எப்படிக் கணக்கிடப்பட்டுள்ளது | gemma2:9b [3, 4, 5, 5]: Good, but could be more natural; qwen2.5:14b [2, 3, 5, 3]: Improves clarity, fix tense |
| `billOtherGstOwn` | Already in the amount I typed | நான் உள்ளிட்ட தொகையில் ஏற்கனவே சேர்ந்துள்ளது | gemma2:9b [2, 1, 5, 3]: Too formal, 'சேர்ந்துள்ளது' is not common; qwen2.5:14b [3, 2, 5, 4]: Literal, missing context |
| `billAddsUp` | The bill adds up (within ₹{tol}). | பில் கணக்கு சரியாக உள்ளது (₹{tol} வித்தியாசத்துக்குள்). | gemma2:9b [3, 4, 5, 5]: A bit formal, but understandable. 'வித்தியாசத்துக்குள்' is a bit awkward; qwen2.5:14b [3, 4, 5, 5]: Slightly formal, no glossary issues |
| `billMakingAt5` | The extra matches 5% GST on the making charge instead of 3%. The tax department's answer is 3% on the whole jewellery value, even when making is shown separately. | செய்கூலிக்கு 3% GST-க்குப் பதிலாக 5% போட்டால் வரும் தொகையுடன் இந்த வித்தியாசம் ஒத்துப்போகிறது. செய்கூலியைத் தனியாகக் காட்டினாலும் நகையின் முழு மதிப்புக்கும் 3% என்பதே வரித்துறையின் பதில். | gemma2:9b [3, 3, 5, 4]: Good but lacks natural flow; qwen2.5:14b [3, 4, 4, 5]: Improves clarity, slightly rephrase |
| `billRateHigher` | Gold rate: ₹{diff} per gram ({pct}%) above {source} for {karat}K, ₹{rate} per gram. | தங்கம் விலை: {karat} காரட்டுக்கு ஒப்பிட்ட விலையான ₹{rate} ஐ விட கிராமுக்கு ₹{diff} ({pct}%) அதிகம் ({source}). | gemma2:9b [3, 4, 5, 4]: A bit stiff, but understandable; qwen2.5:14b [3, 4, 5, 4]: rephrase for clarity |
| `billRateLower` | Gold rate: ₹{diff} per gram ({pct}%) below {source} for {karat}K, ₹{rate} per gram. | தங்கம் விலை: {karat} காரட்டுக்கு ஒப்பிட்ட விலையான ₹{rate} ஐ விட கிராமுக்கு ₹{diff} ({pct}%) குறைவு ({source}). | gemma2:9b [3, 4, 5, 4]: A bit stiff, but understandable; qwen2.5:14b [3, 4, 5, 4]: rephrase for clarity |
| `oldGoldCutLabel` | Shop's deduction (%) | கடையின் பிடித்தம் (%) | gemma2:9b [3, 5, 5, 5]: Clear, concise, uses glossary term; qwen2.5:14b [4, 5, 3, 5]: Deduction better than charge, no glossary term |
| `oldGoldInvalid` | Check the marked number: weight and rate must be above 0, the deduction 0 to 100, and the price 0 or more. | குறிக்கப்பட்ட எண்ணைச் சரிபாருங்கள்: எடையும் விலையும் 0-க்கு மேல், பிடித்தம் 0 முதல் 100 வரை, புதிய நகையின் விலை 0 அல்லது அதற்கு மேல் இருக்க வேண்டும். | gemma2:9b [3, 2, 5, 4]: Deduction is unclear, 'new jewelry' is not the intended meaning; qwen2.5:14b [3, 2, 2, 4]: Improves clarity, fix glossary terms |
| `oldGoldFull` | Value before any deduction | பிடித்தத்துக்கு முன் மதிப்பு | gemma2:9b [3, 4, 5, 5]: Good, but 'பிடித்தத்துக்கு' is a bit formal; qwen2.5:14b [3, 2, 5, 4]: Uses glossary, but context unclear |
| `oldGoldNeedCut` | Type the shop's deduction to see the value after it. | பிடித்தத்துக்குப் பிந்தைய மதிப்பைப் பார்க்க, கடையின் பிடித்தத்தை உள்ளிடுங்கள். | gemma2:9b [3, 4, 5, 5]: A bit formal, but understandable; qwen2.5:14b [3, 2, 1, 3]: Improves clarity, fix glossary |
| `oldGoldCutRow` | Deduction ({pct}%) | பிடித்தம் ({pct}%) | gemma2:9b [3, 5, 5, 5]: Good, but a bit formal; qwen2.5:14b [2, 3, 1, 4]: Deduction is not பிடித்தம் |
| `silverScope` | A shop's price can be different: GST and any making charge come on top. We make no forecast for silver. | கடையில் விலை வேறாக இருக்கலாம்: GST-யும் செய்கூலியும் தனியாகச் சேரும். வெள்ளி விலைக்கு நாங்கள் எந்தக் கணிப்பும் தருவதில்லை. | gemma2:9b [4, 3, 5, 5]: Uses 'கணிப்பு' instead of 'மதிப்பீடு'; qwen2.5:14b [3, 3, 2, 4]: Improves glossary, natural flow |
| `commentaryAriaLabel` | Market commentary | இன்றைய விலை பற்றிய குறிப்பு | gemma2:9b [3, 4, 5, 5]: Good, but could be more specific; qwen2.5:14b [3, 2, 1, 4]: Uses wrong glossary term, literal translation |
| `goodPriceHeading` | How today's price compares | இன்றைய விலை அதிகமா, குறைவா | gemma2:9b [2, 1, 5, 5]: Too colloquial, misses the comparison point; qwen2.5:14b [2, 2, 1, 3]: Improvement needed in all areas |
| `rangeToggleAriaLabel` | Chart time range | வரைபடத்தின் காலம் | gemma2:9b [3, 4, 5, 5]: Good, but 'வரைபடத்தின் காலம்' is a bit formal; qwen2.5:14b [2, 3, 5, 5]: Lacks context, no glossary terms needed |
| `rangeAll` | All | எல்லாம் | gemma2:9b [1, 1, 1, 1]: Too short to judge naturalness; qwen2.5:14b [3, 3, 5, 5]: Expand for clarity |
| `thWhen` | When | எப்போது | gemma2:9b [1, 1, 1, 5]: Too short to judge naturalness; qwen2.5:14b [1, 1, 5, 5]: Doesn't match context, too vague |
| `loadingText` | Loading… | ஏற்றப்படுகிறது… | gemma2:9b [3, 5, 5, 5]: Accurate, but lacks vibrancy; qwen2.5:14b [1, 1, 5, 2]: Doesn't match context, grammatically incorrect |
| `historyCardsAriaLabel` | Price readings | பதிவான விலைகள் | gemma2:9b [3, 5, 5, 5]: Good, but 'பதிவான' is a bit formal; qwen2.5:14b [2, 3, 1, 4]: Uses wrong glossary term, awkward phrasing |
| `methodologySummary` | How this works | இது எப்படி வேலை செய்கிறது | gemma2:9b [3, 5, 5, 5]: Direct translation, but natural; qwen2.5:14b [3, 3, 5, 4]: Improve natural flow, clarify context |
| `bottomNavAriaLabel` | Page sections | பக்கத்தின் பகுதிகள் | gemma2:9b [3, 5, 5, 5]: Literal, but accurate; qwen2.5:14b [2, 3, 5, 4]: Literal, no context fit |
| `verdictHeadlineFlat` | Steady this week | இந்த வாரம் பெரிய மாற்றம் இல்லை | gemma2:9b [3, 2, 5, 5]: Literal, not shopper-like; qwen2.5:14b [4, 3, 5, 5]: Avoids financial jargon, keeps placeholders |
| `verdictHeadlineFlatDayMove` | Flat week, big latest change | வாரத்தில் சிறிய மாற்றம், சமீபத்தில் பெரிய மாற்றம் | gemma2:9b [3, 4, 5, 5]: Good, but 'latest' is vague, 'recent' better; qwen2.5:14b [4, 3, 5, 5]: Week flat, recent big change |
| `verdictLeadCheap` | You're paying less than usual this month | இந்த மாதம் வழக்கத்தை விட விலை குறைவு | gemma2:9b [3, 4, 5, 4]: Good, but 'விலை குறைவு' is a bit formal; qwen2.5:14b [3, 2, 5, 4]: Improves clarity, corrects meaning |
| `proofLineCheaper` | Cheaper than on {days} of the {total} official-rate days in the past month. | கடந்த ஒரு மாதத்தில் அதிகாரப்பூர்வ விலை வெளியான {total} நாட்களில், {days} நாட்களை விட விலை குறைவு. | gemma2:9b [3, 4, 5, 4]: A bit formal, but understandable; qwen2.5:14b [3, 4, 5, 4]: Improves flow, keep placeholders |
| `proofLinePricier` | Pricier than on {days} of the {total} official-rate days in the past month. | கடந்த ஒரு மாதத்தில் அதிகாரப்பூர்வ விலை வெளியான {total} நாட்களில், {days} நாட்களை விட விலை அதிகம். | gemma2:9b [3, 4, 5, 4]: Could be more concise; qwen2.5:14b [3, 4, 5, 4]: Improves flow, keep placeholders |
| `dataSuffNote` | Only {n} distinct days in the window — treat as indicative. | {n} நாட்களின் விலைகள் மட்டுமே உள்ளன; தோராயமாக எடுத்துக்கொள்ளுங்கள். | gemma2:9b [3, 4, 5, 5]: Good, but 'தோராயமாக எடுத்துக்கொள்ளுங்கள்' is a bit formal; qwen2.5:14b [4, 3, 2, 4]: Improves clarity, uses glossary |
| `reliabilityUnknown` | Still building a track record for this — check back later. | இது எவ்வளவு சரியாக இருக்கிறது என்பதை இன்னும் கணக்கிட்டு வருகிறோம். பிறகு பாருங்கள். | gemma2:9b [3, 4, 5, 5]: Good attempt, but could be more natural; qwen2.5:14b [3, 2, 5, 4]: Improve clarity and context fit |
| `band90dCheaper` | Over the past 90 days: cheaper than {pct}% of the {n} days. | கடந்த 90 நாட்களில்: விலை உள்ள {n} நாட்களில் {pct}% நாட்களை விட குறைவு. | gemma2:9b [3, 4, 5, 4]: A bit stiff, but understandable; qwen2.5:14b [3, 4, 5, 4]: Improves flow, keep placeholders |
| `band90dMoreExpensive` | Over the past 90 days: more expensive than {pct}% of the {n} days. | கடந்த 90 நாட்களில்: விலை உள்ள {n} நாட்களில் {pct}% நாட்களை விட அதிகம். | gemma2:9b [3, 4, 5, 4]: A bit stiff, but understandable; qwen2.5:14b [3, 4, 5, 4]: Improves flow, keep tense consistent |
| `fusionSourceGrt` | GRT | GRT | gemma2:9b [1, 1, 1, 1]: Too short to judge; qwen2.5:14b [3, 3, 3, 3]: Improve natural and glossary usage |
| `freshnessAwaiting` | Awaiting first reading | விலை வரவில்லை | gemma2:9b [1, 1, 1, 1]: Too short, doesn't convey meaning; qwen2.5:14b [1, 1, 1, 2]: Literal translation, no glossary terms |
| `freshnessNotUpdating` | Not updating · {rel} | பழையது · {rel} | gemma2:9b [1, 1, 5, 5]: <=12 words; qwen2.5:14b [1, 1, 5, 5]: Uses correct terms, but meaning is wrong |
| `longHistoryLabel` | Monthly sample | மாதத்துக்கு ஒரு விலை | gemma2:9b [2, 1, 1, 3]: Missing 'sample' and 'gold rate'; qwen2.5:14b [2, 3, 1, 3]: Improves vocabulary and context fit |
| `driverPartRupeeAdded` | a weaker rupee added about ₹{inr} | ரூபாய் மதிப்பு குறைந்ததால் சுமார் ₹{inr} கூடியது | gemma2:9b [3, 4, 5, 5]: A bit formal, but understandable; qwen2.5:14b [4, 3, 1, 5]: Improves glossary, context |
| `driverPartRupeeTookOff` | a stronger rupee took off about ₹{inr} | ரூபாய் மதிப்பு உயர்ந்ததால் சுமார் ₹{inr} குறைந்தது | gemma2:9b [3, 2, 5, 4]: Literal translation, 'took off' unclear; qwen2.5:14b [4, 3, 5, 5]: Improves clarity, keep placeholders |
| `accSummaryDirectionOff` | We don't guess whether prices will rise or fall next. | அடுத்து விலை உயருமா குறையுமா என்று நாங்கள் கணிப்பதில்லை. | gemma2:9b [3, 1, 5, 5]: Kept 'next', but 'guess' is not 'கணிப்பு'; qwen2.5:14b [2, 3, 1, 3]: Improvement needed |
| `nrRowHours` | {h} h before the official rate | அதிகாரப்பூர்வ விலைக்கு {h} மணி நேரம் முன் | gemma2:9b [3, 4, 5, 4]: A bit formal, but understandable; qwen2.5:14b [3, 4, 5, 5]: Literal but understandable |
| `karatToggleAriaLabel` | Gold purity | தங்கத்தின் தூய்மை | qwen2.5:14b [3, 4, 1, 5]: Use '22 காரட்' instead |
| `appTitle` | Gold Tracker | Gold Tracker | qwen2.5:14b [3, 5, 1, 5]: Gold Tracker is direct, no glossary |
| `refreshLabel` | Refresh data | விலையைப் புதுப்பி | qwen2.5:14b [3, 2, 5, 5]: Use தங்கம் விலை புதுப்பித்து |
| `pwaHelpBtnLabel` | About auto-refresh on iPhone | iPhone-இல் தானாகப் புதுப்பிப்பது பற்றி | qwen2.5:14b [3, 3, 5, 4]: Improvement needed in natural flow |
| `installPromptText` | Add this to your Home Screen for quicker access: tap <strong>Share</strong>, then <strong>Add to Home Screen</strong>. | எளிதாகத் திறக்க இதை முகப்புத் திரையில் சேர்க்கலாம்: <strong>Share</strong> ஐ அழுத்தி, பிறகு <strong>Add to Home Screen</strong> ஐ அழுத்துங்கள். | qwen2.5:14b [3, 2, 5, 4]: Literal, lacks context clarity |
| `shareLabel` | Share | பகிர் | qwen2.5:14b [1, 1, 5, 1]: Completely wrong, no glossary terms needed for 'Share' |
| `shareCopied` | Link copied! | இணைப்பு நகலெடுக்கப்பட்டது! | qwen2.5:14b [2, 1, 5, 3]: Literal translation, no context fit |
| `shareCopyLink` | Copy link | இணைப்பை நகலெடு | qwen2.5:14b [3, 4, 5, 5]: Literal, no glossary issues |
| `heroAriaLabel` | Current 22K gold price and buying verdict | இன்றைய 22 காரட் தங்கம் விலையும் அது எப்படி இருக்கிறது என்பதும் | gemma2:9b [3, 3, 5, 4]: Good start, but lacks context |
| `sinceDate` | since {date} | {date} முதல் | qwen2.5:14b [2, 3, 5, 4]: missing 'since' |
| `sparklineLabelLeft` | 7 days | 7 நாட்கள் | qwen2.5:14b [3, 4, 5, 5]: Use வாரம் for week context |
| `cmpHeading7d` | vs 7-day avg | 7 நாள் சராசரியை விட | qwen2.5:14b [3, 3, 5, 4]: Improves natural flow, correct grammar |
| `cmpHeading30d` | vs 30-day avg | 30 நாள் சராசரியை விட | qwen2.5:14b [3, 4, 5, 5]: Improves readability, use 'இந்த நாளில் போன்று' |
| `cmpHeadingFloor` | 30-day floor | 30 நாள் குறைந்த விலை | qwen2.5:14b [2, 3, 1, 4]: Uses wrong glossary term, awkward phrasing |
| `calcAriaLabel` | Purchase cost calculator | நகை வாங்கும் செலவைக் கணக்கிடும் கருவி | qwen2.5:14b [3, 2, 1, 4]: Improves with glossary terms |
| `calcGramsAriaLabel` | Quantity in grams | எடை, கிராமில் | qwen2.5:14b [3, 4, 5, 5]: Use திறப்புக் கொதிப்பு instead of எடை |
| `calcPresetsLegend` | Jewellery type | நகை வகை | qwen2.5:14b [3, 4, 1, 5]: Uses wrong glossary term, lacks context clarity |
| `calcPresetCoins` | Coins & plain chains | நாணயங்கள், சாதாரண சங்கிலிகள் | qwen2.5:14b [3, 4, 1, 5]: Uses non-glossary terms, contextually odd |
| `calcPresetCoinsRange` | 3–8% of gold value, typically 5% | தங்கத்தின் மதிப்பில் 3–8%, வழக்கமாக 5% | qwen2.5:14b [4, 5, 3, 5]: Improves gold rate to தங்கம் விலை |
| `calcPresetPlainRange` | 8–12% of gold value, typically 10% | தங்கத்தின் மதிப்பில் 8–12%, வழக்கமாக 10% | qwen2.5:14b [4, 4, 2, 5]: uses wrong glossary term |
| `calcPresetIntricateRange` | 15–25% of gold value, typically 20% | தங்கத்தின் மதிப்பில் 15–25%, வழக்கமாக 20% | qwen2.5:14b [4, 5, 3, 5]: Improves glossary term |
| `calcPresetCustomHint` | Know your jeweller's exact rate? Enter it below. | உங்கள் நகைக்கடையின் செய்கூலி தெரியுமா? கீழே உள்ளிடுங்கள். | claude-sonnet [5, 2, 5, 5]: says making charge; English asks about jeweller's rate |
| `calcMakingModePct` | % of gold value | தங்கத்தின் மதிப்பில் % | qwen2.5:14b [2, 3, 1, 3]: Improves with glossary terms |
| `calcRowGst` | GST ({pct}%) | GST ({pct}%) | qwen2.5:14b [1, 5, 5, 5]: Literal, no context |
| `calcRateUsedFusion` | Rate used: 22K ₹{rate}/g — market-consensus estimate | பயன்படுத்திய விலை: 22 காரட், கிராமுக்கு ₹{rate} (பல கடைகளின் விலையை வைத்து மதிப்பீடு) | gemma2:9b [4, 3, 5, 4]: Good, but 'market-consensus estimate' is awkward |
| `calcStaleNote` | Uses the last confirmed price, from {rel}. | கடைசியாக உறுதி செய்த விலையை வைத்துக் கணக்கிட்டது ({rel}). | qwen2.5:14b [4, 3, 5, 4]: Improve clarity, keep placeholders |
| `calcEstimateStoresVary` | Estimate — stores vary. | இது மதிப்பீடு. கடைக்குக் கடை விலை மாறும். | qwen2.5:14b [4, 3, 2, 4]: Improves glossary, context clarity |
| `calcDisclaimer` | Your jeweller's bill will differ — hallmarking (HUID) fees, stones, wastage and store pricing aren't included. | உங்கள் நகைக்கடையின் பில் தொகை வேறாக இருக்கும். ஹால்மார்க்கிங் (HUID) கட்டணம், கற்கள், சேதாரம், கடையின் சொந்த விலை ஆகியவை இதில் சேரவில்லை. | qwen2.5:14b [3, 4, 5, 5]: Improves colloquial tone |
| `calcEmptyState` | Enter a quantity to see the cost. | செலவைப் பார்க்க எடையை உள்ளிடுங்கள். | qwen2.5:14b [3, 2, 5, 4]: Uses 'weight' instead of 'quantity', lacks 'cost' |
| `billKaratLabel` | Purity | தூய்மை | gemma2:9b [3, 5, 5, 5]: Direct translation, but accurate |
| `billMakingUnitTotal` | ₹ in total | மொத்தமாக ₹ | qwen2.5:14b [3, 4, 5, 5]: Literal but acceptable |
| `billStonesLabel` | Stones set in the piece (₹) | நகையில் பதித்த கற்கள் (₹) | qwen2.5:14b [3, 2, 1, 4]: Improves clarity, uses glossary |
| `billOtherLabel` | Hallmarking and other charges (₹) | ஹால்மார்க்கிங் மற்றும் பிற கட்டணங்கள் (₹) | qwen2.5:14b [3, 4, 2, 5]: HALM mark term wrong, no glossary term used |
| `billOtherGstLabel` | GST on these other charges | இந்தப் பிற கட்டணங்களுக்கான GST | qwen2.5:14b [3, 4, 5, 5]: Avoids rejected terms, but sounds formal |
| `billOtherGstWith` | 3%, with the rest of the bill | 3%, பில்லின் மற்ற தொகையுடன் சேர்த்து | qwen2.5:14b [3, 4, 5, 4]: Improves clarity, minor errors |
| `billOtherRow` | Hallmarking and other charges | ஹால்மார்க்கிங் மற்றும் பிற கட்டணங்கள் | qwen2.5:14b [3, 4, 2, 5]: Uses ஹால்மார்க்கிங், no செய்கூலி |
| `billOtherRowOwnGst` | Hallmarking and other charges, GST included | ஹால்மார்க்கிங் மற்றும் பிற கட்டணங்கள், GST சேர்த்து | qwen2.5:14b [3, 4, 2, 5]: HALMARC term wrong, no glossary term for charges |
| `billRecomputed` | Our total | எங்கள் கணக்கில் மொத்தம் | qwen2.5:14b [3, 2, 5, 4]: Literal, missing context |
| `billRefTanishq` | Tanishq's listed rate on {date} | {date} அன்று Tanishq தளத்தில் இருந்த விலை | qwen2.5:14b [4, 5, 3, 5]: Improves gold rate term, uses Tanishq name |
| `billRateSame` | Gold rate: the same as {source} for {karat}K, ₹{rate} per gram. | தங்கம் விலை: {karat} காரட்டுக்கு ஒப்பிட்ட விலையும் இதுவும் ஒன்றே, கிராமுக்கு ₹{rate} ({source}). | gemma2:9b [3, 5, 5, 4]: A bit stiff, but understandable |
| `billRateUnknown` | We have no {karat}K rate to compare with right now. | ஒப்பிட {karat} காரட் விலை இப்போது எங்களிடம் இல்லை. | qwen2.5:14b [3, 4, 5, 4]: Improve flow, keep placeholders |
| `oldGoldHeading` | What is old gold worth in an exchange? | பழைய தங்கத்தை மாற்றினால் என்ன மதிப்பு கிடைக்கும்? | qwen2.5:14b [4, 3, 2, 5]: uses மதிப்பு instead of விலை |
| `oldGoldIntro` | Type the weight and purity of your old gold. We work out its value and, if you add a new piece, what is left to pay. Nothing you type leaves your device. | உங்கள் பழைய தங்கத்தின் எடையையும் தூய்மையையும் உள்ளிடுங்கள். அதன் மதிப்பைக் கணக்கிடுகிறோம்; புதிய நகையையும் சேர்த்தால், மீதி எவ்வளவு கொடுக்க வேண்டும் என்றும் சொல்கிறோம். நீங்கள் உள்ளிடுவது உங்கள் சாதனத்தை விட்டு வெளியே போகாது. | qwen2.5:14b [4, 4, 3, 5]: estimate term missed |
| `oldGoldCutHint` | What your shop takes off. Type 0 if it takes off nothing. | உங்கள் கடை பிடித்துக்கொள்ளும் அளவு. எதுவும் பிடிக்காவிட்டால் 0 என்று உள்ளிடுங்கள். | qwen2.5:14b [4, 4, 3, 5]: Avoids loanwords, minor glossary issue |
| `oldGoldNewLabel` | New piece: price without the exchange, before GST (₹), optional | புதிய நகை: மாற்றுத் தொகையைக் கழிக்காத, GST சேர்க்காத விலை (₹), விரும்பினால் | qwen2.5:14b [4, 4, 3, 5]: Improves gold rate term usage |
| `oldGoldNewRow` | New piece | புதிய நகை | qwen2.5:14b [4, 3, 5, 5]: context missing, direct translation |
| `oldGoldPay` | Left to pay | மீதி கொடுக்க வேண்டியது | qwen2.5:14b [2, 1, 5, 3]: Literal, incorrect meaning, poor grammar |
| `oldGoldLeftOver` | Old gold value left over | பழைய தங்கத்தின் மதிப்பில் மீதம் | qwen2.5:14b [3, 3, 1, 4]: uses wrong glossary term, needs context clarity |
| `oldGoldOwnRate` | Uses the rate you typed, ₹{rate} per gram. | நீங்கள் உள்ளிட்ட விலை பயன்படுத்தப்பட்டது, கிராமுக்கு ₹{rate}. | qwen2.5:14b [4, 5, 3, 5]: Improves gold rate term |
| `oldGoldExamples` | Two published examples, not a norm: in October 2025 Tanishq advertised <a>0% for a limited time</a>, and a <a>news report of 22 April 2026</a> said jewellers might take off 2 to 4% of the weight. Your shop's deduction can be different. | வெளியான இரண்டு உதாரணங்கள், பொது விதி அல்ல: அக்டோபர் 2025-இல் Tanishq <a>குறிப்பிட்ட காலத்துக்கு மட்டும் 0%</a> என்று விளம்பரம் செய்தது. <a>22 ஏப்ரல் 2026 தேதியிட்ட ஒரு செய்தி</a>, நகைக்கடைகள் எடையில் 2 முதல் 4% வரை பிடிக்கலாம் என்றது. உங்கள் கடையின் பிடித்தம் வேறாக இருக்கலாம். | qwen2.5:14b [4, 5, 3, 5]: Improves glossary, context clarity |
| `oldGoldGstNote` | GST is counted here on the full price of the new piece, not on the difference. That is our reading of the phone example in the <a>GST rules (rule 27)</a>. | இங்கே GST புதிய நகையின் முழு விலைக்கும் கணக்கிடப்படுகிறது, வித்தியாசத் தொகைக்கு மட்டும் அல்ல. <a>GST விதிகளில் (விதி 27)</a> உள்ள கைபேசி உதாரணத்தை நாங்கள் புரிந்துகொண்ட விதம் இது. | qwen2.5:14b [3, 4, 5, 4]: Improve flow, minor errors |
| `oldGoldScope` | The value changes with the purity, so use the one the shop measured. Stones and any other fee the shop charges are not included. | தூய்மை மாறினால் மதிப்பும் மாறும்; எனவே கடை அளந்து சொன்ன தூய்மையை உள்ளிடுங்கள். கற்களும் கடை வாங்கும் வேறு கட்டணங்களும் இதில் சேரவில்லை. | qwen2.5:14b [4, 4, 2, 5]: Improves glossary usage |
| `silverSource` | Silver 999, from IBJA, the jewellers' association whose gold rates we also use. Without GST. | வெள்ளி 999, IBJA வெளியிட்ட விலை. தங்கம் விலைக்கும் இதே நகை வியாபாரிகள் சங்கத்தின் விலையைப் பயன்படுத்துகிறோம். GST சேர்க்கவில்லை. | qwen2.5:14b [3, 4, 2, 4]: Improve silver term, add glossary terms |
| `silverPerKg` | per kg | கிலோவுக்கு | qwen2.5:14b [2, 1, 5, 5]: Uses kg, should be per gram |
| `silverWhenAm` | Morning rate of {date} | {date} காலை விலை | qwen2.5:14b [4, 4, 2, 5]: uses விலை instead of தங்கம் விலை |
| `silverWhenPm` | Afternoon rate of {date} | {date} பிற்பகல் விலை | qwen2.5:14b [3, 4, 1, 5]: uses wrong term for gold price |
| `silverUp#2` | ↑ ₹{delta} per kg ({pct}%) since {date} | ↑ {date} முதல் கிலோவுக்கு ₹{delta} ({pct}%) உயர்வு | qwen2.5:14b [3, 2, 1, 4]: Improves clarity, fix glossary |
| `silverDown#1` | ↓ ₹{delta} per kg ({pct}%) since yesterday | ↓ நேற்றிலிருந்து கிலோவுக்கு ₹{delta} ({pct}%) குறைவு | qwen2.5:14b [3, 4, 2, 4]: Improves natural flow, uses 'per gram' |
| `silverDown#2` | ↓ ₹{delta} per kg ({pct}%) since {date} | ↓ {date} முதல் கிலோவுக்கு ₹{delta} ({pct}%) குறைவு | qwen2.5:14b [2, 3, 1, 3]: Improper use of terms, grammatical issues |
| `silverSame#2` | No change since {date} | {date} முதல் மாற்றம் இல்லை | qwen2.5:14b [3, 4, 5, 5]: Slightly unnatural, missing glossary term |
| `silverLatest` | This is the latest rate we have. IBJA publishes none on weekends and holidays. | எங்களிடம் உள்ள புதிய விலை இதுதான். சனி, ஞாயிறு மற்றும் விடுமுறை நாட்களில் IBJA விலை வெளியிடுவதில்லை. | qwen2.5:14b [4, 5, 3, 5]: IBJA term not in glossary |
| `silverOld` | This rate is {days} days old, so it may be out of date. | இது {days} நாட்கள் பழைய விலை; இப்போது மாறியிருக்கலாம். | qwen2.5:14b [4, 3, 2, 4]: Improves glossary, correct days |
| `silverError` | We can't show the silver rate right now. | வெள்ளி விலையை இப்போது காட்ட முடியவில்லை. | qwen2.5:14b [3, 4, 1, 5]: silver rate not in glossary |
| `todaysReadEyebrow` | Today's read | இன்று ஒரு பார்வை | qwen2.5:14b [3, 4, 1, 4]: Improves with glossary terms |
| `modelSignalAriaLabel` | How today's price compares to recent history | சமீபத்திய விலைகளுடன் இன்றைய விலையின் ஒப்பீடு | qwen2.5:14b [3, 4, 2, 4]: Improve 'price history' term |
| `driverHeading` | What's moving the price? | விலை ஏன் மாறுகிறது? | qwen2.5:14b [3, 4, 1, 5]: Improves with glossary |
| `chartAriaLabel` | Price trend chart | விலைப் போக்கு வரைபடம் | qwen2.5:14b [2, 3, 1, 4]: Uses wrong glossary terms, unnatural phrasing |
| `priceTrendHeading` | Price trend | விலைப் போக்கு | qwen2.5:14b [2, 3, 1, 4]: Price trend -> தங்கம் விலை பா TN |
| `thDelta` | Change | மாற்றம் | gemma2:9b [1, 1, 1, 5]: Too short to judge naturalness |
| `trackRecordHeading` | A test on past days | கடந்த நாட்களில் ஒரு சோதனை | qwen2.5:14b [3, 3, 5, 4]: Literal, no glossary issues |
| `trackRecordChartAriaLabel` | Daily gap between the estimate and the official rate in a test on past days, with marks for days inside or outside the range | கடந்த நாட்களின் சோதனையில் மதிப்பீட்டுக்கும் அதிகாரப்பூர்வ விலைக்கும் தினமும் இருந்த வித்தியாசம்; வரம்புக்குள் அல்லது வெளியே வந்த நாட்களின் குறிகளுடன் | gemma2:9b [3, 4, 5, 4]: Good, but 'சோதனையில்' is formal |
| `navTrend` | Trend | போக்கு | qwen2.5:14b [2, 1, 5, 5]: Trend is not போக்கு |
| `navInfo` | Info | தகவல் | qwen2.5:14b [1, 1, 5, 5]: Literal translation, no glossary terms needed |
| `verdictHeadlineUnknown` | Not enough data yet | இன்னும் போதுமான விலைகள் இல்லை | qwen2.5:14b [2, 1, 5, 4]: Improves with context |
| `verdictReasonUnknown` | Check back once we've collected a few more readings. | இன்னும் சில விலைகள் பதிவான பிறகு பாருங்கள். | qwen2.5:14b [4, 3, 5, 5]: Avoids financial jargon, keeps placeholders |
| `verdictHeadlineDown` | Getting cheaper this week | இந்த வாரம் விலை குறைகிறது | qwen2.5:14b [4, 5, 3, 5]: Improves with glossary |
| `verdictReasonFlatBarely` | Barely moved this week. | இந்த வாரம் விலை பெரிதாக மாறவில்லை. | qwen2.5:14b [4, 4, 3, 5]: Improves gold rate to தங்கம் விலை |
| `verdictReasonFlatMoved#1` | Prices edged up ₹{amount} this week — within normal weekly movement. | இந்த வாரம் விலை ₹{amount} சற்று உயர்ந்தது. இது வழக்கமான வார மாற்றத்துக்குள்தான் இருக்கிறது. | qwen2.5:14b [4, 5, 3, 5]: Improves தங்கம் விலை instead of விலை |
| `verdictReasonFlatMoved#2` | Prices edged down ₹{amount} this week — within normal weekly movement. | இந்த வாரம் விலை ₹{amount} சற்று குறைந்தது. இது வழக்கமான வார மாற்றத்துக்குள்தான் இருக்கிறது. | qwen2.5:14b [4, 5, 3, 5]: uses ஸ்வர்ண மதிப்பு instead of தங்கம் விலை |
| `verdictReasonFlatDayMove#1` | The week is little changed (barely moved), but the shop rate rose ₹{amount} since yesterday. | வாரக் கணக்கில் பெரிய மாற்றம் இல்லை (விலை பெரிதாக மாறவில்லை), ஆனால் கடை விலை நேற்றிலிருந்து ₹{amount} உயர்ந்தது. | qwen2.5:14b [4, 5, 3, 5]: uses ஸ்வர்ண மதிப்பு instead of தங்கம் விலை |
| `verdictReasonFlatDayMove#2` | The week is little changed (edged up ₹{week}), but the shop rate fell ₹{amount} since {date}. | வாரக் கணக்கில் பெரிய மாற்றம் இல்லை (₹{week} சற்று உயர்ந்தது), ஆனால் கடை விலை {date} முதல் ₹{amount} குறைந்தது. | qwen2.5:14b [4, 4, 3, 5]: Improves gold rate term usage |
| `heroFallbackReason` | Awaiting first price reading. | முதல் விலைக்காகக் காத்திருக்கிறோம். | qwen2.5:14b [3, 2, 5, 4]: Improve natural flow, correct meaning |
| `noChangeLabel` | no change | மாற்றம் இல்லை | gemma2:9b [1, 1, 1, 1]: Literal translation, not natural |
| `cmpAtAvg` | at avg | சராசரி அளவில் | qwen2.5:14b [3, 2, 5, 4]: Average missing context, grammar issue |
| `cmpNotEnoughData` | not enough data | போதுமான விலைகள் இல்லை | qwen2.5:14b [2, 1, 5, 3]: Improves with context |
| `cmpAtLow` | at low | குறைந்த விலையில் | qwen2.5:14b [3, 2, 5, 5]: context unclear, needs label |
| `cmpAboveLowest` | above this month's lowest | இந்த மாதத்தின் குறைந்த விலையை விட அதிகம் | qwen2.5:14b [3, 3, 5, 4]: Improves clarity, slightly awkward |
| `readNoTrendCheap` | Today's price is on the low side for the month. | இந்த மாதக் கணக்கில் இன்றைய விலை குறைவாக உள்ளது. | qwen2.5:14b [4, 4, 3, 5]: குறைவாக உள்ளது is natural, but மாதக் கணக்கில் is not in glossary |
| `readNoTrendHigh` | Today's price is on the higher side for the month. | இந்த மாதக் கணக்கில் இன்றைய விலை அதிகமாக உள்ளது. | qwen2.5:14b [4, 4, 3, 5]: கணக்கில் can be avoided |
| `readCheapStillFalling` | Today's price is on the low side for the month, and it's still sliding — it hasn't leveled off yet. | இந்த மாதக் கணக்கில் இன்றைய விலை குறைவாக உள்ளது; இன்னும் குறைந்துகொண்டே வருகிறது. | qwen2.5:14b [4, 4, 3, 5]: Improves gold rate term |
| `readCheapSteadying` | Today's price is on the low side for the month, and it looks like it's steadying after a recent dip. | இந்த மாதக் கணக்கில் இன்றைய விலை குறைவாக உள்ளது; சமீபத்தில் குறைந்த பிறகு இப்போது பெரிதாக மாறவில்லை. | qwen2.5:14b [4, 4, 2, 5]: glossary terms missing |
| `readHighRising` | Today's price is on the higher side for the month, and it's still climbing. | இந்த மாதக் கணக்கில் இன்றைய விலை அதிகமாக உள்ளது; இன்னும் உயர்ந்துகொண்டே வருகிறது. | qwen2.5:14b [4, 5, 3, 5]: uses விலை instead of மதிப்பு |
| `readFlat` | Prices have been fairly steady this month — today sits around the usual range. | இந்த மாதம் விலையில் பெரிய மாற்றம் இல்லை; இன்றைய விலை வழக்கமான அளவில் உள்ளது. | qwen2.5:14b [4, 5, 3, 5]: Improves ஸ்வர்ண மதிப்பு to தங்கம் விலை |
| `verdictLeadBelowMid` | You're paying a little less than usual this month | இந்த மாதம் வழக்கத்தை விட விலை சற்று குறைவு | qwen2.5:14b [3, 2, 5, 4]: Improves clarity, corrects context |
| `verdictLeadMid` | You're paying about the usual amount this month | இந்த மாதத்தின் வழக்கமான விலையில் உள்ளது | gemma2:9b [3, 4, 5, 5]: A bit formal, but understandable |
| `supportLine1Mid` | Right around the middle for this month. | இந்த மாத விலைகளின் நடுப்பகுதியில் உள்ளது. | qwen2.5:14b [3, 4, 2, 5]: Avoids glossary terms, but grammatically sound |
| `goodPriceTomorrow` | Shop-price equivalent of the next official rate, as a range: <strong>₹{low}</strong> – <strong>₹{high}</strong>. | அடுத்த அதிகாரப்பூர்வ விலை, கடை விலை அளவில், ஒரு வரம்பாக: <strong>₹{low}</strong> – <strong>₹{high}</strong>. | gemma2:9b [3, 5, 5, 5]: A bit formal, but understandable |
| `directionUp` | World gold prices have moved since India's last official rate was set, so the next official rate is more likely to be <strong>higher</strong> (about {pct}% chance). | இந்தியாவின் கடைசி அதிகாரப்பூர்வ விலை வெளியான பிறகு உலகச் சந்தையில் தங்கம் விலை மாறியுள்ளது; எனவே அடுத்த அதிகாரப்பூர்வ விலை <strong>உயர</strong> வாய்ப்பு அதிகம் (சுமார் {pct}% வாய்ப்பு). | qwen2.5:14b [3, 4, 2, 4]: Improves glossary, natural tone |
| `directionWhy` | India's official rate follows world gold and the rupee with a delay. We do not predict gold prices themselves. | இந்தியாவின் அதிகாரப்பூர்வ விலை, உலகச் சந்தையின் தங்கம் விலையையும் ரூபாய் மதிப்பையும் சற்று தாமதமாகப் பின்தொடர்கிறது. உலகச் சந்தையில் தங்கம் விலையை நாங்கள் கணிப்பதில்லை. | qwen2.5:14b [3, 4, 4, 5]: Improvement needed in natural tone |
| `volNoteCalm` | Gold has been steadier than usual lately. Over the past month, its price typically went up or down by about ₹{z} in 5 days. | சமீபத்தில் தங்கம் விலை வழக்கத்தை விட குறைவாக ஏறி இறங்குகிறது. கடந்த ஒரு மாதத்தில் 5 நாட்களில் வழக்கமாகச் சுமார் ₹{z} உயர்ந்தது அல்லது குறைந்தது. | gemma2:9b [3, 4, 5, 4]: Good but 'வழக்கத்தை விட குறைவாக' is a bit formal |
| `reliabilityCoverage` | The real price has stayed inside the range we show about 7 times out of 10 so far. | இதுவரை உண்மையான விலை, நாங்கள் காட்டும் வரம்புக்குள் 10 முறைக்குச் சுமார் 7 முறை இருந்துள்ளது. | gemma2:9b [3, 5, 5, 4]: A bit formal, but understandable |
| `reliabilityCoverageLive` | This range was shown live on {n} days; the real price stayed inside it on {k} of them. | இந்த வரம்பை {n} நாட்கள் நேரடியாகக் காட்டினோம்; அவற்றில் {k} நாட்களில் உண்மையான விலை அதற்குள் இருந்தது. | qwen2.5:14b [4, 5, 3, 5]: Improves gold rate term usage |
| `reliabilityDriftWatch` | Recent accuracy has drifted a bit from the historical average — we're keeping an eye on it. | சமீபத்திய மதிப்பீடுகள் வழக்கத்தை விட சற்று அதிகமாக மாறுபடுகின்றன; கவனித்து வருகிறோம். | qwen2.5:14b [3, 3, 5, 4]: Improve natural flow, correct 'accuracy' |
| `trendCheapSteadying` | Cheap, and steadying — despite the recent dip, today's price is back close to its usual trend for the month. | விலை குறைவு, இப்போது பெரிதாக மாறவில்லை: சமீபத்தில் குறைந்தாலும், இன்றைய விலை இந்த மாதத்தின் வழக்கமான போக்குக்கு அருகில் வந்துள்ளது. | qwen2.5:14b [4, 4, 2, 5]: Improves with glossary terms |
| `trendFalling` | Prices have been slipping about ₹{slope} a day this month. | இந்த மாதம் விலை ஒரு நாளைக்குச் சுமார் ₹{slope} குறைந்து வருகிறது. | qwen2.5:14b [4, 5, 3, 5]: Improves gold rate term |
| `trendRising` | Prices have been climbing about ₹{slope} a day this month. | இந்த மாதம் விலை ஒரு நாளைக்குச் சுமார் ₹{slope} உயர்ந்து வருகிறது. | qwen2.5:14b [4, 5, 3, 5]: uses விலை instead of தங்கம் விலை |
| `trendFlat` | Prices have been steady this month, close to their usual trend. | இந்த மாதம் விலையில் பெரிய மாற்றம் இல்லை; வழக்கமான போக்குக்கு அருகில் உள்ளது. | qwen2.5:14b [4, 4, 3, 5]: Improves glossary term usage |
| `supportCheapNotAtSupport` | Cheap, but still {pct}% above its lowest price in 3 months (₹{low}). | விலை குறைவு; ஆனாலும் 3 மாதங்களின் மிகக் குறைந்த விலையை (₹{low}) விட {pct}% அதிகம். | qwen2.5:14b [3, 4, 2, 4]: Improves natural flow, uses glossary |
| `bannerTanishqLongSilent` | We haven't been able to read Tanishq's listed rate recently — the last successful check was {rel}. | சமீபத்தில் Tanishq தளத்தில் உள்ள விலையைப் படிக்க முடியவில்லை. கடைசியாகப் படித்தது {rel}. | qwen2.5:14b [4, 5, 2, 5]: uses விலை not தங்கம் விலை |
| `bannerFusion` | This is an estimated price based on other jewellers' rates ({sources}) — we couldn't reach Tanishq or the official rate just now. | இது மற்ற நகைக்கடைகளின் விலையை ({sources}) வைத்து மதிப்பிட்ட விலை. Tanishq விலையும் அதிகாரப்பூர்வ விலையும் இப்போது கிடைக்கவில்லை. | qwen2.5:14b [4, 4, 3, 5]: Tanishq term not in glossary |
| `unknownTime` | an unknown time | நேரம் தெரியவில்லை | qwen2.5:14b [2, 1, 5, 3]: context missing, unclear meaning |
| `fusionSourceMalabar` | Malabar | Malabar | qwen2.5:14b [1, 1, 1, 1]: No translation provided, just 'Malabar' |
| `fusionSourceFallback` | retail consensus | பல கடைகளின் விலை | qwen2.5:14b [3, 4, 1, 4]: uses wrong glossary term |
| `freshnessAsOfClose` | As of {weekday} close | {weekday} இறுதி விலை | qwen2.5:14b [4, 3, 1, 5]: uses price instead of gold rate, missing price |
| `freshnessConsensus` | Consensus estimate · {rel} | மதிப்பீடு · {rel} | claude-sonnet [5, 3, 5, 5]: drops 'consensus'; reads as plain estimate |
| `freshnessNotUpdatingAria` | Not updating, last updated {rel} | புதிய விலை வரவில்லை; கடைசியாகப் புதுப்பிக்கப்பட்டது {rel} | qwen2.5:14b [3, 2, 5, 4]: Improve natural flow, correct meaning |
| `freshnessStale` | Stale · {rel} | பழையது · {rel} | qwen2.5:14b [3, 2, 5, 5]: Uses correct glossary, but context wrong |
| `freshnessStaleAria` | Data stale, last updated {rel} | பழைய விலை; கடைசியாகப் புதுப்பிக்கப்பட்டது {rel} | qwen2.5:14b [3, 2, 3, 4]: Improves clarity, fix glossary |
| `heroTanishqLastRate` | Tanishq's listed rate, checked {when}: ₹{price} | Tanishq தளத்தில் உள்ள விலை; பார்த்தது {when}: ₹{price} | qwen2.5:14b [4, 5, 3, 5]: Improves gold rate term |
| `whenOnDate` | {time}, {date} | {date}, {time} | qwen2.5:14b [2, 3, 5, 4]: time order mismatch, date before time |
| `sparklineRange` | ₹{min} – ₹{max} | ₹{min} – ₹{max} | gemma2:9b [1, 5, 5, 5]: Directly translates the English, but lacks natural Tamil phrasing. |
| `sparklineAria#1` | 7-day price trend: up ₹{delta} | 7 நாள் விலைப் போக்கு: ₹{delta} உயர்வு | qwen2.5:14b [3, 4, 2, 5]: Improves natural flow, uses 'தங்கம் விலை' |
| `sparklineAria#2` | 7-day price trend: down ₹{delta} | 7 நாள் விலைப் போக்கு: ₹{delta} குறைவு | qwen2.5:14b [4, 4, 3, 5]: Improves gold rate term usage |
| `historySince` | Since {date} | {date} முதல் | qwen2.5:14b [3, 4, 5, 5]: Improves flow, keep date format |
| `historyRange` | {from} – {to} | {from} – {to} | qwen2.5:14b [3, 4, 2, 4]: Improves glossary usage, natural flow |
| `historyRangeCard` | {from}–{to} | {from}–{to} | qwen2.5:14b [3, 4, 2, 4]: Improves glossary adherence, natural flow |
| `historyNoReadings` | No readings yet. | இன்னும் விலைகள் இல்லை. | qwen2.5:14b [2, 1, 5, 3]: Improvement needed, lacks context |
| `historyShowLess` | Show less | குறைவாகக் காட்டு | qwen2.5:14b [2, 1, 5, 3]: Literal translation, poor context fit |
| `longHistoryNote` | Before June 2026 we only have scattered official-rate days, not daily ones, so these are approximate monthly samples. Each dot is the middle value of the days we have in that month (tap or hover to see how many). {without} of the {total} months have no data and so no dot. Dots are not joined. From June 2026 the line is daily. | ஜூன் 2026-க்கு முன் தினசரி விலைகள் எங்களிடம் இல்லை; சில நாட்களின் அதிகாரப்பூர்வ விலைகள் மட்டுமே உள்ளன. எனவே இவை தோராயமான மாத மாதிரிகள். ஒவ்வொரு புள்ளியும் அந்த மாதத்தில் எங்களிடம் உள்ள நாட்களின் நடு விலை (எத்தனை நாட்கள் என்று பார்க்கப் புள்ளியைத் தொடுங்கள்). {total} மாதங்களில் {without} மாதங்களுக்கு விலை இல்லை; அதனால் புள்ளியும் இல்லை. புள்ளிகள் கோட்டால் இணைக்கப்படவில்லை. ஜூன் 2026 முதல் கோடு தினசரி விலையைக் காட்டுகிறது. | qwen2.5:14b [3, 4, 2, 4]: Improves glossary, natural flow |
| `chartNoteTanishq` | Tanishq's listed rate | Tanishq தளத்தில் உள்ள விலை | qwen2.5:14b [2, 3, 1, 4]: Improves with glossary terms |
| `chartErrInRange` | Official rate inside the range | அதிகாரப்பூர்வ விலை வரம்புக்குள் | qwen2.5:14b [3, 4, 2, 5]: Improves glossary term usage |
| `chartErrOutRange` | Official rate outside the range | அதிகாரப்பூர்வ விலை வரம்புக்கு வெளியே | qwen2.5:14b [2, 3, 5, 4]: Literal, needs rephrasing |
| `chartErrTooHigh` | ₹{value} too high | மதிப்பீடு ₹{value} அதிகம் | qwen2.5:14b [2, 3, 1, 4]: Uses estimate term incorrectly |
| `chartErrTooLow` | ₹{value} too low | மதிப்பீடு ₹{value} குறைவு | qwen2.5:14b [2, 3, 1, 4]: Uses wrong glossary terms, adds 'estimate' |
| `chartTooltipLabeled` | {label}: ₹{value} | {label}: ₹{value} | gemma2:9b [1, 1, 1, 1]: No translation, just placeholder |
| `driverHeadline#2` | Gold is down about ₹{total} this week — global gold prices took off about ₹{gold}, and a weaker rupee added about ₹{inr}. | இந்த வாரம் தங்கம் விலை சுமார் ₹{total} குறைந்துள்ளது: உலகச் சந்தையின் தங்கம் விலையால் சுமார் ₹{gold} குறைந்தது; ரூபாய் மதிப்பு குறைந்ததால் சுமார் ₹{inr} கூடியது. | gemma2:9b [3, 4, 5, 4]: A bit stiff, but understandable |
| `driverPartGoldTookOff` | global gold prices took off about ₹{gold} | உலகச் சந்தையின் தங்கம் விலையால் சுமார் ₹{gold} குறைந்தது | gemma2:9b [2, 3, 5, 4]: Word choice is awkward, 'less' is not the right meaning |
| `driverPartRupeeFlat` | the rupee was roughly flat | ரூபாய் மதிப்பு பெரிதாக மாறவில்லை | qwen2.5:14b [3, 3, 1, 4]: uses wrong glossary term, awkward phrasing |
| `driverDownMixed` | Gold is down about ₹{total} this week, from a mix of global prices and the rupee. | இந்த வாரம் தங்கம் விலை சுமார் ₹{total} குறைந்துள்ளது; உலகச் சந்தை விலையும் ரூபாய் மதிப்பும் சேர்ந்து இதற்குக் காரணம். | qwen2.5:14b [4, 4, 3, 5]: ரூபாய் மதிப்பு -> ரூபாய் விலை |
| `driverRupeeWeakened` | The rupee has weakened about {pct}% over the last 30 days — a weaker rupee makes imported gold pricier in India. | கடந்த 30 நாட்களில் ரூபாய் மதிப்பு சுமார் {pct}% குறைந்துள்ளது; ரூபாய் மதிப்பு குறைந்தால் இறக்குமதி செய்யும் தங்கத்தின் விலை இந்தியாவில் அதிகமாகும். | qwen2.5:14b [3, 4, 2, 4]: Improves glossary, natural flow |
| `driverAllFlat` | Nothing much moved over the last 30 days — global prices, the rupee, and local demand have all been quiet. | கடந்த 30 நாட்களில் பெரிய மாற்றம் எதுவும் இல்லை: உலகச் சந்தை விலை, ரூபாய் மதிப்பு, உள்ளூர் தேவை எதுவும் பெரிதாக மாறவில்லை. | qwen2.5:14b [2, 3, 1, 4]: Improves glossary, natural tone |
| `driverStateUnavailable` | Global prices and the rupee have been quiet over the last 30 days — local demand data isn't available to check separately. | கடந்த 30 நாட்களில் உலகச் சந்தை விலையும் ரூபாய் மதிப்பும் பெரிதாக மாறவில்லை. உள்ளூர் தேவை பற்றிய தரவு இல்லாததால் அதைத் தனியாகப் பார்க்க முடியவில்லை. | qwen2.5:14b [4, 4, 2, 5]: uses ஸ்வர்ண மதிப்பு instead of தங்கம் விலை |
| `accSummaryDirectionHold` | We say whether the next official rate is more likely to be higher or lower only after the US market closes, until India's next morning rate is set. | அடுத்த அதிகாரப்பூர்வ விலை உயர வாய்ப்பு அதிகமா குறைய வாய்ப்பு அதிகமா என்பதை, அமெரிக்கச் சந்தை மூடிய பிறகு இந்தியாவின் அடுத்த காலை விலை வெளியாகும் வரை மட்டுமே சொல்கிறோம். | qwen2.5:14b [3, 4, 5, 4]: Slightly awkward phrasing, good use of glossary |
| `accSummaryDirectionPaused` | We are not saying right now whether prices are more likely to rise or fall. | விலை உயர வாய்ப்பு அதிகமா குறைய வாய்ப்பு அதிகமா என்று இப்போது நாங்கள் சொல்வதில்லை. | qwen2.5:14b [3, 3, 5, 4]: Improves clarity, remove சொல்வதில்லை |
| `errPriceUnavailable` | Price unavailable | விலை இப்போது இல்லை | qwen2.5:14b [3, 2, 5, 5]: Use தங்கம் விலை இப்போது இல்லை |
| `errCouldntLoadPrice` | Couldn't load the latest price. Check your connection and try again. | புதிய விலையைப் பெற முடியவில்லை. இணைய இணைப்பைச் சரிபார்த்து மீண்டும் முயற்சி செய்யுங்கள். | qwen2.5:14b [4, 4, 3, 5]: Use தங்கம் விலை instead of விலை |
| `errCouldntLoadHistory` | Couldn't load price history. | பழைய விலைகளைப் பெற முடியவில்லை. | qwen2.5:14b [3, 3, 5, 4]: Literal but understandable |
| `relMinAgo` | {n} min ago | {n} நிமி. முன் | qwen2.5:14b [4, 3, 5, 5]: Use நிமிடங்கள் instead of நிமி. |
| `relHoursAgo` | {n}h ago | {n} மணி நேரம் முன் | qwen2.5:14b [3, 2, 5, 5]: Uses time but not in common shopper terms |
| `relDaysAgo` | {n}d ago | {n} நாள் முன் | qwen2.5:14b [4, 3, 5, 5]: Uses correct date format, but contextually less natural |
| `nrTitle` | Where the next official rate may land | அடுத்த அதிகாரப்பூர்வ விலை எந்த வரம்பில் வரலாம் | qwen2.5:14b [3, 2, 1, 4]: Improves clarity, uses 'தங்கம் விலை' |
| `nrUpdated` | Estimate issued {at} | மதிப்பீடு வெளியிட்ட நேரம்: {at} | gemma2:9b [3, 4, 5, 5]: A bit formal, but understandable |
| `nrLead` | Estimated range for India's official 22K rate at {fix}, per gram (not the shop price at the top). | {fix} நேரத்தில் வெளியாகும் இந்தியாவின் 22 காரட் அதிகாரப்பூர்வ விலைக்கு எங்கள் மதிப்பீட்டு வரம்பு, கிராமுக்கு (மேலே உள்ள கடை விலைக்கு அல்ல). | gemma2:9b [3, 4, 5, 5]: Good, but 'எங்கள் மதிப்பீட்டு வரம்பு' is formal |
| `nrLiveRecord` | In the last {n} live days the official rate landed inside the latest estimate's range {k} times. | நேரலையில் மதிப்பிட்ட கடந்த {n} நாட்களில், அதிகாரப்பூர்வ விலை {k} முறை கடைசி மதிப்பீட்டின் வரம்புக்குள் வந்தது. | qwen2.5:14b [3, 4, 5, 5]: Improves flow, keep live days |
| `nrLoading` | Loading the latest estimate… | சமீபத்திய மதிப்பீடு ஏற்றப்படுகிறது… | qwen2.5:14b [2, 3, 5, 3]: Uses glossary, but awkward phrasing |
| `nrEmpty` | No estimate for the next official rate yet. | அடுத்த அதிகாரப்பூர்வ விலைக்கு இன்னும் மதிப்பீடு இல்லை. | qwen2.5:14b [3, 4, 2, 5]: estimate term not used |
| `nrEmptyNext` | The next estimate is due around {at}. | அடுத்த மதிப்பீடு {at} அளவில் வரும். | qwen2.5:14b [4, 3, 5, 4]: Improves clarity, keep placeholders |
| `nrEmptyNeutral` | It will appear here when the next estimate is ready. | அடுத்த மதிப்பீடு தயாரானதும் இங்கே தெரியும். | qwen2.5:14b [3, 4, 2, 4]: uses wrong term for estimate |
