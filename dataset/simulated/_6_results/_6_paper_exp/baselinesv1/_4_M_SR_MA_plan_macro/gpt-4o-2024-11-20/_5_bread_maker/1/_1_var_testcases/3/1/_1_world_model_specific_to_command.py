# User command breakdown to check against the user manual and current code:
# Command: Bake a whole wheat bread with a light crust, loaf size is 1.5lb, set the delay timer to 4 hours from now, and start the bread maker.

# Relevant extracted texts from the user manual:
# **MENU**: "The Menu button is used to select a program. Each time it is pressed, the program will vary."
# Programs include Whole Wheat.
# **COLOR**: "Use the Color button to select a LIGHT, MEDIUM or DARK color for the crust."
# **LOAF SIZE**: Press button to select loaf sizes: "1.5LB" or "2.0LB."
# **DELAY FUNCTION**: "Use this button to delay the start time for your desired program."
# Example describes setting time using "+" or "-" buttons in 10-minute increments.

# The current code correctly models these features and has variables and actions to adjust menu (`variable_menu_index`), crust color (`variable_crust_color`), loaf size (`variable_loaf_size`), delay time (`variable_delay_time`), and start/stop bread maker (`variable_start_running`). 

# Sequence of features in the current code:
# 1. Set menu to "Whole Wheat" using "adjust_menu" feature.
# 2. Set crust color to "Light" using "adjust_crust_color" feature.
# 3. Set loaf size to "1.5LB" using "adjust_loaf_size" feature.
# 4. Adjust delay time to 240 minutes (4 hours) using "adjust_delay_time" feature.
# 5. Start the bread maker using "start_stop_bread_maker" feature.

# Feature list names in the provided code:
# `adjust_menu`, `adjust_crust_color`, `adjust_loaf_size`, `adjust_delay_time`, `start_stop_bread_maker`

# Goal variable values to achieve this command:
# variable_menu_index = "Whole Wheat"
# variable_crust_color = "Light"
# variable_loaf_size = "1.5LB"
# variable_delay_time = 240
# variable_start_running = "on"

class ExtendedSimulator(Simulator):
    pass