"""Score saved responses without model calls or the validator's answer comparator."""
import contextlib
import argparse
import io
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from Mathematical_Vericore import compute_ground_truth, validate_solution
from Services.problemTypeDetector import classify


def numeric_answers(value):
    if not isinstance(value, list) or not value:
        raise ValueError('final_answer must be a nonempty list of finite JSON numbers')
    if any(type(x) not in (int, float) or not math.isfinite(x) for x in value):
        raise ValueError('final_answer must contain finite JSON numbers')
    return sorted(set(value))


def main():
    folder = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser()
    parser.add_argument('--cases', default='high_school_100.json')
    parser.add_argument('--responses', default='high_school_100_responses.jsonl')
    parser.add_argument('--output-prefix', default='high_school_100')
    args = parser.parse_args()
    cases = json.loads((folder / args.cases).read_text(encoding='utf-8'))
    by_id = {case['id']: case for case in cases}
    keys = ['correct_accepted', 'correct_rejected', 'incorrect_accepted', 'incorrect_rejected',
            'correct_unverified', 'incorrect_unverified']
    counts = dict.fromkeys(keys, 0)
    topics = {}
    details = []
    seen = set()


    for line in (folder / args.responses).read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        if record['id'] not in by_id:
            raise ValueError('Response IDs do not match this dataset. Use --responses with the matching response file.')
        case = by_id[record['id']]
        if case['id'] in seen:
            raise ValueError(f"Duplicate response: {case['id']}")
        if record['question'] != case['question']:
            raise ValueError(f"Question changed: {case['id']}")
        seen.add(case['id'])
        parse_error = None
        parsed = {}
        try:
            parsed = json.loads(record['raw_response'])
            answers = numeric_answers(parsed['final_answer'])
            expected = numeric_answers(case['expected'])
            correct = len(answers) == len(expected) and all(
                math.isclose(a, b, rel_tol=0, abs_tol=1e-6) for a, b in zip(answers, expected))
        except (ValueError, TypeError, KeyError) as error:
            parse_error = str(error)
            correct = False
            parsed = {}
        with contextlib.redirect_stdout(io.StringIO()):
            truth = compute_ground_truth(
                question=case["question"],
                integral_data=case.get("integral"),
            )

            validation = validate_solution(
                case["question"],
                parsed,
                truth,
                classify(case["question"]),
            )
        accepted = validation['valid']
        decision = ('_unverified' if validation.get('status') == 'unverified'
                    else '_accepted' if accepted else '_rejected')
        outcome = ('correct' if correct else 'incorrect') + decision
        counts[outcome] += 1
        topic = topics.setdefault(case['topic'], dict.fromkeys(keys, 0))
        topic[outcome] += 1
        details.append({'id': case['id'], 'expected': case['expected'],
                        'model_answer': parsed.get('final_answer'), 'outcome': outcome,
                        'parse_error': parse_error, 'validation_reason': validation['reason'],
                        'validation_status': validation['status'],
                        'verification_scope': validation.get('verification_scope'),
                        'steps_status': validation['steps_status']})

    total = len(details)
    correct_count = counts['correct_accepted'] + counts['correct_rejected'] + counts['correct_unverified']
    accepted_count = counts['correct_accepted'] + counts['incorrect_accepted']
    wrong_count = total - correct_count
    metrics = {
        'dataset_size': len(cases), 'total_scored': total,
        'missing_ids': sorted(set(by_id) - seen),
        'raw_accuracy': correct_count / total if total else None,
        'validation_accepted': accepted_count,
        'validation_unverified': counts['correct_unverified'] + counts['incorrect_unverified'],
        **counts,
        'parse_errors': sum(row['parse_error'] is not None for row in details),
        'incorrect_rejection_rate': counts['incorrect_rejected'] / wrong_count if wrong_count else None,
        'accepted_accuracy': counts['correct_accepted'] / accepted_count if accepted_count else None,
        'coverage': accepted_count / total if total else None,
        'correct_rejection_rate':counts['correct_rejected']/correct_count if correct_count else None,
        'by_topic': topics,
    }
    (folder / f'{args.output_prefix}_metrics.json').write_text(json.dumps(metrics, indent=2), encoding='utf-8')
    (folder / f'{args.output_prefix}_scores.json').write_text(json.dumps(details, indent=2), encoding='utf-8')
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
