"""Configuration : coller le contenu de balayeuse_360_jetons.json (Q/T)."""

from __future__ import annotations

from collections.abc import Mapping
import json
from typing import Any

from botslab360 import Botslab360Error
import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig

from .api import build_client, is_auth_error
from .const import BACKEND_BOTSLAB, BACKEND_ROBOT360, CONF_BACKEND, CONF_Q, CONF_T, DOMAIN

CONF_JSON = "jetons_json"
SCHEMA = vol.Schema(
    {vol.Required(CONF_JSON): TextSelector(TextSelectorConfig(multiline=True))}
)


def _parse(raw: str) -> dict[str, str]:
    data = json.loads(raw)
    backend = data.get(CONF_BACKEND, BACKEND_ROBOT360)
    if backend not in (BACKEND_ROBOT360, BACKEND_BOTSLAB):
        raise ValueError("backend")
    return {CONF_Q: str(data[CONF_Q]).strip(), CONF_T: str(data[CONF_T]).strip(), CONF_BACKEND: backend}


class Botslab360ConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def _validate(self, raw: str) -> tuple[dict | None, str | None, str | None]:
        try:
            data = _parse(raw)
        except (ValueError, KeyError, TypeError):
            return None, None, "invalid_json"
        client = build_client(self.hass, data)
        try:
            await client.authenticate()
            devices = await client.get_devices()
        except Botslab360Error as err:
            return None, None, "invalid_auth" if is_auth_error(err) else "cannot_connect"
        finally:
            await client.close()
        if not devices:
            return None, None, "no_devices"
        return data, client.account_fingerprint, None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data, uid, error = await self._validate(user_input[CONF_JSON])
            if error:
                errors["base"] = error
            else:
                await self.async_set_unique_id(uid)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="360 Robot", data=data)
        return self.async_show_form(step_id="user", data_schema=SCHEMA, errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data, uid, error = await self._validate(user_input[CONF_JSON])
            if error:
                errors["base"] = error
            else:
                await self.async_set_unique_id(uid)
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(
                    self._get_reauth_entry(), data_updates=data
                )
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=SCHEMA, errors=errors
        )
