
import pytest

from pinchlight import allowed

A = allowed.Allowed(["# words", "#@never", "vaultapp", "*/one-time code", "browser/passwords", "site:bank.example", "site:shop.example/pay"])


def test_programs_and_titles():
    assert A.ok("notepad", "list") and not A.ok("VaultApp", "x") and not A.ok("viewer", "VaultApp - unlocked")
    assert not A.ok("notepad", "Your One-Time Code") and not A.ok("", "x") and not A.ok(None, None)
    assert A.ok("notepad", "passwords") and not A.ok("chrome", "Passwords", lambda: "a.example")


def test_browser_pages_go_by_their_address():
    page = lambda a: A.ok("chrome", "t", lambda: a)
    assert page("https://news.example/x") and page("news.example") and page("shop.example/cart")
    for a in ("bank.example", "https://my.bank.example/a", "shop.example/pay/1", None, "", "chrome://settings", "two words", "news", "x@bank.example/y"):
        assert not page(a), a
    assert page("notbank.example")


def test_the_real_list_is_read():
    a = allowed.Allowed()
    assert len(a.programs) + len(a.titles) + len(a.sites) > 100 and a.ok("notepad", "list")


def test_empty_list_allows_nothing():
    with pytest.raises(RuntimeError):
        allowed.Allowed([])
