"""Governed benchmark manifest validation and execution helpers."""

# Import-time registration keeps the executor core backend-neutral while allowing
# benchmark-family-specific backend capabilities to extend the governed registry.
from . import family_backends as _family_backends  # noqa: F401

from . import sap_commerce as _sap_commerce  # noqa: F401
