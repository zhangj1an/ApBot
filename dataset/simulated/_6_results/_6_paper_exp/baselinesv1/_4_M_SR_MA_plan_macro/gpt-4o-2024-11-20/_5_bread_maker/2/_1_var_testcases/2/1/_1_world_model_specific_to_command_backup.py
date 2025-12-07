# The current code accurately models the functionality described in the user manual for the given user command. 
# Sequence of features needed to achieve this command is:
# 1. "set_menu_and_setting": Set the menu to "Wholewheat" (menu index 3).
# 2. "adjust_crust_color": Adjust the crust color to "dark".
# 3. "adjust_loaf_size": Adjust the loaf size to "1.5LB" (small).
# 4. "adjust_timer_delay": Set the timer delay to "2:00:00".
# 5. "start_stop_operation": Start the breadmaker.

# Relevant user manual text:
# - **Menu selection**: "For the baking of bread containing significant amounts of wholewheat. This setting has longer preheat time to allow the grain to soak up the water and expand."
# - **Crust color selection**: "For selecting crust color from light, medium, or dark (certain programs only)."
# - **Loaf size selection**: "For selecting small (1.5lb) or large (2lb) loaf size (certain programs only)."
# - **Timer delay**: "Use to delay the start of bread making. A maximum of 13 hours can be set."
# - **Start operation**: "Press to start for approx. 1 second, a beep sounds, and the colon (:) flashes and the program starts."

# Feature list in the given code:
# - "set_menu_and_setting" for setting the menu index and menu-specific settings.
# - "adjust_crust_color" for selecting the crust color.
# - "adjust_loaf_size" for selecting the loaf size.
# - "adjust_timer_delay" for setting the delay timer.
# - "start_stop_operation" to start or stop the breadmaker.

# Goal variable values:
# - `variable_menu_index`: "3" (Wholewheat menu).
# - `variable_menu_setting`: Corresponding to Wholewheat menu with "3:40:00" or "3:32:00".
# - `variable_crust_color`: "dark".
# - `variable_loaf_size`: "1.5LB".
# - `variable_timer_delay`: "2:00:00".
# - `variable_start_running`: "on".

class ExtendedSimulator(Simulator): 
    pass