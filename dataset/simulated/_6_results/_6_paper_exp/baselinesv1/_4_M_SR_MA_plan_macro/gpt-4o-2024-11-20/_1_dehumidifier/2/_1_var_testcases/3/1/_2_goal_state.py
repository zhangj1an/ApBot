feature_sequence = ['set_operating_mode', 'power_on_off']
changing_variables = ['variable_mode', 'variable_power_on_off']
goal_state = ExtendedSimulator()
# variable_power_on_off
goal_state.variable_power_on_off.set_current_value("on")
# variable_mode
goal_state.variable_mode.set_current_value("DRY")