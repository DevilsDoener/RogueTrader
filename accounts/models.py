from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils.crypto import salted_hmac


class User(AbstractUser):
    is_portal_admin = models.BooleanField(default=False)
    must_change_password = models.BooleanField(default=True)

    session_generation = models.PositiveBigIntegerField(default=0)

    def _get_session_auth_hash(self, secret=None):
        # Keep pre-migration sessions valid until this account is revoked.
        if self.session_generation == 0:
            return super()._get_session_auth_hash(secret)
        return salted_hmac(
            "accounts.User.session_auth_hash",
            f"{self.session_generation}:{self.password}",
            secret=secret,
            algorithm="sha256",
        ).hexdigest()

    def check_password(self, raw_password):
        # An upgrade must never overwrite a password reset that committed
        # while Django was verifying the legacy hash.
        original = self.password
        upgrade_saved = True

        def upgrade(password):
            nonlocal upgrade_saved
            encoded = make_password(password)
            upgrade_saved = bool(
                type(self).objects.filter(
                    pk=self.pk, password=original, session_generation=self.session_generation
                ).update(password=encoded)
            )
            if upgrade_saved:
                self.password = encoded

        return check_password(raw_password, original, upgrade) and upgrade_saved

    @property
    def uses_legacy_password_hash(self) -> bool:
        return self.password.startswith("pbkdf2_sha256$")

    @property
    def is_manageable(self) -> bool:
        """Whether portal admins may manage this account. Django staff and
        superusers are never manageable; ``manageable_users()`` is the same
        rule as a queryset."""
        return not (self.is_staff or self.is_superuser)


def manageable_users():
    """The accounts portal admins may manage (see ``User.is_manageable``)."""
    return User.objects.filter(is_staff=False, is_superuser=False)


class LoginThrottle(models.Model):  # noqa: DJ008 - internal counter row, never displayed
    key_hash = models.CharField(max_length=64, unique=True)
    window_started_at = models.DateTimeField(db_index=True)
    failure_count = models.PositiveSmallIntegerField(default=0)
    blocked_until = models.DateTimeField(blank=True, null=True)
