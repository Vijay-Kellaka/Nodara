"""Controlled read-only tool registry restricting AI access to approved NODARA services."""

from typing import Any

from nodara.blockchain.wallet import WalletService, validate_evm_address
from nodara.core.config import Settings
from nodara.core.exceptions import (
    AIToolLimitExceededError,
    BadRequestError,
    InvalidTransferFilterError,
)
from nodara.intelligence.risk_service import WalletRiskService
from nodara.intelligence.service import WalletActivityService
from nodara.schemas.transfers import TransferDirectionFilter

READ_ONLY_TOOL_NAMES = frozenset(
    {
        "get_wallet_overview",
        "get_wallet_activity_summary",
        "get_wallet_risk_assessment",
    }
)


class ReadOnlyToolRegistry:
    """Executes allowlisted, wallet-scoped, read-only blockchain intelligence tools."""

    def __init__(
        self,
        *,
        target_wallet_address: str,
        wallet_service: WalletService,
        activity_service: WalletActivityService,
        risk_service: WalletRiskService,
        settings: Settings,
        max_tool_calls: int | None = None,
    ) -> None:
        self._target_wallet = validate_evm_address(target_wallet_address)
        self._wallet_service = wallet_service
        self._activity_service = activity_service
        self._risk_service = risk_service
        self._settings = settings
        self._max_tool_calls = (
            settings.ai_max_tool_calls_per_request if max_tool_calls is None else max_tool_calls
        )
        self._calls_used = 0

    @property
    def calls_used(self) -> int:
        return self._calls_used

    @property
    def max_tool_calls(self) -> int:
        return self._max_tool_calls

    def _validate_scoped_address(self, raw_address: Any) -> str:
        if not isinstance(raw_address, str):
            raise BadRequestError("Tool argument 'address' must be a string.")
        checksum = validate_evm_address(raw_address)
        if checksum.lower() != self._target_wallet.lower():
            raise BadRequestError(
                "Read-only AI tools are restricted to the investigation's target wallet address."
            )
        return checksum

    def _validate_direction(self, raw_direction: Any) -> TransferDirectionFilter:
        if raw_direction is None:
            return TransferDirectionFilter.BOTH
        try:
            return TransferDirectionFilter(str(raw_direction))
        except ValueError as exc:
            raise InvalidTransferFilterError(
                f"Unsupported direction filter for AI tool: {raw_direction!r}."
            ) from exc

    def _validate_max_transfers(self, raw_limit: Any) -> int | None:
        if raw_limit is None:
            return None
        if isinstance(raw_limit, bool) or not isinstance(raw_limit, int):
            raise InvalidTransferFilterError("Tool argument 'max_transfers' must be an integer.")
        hard_limit = self._settings.max_activity_analysis_transfers
        if raw_limit < 1 or raw_limit > hard_limit:
            raise InvalidTransferFilterError(
                f"Tool argument 'max_transfers' must be between 1 and {hard_limit}."
            )
        return raw_limit

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Validate and execute one allowlisted read-only tool within the call budget."""
        if tool_name not in READ_ONLY_TOOL_NAMES:
            raise BadRequestError(
                f"Disallowed AI tool requested: {tool_name!r}. "
                "Only read-only investigation tools are permitted."
            )
        if not isinstance(arguments, dict):
            raise BadRequestError("Tool arguments must be a JSON object.")
        if self._calls_used >= self._max_tool_calls:
            raise AIToolLimitExceededError()

        allowed_keys = {
            "get_wallet_overview": {"address"},
            "get_wallet_activity_summary": {
                "address",
                "direction",
                "max_transfers",
                "exclude_zero_value",
            },
            "get_wallet_risk_assessment": {
                "address",
                "direction",
                "max_transfers",
                "exclude_zero_value",
            },
        }[tool_name]
        unexpected_keys = set(arguments.keys()) - allowed_keys
        if unexpected_keys:
            raise BadRequestError(
                f"Unexpected arguments for tool {tool_name!r}: {sorted(unexpected_keys)}."
            )

        checksum_address = self._validate_scoped_address(arguments.get("address"))

        if tool_name == "get_wallet_overview":
            self._calls_used += 1
            overview = await self._wallet_service.get_wallet_overview(checksum_address)
            return overview.model_dump(mode="json")

        direction = self._validate_direction(arguments.get("direction"))
        max_transfers = self._validate_max_transfers(arguments.get("max_transfers"))
        exclude_zero_value = arguments.get("exclude_zero_value", True)
        if not isinstance(exclude_zero_value, bool):
            raise InvalidTransferFilterError(
                "Tool argument 'exclude_zero_value' must be a boolean."
            )

        self._calls_used += 1

        if tool_name == "get_wallet_activity_summary":
            activity = await self._activity_service.get_wallet_activity_summary(
                address=checksum_address,
                direction=direction,
                max_transfers=max_transfers,
                exclude_zero_value=exclude_zero_value,
            )
            return activity.model_dump(mode="json")

        risk = await self._risk_service.get_wallet_risk_assessment(
            address=checksum_address,
            direction=direction,
            max_transfers=max_transfers,
            exclude_zero_value=exclude_zero_value,
        )
        return risk.model_dump(mode="json")
