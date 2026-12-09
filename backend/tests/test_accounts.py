from io import StringIO

import pytest
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.core.management import call_command
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User

pytestmark = pytest.mark.django_db
PASSWORD = "Venues-Quatre!2027"


@pytest.fixture
def browser():
    cache.clear()
    client = APIClient(enforce_csrf_checks=True)
    yield client
    cache.clear()


def post_with_csrf(browser, route, data=None):
    return browser.post(
        reverse(route),
        data or {},
        format="json",
        HTTP_X_CSRFTOKEN=browser.cookies["csrftoken"].value,
    )


def test_session_registration_profile_and_logout(browser):
    response = browser.get(reverse("auth-csrf"))
    assert response.status_code == 200
    assert response.json()["csrf_token"]
    assert "no-store" in response.headers["Cache-Control"]
    anonymous_session = browser.cookies["sessionid"].value
    assert browser.cookies["sessionid"]["httponly"]
    assert browser.cookies["sessionid"]["samesite"] == "Lax"

    response = post_with_csrf(
        browser,
        "auth-register",
        {
            "name": "Lina Example",
            "email": "LINA@EXAMPLE.INVALID",
            "password": PASSWORD,
            "role": "MANAGER",
            "is_staff": True,
        },
    )
    assert response.status_code == 201
    account = response.json()
    assert account["email"] == "lina@example.invalid"
    assert account["role"] == User.Role.CLIENT
    assert "password" not in account
    user = User.objects.get(pk=account["id"])
    assert user.check_password(PASSWORD)
    assert not user.is_staff
    assert browser.cookies["sessionid"].value != anonymous_session
    assert not Session.objects.filter(session_key=anonymous_session).exists()
    assert browser.get(reverse("auth-me")).json() == account

    response = post_with_csrf(browser, "auth-logout")
    assert response.status_code == 204
    response = browser.get(reverse("auth-me"))
    assert response.status_code == 403
    assert response.json()["code"] == "AUTH_REQUIRED"


@pytest.mark.parametrize("route", ["auth-register", "auth-login"])
def test_anonymous_mutations_require_csrf(browser, route):
    browser.get(reverse("auth-csrf"))
    response = browser.post(reverse(route), {}, format="json")
    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"
    assert not User.objects.exists()


def test_registration_rejects_weak_password_and_normalized_duplicate(browser):
    User.objects.create_user(email="lina@example.invalid", name="Lina", password=PASSWORD)
    browser.get(reverse("auth-csrf"))
    response = post_with_csrf(
        browser,
        "auth-register",
        {"name": "Lina", "email": "new@example.invalid", "password": "123"},
    )
    assert response.status_code == 400
    assert "password" in response.json()["fields"]
    response = post_with_csrf(
        browser,
        "auth-register",
        {"name": "Lina", "email": "LINA@EXAMPLE.INVALID", "password": PASSWORD},
    )
    assert response.status_code == 400
    assert "email" in response.json()["fields"]
    assert User.objects.count() == 1


def test_login_rotates_session_and_reads_role_assigned_by_command(browser):
    user = User.objects.create_user(email="lina@example.invalid", name="Lina", password=PASSWORD)
    call_command("set_user_role", "LINA@EXAMPLE.INVALID", "MANAGER", stdout=StringIO())
    browser.get(reverse("auth-csrf"))
    old_session = browser.cookies["sessionid"].value
    response = post_with_csrf(
        browser,
        "auth-login",
        {"email": "LINA@EXAMPLE.INVALID", "password": PASSWORD},
    )
    assert response.status_code == 200
    assert response.json()["id"] == user.pk
    assert response.json()["role"] == "MANAGER"
    assert browser.cookies["sessionid"].value != old_session
    assert browser.post(reverse("auth-logout")).status_code == 403


def test_login_throttles_attempts_by_connection_ip(browser):
    browser.get(reverse("auth-csrf"))
    for _ in range(12):
        response = post_with_csrf(
            browser,
            "auth-login",
            {"email": "lina@example.invalid", "password": "wrong"},
        )
        assert response.status_code == 401
        assert response.json()["code"] == "INVALID_CREDENTIALS"
    response = browser.post(
        reverse("auth-login"),
        {"email": "other@example.invalid", "password": "wrong"},
        format="json",
        HTTP_X_CSRFTOKEN=browser.cookies["csrftoken"].value,
        HTTP_X_FORWARDED_FOR="192.0.2.1",
    )
    assert response.status_code == 429
    assert response.json()["code"] == "RATE_LIMITED"
    assert int(response.headers["Retry-After"]) > 0


@pytest.mark.parametrize(
    "origin, status_code",
    [
        ("http://127.0.0.1:4173", 400),
        ("http://127.0.0.1:5173", 400),
        ("https://untrusted.example.invalid", 403),
    ],
)
def test_csrf_allows_the_local_frontend_origins_only(browser, origin, status_code):
    browser.get(reverse("auth-csrf"))
    response = browser.post(
        reverse("auth-register"),
        {},
        format="json",
        HTTP_ORIGIN=origin,
        HTTP_X_CSRFTOKEN=browser.cookies["csrftoken"].value,
    )
    assert response.status_code == status_code
