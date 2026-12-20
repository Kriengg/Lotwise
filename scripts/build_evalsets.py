"""Build ADK evalset files from tests/eval/cases.json.

    python scripts/build_evalsets.py

Writes one evalset per parcel source, because the source is a process-wide setting:
  tests/eval/hamilton_synthetic.evalset.json  (run with LOTWISE_PARCEL_SOURCE=synthetic)
  tests/eval/hamilton_live.evalset.json       (run with LOTWISE_PARCEL_SOURCE=hamilton_open_data)
"""

import json
from pathlib import Path

from google.adk.evaluation.eval_case import EvalCase, IntermediateData, Invocation
from google.adk.evaluation.eval_set import EvalSet
from google.genai import types

ROOT = Path(__file__).resolve().parents[1]
EVAL_DIR = ROOT / "tests" / "eval"
FILES = {"synthetic": "hamilton_synthetic", "hamilton_open_data": "hamilton_live"}


def expected_calls(case: dict) -> list[types.FunctionCall]:
    calls = [types.FunctionCall(name="lookup_parcel", args={"address": case["address"]})]
    if case["expect"]["lookup"] == "found":
        calls.append(types.FunctionCall(name="assess_hamilton_suites", args=case["facts"]))
    calls.append(types.FunctionCall(name="get_disclaimer", args={}))
    return calls


def to_eval_case(case: dict) -> EvalCase:
    exp = case["expect"]
    summary = ", ".join(f"{k}={v}" for k, v in exp.items())
    return EvalCase(
        eval_id=case["id"],
        conversation=[
            Invocation(
                invocation_id=f"{case['id']}-1",
                user_content=types.Content(role="user", parts=[types.Part(text=case["prompt"])]),
                final_response=types.Content(role="model", parts=[types.Part(text=f"Expected: {summary}")]),
                intermediate_data=IntermediateData(tool_uses=expected_calls(case)),
            )
        ],
    )


def main() -> None:
    cases = json.loads((EVAL_DIR / "cases.json").read_text())["cases"]
    for source, stem in FILES.items():
        chosen = [to_eval_case(c) for c in cases if c["source"] == source]
        eval_set = EvalSet(eval_set_id=stem, name=stem, eval_cases=chosen)
        out = EVAL_DIR / f"{stem}.evalset.json"
        out.write_text(eval_set.model_dump_json(indent=2, by_alias=True, exclude_none=True) + "\n")
        print(f"wrote {out.relative_to(ROOT)} ({len(chosen)} cases)")


if __name__ == "__main__":
    main()
