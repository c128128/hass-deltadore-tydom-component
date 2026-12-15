"""Regression tests for the previously patched local heating zone profile."""

from unittest import IsolatedAsyncioTestCase
from unittest.mock import call

from test_climate_filpilote_detection import _thermostat, entities_module

HVACMode = entities_module.HVACMode
HVACAction = entities_module.HVACAction


def _zone(local_mode="ANTI_FROST", authorization="HEATING", target=7):
    return _thermostat(
        metadata={
            "authorization": {
                "permission": "r",
                "enum_values": ["STOP", "HEATING", "COOLING", "AUTO"],
            },
            "comfortMode": {
                "permission": "w",
                "enum_values": ["STOP", "HEATING", "COOLING"],
            },
            "localMode": {
                "permission": "rw",
                "enum_values": ["NORMAL", "STOP", "ANTI_FROST", "ABSENCE"],
            },
            "thermicLevel": {
                "permission": "rw",
                "enum_values": ["STOP", "ANTI_FROST"],
            },
            "setpoint": {"permission": "rw", "min": 10, "max": 30},
            "heatSetpoint": {"permission": "rw", "min": 10, "max": 30},
            "useMode": {
                "permission": "rw",
                "enum_values": ["SCHED", "OVERRIDE", "MANUAL"],
            },
        },
        data={
            "localMode": local_mode,
            "authorization": authorization,
            "thermicLevel": "ANTI_FROST" if local_mode == "ANTI_FROST" else None,
            "setpoint": target,
            "heatSetpoint": target,
            "temperature": 22,
            "useMode": "SCHED",
        },
    )


class LocalHeatingCompatibilityTests(IsolatedAsyncioTestCase):
    def test_frost_feedback_reports_off_and_actual_frost_target(self):
        for authorization in ("HEATING", "STOP"):
            with self.subTest(authorization=authorization):
                entity, _ = _zone(authorization=authorization)
                self.assertEqual(entity.hvac_mode, HVACMode.OFF)
                self.assertEqual(entity.hvac_action, HVACAction.OFF)
                self.assertEqual(entity.target_temperature, 7)

    def test_normal_feedback_reports_heat_and_retained_target(self):
        entity, _ = _zone(local_mode="NORMAL", target=23)
        self.assertEqual(entity.hvac_mode, HVACMode.HEAT)
        self.assertEqual(entity.target_temperature, 23)

    async def test_heat_off_only_write_local_mode_and_preserve_schedule(self):
        entity, client = _zone()
        self.addCleanup(entity._get_command_tracker().close)
        await entity.async_set_hvac_mode(HVACMode.HEAT)
        await entity.async_set_hvac_mode(HVACMode.OFF)
        self.assertEqual(
            client.put_devices_data.await_args_list,
            [
                call("20", "10", "localMode", "NORMAL"),
                call("20", "10", "localMode", "STOP"),
            ],
        )
        client.put_data.assert_not_called()
        client.put_area_data.assert_not_called()
        client.put_home_hvac_mode.assert_not_called()
        self.assertEqual(entity._device.useMode, "SCHED")
        self.assertEqual(entity._device.setpoint, 7)

    def test_absent_target_is_not_fabricated(self):
        entity, _ = _zone(target=None)
        self.assertEqual(entity.hvac_mode, HVACMode.OFF)
        self.assertIsNone(entity.target_temperature)

    def test_other_profiles_keep_existing_control_paths(self):
        for changed in ("hvacMode", "area", "local_readonly", "thermic_presets"):
            with self.subTest(changed=changed):
                entity, _ = _zone()
                device = entity._device
                if changed == "hvacMode":
                    device._metadata["hvacMode"] = {}
                elif changed == "area":
                    device.area_id = "1"
                elif changed == "local_readonly":
                    device._metadata["localMode"]["permission"] = "r"
                else:
                    device._metadata["thermicLevel"]["enum_values"].append("NO_REGUL")
                self.assertFalse(device.uses_local_heating_mode)
