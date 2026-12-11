"""Citation-check tests.

The judgement being pinned here is that this flags rather than judges. It
compares vocabulary, not meaning, so a correct paraphrase can score low and a
wrong claim built from words that were said will score high. Everything it
reports is a prompt to re-read one line, and the tests below exist mainly to
stop that quietly turning into a verdict.
"""
from meeting_scribe import citations as C


def segs(pairs):
    """[(start_seconds, text)] -> segments, each 10 seconds long."""
    return [{"start": t, "end": t + 10, "text": txt} for t, txt in pairs]


TRANSCRIPT = segs([
    (0, "Good morning everyone, shall we start with the asset label update."),
    (60, "For FEED the integration is working live now, that one is done."),
    (120, "The LEDGER side hit an issue at Vaultware, they gave us no details."),
    (300, "Priya will confirm whether REGNO counts as PII by Tuesday the sixteenth."),
    (600, "Nothing much on that, yeah, okay, thank you, yes correct."),
])


# --- parsing ----------------------------------------------------------------

def test_mm_ss_and_h_mm_ss_both_parse():
    rows = C.parse("- FEED integration live `[01:51]`.\n- Payrunner flow agreed `[1:04:09]`.")
    assert rows[0]["seconds"] == [111]
    assert rows[1]["seconds"] == [3849]


def test_a_range_on_one_line_is_one_claim():
    """A line citing a span is making a single claim across it. Checking the end
    of a range against the start of a sentence would flag correct work."""
    rows = C.parse("The flowchart was corrected `[25:20]`-`[27:51]`.")
    assert len(rows) == 1
    assert rows[0]["seconds"] == [1520, 1671]


def test_markdown_furniture_is_not_part_of_the_claim():
    assert C.claim_text("- **FEED** is **working live** `[01:51]`.") == "FEED is working live ."
    assert "|" not in C.claim_text("| 1 | ACME | Do the thing | `[22:23]` |")


def test_lines_without_citations_are_ignored():
    assert C.parse("## A heading\n\nSome prose with no timestamp.") == []


def test_a_citation_with_no_claim_is_dropped():
    assert C.parse("`[01:51]`") == []


# --- verifying --------------------------------------------------------------

def test_a_supported_claim_passes():
    md = "- **FEED** integration is **working live** `[01:10]`."
    row = C.verify(md, TRANSCRIPT)[0]
    assert row["flagged"] is False, row


def test_a_claim_citing_the_wrong_moment_is_flagged():
    """The failure this exists for: the words are real, the timestamp is not."""
    md = "- **FEED** integration is **working live** `[10:00]`."
    row = C.verify(md, TRANSCRIPT)[0]
    assert row["flagged"] is True
    assert "check this one" in row["verdict"]


def test_a_timestamp_past_the_end_is_called_out_specifically():
    md = "- Something was agreed `[45:00]`."
    row = C.verify(md, TRANSCRIPT)[0]
    assert "past the end" in row["verdict"]


def test_silence_at_the_cited_moment_is_called_out():
    md = "- A decision was taken `[03:30]`."
    sparse = segs([(0, "hello"), (600, "goodbye")])
    row = C.verify(md, sparse)[0]
    assert "nothing was said" in row["verdict"]


def test_common_meeting_words_do_not_prop_up_a_claim():
    """Weights come from the transcript, so 'yeah okay thank you' is worth
    nothing. Without that, any claim lands near a filler-heavy stretch and
    passes."""
    md = "- Yeah okay thank you yes correct `[01:10]`."
    row = C.verify(md, TRANSCRIPT)[0]
    assert row["support"] < 0.5, row


def test_a_distinctive_term_carries_the_match():
    md = "- Priya to confirm whether REGNO counts as PII `[05:05]`."
    row = C.verify(md, TRANSCRIPT)[0]
    assert row["flagged"] is False and row["support"] > 0.5, row


def test_nothing_to_check_returns_nothing():
    assert C.verify("", TRANSCRIPT) == []
    assert C.verify("- a claim `[01:00]`.", []) == []


# --- reporting --------------------------------------------------------------

def test_a_clean_report_does_not_claim_correctness():
    """It compares wording. Saying 'all verified' would be a lie that gets
    believed, which is worse than saying nothing."""
    md = "- **FEED** integration is **working live** `[01:10]`."
    out = C.render_markdown(C.verify(md, TRANSCRIPT))
    assert "not the same as the claims" in out
    assert "verified" not in out.lower()


def test_flagged_lines_are_listed_worst_first():
    md = ("- Priya to confirm whether REGNO counts as PII `[05:05]`.\n"
          "- Totally unrelated helicopter procurement budget `[01:10]`.\n"
          "- Another unrelated submarine maintenance roster `[01:10]`.")
    out = C.render_markdown(C.verify(md, TRANSCRIPT), path="minutes.md")
    assert "minutes.md" in out
    assert "worth a look" in out
    assert "helicopter" in out or "submarine" in out


def test_a_line_that_only_points_at_a_span_is_not_a_claim():
    """Real documents are full of section headings whose entire content is a
    range: `[03:29]`-`[06:38]`. Scored, those became most of what this flagged,
    which teaches the reader to skim past the genuine ones."""
    assert C.parse("`[03:29]`-`[06:38]`") == []
    assert C.parse("## 4. Shipping `[12:00]`") == [], "a two-word heading still points"
    assert len(C.parse("- FEED integration is working live `[01:51]`.")) == 1
