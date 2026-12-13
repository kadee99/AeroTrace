import random
import pytest

from app.autocomplete import Autocomplete
from app.barrels import BarrelIndex, build_barrels
from app.lexicon import Lexicon
from app.preprocessing import tokenize

def make(freqs):
    lexicon = Lexicon()
    lexicon.add_terms(freqs)
    return Autocomplete.from_lexicon(lexicon, lambda i: freqs[lexicon.get_term(i)])

@pytest.fixture
def auto():
    return make({"engine": 9, "engines": 4, "enter": 4, "enroute": 2, "end": 1,
                 "entry": 1, "failure": 5, "failed": 7, "crj700": 3, "a": 20})

def test_order_is_frequency_then_alphabet(auto):
    assert auto.suggest("en") == ["engine", "engines", "enter", "enroute", "end"]

def test_limit_and_fewer_matches(auto):
    assert auto.suggest("en", 3) == ["engine", "engines", "enter"]
    assert auto.suggest("fai") == ["failed", "failure"]
    assert auto.suggest("en", 0) == []

@pytest.mark.parametrize("text", ["", "   ", "zebra", "engine ", "engine?", "é", "éen",
                                  "x" * 600, None])
def test_no_invented_suggestions(auto, text):
    assert auto.suggest(text) == []

def test_case_punctuation_and_multiword(auto):
    assert auto.suggest("ENG") == ["engine", "engines"]
    assert auto.suggest("Engine  fai") == ["engine failed", "engine failure"]
    assert auto.suggest("(fai") == ["(failed", "(failure"]

def test_compound(auto):
    assert auto.suggest("CRJ-7") == ["crj700"]
    assert auto.suggest("crj/en", 1) == ["crj/engine"]

def test_update_adds_words_without_changing_old_object(auto):
    newer = auto.with_updates({"enzyme": 50, "end": 10})
    assert newer.suggest("en", 3) == ["enzyme", "end", "engine"]
    assert auto.suggest("en", 3) == ["engine", "engines", "enter"]
    assert auto.suggest("enz") == []

def test_updates_match_a_full_rebuild():
    rng = random.Random(7)
    freqs = {}
    current = make(freqs)
    for _ in range(40):
        changed = {}
        for _ in range(15):
            word = "".join(rng.choice("abc") for _ in range(rng.randint(1, 5)))
            changed[word] = freqs.get(word, 0) + rng.randint(1, 4)
            freqs[word] = changed[word]
        current = current.with_updates(changed)
    rebuilt = make(freqs)
    for prefix in {w[:n] for w in freqs for n in range(1, len(w) + 1)}:
        assert current.suggest(prefix, 10) == rebuilt.suggest(prefix, 10)

def test_works_with_real_lexicon_and_barrels(tmp_path):
    lexicon = Lexicon()
    lexicon.add_terms(["runway", "run"])
    inverted = tmp_path / "inverted_index.jsonl"
    inverted.write_text('{"term_id":0,"postings":[[1,1,[0]],[2,1,[0]]]}\n'
                        '{"term_id":1,"postings":[[1,1,[1]]]}\n', encoding="utf-8")
    build_barrels(inverted, tmp_path / "barrels")
    index = BarrelIndex.open(tmp_path / "barrels")
    assert Autocomplete.from_lexicon(lexicon, index.doc_freq).suggest("ru") == ["runway", "run"]

@pytest.mark.parametrize("limit", [2.5, "5", None, True, -1])
def test_invalid_limit_returns_nothing(auto, limit):
    assert auto.suggest("en", limit) == []

@pytest.mark.parametrize("update", [
    {"": 1}, {5: 1}, {"Engine": 1}, {"two words": 1}, {"x" * 41: 1},
    {"enzyme": -1}, {"enzyme": 2.5}, {"enzyme": "3"}, {"enzyme": True},
    {"enzyme": 5, "bad word": 1},
])
def test_invalid_update_is_rejected_and_old_object_kept(auto, update):
    with pytest.raises(ValueError):
        auto.with_updates(update)
    assert auto.suggest("enz") == []

def test_lower_total_is_rejected_even_outside_top_ten():
    freqs = {f"a{i:02}": 100 - i for i in range(12)}  # a11 is not in the top 10 of "a"
    auto = make(freqs)
    for word in ("a00", "a11"):
        with pytest.raises(ValueError, match="went down"):
            auto.with_updates({word: 1})
    newer = auto.with_updates({"a11": 500})
    with pytest.raises(ValueError, match="went down"):
        newer.with_updates({"a11": 499})
    assert newer.with_updates({"a11": 500}).suggest("a", 1) == ["a11"]

def test_tokenizer_never_produces_hyphen_or_slash():
    tokens = tokenize("CRJ-700 LNAV/VNAV RNP-Z well-known 10-15")
    assert all("-" not in t and "/" not in t for t in tokens)