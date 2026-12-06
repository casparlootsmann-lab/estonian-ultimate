#!/usr/bin/env python3
"""
Ultimate Estonian Language Checker — 6-layer pipeline.

Runs ALL Estonian checking tools in priority order and produces
a unified report with severity levels.

Layers:
  1. Hunspell (offline, instant) — typos
  2. EstNLTK Morphology + CompoundWordTagger (offline, fast) — case forms,
     conjugations, POS, AND subword decomposition of compound words so
     suspect compounds (hallucinated by AI, eg paiksekiir, suuskaaslane)
     can be flagged for forced Ekilex verification in Layer 3.
  3. Ekilex API (online) — authoritative dictionary. Force-checks every
     compound word from Layer 2 regardless of Hunspell status (Hunspell's
     et_EE has a strong bias toward accepting any morphologically plausible
     compound, which is exactly how AI-hallucinated compounds slip through).
  4. GPT contextual grammar check (online, optional) — word-in-context.
  5. High-risk pattern detection — known Estonian misspelling patterns.
  6. TartuNLP GEC (online, optional, --gec) — Llammas-based grammatical
     error correction from tartuNLP. Uploads text to public api.tartunlp.ai.

Usage:
  python3 check-all.py "Tere, kuidas läheb?"
  python3 check-all.py --file index.html --extract-estonian
  python3 check-all.py --words "tere kuidas valekirj klientidele"
  python3 check-all.py --file words.txt
  python3 check-all.py --layers 1,2,3 "quick check without GPT"
  python3 check-all.py --json "Tere maailm"
  python3 check-all.py --gpt --gpt-model gpt-5.4 "Full check with GPT"
  python3 check-all.py --gec "Full check with TartuNLP GEC"
"""

import sys
import os
import argparse
import functools
import html
import json
import subprocess
import re
import urllib.parse
import urllib.request
from pathlib import Path

# ANSI colors
RED = '\033[0;31m'
GREEN = '\033[0;32m'
YELLOW = '\033[0;33m'
CYAN = '\033[0;36m'
MAGENTA = '\033[0;35m'
BOLD = '\033[1m'
DIM = '\033[2m'
NC = '\033[0m'

# Legacy layer-4 helper. It is not included, so --gpt reports SKIP.
GPT_SCRIPT = Path.home() / '.claude' / 'skills' / 'estonian-gpt-checker' / 'scripts' / 'check-estonian.js'

# Hunspell dictionary
HUNSPELL_DICT = Path.home() / 'Library' / 'Spelling' / 'et_EE'

EKILEX_API = 'https://ekilex.ee/api/word/search/'

# Known high-risk misspellings. A key must never be a real word: --selftest checks each key in Ekilex.
# ('toode' and 'lahedal' were here until 2026-11-23; both are correct Estonian.)
HIGH_RISK_CORRECTIONS = {
    'varukopia': 'varukoopia',
    'pohjus': 'põhjus',
    'ulemus': 'ülemus',
    'yldine': 'üldine',
    'kusimus': 'küsimus',
    'naiteks': 'näiteks',
    'pohja': 'põhja',
}


# One JS string literal. ' and " strings cannot hold a newline, so a stray
# apostrophe in a comment (// don't) puts the scan out of phase for one line only.
STRING_RE = re.compile(r"""'((?:[^'\\\n]|\\.)*)'|"((?:[^"\\\n]|\\.)*)"|`((?:[^`\\]|\\.)*)`""")
TEXT_ATTR_RE = re.compile(r"""\b(?:title|placeholder|alt|aria-label)\s*=\s*"([^"]*)\"""")


def extract_estonian_strings(content):
    """Reader-facing Estonian strings from HTML/JS source.

    shortcut: keeps only strings that hold õ ä ö ü (after \\uXXXX and &entity;
    decoding), so "Tere tulemast" is skipped. Upgrade when a project needs
    full coverage; until then pass such strings as plain text.
    """
    if re.search(r'<\w', content):
        scripts = re.findall(r'<script\b[^>]*>(.*?)</script>', content, flags=re.S | re.I)
        # Code and CSS hold no reader text outside string literals.
        markup = re.sub(r'<(script|style)\b.*?</\1>', ' ', content, flags=re.S | re.I)
    else:
        scripts, markup = [content], ''  # a plain .js file

    found = re.findall(r'>([^<]+)<', markup) + TEXT_ATTR_RE.findall(markup)
    for js in scripts:
        for m in STRING_RE.finditer(js):
            s = next(g for g in m.groups() if g is not None)
            s = re.sub(r'\\u([0-9a-fA-F]{4})', lambda u: chr(int(u.group(1), 16)), s)
            s = re.sub(r'\\[nrt]', ' ', s).replace('\\', '')
            s = re.sub(r'\$\{[^}]*\}', ' ', s)        # template placeholders
            found.append(re.sub(r'<[^>]+>', ' ', s))  # HTML inside a JS string

    texts = []
    for s in found:
        s = ' '.join(html.unescape(s).split())
        if len(s) > 2 and re.search(r'[äöüõÄÖÜÕ]', s) and not s.startswith(('http', '#')):
            texts.append(s)
    return list(dict.fromkeys(texts))


