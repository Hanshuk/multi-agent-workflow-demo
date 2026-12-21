"""Tools the agents can call: local document search and a safe calculator.

Both tools are deliberately small and deterministic. They stand in for the
real tool-calling layer (search APIs, code execution, internal services)
that a production multi-agent system would plug in here.
"""
from __future__ import annotations

import ast
import math
import operator
import re
from dataclasses import dataclass
from pathlib import Path

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "do", "does", "for",
    "from", "how", "in", "is", "it", "me", "of", "on", "or", "the", "to",
    "what", "when", "where", "which", "who", "why", "with",
}


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOPWORDS]


@dataclass
class SearchHit:
    source: str
    title: str
    snippet: str
    score: float


class DocumentSearch:
    """Keyword search over a local folder of Markdown/text documents."""

    def __init__(self, docs_dir: str | Path):
        self.docs_dir = Path(docs_dir)
        self.documents: list[tuple[str, str, str]] = []  # (source, title, body)
        if self.docs_dir.is_dir():
            for path in sorted(self.docs_dir.glob("*.md")) + sorted(self.docs_dir.glob("*.txt")):
                body = path.read_text(encoding="utf-8")
                title = body.strip().splitlines()[0].lstrip("# ").strip() if body.strip() else path.stem
                self.documents.append((path.name, title, body))

    def search(self, query: str, limit: int = 3) -> list[SearchHit]:
        terms = _tokens(query)
        if not terms or not self.documents:
            return []
        hits: list[SearchHit] = []
        for source, title, body in self.documents:
            body_tokens = _tokens(body)
            if not body_tokens:
                continue
            matched = sum(1 for t in terms if t in body_tokens)
            if matched == 0:
                continue
            # Coverage of query terms matters most; term frequency breaks ties.
            coverage = matched / len(terms)
            frequency = sum(body_tokens.count(t) for t in terms) / len(body_tokens)
            score = round(min(1.0, coverage * 0.85 + min(frequency * 5, 0.15)), 3)
            snippet = self._snippet(body, terms)
            hits.append(SearchHit(source=source, title=title, snippet=snippet, score=score))
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:limit]

    @staticmethod
    def _snippet(body: str, terms: list[str]) -> str:
        text = "\n".join(
            line for line in body.splitlines() if not line.lstrip().startswith("#")
        )
        sentences = re.split(r"(?<=[.!?])\s+", text.replace("\n", " "))
        body_lower = text.lower()
        # Rare terms (e.g. "idempotent") are more informative than frequent
        # ones (e.g. "membership"), so weight snippet matches by rarity.
        weights = {t: 1.0 / max(1, body_lower.count(t)) for t in terms}
        best, best_count = "", -1.0
        for sentence in sentences:
            lowered = sentence.lower()
            count = sum(weights[t] for t in terms if t in lowered)
            if count > best_count and len(sentence.strip()) > 20:
                best, best_count = sentence.strip(), count
        return best[:280]


# ---------------------------------------------------------------------------
# Safe calculator: arithmetic only, evaluated from the AST (never eval()).
# ---------------------------------------------------------------------------

_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}
_FUNCTIONS = {"sqrt": math.sqrt, "abs": abs, "round": round, "min": min, "max": max}


class CalculatorError(ValueError):
    pass


def calculate(expression: str) -> float:
    """Evaluate a simple arithmetic expression safely."""
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise CalculatorError(f"could not parse expression: {expression!r}") from exc
    return float(_eval_node(tree.body))


def _eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
        left, right = _eval_node(node.left), _eval_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 12:
            raise CalculatorError("exponent too large")
        try:
            return float(_OPERATORS[type(node.op)](left, right))
        except ZeroDivisionError as exc:
            raise CalculatorError("division by zero") from exc
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPERATORS:
        return float(_OPERATORS[type(node.op)](_eval_node(node.operand)))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCTIONS:
        args = [_eval_node(arg) for arg in node.args]
        return float(_FUNCTIONS[node.func.id](*args))
    raise CalculatorError(f"unsupported expression element: {type(node).__name__}")


_MATH_PATTERN = re.compile(r"[-+*/().\d\s]{3,}")


def extract_math_expression(text: str) -> str | None:
    """Pull an arithmetic-looking fragment out of a natural-language task."""
    for match in _MATH_PATTERN.finditer(text):
        fragment = match.group(0).strip(" .")
        if any(op in fragment for op in "+-*/") and any(ch.isdigit() for ch in fragment):
            try:
                calculate(fragment)
            except CalculatorError:
                continue
            return fragment
    return None
