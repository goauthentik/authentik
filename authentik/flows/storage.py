from copy import deepcopy
from typing import Any, Self

from django.http import HttpRequest, QueryDict

from authentik.flows.planner import FlowPlan

SESSION_KEY_PLAN = "authentik/flows/plan"
SESSION_KEY_GET = "authentik/flows/get"
SESSION_KEY_POST = "authentik/flows/post"
SESSION_KEY_HISTORY = "authentik/flows/history"


class FlowExecution:
    """State of the flow the request's session is currently executing.

    Everything is read from and written to the request's current session directly, nothing is
    kept on the instance. This way state isn't carried over when the session is flushed or
    replaced while a flow is running, i.e. when a stage logs the user out."""

    def __init__(self, request: HttpRequest):
        self.request = request

    def _set(self, key: str, value: Any):
        """Write a value to the session, `None` removes it"""
        if value is None:
            self.request.session.pop(key, None)
        else:
            self.request.session[key] = value

    @property
    def plan(self) -> FlowPlan | None:
        """Plan that is currently being executed"""
        return self.request.session.get(SESSION_KEY_PLAN)

    @plan.setter
    def plan(self, value: FlowPlan | None):
        self._set(SESSION_KEY_PLAN, value)

    @property
    def query(self) -> QueryDict:
        """Query parameters the flow was started with"""
        return self.request.session.get(SESSION_KEY_GET) or QueryDict()

    @query.setter
    def query(self, value: QueryDict | None):
        self._set(SESSION_KEY_GET, value)

    @property
    def post(self) -> QueryDict | None:
        """POST body of the request that triggered the flow (SAML POST binding)"""
        return self.request.session.get(SESSION_KEY_POST)

    @post.setter
    def post(self, value: QueryDict | None):
        self._set(SESSION_KEY_POST, value)

    @property
    def history(self) -> list[FlowPlan]:
        """Previous states of the plan, only used by the flow inspector"""
        return self.request.session.get(SESSION_KEY_HISTORY, [])

    @history.setter
    def history(self, value: list[FlowPlan]):
        self._set(SESSION_KEY_HISTORY, value)

    @classmethod
    def start(cls, request: HttpRequest, plan: FlowPlan, query: QueryDict | None = None) -> Self:
        """Start a fresh execution, dropping the history of the previous one.
        The POST body is kept, as it was saved before the flow was started."""
        execution = cls(request)
        execution.plan = plan
        execution.history = []
        if query is not None:
            execution.query = query
        return execution

    def replace(self, plan: FlowPlan):
        """Replace the plan, keeping history and query parameters"""
        self.plan = plan

    def advance(self, record_history: bool = False):
        """Record the current plan in the history and continue to the next stage"""
        plan = self.plan
        if record_history:
            self.history = [*self.history, deepcopy(plan)]
        plan.pop()
        # Set the plan again so the session is marked as modified
        self.plan = plan

    def pop_post(self) -> QueryDict | None:
        """Get and remove the saved POST body"""
        post = self.post
        self.post = None
        return post

    def clear(self):
        """Drop the plan only, i.e. when it belongs to a different flow"""
        self.plan = None

    def cancel(self):
        """Stop the execution. History is kept as the inspector might still read it,
        the POST body is kept as later requests might still need it."""
        self.plan = None
        self.query = None
