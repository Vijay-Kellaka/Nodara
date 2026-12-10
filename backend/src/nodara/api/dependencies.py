"""Reusable FastAPI dependency injection providers."""

from typing import Annotated

from fastapi import Depends

from nodara.core.config import Settings, get_settings

SettingsDep = Annotated[Settings, Depends(get_settings)]
