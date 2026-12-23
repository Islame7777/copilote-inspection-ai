"""Create a small deterministic summary from the measured local RAG run."""
import argparse
import json
from pathlib import Path


def summarize(source: Path) -> dict:
    report = json.loads(source.read_text(encoding="utf-8"))
    return {key: report[key] for key in (
        "evaluated_at_utc", "dataset", "questions", "recall_at_3",
        "expected_source_top1", "mean_reciprocal_rank",
        "top1_passage_contains_predeclared_fact", "valid_top1_citation", "limitations"
    )}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    summary = summarize(args.input)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")


if __name__ == "__main__":
    main()
