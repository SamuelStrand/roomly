from rest_framework.serializers import (
    IntegerField, 
    Serializer,
)
from rest_framework.viewsets import GenericViewSet
from rest_framework.request import Request as DRFRequest
from rest_framework.response import Response as DRFResponse

class ExampleSerializer(Serializer):
    number = IntegerField(min_value=1)

class ContractExampleViewSet(GenericViewSet):
    """Demonstrate API contract."""

    serialiezr_class = ExampleSerializer

    def get_queryset(self):
        return [{"number": number} for number in range(1,22)]

    def validate(self, DRFRequest):
        serializer =self.get_serializer(data=DRFRequest.data)
        serializer.is_valid(raise_exception=True)

        return DRFResponse(serializer.validated_data)