def extract_estonian_from_html(filepath):
    """Extract Estonian text from an HTML/JS file."""
    with open(filepath, 'r', encoding='utf-8') as f:
        return extract_estonian_strings(f.read())


ORIGINAL_FORMS = {}  # lower-case word -> the spellings seen in the text (Tallinnas, tallinnas)


def extract_words(texts):
    """Extract unique words from text list."""
    for text in texts:
        # Split on whitespace and punctuation
        tokens = re.findall(r'[a-zäöüõšžA-ZÄÖÜÕŠŽ]+', text)
        for token in tokens:
            if len(token) > 1:  # Skip single chars
                ORIGINAL_FORMS.setdefault(token.lower(), set()).add(token)
    return sorted(ORIGINAL_FORMS)


def banner(text, color=CYAN):
    """Print a section banner."""
    width = 60
    print(f"\n{color}{BOLD}{'═' * width}{NC}")
    print(f"{color}{BOLD}  {text}{NC}")
    print(f"{color}{BOLD}{'═' * width}{NC}\n")


def layer_header(num, name, description, status_icon='🔍'):
    """Print layer header."""
    print(f"{BOLD}{status_icon} LAYER {num}: {name}{NC}")
    print(f"   {DIM}{description}{NC}")
    print(f"   {DIM}{'─' * 50}{NC}")


# ─────────────────────────────────────────────────────────
# LAYER 1: Hunspell
# ─────────────────────────────────────────────────────────
def run_hunspell(words):
    """Layer 1: Fast offline spell check."""
    layer_header(1, 'HUNSPELL', 'Fast offline typo detection (et_EE dictionary)')

    if not HUNSPELL_DICT.with_suffix('.dic').exists():
        print(f"   {YELLOW}SKIP — dictionary not found at {HUNSPELL_DICT}{NC}")
        return {'misspelled': [], 'checked': 0, 'status': 'skipped'}

    # A name is right only with its capital (Tallinnas), and the word list is lower-case.
    # So check the spellings from the text, and flag a word only when every one of them fails.
    forms = {w: ORIGINAL_FORMS.get(w, {w}) for w in words}
    text = '\n'.join(f for fs in forms.values() for f in fs)
    try:
        result = subprocess.run(
            ['hunspell', '-d', str(HUNSPELL_DICT), '-l'],
            input=text, capture_output=True, text=True, timeout=60
        )
        bad = {w.strip() for w in result.stdout.split('\n') if w.strip()}
        misspelled = [w for w, fs in forms.items() if fs <= bad]

        good = len(words) - len(misspelled)
        print(f"   {GREEN}✓ {good}/{len(words)} words OK{NC}")
        if misspelled:
            shown = sorted(misspelled)[:40]
            print(f"   {RED}✗ {len(misspelled)} misspelled: {', '.join(shown)}{' …' if len(misspelled) > 40 else ''}{NC}")

            # Suggestions: one hunspell process for all words (one process per word took minutes on a big file).
            sug_result = subprocess.run(
                ['hunspell', '-d', str(HUNSPELL_DICT), '-a'],
                input='\n'.join(shown), capture_output=True, text=True, timeout=60
            )
            for line in sug_result.stdout.split('\n'):
                if line.startswith('&') and ': ' in line:
                    head, sugg = line.split(': ', 1)
                    print(f"     {YELLOW}→ {head.split()[1]}: {sugg[:80]}{NC}")

        return {'misspelled': misspelled, 'checked': len(words), 'status': 'ok'}

    except Exception as e:
        print(f"   {RED}ERROR: {e}{NC}")
        return {'misspelled': [], 'checked': 0, 'status': 'error'}


