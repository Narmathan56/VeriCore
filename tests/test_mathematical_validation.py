"""Deterministic validator checks; no model API calls or benchmark overwrites."""
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

import Mathematical_Vericore as v

ROOT = Path(__file__).resolve().parents[1]


class ValidationTests(unittest.TestCase):
    def test_all_20_integrals_and_wrong_answers(self):
        cases = json.loads((ROOT / 'benchmarks/high_school_100.json').read_text())
        with ThreadPoolExecutor(max_workers=4) as pool:
            references = list(pool.map(
                lambda c: v.compute_ground_truth(integral_data=c['integral']), cases))
        for case, truth in zip(cases, references):
            with self.subTest(case=case['id']):
                self.assertEqual(truth['status'], 'computed', truth)
                self.assertAlmostEqual(truth['answer'][0], case['expected'][0], places=8)
                good = v.validate_solution(case['question'], {'final_answer': case['expected']}, truth)
                bad = v.validate_solution(case['question'], {'final_answer': [case['expected'][0]+1]}, truth)
                self.assertTrue(good['valid'])
                self.assertEqual(good['steps_status'], 'unverified')
                self.assertFalse(bad['valid'])

    def test_original_100_cases(self):
        cases = json.loads((ROOT / 'benchmarks/high_school_100_original.json').read_text())
        for case in cases:
            with self.subTest(case=case['id']):
                truth = v.compute_ground_truth(case['question'])
                self.assertTrue(v.validate_solution(case['question'],
                    {'final_answer': case['expected']}, truth)['valid'])

    def test_answer_parsing(self):
        self.assertEqual(v.normalize_answer('x=1/2'), [0.5])
        self.assertAlmostEqual(v.normalize_answer('sqrt(2)')[0], math.sqrt(2))
        self.assertEqual(v.normalize_answer('1e-7'), [1e-7])
        self.assertEqual(v.normalize_answer('x=2 or x=-2'), [-2, 2])
        for expr in ['2sin(pi/2)', '2 sin(pi/2)', 'what is two times three']:
            self.assertEqual(v.compute_ground_truth(expr)['status'], 'computed')

    def test_injection_and_unsupported_text(self):
        for text in ['__import__("os").getcwd()', 'x.__class__', 'Evaluate an integral']:
            self.assertEqual(v.compute_ground_truth(text)['status'], 'unverified')

    def test_single_finite_integral_answer(self):
        truth = {'type': 'integral', 'answer': [0.0]}
        for answer in [[0], [1e-7], '0']:
            self.assertTrue(v.validate_solution('integral', {'final_answer': answer}, truth)['valid'])
        for answer in [[1], [], [0, 1], [float('nan')], [float('inf')], [True], None]:
            self.assertFalse(v.validate_solution('integral', {'final_answer': answer}, truth)['valid'])

    def test_solution_sets_and_domains(self):
        self.assertFalse(v.validate_transition('x=x', '1=0'))
        self.assertTrue(v.validate_transition('x=x', '2*x=2*x'))
        self.assertTrue(v.validate_transition('2*x=4', 'x=2'))
        self.assertFalse(v.validate_transition('x/x=1', 'x=x'))
        self.assertFalse(v.validate_transition('x**2=4', 'x=2'))
        self.assertIsNone(v.validate_transition('unsupported', 'x=2'))
        self.assertEqual(v.compute_ground_truth('x=x')['solution_kind'], 'all_reals')
        self.assertEqual(v.compute_ground_truth('1=0')['solution_kind'], 'empty')

    def test_invalid_or_disconnected_steps_reject_correct_answer(self):
        truth = v.compute_ground_truth('2*x+3=7')
        for before, after in [('2*x+3=7', '2*x=10'), ('x+1=10', 'x=9')]:
            result = v.validate_solution('2*x+3=7', {'final_answer': [2],
                'steps': [{'before': before, 'after': after}]}, truth)
            self.assertFalse(result['valid'])
            self.assertTrue(result['answer_valid'])
        result = v.validate_solution('2*x+3=7', {'final_answer': [2],
            'steps': [{'before': '2*x+3=7', 'after': 'x=2'}]}, truth)
        self.assertEqual(result['steps_status'], 'verified')

    def test_text_steps_not_claimed_verified(self):
        result = v.validate_solution('x=2', {'final_answer': [2],
            'steps': [{'text': 'Some explanation'}]}, v.compute_ground_truth('x=2'))
        self.assertTrue(result['valid'])
        self.assertEqual(result['steps_status'], 'unverified')
        self.assertFalse(v.verify_by_substitution('x=2', []))

    def test_concept_symbol_substitution(self):
        truth = v.compute_ground_truth(concept_data={'given': {'side': 5.6}, 'formula': '4*side'})
        self.assertAlmostEqual(truth['answer'][0], 22.4)

    def test_integral_and_divergence(self):
        for integrand, status in [('log(x)/(1+x**2)', 'computed'), ('1/x', 'unverified'),
                                  ('1/(x-0.5)**2', 'unverified')]:
            truth = v.compute_ground_truth(integral_data={'variable': 'x', 'integrand': integrand,
                                                         'lower': '0', 'upper': 'oo'})
            self.assertEqual(truth['status'], status, truth)
            if status == 'computed':
                self.assertAlmostEqual(truth['answer'][0], 0)
                self.assertEqual(truth['convergence_status'], 'not_proven')

    def test_timeout_is_unverified(self):
        with patch.object(v.subprocess, 'run', side_effect=subprocess.TimeoutExpired('worker', 20)):
            truth = v.compute_ground_truth(integral_data={})
        self.assertEqual(truth['status'], 'unverified')
        self.assertEqual(v.validate_solution('', {'final_answer': [0]}, truth)['status'], 'unverified')

    def test_scorer_distinguishes_unknown_from_rejection(self):
        cases = [
            {'id': 'a', 'topic': 'test', 'question': '2+2', 'expected': [4]},
            {'id': 'b', 'topic': 'test', 'question': '3+3', 'expected': [6]},
            {'id': 'c', 'topic': 'test', 'question': 'unsupported prose', 'expected': [0]},
        ]
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / 'cases.json').write_text(json.dumps(cases), encoding='utf-8')
            records = [{'id': c['id'], 'question': c['question'], 'raw_response': json.dumps(
                {'final_answer': [5] if c['id'] == 'b' else c['expected']})} for c in cases]
            (folder / 'responses.jsonl').write_text('\n'.join(map(json.dumps, records)), encoding='utf-8')
            run = subprocess.run([sys.executable, str(ROOT / 'benchmarks/score_high_school.py'),
                '--cases', str(folder / 'cases.json'), '--responses', str(folder / 'responses.jsonl'),
                '--output-prefix', str(folder / 'test')], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            metrics = json.loads((folder / 'test_metrics.json').read_text())
            self.assertEqual(metrics['correct_accepted'], 1)
            self.assertEqual(metrics['incorrect_rejected'], 1)
            self.assertEqual(metrics['correct_unverified'], 1)
            self.assertEqual(metrics['raw_accuracy'], 2/3)
            self.assertEqual(metrics['accepted_accuracy'], 1)
            self.assertEqual(metrics['coverage'], 1/3)


if __name__ == '__main__':
    unittest.main()
