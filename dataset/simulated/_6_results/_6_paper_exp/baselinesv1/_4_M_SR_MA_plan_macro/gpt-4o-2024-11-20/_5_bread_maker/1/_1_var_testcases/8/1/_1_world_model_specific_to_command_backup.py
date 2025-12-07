# The given code correctly models the relevant appliance features to perform the requested user command.
# The sequence of features needed based on the user manual and the provided code:

# 1. Adjust the menu to "Sweet" using the "adjust_menu" feature.
#    User manual text: "Press the Menu button until your desired program is selected."
#    Relevant feature_list name: "adjust_menu".

# 2. Adjust the crust color to "Light" using the "adjust_crust_color" feature.
#    User manual text: "Use the Color button to select a LIGHT, MEDIUM or DARK color for the crust."
#    Relevant feature_list name: "adjust_crust_color".

# 3. Adjust the loaf size to "2.0LB" using the "adjust_loaf_size" feature.
#    User manual text: "Press this button to select the desired size of the loaf."
#    Relevant feature_list name: "adjust_loaf_size".

# 4. Set the timer to 3 hours (180 minutes) using the "adjust_delay_time" feature.
#    User manual text: "Use this button to delay the start time for your desired program."
#    Relevant feature_list name: "adjust_delay_time".

# 5. Start the bread maker using the "start_stop_bread_maker" feature.
#    User manual text: "To start a program, press the START/STOP button once."
#    Relevant feature_list name: "start_stop_bread_maker".

# Goal variable values to achieve the command:
# - variable_menu_index: "Sweet"
# - variable_crust_color: "Light"
# - variable_loaf_size: "2.0LB"
# - variable_delay_time: 180
# - variable_start_running: "on"

class ExtendedSimulator(Simulator): 
    pass