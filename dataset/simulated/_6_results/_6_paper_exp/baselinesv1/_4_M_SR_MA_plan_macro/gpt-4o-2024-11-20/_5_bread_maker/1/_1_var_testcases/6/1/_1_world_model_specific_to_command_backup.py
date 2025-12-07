# The current code correctly models the relevant appliance features to achieve the user command.
# 
# Sequence of features needed:
# 
# 1. "adjust_menu" to set the menu to "Sandwich".
# 2. "adjust_loaf_size" to set the loaf size to "1.5LB".
# 3. "adjust_delay_time" to set the delay timer to 6 hours.
# 4. "start_stop_bread_maker" to start the bread maker.
#
# Relevant raw user manual text:
# 
# **MENU**
# The Menu button is used to select a program. Each time it is pressed, the program will vary. Press the button repeatedly to cycle through the 12 programs on the LCD display. Select your desired program.
#
# **LOAF SIZE**
# Press this button to select the desired size of the loaf. Please note the total operation time may vary among loaf sizes. This button is not applicable for the Quick, Dough, Jam, Cake, or Bake programs.
#
# **DELAY FUNCTION**
# Use this button to delay the start time for your desired program. Begin by determining when freshly baked loaf of bread is desired, then press the “+” and “–” buttons to set the required time in 10-minute increments. Please note: Maximum delay time is 13 hours.
#
# **START/STOP**
# To start a program, press the START/STOP button once. A short beep will be heard, and the two dots on the LCD screen will begin to flash, the working light will illuminate, and the program will start.
#
# Relevant feature_list names in the given code:
# - "adjust_menu"
# - "adjust_loaf_size"
# - "adjust_delay_time"
# - "start_stop_bread_maker"
#
# Goal variable values to achieve this command:
# - Set `variable_menu_index` to "Sandwich".
# - Set `variable_loaf_size` to "1.5LB".
# - Set `variable_delay_time` to 360 (6 hours in minutes).
# - Set `variable_start_running` to "on".

class ExtendedSimulator(Simulator): 
    pass