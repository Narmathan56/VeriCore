"""Real-number answer checks. Numerical agreement does not verify a proof."""
import ast
import json
import math
import re
import subprocess
import sys
from pathlib import Path
import sympy as sp

x = sp.Symbol("x", real=True)
ABS_TOL = 1e-6
INTEGRAL_TIMEOUT = 20
FUNCTIONS = {n: getattr(sp, n) for n in ("log", "sin", "cos", "tan", "sqrt", "exp", "Abs")}
FUNCTIONS["ln"] = sp.log
CONSTANTS = {"pi": sp.pi, "E": sp.E, "EulerGamma": sp.EulerGamma, "oo": sp.oo}


def normalize_math_input(text):
    if not isinstance(text, str):
        raise ValueError("Expected mathematical text")
    text = re.sub(r"[\u200b-\u200f\ufeff]", "", text)
    for a, b in [("−", "-"), ("×", "*"), ("÷", "/"), ("𝑥", "x")]:
        text = text.replace(a, b)
    text = re.sub(r"\bwhat is\b", "", text, flags=re.I).strip().rstrip("?")
    words = {"multiplied by": "*", "divided by": "/", "plus": "+", "minus": "-", "times": "*"}
    words.update(dict(zip("zero one two three four five six seven eight nine ten".split(), map(str, range(11)))))
    for word, value in words.items():
        text = re.sub(r"\b" + word + r"\b", value, text, flags=re.I)
    text = re.sub(r"log(\d+)\(([^()]*)\)", r"log(\2,\1)", text)
    text = re.sub(r"\bx(\d+)\b", r"x**\1", text).replace("^", "**")
    text = re.sub(r"(\d)\s+(?=[A-Za-z(])", r"\1*", text)
    text = re.sub(r"(\d)(?=(?:x|pi|sqrt|sin|cos|tan|log|ln|exp)\b)", r"\1*", text)
    text = re.sub(r"(\d|\))\s*(?=\()", r"\1*", text)
    text = re.sub(r"\bx\s*\(", "x*(", text)
    return re.sub(r"\)\s*(?=[A-Za-z])", ")*", text).strip()


def _expression(value, symbols=None): #build mathmatical expression from text or AST, using sympy
    """Parse only permitted mathematical AST nodes, without eval/sympify text."""
    symbols = {"x": x} if symbols is None else symbols
    text = normalize_math_input(str(value))
    if len(text) > 2000:
        raise ValueError("Expression too long")
    tree = ast.parse(text, mode="eval")
    if sum(1 for _ in ast.walk(tree)) > 300:
        raise ValueError("Expression too complex")
    def visit(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            if not math.isfinite(n.value):
                raise ValueError("Nonfinite number")
            return sp.Rational(str(n.value))
        if isinstance(n, ast.Name):
            if n.id in symbols:
                return symbols[n.id]
            if n.id in CONSTANTS:
                return CONSTANTS[n.id]
            raise ValueError("Unsupported symbol: " + n.id)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            return -visit(n.operand) if isinstance(n.op, ast.USub) else visit(n.operand)
        if isinstance(n, ast.BinOp):
            a, b = visit(n.left), visit(n.right)
            if isinstance(n.op, ast.Add): return sp.Add(a, b, evaluate=False)
            if isinstance(n.op, ast.Sub): return sp.Add(a, -b, evaluate=False)
            if isinstance(n.op, ast.Mult): return sp.Mul(a, b, evaluate=False)
            if isinstance(n.op, ast.Div): return sp.Mul(a, sp.Pow(b, -1, evaluate=False), evaluate=False)
            if isinstance(n.op, ast.Pow):
                if b.is_number and (b.is_real is not True or abs(b) > 1000):
                    raise ValueError("Unsupported exponent")
                return sp.Pow(a, b, evaluate=False)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name):
            if n.func.id in FUNCTIONS and not n.keywords:
                return FUNCTIONS[n.func.id](*[visit(a) for a in n.args])
        raise ValueError("Unsupported mathematical syntax")
    return visit(tree.body)


def _number(value):
    if isinstance(value, bool): raise ValueError("Boolean is not an answer")
    n = _expression(value, {}).evalf(30)
    if n.is_real is not True or n.is_finite is not True:
        raise ValueError("Expected a finite real number")
    result = float(n)
    if not math.isfinite(result): raise ValueError("Number out of range")
    return result


