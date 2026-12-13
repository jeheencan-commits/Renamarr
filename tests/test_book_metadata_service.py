from renamerr.book_metadata import BookCandidate
from renamerr.services.book_metadata import BookMetadataService


class FakeProvider:
    def __init__(self, results):
        self.results = results
        self.closed = False

    def search_book(self, **kwargs):
        return self.results

    def search_by_asin(self, asin, *, region):
        return self.results[0]

    def get_book(self, asin):
        return self.results[0]

    def close(self):
        self.closed = True


def test_search_aggregates_and_deduplicates_provider_candidates():
    open_library = FakeProvider([
        BookCandidate("Open Library", "works/1", "Example", ("A Writer",),
                      isbn="9781234567890"),
    ])
    libex = FakeProvider([
        BookCandidate("Libex", "B012345678", "Example", ("A Writer",),
                      asin="B012345678", isbn="9781234567890",
                      series="A Series", number="1.5"),
    ])
    service = BookMetadataService(
        openlibrary_factory=lambda: open_library,
        libex_factory=lambda: libex,
    )
    result = service.search(title="Example")
    assert len(result.candidates) == 1
    assert result.candidates[0].provider == "Libex"
    assert result.candidates[0].series == "A Series"
    assert open_library.closed and libex.closed


def test_asin_search_checks_audnexus_and_libex():
    candidate = BookCandidate("Audnexus", "B012345678", "Example", asin="B012345678")
    audnexus = FakeProvider([candidate])
    libex = FakeProvider([candidate])
    service = BookMetadataService(
        audnexus_factory=lambda: audnexus,
        libex_factory=lambda: libex,
    )
    result = service.search(asin="B012345678")
    assert len(result.candidates) == 1
    assert audnexus.closed and libex.closed


def test_provider_failure_does_not_hide_other_provider_results():
    class BrokenProvider(FakeProvider):
        def search_book(self, **kwargs):
            raise RuntimeError("offline")

    working = FakeProvider([
        BookCandidate("Libex", "B012345678", "Example", asin="B012345678")
    ])
    service = BookMetadataService(
        openlibrary_factory=lambda: BrokenProvider([]),
        libex_factory=lambda: working,
    )
    result = service.search(title="Example")
    assert len(result.candidates) == 1
    assert result.provider_warnings
