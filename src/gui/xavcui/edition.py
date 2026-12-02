"""Select the physical-write capability of the source or portable edition."""
import sys

_FROZEN_CARD_WRITE = False


def card_write_enabled():
    return not getattr(sys, "frozen", False) or _FROZEN_CARD_WRITE


def require_card_write():
    if not card_write_enabled():
        raise ValueError("Physical card writes are disabled in this preview")
