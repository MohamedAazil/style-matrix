"""Shopping catalog with tracked affiliate links.

The mock is a fixed catalog of realistic products with placeholder images.
Categories are the classifier indexes from outfit_rules, so the gap analysis
can reason about them like wardrobe items. A real network (e.g. a product feed
API) implements AffiliateCatalog and is selected with AFFILIATE_PROVIDER.
"""
import hashlib
from dataclasses import asdict, dataclass
from typing import Protocol
from urllib.parse import quote_plus, urlencode

from app.outfit_rules import slot_for_category
from app.providers.base import ProviderRegistry


@dataclass
class Product:
    id: str
    name: str
    brand: str
    price: float
    currency: str
    # Classifier category index (see outfit_rules.SLOT_CATEGORIES)
    category: int
    color: str
    merchant: str
    image_url: str
    # Base product URL, without tracking
    product_url: str

    @property
    def slot(self) -> str | None:
        return slot_for_category(self.category)

    def to_dict(self) -> dict:
        return {**asdict(self), "slot": self.slot}


class AffiliateCatalog(Protocol):
    name: str

    def list_products(self, category: int | None = None, slot: str | None = None) -> list[Product]: ...

    def get_product(self, product_id: str) -> Product | None: ...

    def tracking_url(self, product: Product, user_ref: str, placement: str) -> str: ...


# (id, name, brand, price, category, color, merchant)
MOCK_PRODUCTS = [
    ("p-white-sneakers", "Classic white leather sneakers", "Common Thread", 89.0, 50, "white", "northline"),
    ("p-black-chelsea", "Black suede Chelsea boots", "Hale & Co", 149.0, 50, "black", "northline"),
    ("p-loafers", "Tan penny loafers", "Marlow", 120.0, 50, "tan", "brightcart"),
    ("p-running", "Lightweight running shoes", "Stride Lab", 110.0, 50, "grey", "brightcart"),
    ("p-ballet-flats", "Black ballet flats", "Odette", 75.0, 50, "black", "northline"),
    ("p-white-tee", "Organic cotton crew tee", "Basics Studio", 24.0, 17, "white", "brightcart"),
    ("p-black-tee", "Heavyweight black tee", "Basics Studio", 28.0, 17, "black", "brightcart"),
    ("p-oxford", "Light blue oxford button-down", "Marlow", 65.0, 4, "light blue", "northline"),
    ("p-crew-sweater", "Merino crew-neck sweater", "Fjell Knits", 95.0, 15, "navy", "northline"),
    ("p-turtleneck", "Ribbed cream turtleneck", "Fjell Knits", 70.0, 19, "cream", "brightcart"),
    ("p-hoodie", "Grey marl zip hoodie", "Stride Lab", 60.0, 9, "grey", "brightcart"),
    ("p-silk-blouse", "Ivory silk blouse", "Odette", 110.0, 2, "ivory", "northline"),
    ("p-henley", "Olive waffle henley", "Hale & Co", 45.0, 8, "olive", "brightcart"),
    ("p-flannel", "Red check flannel shirt", "Timber Row", 55.0, 6, "red", "northline"),
    ("p-tank", "Black ribbed tank", "Basics Studio", 18.0, 16, "black", "brightcart"),
    ("p-dark-jeans", "Dark indigo straight jeans", "Denim Theory", 98.0, 25, "indigo", "northline"),
    ("p-light-jeans", "Light wash relaxed jeans", "Denim Theory", 88.0, 25, "light blue", "brightcart"),
    ("p-chinos", "Stone slim chinos", "Marlow", 70.0, 21, "stone", "northline"),
    ("p-black-trousers", "Black tailored trousers", "Hale & Co", 90.0, 21, "black", "northline"),
    ("p-joggers", "Charcoal knit joggers", "Stride Lab", 55.0, 28, "charcoal", "brightcart"),
    ("p-shorts", "Navy linen shorts", "Coastline", 45.0, 31, "navy", "brightcart"),
    ("p-midi-skirt", "Black satin midi skirt", "Odette", 85.0, 32, "black", "northline"),
    ("p-leggings", "High-rise black leggings", "Stride Lab", 50.0, 29, "black", "brightcart"),
    ("p-trench", "Beige trench coat", "Hale & Co", 220.0, 38, "beige", "northline"),
    ("p-denim-jacket", "Mid-wash denim jacket", "Denim Theory", 95.0, 10, "blue", "brightcart"),
    ("p-navy-blazer", "Navy unstructured blazer", "Marlow", 180.0, 1, "navy", "northline"),
    ("p-bomber", "Olive nylon bomber", "Timber Row", 120.0, 3, "olive", "brightcart"),
    ("p-cardigan", "Oatmeal chunky cardigan", "Fjell Knits", 105.0, 5, "oatmeal", "northline"),
    ("p-puffer", "Black hooded parka", "Fjell Knits", 240.0, 12, "black", "northline"),
    ("p-rain-anorak", "Yellow packable rain anorak", "Coastline", 85.0, 0, "yellow", "brightcart"),
    ("p-black-dress", "Little black slip dress", "Odette", 130.0, 40, "black", "northline"),
    ("p-wrap-dress", "Green floral wrap dress", "Coastline", 95.0, 40, "green", "brightcart"),
    ("p-shirtdress", "Striped cotton shirtdress", "Marlow", 89.0, 48, "blue stripe", "northline"),
    ("p-jumpsuit", "Navy utility jumpsuit", "Timber Row", 115.0, 41, "navy", "brightcart"),
    ("p-sundress", "White linen sundress", "Coastline", 79.0, 49, "white", "brightcart"),
    ("p-leather-belt", "Brown leather belt", "Hale & Co", 45.0, 51, "brown", "northline"),
    ("p-tote", "Black leather tote bag", "Odette", 160.0, 51, "black", "northline"),
    ("p-watch", "Minimal steel watch", "Common Thread", 150.0, 51, "silver", "brightcart"),
    ("p-scarf", "Camel wool scarf", "Fjell Knits", 55.0, 51, "camel", "northline"),
    ("p-cap", "Navy cotton baseball cap", "Stride Lab", 25.0, 51, "navy", "brightcart"),
]

