"""Speech recognition metrics: word error rate (WER) and character error rate (CER)."""
import re


def normalize(text: str) -> str:
    """Lower-case, no punctuation, apostrophes split words ("l'école" -> "l école")."""
    t = text.lower().replace("’", "'")
    t = re.sub(r"[^\w\s]", " ", t)          # \w keeps accented letters: "é" is not removed
    return " ".join(t.split())


def edit_distance(ref, hyp) -> int:
    """Minimum number of substitutions + deletions + insertions to turn ref into hyp."""
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i]
        for j, h in enumerate(hyp, 1):
            cur.append(min(prev[j] + 1,              # deletion
                           cur[j - 1] + 1,           # insertion
                           prev[j - 1] + (r != h)))  # substitution (or match)
        prev = cur
    return prev[-1]


def word_errors(ref: str, hyp: str) -> tuple[int, int]:
    """(number of word errors, number of reference words)."""
    r, h = normalize(ref).split(), normalize(hyp).split()
    return edit_distance(r, h), len(r)


def wer(ref: str, hyp: str) -> float:
    errors, n = word_errors(ref, hyp)
    return errors / max(n, 1)


def cer(ref: str, hyp: str) -> float:
    r, h = normalize(ref).replace(" ", ""), normalize(hyp).replace(" ", "")
    return edit_distance(r, h) / max(len(r), 1)
