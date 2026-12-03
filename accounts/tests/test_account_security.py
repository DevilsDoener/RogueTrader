from datetime import timedelta
from io import StringIO

import pytest
from django.contrib.auth.hashers import make_password
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from accounts import services, throttle, views
from accounts.forms import RequiredPasswordChangeForm
from accounts.models import LoginThrottle, User
from network.models import NetworkChange
from sheets.models import SheetChange
from tests.support import DEFAULT_PASSWORD

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("revoked_field", ["is_active", "is_portal_admin"])
@pytest.mark.parametrize(
    ("mutation", "kwargs"),
    [
        ("create_managed_user", {"username": "new-crew"}),
        ("set_user_active", {"active": False}),
        ("update_managed_user", {"username": "renamed", "active": True}),
        ("reset_temporary_password", {}),
        ("delete_managed_user", {}),
    ],
)
def test_mutations_reject_a_stale_actor(
    portal_admin, user_factory, revoked_field, mutation, kwargs
):
    target = user_factory()
    original_password = target.password
    User.objects.filter(pk=portal_admin.pk).update(**{revoked_field: False})
    if mutation != "create_managed_user":
        kwargs = {**kwargs, "user": target}

    with pytest.raises(PermissionDenied):
        getattr(services, mutation)(actor=portal_admin, **kwargs)

    target.refresh_from_db()
    assert target.is_active
    assert target.password == original_password
    assert not User.objects.filter(username__in=["new-crew", "renamed"]).exists()


@pytest.mark.parametrize("winner", ["admin reset", "deletion"])
def test_password_change_loses_cleanly(client, portal_admin, user_factory, monkeypatch, winner):
    user = user_factory(must_change_password=True)
    client.force_login(user)
    save = RequiredPasswordChangeForm.save
    reset_password = None

    def change_after_validation(form, commit=True):
        nonlocal reset_password
        if winner == "admin reset":
            _, reset_password = services.reset_temporary_password(actor=portal_admin, user=user)
        else:
            services.delete_managed_user(actor=portal_admin, user=user)
        return save(form, commit=commit)

    monkeypatch.setattr(RequiredPasswordChangeForm, "save", change_after_validation)
    response = client.post(
        reverse("accounts:change_required"),
        {
            "old_password": DEFAULT_PASSWORD,
            "new_password1": "Replacement-Secret-77!",
            "new_password2": "Replacement-Secret-77!",
        },
    )

    assert response.url == reverse("accounts:login")
    assert "_auth_user_id" not in client.session
    if winner == "admin reset":
        user.refresh_from_db()
        assert user.must_change_password
        assert user.check_password(reset_password)
    else:
        assert not User.objects.filter(pk=user.pk).exists()


def test_admin_reset_rejects_stale_password(portal_admin, user_factory):
    user = user_factory()
    changed = make_password("New-User-Password-42!")
    User.objects.filter(pk=user.pk).update(password=changed)

    with pytest.raises(services.AccountRuleViolation, match="zwischenzeitlich geändert"):
        services.reset_temporary_password(actor=portal_admin, user=user)

    user.refresh_from_db()
    assert user.password == changed


@pytest.mark.parametrize("method", ["deactivate", "edit", "reset", "delete"])
def test_account_actions_revoke_all_prior_sessions(portal_admin, user_factory, method):
    user = user_factory()
    clients = [Client(), Client()]
    for browser in clients:
        browser.force_login(user)
        assert browser.get(reverse("dashboard")).status_code == 200
    untouched = Client()
    untouched.force_login(portal_admin)

    if method == "deactivate":
        services.set_user_active(actor=portal_admin, user=user, active=False)
    elif method == "edit":
        services.update_managed_user(
            actor=portal_admin, user=user, username=user.username, active=False
        )
    elif method == "reset":
        services.reset_temporary_password(actor=portal_admin, user=user)
    else:
        services.delete_managed_user(actor=portal_admin, user=user)
    if method in {"deactivate", "edit"}:
        # The browsers never make a request while inactive.
        services.set_user_active(actor=portal_admin, user=user, active=True)

    for browser in clients:
        response = browser.get(reverse("dashboard"))
        assert response.url.startswith(reverse("accounts:login"))
    assert untouched.get(reverse("dashboard")).status_code == 200
    if method in {"deactivate", "edit"}:
        assert clients[0].login(username=user.username, password=DEFAULT_PASSWORD)


