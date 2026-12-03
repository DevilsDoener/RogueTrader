import pytest
from django.urls import reverse


@pytest.mark.django_db
def test_temporary_password_forces_change(client, user_factory):
    user = user_factory(password="Temp-Only-42!", must_change_password=True)

    assert client.login(username=user.username, password="Temp-Only-42!")

    response = client.get("/dashboard/")

    assert response.status_code == 302
    assert response.url == "/account/change-required/"


@pytest.mark.django_db
def test_changing_temporary_password_restores_access(client, user_factory):
    user = user_factory(password="Temp-Only-42!", must_change_password=True)
    assert client.login(username=user.username, password="Temp-Only-42!")

    response = client.post(
        reverse("accounts:change_required"),
        {
            "old_password": "Temp-Only-42!",
            "new_password1": "Safer-Password-43!",
            "new_password2": "Safer-Password-43!",
        },
    )

    user.refresh_from_db()
    assert response.status_code == 302
    assert response.url == "/dashboard/"
    assert user.must_change_password is False
    assert client.get("/dashboard/").status_code == 200


@pytest.mark.django_db
def test_required_change_keeps_a_concurrent_role_revocation(client, user_factory, monkeypatch):
    """The change writes only its own columns. A demotion another admin
    commits while the form is being validated must survive it."""
    from django.contrib.auth import get_user_model

    from accounts.forms import RequiredPasswordChangeForm

    user = user_factory(
        password="Temp-Only-42!", must_change_password=True, is_portal_admin=True
    )
    assert client.login(username=user.username, password="Temp-Only-42!")
    original_clean = RequiredPasswordChangeForm.clean

    def clean_then_revoke(form):
        cleaned = original_clean(form)
        get_user_model().objects.filter(pk=user.pk).update(is_portal_admin=False)
        return cleaned

    monkeypatch.setattr(RequiredPasswordChangeForm, "clean", clean_then_revoke)

    response = client.post(
        reverse("accounts:change_required"),
        {
            "old_password": "Temp-Only-42!",
            "new_password1": "Safer-Password-43!",
            "new_password2": "Safer-Password-43!",
        },
    )

    user.refresh_from_db()
    assert response.status_code == 302
    assert user.must_change_password is False
    assert user.check_password("Safer-Password-43!")
    assert user.is_portal_admin is False


@pytest.mark.django_db
def test_required_change_rejects_current_temporary_password(client, user_factory):
    temporary_password = "Temp-Only-42!"
    user = user_factory(password=temporary_password, must_change_password=True)
    assert client.login(username=user.username, password=temporary_password)

    response = client.post(
        reverse("accounts:change_required"),
        {
            "old_password": temporary_password,
            "new_password1": temporary_password,
            "new_password2": temporary_password,
        },
    )

    user.refresh_from_db()
    assert response.status_code == 200
    assert "sich vom aktuellen Passwort unterscheiden" in response.content.decode()
    assert user.must_change_password is True
    assert user.check_password(temporary_password)
    assert client.get("/dashboard/").url == reverse("accounts:change_required")


@pytest.mark.django_db
def test_inactive_user_cannot_keep_using_session(client, user_factory):
    user = user_factory(password="Valid-Password-42!")
    client.force_login(user)
    user.is_active = False
    user.save(update_fields=["is_active"])

    assert client.get("/dashboard/").status_code == 302


@pytest.mark.django_db
def test_login_refuses_an_external_next_url(client, user_factory):
    user_factory(username="crew", password="Valid-Password-42!")

    response = client.post(
        reverse("accounts:login"),
        {
            "username": "crew",
            "password": "Valid-Password-42!",
            "next": "https://attacker.invalid/steal-session",
        },
    )

    assert response.status_code == 302
    assert response.url == "/dashboard/"


@pytest.mark.django_db
def test_logout_requires_a_post_request(client, user_factory):
    user = user_factory()
    client.force_login(user)

    response = client.get(reverse("accounts:logout"))

    assert response.status_code == 405
    assert client.get("/dashboard/").status_code == 200


@pytest.mark.django_db
def test_temporary_password_users_reach_only_the_change_login_logout_and_root(
    client, user_factory
):
    user = user_factory(password="Temp-Only-42!", must_change_password=True)
    client.force_login(user)
    change_url = reverse("accounts:change_required")

    assert client.get(change_url).status_code == 200
    assert client.get(reverse("accounts:login")).status_code == 200
    assert client.get(reverse("root")).url == reverse("dashboard")
    for blocked in (reverse("dashboard"), reverse("wiki:index"), reverse("sheets:character_list")):
        response = client.get(blocked)
        assert (response.status_code, response.url) == (302, change_url)
    logout = client.post(reverse("accounts:logout"))
    assert logout.url == reverse("accounts:login")
    assert client.get(reverse("dashboard")).url.startswith(reverse("accounts:login"))