MERCHANT_URLS = {"northline": "https://shop.northline.example", "brightcart": "https://www.brightcart.example"}


def _product(row) -> Product:
    product_id, name, brand, price, category, color, merchant = row
    return Product(
        id=product_id, name=name, brand=brand, price=price, currency="USD", category=category, color=color,
        merchant=merchant,
        image_url=f"https://placehold.co/600x600/png?text={quote_plus(name)}",
        product_url=f"{MERCHANT_URLS[merchant]}/p/{product_id}",
    )


class MockAffiliateCatalog:
    name = "mock"

    def __init__(self):
        self.products = [_product(row) for row in MOCK_PRODUCTS]
        self._by_id = {product.id: product for product in self.products}

    def list_products(self, category: int | None = None, slot: str | None = None) -> list[Product]:
        return [
            product for product in self.products
            if (category is None or product.category == category) and (slot is None or product.slot == slot)
        ]

    def get_product(self, product_id: str) -> Product | None:
        return self._by_id.get(product_id)

    def tracking_url(self, product: Product, user_ref: str, placement: str) -> str:
        # A hash, so merchants never see the user's id
        ref = hashlib.sha256(f"stylematrix:{user_ref}".encode()).hexdigest()[:16]
        params = {
            "utm_source": "stylematrix",
            "utm_medium": "affiliate",
            "utm_campaign": placement,
            "aff_id": "stylematrix-demo",
            "ref": ref,
        }
        return f"{product.product_url}?{urlencode(params)}"


registry = ProviderRegistry("affiliate", "affiliate_provider")
registry.register("mock", MockAffiliateCatalog)


def get_affiliate_catalog() -> AffiliateCatalog:
    return registry.get()
