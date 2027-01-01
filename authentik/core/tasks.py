"""authentik core tasks"""

from contextlib import contextmanager
from datetime import datetime, timedelta

from django.db.models import Exists, OuterRef
from django.utils.timezone import now
from django.utils.translation import gettext_lazy as _
from django_channels_postgres.models import GroupChannel, Message
from django_postgres_cache.tasks import clear_expired_cache
from dramatiq.actor import actor
from structlog.stdlib import get_logger

from authentik.core.models import (
    USER_ATTRIBUTE_EXPIRES,
    USER_ATTRIBUTE_GENERATED,
    AuthenticatedSession,
    User,
    UserSwitchingSession,
)
from authentik.lib.models import ExpiringModel
from authentik.lib.sync.models import Sync
from authentik.lib.utils.db import chunked_queryset, delete_in_batches
from authentik.tasks.middleware import CurrentTask

LOGGER = get_logger()


@actor(description=_("Remove expired objects."))
def clean_expired_models():
    self = CurrentTask.get_task()
    errors: list[Exception] = []

    @contextmanager
    def isolated(name: str):
        """A failure to clean up one kind of object must not prevent the cleanup of the
        others. The first error is raised again once everything has been attempted."""
        try:
            yield
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("Failed to expire models", model=name, exc=exc)
            self.warning(f"Failed to expire {name}: {exc}")
            errors.append(exc)

    for cls in ExpiringModel.__subclasses__():
        with isolated(cls._meta.verbose_name_plural):
            objects = cls.objects.including_expired().filter(expiring=True)
            amount = 0
            # Separate queries, because with an OR Postgres can no longer stop the index scan
            # at now() and filters every row once fewer than a batch's worth have expired.
            for expired in (objects.filter(expires__lte=now()), objects.filter(expires=None)):
                if cls.expire_action is ExpiringModel.expire_action:
                    amount += delete_in_batches(expired, order_by="expires")
                else:
                    amount += expired.count()
                    for obj in chunked_queryset(expired):
                        obj.expire_action()
            LOGGER.debug("Expired models", model=cls, amount=amount)
            self.info(f"Expired {amount} {cls._meta.verbose_name_plural}")
    with isolated(UserSwitchingSession._meta.verbose_name_plural):
        # A browser's switching session is only useful while one of its logins is left
        amount = delete_in_batches(
            UserSwitchingSession.objects.filter(
                ~Exists(AuthenticatedSession.objects.filter(user_switching_session=OuterRef("pk")))
            )
        )
        LOGGER.debug("Expired models", model=UserSwitchingSession, amount=amount)
        self.info(f"Expired {amount} {UserSwitchingSession._meta.verbose_name_plural}")
    with isolated("cache entries"):
        clear_expired_cache()
    for cls in [Message, GroupChannel]:
        with isolated(cls._meta.verbose_name_plural):
            amount = delete_in_batches(cls.objects.filter(expires__lt=now()), order_by="expires")
            LOGGER.debug("Expired models", model=cls, amount=amount)
            self.info(f"Expired {amount} {cls._meta.verbose_name_plural}")
    for cls in Sync.__subclasses__():
        with isolated(cls._meta.verbose_name_plural):
            amount = cls.cleanup()
            LOGGER.debug("Expired models", model=cls, amount=amount)
    if errors:
        raise errors[0]


@actor(description=_("Remove temporary users created by SAML Sources."))
def clean_temporary_users():
    self = CurrentTask.get_task()
    _now = datetime.now()
    deleted_users = 0
    for user in User.objects.filter(**{f"attributes__{USER_ATTRIBUTE_GENERATED}": True}):
        if not user.attributes.get(USER_ATTRIBUTE_EXPIRES):
            continue
        delta: timedelta = _now - datetime.fromtimestamp(
            user.attributes.get(USER_ATTRIBUTE_EXPIRES)
        )
        if delta.total_seconds() > 0:
            LOGGER.debug("User is expired and will be deleted.", user=user, delta=delta)
            user.delete()
            deleted_users += 1
    self.info(f"Successfully deleted {deleted_users} users.")
