from typing import Dict, Any, Type, List
from scrapers.base_scraper import BaseScraper
from scrapers.naukri import NaukriScraper
from scrapers.linkedin import LinkedInScraper

class ScraperFactory:
    _registry: Dict[str, Type[BaseScraper]] = {
        "naukri": NaukriScraper,
        "linkedin": LinkedInScraper
    }

    @classmethod
    def register(cls, name: str, scraper_cls: Type[BaseScraper]):
        """Register a new scraper class."""
        cls._registry[name.lower()] = scraper_cls

    @classmethod
    def get_scraper(cls, name: str, settings: Dict[str, Any], resume_profile: Dict[str, Any], **kwargs) -> BaseScraper:
        """Instantiate and return a registered scraper instance."""
        scraper_cls = cls._registry.get(name.lower())
        if not scraper_cls:
            raise ValueError(f"Scraper '{name}' is not registered.")
        return scraper_cls(settings, resume_profile, **kwargs)

    @classmethod
    def list_scrapers(cls) -> List[str]:
        """List all currently registered scraper names."""
        return list(cls._registry.keys())
