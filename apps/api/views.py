from rest_framework.decorators import action
from rest_framework.mixins import ListModelMixin
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import IntegerField, Serializer
from rest_framework.viewsets import GenericViewSet


class ExampleSerializer(Serializer):
    """Check the example number."""

    number = IntegerField(min_value=1)


class ContractExampleViewSet(ListModelMixin, GenericViewSet):
    """Show how the API works."""

    serializer_class = ExampleSerializer

    def get_queryset(self) -> list[dict[str, int]]:
        """Return example data."""
        return [{"number": number} for number in range(1, 22)]

    @action(detail=False, methods=["post"])
    def validate(self, request: Request) -> Response:
        """Check the input data."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(serializer.validated_data)