# ─────────────────────────────────────────────────────────
# LAYER 2: EstNLTK Morphology + CompoundWordTagger
# ─────────────────────────────────────────────────────────
def run_morphology(words):
    """Layer 2: Morphological analysis + compound decomposition.

    Returns an `analysis` dict keyed by word with:
      - lemmas, pos, forms, valid, ambiguous   (classic Vabamorf output)
      - subwords: list[str]                    (compound parts, [] if simple)
      - is_compound: bool                      (len(subwords) >= 2)

    Compound decomposition is the 2026 upgrade. AI tends to produce
    plausible-looking compounds (paiksekiir, suuskaaslane, nõbe) that
    fool Hunspell because et_EE accepts morphologically-plausible
    compounds generatively. Flagging *every* compound for forced Ekilex
    lookup in Layer 3 is the defense.
    """
    layer_header(2, 'ESTNLTK MORPHOLOGY', 'Morphology + compound decomposition (Vabamorf + CompoundWordTagger)')

    try:
        from estnltk import Text

        # Try to enable compound decomposition. CompoundWordTagger is in
        # estnltk >= 1.7.4 (Jan 2025). If the import fails, fall back to
        # morph-only analysis — the caller will notice `is_compound`
        # never being set and skip the compound-forced Ekilex step.
        try:
            from estnltk.taggers import CompoundWordTagger
            compound_tagger = CompoundWordTagger()
            has_compound_tagger = True
        except Exception:
            compound_tagger = None
            has_compound_tagger = False

        unknown = []
        ambiguous = []
        compounds = []  # Words decomposed into >=2 subwords.
        analysis = {}

        for word in words:
            t = Text(word)
            t.tag_layer(['morph_analysis'])

            # Extract subwords via CompoundWordTagger. Returns [word] if
            # the tagger can't decompose (simple word or unknown).
            subwords = [word]
            if has_compound_tagger:
                try:
                    compound_tagger.tag(t)
                    for span in t.compound_words:
                        info = span.annotations[0]
                        got = info.get('subwords') or []
                        if got:
                            subwords = list(got)
                            break
                except Exception:
                    # Non-fatal — keep morphology working even if
                    # CompoundWordTagger trips on an edge case.
                    subwords = [word]

            is_compound = len(subwords) >= 2

            for span in t.morph_analysis:
                if all(p == 'Z' for p in span.partofspeech):
                    continue

                lemmas = list(set(span.lemma))
                poses = list(set(span.partofspeech))

                is_unknown = (not lemmas or
                              (all(l == word for l in lemmas) and all(p == 'Y' for p in poses)))

                analysis[word] = {
                    'lemmas': lemmas,
                    'pos': poses,
                    'forms': list(set(span.form)),
                    'valid': not is_unknown,
                    'ambiguous': len(set(zip(span.lemma, span.partofspeech))) > 1,
                    'subwords': subwords,
                    'is_compound': is_compound,
                }

                if is_unknown:
                    unknown.append(word)
                if analysis[word]['ambiguous']:
                    ambiguous.append(word)
                if is_compound:
                    compounds.append(word)

        valid = len(words) - len(unknown)
        print(f"   {GREEN}✓ {valid}/{len(words)} words morphologically valid{NC}")
        if unknown:
            print(f"   {RED}✗ {len(unknown)} unknown to Vabamorf: {', '.join(sorted(unknown))}{NC}")
        if ambiguous:
            print(f"   {YELLOW}⚠ {len(ambiguous)} ambiguous (multiple readings): {', '.join(sorted(ambiguous[:10]))}{NC}")
        if has_compound_tagger:
            if compounds:
                shown = sorted(compounds[:6])
                print(f"   {CYAN}◆ {len(compounds)} compound word(s) detected — forcing Ekilex verification next: {', '.join(shown)}{' …' if len(compounds) > 6 else ''}{NC}")
        else:
            print(f"   {YELLOW}(CompoundWordTagger unavailable — pip3 install --upgrade estnltk>=1.7.4){NC}")

        return {
            'unknown': unknown,
            'ambiguous': ambiguous,
            'compounds': compounds,
            'analysis': analysis,
            'status': 'ok',
        }

    except ImportError:
        print(f"   {YELLOW}SKIP — estnltk not installed (pip3 install estnltk){NC}")
        return {'unknown': [], 'ambiguous': [], 'compounds': [], 'analysis': {}, 'status': 'skipped'}
    except Exception as e:
        print(f"   {RED}ERROR: {e}{NC}")
        return {'unknown': [], 'ambiguous': [], 'compounds': [], 'analysis': {}, 'status': 'error'}


# ─────────────────────────────────────────────────────────
# LAYER 3: Ekilex/Sonaveeb Dictionary
# ─────────────────────────────────────────────────────────
@functools.lru_cache(maxsize=None)  # many forms share one lemma
def ekilex_has(word, key):
    """True if Ekilex has `word` as an Estonian headword. Raises on network or key errors."""
    req = urllib.request.Request(EKILEX_API + urllib.parse.quote(word), headers={'ekilex-api-key': key})
    with urllib.request.urlopen(req, timeout=15) as r:
        data = json.loads(r.read().decode('utf-8'))
    return any(w.get('lang') == 'est' for w in data.get('words', []))