def clean_final_answer(ans):
    return str(ans).strip().replace("$", "")


def normalize_answer(ans):
    if isinstance(ans, str):
        text = re.sub(r"\bx\s*=", "", clean_final_answer(ans)).strip()
        if not text: return []
        if text.startswith("±"):
            n = _number(text[1:])
            return sorted(set([-n, n]))
        ans = re.split(r"\s*(?:,|\bor\b|\band\b)\s*", text)
    elif type(ans) in (int, float): ans = [ans]
    if not isinstance(ans, (list, tuple)):
        raise ValueError("Expected a numerical answer or list")
    return sorted(_number(v) for v in ans)


def parse_answers(text):
    return set(normalize_answer(text))


def compare_answers(user, truth):
    try:
        a, b = sorted(set(normalize_answer(user))), sorted(set(normalize_answer(truth)))
        return len(a) == len(b) and all(math.isclose(u, t, rel_tol=0, abs_tol=ABS_TOL) for u, t in zip(a, b))
    except Exception:
        return False


def _equation_set(text):
    if not isinstance(text, str) or text.count("=") != 1:
        raise ValueError("Expected one equation")
    a, b = [_expression(v) for v in text.split("=")]
    excluded = sp.Union(sp.singularities(a, x), sp.singularities(b, x))
    result = sp.solveset(a-b, x, domain=sp.Complement(sp.S.Reals, excluded))
    return None if result.has(sp.ConditionSet) else result


def validate_transition(before_eq, after_eq):
    """True/False for established equivalence; None means unverified."""
    try:
        a, b = _equation_set(before_eq), _equation_set(after_eq)
        return None if a is None or b is None else sp.SymmetricDifference(a, b).is_empty
    except Exception:
        return None


def validate_substitution(
    original_integrand, substitution, claimed_integrand,
    original_lower, original_upper, new_lower, new_upper,
):
    """Check x=g(t), increasing bound pairs, and the claimed t-integrand.

    Accepts mathematical strings or SymPy expressions. Returns a structured
    verdict, not just a difference. This checks a change of variable; it does
    not establish convergence or parse substitutions from prose.
    """
    details = {'verification_scope': 'substitution', 'convergence_status': 'not_proven'}

    def result(status, reason):
        return {'valid': status == 'verified', 'status': status, 'reason': reason, **details}

    try:
        bounds = [_expression(v, {}) for v in
                  (original_lower, original_upper, new_lower, new_upper)]
        lo, hi, start, end = bounds
        if any(b.free_symbols or b not in (sp.oo, -sp.oo) and b.is_real is not True for b in bounds):
            return result('unverified', 'Bounds must be explicit real values or infinities')
        if (lo < hi) != sp.S.true or (start < end) != sp.S.true:
            return result('invalid', 'Supply both bound pairs in increasing order')

        # Canonical symbols avoid mismatches with callers using different
        # SymPy assumptions. Positivity follows from these open intervals.
        old_var = sp.Symbol('x', positive=True) if (lo >= 0) == sp.S.true else sp.Symbol('x', real=True)
        new_var = sp.Symbol('t', positive=True) if (start >= 0) == sp.S.true else sp.Symbol('t', real=True)
        original = _expression(original_integrand, {'x': old_var})
        change = _expression(substitution, {'t': new_var})
        claimed = _expression(claimed_integrand, {'t': new_var})
        interval = sp.Interval.open(start, end)
        derivative = sp.diff(change, new_var)

        # Endpoint matching alone could approve a substitution with a pole
        # or a turning point. Require a continuous, nonzero derivative here.
        from sympy.calculus.util import continuous_domain
        for expression in (change, derivative):
            domain = continuous_domain(expression, new_var, sp.S.Reals)
            if interval.is_subset(domain) is not True:
                return result('unverified', 'Continuity on the new interval could not be established')
        stationary = sp.solveset(derivative, new_var, domain=interval)
        if stationary.is_empty is not True:
            return result('unverified', 'A nonzero derivative throughout the new interval is required')

        mapped_lower = sp.limit(change, new_var, start, dir='+')
        mapped_upper = sp.limit(change, new_var, end, dir='-')
        details.update(mapped_lower=str(mapped_lower), mapped_upper=str(mapped_upper))

        def same(a, b):
            return a == b or sp.simplify(a - b).is_zero is True

        if same(mapped_lower, lo) and same(mapped_upper, hi):
            orientation = 1
        elif same(mapped_lower, hi) and same(mapped_upper, lo):
            orientation = -1
        else:
            return result('invalid', 'Mapped endpoints do not match the original bounds')

        expected = sp.simplify(orientation * original.subs(old_var, change) * derivative)
        difference = sp.simplify(expected - claimed)
        details.update(bounds_reversed=orientation == -1,
                       expected_integrand=str(expected), difference=str(difference))
        equal = difference.equals(0)
        if equal is True:
            return result('verified', 'Integrand, endpoint mapping and orientation agree')
        if equal is False:
            return result('invalid', 'Claimed integrand differs after substitution and bound orientation')
        return result('unverified', 'Symbolic equality could not be established')
    except Exception as exc:
        return result('unverified', f'Could not verify substitution: {exc}')


