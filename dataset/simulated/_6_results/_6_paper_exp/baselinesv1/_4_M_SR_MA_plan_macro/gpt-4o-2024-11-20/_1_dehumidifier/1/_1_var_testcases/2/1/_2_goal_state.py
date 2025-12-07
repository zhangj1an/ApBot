feature_sequence = ['power_on_off', 'mode_selection']
changing_variables = ['variable_power_on_off', 'variable_mode_selection']
goal_state = ExtendedSimulator()
# variable_power_on_off
goal_state.variable_power_on_off.set_current_value("on")
# variable_mode_selection
goal_state.variable_mode_selection.set_current_value("continuous_dehumidification")