def test_prune_removes_only_stale_unblocked_throttle_rows(settings, ship_sheet):
    settings.LOGIN_THROTTLE_RETENTION_DAYS = 2
    now = timezone.now()
    for key, days, blocked in [
        ("old", 3, None),
        ("retained", 1, None),
        ("active-block", 3, now + timedelta(minutes=5)),
        ("expired-block", 3, now - timedelta(minutes=5)),
    ]:
        LoginThrottle.objects.create(
            key_hash=key, window_started_at=now - timedelta(days=days), blocked_until=blocked
        )

    sheet_event = SheetChange.objects.create(
        ship=ship_sheet, field_id="test", resulting_version=1
    )
    network_event = NetworkChange.objects.create(
        action=NetworkChange.Action.CREATED, subject=NetworkChange.Subject.FIGURE, label="test"
    )
    old = now - timedelta(days=30)
    SheetChange.objects.filter(pk=sheet_event.pk).update(changed_at=old)
    NetworkChange.objects.filter(pk=network_event.pk).update(changed_at=old)

    out = StringIO()
    call_command("prune_security_logs", "--dry-run", stdout=out)
    assert "Would prune 2" in out.getvalue()
    assert LoginThrottle.objects.count() == 4

    out = StringIO()
    call_command("prune_security_logs", stdout=out)
    call_command("prune_security_logs", stdout=out)
    assert out.getvalue().splitlines() == [
        "Pruned 2 expired login throttle rows.",
        "Pruned 0 expired login throttle rows.",
    ]
    assert set(LoginThrottle.objects.values_list("key_hash", flat=True)) == {
        "retained", "active-block",
    }
    sheet_event.refresh_from_db()
    network_event.refresh_from_db()
    assert sheet_event.changed_at == network_event.changed_at == old


@pytest.mark.parametrize(
    ("peer", "trusted"),
    [("172.16.0.5", []), ("192.0.2.15", ["192.0.2.15"])],
)
def test_fallback_hash_budget_expires(client, settings, monkeypatch, peer, trusted):
    settings.TRUSTED_PROXY_IPS = trusted
    settings.LOGIN_FALLBACK_ATTEMPTS_PER_MINUTE = 1
    now = timezone.now()
    names_checked = []

    def authenticate(request, *, username, password):
        names_checked.append(username)

    monkeypatch.setattr(views, "authenticate", authenticate)
    monkeypatch.setattr(views.timezone, "now", lambda: now)
    url = reverse("accounts:login")

    def attempt(username):
        return client.post(url, {"username": username, "password": "irrelevant"}, REMOTE_ADDR=peer)

    first = attempt("first")
    blocked = attempt("second")
    for result in (first, blocked):
        assert result.context["form"].non_field_errors() == [views.GENERIC_LOGIN_ERROR]
    assert names_checked == ["first"]

    now += throttle.FALLBACK_WINDOW
    attempt("third")
    assert names_checked == ["first", "third"]


def test_legacy_hash_is_marked_then_upgraded_on_login(portal_admin, user_factory, settings):
    settings.PASSWORD_HASHERS = [
        "django.contrib.auth.hashers.Argon2PasswordHasher",
        "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    ]
    user = user_factory()
    user.password = make_password(DEFAULT_PASSWORD, hasher="pbkdf2_sha256")
    user.save(update_fields=["password"])

    admin_browser = Client()
    admin_browser.force_login(portal_admin)
    listing = reverse("accounts:admin_user_list")
    assert "alter Passwort-Hash" in admin_browser.get(listing).content.decode()
    assert user.password not in admin_browser.get(listing).content.decode()

    response = Client().post(
        reverse("accounts:login"), {"username": user.username, "password": DEFAULT_PASSWORD}
    )
    assert response.url == reverse("dashboard")
    user.refresh_from_db()
    assert user.password.startswith("argon2$")
    assert "alter Passwort-Hash" not in admin_browser.get(listing).content.decode()


def test_bootstrap_wraps_password_validation_in_a_command_error():
    with pytest.raises(CommandError) as error:
        call_command("bootstrap_admin", username="initial", password="123")
    messages = error.value.__cause__.messages
    assert len(messages) >= 2
    assert str(error.value).splitlines() == messages
    assert not User.objects.filter(username="initial").exists()
