
from datetime import date
from decimal import Decimal

from pydantic import (
    BaseModel,
    Field,
    ConfigDict,
    field_validator,
    model_validator
)


# =====================================
# COVERAGE UPDATE REQUEST
# =====================================

class CoverageUpdate(BaseModel):

    model_config = ConfigDict(
        extra="forbid"
    )

    group_region_id: int = Field(gt=0)

    commodity_id: int = Field(gt=0)

    delivery_month: date

    covered_mt: Decimal = Field(
        ge=0,
        max_digits=18,
        decimal_places=3
    )

    row_version: str | None = None

    @field_validator("delivery_month")
    @classmethod
    def validate_delivery_month(cls, value):

        if value.day != 1:

            raise ValueError(
                "Delivery month must be the first day of a month"
            )

        return value

    @field_validator("row_version")
    @classmethod
    def validate_row_version(cls, value):

        if value is None:
            return value

        try:
            raw = bytes.fromhex(value)

        except ValueError:
            raise ValueError("Invalid row version")

        if len(raw) != 8:
            raise ValueError("Invalid row version length")

        return raw.hex()


# =====================================
# CUSTOMER UPDATE REQUEST
# =====================================

class CustomerUpdate(BaseModel):

    model_config = ConfigDict(
        extra="forbid"
    )

    legal_entity: str | None = Field(
        default=None,
        min_length=1,
        max_length=200
    )

    facility_name: str | None = Field(
        default=None,
        max_length=255
    )

    customer_gosid: str | None = Field(
        default=None,
        max_length=100
    )

    country: str | None = Field(
        default=None,
        max_length=100
    )

    city: str | None = Field(
        default=None,
        max_length=100
    )

    province: str | None = Field(
        default=None,
        max_length=100
    )

    location: str | None = Field(
        default=None,
        max_length=255
    )

    customer_type: str | None = Field(
        default=None,
        max_length=100
    )

    customer_sub_type: str | None = Field(
        default=None,
        max_length=100
    )

    purchase_preference: str | None = Field(
        default=None,
        max_length=255
    )

    capacity_production: Decimal | None = Field(
        default=None,
        ge=0,
        max_digits=18,
        decimal_places=3
    )

    actual_production: Decimal | None = Field(
        default=None,
        ge=0,
        max_digits=18,
        decimal_places=3
    )

    # =================================
    # CLEAN TEXT VALUES
    # =================================

    @field_validator(
        "legal_entity",
        "facility_name",
        "customer_gosid",
        "country",
        "city",
        "province",
        "location",
        "customer_type",
        "customer_sub_type",
        "purchase_preference",
        mode="before"
    )
    @classmethod
    def clean_text(cls, value):

        if isinstance(value, str):

            value = value.strip()

            if not value:
                return None

        return value

    # =================================
    # VALIDATE CUSTOMER UPDATE
    # =================================

    @model_validator(mode="after")
    def validate_update(self):

        if not self.model_fields_set:

            raise ValueError(
                "At least one field is required"
            )

        if (
            "legal_entity" in self.model_fields_set
            and self.legal_entity is None
        ):

            raise ValueError(
                "Legal Entity cannot be empty"
            )

        return self

# =====================================
# DEMAND UPDATE REQUEST
# =====================================

class DemandUpdate(BaseModel):

    model_config = ConfigDict(
        extra="forbid"
    )

    customer_id: int = Field(
        gt=0
    )

    commodity_id: int = Field(
        gt=0
    )

    effective_from: date

    monthly_demand_mt: Decimal = Field(
        ge=0,
        max_digits=18,
        decimal_places=3
    )

    @field_validator("effective_from")
    @classmethod
    def validate_effective_from(cls, value):

        if value.day != 1:

            raise ValueError(
                "Effective From must be "
                "the first day of a month"
            )

        return value
# =====================================
# INITIAL DEMAND
# =====================================

class InitialDemand(BaseModel):

    model_config = ConfigDict(extra="forbid")

    corn: Decimal = Field(ge=0, max_digits=18, decimal_places=3)
    sbm: Decimal = Field(ge=0, max_digits=18, decimal_places=3)
    feed_wheat: Decimal = Field(ge=0, max_digits=18, decimal_places=3)
    cgm: Decimal = Field(ge=0, max_digits=18, decimal_places=3)


# =====================================
# CREATE CUSTOMER REQUEST
# =====================================

class CustomerCreate(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True
    )

    customer_group: str = Field(min_length=1, max_length=200)
    region_id: int = Field(gt=0)
    legal_entity: str = Field(min_length=1, max_length=200)

    facility_name: str | None = Field(default=None, max_length=200)
    customer_gosid: str | None = Field(default=None, max_length=50)
    country: str | None = Field(default="Vietnam", max_length=100)
    city: str | None = Field(default=None, max_length=100)
    province: str | None = Field(default=None, max_length=100)
    location: str | None = Field(default=None, max_length=200)
    customer_type: str | None = Field(default=None, max_length=100)
    customer_sub_type: str | None = Field(default=None, max_length=100)
    purchase_preference: str | None = Field(default=None, max_length=200)

    capacity_production: Decimal | None = Field(
        default=None, ge=0, max_digits=18, decimal_places=3
    )

    actual_production: Decimal | None = Field(
        default=None, ge=0, max_digits=18, decimal_places=3
    )

    effective_from: date

    demand: InitialDemand

    @field_validator("effective_from")
    @classmethod
    def validate_customer_effective_from(cls, value):

        if value.day != 1:
            raise ValueError(
                "Effective From must be the first day of a month"
            )

        return value

    @field_validator(
        "facility_name",
        "customer_gosid",
        "country",
        "city",
        "province",
        "location",
        "customer_type",
        "customer_sub_type",
        "purchase_preference"
    )
    @classmethod
    def normalize_optional_text(cls, value):

        if value is None:
            return None

        return value.strip() or None


class CoverageBatchUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[CoverageUpdate] = Field(min_length=1, max_length=100)