def get_step_text(step):
    return (str(step.get("text", "")) + " " + str(step.get("eq", ""))).strip() if isinstance(step, dict) else str(step)


def validate_steps(steps, problem=None):
    results, previous = [], problem
    for i, step in enumerate(steps):
        if not isinstance(step, dict) or not all(k in step for k in ("before", "after")):
            results.append({"step_id": i+1, "valid": None, "reason": "No structured equation transition"})
            previous = None
            continue
        transition = validate_transition(step["before"], step["after"])
        connected = validate_transition(previous, step["before"]) if previous is not None else None
        valid = False if False in (transition, connected) else (
            True if transition is True and (connected is True or problem is None) else None)
        results.append({"step_id": step.get("id", i+1), "valid": valid})
        previous = step["after"]
    return results


def verify_by_substitution(problem, user_answers):
    try:
        answers = normalize_answer(user_answers)
        if not answers: return False
        a, b = [_expression(v) for v in problem.split("=")]
        from sympy.solvers.solveset import domain_check
        return all(domain_check(a, x, v) and domain_check(b, x, v)
                   and math.isclose(_number(str((a-b).subs(x, v))), 0, abs_tol=ABS_TOL) for v in answers)
    except Exception:
        return False


def _unverified(kind, reason):
    return {"type": kind, "status": "unverified", "reason": reason}


def _integral_worker(spec):
    """Numerical reference checked at two precisions, not a convergence proof."""
    import mpmath as mp
    name = spec["variable"]
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z]", name):
        raise ValueError("Use a single-letter variable")
    variable = sp.Symbol(name, real=True)
    expr = _expression(spec["integrand"], {name: variable})
    lower, upper = _expression(spec["lower"], {}), _expression(spec["upper"], {})
    if lower != 0 or upper not in (sp.S.One, sp.oo):
        raise ValueError("Supported bounds: 0 to 1 or 0 to infinity")
    interior = sp.Intersection(sp.singularities(expr, variable), sp.Interval.open(0, upper))
    if interior.is_empty is not True:
        raise ValueError("Interior singularities require interval analysis")
    f = sp.lambdify(variable, expr, "mpmath")
    estimates = []
    for digits in (30, 50):
        with mp.workdps(digits):
            points = [0, mp.mpf("0.25"), mp.mpf("0.5"), 1]
            if upper == sp.oo: points += [2, 4, mp.inf]
            value, error = mp.quad(f, points, error=True)
            if not mp.isfinite(value) or mp.im(value) != 0 or not mp.isfinite(error):
                raise ValueError("Integral did not yield a finite real value")
            if error > mp.mpf("1e-10"):
                raise ValueError("Numerical integration error exceeds tolerance")
            estimates.append(float(value))
    if not all(math.isfinite(v) for v in estimates) or abs(estimates[0]-estimates[1]) > 1e-10:
        raise ValueError("Integral did not stabilize across precisions")
    return {"type": "integral", "status": "computed", "answer": [estimates[-1]],
            "method": "mpmath quadrature at 30 and 50 digits", "convergence_status": "not_proven"}


