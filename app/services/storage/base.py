from abc import ABC, abstractmethod
from pathlib import Path

class BaseStorage(ABC):
    @abstractmethod
    def upload(self, local_path: str | Path, dest_path: str) -> str:
        """Upload a local file to the storage provider and return its URI."""
        pass
