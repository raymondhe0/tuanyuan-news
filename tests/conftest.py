"""测试不许联网：行情和新闻的请求一律拦下。"""
import copy
import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("测试里不许发网络请求")

    import requests
    import yfinance

    monkeypatch.setattr(requests, "get", blocked)
    monkeypatch.setattr(requests.Session, "request", blocked)
    monkeypatch.setattr(yfinance, "download", blocked)


@pytest.fixture(scope="session")
def _loaded():
    return (json.loads((FIXTURES / "content.json").read_text(encoding="utf-8")),
            json.loads((FIXTURES / "market.json").read_text(encoding="utf-8")))


@pytest.fixture
def content(_loaded):
    return copy.deepcopy(_loaded[0])


@pytest.fixture
def market(_loaded):
    return copy.deepcopy(_loaded[1])
