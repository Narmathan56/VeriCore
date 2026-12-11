import unittest
import sympy as sp
from Mathematical_Vericore import validate_substitution


class SubstitutionTests(unittest.TestCase):
    def test_reciprocal_sign(self):
        args = ('log(x)/(1+x**2)**2', '1/t')
        for claim, status in [('t**2*log(t)/(1+t**2)**2', 'invalid'),
                              ('-t**2*log(t)/(1+t**2)**2', 'verified')]:
            with self.subTest(claim=claim):
                r = validate_substitution(*args, claim, 0, sp.oo, 0, sp.oo)
                self.assertEqual(r['status'], status, r)
                self.assertTrue(r['bounds_reversed'])
                self.assertEqual(r['mapped_lower'], 'oo')
                self.assertEqual(r['mapped_upper'], '0')

    def test_extra_factor(self):
        for claim, status in [('2*(1-t)**2', 'invalid'), ('2', 'verified')]:
            with self.subTest(claim=claim):
                r = validate_substitution('1/(x+1/2)**2', 't/(2*(1-t))', claim,
                                          0, sp.oo, 0, 1)
                self.assertEqual(r['status'], status, r)
                self.assertFalse(r['bounds_reversed'])

    def test_caller_sympy_symbols(self):
        x, t = sp.symbols('x t', positive=True)
        r = validate_substitution(1/(x+sp.Rational(1, 2))**2,
                                 t/(2*(1-t)), sp.Integer(2), 0, sp.oo, 0, 1)
        self.assertTrue(r['valid'], r)

    def test_wrong_bounds(self):
        r = validate_substitution('x', 't', 't', 0, 1, 0, 2)
        self.assertEqual(r['status'], 'invalid', r)

    def test_interior_pole(self):
        r = validate_substitution('x', '1/(t-1/2)', 't', -2, 2, 0, 1)
        self.assertEqual(r['status'], 'unverified', r)

    def test_turning_point(self):
        r = validate_substitution('x', 't**2', '2*t**3', 0, 1, -1, 1)
        self.assertEqual(r['status'], 'unverified', r)

    def test_no_convergence_claim(self):
        r = validate_substitution('1/x', 't', '1/t', 0, 1, 0, 1)
        self.assertTrue(r['valid'], r)
        self.assertEqual(r['convergence_status'], 'not_proven')


if __name__ == '__main__':
    unittest.main()
