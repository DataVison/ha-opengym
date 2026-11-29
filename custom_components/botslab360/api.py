"""Construction du client botslab360 et classification des erreurs."""

from __future__ import annotations

from botslab360 import AuthenticationError, Botslab360Client, InvalidSessionError

from homeassistant.core import HomeAssistant
from homeassistant.helpers.httpx_client import get_async_client

from .const import BACKEND_ROBOT360, CONF_BACKEND, CONF_Q, CONF_T

_NETWORK_PHASES = {"http", "transport", "json", "timeout"}


def build_client(hass: HomeAssistant, data: dict) -> Botslab360Client:
    """Crée un client à partir des jetons Q/T enregistrés."""
    client = Botslab360Client(
        data[CONF_Q],
        data[CONF_T],
        http_client=get_async_client(hass),
        language="fr_FR",
    )
    if data.get(CONF_BACKEND, BACKEND_ROBOT360) == BACKEND_ROBOT360:
        # Mêmes paramètres push que l'app Android 360 (cf. from_credentials).
        client._push_port = 80
        client._push_client_version = "1.21"
        client._push_heartbeat_timeout = 20
        client._push_heartbeat_interval = 15.0
    return client


def is_auth_error(err: Exception) -> bool:
    """Vrai si les jetons sont refusés (et non une simple panne réseau)."""
    if isinstance(err, InvalidSessionError):
        return True
    if isinstance(err, AuthenticationError):
        return getattr(err, "phase", None) not in _NETWORK_PHASES
    return False
