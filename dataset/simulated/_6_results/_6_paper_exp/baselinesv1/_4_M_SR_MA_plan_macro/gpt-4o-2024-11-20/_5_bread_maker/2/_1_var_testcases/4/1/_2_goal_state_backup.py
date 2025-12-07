feature_sequence = []
changing_variables = []
goal_state = ExtendedSimulator()
# variable_menu_index
goal_state.variable_menu_index.set_current_value("1")
# variable_menu_setting
goal_state.variable_menu_setting = goal_state.menu_setting_dict["1"]
goal_state.variable_menu_setting.set_current_value("3:00:00") # The number represents hours, minutes, and seconds.
# variable_loaf_size
goal_state.variable_loaf_size.set_current_value("2LB")
# variable_crust_color
goal_state.variable_crust_color.set_current_value("medium")
# variable_timer_delay
goal_state.variable_timer_delay.set_current_value("05:00:00") # The number represents hours, minutes, and seconds.
# variable_start_running
goal_state.variable_start_running.set_current_value("on")