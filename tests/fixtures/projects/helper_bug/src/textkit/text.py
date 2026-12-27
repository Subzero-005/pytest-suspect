from collections import Counter


def _normalize(word):
    word = word.strip(".,!?;:\"")
    if word.endswith("'s"):
        word = word[:-1]  # planted bug: should drop both characters (word[:-2])
    return word.lower()


def tokens(text):
    return [w for w in (_normalize(raw) for raw in text.split()) if w]


def word_count(text):
    return len(tokens(text))


def unique_words(text):
    return set(tokens(text))


def most_common(text, n=1):
    return [word for word, _ in Counter(tokens(text)).most_common(n)]
