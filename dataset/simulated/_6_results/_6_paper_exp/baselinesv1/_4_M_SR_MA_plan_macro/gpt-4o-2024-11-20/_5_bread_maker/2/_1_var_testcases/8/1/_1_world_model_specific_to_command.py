# The user command requires setting the bread maker to bake a small, dark-crust sandwich bread with the sandwich menu, with a 2-hour timer delay, and then starting the bread maker.

# The steps to achieve the command as per the user manual and code are:
# 1. Select the sandwich bread menu.
# 2. Adjust the crust color to dark.
# 3. Adjust the loaf size to small.
# 4. Set the timer delay to 2 hours.
# 5. Start the bread maker.

# The feature_list names corresponding to these steps in the given code:
# - "set_menu_and_setting"
# - "adjust_crust_color"
# - "adjust_loaf_size"
# - "adjust_timer_delay"
# - "start_stop_operation"

# Relevant user manual text:
# - "For choosing the breadmaking program from the list 1 to 12 (menu)."
# - "For selecting crust colour from light, medium or dark (certain programs only)."
# - "For selecting small (1.5lb) or large (2lb) loaf size (certain programs only)."
# - "Use to delay the start of bread making (all programs except Fastbake)."
# - "Press Start to begin the program."

# Goal variable values:
# - variable_menu_index: "11" (Sandwich menu)
# - variable_menu_setting: Assign based on menu_index (variable_menu_setting_11)
# - variable_crust_color: "dark"
# - variable_loaf_size: "1.5LB" (small)
# - variable_timer_delay: "02:00:00"
# - variable_start_running: "on"

class ExtendedSimulator(Simulator): 
    pass