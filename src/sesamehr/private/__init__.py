"""Private API bounded contexts (`/private/<context>/v<n>`).

The context packages under this directory are generated from the TS SDK by
`scripts/gen_private`; do not edit them by hand. They are imported lazily, the
first time an accessor such as `sdk.agenda` is used.
"""

from ._base import PrivateApiModule

__all__ = ["PrivateApiModule"]
