import re

DEMO = {"email": "demo@spendly.com", "password": "demo123"}


def current_links(html):
    return re.findall(r'<a [^>]*aria-current="page"[^>]*>(.*?)</a>', html)


def test_guest_redirected_to_login(client):
    resp = client.get("/analytics")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")


def test_guest_navbar_hides_analytics(client):
    assert 'href="/analytics"' not in client.get("/").get_data(as_text=True)


def test_logged_in_user_sees_page_with_active_link(client):
    client.post("/login", data=DEMO)
    resp = client.get("/analytics")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "coming soon" in html.lower()
    assert current_links(html) == ["Analytics"]


def test_analytics_link_not_active_on_other_pages(client):
    client.post("/login", data=DEMO)
    html = client.get("/profile").get_data(as_text=True)
    assert 'href="/analytics"' in html
    assert current_links(html) == ["Profile"]


def test_logged_out_user_loses_access(client):
    client.post("/login", data=DEMO)
    client.get("/logout")
    assert client.get("/analytics").status_code == 302