def run_ekilex(suspicious, forced_compounds=None, analysis=None):
    """Layer 3: Authoritative dictionary check via the Ekilex API.

    `suspicious`       — words from layers 1-2 that look wrong (always checked).
    `forced_compounds` — words that Layer 2's CompoundWordTagger flagged as
                        compounds; always checked even if Hunspell accepted
                        them, because Hunspell's et_EE dictionary accepts
                        morphologically-plausible compounds generatively,
                        which is exactly how AI-hallucinated compounds
                        (paiksekiir, suuskaaslane) slip through.
    `analysis`         — Layer 2 output. Ekilex holds headwords only, so an
                        inflected form (klientidele) is looked up by its
                        lemma (klient).
    """
    layer_header(3, 'EKILEX DICTIONARY', 'Authoritative EKI dictionary verification (130+ databases)')

    key = os.environ.get('EKILEX_API_KEY', '')
    if not key:
        print(f"   {YELLOW}SKIP — EKILEX_API_KEY not set (put it in ~/.zshrc and open a new terminal){NC}")
        return {'not_found': [], 'checked': 0, 'status': 'skipped'}

    check_set = set(suspicious or [])
    new_forced = [w for w in (forced_compounds or []) if w not in check_set]
    check_set.update(new_forced)
    if new_forced:
        print(f"   {CYAN}◆ Force-checking {len(new_forced)} compound(s) despite Hunspell pass: {', '.join(sorted(new_forced)[:6])}{' …' if len(new_forced) > 6 else ''}{NC}")

    if not check_set:
        print(f"   {GREEN}✓ No suspicious words and no compounds to check{NC}")
        return {'not_found': [], 'found': [], 'checked': 0, 'status': 'ok'}

    print(f"   Checking {len(check_set)} words against Ekilex...")

    found, not_found = [], []
    try:
        for word in sorted(check_set):
            lemmas = (analysis or {}).get(word, {}).get('lemmas') or []
            if any(ekilex_has(w, key) for w in dict.fromkeys([word, *lemmas])):
                found.append(word)
            else:
                not_found.append(word)
    except Exception as e:
        # A half-finished lookup is not a result: report the layer as failed.
        print(f"   {RED}ERROR: {e}{NC}")
        return {'not_found': [], 'checked': 0, 'status': 'error'}

    print(f"   {GREEN}✓ {len(found)} found in dictionary{NC}")
    if not_found:
        print(f"   {RED}✗ {len(not_found)} NOT in official dictionary: {', '.join(not_found)}{NC}")

    return {'not_found': not_found, 'found': found, 'checked': len(check_set), 'status': 'ok'}


# ─────────────────────────────────────────────────────────
# LAYER 4: GPT Contextual Grammar
# ─────────────────────────────────────────────────────────
def run_gpt(text_or_file, model='gpt-5.4', focus='all'):
    """Layer 4: GPT contextual grammar check (requires OpenAI API key)."""
    layer_header(4, 'GPT GRAMMAR', f'Contextual grammar analysis (model: {model})')

    api_key = os.environ.get('OPENAI_API_KEY', '')
    if not api_key:
        print(f"   {YELLOW}SKIP — OPENAI_API_KEY not set{NC}")
        print(f"   {DIM}Set it to enable contextual grammar checking{NC}")
        return {'status': 'skipped', 'issues': []}

    if not GPT_SCRIPT.exists():
        print(f"   {YELLOW}SKIP — GPT checker script not found{NC}")
        return {'status': 'skipped', 'issues': []}

    try:
        cmd = ['node', str(GPT_SCRIPT)]
        if isinstance(text_or_file, str) and os.path.isfile(text_or_file):
            cmd.append(text_or_file)
        else:
            # Write text to temp file
            import tempfile
            with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False, encoding='utf-8') as f:
                if isinstance(text_or_file, list):
                    f.write('\n'.join(text_or_file))
                else:
                    f.write(text_or_file)
                tmp_path = f.name
            cmd.append(tmp_path)

        cmd.extend(['--model', model, '--focus', focus])

        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=120,
            env={**os.environ}
        )

        output = result.stdout.strip()
        if output:
            print(f"   {CYAN}GPT Report:{NC}")
            for line in output.split('\n')[:20]:  # Limit output
                print(f"   {line}")
            if len(output.split('\n')) > 20:
                print(f"   {DIM}... ({len(output.split(chr(10)))} lines total, see /tmp/estonian-review-report.txt){NC}")

        return {'status': 'ok', 'output': output}

    except subprocess.TimeoutExpired:
        print(f"   {YELLOW}TIMEOUT — GPT check took too long{NC}")
        return {'status': 'timeout', 'issues': []}
    except Exception as e:
        print(f"   {RED}ERROR: {e}{NC}")
        return {'status': 'error', 'issues': []}


