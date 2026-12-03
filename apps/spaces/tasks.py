from celery import shared_task
from django.utils import translation

from apps.abstracts.translations import get_language_codes
from apps.spaces.catalog import get_catalog


@shared_task
def refresh_catalog_cache(generation: str) -> None:
    """
    Fill the catalog cache in every language for this generation.

    A newer change creates a newer generation, so an old task does nothing.
    """
    for language in get_language_codes():
        with translation.override(language):
            if get_catalog(expected_generation=generation) is None:
                return