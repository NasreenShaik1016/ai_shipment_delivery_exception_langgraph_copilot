from pydantic import BaseModel, ConfigDict, field_validator


class DeliveryLogRow(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    shipment_id: str
    timestamp: str
    status_code: str
    status_description: str = ""
    customer_id: str
    delivery_address: str
    package_type: str = "STANDARD"
    package_size: str = "MEDIUM"
    attempt_number: int = 1
    is_duplicate_scan: bool = False

    @field_validator("status_code", "package_type", "package_size")
    @classmethod
    def _upper(cls, value: str) -> str:
        return value.upper()