# ─────────────────────────────────────────────────────────
# LAYER 6: TartuNLP GEC (Llammas-based grammar correction)
# ─────────────────────────────────────────────────────────
def run_gec(texts):
    """Layer 6: Paragraph-level grammar error correction via TartuNLP.

    Uses EstNLTK's GrammarCorrectorWebTagger, which posts to
    https://api.tartunlp.ai/grammar (public endpoint, data leaves
    the machine — warn user). Backed by a 7B Llammas-GEC model
    fine-tuned on L2-learner errors (BEA 2025 paper).

    Complementary to Layer 4 (Claude/GPT): different error
    distribution, cheap to run, catches things the LLM sometimes
    glosses over.
    """
    layer_header(6, 'TARTUNLP GEC', 'Llammas-based grammatical error correction (api.tartunlp.ai)')

    try:
        from estnltk import Text
        from estnltk.web_taggers import GrammarCorrectorWebTagger
    except Exception as e:
        print(f"   {YELLOW}SKIP — estnltk.web_taggers not available ({e}){NC}")
        return {'status': 'skipped', 'corrections': []}

    tagger = GrammarCorrectorWebTagger()
    corrections = []
    failed = 0

    for text in texts:
        if not text or not text.strip():
            continue
        try:
            t = Text(text)
            t.tag_layer(['words', 'sentences'])
            tagger.tag(t)
            for span in t.grammar_corrections:
                ann = span.annotations[0]
                original = text[span.start:span.end]
                suggested = ann.get('corrected_text') or ann.get('correction') or ''
                if suggested and suggested.strip() != original.strip():
                    corrections.append({
                        'original': original,
                        'suggestion': suggested,
                    })
        except Exception as e:
            print(f"   {YELLOW}! GEC failed for one snippet: {type(e).__name__}: {e}{NC}")
            failed += 1
            continue

    if failed:
        # The service did not answer for every snippet: "no corrections" would be a false pass.
        print(f"   {RED}✗ GEC did not check {failed} snippet(s) — layer NOT run{NC}")
        return {'status': 'error', 'corrections': corrections}

    if corrections:
        print(f"   {RED}✗ {len(corrections)} grammar correction(s) suggested:{NC}")
        for c in corrections[:10]:
            print(f"     {RED}{c['original']}{NC} → {GREEN}{c['suggestion']}{NC}")
        if len(corrections) > 10:
            print(f"     {DIM}... ({len(corrections) - 10} more){NC}")
    else:
        print(f"   {GREEN}✓ No grammar corrections suggested{NC}")

    return {'status': 'ok', 'corrections': corrections}


# ─────────────────────────────────────────────────────────
# LAYER 5: High-Risk Word Check
# ─────────────────────────────────────────────────────────
def run_high_risk_check(words, texts=()):
    """Layer 5: Check against known high-risk misspellings."""
    layer_header(5, 'HIGH-RISK PATTERNS', 'Known Estonian misspelling patterns and common errors')

    issues = []
    for word in words:
        lower = word.lower()
        if lower in HIGH_RISK_CORRECTIONS:
            issues.append({
                'word': word,
                'correction': HIGH_RISK_CORRECTIONS[lower],
                'severity': 'HIGH',
            })

    # AI text can hold a Cyrillic letter that looks Latin (а/a, е/e, о/o). It breaks search and compare.
    for token in sorted(set(re.findall(r'[^\W\d_]+', ' '.join(texts)))):
        if re.search(r'[Ѐ-ӿ]', token) and re.search(r'[A-Za-zÄÖÜÕäöüõŠŽšž]', token):
            issues.append({
                'word': token,
                'correction': 'Cyrillic letter inside a Latin word — type it again',
                'severity': 'HIGH',
            })

    if issues:
        print(f"   {RED}✗ {len(issues)} known high-risk errors:{NC}")
        for issue in issues:
            print(f"     {RED}{issue['word']}{NC} → {GREEN}{issue['correction']}{NC}")
    else:
        print(f"   {GREEN}✓ No known high-risk patterns found{NC}")

    return {'issues': issues, 'status': 'ok'}


# ─────────────────────────────────────────────────────────
# FINAL REPORT
# ─────────────────────────────────────────────────────────
def collect_issues(results):
    """Score every flagged word. One rule for the text report, the JSON report and the exit code."""
    high_risk = {i['word']: i['correction'] for i in results.get('high_risk', {}).get('issues', [])}
    flagged = {
        'hunspell': set(results.get('hunspell', {}).get('misspelled', [])),
        'morphology': set(results.get('morphology', {}).get('unknown', [])),
        'ekilex': set(results.get('ekilex', {}).get('not_found', [])),
        'high-risk': set(high_risk),
    }
    issues = []
    for word in sorted(set().union(*flagged.values())):
        flags = [name for name, bad in flagged.items() if word in bad]
        # Words flagged by multiple layers = higher severity
        if len(flags) >= 3:
            severity = 'CRITICAL'
        elif len(flags) >= 2:
            severity = 'HIGH'
        elif 'high-risk' in flags or 'ekilex' in flags:
            severity = 'MEDIUM'
        else:
            severity = 'LOW'
        issues.append({
            'word': word,
            'severity': severity,
            'flagged_by': flags,
            'correction': high_risk.get(word, ''),
        })
    return issues


