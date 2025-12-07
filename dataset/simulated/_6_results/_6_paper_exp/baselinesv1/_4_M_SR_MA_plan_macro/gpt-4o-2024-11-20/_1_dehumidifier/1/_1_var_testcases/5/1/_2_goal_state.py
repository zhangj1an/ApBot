feature_sequence = ['power_on_off', 'adjust_air_swing']
changing_variables = ['variable_power_on_off', 'variable_air_swing']
goal_state = ExtendedSimulator()
# variable_power_on_off
goal_state.variable_power_on_off.set_current_value("on")
# variable_air_swing
goal_state.variable_air_swing.set_current_value("on")