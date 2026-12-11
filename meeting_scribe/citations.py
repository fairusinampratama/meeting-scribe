"""Check that each `[mm:ss]` in a write-up is supported by the transcript there.

Every factual error this project has produced came from the step where a human
or a model reads a transcript and writes a claim beside a timestamp. The
transcription itself has made almost none -- word counts hold within a few
percent even through a total structural collapse. So this checks the claims, not
the words.

**It cannot tell you a claim is true.** There is no model here and no reference
text; it compares vocabulary. What it can tell you is that a sentence cites a
moment where none of its distinctive terms were said, which is the signature of
a citation pointing at the wrong place -- the mistake that put a wrong owner on
an action item in September and took two meetings to undo.

So every output is **a prompt to look**, never a verdict. Minutes paraphrase,
and paraphrase scores low; a flagged line is usually fine. The value is that the
flagged set is short enough to re-read, where the whole document is not.

Word weights come from the transcript itself, so "I think", "yeah" and "parking
label" count for nothing and a date or a name counts for a lot. That machinery
is reconcile's -- imported rather than copied, because two implementations of
one idea drift apart.
"""
import re

from .reconcile import _keys, build_idf, _directional

# Below this many meaningful words, a line is pointing rather than asserting.
MIN_CLAIM_TOKENS = 2

# `[4:53]`, `[04:53]`, `[1:04:09]`, with or without surrounding backticks.
CITATION = re.compile(r"\[(\d{1,2}):(\d{2})(?::(\d{2}))?\]")

# Markdown furniture, and the citations themselves, are not part of the claim.
_STRIP = re.compile(r"(\*\*|`|^[\s>#\-*]+|\[[^\]]*\]\([^)]*\))", re.M)


def _seconds(m):
    a, b, c = m.group(1), m.group(2), m.group(3)
    return int(a) * 3600 + int(b) * 60 + int(c) if c else int(a) * 60 + int(b)


def claim_text(line):
    """The assertion on a line, with markdown and citations removed.

    Table rows keep their cells as words rather than being split up: the claim
    in `| 1 | ACME | Confirm REGNO is not PII | Tue 16 Dec |` is all of it.
    """
    s = CITATION.sub(" ", line)
    s = _STRIP.sub(" ", s)
    s = s.replace("|", " ")
    return " ".join(s.split())


def parse(markdown):
    """Every cited line: {line, seconds, claim}.

    Citations on one line are grouped, because a line citing a range is making
    one claim across that span, and checking the end of a range against the
    start of a sentence would flag correct work.
    """
    out = []
    for i, line in enumerate(markdown.split("\n"), start=1):
        times = [_seconds(m) for m in CITATION.finditer(line)]
        if not times:
            continue
        claim = claim_text(line)
        # A line whose whole content is citations and punctuation asserts
        # nothing -- a section heading like `[03:29]`-`[06:38]` is pointing at a
        # span, not claiming anything about it. Scored, those became the bulk of
        # what this flagged, which would have trained the reader to skim past
        # the real ones.
        if len(_keys(claim)[0]) >= MIN_CLAIM_TOKENS:
            out.append({"line": i, "seconds": sorted(times), "claim": claim})
    return out


def window_text(segments, times, before=20.0, after=60.0):
    """Transcript around the cited moments, joined.

    Asymmetric on purpose: a citation marks where something was said, and the
    sentence that matters usually follows it rather than precedes it. The window
    is generous because a claim often summarises a stretch of back-and-forth.
    """
    spans = [(t - before, t + after) for t in times]
    picked = [s for s in segments
              if any(a <= s.get("start", 0) <= b or a <= s.get("end", 0) <= b
                     for a, b in spans)]
    return " ".join(s.get("text", "") for s in picked)


def verify(markdown, segments, before=20.0, after=60.0, flag_below=0.30):
    """Score every citation by how much of its claim was actually said there.

    `flag_below` is deliberately loose. Minutes paraphrase, so a correct line
    routinely scores in the middle; only a near-total absence of shared
    vocabulary is worth a human's attention. A gate that fires on ordinary
    paraphrase would be switched off within a week.
    """
    cites = parse(markdown)
    if not cites or not segments:
        return []

    idf = build_idf([s.get("text", "") for s in segments])
    coverage = max((s.get("end", 0) for s in segments), default=0)

    rows = []
    for c in cites:
        stems, _ = _keys(c["claim"])
        beyond = [t for t in c["seconds"] if t > coverage + 1]
        text = window_text(segments, c["seconds"], before, after)
        _, keys = _keys(text)
        score = _directional(stems, keys, idf) if stems else 0.0

        if beyond:
            verdict = "timestamp is past the end of the recording"
        elif not text.strip():
            verdict = "nothing was said at this timestamp"
        elif score < flag_below:
            verdict = "little shared wording -- check this one"
        else:
            verdict = "ok"
        rows.append({**c, "support": round(score, 3), "verdict": verdict,
                     "flagged": verdict != "ok"})
    return rows


def render_markdown(rows, path=""):
    flagged = [r for r in rows if r["flagged"]]
    head = (f"**{len(rows)} citation(s) checked"
            + (f" in {path}" if path else "")
            + f" · {len(flagged)} worth a look**")
    if not flagged:
        return head + (chr(10)*2 + "Nothing stood out. That is not the same as the claims "
                        "being right -- this compares vocabulary, not meaning.")
    out = [head, "",
           "Each line below cites a moment where little of its wording was said. "
           "Paraphrase scores low too, so most will be fine -- the point is that "
           "this list is short enough to re-read.", "",
           "| Line | Cites | Support | Claim |", "|---|---|---|---|"]
    for r in sorted(flagged, key=lambda x: x["support"]):
        ts = ", ".join(f"{t//60:02d}:{t%60:02d}" for t in r["seconds"])
        out.append(f"| {r['line']} | {ts} | {r['support']:.2f} | {r['claim'][:90]} |")
        if r["verdict"] != "little shared wording -- check this one":
            out.append(f"| | | | **{r['verdict']}** |")
    return "\n".join(out)
