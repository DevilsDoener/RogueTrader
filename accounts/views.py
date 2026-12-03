from django import forms
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import password_changed
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.cache import add_never_cache_headers
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_POST
from django.views.generic import ListView

from core.mixins import PortalAdminRequiredMixin

from . import devices, throttle
from .forms import (
    LoginForm,
    ManagedUserCreateForm,
    ManagedUserForm,
    RequiredPasswordChangeForm,
)
from .models import User, manageable_users
from .services import (
    AccountRuleViolation,
    audit_logger,
    create_managed_user,
    delete_managed_user,
    deletion_summary,
    reset_temporary_password,
    set_user_active,
    update_managed_user,
)

GENERIC_LOGIN_ERROR = "Benutzername oder Passwort ungültig."
_LOGGED_USERNAME_LENGTH = 150


def _log_login_event(event_kind: str, *, username: str, source_ip: str) -> None:
    audit_logger.info(
        "%s username=%r source_ip=%s",
        event_kind,
        username[:_LOGGED_USERNAME_LENGTH],  # a hostile 2 MB "username" must not flood the log
        source_ip,
    )


def _safe_next(request) -> str:
    """The POSTed ``next`` if it stays on this host (and scheme), else the dashboard."""
    redirect_to = request.POST.get("next")
    if url_has_allowed_host_and_scheme(
        redirect_to,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect_to
    return "dashboard"


def _log_blocked_once(
    keys, *, username: str, source_ip: str, window=throttle.THROTTLE_WINDOW
) -> None:
    """Log a blocked attempt, but only the first one per blocking counter and window.

    Otherwise one client hammering a blocked login could fill the rotating audit
    files and push the interesting records out. The memory is per worker process,
    so a restart or another worker may log once more -- that is fine.
    """
    fresh = [
        cache.add(f"login-blocked-logged:{key}", 1, int(window.total_seconds()))
        for key in keys
    ]
    if any(fresh):
        _log_login_event("login_throttle_blocked", username=username, source_ip=source_ip)


def _authenticate_throttled(request, form):
    """The signed-in user, or ``None`` after adding the generic error to ``form``.

    Order matters: the counters are read before any password is hashed, so a
    blocked attempt costs no Argon2 run; a failure is recorded before the
    refusal; a success resets only the (username, address) and device counters.
    A browser holding a device cookie for the username is judged by its own
    device counter instead of the shared per-username and per-address ones.
    """
    username = form.cleaned_data["username"]
    source = throttle.client_source(request)
    counters = throttle.login_counters(
        username,
        source.bucket,
        distinguishes=source.distinguishes,
        device_id=devices.device_id_for(request, username),
    )
    now = timezone.now()

    blocking = throttle.blocking_keys(counters, now)
    if blocking:
        _log_blocked_once(blocking, username=username, source_ip=source.address)
        form.add_error(None, GENERIC_LOGIN_ERROR)
        return None

    user = None
    if not form.credentials_too_long:
        if not source.distinguishes and not throttle.reserve_fallback_attempt(now):
            _log_blocked_once(
                [throttle.fallback_key()], username=username, source_ip=source.address,
                window=throttle.FALLBACK_WINDOW,
            )
            form.add_error(None, GENERIC_LOGIN_ERROR)
            return None
        user = authenticate(request, username=username, password=form.cleaned_data["password"])
    if user is None:
        throttle.record_failure(counters, now)
        _log_login_event("login_failure", username=username, source_ip=source.address)
        form.add_error(None, GENERIC_LOGIN_ERROR)
        return None

    throttle.reset(counters.pair)
    if counters.device is not None:
        throttle.reset(counters.device)
    login(request, user)
    _log_login_event("login_success", username=user.get_username(), source_ip=source.address)
    return user


def login_view(request):
    form = LoginForm(request.POST or None)
    # ``next`` arrives as a GET query param on the initial redirect from
    # LoginRequiredMixin (see LOGIN_URL); the template below round-trips it
    # as a hidden POST field so it survives the form submission too.
    next_url = request.POST.get("next") or request.GET.get("next", "")
    if request.method == "POST" and form.is_valid():
        user = _authenticate_throttled(request, form)
        if user is not None:
            response = redirect(_safe_next(request))
            devices.remember(response, request, user.get_username())
            return response
    return render(request, "accounts/login.html", {"form": form, "next": next_url})


@require_POST
def logout_view(request):
    if request.user.is_authenticated:
        _log_login_event(
            "logout",
            username=request.user.get_username(),
            source_ip=throttle.client_address(request),
        )
    logout(request)
    return redirect("accounts:login")


@login_required
def change_required(request):
    counter = throttle.password_change_counter(request.user)
    now = timezone.now()
    locked = request.method == "POST" and throttle.is_blocked([counter], now)
    form = RequiredPasswordChangeForm(request.user, request.POST or None, locked=locked)
    if request.method == "POST":
        original_password = request.user.password
        if form.is_valid():
            user = form.save(commit=False)
            with transaction.atomic():
                changed = User.objects.filter(
                    pk=user.pk,
                    is_active=True,
                    password=original_password,
                    session_generation=user.session_generation,
                ).update(password=user.password, must_change_password=False)
                if changed:
                    user.must_change_password = False
                    password_changed(form.cleaned_data["new_password1"], user)
            if not changed:
                logout(request)
                return redirect("accounts:login")
            update_session_auth_hash(request, user)
            throttle.reset(counter)
            _log_login_event(
                "password_changed",
                username=user.get_username(),
                source_ip=throttle.client_address(request),
            )
            return redirect("dashboard")
        if "old_password" in form.errors and not locked:
            throttle.record_failure([counter], now)
    return render(request, "accounts/force_password_change.html", {"form": form})


def _manageable_user_or_404(pk):
    return get_object_or_404(manageable_users(), pk=pk)


@sensitive_variables("password")
def _temporary_password_result(request, user, password):
    response = render(
        request,
        "accounts/temporary_password_result.html",
        {"managed_user": user, "temporary_password": password},
    )
    add_never_cache_headers(response)
    return response


class PortalAdminUserListView(PortalAdminRequiredMixin, ListView):
    context_object_name = "users"
    template_name = "accounts/user_list.html"

    def get_queryset(self):
        return manageable_users().order_by("username")


class _ManagedUserFormView(PortalAdminRequiredMixin, View):
    """A valid POST saves the change; an invalid one shows form errors."""

    template_name = "accounts/user_form.html"

    def get_form(self, data=None):
        raise NotImplementedError

    def save(self, form):
        raise NotImplementedError

    def get(self, request, **kwargs):
        return render(request, self.template_name, {"form": self.get_form()})

    def post(self, request, **kwargs):
        form = self.get_form(request.POST)
        if form.is_valid():
            try:
                return self.save(form)
            except AccountRuleViolation as violation:
                form.add_error(None, str(violation))
            except ValidationError as error:
                form.add_error("username", error)
        return render(request, self.template_name, {"form": form})


class PortalAdminUserCreateView(_ManagedUserFormView):
    def get_form(self, data=None):
        return ManagedUserCreateForm(data)

    @sensitive_variables("password")
    def save(self, form):
        user, password = create_managed_user(
            actor=self.request.user,
            username=form.cleaned_data["username"],
            portal_admin=form.cleaned_data["is_portal_admin"],
        )
        return _temporary_password_result(self.request, user, password)


class PortalAdminUserUpdateView(_ManagedUserFormView):
    def get_form(self, data=None):
        self.user = _manageable_user_or_404(self.kwargs["pk"])
        return ManagedUserForm(data, instance=self.user)

    def save(self, form):
        update_managed_user(
            actor=self.request.user,
            user=self.user,
            username=form.cleaned_data["username"],
            active=form.cleaned_data["is_active"],
            portal_admin=form.cleaned_data["is_portal_admin"],
        )

        return redirect("accounts:admin_user_list")


class PortalAdminPasswordResetView(_ManagedUserFormView):
    template_name = "accounts/user_reset_password.html"

    def get_form(self, data=None):
        self.user = _manageable_user_or_404(self.kwargs["pk"])
        return forms.Form(data)

    @sensitive_variables("password")
    def save(self, form):
        user, password = reset_temporary_password(actor=self.request.user, user=self.user)
        return _temporary_password_result(self.request, user, password)


class PortalAdminUserDeleteView(PortalAdminRequiredMixin, View):
    """``GET`` shows what goes with the account; ``POST`` deletes it for good."""

    template_name = "accounts/user_confirm_delete.html"

    def get(self, request, pk):
        user = _manageable_user_or_404(pk)
        return render(
            request,
            self.template_name,
            {"managed_user": user, **deletion_summary(user)},
        )

    def post(self, request, pk):
        user = _manageable_user_or_404(pk)
        username = user.get_username()
        try:
            delete_managed_user(actor=request.user, user=user)
        except AccountRuleViolation as violation:
            messages.error(request, str(violation))
        else:
            messages.success(request, f"Das Konto „{username}“ wurde gelöscht.")
        return redirect("accounts:admin_user_list")


class PortalAdminUserActionView(PortalAdminRequiredMixin, View):
    """Deactivate or reactivate an account; the route sets ``active``."""

    active = None

    def post(self, request, pk):
        user = _manageable_user_or_404(pk)
        try:
            set_user_active(actor=request.user, user=user, active=self.active)
        except AccountRuleViolation as violation:
            messages.error(request, str(violation))
        return redirect("accounts:admin_user_list")
