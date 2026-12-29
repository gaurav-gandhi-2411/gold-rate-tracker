# Tamil glossary (ta) for the Gold Tracker site

Written 2026-12-28, before any string. Every Tamil string in `i18n-ta.js` is worded to this table.
**LLM consensus, not native review.** No Tamil speaker has read it. Evidence: `reports/lang_ta/`.

Register: the plain written Tamil of a shop notice or a news item, not literary Tamil and not Tamil spoken
letter by letter. English words that Tamil buyers use every day (GST, HUID, பில், ஆஃப்லைன்) are kept.

Rules that apply everywhere:

1. One concept, one wording (table below). A string that needs another word needs a glossary change first.
2. Numbers, rupee amounts, dates and `${...}` placeholders are never reworded or given another meaning.
3. Next to a shop's name use only factual words (விலை, அதிகம், குறைவு). Never கொள்ளை, மோசடி, ஏமாற்று
   (`scripts/check_retailer_language.py`).
4. A forecast is never stated. "மதிப்பீடு" is our estimate of a price; "கணிப்பு" (forecast) is used only to say
   that we make none.
5. Shop and organisation names stay in Latin letters: Tanishq, IBJA, GRT, Malabar.

## Core terms

| English term | Tamil | Rejected | Why |
|---|---|---|---|
| gold rate / gold price today | தங்கம் விலை | ஸ்வர்ண மதிப்பு, பொன் மதிப்பு | "இன்றைய தங்கம் விலை" is what newspapers print and people search for. |
| price | விலை | மதிப்பு (means value) | |
| India's official gold rate (IBJA) | இந்தியாவின் அதிகாரப்பூர்வ தங்கம் விலை | தேசிய தங்க விகிதம் | |
| the next official rate | அடுத்த அதிகாரப்பூர்வ விலை | | |
| Tanishq's listed rate | Tanishq தளத்தில் உள்ள விலை | பட்டியலிடப்பட்ட விலை | "Listed" as on an exchange would mislead. |
| estimate / estimated price | மதிப்பீடு / மதிப்பிட்ட விலை | கணிப்பு | கணிப்பு is a forecast. |
| forecast (we make none) | கணிப்பு | | |
| range (of prices) | விலை வரம்பு / வரம்பு | வீச்சு | வீச்சு is a textbook word. |
| making charge | செய்கூலி | உற்பத்தி கட்டணம், தயாரிப்பு கட்டணம் | The word on every bill. |
| wastage | சேதாரம் | கழிவு | The word on every bill. |
| stones | கற்கள் | | |
| hallmarking | ஹால்மார்க்கிங் | | |
| GST, HUID | GST, HUID | ஜிஎஸ்டி | As on the bill. |
| bill | பில் | ரசீது, விலைப்பட்டியல் | |
| gold value (in the sum) | தங்க மதிப்பு, தங்கத்தின் மதிப்பு | | A value, not a rate. The short form fits the lists. |
| 22K / 24K / 18K | 22 காரட் / 24 காரட் / 18 காரட் | 22K, 22 KT, கேரட் | |
| purity | தூய்மை | | |
| per gram / per kg | கிராமுக்கு / கிலோவுக்கு | | |
| weight | எடை | | |
| jeweller / shop | நகைக்கடை / கடை | ஜுவல்லர், ஸ்டோர் | |
| old gold | பழைய தங்கம் | | |
| exchange (of old gold) | மாற்றுதல் | | |
| deduction (on old gold) | பிடித்தம் | கழிவு | கழிவு can be read as wastage or waste. |
| silver | வெள்ளி | | |
| today / yesterday | இன்று / நேற்று | | |
| since yesterday / since a date | நேற்றிலிருந்து / {தேதி} முதல் | | |
| this week / this month | இந்த வாரம் / இந்த மாதம் | | |
| cheaper / pricier | விலை குறைவு / விலை அதிகம் | மலிவு | மலிவு can suggest poor quality. |
| the usual price | வழக்கமான விலை | சாதாரண விலை | |
| average | சராசரி | | |
| rise / fall | உயர்வு, உயர்ந்தது / குறைவு, குறைந்தது | வீழ்ச்சி | வீழ்ச்சி (crash) overstates. |
| steady | பெரிய மாற்றம் இல்லை | ஸ்திரமான | |
| price history | பழைய விலைகள் | வரலாறு | |
| trend | விலைப் போக்கு | | |
| chart | வரைபடம் | | |
| world gold price | உலகச் சந்தையில் தங்கம் விலை | சர்வதேச | |
| a weaker / stronger rupee | ரூபாய் மதிப்பு குறைவது / உயர்வது | | |
| refresh | புதுப்பி | | |
| offline | ஆஃப்லைன் | | |
| share | பகிர் | | |
| not financial advice | இது முதலீட்டு ஆலோசனை அல்ல | | |

## Not in Tamil yet

- **"How we know" page:** English and Hindi only. The Tamil page links to the English one and says so.
- **A feature that is switched off** (`pv2...` strings): it needs Tamil before it is switched on in Tamil.
  `tests/test_lang_pages.js` holds the list, so a new string without Tamil fails.
- **The visit-counting note:** English only, as on the Hindi page.

## How it was judged (2026-12-28)

Three judges read all 372 lines without knowing who wrote them: gemma2:9b (Google), qwen2.5:14b (Alibaba) and a
separate Claude Sonnet reader (Anthropic). Each first had to pass 30 test cases with known answers, 18 of them with
one planted error (`scripts/lang_judge.py` has the rule). Four other models failed that test. One more model that passed,
qwen3:30b-a3b, was not run: the laptop ran low on memory while it was loading.

| Judge | Test answers right | Planted errors caught | Of the 372 lines, passed |
|---|---|---|---|
| gemma2:9b | 98.5% | 94% | 84.1% |
| qwen2.5:14b | 90.9% | 83% | 51.3% |
| Claude Sonnet | 100% | 100% | 99.2% |

A line is contested when at least two of the three score it below 4 on any question.

- 172 lines passed all three, 158 were flagged by one judge, 42 by two or more: `reports/lang_ta/contested.md`.
- **The judges agree weakly.** Kappa between pairs is -0.01 to 0.15, close to chance. The two local models mostly
  mark lines down as "a bit formal" or "too short"; Claude rarely marks anything down.
- The one line all three flag says the linked page is in English. That is deliberate.
- Eleven lines were reworded after the first reading, four of them to fit a phone's top bar. One rewording was wrong ("Custom" became "other weight"; the
  option sets the making charge). No judge named that fault: they do not see the page. The author found it by
  reading the code. Another, a short form of "hours" that the Claude reader said nobody would understand, was
  withdrawn.

Limits: the author of the strings and of the test cases is Claude too, so the third judge is not independent of the
author. Passing here means "no planted-type error found", not "a Tamil speaker would write it this way".
