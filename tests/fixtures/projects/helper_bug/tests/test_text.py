from textkit.text import most_common, tokens, unique_words, word_count


def test_word_count_simple():
    assert word_count("the quick brown fox") == 4


def test_word_count_punctuation():
    assert word_count("Hello, world! Hello.") == 3


def test_word_count_possessive():
    assert word_count("Bob's dog barks") == 3


def test_word_count_empty():
    assert word_count("   ") == 0


def test_unique_words():
    assert unique_words("a b a c") == {"a", "b", "c"}


def test_unique_words_case():
    assert unique_words("Dog dog DOG") == {"dog"}


def test_unique_words_possessive():
    assert unique_words("Bob's dog and Bob") == {"bob", "dog", "and"}


def test_most_common():
    assert most_common("x y x z x") == ["x"]


def test_most_common_possessive():
    assert most_common("Ann's cat. Ann's hat. Ann") == ["ann"]


def test_tokens_strip():
    assert tokens('"quoted" words;') == ["quoted", "words"]
