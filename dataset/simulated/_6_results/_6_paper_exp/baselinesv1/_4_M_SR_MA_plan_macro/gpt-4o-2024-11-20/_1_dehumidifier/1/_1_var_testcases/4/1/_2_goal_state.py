feature_sequence = ['power_on_off', 'adjust_anion_function']
changing_variables = ['variable_power_on_off', 'variable_anion_function']
goal_state = ExtendedSimulator()
# variable_power_on_off
goal_state.variable_power_on_off.set_current_value("on")
# variable_anion_function
goal_state.variable_anion_function.set_current_value("on")