"""Constants of the Cozify HUB entries (kind "hub")."""
from datetime import timedelta

from ..const import DOMAIN, KIND, KIND_HAN, KIND_HUB  # noqa: F401
MANUFACTURER = "Cozify"

# API Configuration
# The Cozify cloud. One account and one sign-in serve both production addresses; a hub talks to the one its
# firmware knows, so the remote relay to a hub goes there: before 1.14.15 api.cozify.fi, from 1.14.15 cloudapi.cozify.io.
CLOUD_URL = "https://cloudapi.cozify.io/ui/0.2"
CLOUD_URL_LEGACY = "https://api.cozify.fi/ui/0.2"
CLOUD_URL_DEVELOPMENT = "https://testapi.cozify.fi/ui/0.2"
CLOUD_URL_SINCE = (1, 14, 15)
# Hub API prefix when the hub's version is not known: /cc/<first two version components>/
DEFAULT_API_VERSION = "1.14"
COZIFY_LOCAL_API_PORT = 8893

# Connection modes
CONNECTION_MODE_CLOUD = "cloud"
CONNECTION_MODE_LOCAL = "local"

# API environments
API_ENVIRONMENT_PRODUCTION = "production"
API_ENVIRONMENT_DEVELOPMENT = "development"

# Scan intervals
# The hub's delta poll is cheap: the documentation recommends about 2 s on the LAN and 5 s through the cloud.
DEFAULT_SCAN_INTERVAL_CLOUD = timedelta(seconds=5)
DEFAULT_SCAN_INTERVAL_LOCAL = timedelta(seconds=2)
POLL_CLIENT_ID = "home-assistant"  # what the hub's delta poll calls this client
META_REFRESH_S = 300  # how often the hub's version and features are read again
# A rejected hub key is first replaced with a fresh one from the cloud (at most this often)
# before Home Assistant asks the user to sign in again.
HUB_KEY_RETRY_S = 300
# Consecutive rejected polls before Home Assistant asks the user to sign in again.
AUTH_FAILURES_BEFORE_REAUTH = 3

# Bus event for what happens in the hub: alerts (a doorbell), scenes switching on or off, rules enabled or not.
EVENT_HUB = "cozify_dev_hub_event"
# Dispatcher signal for an alert of one device: formatted with the hub id and the device id.
SIGNAL_ALERT = "cozify_dev_hub_alert_{}_{}"

# The hub's actions (services.yaml); the appliance learning has actions of its own in the same domain
SERVICE_RUN_SCENE = "run_scene"
SERVICE_SET_RULE_STATE = "set_rule_state"
SERVICE_DELETE_RULE = "delete_rule"
SERVICE_DEPLOY_CUSTOM_RULE = "deploy_custom_rule"
SERVICE_GET_RULE_LOG = "get_rule_log"
SERVICE_GET_RULE_PROPOSALS = "get_rule_proposals"
SERVICE_CREATE_RULE_FROM_PROPOSAL = "create_rule_from_proposal"
SERVICE_SUGGEST_WORKLOAD_SPLIT = "suggest_workload_split"
SERVICE_SEND_COMMAND = "send_command"
SERVICES = (
    SERVICE_RUN_SCENE, SERVICE_SET_RULE_STATE, SERVICE_DELETE_RULE, SERVICE_DEPLOY_CUSTOM_RULE,
    SERVICE_GET_RULE_LOG, SERVICE_GET_RULE_PROPOSALS, SERVICE_CREATE_RULE_FROM_PROPOSAL,
    SERVICE_SUGGEST_WORKLOAD_SPLIT, SERVICE_SEND_COMMAND,
)

# Configuration keys
CONF_CONNECTION_MODE = "connection_mode"
CONF_API_ENVIRONMENT = "api_environment"
CONF_CLOUD_TOKEN = "cloud_token"
CONF_HUB_ID = "hub_id"
CONF_HUB_TOKEN = "hub_token"
CONF_HUB_NAME = "hub_name"
CONF_HUB_HOST = "hub_host"
CONF_HUB_PORT = "hub_port"  # 0.0.x only; removed by the migration to version 2
CONF_EMAIL = "email"
CONF_CLOUD_URL = "cloud_url"  # the cloud whose relay last answered for a remote hub
CONF_HUB_VERSION = "hub_version"  # firmware version the hub last reported, e.g. 1.14.12.20

# Options (entry.options; an entry without them behaves as the defaults say)
# Curtains whose position counts the other way round: by default 0 % lift is open and the position is 100 - lift.
CONF_INVERT_COVERS = "invert_covers"
# Read-only mode: nothing is ever written to the hub; what would control something is shown as a sensor.
CONF_READ_ONLY = "read_only"
# Entity names: English (the default, also for entries that never had the option) or the language of Home Assistant.
# Entity ids are English either way, and a name the user gave an entity is never touched (docs/ENTITY_NAMES_STANDARD.md).
CONF_ENTITY_NAMES = "entity_names"
NAMES_ENGLISH = "english"
NAMES_LANGUAGE = "language"

# Platforms: the hub's devices', and the ones only the appliance learning of its meters has (select, text, button)
PLATFORMS = [
    "binary_sensor",
    "climate",
    "cover",
    "event",
    "fan",
    "light",
    "number",
    "scene",
    "sensor",
    "switch",
    "valve",
    "select",
    "text",
    "button",
]

# Capability → platform mapping
CAPABILITY_PLATFORM_MAP = {
    "TEMPERATURE": "sensor",
    "HUMIDITY": "sensor",
    "PRESSURE": "sensor",
    "LUX": "sensor",
    "CO2": "sensor",
    "VOC": "sensor",
    "ACTIVE_POWER": "sensor",
    "MEASURE_POWER": "sensor",
    "POWER_METER": "sensor",
    "FLOW": "sensor",
    "FLOW_VOLUME": "sensor",
    "FLOW_TEMPERATURE": "sensor",
    "RSSI": "sensor",
    "BATTERY_U": "sensor",
    "BATTERY_C": "sensor",
    "MOTION": "binary_sensor",
    "SELF_MOTION": "binary_sensor",
    "CONTACT": "binary_sensor",
    "SMOKE": "binary_sensor",
    "MOISTURE": "binary_sensor",
    "TWILIGHT": "binary_sensor",
    "LOW_TEMP": "binary_sensor",
    "HIGH_TEMP": "binary_sensor",
    "CO": "binary_sensor",
    "GENERATE_ALERT": "binary_sensor",
    "ON_OFF": "switch",
    "SIGNAL": "switch",
    "BRIGHTNESS": "light",
    "COLOR_HS": "light",
    "COLOR_TEMP": "light",
    "THERMOSTAT": "climate",
    "HVAC": "climate",
    "CONTROL_TEMPERATURE": "climate",
    "AIRCON": "climate",
    "BLINDS": "cover",
    "LIFT": "cover",
    "TILT": "cover",
    "SHUTTER": "cover",
    "VU": "fan",
    "FAN_MODE": "fan",
    "VALVE": "valve",
}
