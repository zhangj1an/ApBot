# Upon evaluating the user manual and the given code, the code models the features relevant for the command correctly.
# See the sequence of features needed, the relevant user manual text, and the feature_list for the command below.

# Sequence of Features:
# 1. Use "set_menu_and_setting" to set the menu to Fastbake II (menu index "7").
# 2. Use "adjust_crust_color" to set the crust to "medium".
# 3. Use "adjust_loaf_size" to set the bread size to "2LB".
# 4. Use "adjust_timer_delay" to set the timer delay to "1:00:00".
# 5. Use "start_stop_operation" to start the bread maker.

# Relevant Raw User Manual Text:
# - "Menu button: For choosing the bread making program from the list 1 to 12."
# - "Colour button: For selecting crust colour from light, medium or dark (certain programs only)."
# - "Loaf size button: For selecting small (1.5lb) or large (2lb) loaf size (certain programs only)."
# - "Timer delay buttons: Use to delay the start of bread making (all programs except Fastbake)."
# - "Press Start to start for approx 1 second, a beep sounds and the colon (:) flashes and the program starts."

# Feature_List Names:
# - "set_menu_and_setting"
# - "adjust_crust_color"
# - "adjust_loaf_size"
# - "adjust_timer_delay"
# - "start_stop_operation"

# Goal Variable Values to Achieve:
# 1. variable_menu_index = "7" (Fastbake II)
# 2. variable_crust_color = "medium"
# 3. variable_loaf_size = "2LB"
# 4. variable_timer_delay = "1:00:00"
# 5. variable_start_running = "on"

class ExtendedSimulator(Simulator): 
    pass