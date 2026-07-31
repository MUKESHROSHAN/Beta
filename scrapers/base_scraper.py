from abc import ABC, abstractmethod
from typing import List, Dict, Any

class BaseScraper(ABC):
    @abstractmethod
    def __init__(self, settings: Dict[str, Any], resume_profile: Dict[str, Any]):
        self.settings = settings
        self.resume_profile = resume_profile

    @abstractmethod
    async def scrape(self) -> List[Dict[str, Any]]:
        """Run scraping sequence and return a list of extracted job dicts."""
        pass
