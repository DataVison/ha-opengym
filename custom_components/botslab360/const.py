"""Constantes de l'intégration Botslab / 360 Robot."""

DOMAIN = "botslab360"
CONF_Q = "q"
CONF_T = "t"
CONF_BACKEND = "backend"
BACKEND_ROBOT360 = "robot360"
BACKEND_BOTSLAB = "botslab"

SCAN_INTERVAL_ACTIVE = 30  # s, en nettoyage / retour
SCAN_INTERVAL_IDLE = 120  # s, à la base
RETURN_GUARD_SECONDS = 20  # délai minimal entre un départ et un retour à la base

CHARGING_MODES = {"charge", "fullcharge"}
RETURNING_HINTS = ("backcharge", "goback", "recharge", "back")
ERROR_MODES = {"fault", "error"}
IDLE_MODES = {"idle", "standby", "sleep", "stop", "wait", "dormant"}
