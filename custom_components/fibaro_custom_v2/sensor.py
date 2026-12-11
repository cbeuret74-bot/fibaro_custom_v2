"""Support for Fibaro sensors."""

from collections.abc import Mapping
from contextlib import suppress
from datetime import datetime, timezone
from typing import Any, override

from .pyfibaro.fibaro_device import DeviceModel

from homeassistant.components.sensor import (
    ENTITY_ID_FORMAT,
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    LIGHT_LUX,
    EntityCategory,
    Platform,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfRatio,
    UnitOfVolume,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import convert

from . import FibaroConfigEntry
from .entity import FibaroEntity

# List of known sensors which represents a fibaro device
MAIN_SENSOR_TYPES: dict[str, SensorEntityDescription] = {
    "com.fibaro.temperatureSensor": SensorEntityDescription(
        key="com.fibaro.temperatureSensor",
        name="Temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    "com.fibaro.smokeSensor": SensorEntityDescription(
        key="com.fibaro.smokeSensor",
        name="Smoke",
        native_unit_of_measurement=UnitOfRatio.PARTS_PER_MILLION,
        icon="mdi:fire",
    ),
    "CO2": SensorEntityDescription(
        key="CO2",
        name="CO2",
        native_unit_of_measurement=UnitOfRatio.PARTS_PER_MILLION,
        device_class=SensorDeviceClass.CO2,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    "com.fibaro.humiditySensor": SensorEntityDescription(
        key="com.fibaro.humiditySensor",
        name="Humidity",
        native_unit_of_measurement=UnitOfRatio.PERCENTAGE,
        device_class=SensorDeviceClass.HUMIDITY,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    "com.fibaro.lightSensor": SensorEntityDescription(
        key="com.fibaro.lightSensor",
        name="Light",
        native_unit_of_measurement=LIGHT_LUX,
        device_class=SensorDeviceClass.ILLUMINANCE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    "com.fibaro.energyMeter": SensorEntityDescription(
        key="com.fibaro.energyMeter",
        name="Energy",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    "com.fibaro.waterMeter": SensorEntityDescription(
        key="com.fibaro.waterMeter",
        name="Water",
        native_unit_of_measurement=UnitOfVolume.LITERS,
        device_class=SensorDeviceClass.WATER,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
}

# List of additional sensors which are created based on a property
# The key is the property name
ADDITIONAL_SENSOR_TYPES: tuple[SensorEntityDescription, ...] = (
    SensorEntityDescription(
        key="energy",
        name="Energy",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="power",
        name="Power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)

FIBARO_TO_HASS_UNIT: dict[str, str] = {
    "L": UnitOfVolume.LITERS,
    "lux": LIGHT_LUX,
    "C": UnitOfTemperature.CELSIUS,
    "F": UnitOfTemperature.FAHRENHEIT,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FibaroConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Fibaro controller devices."""

    controller = entry.runtime_data
    entities: list[SensorEntity] = [
        FibaroSensor(device, MAIN_SENSOR_TYPES.get(device.type))
        for device in controller.fibaro_devices[Platform.SENSOR]
        # Some sensor devices do not have a value but report power or energy.
        # These sensors are added to the sensor list but need to be excluded
        # here as the FibaroSensor expects a value. One example is the
        # Qubino 3 phase power meter.
        if device.value.has_value
    ]

    entities.extend(
        FibaroAdditionalSensor(device, entity_description)
        for platform in (
            Platform.BINARY_SENSOR,
            Platform.CLIMATE,
            Platform.COVER,
            Platform.LIGHT,
            Platform.LOCK,
            Platform.SENSOR,
            Platform.SWITCH,
        )
        for device in controller.fibaro_devices[platform]
        for entity_description in ADDITIONAL_SENSOR_TYPES
        if entity_description.key in device.properties
    )

    # Battery sensors: one per fibaro device which reports a batteryLevel.
    # The battery is usually reported by the master (parent) device which has
    # no entity of its own, so we scan all devices, not only the mapped ones.
    entities.extend(
        FibaroBatterySensor(device)
        for device in controller.one_device_per_physical_device("batteryLevel")
    )

    # Last communication timestamp, one per battery powered physical device.
    # A sleeping device which stopped waking up never reports "dead" nor a
    # low battery, the only symptom is silence.
    entities.extend(
        FibaroLastSeenSensor(group)
        for group in controller.physical_device_groups()
        if any(device.has_battery_level for device in group)
    )

    async_add_entities(entities, True)


class FibaroLastSeenSensor(FibaroEntity, RestoreEntity, SensorEntity):
    """Timestamp of the last message received for a physical device."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, group: list[DeviceModel]) -> None:
        """Initialize with the list of endpoints of the physical device."""
        super().__init__(group[0])
        self._group = group
        self.entity_id = ENTITY_ID_FORMAT.format(f"{self.ha_id}_last_seen")
        self._attr_name = "Last seen"
        self._attr_unique_id = f"{group[0].unique_id_str}_last_seen"
        self._restored: int | None = None

    @override
    async def async_added_to_hass(self) -> None:
        """Restore the previous value and listen to every endpoint."""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state and last_state.state not in ("unknown", "unavailable"):
            with suppress(ValueError):
                self._restored = int(
                    datetime.fromisoformat(last_state.state).timestamp()
                )
        # the base class already registered group[0]
        for device in self._group[1:]:
            self.async_on_remove(
                self.controller.register(device.fibaro_id, self._update_callback)
            )
        self.update()
        self.async_write_ha_state()

    @override
    def update(self) -> None:
        """Take the most recent timestamp known for the physical device."""
        candidates = [d.last_seen for d in self._group if d.last_seen]
        if self._restored:
            candidates.append(self._restored)
        if candidates:
            self._attr_native_value = datetime.fromtimestamp(
                max(candidates), tz=timezone.utc
            )
        self._attr_available = True

    @property
    @override
    def extra_state_attributes(self) -> Mapping[str, Any]:
        """Expose the endpoints and the HC wake up interval."""
        attr = dict(super().extra_state_attributes)
        attr["endpoints"] = [d.fibaro_id for d in self._group]
        wake = self._group[0].properties.get("wakeUpTime")
        with suppress(TypeError, ValueError):
            attr["wake_up_interval_s"] = int(wake)
        return attr


BATTERY_SENSOR_DESCRIPTION = SensorEntityDescription(
    key="battery",
    name="Battery",
    native_unit_of_measurement=UnitOfRatio.PERCENTAGE,
    device_class=SensorDeviceClass.BATTERY,
    state_class=SensorStateClass.MEASUREMENT,
    entity_category=EntityCategory.DIAGNOSTIC,
)


class FibaroBatterySensor(FibaroEntity, SensorEntity):
    """Battery level of a Fibaro device, exposed as a dedicated sensor."""

    def __init__(self, fibaro_device: DeviceModel) -> None:
        """Initialize the battery sensor."""
        super().__init__(fibaro_device)
        self.entity_description = BATTERY_SENSOR_DESCRIPTION
        self.entity_id = ENTITY_ID_FORMAT.format(f"{self.ha_id}_battery")
        self._attr_name = BATTERY_SENSOR_DESCRIPTION.name
        self._attr_unique_id = f"{fibaro_device.unique_id_str}_battery"

    @override
    def update(self) -> None:
        """Update the state."""
        super().update()
        with suppress(KeyError, ValueError, TypeError):
            self._attr_native_value = self.fibaro_device.battery_level

    @property
    @override
    def extra_state_attributes(self) -> Mapping[str, Any]:
        """Expose the raw value (255 = low battery flag on Z-Wave)."""
        attr = dict(super().extra_state_attributes)
        with suppress(KeyError, ValueError, TypeError):
            attr["raw_battery_level"] = int(
                self.fibaro_device.properties.get("batteryLevel")
            )
        return attr


class FibaroSensor(FibaroEntity, SensorEntity):
    """Representation of a Fibaro Sensor."""

    def __init__(
        self,
        fibaro_device: DeviceModel,
        entity_description: SensorEntityDescription | None,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(fibaro_device)
        if entity_description is not None:
            self.entity_description = entity_description
        self.entity_id = ENTITY_ID_FORMAT.format(self.ha_id)

        # Map unit if it was not defined in the entity description
        # or there is no entity description at all
        with suppress(KeyError, ValueError):
            if not self.native_unit_of_measurement:
                self._attr_native_unit_of_measurement = FIBARO_TO_HASS_UNIT.get(
                    fibaro_device.unit, fibaro_device.unit
                )

    @override
    def update(self) -> None:
        """Update the state."""
        super().update()
        with suppress(TypeError):
            self._attr_native_value = self.fibaro_device.value.float_value()


class FibaroAdditionalSensor(FibaroEntity, SensorEntity):
    """Representation of a Fibaro Additional Sensor."""

    def __init__(
        self, fibaro_device: DeviceModel, entity_description: SensorEntityDescription
    ) -> None:
        """Initialize the sensor."""
        super().__init__(fibaro_device)
        self.entity_description = entity_description

        # To differentiate additional sensors from main sensors they need
        # to get different names and ids
        self.entity_id = ENTITY_ID_FORMAT.format(
            f"{self.ha_id}_{entity_description.key}"
        )
        self._attr_name = entity_description.name
        self._attr_unique_id = f"{fibaro_device.unique_id_str}_{entity_description.key}"

    @override
    def update(self) -> None:
        """Update the state."""
        super().update()
        with suppress(KeyError, ValueError):
            self._attr_native_value = convert(
                self.fibaro_device.properties[self.entity_description.key],
                float,
            )