def layers_not_run(results):
    """Layers that were asked for but did not finish. Their silence is not a pass."""
    return [name for name, r in results.items() if r.get('status') != 'ok']


def exit_code(issues, results):
    """0 clean, 1 findings to fix or review, 2 a layer did not run."""
    if any(i['severity'] != 'LOW' for i in issues):
        return 1
    return 2 if layers_not_run(results) else 0


def print_report(results, words, texts):
    """Print the unified final report."""
    banner('FINAL REPORT', MAGENTA)

    total_issues = collect_issues(results)
    severity_counts = {'CRITICAL': 0, 'HIGH': 0, 'MEDIUM': 0, 'LOW': 0}
    for issue in total_issues:
        severity_counts[issue['severity']] += 1
    not_run = layers_not_run(results)

    # Print results
    if not total_issues:
        print(f"  {GREEN}{BOLD}✓ No issues found by the layers that ran{NC}")
        print(f"  {GREEN}  {len(words)} words checked, 0 problems detected{NC}")
    else:
        print(f"  {BOLD}Issues found: {len(total_issues)}{NC}")
        print()

        # Group by severity
        for sev in ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']:
            sev_issues = [i for i in total_issues if i['severity'] == sev]
            if not sev_issues:
                continue

            color = RED if sev in ('CRITICAL', 'HIGH') else YELLOW if sev == 'MEDIUM' else DIM
            print(f"  {color}{BOLD}{sev} ({len(sev_issues)}):{NC}")
            for issue in sev_issues:
                flags_str = ', '.join(issue['flagged_by'])
                correction_str = f" → {GREEN}{issue['correction']}{NC}" if issue['correction'] else ''
                print(f"    {color}■{NC} {BOLD}{issue['word']}{NC}{correction_str}")
                print(f"      {DIM}flagged by: {flags_str}{NC}")
            print()

    # Show GEC corrections separately — they operate on text spans,
    # not single words, so they don't fit the word-severity table.
    gec = results.get('gec', {})
    gec_corr = gec.get('corrections', []) if isinstance(gec, dict) else []
    if gec_corr:
        print(f"  {YELLOW}{BOLD}TartuNLP GEC suggestions ({len(gec_corr)}):{NC}")
        for c in gec_corr[:15]:
            print(f"    {YELLOW}■{NC} {c['original']!r} → {GREEN}{c['suggestion']!r}{NC}")
        if len(gec_corr) > 15:
            print(f"    {DIM}... ({len(gec_corr) - 15} more){NC}")
        print()

    # Summary stats
    print(f"  {BOLD}{'─' * 50}{NC}")
    print(f"  {BOLD}Summary:{NC}")
    print(f"    Words checked:  {len(words)}")
    print(f"    Texts analyzed: {len(texts)}")

    # Compound analysis stat — useful diagnostic signal. If you had a lot
    # of compounds checked, you know Layer 3 did extra work protecting
    # against hallucinated compounds.
    morph = results.get('morphology', {}) or {}
    compound_count = len(morph.get('compounds', []))
    if compound_count:
        if results.get('ekilex', {}).get('status') == 'ok':
            print(f"    Compounds seen: {compound_count} (all checked in Ekilex)")
        else:
            print(f"    {RED}Compounds seen: {compound_count} — NOT checked in Ekilex (layer 3 did not run){NC}")

    print(f"    Layers run:     {len(results) - len(not_run)}/{len(results)} asked for")
    if not_run:
        print(f"    {RED}Did not run:    {', '.join(not_run)}{NC}")

    if severity_counts['CRITICAL']:
        print(f"    {RED}CRITICAL: {severity_counts['CRITICAL']}{NC}")
    if severity_counts['HIGH']:
        print(f"    {RED}HIGH:     {severity_counts['HIGH']}{NC}")
    if severity_counts['MEDIUM']:
        print(f"    {YELLOW}MEDIUM:   {severity_counts['MEDIUM']}{NC}")
    if severity_counts['LOW']:
        print(f"    {DIM}LOW:      {severity_counts['LOW']}{NC}")

    # Verdict
    print()
    if severity_counts['CRITICAL'] or severity_counts['HIGH']:
        print(f"  {RED}{BOLD}⛔ VERDICT: NEEDS FIXES — {severity_counts['CRITICAL'] + severity_counts['HIGH']} critical/high issues{NC}")
    elif severity_counts['MEDIUM']:
        print(f"  {YELLOW}{BOLD}⚠️  VERDICT: REVIEW NEEDED — {severity_counts['MEDIUM']} medium issues{NC}")
    elif not_run:
        print(f"  {YELLOW}{BOLD}⚠️  VERDICT: INCOMPLETE — did not run: {', '.join(not_run)}. This is not a pass.{NC}")
    elif severity_counts['LOW']:
        print(f"  {GREEN}{BOLD}✅ VERDICT: MOSTLY CLEAN — {severity_counts['LOW']} minor issues{NC}")
    else:
        print(f"  {GREEN}{BOLD}✅ VERDICT: CLEAN — no word-level issues. Sentence structure is not checked here: read the text.{NC}")

    print()
    return total_issues


