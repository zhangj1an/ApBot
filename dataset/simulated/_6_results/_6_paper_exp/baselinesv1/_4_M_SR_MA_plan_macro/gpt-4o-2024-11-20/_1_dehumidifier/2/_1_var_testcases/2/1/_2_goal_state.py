feature_sequence = ['power_on_off', 'set_timer']
changing_variables = ['variable_power_on_off', 'variable_timer_setting']
goal_state = ExtendedSimulator()
# variable_power_on_off
goal_state.variable_power_on_off.set_current_value("on")
# variable_timer_setting
goal_state.variable_timer_setting.set_current_value(3) # each number represents an hour.