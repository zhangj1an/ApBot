feature_sequence = ['power_on_off', 'internal_drying_process']
changing_variables = ['variable_power_on_off', 'variable_internal_drying']
goal_state = ExtendedSimulator()
# variable_power_on_off
goal_state.variable_power_on_off.set_current_value("on")
# variable_internal_drying
goal_state.variable_internal_drying.set_current_value("on")