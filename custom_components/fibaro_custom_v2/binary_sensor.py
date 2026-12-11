"""Support for Fibaro binary sensors."""

from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any, cast, override

from .pyfibaro.fibaro_device import DeviceModel

from homeassistant.components.binary_sensor import (
    ENTITY_ID_FORMAT,
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FibaroConfigEntry
from .entity import FibaroEntity

SENSOR_TYPES = {
    "com.fibaro.floodSensor": ["Flood", "mdi:water", BinarySensorDeviceClass.MOISTURE],
    "com.fibaro.motionSensor": ["Motion", "mdi:run", BinarySensorDeviceClass.MOTION],
    "com.fibaro.doorSensor": ["Door", "mdi:window-open", BinarySensorDeviceClass.DOOR],
    "com.fibaro.windowSensor": [
        "Window",
        "mdi:window-open",
        BinarySensorDeviceClass.WINDOW,
    ],
    "com.fibaro.smokeSensor": ["Smoke", "mdi:smoking", BinarySensorDeviceClass.SMOKE],
    "com.fibaro.FGMS001": ["Motion", "mdi:run", BinarySensorDeviceClass.MOTION],
    "com.fibaro.heatDetector": ["Heat", "mdi:fire", BinarySensorDeviceClass.HEAT],
    "com.fibaro.accelerometer": [
        "Moving",
        "mdi:axis-arrow",
        BinarySensorDeviceClass.MOVING,
    ],
    "com.fibaro.doorWindowSensor": [
        "Opening",
        "mdi:door",
        BinarySensorDeviceClass.OPENING,
    ],
    "com.fibaro.FGDW002": ["Opening", "mdi:door", BinarySensorDeviceClass.OPENING],
    "com.fibaro.FGSS001": ["Smoke", "mdi:smoke-detector", BinarySensorDeviceClass.SMOKE],
    "com.fibaro.FGFS101": ["Flood", "mdi:water", BinarySensorDeviceClass.MOISTURE],
    "com.fibaro.lifeDangerSensor": ["Danger", "mdi:alert", BinarySensorDeviceClass.SAFETY],
    "com.fibaro.securitySensor": ["Security", "mdi:shield", BinarySensorDeviceClass.SAFETY],
}

# HC3 deviceRole -> device class, used for generic types (com.fibaro.binarySensor)
ROLE_DEVICE_CLASS = {
    "MotionSensor": BinarySensorDeviceClass.MOTION,
    "PresenceSensor": BinarySensorDeviceClass.OCCUPANCY,
    "DoorSensor": BinarySensorDeviceClass.DOOR,
    "WindowSensor": BinarySensorDeviceClass.WINDOW,
    "SmokeSensor": BinarySensorDeviceClass.SMOKE,
    "FloodSensor": BinarySensorDeviceClass.MOISTURE,
    "GarageDoor": BinarySensorDeviceClass.GARAGE_DOOR,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FibaroConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Perform the setup for Fibaro controller devices."""
    controller = entry.runtime_data
    entities: list[BinarySensorEntity] = [
        FibaroBinarySensor(device)
        for device in controller.fibaro_devices[Platform.BINARY_SENSOR]
    ]

    # Diagnostic sensors, one per physical device
    entities.extend(
        FibaroTamperSensor(device)
        for device in controller.one_device_per_physical_device("tamper")
    )
    entities.extend(
        FibaroConnectivitySensor(device)
        for device in controller.one_device_per_physical_device("dead")
        if not device.is_plugin
    )
    entities.extend(
        FibaroFirmwareSensor(device)
        for device in controller.one_device_per_physical_device("firmwareUpdate")
    )

    async_add_entities(entities, True)


def _epoch_to_iso(value: Any) -> str | None:
    """Convert a fibaro epoch timestamp to ISO 8601, None if 0 or invalid."""
    try:
        ts = int(value)
    except (TypeError, ValueError):
        return None
    if ts <= 0:
        return None
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


class FibaroTamperSensor(FibaroEntity, BinarySensorEntity):
    """Tamper (sabotage) state of a Fibaro device."""

    _attr_device_class = BinarySensorDeviceClass.TAMPER
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, fibaro_device: DeviceModel) -> None:
        """Initialize the tamper sensor."""
        super().__init__(fibaro_device)
        self.entity_id = ENTITY_ID_FORMAT.format(f"{self.ha_id}_tamper")
        self._attr_name = "Tamper"
        self._attr_unique_id = f"{fibaro_device.unique_id_str}_tamper"

    @override
    def update(self) -> None:
        """Update the state."""
        super().update()
        value = self.fibaro_device.properties.get("tamper")
        if isinstance(value, str):
            value = value.lower() == "true"
        self._attr_is_on = bool(value)


class FibaroConnectivitySensor(FibaroEntity, BinarySensorEntity):
    """Reachability of a Fibaro device (inverse of the dead flag)."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, fibaro_device: DeviceModel) -> None:
        """Initialize the connectivity sensor."""
        super().__init__(fibaro_device)
        self.entity_id = ENTITY_ID_FORMAT.format(f"{self.ha_id}_connectivity")
        self._attr_name = "Connectivity"
        self._attr_unique_id = f"{fibaro_device.unique_id_str}_connectivity"

    @override
    def update(self) -> None:
        """Update the state. This entity stays available even when dead."""
        self._attr_is_on = not self.fibaro_device.dead
        self._attr_available = True

    @property
    @override
    def extra_state_attributes(self) -> Mapping[str, Any]:
        """Expose the dead reason."""
        attr = dict(super().extra_state_attributes)
        if self.fibaro_device.has_dead_reason:
            attr["dead_reason"] = self.fibaro_device.dead_reason or None
        return attr


class FibaroFirmwareSensor(FibaroEntity, BinarySensorEntity):
    """Firmware update availability reported by the Home Center."""

    _attr_device_class = BinarySensorDeviceClass.UPDATE
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, fibaro_device: DeviceModel) -> None:
        """Initialize the firmware sensor."""
        super().__init__(fibaro_device)
        self.entity_id = ENTITY_ID_FORMAT.format(f"{self.ha_id}_firmware_update")
        self._attr_name = "Firmware update"
        self._attr_unique_id = f"{fibaro_device.unique_id_str}_firmware_update"

    def _info(self) -> dict:
        info = self.fibaro_device.properties.get("firmwareUpdate")
        return info if isinstance(info, dict) else {}

    @override
    def update(self) -> None:
        """Update the state."""
        super().update()
        self._attr_is_on = self._info().get("status") == "Available"

    @property
    @override
    def extra_state_attributes(self) -> Mapping[str, Any]:
        """Expose current / available versions and update progress."""
        info = self._info()
        attr = dict(super().extra_state_attributes)
        attr["status"] = info.get("status")
        attr["installed_version"] = self.fibaro_device.properties.get("zwaveVersion")
        attr["latest_version"] = info.get("updateVersion") or None
        attr["progress"] = info.get("progress")
        return attr


class FibaroBinarySensor(FibaroEntity, BinarySensorEntity):
    """Representation of a Fibaro Binary Sensor."""

    def __init__(self, fibaro_device: DeviceModel) -> None:
        """Initialize the binary_sensor."""
        super().__init__(fibaro_device)
        self.entity_id = ENTITY_ID_FORMAT.format(self.ha_id)
        self._own_extra_state_attributes: Mapping[str, Any] = {}
        self._fibaro_sensor_type = None
        if fibaro_device.type in SENSOR_TYPES:
            self._fibaro_sensor_type = fibaro_device.type
        elif fibaro_device.base_type in SENSOR_TYPES:
            self._fibaro_sensor_type = fibaro_device.base_type
        if self._fibaro_sensor_type:
            self._attr_device_class = cast(
                BinarySensorDeviceClass, SENSOR_TYPES[self._fibaro_sensor_type][2]
            )
            self._attr_icon = SENSOR_TYPES[self._fibaro_sensor_type][1]
        else:
            role = fibaro_device.properties.get("deviceRole")
            if role in ROLE_DEVICE_CLASS:
                self._attr_device_class = ROLE_DEVICE_CLASS[role]

    @property
    @override
    def extra_state_attributes(self) -> Mapping[str, Any]:
        """Return the extra state attributes of the device."""
        attr = {**super().extra_state_attributes, **self._own_extra_state_attributes}
        if "lastBreached" in self.fibaro_device.properties:
            attr["last_breached"] = _epoch_to_iso(
                self.fibaro_device.properties.get("lastBreached")
            )
        return attr

    @override
    def update(self) -> None:
        """Get the latest data and update the state."""
        super().update()
        if self._fibaro_sensor_type == "com.fibaro.accelerometer":
            # Accelerator sensors have values for the three axis x, y and z
            moving_values = self._get_moving_values()
            self._attr_is_on = self._is_moving(moving_values)
            self._own_extra_state_attributes = self._get_xyz_moving(moving_values)
        else:
            self._attr_is_on = self.current_binary_state

    def _get_xyz_moving(self, moving_values: Mapping[str, Any]) -> Mapping[str, Any]:
        """Return x y z values of the accelerator sensor value."""
        attrs = {}
        for axis_name in ("x", "y", "z"):
            attrs[axis_name] = float(moving_values[axis_name])
        return attrs

    def _is_moving(self, moving_values: Mapping[str, Any]) -> bool:
        """Return that a moving is detected when one axis reports a value."""
        for axis_name in ("x", "y", "z"):
            if float(moving_values[axis_name]) != 0:
                return True
        return False

    def _get_moving_values(self) -> Mapping[str, Any]:
        """Get the moving values of the accelerator sensor in a dict."""
        return self.fibaro_device.value.dict_value()
