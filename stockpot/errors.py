"""Exception types shared by all layers."""


class StockPotError(Exception):
    """Base class for StockPot errors."""


class ValidationError(StockPotError):
    """Input failed validation; message names the offending field."""


class StockAlreadyUsedError(ValidationError):
    """A delivery cannot be reversed cleanly because some of it is already used up."""


class InsufficientStockError(StockPotError):
    """Requested quantity exceeds quantity on hand."""

    def __init__(self, on_hand: float, requested: float) -> None:
        super().__init__(
            f"Only {on_hand:g} on hand, but {requested:g} was requested. "
            "Use Adjust Count if the shelf count differs."
        )
        self.on_hand = on_hand
        self.requested = requested


class NotFoundError(StockPotError):
    """A requested record does not exist."""


class DatabaseError(StockPotError):
    """The database could not be opened or saved."""
