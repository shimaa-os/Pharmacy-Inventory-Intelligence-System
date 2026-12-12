"""The request's current chain, used by the scoped managers (ADR-0016 d).

The database GUC is the authority. This context mirrors it for the ORM manager so an unscoped query
is an explicit, auditable call rather than a forgotten filter.
"""

from contextvars import ContextVar
from uuid import UUID

current_chain_id: ContextVar[UUID | None] = ContextVar("current_chain_id", default=None)
