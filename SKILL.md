---
name: estonian-ultimate
description: Use when writing, translating or checking Estonian text that a person will read — UI labels, web copy, emails, social posts, exercises, documents — and when it is not sure that an Estonian word or compound exists. Holds the writing rules (sentence structure, translationese, typography) and the check script (Hunspell, EstNLTK morphology and compound split, live Ekilex dictionary, known-error patterns, optional TartuNLP grammar correction).
---
<!-- ajatempel: viimati uuendatud 2026-11-23 15:13 -->

# Estonian Ultimate

Two parts. **Part 1 is how to write. Part 2 is how to check.**

The script finds wrong *words*. It cannot see a wrong *sentence*. The main complaint from real users is about sentences, so Part 1 comes first.

No LLM can certify its own Estonian (benchmark `grammar_et`, 2026: the best model got under 40 % on hard grammar correction). So the order is: rules while you write, then the script, then a slow read.

## Part 1 — Writing rules

### 1. Sentence structure (the main fault)

The usual error is an English sentence skeleton filled with Estonian words. Do not translate. Decide what to say, then say it in Estonian.

| Do not | Do |
|---|---|
| Dash and colon fragments: „Alustasime – kolm kunstnikku ja üks usk:“ | A full sentence with a subordinate clause: „Küsime, mida ruum vajab.“ |
| English rhetorical repeat: „see ruum, see sündmus, see hetk“ | Say it one time. |
| Foreign verb phrase: „sellest on kasvanud üle 200 sündmuse“ | The plain verb: „Oleme korraldanud üle 200 sündmuse.“ |
| A subject pronoun on every verb: „Me pakume…, me teeme…“ | The verb ending carries the person: „Pakume…, teeme…“ |
| English word order after a fronted word: „Homme me saadame pakkumise.“ | Verb in second place: „Homme saadame pakkumise.“ |
| Noun chains with -mine: „tellimuse esitamise võimaldamine“ | A verb: „Saad tellimuse esitada.“ |

- New or important information goes to the end of the sentence: „Vastuse anname valgusega.“
- At most one mõttekriips in a paragraph. Never two colons in a row.

### 2. Translationese

| Do not | Do |
|---|---|
| „Toode omab garantiid.“ | „Tootel on garantii.“ |
| „meeskonna poolt tehtud töö“ | „meeskonna tehtud töö“, or active: „meeskond tegi“ |
| „läbi interneti“, „läbi äpi“ | „interneti kaudu“, „äpis“, „äpi abil“ |
| „kontrolli teostama“, „koolitust läbi viima“ | „kontrollima“, „koolitama“ |
| „tänu veale“ | „vea tõttu“ (tänu is only for a good cause) |
| „erinevad teenused“ (when the meaning is "several") | „mitu teenust“, „mitmesugused teenused“ |
| „Sisesta sinu e-posti aadress.“ | „Sisesta oma e-posti aadress.“ (oma when the owner is the subject) |

### 3. Form and typography

- Sentence case in headings, buttons and menus: „Salvesta muudatused“, not „Salvesta Muudatused“.
- Lower-case: months, weekdays, languages, nationalities — „esmaspäev, 23. november“, „eesti keel“, „eestlane“.
- Quotation marks: „tekst“ (U+201E opens, U+201C closes). Not "tekst".
- Mõttekriips: – (en dash) with a space on each side. Range: 10–15, no spaces. Not — and not a hyphen.
- Date: 23.11.2026 or 23. november 2026. Time: kell 14.30 (14:30 is also accepted). Ordinals take a dot: „3. klass“.
- Numbers: decimal comma, space between thousands — 1 250,50. Currency after the number, with a space — 25 €.
- Counts: „1 pakkumine“, but „2 pakkumist“, „0 pakkumist“ (singular partitive after every number except 1). Build UI strings with both forms.
- Comma before et, sest, kuna, kuid, aga, vaid, and before a clause that starts with mis, kes, kus, kui, millal. As a rule, no comma before ja, ning, ega, või.
- Buttons: imperative, second person singular — „Salvesta“, „Kustuta“, „Saada“. Not „Salvestada“, not „Salvestamine“.
- Choose sina or teie for the whole product and keep it. Capital „Teie“ / „Sina“ only in a letter to one person.
- HTML: `<meta charset="utf-8">` first in `<head>`. Look at õ ä ö ü š ž in the browser.

### 4. Words

- A compound that you built yourself must be looked up (Part 2). The first part is usually in genitive: päike → päikese + kiir = päikesekiir. `paiksekiir` looks fine and does not exist.
- Synonym and antonym pairs have the most errors of all content types. Look up each pair in Sõnaveeb (sonaveeb.ee).
- Known traps: keetma = to boil (to cook = süüa tegema, valmistama) · hiilima = to sneak, hiilgama = to shine, „hiiluma“ does not exist · nobe = quick, nõbu = cousin, „nõbe“ does not exist.
- A real word in the wrong sense passes every layer of the script. Check the meaning in the sentence.

