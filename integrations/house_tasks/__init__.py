"""Record household tasks in an existing MySQL/MariaDB database."""

import asyncio
from datetime import datetime
import logging

import pymysql
import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

DOMAIN = "house_tasks"
_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = vol.Schema(
    {
        vol.Required(DOMAIN): {
            vol.Required("host"): cv.string,
            vol.Optional("port", default=3306): cv.port,
            vol.Required("username"): cv.string,
            vol.Required("password"): cv.string,
            vol.Required("database"): cv.string,
        }
    },
    extra=vol.ALLOW_EXTRA,
)

RECORD_SCHEMA = vol.Schema(
    {
        vol.Required("task"): cv.string,
        vol.Optional("timestamp"): cv.datetime,
        vol.Optional("energy_usage"): vol.Coerce(float),
        vol.Optional("total_energy"): vol.Coerce(float),
    }
)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register the record action using the settings from configuration.yaml."""
    settings = config[DOMAIN]
    # Serialize writes from this integration, including simultaneous automations.
    write_lock = asyncio.Lock()

    async def record_task(call: ServiceCall) -> None:
        timestamp = call.data.get("timestamp", dt_util.now())
        if timestamp.tzinfo is not None:
            timestamp = dt_util.as_local(timestamp)
        # The existing DATETIME column stores local time, without timezone or fractions.
        timestamp = timestamp.replace(tzinfo=None, microsecond=0)

        async with write_lock:
            try:
                await hass.async_add_executor_job(
                    _write_task, settings, call.data, timestamp
                )
            except pymysql.MySQLError as err:
                _LOGGER.exception("Could not record a house task in the database")
                raise HomeAssistantError(
                    "Could not record the task. Check the database connection and logs."
                ) from err

    hass.services.async_register(
        DOMAIN, "record", record_task, schema=RECORD_SCHEMA
    )
    return True


def _write_task(settings: dict, data: dict, timestamp: datetime) -> None:
    """Write one row, updating only supplied fields when the timestamp exists."""
    columns = ["date", "task_name"]
    values = [timestamp, data["task"]]

    # Column names are fixed here; user-provided values always use SQL parameters.
    for field, column in (
        ("energy_usage", "task_energy_usage"),
        ("total_energy", "total_energy"),
    ):
        if field in data:
            columns.append(column)
            values.append(data[field])

    column_names = ", ".join(f"`{column}`" for column in columns)
    placeholders = ", ".join(["%s"] * len(columns))
    updates = ", ".join(f"`{column}` = %s" for column in columns[1:])
    sql = (
        f"INSERT INTO `tasks` ({column_names}) VALUES ({placeholders}) "
        f"ON DUPLICATE KEY UPDATE {updates}"
    )

    connection = pymysql.connect(
        host=settings["host"],
        port=settings["port"],
        user=settings["username"],
        password=settings["password"],
        database=settings["database"],
        charset="utf8mb4",
        connect_timeout=10,
        read_timeout=10,
        write_timeout=10,
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, tuple(values + values[1:]))
        connection.commit()
    finally:
        connection.close()
