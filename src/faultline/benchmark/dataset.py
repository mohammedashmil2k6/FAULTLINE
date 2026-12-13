"""Reproducible 54-case Python defect benchmark dataset across 9 categories."""

from pathlib import Path

from faultline.benchmark.models import BenchmarkCase, DefectCategory, DefectMutation

_COMMERCE_FILES: dict[str, str] = {
    "src/commerce/__init__.py": "",
    "src/commerce/pricing.py": (
        "def apply_discount(total: float, rate: float) -> float:\n"
        "    if rate < 0.0 or rate > 1.0:\n"
        "        raise ValueError('rate must be between 0 and 1')\n"
        "    return round(total * (1.0 - rate), 2)\n\n"
        "def compute_tax(subtotal: float, tax_rate: float) -> float:\n"
        "    if subtotal <= 0.0:\n"
        "        return 0.0\n"
        "    return round(subtotal * tax_rate, 2)\n\n"
        "def bulk_tier_discount(qty: int, unit_price: float) -> float:\n"
        "    total = qty * unit_price\n"
        "    if qty >= 10:\n"
        "        return round(total * 0.9, 2)\n"
        "    return round(total, 2)\n"
    ),
    "src/commerce/cart.py": (
        "def merge_cart_items(\n"
        "    existing: dict[str, int], incoming: dict[str, int]\n"
        ") -> dict[str, int]:\n"
        "    merged = dict(existing)\n"
        "    for sku, qty in incoming.items():\n"
        "        merged[sku] = merged.get(sku, 0) + qty\n"
        "    return merged\n\n"
        "def average_order_value(totals: list[float]) -> float:\n"
        "    if not totals:\n"
        "        return 0.0\n"
        "    return round(sum(totals) / len(totals), 2)\n\n"
        "class PromoTracker:\n"
        "    def __init__(self, used: list[str] | None = None) -> None:\n"
        "        self.used = list(used) if used is not None else []\n\n"
        "    def redeem(self, code: str) -> bool:\n"
        "        if code in self.used:\n"
        "            return False\n"
        "        self.used.append(code)\n"
        "        return True\n"
    ),
    "tests/test_commerce.py": (
        "import pytest\n"
        "from commerce.pricing import apply_discount, bulk_tier_discount, compute_tax\n"
        "from commerce.cart import PromoTracker, average_order_value, merge_cart_items\n\n"
        "def test_apply_discount() -> None:\n"
        "    assert apply_discount(100.0, 0.2) == 80.0\n\n"
        "def test_apply_discount_bounds() -> None:\n"
        "    assert apply_discount(50.0, 0.0) == 50.0\n"
        "    with pytest.raises(ValueError):\n"
        "        apply_discount(50.0, -0.1)\n\n"
        "def test_compute_tax_zero_subtotal() -> None:\n"
        "    assert compute_tax(0.0, 0.1) == 0.0\n"
        "    assert compute_tax(-10.0, 0.1) == 0.0\n"
        "    assert compute_tax(100.0, 0.1) == 10.0\n\n"
        "def test_bulk_tier_boundary() -> None:\n"
        "    assert bulk_tier_discount(10, 10.0) == 90.0\n"
        "    assert bulk_tier_discount(9, 10.0) == 90.0\n\n"
        "def test_merge_cart_items() -> None:\n"
        "    assert merge_cart_items({'a': 1}, {'a': 2, 'b': 3}) == {'a': 3, 'b': 3}\n\n"
        "def test_average_order_value_empty() -> None:\n"
        "    assert average_order_value([]) == 0.0\n"
        "    assert average_order_value([10.0, 15.0]) == 12.5\n\n"
        "def test_promo_tracker_isolation() -> None:\n"
        "    t1 = PromoTracker()\n"
        "    t2 = PromoTracker()\n"
        "    assert t1.redeem('SAVE10') is True\n"
        "    assert t2.redeem('SAVE10') is True\n"
    ),
}

_AUTH_FILES: dict[str, str] = {
    "src/auth/__init__.py": "",
    "src/auth/tokens.py": (
        "import time\n\n"
        "def normalize_email(raw: str) -> str:\n"
        "    return raw.strip().lower()\n\n"
        "def parse_ttl_seconds(raw_ttl: str | int) -> int:\n"
        "    val = int(raw_ttl)\n"
        "    if val < 0:\n"
        "        raise ValueError('ttl must be non-negative')\n"
        "    return val\n\n"
        "def is_token_expired(issued_at: float, ttl: int, now: float | None = None) -> bool:\n"
        "    current = time.time() if now is None else now\n"
        "    return current >= issued_at + ttl\n\n"
        "class SessionStore:\n"
        "    def __init__(self) -> None:\n"
        "        self._sessions: dict[str, str] = {}\n\n"
        "    def login(self, session_id: str, user: str) -> None:\n"
        "        self._sessions[session_id] = user\n\n"
        "    def logout(self, session_id: str) -> None:\n"
        "        self._sessions.pop(session_id, None)\n\n"
        "    def active_user(self, session_id: str) -> str | None:\n"
        "        return self._sessions.get(session_id)\n"
    ),
    "tests/test_auth.py": (
        "import pytest\n"
        "from auth.tokens import (\n"
        "    SessionStore,\n"
        "    is_token_expired,\n"
        "    normalize_email,\n"
        "    parse_ttl_seconds,\n"
        ")\n\n"
        "def test_normalize_email() -> None:\n"
        "    assert normalize_email(' Alice@Example.COM ') == 'alice@example.com'\n\n"
        "def test_parse_ttl_from_str() -> None:\n"
        "    assert parse_ttl_seconds('300') == 300\n"
        "    with pytest.raises(ValueError):\n"
        "        parse_ttl_seconds(-1)\n\n"
        "def test_token_expiry_exact_boundary() -> None:\n"
        "    assert is_token_expired(100.0, 60, now=160.0) is True\n"
        "    assert is_token_expired(100.0, 60, now=159.0) is False\n\n"
        "def test_session_logout() -> None:\n"
        "    store = SessionStore()\n"
        "    store.login('s1', 'alice')\n"
        "    assert store.active_user('s1') == 'alice'\n"
        "    store.logout('s1')\n"
        "    assert store.active_user('s1') is None\n"
        "    store.logout('missing')\n"
    ),
}

