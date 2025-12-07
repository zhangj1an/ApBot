feature_sequence = ['adjust_loaf_size', 'adjust_delay_timer', 'start_or_stop_operation', 'adjust_crust_color']
changing_variables = ['variable_loaf_size', 'variable_delay_timer', 'variable_start_running', 'variable_crust_color']
goal_state = ExtendedSimulator()
# variable_cycle
goal_state.variable_cycle.set_current_value("Basic")
# variable_crust_color
goal_state.variable_crust_color.set_current_value("Light")
# variable_loaf_size
goal_state.variable_loaf_size.set_current_value("2.0lb")
# variable_delay_timer
goal_state.variable_delay_timer.set_current_value(120) # The number represents minutes.
# variable_start_running
goal_state.variable_start_running.set_current_value("on")