import argparse
import json
import re
import unicodedata
from pathlib import Path


def tokens(text):
    normalized = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    return re.findall(r"[^\W_]+(?:'[^\W_]+)*", normalized, flags=re.UNICODE)


def word_error_rate(reference, hypothesis):
    expected, actual = tokens(reference), tokens(hypothesis)
    if not expected:
        raise ValueError("WER needs a nonempty reference. Evaluate no-speech clips separately.")
    previous = [(i, 0, 0, i) for i in range(len(actual) + 1)]
    for index, target in enumerate(expected, 1):
        current = [(index, 0, index, 0)]
        for position, word in enumerate(actual, 1):
            if word == target:
                current.append(previous[position - 1])
            else:
                substitution = previous[position - 1]
                deletion = previous[position]
                insertion = current[-1]
                current.append(
                    min(
                        (
                            substitution[0] + 1,
                            substitution[1] + 1,
                            substitution[2],
                            substitution[3],
                        ),
                        (deletion[0] + 1, deletion[1], deletion[2] + 1, deletion[3]),
                        (insertion[0] + 1, insertion[1], insertion[2], insertion[3] + 1),
                        key=lambda option: option[0],
                    )
                )
        previous = current
    errors, substitutions, deletions, insertions = previous[-1]
    return {
        "reference_words": len(expected),
        "substitutions": substitutions,
        "deletions": deletions,
        "insertions": insertions,
        "wer_percent": round(100 * errors / len(expected), 4),
    }


def main():
    parser = argparse.ArgumentParser(description="Measure WER using a verified text reference.")
    parser.add_argument("reference", type=Path)
    parser.add_argument("hypothesis", type=Path)
    args = parser.parse_args()
    try:
        result = word_error_rate(
            args.reference.read_text(encoding="utf-8-sig"),
            args.hypothesis.read_text(encoding="utf-8-sig"),
        )
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