_PIPELINE_FILES: dict[str, str] = {
    "src/pipeline/__init__.py": "",
    "src/pipeline/transform.py": (
        "def paginate(items: list[str], page: int, size: int) -> list[str]:\n"
        "    if page < 1 or size < 1:\n"
        "        raise ValueError('page and size must be >= 1')\n"
        "    start = (page - 1) * size\n"
        "    return items[start : start + size]\n\n"
        "def flatten_tags(records: list[dict[str, list[str]]]) -> list[str]:\n"
        "    seen: set[str] = set()\n"
        "    ordered: list[str] = []\n"
        "    for rec in records:\n"
        "        for tag in rec.get('tags', []):\n"
        "            clean = tag.strip().lower()\n"
        "            if clean and clean not in seen:\n"
        "                seen.add(clean)\n"
        "                ordered.append(clean)\n"
        "    return ordered\n\n"
        "def parse_csv_ints(line: str) -> list[int]:\n"
        "    return [int(part.strip()) for part in line.split(',') if part.strip()]\n\n"
        "def build_webhook_payload(event: str, user_id: int) -> dict[str, object]:\n"
        "    return {'event': event, 'user_id': str(user_id), 'version': 1}\n"
    ),
    "tests/test_pipeline.py": (
        "from pipeline.transform import (\n"
        "    build_webhook_payload,\n"
        "    flatten_tags,\n"
        "    paginate,\n"
        "    parse_csv_ints,\n"
        ")\n\n"
        "def test_paginate_first_and_second() -> None:\n"
        "    data = ['a', 'b', 'c', 'd', 'e']\n"
        "    assert paginate(data, 1, 2) == ['a', 'b']\n"
        "    assert paginate(data, 2, 2) == ['c', 'd']\n\n"
        "def test_flatten_tags_dedup_order() -> None:\n"
        "    recs = [{'tags': ['Py', 'ai']}, {'tags': ['py', 'ml']}]\n"
        "    assert flatten_tags(recs) == ['py', 'ai', 'ml']\n\n"
        "def test_parse_csv_ints_handles_trailing_comma() -> None:\n"
        "    assert parse_csv_ints('1, 2, 3, ') == [1, 2, 3]\n\n"
        "def test_webhook_payload_contract() -> None:\n"
        "    payload = build_webhook_payload('signup', 42)\n"
        "    assert payload == {'event': 'signup', 'user_id': '42', 'version': 1}\n"
    ),
}

_CONCURRENCY_FILES: dict[str, str] = {
    "src/ledger/__init__.py": "",
    "src/ledger/accounts.py": (
        "import threading\n"
        "import time\n\n"
        "class AccountLedger:\n"
        "    def __init__(self) -> None:\n"
        "        self._lock = threading.Lock()\n"
        "        self._balances: dict[str, int] = {}\n"
        "        self._emails: set[str] = set()\n\n"
        "    def deposit(self, account: str, amount: int) -> int:\n"
        "        with self._lock:\n"
        "            cur = self._balances.get(account, 0)\n"
        "            time.sleep(0.0005)\n"
        "            nxt = cur + amount\n"
        "            self._balances[account] = nxt\n"
        "            return nxt\n\n"
        "    def register_email(self, email: str) -> bool:\n"
        "        with self._lock:\n"
        "            if email in self._emails:\n"
        "                return False\n"
        "            time.sleep(0.0005)\n"
        "            self._emails.add(email)\n"
        "            return True\n\n"
        "    def balance(self, account: str) -> int:\n"
        "        return self._balances.get(account, 0)\n"
    ),
    "tests/test_ledger.py": (
        "from concurrent.futures import ThreadPoolExecutor\n"
        "from ledger.accounts import AccountLedger\n\n"
        "def test_concurrent_deposits_no_lost_updates() -> None:\n"
        "    ledger = AccountLedger()\n"
        "    with ThreadPoolExecutor(max_workers=8) as pool:\n"
        "        list(pool.map(lambda _: ledger.deposit('acc1', 1), range(24)))\n"
        "    assert ledger.balance('acc1') == 24\n\n"
        "def test_concurrent_registration_unique() -> None:\n"
        "    ledger = AccountLedger()\n"
        "    with ThreadPoolExecutor(max_workers=6) as pool:\n"
        "        outcomes = list(pool.map(lambda _: ledger.register_email('u@x.io'), range(12)))\n"
        "    assert outcomes.count(True) == 1\n"
    ),
}


