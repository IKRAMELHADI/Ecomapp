class OrderError(Exception):
    def __init__(self, status, detail, **extra):
        super().__init__(detail)
        self.status = status
        self.extra = extra


class DependencyUnavailable(OrderError):
    def __init__(self):
        super().__init__(503, "Un service dépendant est temporairement indisponible.", retryable=True)


class StockRejected(Exception):
    pass


class ProductNotFound(Exception):
    pass


class ProductArchived(Exception):
    pass


class PriceMismatch(Exception):
    pass
