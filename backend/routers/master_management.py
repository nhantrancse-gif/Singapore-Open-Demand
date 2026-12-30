
import logging
import pyodbc

from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Path
)

from backend.dependencies import require_roles

from backend.schemas import (
    CustomerUpdate,
    DemandUpdate,
    CustomerCreate
)
from backend.services.demand_service import (
    update_demand,
    DemandNotFoundError,
    InvalidDemandError,
    DemandConflictError
)
from backend.services.master_data_service import (
    get_master_data
)


from backend.services.customer_service import (
    update_customer,
    create_customer,
    CustomerNotFoundError,
    CustomerInactiveError,
    InvalidCustomerFieldError,
    DuplicateCustomerError,
    CustomerCreateValidationError,
    CustomerCreateConflictError
)



logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/api/master-data",
    tags=["Master Data Management"]
)


# ==========================================
# GET MASTER DATA
# ==========================================

@router.get("")
def read_master_data(

    as_of_month: date | None = Query(
        default=None,
        description="YYYY-MM-01"
    ),

    search: str | None = Query(
        default=None,
        max_length=200
    ),

    region_id: int | None = Query(
        default=None,
        ge=1
    ),

    group_region_id: int | None = Query(
        default=None,
        ge=1
    ),

    trader_id: int | None = Query(
        default=None,
        ge=1
    ),

    include_inactive: bool = Query(
        default=False
    ),

    page: int = Query(
        default=1,
        ge=1,
        le=10000
    ),

    page_size: int = Query(
        default=100,
        ge=1,
        le=500
    ),

    current_user: dict = Depends(
        require_roles("ADMIN")
    )

):

    if as_of_month is None:

        as_of_month = datetime.now(
            ZoneInfo("Asia/Ho_Chi_Minh")
        ).date().replace(day=1)

    if as_of_month.day != 1:

        raise HTTPException(
            status_code=422,
            detail=(
                "as_of_month must be "
                "the first day of the month"
            )
        )

    try:

        return get_master_data(
            as_of_month=as_of_month,
            search=search,
            region_id=region_id,
            group_region_id=group_region_id,
            trader_id=trader_id,
            include_inactive=include_inactive,
            page=page,
            page_size=page_size
        )

    except Exception:

        logger.exception(
            "Failed to retrieve master data"
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve master data"
        )


# ==========================================
# UPDATE CUSTOMER
# ==========================================

@router.put("/customers/{customer_id}")
def update_customer_api(

    payload: CustomerUpdate,

    customer_id: int = Path(
        ...,
        ge=1
    ),

    current_user: dict = Depends(
        require_roles("ADMIN")
    )

):

    try:

        update_data = payload.model_dump(
            exclude_unset=True
        )

        return update_customer(
            customer_id=customer_id,
            update_data=update_data,
            updated_by=current_user["user_id"]
        )

    except CustomerNotFoundError as exc:

        raise HTTPException(
            status_code=404,
            detail=str(exc)
        )

    except CustomerInactiveError as exc:

        raise HTTPException(
            status_code=409,
            detail=str(exc)
        )

    except InvalidCustomerFieldError as exc:

        raise HTTPException(
            status_code=422,
            detail=str(exc)
        )

    except pyodbc.DataError:

        logger.exception(
            "Invalid customer data"
        )

        raise HTTPException(
            status_code=422,
            detail="Invalid customer data"
        )

    except pyodbc.IntegrityError:

        logger.exception(
            "Customer constraint violation"
        )

        raise HTTPException(
            status_code=409,
            detail=(
                "Customer data violates "
                "a database constraint"
            )
        )

    except pyodbc.Error as exc:

        error_message = str(exc)

        if (
            "(1222)" in error_message
            or "(1205)" in error_message
        ):

            raise HTTPException(
                status_code=503,
                detail=(
                    "Database is busy. "
                    "Please try again."
                ),
                headers={"Retry-After": "2"}
            )

        logger.exception(
            "Database error updating customer"
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to update customer"
        )

    except Exception:

        logger.exception(
            "Failed to update customer"
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to update customer"
        )

# ==========================================
# UPDATE DEMAND
# ==========================================

@router.put("/demand")
def update_demand_api(

    payload: DemandUpdate,

    current_user: dict = Depends(
        require_roles("ADMIN")
    )

):

    try:

        return update_demand(

            customer_id=
                payload.customer_id,

            commodity_id=
                payload.commodity_id,

            effective_from=
                payload.effective_from,

            monthly_demand_mt=
                payload.monthly_demand_mt,

            updated_by=
                current_user["user_id"]
        )

    except DemandNotFoundError as exc:

        raise HTTPException(
            status_code=404,
            detail=str(exc)
        )

    except InvalidDemandError as exc:

        raise HTTPException(
            status_code=422,
            detail=str(exc)
        )

    except DemandConflictError as exc:

        raise HTTPException(
            status_code=409,
            detail=str(exc)
        )

    except pyodbc.DataError:

        logger.exception(
            "Invalid demand data"
        )

        raise HTTPException(
            status_code=422,
            detail="Invalid demand data"
        )

    except pyodbc.IntegrityError:

        logger.exception(
            "Demand constraint violation"
        )

        raise HTTPException(
            status_code=409,
            detail=(
                "Demand data violates "
                "a database constraint"
            )
        )

    except pyodbc.Error as exc:

        error_message = str(exc)

        if (
            "(1222)" in error_message
            or "(1205)" in error_message
        ):

            raise HTTPException(
                status_code=503,
                detail=(
                    "Database is busy. "
                    "Please try again."
                ),
                headers={"Retry-After": "2"}
            )

        logger.exception(
            "Database error updating demand"
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to update demand"
        )

    except Exception:

        logger.exception(
            "Failed to update demand"
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to update demand"
        )

# ==========================================
# CREATE CUSTOMER
# ==========================================

@router.post("/customers", status_code=201)
def create_customer_api(

    payload: CustomerCreate,

    current_user: dict = Depends(
        require_roles("ADMIN")
    )

):

    try:

        return create_customer(

            customer_data=payload.model_dump(),

            created_by=current_user["user_id"]

        )

    except CustomerCreateValidationError as exc:

        raise HTTPException(
            status_code=422,
            detail=str(exc)
        )

    except DuplicateCustomerError as exc:

        raise HTTPException(
            status_code=409,
            detail=str(exc)
        )

    except CustomerCreateConflictError as exc:

        raise HTTPException(
            status_code=409,
            detail=str(exc)
        )

    except pyodbc.DataError:

        logger.exception(
            "Invalid customer data"
        )

        raise HTTPException(
            status_code=422,
            detail="Invalid customer data"
        )

    except pyodbc.IntegrityError:

        logger.exception(
            "Customer constraint violation"
        )

        raise HTTPException(
            status_code=409,
            detail=(
                "Customer data violates "
                "a database constraint"
            )
        )

    except pyodbc.Error as exc:

        error_message = str(exc)

        if (
            "(1222)" in error_message
            or "(1205)" in error_message
        ):

            raise HTTPException(
                status_code=503,
                detail=(
                    "Database is busy. "
                    "Please try again."
                ),
                headers={"Retry-After": "2"}
            )

        logger.exception(
            "Database error creating customer"
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to create customer"
        )

    except Exception:

        logger.exception(
            "Failed to create customer"
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to create customer"
        )
