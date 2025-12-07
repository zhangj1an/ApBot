feature_sequence = ['set_operating_mode', 'power_on_off']
changing_variables = ['variable_mode', 'variable_power_on_off']
goal_state = ExtendedSimulator()
# variable_power_on_off
goal_state.variable_power_on_off.set_current_value("on")
# variable_mode
# variable_mode
goal_state.variable_mode = DiscreteVariable(value_range=["COOL", "FAN", "DRY", "SMART"], current_value="COOL")
goal_state.variable_mode.set_current_value("DRY")