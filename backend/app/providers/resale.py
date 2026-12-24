"""Publishing resale listings to marketplaces. The mock returns demo listing URLs
and never contacts eBay, Vinted or Depop."""
import uuid
from dataclasses import dataclass
from typing import Protocol

from app.providers.base import ProviderRegistry

PLATFORMS = ("ebay", "vinted", "depop")
PLATFORM_NAMES = {"ebay": "eBay", "vinted": "Vinted", "depop": "Depop"}


class ResaleError(Exception):
    pass


@dataclass
class ListingDraft:
    platform: str
    title: str
    description: str
    price: float
    currency: str
    image_urls: list[str]
    category: str | None = None


@dataclass
class PublishResult:
    external_id: str
    url: str
    # "listed", "sold" or "withdrawn"
    status: str


class ResaleProvider(Protocol):
    name: str

    def publish(self, draft: ListingDraft) -> PublishResult: ...

    def get_status(self, platform: str, external_id: str) -> str: ...

    def withdraw(self, platform: str, external_id: str) -> PublishResult: ...


class MockResaleProvider:
    name = "mock"

    def __init__(self):
        self.listings: dict[str, PublishResult] = {}

    def publish(self, draft: ListingDraft) -> PublishResult:
        if draft.platform not in PLATFORMS:
            raise ResaleError(f"Unknown platform {draft.platform}")
        external_id = f"demo-{uuid.uuid4().hex[:10]}"
        result = PublishResult(external_id=external_id,
                               url=f"https://demo.{draft.platform}.example/listing/{external_id}",
                               status="listed")
        self.listings[external_id] = result
        return result

    def get_status(self, platform: str, external_id: str) -> str:
        listing = self.listings.get(external_id)
        return listing.status if listing else "withdrawn"

    def mark_sold(self, external_id: str):
        """Demo only: what a sale on the marketplace would do."""
        if external_id in self.listings:
            self.listings[external_id].status = "sold"

    def withdraw(self, platform: str, external_id: str) -> PublishResult:
        listing = self.listings.get(external_id) or PublishResult(external_id, "", "withdrawn")
        listing.status = "withdrawn"
        return listing


registry = ProviderRegistry("resale", "resale_provider")
registry.register("mock", MockResaleProvider)


def get_resale_provider() -> ResaleProvider:
    return registry.get()