def generate_json_report(results, words, texts):
    """Generate JSON report."""
    issues = collect_issues(results)
    return json.dumps({
        'words_checked': len(words),
        'texts_analyzed': len(texts),
        'total_issues': len(issues),
        'issues': issues,
        'gec_corrections': results.get('gec', {}).get('corrections', []),
        'layers': {k: v.get('status', 'unknown') for k, v in results.items()},
        'layers_not_run': layers_not_run(results),
        'exit_code': exit_code(issues, results),
    }, ensure_ascii=False, indent=2)


def selftest():
    """Known-answer check of the parts that failed silently before. Needs network + EKILEX_API_KEY."""
    devnull = open(os.devnull, 'w')
    real, sys.stdout = sys.stdout, devnull
    try:
        words = ['päikesekiir', 'paiksekiir', 'klientidele', 'toode']
        morph = run_morphology(words)
        ekilex = run_ekilex(words, morph['compounds'], morph['analysis'])
        risk = run_high_risk_check(words, ['kаss'])  # Cyrillic а
        key = os.environ.get('EKILEX_API_KEY', '')
        real_words = [w for w in HIGH_RISK_CORRECTIONS if key and ekilex_has(w, key)]
        broken = {'ekilex': {'status': 'error'}}
        extracted = extract_estonian_strings(
            "<style>.a::before{content:'õ'}</style><p title=\"Sõnad\">Tere, s&otilde;ber!</p>"
            "<script>var a = 'K\\u00fcsimus'; // don't\nvar b = \"<b>Õige</b> vastus\"; var c = 'code';</script>")
    finally:
        sys.stdout = real
        devnull.close()
    checks = {
        'layer 2 splits compounds': 'paiksekiir' in morph['compounds'],
        'layer 3 answers': ekilex['status'] == 'ok',
        'made-up compound is flagged': ekilex['not_found'] == ['paiksekiir'],
        'inflected form is found by its lemma': 'klientidele' in ekilex.get('found', []),
        'correct word "toode" is not high-risk': not any(i['word'] == 'toode' for i in risk['issues']),
        'Cyrillic lookalike is flagged': any(i['word'] == 'kаss' for i in risk['issues']),
        'no real word in the high-risk table': not real_words,
        'a failed layer is never a pass': exit_code([], broken) == 2,
        'extractor takes text, not code': sorted(extracted) == ['Küsimus', 'Sõnad', 'Tere, sõber!', 'Õige vastus'],
    }
    for name, ok in checks.items():
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    return 0 if all(checks.values()) else 1


