# The current code accurately models the bread maker features relevant to the given user command:
# 1. Set the cycle to 'Basic'.
#    - Raw user manual text: "Press CYCLE button until desired program number appears on the digital display."
#    - Feature: "select_cycle"
# 2. Choose 'Light' crust color.
#    - Raw user manual text: "Press CRUST button to move the arrow to desired setting: Light, Medium, or Dark crust."
#    - Feature: "adjust_crust_color"
# 3. Choose loaf size '2-lb'.
#    - Raw user manual text: "Press the LOAF SIZE button to move the arrow to 1.5- or 2-lb. loaf size."
#    - Feature: "adjust_loaf_size"
# 4. Set the delay timer to 2 hours.
#    - Raw user manual text: "Use the Delay Timer feature to start the breadmaker at a later time. Press the + and – buttons to increase the cycle time shown on the display."
#    - Feature: "adjust_delay_timer"
# 5. Start the bread maker.
#    - Raw user manual text: "Press START/STOP. The digital display will show the time remaining in the cycle."
#    - Feature: "start_or_stop_operation"

# Goal variable values to achieve the command:
# 1. Set "variable_cycle" to "Basic".
# 2. Set "variable_crust_color" to "Light".
# 3. Set "variable_loaf_size" to "2.0lb".
# 4. Set "variable_delay_timer" to 120 (2 hours in minutes).
# 5. Set "variable_start_running" to "on".

class ExtendedSimulator(Simulator):
    pass