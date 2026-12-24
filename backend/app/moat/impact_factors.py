"""Footprint estimates used by the sustainability dashboard.

These are rough, per-garment ESTIMATES for making one new item, averaged over
typical materials. Real footprints vary a lot with fibre, factory and transport,
so the app always labels the results as estimates. Update the numbers here; the
dashboard and the public card read nothing else.

Sources the figures are based on (rounded):
- WRAP, "Valuing Our Clothes" (2012, updated 2017): average footprint of
  clothing in use in the UK and the effect of extending garment life.
- Levi Strauss & Co., "The Life Cycle of a Jean" (2015): about 33.4 kg CO2e and
  3,781 litres of water across the life of one pair of 501 jeans.
- WWF, "The Impact of a Cotton T-Shirt" (2013): about 2,700 litres of water to
  make one cotton t-shirt.
- Cheah et al., MIT, "Manufacturing-focused emissions reductions in footwear
  production" (2013): about 14 kg CO2e for a pair of running shoes.
- Water Footprint Network, Mekonnen & Hoekstra (2011): water footprint of
  leather and cotton products.
- Ellen MacArthur Foundation, "A New Textiles Economy" (2017): clothing
  utilisation and how rarely garments are worn before disposal.
"""

# slot -> (kg CO2e, litres of water) to make one new garment of that kind
SLOT_FACTORS = {
    "top": {"co2e_kg": 6.5, "water_l": 2700},
    "bottom": {"co2e_kg": 33.4, "water_l": 3781},
    "outer": {"co2e_kg": 24.0, "water_l": 4000},
    "full": {"co2e_kg": 22.0, "water_l": 3500},
    "shoes": {"co2e_kg": 14.0, "water_l": 8000},
    "accessory": {"co2e_kg": 5.0, "water_l": 1000},
}
# Used when an item's category is unknown
DEFAULT_FACTOR = {"co2e_kg": 10.0, "water_l": 2500}

# How many times a typical garment is worn before it is replaced. Each rewear
# beyond the first is counted as avoiding 1/TYPICAL_WEARS of a new purchase.
TYPICAL_WEARS_PER_GARMENT = 7

# An item counts as "in use" if worn within this many days
UTILISATION_WINDOW_DAYS = 90

METHODOLOGY = (
    "Estimates only. Each rewear (any wear after the first) is counted as avoiding "
    f"1/{TYPICAL_WEARS_PER_GARMENT} of the footprint of buying a similar new item, using "
    "average per-garment figures for making new clothes. Real footprints depend on "
    "materials, manufacturing and care."
)

SOURCES = [
    {"name": "WRAP, Valuing Our Clothes (2012, updated 2017)"},
    {"name": "Levi Strauss & Co., The Life Cycle of a Jean (2015)"},
    {"name": "WWF, The Impact of a Cotton T-Shirt (2013)"},
    {"name": "Cheah et al., MIT, footwear emissions study (2013)"},
    {"name": "Mekonnen & Hoekstra, Water Footprint Network (2011)"},
    {"name": "Ellen MacArthur Foundation, A New Textiles Economy (2017)"},
]


def factor_for_slot(slot: str | None) -> dict:
    return SLOT_FACTORS.get(slot or "", DEFAULT_FACTOR)

# Everyday comparisons, also estimates
# UK DESNZ greenhouse gas conversion factors (2023): average petrol car, about 0.17 kg CO2e per km
CO2E_KG_PER_KM_DRIVEN = 0.17
# Waterwise: an average 8-minute shower uses about 65 litres
WATER_L_PER_SHOWER = 65
