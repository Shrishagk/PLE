"""Safe mathematical and numerical computation tools (NumPy / SciPy / SymPy)."""

from __future__ import annotations

import ast
import math
import operator
from typing import Any

import numpy as np

from harness.types import ToolResult

_ALLOWED_OPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_ALLOWED_UNARY: dict[type[ast.unaryop], Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_ALLOWED_FUNCS: dict[str, Any] = {
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "sum": sum,
    "sqrt": math.sqrt,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "atan2": math.atan2,
    "radians": math.radians,
    "degrees": math.degrees,
    "ceil": math.ceil,
    "floor": math.floor,
    "pow": pow,
    "pi": math.pi,
    "e": math.e,
}


def _eval_node(node: ast.AST, variables: dict[str, float]) -> float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, variables)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id in variables:
            return float(variables[node.id])
        if node.id in _ALLOWED_FUNCS and isinstance(_ALLOWED_FUNCS[node.id], float):
            return _ALLOWED_FUNCS[node.id]
        raise ValueError(f"Unknown identifier: {node.id}")
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_OPS:
        left = _eval_node(node.left, variables)
        right = _eval_node(node.right, variables)
        if isinstance(node.op, ast.Pow) and abs(right) > 1000:
            raise ValueError("Exponent magnitude exceeds safety limit (1000)")
        return float(_ALLOWED_OPS[type(node.op)](left, right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARY:
        return float(_ALLOWED_UNARY[type(node.op)](_eval_node(node.operand, variables)))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        fname = node.func.id
        fn = _ALLOWED_FUNCS.get(fname)
        if fn is None or not callable(fn):
            raise ValueError(f"Disallowed function: {fname}")
        args = [_eval_node(a, variables) for a in node.args]
        return float(fn(*args))
    raise ValueError(f"Unsupported expression syntax: {type(node).__name__}")


def eval_expression(expression: str, variables: dict[str, float] | None = None) -> ToolResult:
    """Safely evaluate a mathematical expression via AST walking (no eval/exec)."""
    try:
        tree = ast.parse(expression, mode="eval")
        val = _eval_node(tree, variables or {})
        if not math.isfinite(val):
            return ToolResult(ok=False, tool="eval_expression", error=f"Non-finite result: {val}")
        return ToolResult(
            ok=True,
            tool="eval_expression",
            data={"expression": expression, "variables": variables or {}, "result": val},
        )
    except Exception as exc:
        return ToolResult(ok=False, tool="eval_expression", error=f"{type(exc).__name__}: {exc}")


def solve_linear_system(matrix_a: list[list[float]], vector_b: list[float]) -> ToolResult:
    """Solve A x = b using NumPy with condition-number warning."""
    try:
        a = np.asarray(matrix_a, dtype=float)
        b = np.asarray(vector_b, dtype=float)
        if a.ndim != 2 or a.shape[0] != a.shape[1]:
            return ToolResult(ok=False, tool="solve_linear_system", error="Matrix A must be square 2D")
        if b.ndim != 1 or b.shape[0] != a.shape[0]:
            return ToolResult(ok=False, tool="solve_linear_system", error="Vector b length must match A")
        cond = float(np.linalg.cond(a))
        x = np.linalg.solve(a, b)
        residual = float(np.linalg.norm(a @ x - b))
        warnings = []
        if cond > 1e10:
            warnings.append(f"Matrix is ill-conditioned (cond={cond:.2e})")
        return ToolResult(
            ok=True,
            tool="solve_linear_system",
            data={
                "solution": x.tolist(),
                "residual_norm": residual,
                "condition_number": cond,
            },
            warnings=warnings,
        )
    except Exception as exc:
        return ToolResult(ok=False, tool="solve_linear_system", error=f"{type(exc).__name__}: {exc}")


def interpolate_1d(
    xs: list[float],
    ys: list[float],
    x_query: float | list[float],
    *,
    method: str = "linear",
) -> ToolResult:
    """Interpolate 1D tabular engineering data (linear or cubic spline)."""
    try:
        xa = np.asarray(xs, dtype=float)
        ya = np.asarray(ys, dtype=float)
        if len(xa) != len(ya) or len(xa) < 2:
            return ToolResult(ok=False, tool="interpolate_1d", error="xs and ys must have equal length >= 2")
        order = np.argsort(xa)
        xa, ya = xa[order], ya[order]
        xq = np.atleast_1d(np.asarray(x_query, dtype=float))
        warnings = []
        if np.any(xq < xa[0]) or np.any(xq > xa[-1]):
            warnings.append("Query outside table range; values were extrapolated or clamped")
        if method == "cubic" and len(xa) >= 4:
            from scipy.interpolate import CubicSpline

            yq = CubicSpline(xa, ya)(xq)
        else:
            yq = np.interp(xq, xa, ya)
        result = float(yq[0]) if np.isscalar(x_query) else yq.tolist()
        return ToolResult(
            ok=True,
            tool="interpolate_1d",
            data={"method": method, "x_query": x_query, "y_interp": result},
            warnings=warnings,
        )
    except Exception as exc:
        return ToolResult(ok=False, tool="interpolate_1d", error=f"{type(exc).__name__}: {exc}")


def find_root(expression: str, var_name: str, a: float, b: float, *, tol: float = 1e-9) -> ToolResult:
    """Find a root of f(var_name) = 0 on [a, b] using SciPy brentq (bisection fallback)."""
    try:
        tree = ast.parse(expression, mode="eval")

        def f(val: float) -> float:
            return _eval_node(tree, {var_name: val})

        try:
            from scipy.optimize import brentq

            root = float(brentq(f, a, b, xtol=tol))
        except ImportError:
            lo, hi = float(a), float(b)
            flo, fhi = f(lo), f(hi)
            if flo * fhi > 0:
                return ToolResult(ok=False, tool="find_root", error="f(a) and f(b) must have opposite signs")
            for _ in range(100):
                mid = 0.5 * (lo + hi)
                fmid = f(mid)
                if abs(fmid) < tol or 0.5 * (hi - lo) < tol:
                    root = mid
                    break
                if flo * fmid <= 0:
                    hi, fhi = mid, fmid
                else:
                    lo, flo = mid, fmid
            else:
                root = 0.5 * (lo + hi)

        return ToolResult(
            ok=True,
            tool="find_root",
            data={"root": root, "residual": f(root), "bracket": [a, b], "variable": var_name},
        )
    except Exception as exc:
        return ToolResult(ok=False, tool="find_root", error=f"{type(exc).__name__}: {exc}")


def numeric_summary(values: list[float]) -> ToolResult:
    """Compute descriptive statistics for a numeric series."""
    try:
        arr = np.asarray(values, dtype=float)
        if arr.size == 0:
            return ToolResult(ok=False, tool="numeric_summary", error="Empty value list")
        return ToolResult(
            ok=True,
            tool="numeric_summary",
            data={
                "count": int(arr.size),
                "min": float(np.min(arr)),
                "max": float(np.max(arr)),
                "mean": float(np.mean(arr)),
                "std": float(np.std(arr, ddof=1 if arr.size > 1 else 0)),
                "sum": float(np.sum(arr)),
                "median": float(np.median(arr)),
            },
        )
    except Exception as exc:
        return ToolResult(ok=False, tool="numeric_summary", error=f"{type(exc).__name__}: {exc}")