def main():
    parser = argparse.ArgumentParser(
        description='Ultimate Estonian Language Checker — 6-layer pipeline',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Layers:
  1. Hunspell    — Fast offline typo detection
  2. EstNLTK     — Morphology + compound decomposition (CompoundWordTagger)
  3. Ekilex      — Authoritative dictionary; force-checks compounds from layer 2
  4. GPT         — Contextual grammar (needs --gpt flag + OPENAI_API_KEY)
  5. High-risk   — Known Estonian misspelling patterns
  6. TartuNLP GEC — Llammas-based grammar correction (needs --gec; uploads text)

Examples:
  %(prog)s "Tere, kuidas läheb?"
  %(prog)s --words "klient pakkumine valekirj"
  %(prog)s --file index.html --extract-estonian
  %(prog)s --layers 1,2 --words "quick check"
  %(prog)s --gpt --gpt-model gpt-5.4 "Full check with GPT"
  %(prog)s --gec "Text to send to TartuNLP GEC"
        """
    )
    parser.add_argument('text', nargs='*', help='Text to check')
    parser.add_argument('--words', '-w', help='Space-separated words to check')
    parser.add_argument('--file', '-f', help='File to check (text file or HTML/JS)')
    parser.add_argument('--extract-estonian', '-e', action='store_true',
                        help='Extract Estonian text from HTML/JS file')
    parser.add_argument('--layers', '-l', default='1,2,3,5',
                        help='Comma-separated layers to run (default: 1,2,3,5). Add 4 for GPT, 6 for TartuNLP GEC.')
    parser.add_argument('--gpt', action='store_true', help='Enable GPT layer (layer 4)')
    parser.add_argument('--gpt-model', default='gpt-5.4', help='GPT model to use (default: gpt-5.4)')
    parser.add_argument('--gpt-focus', default='all',
                        help='GPT focus area (all|words|grammar|syllables|time)')
    parser.add_argument('--gec', action='store_true',
                        help='Enable TartuNLP GEC layer 6 (uploads text to api.tartunlp.ai)')
    parser.add_argument('--json', '-j', action='store_true', help='JSON output')
    parser.add_argument('--quiet', '-q', action='store_true', help='Only show issues')
    parser.add_argument('--ekilex-all', action='store_true',
                        help='Check ALL words in Ekilex, not just suspicious ones')
    parser.add_argument('--selftest', action='store_true',
                        help='Check the checker with known words (needs network + EKILEX_API_KEY)')

    args = parser.parse_args()

    if args.selftest:
        sys.exit(selftest())

    # Determine which layers to run
    layers = set(int(x) for x in args.layers.split(','))
    if args.gpt:
        layers.add(4)
    if args.gec:
        layers.add(6)

    # Collect input text
    texts = []
    words = []

    if args.file:
        if args.extract_estonian:
            texts = extract_estonian_from_html(args.file)
            words = extract_words(texts)
        else:
            with open(args.file, 'r', encoding='utf-8') as f:
                content = f.read()
            texts = [content]
            words = extract_words(texts)
    elif args.words:
        words = args.words.split()
        texts = [args.words]
    elif args.text:
        full_text = ' '.join(args.text)
        texts = [full_text]
        words = extract_words(texts)
    else:
        # Read from stdin
        content = sys.stdin.read()
        texts = [content]
        words = extract_words(texts)

    if not words:
        print(f"{RED}No Estonian words found to check.{NC}")
        sys.exit(1)

    if not args.json:
        banner('ESTONIAN ULTIMATE CHECKER', CYAN)
        print(f"  {BOLD}Words to check:{NC} {len(words)}")
        print(f"  {BOLD}Texts/snippets:{NC} {len(texts)}")
        print(f"  {BOLD}Layers:{NC} {', '.join(str(l) for l in sorted(layers))}")
        if len(words) <= 20:
            print(f"  {DIM}Words: {', '.join(words)}{NC}")
        print()

    # Run pipeline
    results = {}
    real_stdout = sys.stdout
    if args.json:
        sys.stdout = open(os.devnull, 'w')  # layer progress lines must not come before the JSON

    # Layer 1: Hunspell
    if 1 in layers:
        results['hunspell'] = run_hunspell(words)
        print()

    # Layer 2: EstNLTK Morphology
    if 2 in layers:
        results['morphology'] = run_morphology(words)
        print()

    # Layer 3: Ekilex Dictionary
    if 3 in layers:
        # Smart: only check words that are suspicious from layers 1-2
        suspicious = set()
        if results.get('hunspell', {}).get('misspelled'):
            suspicious.update(results['hunspell']['misspelled'])
        if results.get('morphology', {}).get('unknown'):
            suspicious.update(results['morphology']['unknown'])

        # 2026 upgrade: every word that Layer 2 decomposed into a compound
        # gets force-checked in Ekilex regardless of Hunspell verdict. This
        # is the only defense against AI-hallucinated compounds that
        # Hunspell's et_EE accepts generatively.
        morph = results.get('morphology', {})
        results['ekilex'] = run_ekilex(
            words if args.ekilex_all else suspicious,
            forced_compounds=morph.get('compounds', []),
            analysis=morph.get('analysis', {}),
        )
        print()

    # Layer 4: GPT (optional, expensive)
    if 4 in layers:
        source = args.file if args.file else texts
        results['gpt'] = run_gpt(source, model=args.gpt_model, focus=args.gpt_focus)
        print()

    # Layer 5: High-risk patterns
    if 5 in layers:
        results['high_risk'] = run_high_risk_check(words, texts)
        print()

    # Layer 6: TartuNLP GEC (optional, uploads to api.tartunlp.ai)
    if 6 in layers:
        results['gec'] = run_gec(texts)
        print()

    # Final report
    sys.stdout = real_stdout
    if args.json:
        print(generate_json_report(results, words, texts))
    else:
        print_report(results, words, texts)
    sys.exit(exit_code(collect_issues(results), results))


if __name__ == '__main__':
    main()
