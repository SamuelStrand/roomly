from typing import Any

from rest_framework.request import Request as DRFRequest
from rest_framework.response import Response as DRFResponse
from rest_framework.serializers import BaseSerializer
from rest_framework.status import HTTP_200_OK, HTTP_201_CREATED

WRITE_ACTIONS = ("create", "update", "partial_update")


class ReadWriteSerializerMixin:
    """Seperate serializers for reading and writing in a ModelViewSet

    The ViewSet sets three classes:
    -list_serializer_class: GET of the list;
    -detail_serializer_class:GET of one object and the answer after a write;
    write_serializer_class:the body of POST and PATCH.

    After POST or PATCH the client gets the object in the read format,
    the same as GET/<pk>/returns."""

    list_serializer_class: type[BaseSerializer]
    detail_serializer_class: type[BaseSerializer]
    write_serializer_class: type[BaseSerializer]
    reload_after_write = True

    def get_serializer_class(self) -> type[BaseSerializer]:
        """Choose the serializer by the action"""

        if self.action == "list":
            return self.list_serializer_class
        if self.action in WRITE_ACTIONS:
            return self.write_serializer_class
        return self.detail_serializer_class

    def get_read_data(self, instance: Any) -> dict[str, Any]:
        """Load related data only when the response needs it."""
        if self.reload_after_write:
            instance = self.get_queryset().filter(pk=instance.pk).first() or instance
        return self.detail_serializer_class(
            instance,
            context=self.get_serializer_context(),
        ).data

    def create(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Validate with the write serializer,answer with the read one"""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        data = self.get_read_data(serializer.instance)
        return DRFResponse(
            data=data,
            status=HTTP_201_CREATED,
            headers=self.get_success_headers(data),
        )

    def update(self, request: DRFResponse, *args: Any, **kwargs: Any) -> DRFResponse:
        """PATCH validate with the write serializer,answer with the read one"""
        serializer = self.get_serializer(
            self.get_object(),
            data=request.data,
            partial=kwargs.pop("partial", False),
        )
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        return DRFResponse(
            data=self.get_read_data(serializer.instance),
            status=HTTP_200_OK,
        )
