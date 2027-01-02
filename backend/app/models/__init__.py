from app.models.backups import BackupRun
from app.models.base import Base
from app.models.brands import (
    Brand,
    BrandAlias,
    BrandFamily,
    BrandFamilyBanner,
    BrandFamilyCarries,
    Gs1Prefix,
    Gs1PrefixFamily,
)
from app.models.catalog import (
    CleanupSkip,
    FdcBranded,
    FdcFood,
    FdcRelease,
    Ingredient,
    IngredientAlias,
    IngredientDistinctPair,
    IngredientMeasure,
    IngredientRef,
    Product,
    ProductDistinctPair,
    ProductIdentifier,
    RefUsdaPortion,
    VendorListing,
)
from app.models.cleanup import CleanupGuess
from app.models.cpi import CpiFetch, CpiValue
from app.models.flyers import (
    AdSource,
    FlyerAlias,
    FlyerOffer,
    FlyerOfferCrop,
    FlyerOfferLink,
    FlyerRun,
)
from app.models.identity import ApiToken, AppUser, IdempotencyKey, Session
from app.models.line_words import LineWord
from app.models.lookups import ListingPriceChange, LookupAnswer, LookupRequest
from app.models.maker_pages import MakerPage, MakerSite
from app.models.photos import ProductImage, ProductJob, ProductStageResult
from app.models.plan import (
    ShoppingList,
    ShoppingListItem,
    ShoppingListItemQty,
    TravelLeg,
    TripPlan,
    TripPlanStop,
    TripPlanStopItem,
    TripPlanVariant,
    UserSetting,
)
from app.models.proposals import ProductCapture, ProductProposal
from app.models.purchases import (
    IngestJob,
    IngestStageResult,
    LineReread,
    NamingSuggestion,
    PriceNorm,
    PriceObservation,
    PriceObservationVoid,
    Purchase,
    PurchaseDistinctPair,
    PurchaseLine,
    ReceiptAlias,
    ReceiptDocument,
    UploadBatch,
    UploadBatchReceipt,
)
from app.models.recipes import (
    Recipe,
    RecipeCostLine,
    RecipeCostSnapshot,
    RecipeIngredient,
    RecipeNameIgnore,
    RecipePin,
)
from app.models.store_proposals import StoreProposal
from app.models.units import UnitRow
from app.models.weekly import WeeklyQuestion

# Geography models (Phase 1D) register with Base on import.
from app.models import geo as _geo  # noqa: F401  isort: skip

# Assigns vendor slugs and location keys on every flush that creates one (1F).
from app.models import keys as _keys  # noqa: F401  isort: skip

# Vendor suggestions (1F) register with Base on import.
from app.models import suggestions as _suggestions  # noqa: F401  isort: skip

__all__ = [
    "AdSource",
    "ApiToken",
    "AppUser",
    "BackupRun",
    "Base",
    "Brand",
    "BrandAlias",
    "BrandFamily",
    "BrandFamilyBanner",
    "BrandFamilyCarries",
    "CleanupGuess",
    "CleanupSkip",
    "CpiFetch",
    "CpiValue",
    "FdcBranded",
    "FdcFood",
    "FdcRelease",
    "FlyerAlias",
    "FlyerOffer",
    "FlyerOfferCrop",
    "FlyerOfferLink",
    "FlyerRun",
    "Gs1Prefix",
    "Gs1PrefixFamily",
    "IdempotencyKey",
    "IngestJob",
    "IngestStageResult",
    "Ingredient",
    "IngredientAlias",
    "IngredientDistinctPair",
    "IngredientMeasure",
    "IngredientRef",
    "LineReread",
    "LineWord",
    "ListingPriceChange",
    "LookupAnswer",
    "LookupRequest",
    "MakerPage",
    "MakerSite",
    "NamingSuggestion",
    "PriceNorm",
    "PriceObservation",
    "PriceObservationVoid",
    "Product",
    "ProductCapture",
    "ProductDistinctPair",
    "ProductIdentifier",
    "ProductImage",
    "ProductJob",
    "ProductProposal",
    "ProductStageResult",
    "Purchase",
    "PurchaseDistinctPair",
    "PurchaseLine",
    "ReceiptAlias",
    "ReceiptDocument",
    "Recipe",
    "RecipeCostLine",
    "RecipeCostSnapshot",
    "RecipeIngredient",
    "RecipeNameIgnore",
    "RecipePin",
    "RefUsdaPortion",
    "Session",
    "ShoppingList",
    "ShoppingListItem",
    "ShoppingListItemQty",
    "StoreProposal",
    "TravelLeg",
    "TripPlan",
    "TripPlanStop",
    "TripPlanStopItem",
    "TripPlanVariant",
    "UnitRow",
    "UploadBatch",
    "UploadBatchReceipt",
    "UserSetting",
    "VendorListing",
    "WeeklyQuestion",
]
