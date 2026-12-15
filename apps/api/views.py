from rest_framework.decorators import action
from rest_framework.mixins import ListModelMixin
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import IntegerField, Serializer
from rest_framework.viewsets import GenericViewSet


class ExampleReadSerializer(Serializer):
    """Show the example number."""

    number = IntegerField(read_only=True)


class ExampleInputSerializer(Serializer):
    """Check the example number."""

    number = IntegerField(min_value=1)


class ContractExampleViewSet(ListModelMixin, GenericViewSet):
    """Show how the API works."""

    serializer_class = ExampleReadSerializer

    def get_serializer_class(self) -> type[Serializer]:
        """Use the input serializer for validate action."""
        if self.action == "validate":
            return ExampleInputSerializer
        return self.serializer_class

    def get_queryset(self) -> list[dict[str, int]]:
        """Return example data."""
        return [{"number": number} for number in range(1, 22)]

    def filter_queryset(
        self, 
        queryset: list[dict[str, int]],
    ) -> list[dict[str, int]]:
        """Check the optional number before paging the rows."""
        filters = ExampleInputSerializer(
            data = self.request.query_params, partial=True
        )
        filters.is_valid(raise_exception=True)
        number = filters.validated_data.get("number")

        if number is None:
            return queryset

        return [i for i in queryset if i["number"] == number]

    @action(detail=False, methods=["post"])
    def validate(self, request: Request) -> Response:
        """Check the input data."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(
            ExampleReadSerializer(
                serializer.validated_data,
                contexr=self.get_serializer_context(),
            ).data
        )
