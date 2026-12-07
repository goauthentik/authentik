"""Source flow manager stages"""

from django.db import IntegrityError, router, transaction
from django.http import HttpRequest, HttpResponse

from authentik.core.models import User, UserSourceConnection
from authentik.events.models import Event, EventAction
from authentik.flows.planner import PLAN_CONTEXT_PENDING_USER
from authentik.flows.stage import StageView

PLAN_CONTEXT_SOURCES_CONNECTION = "goauthentik.io/sources/connection"


class PostSourceStage(StageView):
    """Dynamically injected stage which saves the Connection after
    the user has been enrolled."""

    def dispatch(self, request: HttpRequest) -> HttpResponse:
        """Stage used after the user has been enrolled"""
        connection: UserSourceConnection = self.executor.plan.context[
            PLAN_CONTEXT_SOURCES_CONNECTION
        ]
        user: User = self.executor.plan.context[PLAN_CONTEXT_PENDING_USER]
        connection.user = user
        linked = connection.pk is None
        try:
            with transaction.atomic():
                connection.save()
        except IntegrityError:
            # Another request running this plan, such as a second tab or a repeated source
            # callback, linked the same identity first. A link to another identity still fails.
            # Read from the database that the save wrote to: a read replica may not have it yet.
            existing = (
                type(connection)
                .objects.using(router.db_for_write(type(connection), instance=connection))
                .filter(user=user, source=connection.source, identifier=connection.identifier)
                .first()
            )
            if not linked or existing is None:
                raise
            connection = existing
            linked = False
            self.executor.plan.context[PLAN_CONTEXT_SOURCES_CONNECTION] = connection
        if linked:
            Event.new(
                EventAction.SOURCE_LINKED,
                message="Linked Source",
                source=connection.source,
            ).from_http(self.request)
        return self.executor.stage_ok()