def _build_case(
    idx: int,
    category: DefectCategory,
    repo_name: str,
    files: dict[str, str],
    bug_description: str,
    expected_failure: str,
    keywords: list[str],
    repair_char: str,
    file_path: str,
    clean_snippet: str,
    buggy_snippet: str,
) -> BenchmarkCase:
    return BenchmarkCase(
        case_id=f"bench-{idx:03d}",
        category=category,
        repo_name=repo_name,
        bug_description=bug_description,
        expected_failure=expected_failure,
        expected_root_cause_keywords=keywords,
        expected_repair_file=file_path,
        expected_repair_characteristics=repair_char,
        files=dict(files),
        mutation=DefectMutation(
            file_path=file_path,
            clean_snippet=clean_snippet,
            buggy_snippet=buggy_snippet,
        ),
    )


def build_benchmark_dataset() -> list[BenchmarkCase]:
    """Build the 54-case multi-category Python defect benchmark dataset."""
    specs: list[
        tuple[DefectCategory, str, dict[str, str], str, str, list[str], str, str, str, str]
    ] = [
        # 1. LOGIC_ERROR (6)
        (
            DefectCategory.LOGIC_ERROR, "commerce", _COMMERCE_FILES,
            "apply_discount applies the discount rate twice instead of once.",
            "tests/test_commerce.py::test_apply_discount",
            ["apply_discount", "pricing.py", "twice"],
            "Multiply by (1.0 - rate) once.",
            "src/commerce/pricing.py",
            "    return round(total * (1.0 - rate), 2)",
            "    return round(total * (1.0 - rate) * (1.0 - rate), 2)",
        ),
        (
            DefectCategory.LOGIC_ERROR, "commerce", _COMMERCE_FILES,
            "merge_cart_items overwrites existing item quantities instead of summing them.",
            "tests/test_commerce.py::test_merge_cart_items",
            ["merge_cart_items", "cart.py"],
            "Add merged.get(sku, 0) + qty.",
            "src/commerce/cart.py",
            "        merged[sku] = merged.get(sku, 0) + qty",
            "        merged[sku] = qty",
        ),
        (
            DefectCategory.LOGIC_ERROR, "commerce", _COMMERCE_FILES,
            "compute_tax adds 1.0 to tax_rate, inflating computed tax.",
            "tests/test_commerce.py::test_compute_tax_zero_subtotal",
            ["compute_tax", "pricing.py"],
            "Multiply subtotal by tax_rate without + 1.",
            "src/commerce/pricing.py",
            "    return round(subtotal * tax_rate, 2)",
            "    return round(subtotal * (1.0 + tax_rate), 2)",
        ),
        (
            DefectCategory.LOGIC_ERROR, "auth", _AUTH_FILES,
            "is_token_expired returns inverted boolean when checking expiry.",
            "tests/test_auth.py::test_token_expiry_exact_boundary",
            ["is_token_expired", "tokens.py"],
            "Check current >= issued_at + ttl.",
            "src/auth/tokens.py",
            "    return current >= issued_at + ttl",
            "    return current < issued_at + ttl",
        ),
        (
            DefectCategory.LOGIC_ERROR, "pipeline", _PIPELINE_FILES,
            "paginate skips items because page offset is not zero-based.",
            "tests/test_pipeline.py::test_paginate_first_and_second",
            ["paginate", "transform.py"],
            "Compute start = (page - 1) * size.",
            "src/pipeline/transform.py",
            "    start = (page - 1) * size",
            "    start = page * size",
        ),
        (
            DefectCategory.LOGIC_ERROR, "commerce", _COMMERCE_FILES,
            "average_order_value divides sum by len(totals) - 1.",
            "tests/test_commerce.py::test_average_order_value_empty",
            ["average_order_value", "cart.py"],
            "Divide by len(totals).",
            "src/commerce/cart.py",
            "    return round(sum(totals) / len(totals), 2)",
            "    return round(sum(totals) / max(1, len(totals) - 1), 2)",
        ),
        # 2. BOUNDARY_CONDITION (6)
        (
            DefectCategory.BOUNDARY_CONDITION, "commerce", _COMMERCE_FILES,
            "bulk_tier_discount fails to apply 10% discount when quantity is exactly 10.",
            "tests/test_commerce.py::test_bulk_tier_boundary",
            ["bulk_tier_discount", "pricing.py", "10"],
            "Use qty >= 10 instead of qty > 10.",
            "src/commerce/pricing.py",
            "    if qty >= 10:",
            "    if qty > 10:",
        ),
        (
            DefectCategory.BOUNDARY_CONDITION, "auth", _AUTH_FILES,
            "is_token_expired treats token as still valid at exact expiry timestamp.",
            "tests/test_auth.py::test_token_expiry_exact_boundary",
            ["is_token_expired", "tokens.py"],
            "Use >= instead of >.",
            "src/auth/tokens.py",
            "    return current >= issued_at + ttl",
            "    return current > issued_at + ttl",
        ),
        (
            DefectCategory.BOUNDARY_CONDITION, "commerce", _COMMERCE_FILES,
            "apply_discount rejects valid 0% discount rate due to strict inequality.",
            "tests/test_commerce.py::test_apply_discount_bounds",
            ["apply_discount", "pricing.py"],
            "Allow rate == 0.0 via rate < 0.0.",
            "src/commerce/pricing.py",
            "    if rate < 0.0 or rate > 1.0:",
            "    if rate <= 0.0 or rate > 1.0:",
        ),
        (
            DefectCategory.BOUNDARY_CONDITION, "auth", _AUTH_FILES,
            "parse_ttl_seconds allows negative TTL of -1 instead of raising ValueError.",
            "tests/test_auth.py::test_parse_ttl_from_str",
            ["parse_ttl_seconds", "tokens.py"],
            "Check val < 0 instead of val < -1.",
            "src/auth/tokens.py",
            "    if val < 0:",
            "    if val < -1:",
        ),
        (
            DefectCategory.BOUNDARY_CONDITION, "pipeline", _PIPELINE_FILES,
            "paginate returns one fewer item per page than requested size.",
            "tests/test_pipeline.py::test_paginate_first_and_second",
            ["paginate", "transform.py"],
            "Slice items[start : start + size].",
            "src/pipeline/transform.py",
            "    return items[start : start + size]",
            "    return items[start : start + size - 1]",
        ),
        (
            DefectCategory.BOUNDARY_CONDITION, "commerce", _COMMERCE_FILES,
            "compute_tax charges tax on negative subtotal instead of returning 0.0.",
            "tests/test_commerce.py::test_compute_tax_zero_subtotal",
            ["compute_tax", "pricing.py"],
            "Guard subtotal <= 0.0.",
            "src/commerce/pricing.py",
            "    if subtotal <= 0.0:",
            "    if subtotal == 0.0:",
        ),
        # 3. TYPE_ERROR (6)
        (
            DefectCategory.TYPE_ERROR, "auth", _AUTH_FILES,
            "parse_ttl_seconds fails with TypeError when raw_ttl is passed as a string.",
            "tests/test_auth.py::test_parse_ttl_from_str",
            ["parse_ttl_seconds", "tokens.py", "int"],
            "Convert raw_ttl with int(raw_ttl).",
            "src/auth/tokens.py",
            "    val = int(raw_ttl)",
            "    val = raw_ttl  # type: ignore[assignment]",
        ),
        (
            DefectCategory.TYPE_ERROR, "pipeline", _PIPELINE_FILES,
            "build_webhook_payload emits integer user_id instead of string.",
            "tests/test_pipeline.py::test_webhook_payload_contract",
            ["build_webhook_payload", "transform.py", "str"],
            "Convert user_id using str(user_id).",
            "src/pipeline/transform.py",
            "    return {'event': event, 'user_id': str(user_id), 'version': 1}",
            "    return {'event': event, 'user_id': user_id, 'version': 1}",
        ),
        (
            DefectCategory.TYPE_ERROR, "pipeline", _PIPELINE_FILES,
            "parse_csv_ints returns strings instead of integers.",
            "tests/test_pipeline.py::test_parse_csv_ints_handles_trailing_comma",
            ["parse_csv_ints", "transform.py", "int"],
            "Cast each part with int(...).",
            "src/pipeline/transform.py",
            "    return [int(part.strip()) for part in line.split(',') if part.strip()]",
            "    return [\n"
            "        part.strip() for part in line.split(',') if part.strip()\n"
            "    ]  # type: ignore[misc]",
        ),
        (
            DefectCategory.TYPE_ERROR, "commerce", _COMMERCE_FILES,
            "apply_discount formats output as string instead of float.",
            "tests/test_commerce.py::test_apply_discount",
            ["apply_discount", "pricing.py", "float"],
            "Return numeric float from round().",
            "src/commerce/pricing.py",
            "    return round(total * (1.0 - rate), 2)",
            "    return str(round(total * (1.0 - rate), 2))  # type: ignore[return-value]",
        ),
        (
            DefectCategory.TYPE_ERROR, "commerce", _COMMERCE_FILES,
            "average_order_value returns integer division instead of float average.",
            "tests/test_commerce.py::test_average_order_value_empty",
            ["average_order_value", "cart.py"],
            "Use float division / instead of //.",
            "src/commerce/cart.py",
            "    return round(sum(totals) / len(totals), 2)",
            "    return round(sum(totals) // len(totals), 2)",
        ),
        (
            DefectCategory.TYPE_ERROR, "auth", _AUTH_FILES,
            "is_token_expired concatenates string ttl causing TypeError.",
            "tests/test_auth.py::test_token_expiry_exact_boundary",
            ["is_token_expired", "tokens.py"],
            "Add numeric ttl without str().",
            "src/auth/tokens.py",
            "    return current >= issued_at + ttl",
            "    return current >= issued_at + str(ttl)  # type: ignore[operator]",
        ),
        # 4. RUNTIME_EXCEPTION (6)
        (
            DefectCategory.RUNTIME_EXCEPTION, "commerce", _COMMERCE_FILES,
            "average_order_value raises ZeroDivisionError on empty list.",
            "tests/test_commerce.py::test_average_order_value_empty",
            ["average_order_value", "cart.py", "ZeroDivisionError"],
            "Return 0.0 when totals is empty.",
            "src/commerce/cart.py",
            "    if not totals:\n        return 0.0",
            "    if totals is None:\n        return 0.0",
        ),
        (
            DefectCategory.RUNTIME_EXCEPTION, "auth", _AUTH_FILES,
            "SessionStore.logout raises KeyError when logging out an unknown session.",
            "tests/test_auth.py::test_session_logout",
            ["SessionStore", "logout", "tokens.py", "KeyError"],
            "Use self._sessions.pop(session_id, None).",
            "src/auth/tokens.py",
            "        self._sessions.pop(session_id, None)",
            "        del self._sessions[session_id]",
        ),
        (
            DefectCategory.RUNTIME_EXCEPTION, "pipeline", _PIPELINE_FILES,
            "parse_csv_ints raises ValueError on trailing comma in CSV string.",
            "tests/test_pipeline.py::test_parse_csv_ints_handles_trailing_comma",
            ["parse_csv_ints", "transform.py", "ValueError"],
            "Filter empty parts via if part.strip().",
            "src/pipeline/transform.py",
            "    return [int(part.strip()) for part in line.split(',') if part.strip()]",
            "    return [int(part.strip()) for part in line.split(',')]",
        ),
        (
            DefectCategory.RUNTIME_EXCEPTION, "commerce", _COMMERCE_FILES,
            "merge_cart_items raises KeyError for new SKU not in existing cart.",
            "tests/test_commerce.py::test_merge_cart_items",
            ["merge_cart_items", "cart.py", "KeyError"],
            "Use merged.get(sku, 0).",
            "src/commerce/cart.py",
            "        merged[sku] = merged.get(sku, 0) + qty",
            "        merged[sku] = merged[sku] + qty",
        ),
        (
            DefectCategory.RUNTIME_EXCEPTION, "auth", _AUTH_FILES,
            "active_user raises KeyError instead of returning None when session missing.",
            "tests/test_auth.py::test_session_logout",
            ["active_user", "tokens.py", "KeyError"],
            "Use dict.get(session_id).",
            "src/auth/tokens.py",
            "        return self._sessions.get(session_id)",
            "        return self._sessions[session_id]",
        ),
        (
            DefectCategory.RUNTIME_EXCEPTION, "pipeline", _PIPELINE_FILES,
            "flatten_tags raises KeyError when a record lacks 'tags' key.",
            "tests/test_pipeline.py::test_flatten_tags_dedup_order",
            ["flatten_tags", "transform.py"],
            "Use rec.get('tags', []).",
            "src/pipeline/transform.py",
            "        for tag in rec.get('tags', []):",
            "        for tag in rec['missing_tags']:",
        ),
        # 5. DATA_TRANSFORMATION (6)
        (
            DefectCategory.DATA_TRANSFORMATION, "auth", _AUTH_FILES,
            "normalize_email fails to lowercase uppercase email addresses.",
            "tests/test_auth.py::test_normalize_email",
            ["normalize_email", "tokens.py", "lower"],
            "Call .strip().lower().",
            "src/auth/tokens.py",
            "    return raw.strip().lower()",
            "    return raw.strip()",
        ),
        (
            DefectCategory.DATA_TRANSFORMATION, "auth", _AUTH_FILES,
            "normalize_email keeps leading and trailing whitespace.",
            "tests/test_auth.py::test_normalize_email",
            ["normalize_email", "tokens.py", "strip"],
            "Call .strip().lower().",
            "src/auth/tokens.py",
            "    return raw.strip().lower()",
            "    return raw.lower()",
        ),
        (
            DefectCategory.DATA_TRANSFORMATION, "pipeline", _PIPELINE_FILES,
            "flatten_tags does not normalize tag casing so duplicates like Py and py remain.",
            "tests/test_pipeline.py::test_flatten_tags_dedup_order",
            ["flatten_tags", "transform.py", "lower"],
            "Normalize with tag.strip().lower().",
            "src/pipeline/transform.py",
            "            clean = tag.strip().lower()",
            "            clean = tag.strip()",
        ),
        (
            DefectCategory.DATA_TRANSFORMATION, "pipeline", _PIPELINE_FILES,
            "flatten_tags loses insertion order by sorting output alphabetically.",
            "tests/test_pipeline.py::test_flatten_tags_dedup_order",
            ["flatten_tags", "transform.py"],
            "Return ordered list directly without sorting.",
            "src/pipeline/transform.py",
            "    return ordered",
            "    return sorted(ordered)",
        ),
        (
            DefectCategory.DATA_TRANSFORMATION, "commerce", _COMMERCE_FILES,
            "apply_discount truncates to integer dollars instead of preserving cents.",
            "tests/test_commerce.py::test_apply_discount",
            ["apply_discount", "pricing.py", "round"],
            "Round to 2 decimal places.",
            "src/commerce/pricing.py",
            "    return round(total * (1.0 - rate), 2)",
            "    return float(int(total * (1.0 - rate)) // 2)",
        ),
        (
            DefectCategory.DATA_TRANSFORMATION, "pipeline", _PIPELINE_FILES,
            "parse_csv_ints reverses parsed integer list.",
            "tests/test_pipeline.py::test_parse_csv_ints_handles_trailing_comma",
            ["parse_csv_ints", "transform.py"],
            "Preserve CSV order.",
            "src/pipeline/transform.py",
            "    return [int(part.strip()) for part in line.split(',') if part.strip()]",
            "    return list(reversed([int(p.strip()) for p in line.split(',') if p.strip()]))",
        ),
        # 6. STATE_MANAGEMENT (6)
        (
            DefectCategory.STATE_MANAGEMENT, "commerce", _COMMERCE_FILES,
            "PromoTracker shares mutable default list across separate instances.",
            "tests/test_commerce.py::test_promo_tracker_isolation",
            ["PromoTracker", "cart.py"],
            "Copy or initialize fresh list per instance.",
            "src/commerce/cart.py",
            "    def __init__(self, used: list[str] | None = None) -> None:\n"
            "        self.used = list(used) if used is not None else []",
            "    def __init__(self, used: list[str] = []) -> None:\n"
            "        self.used = used",
        ),
        (
            DefectCategory.STATE_MANAGEMENT, "commerce", _COMMERCE_FILES,
            "PromoTracker.redeem returns True even when promo code was already redeemed.",
            "tests/test_commerce.py::test_promo_tracker_isolation",
            ["PromoTracker", "redeem", "cart.py"],
            "Record code in self.used and return False on repeat.",
            "src/commerce/cart.py",
            "        self.used.append(code)\n        return True",
            "        return False",
        ),
        (
            DefectCategory.STATE_MANAGEMENT, "auth", _AUTH_FILES,
            "SessionStore.logout fails to delete the user session from _sessions.",
            "tests/test_auth.py::test_session_logout",
            ["SessionStore", "logout", "tokens.py"],
            "Remove session_id from self._sessions.",
            "src/auth/tokens.py",
            "        self._sessions.pop(session_id, None)",
            "        _ = self._sessions.get(session_id)",
        ),
        (
            DefectCategory.STATE_MANAGEMENT, "auth", _AUTH_FILES,
            "SessionStore.login never stores the user in _sessions.",
            "tests/test_auth.py::test_session_logout",
            ["SessionStore", "login", "tokens.py"],
            "Assign self._sessions[session_id] = user.",
            "src/auth/tokens.py",
            "        self._sessions[session_id] = user",
            "        _ = (session_id, user)",
        ),
        (
            DefectCategory.STATE_MANAGEMENT, "commerce", _COMMERCE_FILES,
            "merge_cart_items mutates the caller's existing dictionary in-place and loses keys.",
            "tests/test_commerce.py::test_merge_cart_items",
            ["merge_cart_items", "cart.py"],
            "Initialize merged = dict(existing).",
            "src/commerce/cart.py",
            "    merged = dict(existing)",
            "    merged: dict[str, int] = {}",
        ),
        (
            DefectCategory.STATE_MANAGEMENT, "pipeline", _PIPELINE_FILES,
            "flatten_tags fails to update seen set, allowing duplicates.",
            "tests/test_pipeline.py::test_flatten_tags_dedup_order",
            ["flatten_tags", "transform.py", "seen"],
            "Add clean to seen set.",
            "src/pipeline/transform.py",
            "            if clean and clean not in seen:\n                seen.add(clean)",
            "            if clean and clean not in seen:\n                pass",
        ),
        # 7. INTEGRATION_FAILURE (6)
        (
            DefectCategory.INTEGRATION_FAILURE, "pipeline", _PIPELINE_FILES,
            "build_webhook_payload renames 'user_id' key to 'uid', breaking webhook contract.",
            "tests/test_pipeline.py::test_webhook_payload_contract",
            ["build_webhook_payload", "transform.py", "user_id"],
            "Use 'user_id' key in payload.",
            "src/pipeline/transform.py",
            "    return {'event': event, 'user_id': str(user_id), 'version': 1}",
            "    return {'event': event, 'uid': str(user_id), 'version': 1}",
        ),
        (
            DefectCategory.INTEGRATION_FAILURE, "pipeline", _PIPELINE_FILES,
            "build_webhook_payload bumps schema version to 2 unexpectedly.",
            "tests/test_pipeline.py::test_webhook_payload_contract",
            ["build_webhook_payload", "transform.py", "version"],
            "Keep version=1 in payload.",
            "src/pipeline/transform.py",
            "    return {'event': event, 'user_id': str(user_id), 'version': 1}",
            "    return {'event': event, 'user_id': str(user_id), 'version': 2}",
        ),
        (
            DefectCategory.INTEGRATION_FAILURE, "pipeline", _PIPELINE_FILES,
            "build_webhook_payload drops 'event' key from payload.",
            "tests/test_pipeline.py::test_webhook_payload_contract",
            ["build_webhook_payload", "transform.py", "event"],
            "Include 'event': event.",
            "src/pipeline/transform.py",
            "    return {'event': event, 'user_id': str(user_id), 'version': 1}",
            "    return {'type': event, 'user_id': str(user_id), 'version': 1}",
        ),
        (
            DefectCategory.INTEGRATION_FAILURE, "auth", _AUTH_FILES,
            "is_token_expired compares milliseconds instead of seconds.",
            "tests/test_auth.py::test_token_expiry_exact_boundary",
            ["is_token_expired", "tokens.py"],
            "Compare in seconds: issued_at + ttl.",
            "src/auth/tokens.py",
            "    return current >= issued_at + ttl",
            "    return current >= issued_at + (ttl * 1000)",
        ),
        (
            DefectCategory.INTEGRATION_FAILURE, "pipeline", _PIPELINE_FILES,
            "parse_csv_ints splits on semicolon instead of comma delimiter.",
            "tests/test_pipeline.py::test_parse_csv_ints_handles_trailing_comma",
            ["parse_csv_ints", "transform.py"],
            "Split on ','.",
            "src/pipeline/transform.py",
            "    return [int(part.strip()) for part in line.split(',') if part.strip()]",
            "    return [int(part.strip()) for part in line.split(';') if part.strip()]",
        ),
        (
            DefectCategory.INTEGRATION_FAILURE, "commerce", _COMMERCE_FILES,
            "bulk_tier_discount gives 20% discount instead of contracted 10% tier.",
            "tests/test_commerce.py::test_bulk_tier_boundary",
            ["bulk_tier_discount", "pricing.py"],
            "Multiply by 0.9.",
            "src/commerce/pricing.py",
            "        return round(total * 0.9, 2)",
            "        return round(total * 0.8, 2)",
        ),
        # 8. REGRESSION_DEFECT (6)
        (
            DefectCategory.REGRESSION_DEFECT, "commerce", _COMMERCE_FILES,
            "Recent refactor removed negative discount validation in apply_discount.",
            "tests/test_commerce.py::test_apply_discount_bounds",
            ["apply_discount", "pricing.py", "ValueError"],
            "Restore rate bounds check.",
            "src/commerce/pricing.py",
            "    if rate < 0.0 or rate > 1.0:\n"
            "        raise ValueError('rate must be between 0 and 1')",
            "    if rate > 1.0:\n        raise ValueError('rate must be <= 1')",
        ),
        (
            DefectCategory.REGRESSION_DEFECT, "commerce", _COMMERCE_FILES,
            "Tax change broke compute_tax when subtotal is zero.",
            "tests/test_commerce.py::test_compute_tax_zero_subtotal",
            ["compute_tax", "pricing.py"],
            "Return 0.0 when subtotal <= 0.0.",
            "src/commerce/pricing.py",
            "    if subtotal <= 0.0:\n        return 0.0",
            "    if subtotal <= 0.0:\n        return 1.0",
        ),
        (
            DefectCategory.REGRESSION_DEFECT, "auth", _AUTH_FILES,
            "TTL validation change broke negative TTL error check.",
            "tests/test_auth.py::test_parse_ttl_from_str",
            ["parse_ttl_seconds", "tokens.py"],
            "Raise ValueError when val < 0.",
            "src/auth/tokens.py",
            "    if val < 0:\n        raise ValueError('ttl must be non-negative')",
            "    if val < 0:\n        return 0",
        ),
        (
            DefectCategory.REGRESSION_DEFECT, "commerce", _COMMERCE_FILES,
            "Discount refactor removed 10% tier discount branch in bulk_tier_discount.",
            "tests/test_commerce.py::test_bulk_tier_boundary",
            ["bulk_tier_discount", "pricing.py"],
            "Return round(total * 0.9, 2) for qty >= 10.",
            "src/commerce/pricing.py",
            "    if qty >= 10:\n        return round(total * 0.9, 2)",
            "    if qty >= 10:\n        return round(total, 2)",
        ),
        (
            DefectCategory.REGRESSION_DEFECT, "pipeline", _PIPELINE_FILES,
            "Tag cleanup regression removed strip() before dedup.",
            "tests/test_pipeline.py::test_flatten_tags_dedup_order",
            ["flatten_tags", "transform.py"],
            "Strip whitespace and lowercase.",
            "src/pipeline/transform.py",
            "            if clean and clean not in seen:",
            "            if clean:",
        ),
        (
            DefectCategory.REGRESSION_DEFECT, "auth", _AUTH_FILES,
            "Session lookup regression always returns None from active_user.",
            "tests/test_auth.py::test_session_logout",
            ["active_user", "tokens.py"],
            "Return self._sessions.get(session_id).",
            "src/auth/tokens.py",
            "        return self._sessions.get(session_id)",
            "        return 'broken_user'",
        ),
        # 9. CONCURRENCY_ISSUE (6)
        (
            DefectCategory.CONCURRENCY_ISSUE, "ledger", _CONCURRENCY_FILES,
            "Concurrent deposits lose updates due to missing lock around read-modify-write.",
            "tests/test_ledger.py::test_concurrent_deposits_no_lost_updates",
            ["deposit", "accounts.py", "lock"],
            "Acquire self._lock around read-modify-write.",
            "src/ledger/accounts.py",
            "    def deposit(self, account: str, amount: int) -> int:\n"
            "        with self._lock:\n"
            "            cur = self._balances.get(account, 0)\n"
            "            time.sleep(0.0005)\n"
            "            nxt = cur + amount\n"
            "            self._balances[account] = nxt\n"
            "            return nxt",
            "    def deposit(self, account: str, amount: int) -> int:\n"
            "        cur = self._balances.get(account, 0)\n"
            "        time.sleep(0.0005)\n"
            "        nxt = cur + amount\n"
            "        self._balances[account] = nxt\n"
            "        return nxt",
        ),
        (
            DefectCategory.CONCURRENCY_ISSUE, "ledger", _CONCURRENCY_FILES,
            "Simultaneous register_email calls create duplicate accounts due to race.",
            "tests/test_ledger.py::test_concurrent_registration_unique",
            ["register_email", "accounts.py", "lock"],
            "Protect check-then-add with self._lock.",
            "src/ledger/accounts.py",
            "    def register_email(self, email: str) -> bool:\n"
            "        with self._lock:\n"
            "            if email in self._emails:\n"
            "                return False\n"
            "            time.sleep(0.0005)\n"
            "            self._emails.add(email)\n"
            "            return True",
            "    def register_email(self, email: str) -> bool:\n"
            "        if email in self._emails:\n"
            "            return False\n"
            "        time.sleep(0.0005)\n"
            "        self._emails.add(email)\n"
            "        return True",
        ),
        (
            DefectCategory.CONCURRENCY_ISSUE, "ledger", _CONCURRENCY_FILES,
            "deposit reads balance outside the lock before updating inside lock.",
            "tests/test_ledger.py::test_concurrent_deposits_no_lost_updates",
            ["deposit", "accounts.py", "lock"],
            "Read cur inside with self._lock.",
            "src/ledger/accounts.py",
            "        with self._lock:\n"
            "            cur = self._balances.get(account, 0)\n"
            "            time.sleep(0.0005)\n"
            "            nxt = cur + amount",
            "        cur = self._balances.get(account, 0)\n"
            "        time.sleep(0.0005)\n"
            "        with self._lock:\n"
            "            nxt = cur + amount",
        ),
        (
            DefectCategory.CONCURRENCY_ISSUE, "ledger", _CONCURRENCY_FILES,
            "register_email checks uniqueness outside lock before adding inside lock.",
            "tests/test_ledger.py::test_concurrent_registration_unique",
            ["register_email", "accounts.py"],
            "Keep uniqueness check inside with self._lock.",
            "src/ledger/accounts.py",
            "        with self._lock:\n"
            "            if email in self._emails:\n"
            "                return False\n"
            "            time.sleep(0.0005)\n"
            "            self._emails.add(email)",
            "        if email in self._emails:\n"
            "            return False\n"
            "        time.sleep(0.0005)\n"
            "        with self._lock:\n"
            "            self._emails.add(email)",
        ),
        (
            DefectCategory.CONCURRENCY_ISSUE, "ledger", _CONCURRENCY_FILES,
            "deposit writes balance outside lock after computing nxt.",
            "tests/test_ledger.py::test_concurrent_deposits_no_lost_updates",
            ["deposit", "accounts.py"],
            "Perform full read-sleep-write inside self._lock.",
            "src/ledger/accounts.py",
            "        with self._lock:\n"
            "            cur = self._balances.get(account, 0)\n"
            "            time.sleep(0.0005)\n"
            "            nxt = cur + amount\n"
            "            self._balances[account] = nxt\n"
            "            return nxt",
            "        with self._lock:\n"
            "            cur = self._balances.get(account, 0)\n"
            "        time.sleep(0.0005)\n"
            "        nxt = cur + amount\n"
            "        self._balances[account] = nxt\n"
            "        return nxt",
        ),
        (
            DefectCategory.CONCURRENCY_ISSUE, "ledger", _CONCURRENCY_FILES,
            "register_email releases lock during sleep window, allowing duplicate inserts.",
            "tests/test_ledger.py::test_concurrent_registration_unique",
            ["register_email", "accounts.py"],
            "Hold self._lock across check, sleep, and add.",
            "src/ledger/accounts.py",
            "        with self._lock:\n"
            "            if email in self._emails:\n"
            "                return False\n"
            "            time.sleep(0.0005)\n"
            "            self._emails.add(email)\n"
            "            return True",
            "        with self._lock:\n"
            "            exists = email in self._emails\n"
            "        if exists:\n"
            "            return False\n"
            "        time.sleep(0.0005)\n"
            "        self._emails.add(email)\n"
            "        return True",
        ),
    ]
    return [_build_case(i + 1, *spec) for i, spec in enumerate(specs)]


def materialize_case(
    case: BenchmarkCase,
    target_dir: Path,
    *,
    inject_defect: bool = True,
) -> Path:
    """Write a BenchmarkCase repository to target_dir (clean oracle or defective)."""
    for rel_path, content in case.files.items():
        if inject_defect and rel_path == case.mutation.file_path:
            if case.mutation.clean_snippet not in content:
                raise ValueError(
                    f"Case {case.case_id} clean_snippet missing in {rel_path}."
                )
            content = content.replace(
                case.mutation.clean_snippet, case.mutation.buggy_snippet, 1
            )
        dest = target_dir / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")
    return target_dir
