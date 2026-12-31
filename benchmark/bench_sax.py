import pytest

from lxml import sax

pytestmark = pytest.mark.lxml_only

TEXT_FRAGMENT_COUNTS = (100, 1000, 10000)
TEXT_FRAGMENT_SIZES = pytest.mark.parametrize(
    "fragment_count", TEXT_FRAGMENT_COUNTS,
    ids=[f"fragments{count}" for count in TEXT_FRAGMENT_COUNTS])


@pytest.fixture
def text_fragments(fragment_count):
    "Small text fragments, prepared outside the timed benchmark."
    return tuple('fragment %d ' % i for i in range(fragment_count))


def _fresh_handler_setup(fragments, with_child):
    def setup():
        handler = sax.ElementTreeContentHandler()
        handler.startElement('root')
        if with_child:
            handler.startElement('child')
            handler.endElement('child')
        return (handler, fragments), {}
    return setup


def _append_character_events(handler, fragments):
    for fragment in fragments:
        handler.characters(fragment)
    handler.endElement('root')


@TEXT_FRAGMENT_SIZES
def test_sax_character_text_fragments(run_mutating, text_fragments):
    run_mutating(
        _append_character_events,
        _fresh_handler_setup(text_fragments, with_child=False))


@TEXT_FRAGMENT_SIZES
def test_sax_character_tail_fragments(run_mutating, text_fragments):
    run_mutating(
        _append_character_events,
        _fresh_handler_setup(text_fragments, with_child=True))
