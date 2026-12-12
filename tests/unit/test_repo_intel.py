"""Unit tests for Phase 1 AST parser, graph, index, and analyze CLI."""

import json
from pathlib import Path

from faultline.cli import main
from faultline.models import SymbolKind
from faultline.repo_intel import analyze_repository


def _create_sample_repo(root: Path) -> Path:
    (root / "src" / "shop").mkdir(parents=True)
    (root / "tests").mkdir()

    (root / "src" / "shop" / "__init__.py").write_text("", encoding="utf-8")
    (root / "src" / "shop" / "pricing.py").write_text(
        '"""Pricing utilities."""\n\n'
        "def apply_discount(total: float, rate: float) -> float:\n"
        '    """Apply a percentage discount."""\n'
        "    return round(total * (1.0 - rate), 2)\n",
        encoding="utf-8",
    )
    (root / "src" / "shop" / "cart.py").write_text(
        "from .pricing import apply_discount\n\n"
        "class ShoppingCart:\n"
        "    def __init__(self) -> None:\n"
        "        self.items: list[float] = []\n\n"
        "    def checkout(self, discount: float) -> float:\n"
        "        subtotal = sum(self.items)\n"
        "        return apply_discount(subtotal, discount)\n",
        encoding="utf-8",
    )
    (root / "tests" / "test_cart.py").write_text(
        "from shop.cart import ShoppingCart\n\n"
        "def test_checkout_discount() -> None:\n"
        "    cart = ShoppingCart()\n"
        "    assert cart.checkout(0.1) == 0.0\n",
        encoding="utf-8",
    )
    (root / "broken.py").write_text("def bad(:\n    pass\n", encoding="utf-8")
    return root


def test_analyze_repository_extracts_symbols_graphs_and_tests(tmp_path: Path) -> None:
    repo = _create_sample_repo(tmp_path)
    report, index = analyze_repository(
        repo,
        query="ShoppingCart checkout applies discount twice",
    )

    assert report.repo_map.python_files == 5
    assert report.repo_map.test_files == 1
    assert "broken.py" in report.parse_errors
    assert any(
        t.node_id == "tests/test_cart.py::test_checkout_discount"
        for t in report.repo_map.test_targets
    )

    # Symbol search & kind verification
    matches = index.find_symbol("checkout")
    assert len(matches) == 1
    assert matches[0].kind == SymbolKind.METHOD
    assert matches[0].signature == "def checkout(self, discount: float) -> float"

    # Graph & references
    assert index.graph.module_dependencies("shop.cart") == ["shop.pricing"]
    assert index.graph.callers_of("apply_discount") == ["shop.cart.ShoppingCart.checkout"]
    refs = index.find_references("apply_discount")
    assert any(r.file_path == "src/shop/cart.py" for r in refs)

    # Related tests & relevance ranking
    related = index.find_related_tests("src/shop/cart.py")
    assert [t.name for t in related] == ["test_checkout_discount"]
    assert report.relevant_candidates[0].file_path in {"src/shop/cart.py", "src/shop/pricing.py"}


def test_cli_analyze_json_output(tmp_path: Path, capsys: object) -> None:
    repo = _create_sample_repo(tmp_path)
    exit_code = main(["analyze", str(repo), "--query", "discount", "--json"])
    assert exit_code == 0
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    payload = json.loads(captured.out)
    assert payload["repo_map"]["test_files"] == 1
    assert len(payload["relevant_candidates"]) >= 1
