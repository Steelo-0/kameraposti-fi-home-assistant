"""Constants for the Kameraposti integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "kameraposti_fi"
MANUFACTURER: Final = "Kameraposti"
# The blueprint offers only devices of this model as cameras.
CAMERA_MODEL: Final = "Riistakamera"

API_BASE: Final = "https://kameraposti.fi/api/ha/v1"
ACCOUNT_URL: Final = "https://kameraposti.fi/app/tili"
PHOTOS_URL: Final = "https://kameraposti.fi/app/kuvat"
API_TIMEOUT_SECONDS: Final = 20

CONF_CODE: Final = "code"
CONF_ACCOUNT_ID: Final = "account_id"
CONF_MQTT: Final = "mqtt"

SCHEMA_VERSION: Final = 1
MQTT_KEEPALIVE_SECONDS: Final = 60
RECONNECT_MIN_SECONDS: Final = 2
RECONNECT_MAX_SECONDS: Final = 300
# A connection that has stayed up this long resets the backoff.
STABLE_CONNECTION_SECONDS: Final = 60
# The broker answers "wrong password" also while it is starting: ask for a new code only after the second refusal.
AUTH_FAILURES_BEFORE_REAUTH: Final = 2
AUTH_RETRY_SECONDS: Final = 300

# A photo that could not be loaded is tried again at the earliest after this.
PHOTO_RETRY_SECONDS: Final = 60

EVENT_DETECTION: Final = f"{DOMAIN}_detection"
KINDS: Final = ("animal", "person", "vehicle")
# "Animal" without a species: left out when the same photo also has a species.
GENERIC_SPECIES: Final = "animal"
DEDUP_SIZE: Final = 500
