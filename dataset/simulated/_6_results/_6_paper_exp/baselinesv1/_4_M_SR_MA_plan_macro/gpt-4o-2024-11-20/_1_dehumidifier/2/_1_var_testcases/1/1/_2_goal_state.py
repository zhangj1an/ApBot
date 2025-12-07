feature_sequence = ['power_on_off']
changing_variables = ['variable_power_on_off']
goal_state = ExtendedSimulator()
# variable_power_on_off
goal_state.variable_power_on_off.set_current_value("on")
# variable_fan_speed
goal_state.variable_fan_speed.set_current_value("HIGH")