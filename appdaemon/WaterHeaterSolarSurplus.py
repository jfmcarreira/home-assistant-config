import hassapi as hass


class WaterHeaterSolarSurplus(hass.Hass):
    def initialize(self):
        self.pwm_entity = self.args.get("pwm_entity")
        self.grid_sensor = self.args.get("grid_sensor")
        self.battery_sensor = self.args.get("battery_sensor")
        self.enable_entity = self.args.get("enable_entity")
        self.heater_power_w = float(self.args.get("heater_power_w", 2300))

        if not all((self.pwm_entity, self.grid_sensor,
                    self.battery_sensor, self.enable_entity)):
            raise ValueError("Configure pwm_entity, grid_sensor, battery_sensor and enable_entity")
        if not 0 < self.heater_power_w < float("inf"):
            raise ValueError("heater_power_w must be finite and greater than zero")

        self.run_every(self.update_pwm, "now+10", 10)

    def update_pwm(self, kwargs):
        if self.get_state(self.enable_entity) != "on":
            return

        current_pwm = self.read_number(self.pwm_entity)
        grid_w = self.read_number(self.grid_sensor)
        battery_w = self.read_number(self.battery_sensor)

        if (current_pwm is None or grid_w is None or battery_w is None
                or not 0 <= current_pwm <= 100):
            self.log("Invalid PWM/grid/battery reading; requesting 0% PWM",
                     level="WARNING")
            self.set_pwm(0)
            return

        # Positive grid power is import; positive battery power is discharge.
        discharge_w = max(0.0, battery_w)
        target_pwm = current_pwm - 100.0 * (grid_w + discharge_w) / self.heater_power_w

        # Clamp and round down to the entity's 1% step.
        self.set_pwm(int(max(0.0, min(100.0, target_pwm))))

    def read_number(self, entity_id):
        try:
            value = float(self.get_state(entity_id))
        except (TypeError, ValueError):
            return None
        return value if float("-inf") < value < float("inf") else None

    def set_pwm(self, value):
        # Recheck immediately before writing; disabled means no changes.
        if self.get_state(self.enable_entity) != "on":
            return
        if self.read_number(self.pwm_entity) == value:
            return
        self.call_service("number/set_value", entity_id=self.pwm_entity, value=value)
