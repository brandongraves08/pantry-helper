from sqlalchemy import (
    Column,
    String,
    DateTime,
    Date,
    Float,
    Integer,
    Boolean,
    Text,
    ForeignKey,
    JSON,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import uuid
from app.db.database import Base


class Device(Base):
    __tablename__ = "devices"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String, nullable=False)
    token_hash = Column(String, nullable=False, unique=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    last_seen_at = Column(DateTime(timezone=True), nullable=True)
    last_battery_v = Column(Float, nullable=True)
    last_rssi = Column(Integer, nullable=True)

    captures = relationship("Capture", back_populates="device")
    zones = relationship("Zone", back_populates="device")


class Capture(Base):
    __tablename__ = "captures"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    device_id = Column(String, ForeignKey("devices.id"), nullable=False, index=True)
    trigger_type = Column(String, nullable=False)  # door, light, timer, manual
    captured_at = Column(DateTime(timezone=True), nullable=False)
    image_path = Column(String, nullable=True)
    image_purged_at = Column(DateTime(timezone=True), nullable=True)
    battery_v = Column(Float, nullable=True)
    rssi = Column(Integer, nullable=True)
    status = Column(
        String, nullable=False, default="stored", index=True
    )  # stored, analyzing, complete, failed
    error_message = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    device = relationship("Device", back_populates="captures")
    observations = relationship("Observation", back_populates="capture")


class Observation(Base):
    __tablename__ = "observations"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    capture_id = Column(String, ForeignKey("captures.id"), nullable=False, index=True)
    raw_json = Column(JSON, nullable=False)
    scene_confidence = Column(Float, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    capture = relationship("Capture", back_populates="observations")
    zone_detections = relationship("ZoneDetection", back_populates="observation")


class Location(Base):
    __tablename__ = "locations"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String, nullable=False)
    parent_id = Column(String, ForeignKey("locations.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    parent = relationship("Location", remote_side=[id], backref="children")


class InventoryItem(Base):
    __tablename__ = "inventory_items"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    canonical_name = Column(String, nullable=False, unique=True)
    brand = Column(String, nullable=True)
    package_type = Column(String, nullable=True)
    category = Column(String, nullable=True)
    unit = Column(String, nullable=True)
    rating = Column(Float, nullable=True)  # 1-5, user rating for this item/brand
    is_favorite = Column(Boolean, nullable=False, default=False)
    image_path = Column(String, nullable=True)
    # HEB product enrichment (brand/product/price/image pulled from heb.com)
    heb_product_name = Column(String, nullable=True)
    heb_url = Column(String, nullable=True)
    heb_price = Column(Float, nullable=True)
    heb_image_url = Column(String, nullable=True)
    heb_status = Column(
        String, nullable=False, default="pending"
    )  # pending | done | failed
    heb_lookup_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    states = relationship("InventoryState", back_populates="item")
    events = relationship("InventoryEvent", back_populates="item")


class PreppingGear(Base):
    __tablename__ = "prepping_gear"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String, nullable=False)
    category = Column(String, nullable=False)
    quantity = Column(Float, nullable=False, default=1)
    unit = Column(String, nullable=True)
    location = Column(String, nullable=True)
    condition = Column(String, nullable=False, default="Unknown")
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class InventoryState(Base):
    __tablename__ = "inventory_state"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    item_id = Column(
        String, ForeignKey("inventory_items.id"), nullable=False, index=True
    )
    location_id = Column(String, ForeignKey("locations.id"), nullable=True, index=True)

    count_estimate = Column(Integer, nullable=False, default=0)
    confidence = Column(Float, nullable=False, default=0.0)
    last_seen_at = Column(DateTime(timezone=True), nullable=True)

    # Home inventory fields
    expires_at = Column(DateTime(timezone=True), nullable=True)
    opened_at = Column(DateTime(timezone=True), nullable=True)
    par_level = Column(Integer, nullable=True)

    is_manual = Column(Boolean, nullable=False, default=False)
    notes = Column(String, nullable=True)
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    item = relationship("InventoryItem", back_populates="states")
    location = relationship("Location")


class InventoryFlag(Base):
    """User-reported issue on an inventory item (wrong image/brand/count/name...).

    The flag button in the UI + free-text reason let Brandon tell the system what's
    wrong (e.g. OFF backfill pulled a wrong-brand image). Hermes picks open flags up
    via GET /v1/inventory/flags, fixes the item, then resolves the flag.
    """

    __tablename__ = "inventory_flags"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    item_id = Column(
        String, ForeignKey("inventory_items.id"), nullable=False, index=True
    )
    field = Column(String, nullable=True)  # image | brand | count | name | other
    reason = Column(Text, nullable=False)
    status = Column(
        String, nullable=False, default="open", index=True
    )  # open | resolved
    resolution_note = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    item = relationship("InventoryItem", backref="flags")


class InventoryEvent(Base):
    __tablename__ = "inventory_events"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    item_id = Column(
        String, ForeignKey("inventory_items.id"), nullable=False, index=True
    )
    capture_id = Column(String, ForeignKey("captures.id"), nullable=True, index=True)
    event_type = Column(String, nullable=False)  # seen, adjusted, manual_override
    delta = Column(Integer, nullable=False, default=0)
    details = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    item = relationship("InventoryItem", back_populates="events")


class ShoppingListItem(Base):
    __tablename__ = "shopping_list_items"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    item_id = Column(String, ForeignKey("inventory_items.id"), nullable=True)
    item_name = Column(
        String, nullable=True
    )  # free-text fallback for untracked/meal-plan items
    location_id = Column(String, ForeignKey("locations.id"), nullable=True)
    needed = Column(Integer, nullable=False, default=0)
    reason = Column(String, nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    item = relationship("InventoryItem")
    location = relationship("Location")


class InventoryReview(Base):
    __tablename__ = "inventory_reviews"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    capture_id = Column(String, ForeignKey("captures.id"), nullable=False)
    status = Column(
        String, nullable=False, default="pending"
    )  # pending/approved/rejected
    notes = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    capture = relationship("Capture")


class Zone(Base):
    """Spatial zones on shelves for ML learning"""

    __tablename__ = "zones"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    device_id = Column(String, ForeignKey("devices.id"), nullable=False)
    name = Column(String, nullable=False)
    x = Column(Float, nullable=False)
    y = Column(Float, nullable=False)
    width = Column(Float, nullable=False)
    height = Column(Float, nullable=False)
    expected_item_type = Column(String, nullable=True)
    notes = Column(String, nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    device = relationship("Device", back_populates="zones")


class ZonePattern(Base):
    """Learned patterns per zone"""

    __tablename__ = "zone_patterns"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    zone_id = Column(String, ForeignKey("zones.id"), nullable=False)
    inventory_item_id = Column(String, ForeignKey("inventory_items.id"), nullable=False)
    occurrence_count = Column(Integer, default=0)
    avg_quantity = Column(Float, nullable=True)
    confidence_score = Column(Float, default=0.0)
    last_seen_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ZoneDetection(Base):
    """Detections linked to specific zones"""

    __tablename__ = "zone_detections"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    observation_id = Column(String, ForeignKey("observations.id"), nullable=False)
    zone_id = Column(String, ForeignKey("zones.id"), nullable=True)
    detected_class = Column(String, nullable=False)
    confidence = Column(Float, nullable=False)
    bbox_x = Column(Float, nullable=False)
    bbox_y = Column(Float, nullable=False)
    bbox_w = Column(Float, nullable=False)
    bbox_h = Column(Float, nullable=False)
    inferred_item_id = Column(String, ForeignKey("inventory_items.id"), nullable=True)
    inference_confidence = Column(Float, nullable=True)
    is_manual_override = Column(Boolean, default=False)
    notes = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    observation = relationship("Observation", back_populates="zone_detections")
    zone = relationship("Zone")
    inferred_item = relationship("InventoryItem")


class HouseholdMember(Base):
    """Household member profiles for nutrition/allergen tracking"""

    __tablename__ = "household_members"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String, nullable=False)
    member_relationship = Column(String, nullable=True)  # self, spouse, child, etc
    birth_date = Column(DateTime(timezone=True), nullable=True)
    avatar_url = Column(String, nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    restrictions = relationship("DietaryRestriction", back_populates="member")
    nutrition_target = relationship(
        "NutritionTarget", back_populates="member", uselist=False
    )
    consumption_events = relationship("ConsumptionEvent", back_populates="member")


class DietaryRestriction(Base):
    """Allergies, intolerances, preferences per member"""

    __tablename__ = "dietary_restrictions"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    member_id = Column(String, ForeignKey("household_members.id"), nullable=False)
    restriction_type = Column(
        String, nullable=False
    )  # allergy, intolerance, preference, medical
    allergen = Column(String, nullable=True)  # peanuts, dairy, gluten, etc
    severity = Column(String, nullable=True)  # mild, moderate, severe, life_threatening
    notes = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    member = relationship("HouseholdMember", back_populates="restrictions")


class NutritionTarget(Base):
    """Daily nutrition targets per member"""

    __tablename__ = "nutrition_targets"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    member_id = Column(String, ForeignKey("household_members.id"), nullable=False)
    daily_calories = Column(Integer, nullable=True)
    daily_protein_g = Column(Float, nullable=True)
    daily_carbs_g = Column(Float, nullable=True)
    daily_fat_g = Column(Float, nullable=True)
    daily_fiber_g = Column(Float, nullable=True)
    notes = Column(String, nullable=True)
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    member = relationship("HouseholdMember", back_populates="nutrition_target")


class NutritionFact(Base):
    """Nutrition facts per inventory item"""

    __tablename__ = "nutrition_facts"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    inventory_item_id = Column(String, ForeignKey("inventory_items.id"), nullable=False)
    source = Column(String, nullable=True)  # usda, manual, barcode
    serving_size = Column(String, nullable=True)
    calories_per_serving = Column(Integer, nullable=True)
    protein_g = Column(Float, nullable=True)
    carbs_g = Column(Float, nullable=True)
    fat_g = Column(Float, nullable=True)
    fiber_g = Column(Float, nullable=True)
    sodium_mg = Column(Float, nullable=True)
    sugar_g = Column(Float, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    item = relationship(
        "InventoryItem", back_populates="nutrition_facts", uselist=False
    )


class ItemAllergen(Base):
    """Allergens present in inventory items (Big 9 + custom)"""

    __tablename__ = "item_allergens"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    inventory_item_id = Column(String, ForeignKey("inventory_items.id"), nullable=False)
    allergen = Column(
        String, nullable=False
    )  # peanuts, tree_nuts, milk, eggs, fish, shellfish, wheat, soy, sesame
    is_present = Column(Boolean, default=True)  # True=contains, False=may_contain
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    item = relationship("InventoryItem", back_populates="allergens")


class ConsumptionEvent(Base):
    """Track what household members consume (for supply forecasting)"""

    __tablename__ = "consumption_events"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    member_id = Column(String, ForeignKey("household_members.id"), nullable=False)
    inventory_item_id = Column(String, ForeignKey("inventory_items.id"), nullable=False)
    quantity_used = Column(Float, nullable=False)  # servings consumed
    consumed_at = Column(DateTime(timezone=True), nullable=False)
    captured_at = Column(DateTime(timezone=True), server_default=func.now())
    notes = Column(String, nullable=True)  # e.g., "breakfast"

    member = relationship("HouseholdMember", back_populates="consumption_events")
    item = relationship("InventoryItem", back_populates="consumption_events")


# Add relationship to InventoryItem
InventoryItem.nutrition_facts = relationship(
    "NutritionFact", back_populates="item", uselist=False
)
InventoryItem.allergens = relationship("ItemAllergen", back_populates="item")
InventoryItem.consumption_events = relationship(
    "ConsumptionEvent", back_populates="item"
)


class BarcodeLookup(Base):
    """Barcode-to-inventory-item mapping cache."""

    __tablename__ = "barcode_lookups"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    barcode = Column(String, nullable=False, unique=True, index=True)
    inventory_item_id = Column(String, ForeignKey("inventory_items.id"), nullable=True)
    product_name = Column(String, nullable=True)
    brand = Column(String, nullable=True)
    category = Column(String, nullable=True)
    package_type = Column(String, nullable=True)
    image_url = Column(String, nullable=True)
    quantity_label = Column(String, nullable=True)
    serving_size = Column(String, nullable=True)
    nutrition_json = Column(JSON, nullable=True)
    allergens_json = Column(JSON, nullable=True)
    ingredients_text = Column(Text, nullable=True)
    source = Column(String, nullable=True)  # openfoodfacts, manual
    lookup_count = Column(Integer, nullable=False, default=1)
    last_lookup_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    inventory_item = relationship("InventoryItem", backref="barcodes")


class Recipe(Base):
    """A saved recipe with ingredients and instructions."""

    __tablename__ = "recipes"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    source = Column(String, nullable=True)  # Food Network, Chiles and Smoke, etc
    servings = Column(Integer, nullable=True)
    prep_time_min = Column(Integer, nullable=True)
    cook_time_min = Column(Integer, nullable=True)
    instructions = Column(Text, nullable=True)
    rating = Column(Float, nullable=True)  # 1-5, user rating
    is_favorite = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    ingredients = relationship(
        "RecipeIngredient",
        back_populates="recipe",
        cascade="all, delete-orphan",
        order_by="RecipeIngredient.position",
    )


class RecipeIngredient(Base):
    """An ingredient line in a recipe, optionally linked to an inventory item."""

    __tablename__ = "recipe_ingredients"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    recipe_id = Column(String, ForeignKey("recipes.id"), nullable=False)
    position = Column(Integer, nullable=False, default=0)
    quantity = Column(String, nullable=True)  # "1½", "½ cup", "2"
    name = Column(String, nullable=False)  # "ground beef", "dill pickles"
    note = Column(String, nullable=True)  # "80/20", "cheddar or American"
    inventory_item_id = Column(String, ForeignKey("inventory_items.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    recipe = relationship("Recipe", back_populates="ingredients")
    inventory_item = relationship("InventoryItem")


class MealPlan(Base):
    """A weekly meal plan (Mon-Sun). Entries hold one recipe per day/meal slot."""

    __tablename__ = "meal_plans"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    week_start = Column(Date, nullable=False, index=True)  # Monday of the plan week
    name = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    entries = relationship(
        "MealPlanEntry",
        back_populates="meal_plan",
        cascade="all, delete-orphan",
        order_by="MealPlanEntry.plan_date",
    )


class MealPlanEntry(Base):
    """A single scheduled meal: a recipe on a specific day, scaled by servings_multiplier."""

    __tablename__ = "meal_plan_entries"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    meal_plan_id = Column(
        String, ForeignKey("meal_plans.id"), nullable=False, index=True
    )
    plan_date = Column(Date, nullable=False, index=True)
    meal_type = Column(String, nullable=False)  # breakfast | lunch | dinner | snack
    recipe_id = Column(String, ForeignKey("recipes.id"), nullable=False)
    servings_multiplier = Column(
        Integer, nullable=False, default=1
    )  # 1x recipe = recipe servings
    notes = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    meal_plan = relationship("MealPlan", back_populates="entries")
    recipe = relationship("Recipe")
