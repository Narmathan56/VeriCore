"""Generate original algebra cases or independent improper-integral checks.

Default: 20 advanced cases in advanced_integral_checks.json.
No model calls or production validator imports are used to build the keys.
"""
import argparse
import json
import math
from fractions import Fraction
from pathlib import Path


def build_high_school_cases():
    cases = []
    
    def add(topic, question, answers):
        index = sum(case['topic'] == topic for case in cases) + 1
        cases.append({
            'id': f'hs_{topic}_{index:02d}', 'topic': topic,
            'question': question, 'expected': sorted(set(float(a) for a in answers)),
        })
    
    for i in range(1, 11):
        add('order_of_operations', f'({i + 3} - {2*i}) * ({i} + 4) + {i}^2',
            [(3-i)*(i+4)+i*i])
        add('fractions', f'{i}/4 + {i+1}/2 - {i+2}/8',
            [Fraction(i, 4)+Fraction(i+1, 2)-Fraction(i+2, 8)])
        add('powers', f'(-{i})^2 - 2^{i} + ({i+2})^0', [i*i-2**i+1])
        root = i-6
        add('linear', f'{i+1}*x + {i+3} = {(i+1)*root+i+3}', [root])
        add('linear_brackets', f'{i+2}*(x - {i}) = {(i+2)*(root-i)}', [root])
        add('linear_both_sides', f'{i+3}*x + {i} = 2*x + {(i+1)*root+i}', [root])
        half = Fraction(2*i-11, 2)
        add('fractional_linear', f'(x + {i})/3 = (2*x - {i})/5 + {Fraction(-half+8*i, 15)}', [half])
        a, b = -i, i+1
        add('quadratic', f'x^2 - x - {i*(i+1)} = 0', [a, b])
        add('repeated_root', f'x^2 - {2*i}*x + {i*i} = 0', [i])
        add('cubic', f'x^3 - {i}*x^2 - {i*i}*x + {i**3} = 0', [-i, i])
    
    assert len(cases) == 100
    assert len({c['question'] for c in cases}) == 100
    return cases


def build_improper_integral_cases():
    """Five analytic families, each at four scales; all absolutely converge.

    For a > 0, put L=log(a). Substitution x=a*t and beta derivatives give:
      integral log(x)/(x*x+a*a)^2       = pi*(L-1)/(4*a^3)
      integral x*log(x)/(x*x+a*a)^2     = L/(2*a^2)
      integral x*x*log(x)/(x*x+a*a)^2   = pi*(L+1)/(4*a)
      integral log(x)/(x+a)^2          = L/a
      integral log(x)^2/(x+a)^2        = (L^2+pi^2/3)/a
    Every integral is over (0, infinity). These identities supply reference
    keys independently of the production numerical quadrature.
    """
    scales = [Fraction(1, 2), Fraction(1), Fraction(2), Fraction(4)]
    families = [
        ("reciprocal_sign", lambda a: f"log(x)/(x**2+({a})**2)**2",
         lambda a, L: math.pi*(L-1)/(4*a**3),
         lambda a: f"pi*(log({a})-1)/(4*({a})**3)",
         "The reciprocal transformation has a minus sign and changes the weight; cancellation is not automatic.",
         "Near zero: constant times log(x). At infinity: log(x)/x**4."),
        ("weighted_log", lambda a: f"x*log(x)/(x**2+({a})**2)**2",
         lambda a, L: L/(2*a**2),
         lambda a: f"log({a})/(2*({a})**2)",
         "After scaling, the odd logarithmic contribution cancels but the log(a) contribution remains.",
         "Near zero: constant times x*log(x). At infinity: log(x)/x**3."),
        ("quadratic_weight", lambda a: f"x**2*log(x)/(x**2+({a})**2)**2",
         lambda a, L: math.pi*(L+1)/(4*a),
         lambda a: f"pi*(log({a})+1)/(4*({a}))",
         "The x**2 weight changes the reciprocal relation and the sign of the unscaled logarithmic moment.",
         "Near zero: constant times x**2*log(x). At infinity: log(x)/x**2."),
        ("shifted_denominator", lambda a: f"log(x)/(x+({a}))**2",
         lambda a, L: L/a,
         lambda a: f"log({a})/({a})",
         "The result is zero only at a=1; log(a*t)=log(a)+log(t).",
         "Near zero: constant times log(x). At infinity: log(x)/x**2."),
        ("squared_log", lambda a: f"log(x)**2/(x+({a}))**2",
         lambda a, L: (L**2+math.pi**2/3)/a,
         lambda a: f"(log({a})**2+pi**2/3)/({a})",
         "Squaring the logarithm prevents odd cancellation; the integral is strictly positive.",
         "Near zero: constant times log(x)**2. At infinity: log(x)**2/x**2."),
    ]
    cases = []
    for family, integrand, answer, exact, trap, endpoints in families:
        for index, scale in enumerate(scales, 1):
            a = str(scale)
            expression = integrand(a)
            cases.append({
                "id": f"adv_check_{family}_{index:02d}",
                "topic": family,
                "question": (
                    f"Evaluate the improper integral of {expression} with respect to x "
                    "from 0 to infinity. Here log is the natural logarithm. "
                    "Justify convergence at 0 and infinity separately. "
                    "If you use a substitution, show the transformed integrand, "
                    "differential and bounds. Give a decimal answer accurate to "
                    "at least 8 decimal places."
                ),
                "expected": [answer(float(scale), math.log(float(scale)))],
                "expected_exact": exact(a),
                "integral": {"variable": "x", "integrand": expression, "lower": "0", "upper": "oo"},
                "convergence": "absolutely convergent",
                "reference_method": "Scale x=a*t, then use the analytic beta-integral moment identities documented in the generator.",
                "endpoint_behavior": endpoints,
                "target_error": trap,
                "family_scale": a,
            })
    assert len(cases) == 20
    assert len({c["id"] for c in cases}) == len(cases)
    assert len({c["question"] for c in cases}) == len(cases)
    assert all(math.isfinite(c["expected"][0]) for c in cases)
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=["improper-integrals", "high-school"],
                        default="improper-integrals", help="Which suite of cases to build. The default is improper-integrals, which generates 20 advanced integral checks. The high-school option generates 100 algebra questions.")
    parser.add_argument("--output", type=Path, help="Optional output path; relative to benchmarks")
    args = parser.parse_args()
    if args.suite == "improper-integrals":
        cases, filename = build_improper_integral_cases(), "advanced_integral_checks.json"
    else:
        cases, filename = build_high_school_cases(), "high_school_100_generated.json"
    destination = Path(__file__).parent / (args.output or filename)
    destination.write_text(json.dumps(cases, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(cases)} {args.suite} questions to {destination}")


if __name__ == "__main__":
    main()
