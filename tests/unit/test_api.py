"""Integration tests for Phase 7 FastAPI backend endpoints."""

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from faultline.api import create_app
from faultline.execution import DockerExecutionSandbox


def _make_sample_repo(root: Path) -> Path:
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "src" / "cart.py").write_text(
        "API_KEY = 'sk_secret_val'\n\n"
        "def total_after_discount(amount: float, rate: float) -> float:\n"
        "    return amount * (1.0 - rate) * (1.0 - rate)\n",
        encoding="utf-8",
    )
    (root / "tests" / "test_cart.py").write_text(
        "from cart import total_after_discount\n\n"
        "def test_discount() -> None:\n"
        "    assert total_after_discount(100.0, 0.2) == 80.0\n",
        encoding="utf-8",
    )
    return root


def test_api_repo_explorer_and_security_boundaries(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    app = create_app(db_path=tmp_path / "api.db")

    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        dash = client.get("/api/dashboard")
        assert dash.status_code == 200
        assert dash.json()["total_investigations"] == 0

        analyze = client.post(
            "/api/repo/analyze",
            json={"repo_path": str(repo), "query": "discount"},
        )
        assert analyze.status_code == 200
        assert analyze.json()["analysis"]["repo_map"]["python_files"] == 2

        file_ok = client.post(
            "/api/repo/file",
            json={"repo_path": str(repo), "file_path": "src/cart.py"},
        )
        assert file_ok.status_code == 200
        assert "sk_secret_val" not in file_ok.json()["content"]
        assert "[REDACTED]" in file_ok.json()["content"]

        file_escape = client.post(
            "/api/repo/file",
            json={"repo_path": str(repo), "file_path": "../../etc/passwd"},
        )
        assert file_escape.status_code == 403


def test_api_investigation_lifecycle_and_patch_verification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    monkeypatch.setattr(DockerExecutionSandbox, "is_available", lambda self: False)
    app = create_app(db_path=tmp_path / "api.db")

    with TestClient(app) as client:
        # Must reject when Docker is absent and host fallback is False.
        blocked = client.post(
            "/api/investigations",
            json={
                "repo_path": str(repo),
                "bug_description": "Discount applied twice",
                "allow_host_fallback": False,
            },
        )
        assert blocked.status_code == 503

        started = client.post(
            "/api/investigations",
            json={
                "repo_path": str(repo),
                "bug_description": "Discount applied twice",
                "provider": "deterministic",
                "allow_host_fallback": True,
            },
        )
        assert started.status_code == 202
        inv_id = started.json()["investigation_id"]

        detail = None
        for _ in range(150):
            resp = client.get(f"/api/investigations/{inv_id}")
            assert resp.status_code == 200
            detail = resp.json()
            if detail["status"] in {"completed", "failed"}:
                break
            time.sleep(0.1)

        assert detail is not None
        assert detail["status"] == "completed"
        assert detail["report"]["experiments_run"] == 1
        assert len(detail["traces"]) == 1

        # Verify patch endpoint against the buggy repo.
        diff = (
            "--- a/src/cart.py\n"
            "+++ b/src/cart.py\n"
            "@@ -3,2 +3,2 @@\n"
            " def total_after_discount(amount: float, rate: float) -> float:\n"
            "-    return amount * (1.0 - rate) * (1.0 - rate)\n"
            "+    return amount * (1.0 - rate)\n"
        )
        verify = client.post(
            "/api/patches/verify",
            json={
                "repo_path": str(repo),
                "unified_diff": diff,
                "allow_host_fallback": True,
            },
        )
        assert verify.status_code == 200
        assert verify.json()["verification"]["verdict"] == "verified_repair"
