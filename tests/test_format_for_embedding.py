from bjj_rules_rag.chunking import format_for_embedding
from bjj_rules_rag.models import RuleChunk


def test_format_single_line():
    chunk = RuleChunk(text="1.1 A demo rule.", source_section="ARTICLE 1 - DEMO > 1.1")
    assert (
        format_for_embedding(chunk) == "search_document: [ARTICLE 1 - DEMO > 1.1]\n1.1 A demo rule."
    )


def test_format_multiline_text_and_part_suffix_kept_verbatim():
    chunk = RuleChunk(
        text="A) First line.\nGESTURE: Demo gesture.",
        source_section="RULES BOOK > ARTICLE 2 - DEMO > 2.1 Heading > A) (part 1/2)",
    )
    assert format_for_embedding(chunk) == (
        "search_document: [RULES BOOK > ARTICLE 2 - DEMO > 2.1 Heading > A) (part 1/2)]\n"
        "A) First line.\nGESTURE: Demo gesture."
    )


def test_format_does_not_strip_or_escape():
    chunk = RuleChunk(text="  [x]\n", source_section="")
    assert format_for_embedding(chunk) == "search_document: []\n  [x]\n"
