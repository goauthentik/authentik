"""Delete stage logic"""

from django.contrib import messages
from django.contrib.auth import logout
from django.http import HttpRequest, HttpResponse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from authentik.flows.planner import PLAN_CONTEXT_PENDING_USER
from authentik.stages.consent.stage import ConfirmationStageView

PLAN_CONTEXT_USER_DELETE_SKIP_CONFIRMATION = "user_delete_skip_confirmation"


class UserDeleteStageView(ConfirmationStageView):
    """Finalize unenrollment flow by deleting the user object."""

    skip_confirmation_key = PLAN_CONTEXT_USER_DELETE_SKIP_CONFIRMATION
    confirmation_text = gettext_lazy(
        "The account %(username)s will be deleted. This can't be undone."
    )

    def dispatch(self, request: HttpRequest) -> HttpResponse:
        """Check for a pending user before asking to confirm the deletion"""
        user = self.get_pending_user()
        if not user.is_authenticated:
            message = _("No Pending User.")
            messages.error(request, message)
            self.logger.debug(message)
            return self.executor.stage_invalid()
        return super().dispatch(request)

    def confirmed(self) -> HttpResponse:
        """Delete currently pending user"""
        user = self.get_pending_user()
        logout(self.request)
        user.delete()
        self.logger.debug("Deleted user", user=user)
        if PLAN_CONTEXT_PENDING_USER in self.executor.plan.context:
            del self.executor.plan.context[PLAN_CONTEXT_PENDING_USER]
        return self.executor.stage_ok()