### 5. The slow read (this is layer 4)

Read the text one sentence at a time. For each sentence:

1. Would an Estonian say this aloud? If the sentence maps word for word to English, write it again.
2. Does each case ending fit its verb? Examples: huvituma millest, sõltuma millest, osalema milles, tutvuma millega.
3. Is each pronoun necessary?
4. Is each compound one that you have seen in real Estonian text?

For brand or creative text, also read it for AI clichés (a skill such as `anti-ai-slop` helps, if you have one).

## Part 2 — The check script

```bash
C=~/.claude/skills/estonian-ultimate/scripts/check-all.py
python3 $C "Tere, kuidas läheb?"                    # a text
python3 $C --words "päikesekiir paiksekiir"         # a word list
python3 $C --file content.txt                       # a text file
python3 $C --file index.html --extract-estonian     # strings from HTML/JS (see Limits)
python3 $C --json --file content.txt                # JSON only, for automation
python3 $C --ekilex-all --words "tere klient"       # look up every word, not only suspect ones
python3 $C --gec --file content.txt                 # add layer 6 — uploads the full text
python3 $C --selftest                               # check the checker (9 known answers)
```

Default layers: 1, 2, 3, 5.

| # | Layer | Where | Catches | State on 2026-11-23 |
|---|---|---|---|---|
| 1 | Hunspell `et_EE` | offline | typos, missing diacritics. Accepts made-up compounds. | works |
| 2 | EstNLTK: Vabamorf + CompoundWordTagger | offline | unknown forms; finds every compound and each word's lemma | works |
| 3 | Ekilex, the EKI dictionaries (live, so it follows ÕS 2025) | online, single words only | words that are in no dictionary. Looks up every suspect word and **every compound** by its lemma. This is the only layer that catches `paiksekiir`. | works again. It was dead until 2026-11-23: its helper script was missing, and the report still said "checked". |
| 4 | The slow read | you | sentence structure, meaning, register | Part 1, section 5. The old `--gpt` helper is not included: `--gpt` reports SKIP. |
| 5 | High-risk patterns | offline | known misspellings (varukopia → varukoopia); a Cyrillic letter inside a Latin word (а/a, е/e, о/o) | works |
| 6 | TartuNLP GEC, `--gec` | online, sends the full text | grammar corrections on spans | the service answered HTTP 500 on 2026-11-23. The script reports that as "did not run". |

### Read the result

- Exit code: `0` clean · `1` findings · `2` a layer that you asked for did not run. **INCOMPLETE is not a pass.**
- CRITICAL = 3 or more layers flag the word. HIGH = 2 layers. MEDIUM = Ekilex alone or a high-risk pattern. LOW = Hunspell alone or morphology alone.
- MEDIUM from Ekilex alone means "not a dictionary headword". Estonian builds compounds freely, so a correct but rare compound can land here. Look it up in Sõnaveeb and decide. Do not correct automatically.
- Names: a place name that Hunspell knows passes with its capital (Tallinnas). Other names and brand words (Aafrika, Anneli, brand names) get flagged. That is expected.
- A file that holds English text or wrong answers on purpose (for example a learning app) always gives NEEDS FIXES. Read the words that only Ekilex flags (MEDIUM): the real errors are there. Test on a learning app, 2026-11-23: 85 seconds, 7,976 words, 178 such words, 4 of them real errors (mängiväljak, lemmikelooma, tähistikus, kerakulliga).
- CLEAN means "no wrong words". It says nothing about the sentences.

### How much to check

| Text | Do |
|---|---|
| Chat reply to the user | Part 1 only. |
| UI labels, standard factual text | Part 1 + one default run. |
| Text that goes public (web copy, post, client mail), brand, creative | Part 1 + default run + the slow read + `anti-ai-slop`. Add `--gec` if the text is not private and the service is up. |
| Learning content for children, synonym/antonym data, generated word lists | All of the above + look up every compound and every pair + look at each exercise type in the browser. |

Fix, then run again. Say "clean" only after exit code 0 and the slow read.

### Limits

- `--extract-estonian` reads HTML text, four attributes (title, placeholder, alt, aria-label) and JS string literals. It decodes `\uXXXX` and `&entity;`. It keeps only strings that hold õ ä ö ü, so a string such as „Tere tulemast“ is skipped. Pass such strings as text.
- No layer checks sentence structure or meaning. Only reading does.
- Privacy: layer 3 sends single words to ekilex.ee. Layer 6 sends the full text to api.tartunlp.ai. Do not send private, client or credential text to layer 6.

### Dependencies

- `hunspell` (`brew install hunspell`) + `~/Library/Spelling/et_EE.dic` and `.aff`
- `estnltk` 1.7.4 or newer. 1.7.5 (2026-08-24) exists. An upgrade is not necessary: the script uses only morphology, CompoundWordTagger and the GEC web tagger, and 1.7.4 has all three.
- `EKILEX_API_KEY` in `~/.zshrc`
- Network for layers 3 and 6