def compute_ground_truth(question=None, concept_data=None, integral_data=None):
    kind = "integral" if integral_data is not None else "expression"
    try:
        if integral_data is not None:
            proc = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--integral-worker"],
                                  input=json.dumps(integral_data), capture_output=True, text=True,
                                  timeout=INTEGRAL_TIMEOUT)
            return json.loads(proc.stdout) if proc.returncode == 0 else _unverified(kind, "Integral worker failed")
        if concept_data is not None:
            kind, given = "concept", concept_data.get("given", {})
            symbols = {n: sp.Symbol(n, real=True) for n in given}
            result = _expression(concept_data["formula"], symbols).subs(
                {symbols[k]: _expression(v, {}) for k, v in given.items()})
        elif isinstance(question, str) and "=" in question:
            kind, solutions = "equation", _equation_set(question)
            if solutions is None: return _unverified(kind, "Unresolved solution set")
            if solutions in (sp.S.Reals, sp.S.EmptySet):
                return {"type": kind, "status": "computed", "answer": [],
                        "solution_kind": "all_reals" if solutions == sp.S.Reals else "empty",
                        "exact_answer": str(solutions)}
            if not isinstance(solutions, sp.FiniteSet):
                return _unverified(kind, "Nonfinite solution set requires set-valued input")
            return {"type": kind, "status": "computed", "solution_kind": "finite",
                    "answer": sorted(_number(str(s)) for s in solutions), "exact_answer": str(solutions)}
        else:
            result = _expression(question, {})
        return {"type": kind, "status": "computed", "answer": [_number(str(result))],
                "exact_answer": str(sp.simplify(result))}
    except subprocess.TimeoutExpired:
        return _unverified(kind, f"Integral computation exceeded {INTEGRAL_TIMEOUT} seconds")
    except Exception as exc:
        return _unverified(kind, str(exc))


def validate_solution(problem, data, truth, problem_type=None):
    def verdict(status, reason, **extra):
        return {"valid": status == "verified", "status": status, "reason": reason,
                "steps_status": "unverified", **extra}
    if not isinstance(data, dict) or not data:
        return verdict("invalid", "Missing or malformed response")
    if not isinstance(truth, dict) or truth.get("status") == "unverified" or "answer" not in truth:
        return verdict("unverified", truth.get("reason", "Missing reference") if isinstance(truth, dict) else "Missing reference")
    try:
        submitted = data.get("final_answer")
        if truth.get("solution_kind") in ("all_reals", "empty"):
            token = submitted.strip().lower() if isinstance(submitted, str) else None
            if token is None: return verdict("unverified", "Provide an explicit set-valued answer")
            valid = token in {"all_reals": {"reals", "all real numbers"},
                              "empty": {"emptyset", "no solutions", "no real solutions"}}[truth["solution_kind"]]
        else:
            answers, reference = normalize_answer(submitted), normalize_answer(truth["answer"])
            if not answers or not reference: return verdict("invalid", "Missing numerical answer")
            if truth.get("type") != "equation" and (len(answers) != 1 or len(reference) != 1):
                return verdict("invalid", "Expected exactly one numerical answer")
            valid = compare_answers(answers, reference)
        if not valid: return verdict("invalid", "Final answer does not match reference", answer_valid=False)
        nested = data.get("result", {})
        steps = data.get("steps", nested.get("steps", []) if isinstance(nested, dict) else [])
        if not isinstance(steps, list): return verdict("invalid", "Steps must be a list", answer_valid=True)
        if truth.get("type") == "equation" and steps:
            checked = validate_steps(steps, problem)
            if any(s["valid"] is False for s in checked):
                return verdict("invalid", "Answer matches but an equation step is invalid",
                               answer_valid=True, steps_status="invalid", step_results=checked)
            complete = all(s["valid"] is True for s in checked)
            return verdict("verified", "Answer matches; " + ("equation steps verified" if complete else "some reasoning is unverified"),
                           answer_valid=True, steps_status="verified" if complete else "unverified",
                           step_results=checked, verification_scope="answer_and_available_equation_steps")
        return verdict("verified", "Answer matches; reasoning has not been verified", answer_valid=True,
                       verification_scope="numerical_answer" if truth.get("type") == "integral" else "answer",
                       reference_method=truth.get("method", "symbolic"),
                       convergence_status=truth.get("convergence_status", "not_applicable"))
    except Exception as exc:
        return verdict("invalid", f"Cannot parse response: {exc}")


if __name__ == "__main__" and sys.argv[1:] == ["--integral-worker"]:
    try:
        output = _integral_worker(json.load(sys.stdin))
    except Exception as error:
        output = _unverified("integral", str(error))
    print(json.dumps(output, allow_nan=False))
