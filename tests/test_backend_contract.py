import pytest

from examples.custom_storage import ExampleIndex, ExampleStore, main
from far_memory_core import InMemorySearchIndex, InMemoryUnitOfWork
from tests.backend_contract import BackendContract


class TestReference(BackendContract):
    @pytest.fixture
    def store(self):
        return InMemoryUnitOfWork()

    @pytest.fixture
    def index(self):
        return InMemorySearchIndex()


class TestIndependent(BackendContract):
    @pytest.fixture
    def store(self):
        return ExampleStore()

    @pytest.fixture
    def index(self):
        return ExampleIndex()


def test_independent_composition():
    main()
