from rest_framework.pagination import PageNumberPagination


class RoomlyPagination(PageNumberPagination):
    """Set a default and a limit for list pages."""

    page_size: int = 20
    page_size_query_param: str = "page_size"
    max_page_size: int = 100
