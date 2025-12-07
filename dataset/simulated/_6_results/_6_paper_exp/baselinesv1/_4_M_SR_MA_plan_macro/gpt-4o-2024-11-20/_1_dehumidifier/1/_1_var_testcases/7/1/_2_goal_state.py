feature_sequence = ['power_on_off', 'adjust_humidity']
changing_variables = ['variable_power_on_off', 'variable_humidity_level']
goal_state = ExtendedSimulator()
# variable_power_on_off
goal_state.variable_power_on_off.set_current_value("on")
# variable_humidity_level
goal_state.variable_humidity_level.set_current_value(60)