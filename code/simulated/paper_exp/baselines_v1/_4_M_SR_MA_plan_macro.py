import os
import sys
import json
import textwrap
import copy 
import re
import itertools

if "OPENAI_API_KEY" not in os.environ or not os.environ["OPENAI_API_KEY"]:
    # API key should be set via environment variable
    print("Warning: OPENAI_API_KEY not set in environment")

import shutil
code_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../.."))
if os.path.exists(code_dir):
    sys.path.insert(0, code_dir)
    original_path = os.path.expanduser("~/TextToActions/code")
if os.path.exists(original_path):
    sys.path.append(original_path)
from simulated.utils.load_string_from_file import load_string_from_file, load_string_from_files
from simulated.utils.extract_python_code import extract_python_code
from simulated.utils.extract_list_from_file import extract_list_from_file
from simulated.utils.create_or_replace_path import create_or_replace_path
from simulated.utils.task.derive_variable_definition import analyze_continuous_sequence, analyze_discrete_sequence
from simulated.utils.task.generate_score import generate_score
from simulated.utils.task.interact_with_simulator import interact_with_appliance_simulator, compress_planning_result, execute_action
from simulated.utils.task.matches_run_action_format import matches_run_action_format
from foundation_models.gpt_4o_model import GPT4O
from simulated.utils.task.propose_actions import propose_action
from simulated.utils.task.propose_variables import extract_control_panel_labels, define_variables
from simulated.utils.task.propose_feature_list import define_feature_list
from simulated.utils.task.propose_world_model_agnostic_to_command import define_world_model 
from simulated.utils.task.propose_world_model_specific_to_command import generate_world_model_specific_to_command
from simulated.utils.task.replace_placeholder_in_filepaths import replace_placeholder_in_filepaths
from simulated.utils.task.propose_goal_state import generate_goal_state
from simulated.utils.task.prepare_simulator import prepare_oracle_simulator, prepare_generated_simulator, load_oracle_generated_and_goal_simulator, load_generated_code
from simulated.utils.task.check_state_reached import check_state_reached
from simulated.utils.task.interact_with_simulator import revert_to_previous_state, obtain_debug_record
from simulated.utils.task.calibrate_current_value import calibrate_current_value
from simulated.utils.task.generate_updated_goal import generate_updated_goal
from simulated.utils.task.check_reasoning_file_existance import check_reasoning_file_existance
import contextlib
import io
import traceback
import warnings


def generate_goal_state_without_feature_sequence(gpt_model_type, prompt_filepath, template_code_filepaths, generated_code_filepaths, command_text, user_manual_filepath, consolidated_code_filepath):
    """
    Generate goal state with target values only, without feature_sequence.
    This is done by GPT, but we modify the prompt to skip feature_sequence generation.
    """
    model = GPT4O()
    prompt = load_string_from_file(prompt_filepath)
    if consolidated_code_filepath != "":
        code_content = load_string_from_files(template_code_filepaths + generated_code_filepaths + [consolidated_code_filepath]) 
    else:
        code_content = load_string_from_files(template_code_filepaths + generated_code_filepaths)
    user_manual_text = load_string_from_file(user_manual_filepath)
    
    # Modify prompt to only generate goal state values, not feature_sequence
    # We'll extract the part that asks for goal state values only
    prompt = prompt.replace("yyyyy", code_content)
    prompt = prompt.replace("zzzzz", command_text) 
    prompt = prompt.replace("xxxxx", user_manual_text)
    
    # Add instruction to skip feature_sequence and only generate goal state values
    prompt += "\n\nIMPORTANT: Do NOT generate feature_sequence or changing_variables. Only generate the goal_state with target values set. The feature_sequence will be determined by planning later."
    
    with open("temp_prompt.txt", "w") as f:
        f.write(prompt)
    
    error_msg = ""
    previous_response = ""
    trials = 5
    for i in range(trials):
        print("attempt: ", i)
        updated_prompt = prompt + "\n" + f"Previously, your generated code is as follows. {previous_response}\n Please make sure your code does not have the following errors: {error_msg}\n " 
        goal_state_code = model.chat_with_text(updated_prompt, temperature = 0, top_p=1, gpt_model_type= gpt_model_type)
        goal_state_code = extract_python_code(goal_state_code)

        goal_state_code = textwrap.dedent(goal_state_code)
        print("generated goal state code (without feature_sequence): ", goal_state_code)
        goal_state_code_list = goal_state_code.splitlines()
        try:
            for j in range(len(goal_state_code_list)):
                all_code = code_content + "\n" + "\n".join(goal_state_code_list[:j+1])
                with open("test.py", "w") as f:
                    f.write(all_code)
                
                with warnings.catch_warnings(record=True) as w:
                    warnings.simplefilter("always") 
                    exec(all_code, globals())  # Execute the code
                    if w:
                        problematic_code = goal_state_code_list[j]
                        warning_message = w[0].message
                        error_message = f"Error occurred during execution of this code: \n{problematic_code}\n. The warning message is: {warning_message}."
                        print("code has error!!")
                        raise RuntimeError(error_message)
                
            all_code = code_content + "\n" + goal_state_code
            with open("test.py", "w") as f:
                f.write(all_code)
            stdout_capture = io.StringIO()
            stderr_capture = io.StringIO()
            with contextlib.redirect_stdout(stdout_capture), contextlib.redirect_stderr(stderr_capture):
                exec(all_code, globals())  # Execute the code

            # Retrieve goal_state from globals
            goal_state = globals().get('goal_state', None)
            feature_list = globals().get('feature_list', None)
            
            if goal_state is None:
                raise ValueError("goal_state not found in the global scope.")
            
            if feature_list is None:
                raise ValueError("feature_list not found in the global scope.")
            
            # Extract changing_variables from goal_state
            changing_variables = []
            pattern = r"goal_state\.(variable_[a-zA-Z0-9_]+)\."
            matches = re.findall(pattern, goal_state_code)
            changing_variables = list(set(matches))
            
            print("Extracted changing_variables: ", changing_variables)
            return goal_state_code, changing_variables, feature_list
            
        except Exception as e:
            error_msg = "Error occurred during execution: "+ str(e) + ". This might be because you referred to non-existent variables."
            print(f"Error occurred during execution: {error_msg}. ")
            previous_response = goal_state_code
        print("finishing one round of test...")
    
    return None, None, None


def prepare_temp_goal_code(goal_state_code, goal_state_simulator, variable_name, goal_value):
    """
    Prepare temporary goal code file for GPT checking (read-only, no model updates).
    Returns True if successful, False otherwise.
    """
    try:
        if goal_state_code:
            with open("temp_goal.py", "w") as f:
                f.write(goal_state_code)
        else:
            # Create minimal goal state code (read-only)
            goal_var = goal_state_simulator.get_variable_by_name(variable_name)
            if goal_var is not None:
                var_type = type(goal_var).__name__
                if var_type == "DiscreteVariable":
                    goal_code_content = f"from simulated.samples._1_variables import DiscreteVariable\nvariable_{variable_name} = DiscreteVariable(value_range={goal_var.value_range}, current_value='{goal_value}')\ngoal_state = type('Simulator', (), {{'{variable_name}': variable_{variable_name}}})()"
                else:
                    goal_code_content = f"from simulated.samples._1_variables import ContinuousVariable\nvariable_{variable_name} = ContinuousVariable(value_ranges_steps={goal_var.value_ranges_steps}, current_value={goal_value})\ngoal_state = type('Simulator', (), {{'{variable_name}': variable_{variable_name}}})()"
                with open("temp_goal.py", "w") as f:
                    f.write(goal_code_content)
        return True
    except Exception as e:
        return False


def check_goal_reached_with_gpt(simulator_feedback, variable_name, goal_value, goal_state_simulator, 
                                 gpt_model_type, prompt_filepaths, template_code_filepaths, 
                                 generated_code_filepaths, command_string, goal_state_code, verbose=False):
    """
    Check if goal is reached using GPT for semantic matching (read-only, no model updates).
    Returns: (goal_reached, reason) or (None, None) if GPT check not available/failed
    """
    if not (gpt_model_type and prompt_filepaths and template_code_filepaths and generated_code_filepaths):
        return None, None
    
    try:
        # Prepare temporary goal code
        if not prepare_temp_goal_code(goal_state_code, goal_state_simulator, variable_name, goal_value):
            return None, None
        
        goal_state_string = f"We want to have the variable: {variable_name} to have a value of {goal_value}."
        reached_goal, reason = check_state_reached(
            gpt_model_type, 
            prompt_filepaths.get("decide_mismatch", ""), 
            template_code_filepaths[1:] + generated_code_filepaths, 
            prompt_filepaths.get("distill_feedback", ""), 
            goal_state_string, 
            simulator_feedback, 
            command_string, 
            verbose=verbose
        )
        return reached_goal, reason
    except Exception as e:
        if verbose:
            print(f"  Note: GPT semantic check failed ({e}), using string comparison as fallback")
        return None, None


def try_repeated_button_presses(test_exec_simulator, primary_action, variable_name, goal_value, goal_variable,
                                goal_state_simulator, max_trials, planning_result_length, seen_values,
                                gpt_model_type, prompt_filepaths, template_code_filepaths, 
                                generated_code_filepaths, command_string, goal_state_code, verbose=False):
    """
    Try repeated button presses to reach goal value.
    Returns: (goal_reached, value_repeating, failure_reason, final_simulator)
    """
    goal_reached = False
    value_repeating = False
    failure_reason = None
    
    if not primary_action:
        return goal_reached, value_repeating, failure_reason, test_exec_simulator
    
    for trial in range(planning_result_length, max_trials):
        # Get value before action to detect if action actually executed
        var_before_trial = test_exec_simulator.get_variable_by_name(variable_name)
        value_before_trial = str(var_before_trial.get_current_value()) if var_before_trial is not None else None
        
        # Execute action using run_action(action_name, execution_times) format
        test_exec_simulator.run_action(primary_action, 1)
        
        # Get simulator feedback after action
        simulator_feedback = str(test_exec_simulator)
        
        var_after_trial = test_exec_simulator.get_variable_by_name(variable_name)
        if var_after_trial is not None:
            current_val = str(var_after_trial.get_current_value())
            
            # Check if value changed - if not, action didn't execute (e.g., power is off)
            if value_before_trial is not None and current_val == value_before_trial and current_val != goal_value:
                # Value didn't change and we're not at goal - action likely didn't execute
                if "power is off" in simulator_feedback.lower() or "child lock" in simulator_feedback.lower():
                    failure_reason = f"Action {primary_action} did not execute: {simulator_feedback}"
                    value_repeating = True
                    break
            
            seen_values.append(current_val)
            
            # Check if we reached the goal using GPT for semantic matching
            reached_goal_gpt, reason_gpt = check_goal_reached_with_gpt(
                simulator_feedback, variable_name, goal_value, goal_state_simulator,
                gpt_model_type, prompt_filepaths, template_code_filepaths,
                generated_code_filepaths, command_string, goal_state_code, verbose
            )
            
            if reached_goal_gpt:
                goal_reached = True
                print(f"  ✓ Reached goal value {goal_value} for {variable_name} after {trial + 1} trials (GPT confirmed semantic match)")
                break
            
            # Fallback to simple string comparison if GPT not available or failed
            if reached_goal_gpt is None and current_val == goal_value:
                goal_reached = True
                print(f"  ✓ Reached goal value {goal_value} for {variable_name} after {trial + 1} trials")
                break
            
            # Validate feedback using simple validation (NO model updates)
            is_valid, should_continue, validation_failure = validate_feedback_for_feature_sequence(
                simulator_feedback, variable_name, goal_value, goal_variable, seen_values, verbose=verbose
            )
            
            if not is_valid:
                # Feedback doesn't mention expected variable - action not effective
                failure_reason = validation_failure
                value_repeating = True
                break
            
            if not should_continue:
                # Value repetition detected
                failure_reason = validation_failure
                value_repeating = True
                break
            
            # If should_continue is True, continue pressing (same type, different value)
        else:
            # If we can't get variable, validate feedback anyway
            is_valid, should_continue, validation_failure = validate_feedback_for_feature_sequence(
                simulator_feedback, variable_name, goal_value, goal_variable, seen_values, verbose=verbose
            )
            if not is_valid or not should_continue:
                failure_reason = validation_failure
                value_repeating = True
                break
    
    return goal_reached, value_repeating, failure_reason, test_exec_simulator


def check_final_state_reached(test_simulator, variable_name, goal_value, goal_state_simulator, seen_values,
                              max_trials, feature_name, value_before, gpt_model_type, prompt_filepaths,
                              template_code_filepaths, generated_code_filepaths, command_string, 
                              goal_state_code, verbose=False):
    """
    Check if final state reached the goal (with GPT semantic matching).
    Returns: (goal_reached, correctly_set)
    """
    var_after = test_simulator.get_variable_by_name(variable_name)
    simulator_feedback_final = str(test_simulator)
    
    if var_after is not None:
        value_after = str(var_after.get_current_value())
        
        # Try GPT semantic matching first
        reached_goal_gpt, reason_gpt = check_goal_reached_with_gpt(
            simulator_feedback_final, variable_name, goal_value, goal_state_simulator,
            gpt_model_type, prompt_filepaths, template_code_filepaths,
            generated_code_filepaths, command_string, goal_state_code, verbose
        )
        
        if reached_goal_gpt:
            print(f"  ✓ Set {variable_name} to goal value {goal_value} using feature {feature_name} (GPT confirmed semantic match, was {value_before})")
            return True, True
        
        # Fallback to string comparison
        if value_after == goal_value:
            print(f"  ✓ Set {variable_name} to goal value {goal_value} using feature {feature_name} (was {value_before})")
            return True, True
        else:
            print(f"  ✗ Feature {feature_name} set {variable_name} to {value_after} after {len(seen_values)} trials, but goal is {goal_value}")
            if len(seen_values) >= max_trials:
                print(f"     Maximum trials ({max_trials}) reached without reaching goal. Declaring failure for this sequence.")
                return False, False
    else:
        # Final validation check
        is_valid, should_continue, failure_reason = validate_feedback_for_feature_sequence(
            simulator_feedback_final, variable_name, goal_value, 
            goal_state_simulator.get_variable_by_name(variable_name), seen_values, verbose=verbose
        )
        if not is_valid or (not should_continue and failure_reason):
            if failure_reason:
                print(f"  ✗ {failure_reason}")
            return False, False
    
    return False, False


def validate_feedback_for_feature_sequence(simulator_feedback, variable_name, goal_value, goal_variable, seen_values, verbose=False):
    """
    Validate feedback during feature sequence exploration WITHOUT updating any models.
    
    Rules:
    1. If feedback doesn't mention the expected variable type → declare failure (action not effective)
    2. If feedback mentions variable but value doesn't match → continue pressing (same type, different value)
    3. If values start repeating without reaching goal → declare failure
    
    Returns: (is_valid, should_continue, failure_reason)
    - is_valid: True if feedback is valid (mentions expected variable)
    - should_continue: True if we should continue pressing (same type, different value)
    - failure_reason: Reason for failure if any
    """
    feedback_lower = simulator_feedback.lower()
    variable_name_lower = variable_name.lower()
    
    # Extract variable keywords (e.g., "humidity_level" from "variable_humidity_level")
    variable_keywords = variable_name_lower.replace("variable_", "").split("_")
    variable_keywords = [kw for kw in variable_keywords if len(kw) > 2]  # Filter out short words
    
    # Check if feedback mentions the goal variable
    feedback_mentions_variable = False
    for keyword in variable_keywords:
        if keyword in feedback_lower:
            feedback_mentions_variable = True
            break
    if not feedback_mentions_variable and variable_name_lower not in feedback_lower:
        # Check for common variable name variations
        if "humidity" in variable_name_lower and "humidity" not in feedback_lower:
            feedback_mentions_variable = False
        elif "power" in variable_name_lower and "power" not in feedback_lower:
            feedback_mentions_variable = False
        elif "timer" in variable_name_lower and "timer" not in feedback_lower:
            feedback_mentions_variable = False
        elif "mode" in variable_name_lower and "mode" not in feedback_lower:
            feedback_mentions_variable = False
        else:
            # Try to find variable name in feedback
            feedback_mentions_variable = variable_name_lower in feedback_lower
    
    if not feedback_mentions_variable:
        failure_reason = f"Feedback does not mention expected variable {variable_name}. Feedback: {simulator_feedback[:200]}"
        if verbose:
            print(f"  ✗ {failure_reason}")
        return False, False, failure_reason
    
    # Feedback mentions the variable - check if we can extract the value
    # Try to get current value from simulator state
    # For now, we'll rely on the seen_values tracking
    # If we have seen values, check for repetition
    if len(seen_values) >= 4:
        last_10 = seen_values[-min(10, len(seen_values)):]
        value_counts = {}
        for val in last_10:
            value_counts[val] = value_counts.get(val, 0) + 1
        
        # Check if values are repeating (same value appears 3+ times with few unique values)
        if any(count >= 3 for count in value_counts.values()) and len(set(last_10)) <= 3:
            failure_reason = f"Value repetition detected for {variable_name}: {last_10[-5:]}. Goal {goal_value} not reached."
            if verbose:
                print(f"  ✗ {failure_reason}")
            return True, False, failure_reason
    
    # Feedback is valid and mentions the variable - continue pressing
    return True, True, None


def find_features_for_variables(current_state_simulator, goal_state_simulator, feature_list, changing_variables, AStarSearch, verbose=False):
    """
    Use planning to find which features can set each goal variable to the correct value.
    Returns a dict mapping variable_name -> list of features that can set it to the goal value.
    """
    variable_to_features = {}
    
    print("\n" + "="*80)
    print("FIND_FEATURES_FOR_VARIABLES: Testing which features can set each variable")
    print("="*80)
    
    for variable_name in changing_variables:
        variable_to_features[variable_name] = []
        goal_variable = goal_state_simulator.get_variable_by_name(variable_name)
        if goal_variable is None:
            print(f"Warning: variable {variable_name} not found in goal_state_simulator")
            continue
        
        goal_value = goal_state_simulator.get_variable_value(variable_name)
        print(f"\n--- Testing variable: {variable_name} (goal value: {goal_value}) ---")
        
        # Get initial value
        initial_var = current_state_simulator.get_variable_by_name(variable_name)
        initial_value = str(initial_var.get_current_value()) if initial_var is not None else "None"
        print(f"  Initial value: {initial_value}")
        
        # Try each feature to see if it can set this variable to the goal value
        for feature_name, feature_steps in feature_list.items():
            # Check if this feature has a step that adjusts this variable
            can_set_to_goal = False
            for step_info in feature_steps:
                if "variable" in step_info and step_info["variable"] == variable_name:
                    print(f"\n  Testing feature: {feature_name}")
                    print(f"    Actions: {step_info['actions']}")
                    
                    # Try planning to see if we can reach the goal value
                    test_simulator = copy.deepcopy(current_state_simulator)
                    subgoal_simulator = copy.deepcopy(current_state_simulator)
                    setattr(subgoal_simulator, variable_name, goal_variable)
                    
                    actions = step_info["actions"]
                    try:
                        print(f"    Running A* planning...")
                        astar = AStarSearch(test_simulator, subgoal_simulator, actions, [variable_name], feature_name, verbose=verbose)
                        planning_result = astar.search()
                        
                        if planning_result is None:
                            print(f"    ✗ A* planning returned None")
                            break
                        elif len(planning_result) == 0:
                            # Empty list means A* planner thinks no actions are needed
                            # To be safe (initial value modeling might be wrong), we still include this feature
                            print(f"    → A* planning returned empty list (no actions needed)")
                            current_var = test_simulator.get_variable_by_name(variable_name)
                            if current_var is not None:
                                current_val = str(current_var.get_current_value())
                                print(f"      Current value: {current_val}, Goal value: {goal_value}")
                                if current_val == str(goal_value):
                                    print(f"      → Goal appears already reached, but including feature anyway (initial value modeling might be wrong)")
                                else:
                                    print(f"      → Planner thinks no actions needed (current: {current_val}, goal: {goal_value}), including feature anyway")
                            else:
                                print(f"      → Including feature anyway (to be safe, initial value modeling might be wrong)")
                            # Include the feature regardless - it can set this variable (even if model thinks it's already set)
                            can_set_to_goal = True
                            break
                        else:
                            print(f"    ✓ A* planning returned {len(planning_result)} actions: {planning_result}")
                            
                            # Actually execute the planning result and try repeated trials to check if we can reach the goal value
                            test_exec_simulator = copy.deepcopy(current_state_simulator)
                            seen_values = []
                            value_repeating = False
                            goal_reached = False
                            max_trials = 100  # Maximum number of button presses to try
                            
                            print(f"    Executing planning result...")
                            # Execute planning result actions
                            for idx, action in enumerate(planning_result):
                                if isinstance(action, tuple):
                                    action_name, execution_times = action
                                    test_exec_simulator.run_action(action_name, execution_times)
                                    print(f"      Step {idx+1}: {action_name} x{execution_times}")
                                else:
                                    test_exec_simulator.run_action(action, 1)
                                    print(f"      Step {idx+1}: {action} x1")
                                
                                var_after = test_exec_simulator.get_variable_by_name(variable_name)
                                if var_after is not None:
                                    current_val = str(var_after.get_current_value())
                                    seen_values.append(current_val)
                                    print(f"        → {variable_name} = {current_val}")
                                    if current_val == str(goal_value):
                                        goal_reached = True
                                        print(f"        ✓ GOAL REACHED!")
                                        break
                            
                            # If goal not reached, try repeated button presses
                            if not goal_reached:
                                primary_action = actions[0] if actions else None
                                if primary_action:
                                    print(f"    Goal not reached after planning. Trying repeated presses of {primary_action}...")
                                    for trial in range(len(planning_result), max_trials):
                                        test_exec_simulator.run_action(primary_action, 1)
                                        var_after_trial = test_exec_simulator.get_variable_by_name(variable_name)
                                        if var_after_trial is not None:
                                            current_val = str(var_after_trial.get_current_value())
                                            seen_values.append(current_val)
                                            
                                            if trial < 10 or (trial % 10 == 0):  # Print first 10 and then every 10th
                                                print(f"      Trial {trial+1}: {variable_name} = {current_val}")
                                            
                                            if current_val == str(goal_value):
                                                goal_reached = True
                                                print(f"        ✓ GOAL REACHED at trial {trial+1}!")
                                                break
                                            
                                            # Check for value repetition
                                            if len(seen_values) >= 4:
                                                last_10 = seen_values[-min(10, len(seen_values)):]
                                                value_counts = {}
                                                for val in last_10:
                                                    value_counts[val] = value_counts.get(val, 0) + 1
                                                if any(count >= 3 for count in value_counts.values()) and len(set(last_10)) <= 3:
                                                    value_repeating = True
                                                    print(f"    ✗ Value repetition detected: {last_10}")
                                                    print(f"      Seen values: {seen_values}")
                                                    break
                            
                            # Check if we reached the goal value
                            if goal_reached:
                                can_set_to_goal = True
                                print(f"    ✓✓✓ SUCCESS: Feature {feature_name} CAN set {variable_name} to {goal_value}")
                                break
                            elif value_repeating:
                                # Value started repeating but didn't reach goal - this feature cannot set it
                                print(f"    ✗ Feature {feature_name} causes value repetition for {variable_name} without reaching goal {goal_value}")
                                print(f"      Final value: {seen_values[-1] if seen_values else 'None'}")
                                print(f"      All seen values: {seen_values}")
                            else:
                                print(f"    ✗ Feature {feature_name} did not reach goal {goal_value} for {variable_name}")
                                print(f"      Final value: {seen_values[-1] if seen_values else 'None'}")
                                print(f"      All seen values: {seen_values}")
                            break
                    except Exception as e:
                        print(f"    ✗✗✗ EXCEPTION during planning/execution for feature {feature_name}, variable {variable_name}:")
                        print(f"      {type(e).__name__}: {e}")
                        import traceback
                        traceback.print_exc()
                        continue
            
            if can_set_to_goal:
                variable_to_features[variable_name].append(feature_name)
                print(f"\n  >>> Feature {feature_name} ADDED to variable_to_features[{variable_name}]")
    
    print("\n" + "="*80)
    print("FINAL variable_to_features mapping:")
    for var, features in variable_to_features.items():
        print(f"  {var}: {features}")
    print("="*80 + "\n")
    
    return variable_to_features


def check_variable_changed(simulator_before, simulator_after, variable_name, gpt_model_type, prompt_filepaths, template_code_filepaths, generated_code_filepaths, command_string, goal_state_code, goal_state_simulator, verbose):
    """
    Check if a variable value changed after executing an action.
    Returns: (changed, value_before, value_after)
    """
    var_before = simulator_before.get_variable_by_name(variable_name)
    var_after = simulator_after.get_variable_by_name(variable_name)
    
    if var_before is None or var_after is None:
        return False, None, None
    
    value_before = str(var_before.get_current_value())
    value_after = str(var_after.get_current_value())
    
    # Simple comparison first
    if value_before != value_after:
        return True, value_before, value_after
    
    # If values are the same, use GPT to check if the variable actually changed
    # (in case the representation is different but semantically the same)
    if gpt_model_type and prompt_filepaths:
        # Create a prompt to check if the variable changed
        feedback_before = str(simulator_before)
        display_before = str(getattr(simulator_before, 'display', ''))
        combined_before = f"{feedback_before} {display_before}"
        
        feedback_after = str(simulator_after)
        display_after = str(getattr(simulator_after, 'display', ''))
        combined_after = f"{feedback_after} {display_after}"
        
        # Use a prompt to check if variable changed, considering whether the action was effective
        # Note: variable_name might have aliases (e.g., variable_mode and variable_operating_mode refer to the same thing)
        check_prompt = f"""Given two simulator states, determine if the variable '{variable_name}' has changed.

            State before action:
            {combined_before}

            State after action:
            {combined_after}

            IMPORTANT: Variable name aliases refer to the same concept:
            - 'variable_mode' and 'variable_operating_mode' refer to the same variable (operating mode)
            - 'variable_power' and 'variable_power_on_off' refer to the same variable (power state)
            - 'variable_start_pause' and 'variable_start_running' refer to the same variable (start/pause state)
            If you see any alias of '{variable_name}' in the feedback, treat it as the same variable.

            Important: If the appliance observation indicates that the action was not effective (for example, if the feedback mentions "power is off", "device is off", "lock is on", "cannot", "unable", or similar indicators that the action could not be executed), then the variable did NOT change effectively, and you should reply "no".

            Question: Did the variable '{variable_name}' (or any of its aliases) effectively change between these two states? Answer only 'yes' or 'no'."""
        
        try:
            from foundation_models.gpt_4o_model import GPT4O
            model = GPT4O()
            response = model.chat_with_text(check_prompt, temperature=0, top_p=1, gpt_model_type=gpt_model_type)
            response_lower = response.lower().strip()
            if "yes" in response_lower and "no" not in response_lower[:10]:
                return True, value_before, value_after
        except Exception as e:
            if verbose:
                print(f"  Warning: GPT check for variable change failed: {e}")
    
    return False, value_before, value_after


def find_feature_sequence_by_planning(current_state_simulator, goal_state_simulator, feature_list, changing_variables, variable_to_features, AStarSearch, save_sequences_filepath=None, gpt_model_type=None, prompt_filepaths=None, template_code_filepaths=None, generated_code_filepaths=None, command_string="", goal_state_code="", invalid_transitions=None, verbose=False):
    """
    Two-stage approach to find feature sequence:
    Stage 1: Build state graph with transitions
    Stage 2: Find plan using the graph
    
    States are represented as tuples of binary values (0/1) for each goal variable:
    - 0 = goal variable not set yet
    - 1 = goal variable set to goal value
    """
    # Store the initial state to reset after each sequence test
    initial_state_simulator = copy.deepcopy(current_state_simulator)
    
    # Get all unique features that can adjust any variable
    all_features = set()
    for features in variable_to_features.values():
        all_features.update(features)
    ACTIONS = list(all_features)  # List of all feature names (actions)
    
    print(f"Features that can adjust goal variables: {ACTIONS}")
    print(f"Variables to adjust: {changing_variables}")
    
    # Store goal variable values for comparison
    goal_values = {}
    for var_name in changing_variables:
        goal_var = goal_state_simulator.get_variable_by_name(var_name)
        if goal_var is not None:
            goal_values[var_name] = str(goal_state_simulator.get_variable_value(var_name))
    
    # ============================================================================
    # Data structures for state graph
    # ============================================================================
    state_id = {}  # Map[state_tuple -> state_id]
    id_state = {}  # Map[state_id -> state_tuple]
    transitions = {}  # Map[(state_id, feature_name) -> next_state_id]
    untried = {}  # Map[state_id -> Set[feature_name]]
    parent = {}  # Map[state_id -> (parent_state_id, feature_name)] or None for root
    
    next_state_id = 0  # Counter for assigning state IDs
    
    # ============================================================================
    # Helper functions
    # ============================================================================
    
    # check_variable_changed is now a module-level function, accessible here
    
    def observe_to_state(simulator, goal_state_simulator):
        """
        Given current simulator state and goal state, return state tuple.
        Each position is 1 if the corresponding goal variable is set to goal value, 0 otherwise.
        
        For validation during planning (state graph), we only use string comparison because
        planning relies on observing internal values directly. GPT checking is only used
        during actual execution in execute_feature.
        """
        state_bits = []
        for var_name in changing_variables:
            current_var = simulator.get_variable_by_name(var_name)
            goal_var = goal_state_simulator.get_variable_by_name(var_name)
            if current_var is not None and goal_var is not None:
                current_val = str(current_var.get_current_value())
                goal_val = str(goal_state_simulator.get_variable_value(var_name))
                
                # For validation during planning, use simple string comparison only
                # (no GPT check - that's only for actual execution)
                is_goal = (current_val.lower() == goal_val.lower())
                
                state_bits.append(1 if is_goal else 0)
            else:
                state_bits.append(0)
        
        return tuple(state_bits)
    
    def get_or_create_state_id(state_tuple):
        """Get or create state ID for a state tuple."""
        if state_tuple in state_id:
            return state_id[state_tuple]
        
        nonlocal next_state_id
        sid = next_state_id
        next_state_id += 1
        
        state_id[state_tuple] = sid
        id_state[sid] = state_tuple
        untried[sid] = set(ACTIONS)
        parent[sid] = None  # Will be filled when we first reach it (except for s0)
        
        return sid
    
    def reconstruct_prefix(sid):
        """Reconstruct the action sequence to reach a state."""
        seq = []
        current_sid = sid
        visited = set()  # Prevent infinite loops from cycles
        while parent[current_sid] is not None:
            if current_sid in visited:
                print(f"  Warning: Cycle detected in parent chain at state {current_sid}, breaking")
                break
            visited.add(current_sid)
            psid, act = parent[current_sid]
            seq.insert(0, act)  # Prepend action
            current_sid = psid
        return seq
    
    def go_to_state(sid_target, simulator):
        """Navigate simulator to a given state by replaying actions."""
        seq = reconstruct_prefix(sid_target)
        # Reset to initial state
        simulator.__dict__.update(initial_state_simulator.__dict__.copy())
        # Replay sequence
        for act in seq:
            execute_feature_result = execute_feature(simulator, act, set(), goal_state_simulator, goal_values, changing_variables, feature_list, variable_to_features, AStarSearch, gpt_model_type, prompt_filepaths, template_code_filepaths, generated_code_filepaths, command_string, goal_state_code, verbose)
            if not execute_feature_result[0]:  # If feature execution failed
                if verbose:
                    print(f"  Warning: Feature {act} execution failed during state navigation")
            simulator = execute_feature_result[2]  # Update simulator with the returned one
        return simulator
    
    def choose_frontier_state():
        """Choose which state to expand next. Prioritize states with more goal bits = 1."""
        best_sid = None
        best_score = -1
        
        for sid in untried:
            if not untried[sid]:  # No untried actions
                continue
            
            state_tuple = id_state[sid]
            score = sum(state_tuple)  # Number of ones (goal variables set)
            
            if score > best_score:
                best_score = score
                best_sid = sid
        
        return best_sid
    
    def execute_feature(simulator, feature_name, already_set_variables, goal_state_simulator, goal_values, changing_variables, feature_list, variable_to_features, AStarSearch, gpt_model_type, prompt_filepaths, template_code_filepaths, generated_code_filepaths, command_string, goal_state_code, verbose, use_gpt_for_validation=True):
        """
        Execute a feature, set goal variables related to this feature to goal values, calibrate if needed.
        Follows the pattern from _4_M_SR_MA_agnostic.py - no 2-observation check, directly uses A* planning.
        Returns: (success, newly_set_variables, updated_simulator)
        
        Args:
            use_gpt_for_validation: If True, use GPT to check if goal is reached. If False, use string comparison only.
                                    Set to False during internal plan validation (state graph), True during actual execution.
        """
        if feature_name not in feature_list:
            return False, set(), simulator
        
        feature_steps = feature_list[feature_name]
        newly_set_variables = set()
        
        # Execute each step in the feature
        for step_info in feature_steps:
            actions = step_info.get("actions", [])
            if not actions:
                continue
            
            primary_action = actions[0]
            
            # If no variable in step_info, it's a precondition/confirmation step - execute and continue
            if "variable" not in step_info:
                simulator.run_action(primary_action, 1)
                if verbose:
                    print(f"  → Executed precondition action {primary_action} (no variable)")
                continue
            
            variable_name = step_info["variable"]
            
            # If this step does not adjust any goal variable, execute 1 time and move on
            if variable_name not in changing_variables:
                simulator.run_action(primary_action, 1)
                if verbose:
                    print(f"  → Executed {primary_action} for {variable_name} (not in goal state)")
                continue
            
            # If variable already set, skip
            if variable_name in already_set_variables:
                if verbose:
                    print(f"  → Skipping {variable_name} (already set)")
                continue
            
            # Variable is in goal variables - first check if the action can change the variable at all
            goal_value = goal_values.get(variable_name, None)
            if goal_value is None:
                continue
            
            goal_state_string = f"We want to have the variable: {variable_name} to have a value of {goal_value}."
            
            # First, check if executing the primary action changes the variable at all
            # Execute the action once to observe if it changes the variable
            simulator_before_check = copy.deepcopy(simulator)
            simulator.run_action(primary_action, 1)
            simulator_after_check = simulator
            
            # Check if variable changed
            variable_changed, value_before, value_after = check_variable_changed(
                simulator_before_check,
                simulator_after_check,
                variable_name,
                gpt_model_type,
                prompt_filepaths,
                template_code_filepaths,
                generated_code_filepaths,
                command_string,
                goal_state_code,
                goal_state_simulator,
                verbose
            )
            
            if not variable_changed:
                # Variable never changes - this transition is invalid
                if verbose:
                    print(f"  ✗ Variable {variable_name} did not change after executing {primary_action} (value: {value_before})")
                    print(f"     This indicates the action cannot adjust {variable_name} at this state. Marking transition as invalid.")
                # Return failure - this feature cannot set this variable at this state
                return False, newly_set_variables, simulator_before_check
            
            # Variable changed - proceed with planning and calibration
            if verbose:
                print(f"  ✓ Variable {variable_name} changed from {value_before} to {value_after}. Proceeding with planning...")
            
            # Create subgoal for this variable
            subgoal_simulator = copy.deepcopy(simulator)
            goal_variable = goal_state_simulator.get_variable_by_name(variable_name)
            if goal_variable is None:
                if verbose:
                    print(f"  ✗ Variable {variable_name} not found in goal state simulator")
                continue
            
            setattr(subgoal_simulator, variable_name, goal_variable)
            
            # Try to reach goal with calibration retries
            modified_code_attempt = 0
            reached_goal = False
            allowed_modification_trials = 2
            
            while not reached_goal and modified_code_attempt <= allowed_modification_trials:
                if verbose:
                    print(f"  → Attempting to set {variable_name} to {goal_value} (attempt {modified_code_attempt + 1})")
                
                # Use A* planning
                planning_result = None
                try:
                    astar = AStarSearch(simulator, subgoal_simulator, actions, [variable_name], feature_name, verbose=verbose)
                    planning_result = astar.search()
                    
                    if planning_result is None:
                        if verbose:
                            print(f"  ✗ Planning failed for {variable_name}")
                        break
                    
                    if verbose:
                        print(f"  → Model calculated {len(planning_result)} actions")
                    
                    # Execute each action in the plan
                    before_action_state = str(simulator)
                    for action in planning_result:
                        if isinstance(action, tuple):
                            action_name, execution_times = action
                            simulator.run_action(action_name, execution_times)
                        else:
                            simulator.run_action(action, 1)
                
                except Exception as e:
                    if verbose:
                        print(f"  ✗ Exception during A* planning: {e}")
                    break
                
                # Check if goal is reached
                simulator_feedback = str(simulator)
                display_feedback = str(getattr(simulator, 'display', ''))
                combined_feedback = f"{simulator_feedback} {display_feedback}"
                
                reached_goal = False
                # Use GPT only if use_gpt_for_validation is True (actual execution), not during internal validation
                if use_gpt_for_validation and gpt_model_type and prompt_filepaths:
                    if prepare_temp_goal_code(goal_state_code, goal_state_simulator, variable_name, goal_value):
                        reached_goal, reason = check_state_reached(
                            gpt_model_type,
                            prompt_filepaths.get("decide_mismatch", ""),
                            template_code_filepaths[1:] + generated_code_filepaths if template_code_filepaths else generated_code_filepaths,
                            prompt_filepaths.get("distill_feedback", ""),
                            goal_state_string,
                            combined_feedback,
                            command_string,
                            verbose=verbose
                        )
                
                # Always use string comparison (for validation) or as fallback (for actual execution)
                if not reached_goal:
                    var_after_plan = simulator.get_variable_by_name(variable_name)
                    if var_after_plan is not None:
                        current_val_after_plan = str(var_after_plan.get_current_value())
                        if current_val_after_plan == goal_value:
                            reached_goal = True
                
                if reached_goal:
                    newly_set_variables.add(variable_name)
                    if verbose:
                        print(f"  ✓ Set {variable_name} to goal value {goal_value}")
                    break
                
                # Goal not reached - try calibration
                if modified_code_attempt >= allowed_modification_trials:
                    if verbose:
                        print(f"  ✗ Max calibration attempts reached for {variable_name}")
                    break
                
                if not (gpt_model_type and prompt_filepaths and template_code_filepaths and generated_code_filepaths):
                    break
                
                if verbose:
                    print(f"  → Goal not reached, attempting calibration (attempt {modified_code_attempt + 1})...")
                
                # Get debug record (simplified - just use current state)
                debug_record = [f"applied action: {primary_action}, feedback: {combined_feedback}"]
                
                if prepare_temp_goal_code(goal_state_code, goal_state_simulator, variable_name, goal_value):
                    calibration_successful = calibrate_current_value(
                        gpt_model_type,
                        prompt_filepaths.get("calibrate_current_value", ""),
                        variable_name,
                        debug_record,
                        prompt_filepaths.get("define_variables", ""),
                        template_code_filepaths[1:] if template_code_filepaths else [],
                        generated_code_filepaths,
                        str(primary_action),
                        before_action_state,
                        goal_state_string,
                        combined_feedback,
                        prompt_filepaths.get("generate_record_sequence", ""),
                        prompt_filepaths.get("correct_world_model", ""),
                        "temp_generated_variable.py",
                        "temp_generated_world_model.py",
                        verbose=verbose
                    )
                    
                    if calibration_successful:
                        # Update goal state
                        original_goal_code = load_string_from_file("temp_goal.py")
                        
                        updated_goal = generate_updated_goal(
                            gpt_model_type,
                            template_code_filepaths + generated_code_filepaths if template_code_filepaths else generated_code_filepaths,
                            [template_code_filepaths[0]] + generated_code_filepaths[:2] if template_code_filepaths else generated_code_filepaths[:2],
                            original_goal_code,
                            variable_name,
                            command_string,
                            prompt_filepaths.get("update_goal_state", ""),
                            prompt_filepaths.get("generate_goal_state", ""),
                            "temp_goal.py",
                            verbose=verbose
                        )
                        
                        if updated_goal is not None:
                            # Reload simulators with updated code
                            generated_appliance_code = load_generated_code(generated_code_filepaths)
                            goal_state_code_updated = load_string_from_file("temp_goal.py")
                            
                            generated_globals = {}
                            exec(generated_appliance_code, generated_globals)
                            ExtendedSimulator = generated_globals.get('ExtendedSimulator', None)
                            
                            if ExtendedSimulator:
                                # Create new simulator from updated code
                                new_simulator = ExtendedSimulator()
                                new_simulator.reset()
                                
                                # Copy current state to new simulator
                                for attr_name in simulator.__dict__:
                                    if hasattr(new_simulator, attr_name):
                                        setattr(new_simulator, attr_name, getattr(simulator, attr_name))
                                
                                simulator = new_simulator
                                
                                # Reload goal state simulator
                                goal_globals = {}
                                exec(goal_state_code_updated, goal_globals)
                                updated_goal_state_simulator = goal_globals.get('goal_state', None)
                                
                                if updated_goal_state_simulator:
                                    goal_state_simulator = updated_goal_state_simulator
                                    # Update subgoal_simulator too
                                    subgoal_simulator = copy.deepcopy(simulator)
                                    goal_variable = goal_state_simulator.get_variable_by_name(variable_name)
                                    if goal_variable:
                                        setattr(subgoal_simulator, variable_name, goal_variable)
                            
                            modified_code_attempt += 1
                            if verbose:
                                print(f"  → Calibration successful, retrying...")
                        else:
                            if verbose:
                                print(f"  ✗ Failed to update goal after calibration")
                            break
                    else:
                        if verbose:
                            print(f"  ✗ Calibration failed for {variable_name}")
                        break
                else:
                    break
            
            # If still not reached, this feature step failed for this variable
            if variable_name not in newly_set_variables:
                if verbose:
                    print(f"  ✗ Could not set {variable_name} to goal value")
        
        return True, newly_set_variables, simulator
    
    # ============================================================================
    # Stage 1: Build initial state graph from existing knowledge
    # ============================================================================
    print("=" * 80)
    print("STAGE 1: BUILDING INITIAL STATE GRAPH FROM EXISTING KNOWLEDGE")
    print("=" * 80)
    
    # Initialize from initial state
    test_simulator = copy.deepcopy(initial_state_simulator)
    obs0 = observe_to_state(test_simulator, goal_state_simulator)
    s0 = get_or_create_state_id(obs0)
    parent[s0] = None  # Root of the tree
    
    print(f"Initial state: {obs0} (state_id={s0})")
    
    goal_state_tuple = tuple([1] * len(changing_variables))  # All goal variables set
    
    # Build initial transition table from feature definitions
    # For each feature, we know which variables it can set (from variable_to_features)
    # We assume: executing a feature from ANY state will set the variables it can set to 1
    # Other variables remain unchanged
    print("\nBuilding initial transition table from feature definitions...")
    print("  Assumption: Each feature sets only the variables it can set, others unchanged")
    print(f"\n  variable_to_features mapping:")
    for var, features in variable_to_features.items():
        print(f"    {var}: {features}")
    
    # First, generate all possible states (2^n states for n variables)
    num_variables = len(changing_variables)
    all_possible_states = []
    for i in range(2 ** num_variables):
        state_bits = []
        for j in range(num_variables):
            state_bits.append((i >> j) & 1)
        state_tuple = tuple(reversed(state_bits))  # Reverse to match variable order
        all_possible_states.append(state_tuple)
        get_or_create_state_id(state_tuple)  # Create state ID for all possible states
    
    print(f"\n  Generated {len(all_possible_states)} possible states")
    print(f"  Variables order: {changing_variables}")
    print(f"  State encoding: [{' '.join(changing_variables)}]")
    for i, state_tuple in enumerate(all_possible_states):
        print(f"    State {i}: {state_tuple}")
    
    # For each feature, build transitions from all states
    transition_table_summary = {}
    for feature_name in ACTIONS:
        if feature_name not in feature_list:
            continue
        
        # Find which variables this feature can set
        variables_this_feature_sets = set()
        for var_name, features in variable_to_features.items():
            if feature_name in features:
                variables_this_feature_sets.add(var_name)
        
        if not variables_this_feature_sets:
            print(f"\n  ✗ Feature {feature_name} doesn't set any goal variables, skipping")
            print(f"    (Not found in variable_to_features mapping)")
            continue
        
        print(f"\n  ✓ Feature {feature_name} sets variables: {variables_this_feature_sets}")
        transition_table_summary[feature_name] = {
            'variables_sets': variables_this_feature_sets,
            'transitions': []
        }
        
        # For each possible state, predict the next state
        for state_tuple in all_possible_states:
            sid = state_id[state_tuple]
            
            # Check if this is an invalid transition (learned from failed executions)
            # If so, record it as a self-loop (action doesn't change state when precondition not met)
            if invalid_transitions is not None and (state_tuple, feature_name) in invalid_transitions:
                print(f"  ✗ Invalid transition learned: state {state_tuple} --[{feature_name}]--> stays at {state_tuple} (precondition not met)")
                # Record as self-loop - action doesn't change state
                transitions[(sid, feature_name)] = sid
                # Store transition for summary
                transition_table_summary[feature_name]['transitions'].append({
                    'from': state_tuple,
                    'from_id': sid,
                    'to': state_tuple,
                    'to_id': sid,
                    'invalid': True
                })
                continue
            
            # Create predicted next state: set variables this feature can set to 1, keep others unchanged
            predicted_state_list = list(state_tuple)
            for i, var_name in enumerate(changing_variables):
                if var_name in variables_this_feature_sets:
                    predicted_state_list[i] = 1
            
            predicted_state_tuple = tuple(predicted_state_list)
            next_sid = get_or_create_state_id(predicted_state_tuple)
            transitions[(sid, feature_name)] = next_sid
            
            # Store transition for summary
            transition_table_summary[feature_name]['transitions'].append({
                'from': state_tuple,
                'from_id': sid,
                'to': predicted_state_tuple,
                'to_id': next_sid
            })
    
    # Print transition table summary
    print(f"\n  TRANSITION TABLE SUMMARY:")
    print(f"  {'='*70}")
    for feature_name, summary in transition_table_summary.items():
        print(f"\n  Feature: {feature_name}")
        print(f"    Sets variables: {summary['variables_sets']}")
        print(f"    Number of transitions: {len(summary['transitions'])}")
        if len(summary['transitions']) <= 8:  # Print all if <= 8 states
            for trans in summary['transitions']:
                print(f"      State {trans['from_id']} {trans['from']} --[{feature_name}]--> State {trans['to_id']} {trans['to']}")
        else:  # Print first few and last few
            print(f"    First 4 transitions:")
            for trans in summary['transitions'][:4]:
                print(f"      State {trans['from_id']} {trans['from']} --[{feature_name}]--> State {trans['to_id']} {trans['to']}")
            print(f"    ... ({len(summary['transitions']) - 8} more transitions) ...")
            print(f"    Last 4 transitions:")
            for trans in summary['transitions'][-4:]:
                print(f"      State {trans['from_id']} {trans['from']} --[{feature_name}]--> State {trans['to_id']} {trans['to']}")
    print(f"  {'='*70}\n")
    
    print(f"Built initial graph with {len(state_id)} states and {len(transitions)} transitions")
    
    # ============================================================================
    # Stage 2: Find plan using initial graph
    # ============================================================================
    print("=" * 80)
    print("STAGE 2: FINDING PLAN FROM INITIAL STATE GRAPH")
    print("=" * 80)
    
    # Try to find a path to goal state using BFS
    # Always run BFS to set up the parent chain, even if goal state is in the graph
    goal_sid = None
    if goal_state_tuple in state_id:
        goal_sid = state_id[goal_state_tuple]
        print(f"Goal state {goal_state_tuple} found in initial graph (state_id={goal_sid})")
        print(f"Running BFS to find path and set up parent chain...")
    else:
        print(f"Goal state {goal_state_tuple} not found in initial graph, exploring...")
    
    # Always run BFS to find path and set up parent chain
    queue = [(s0, [])]  # (state_id, path)
    visited = {s0}
    
    while queue:
        current_sid, path = queue.pop(0)
        current_state = id_state[current_sid]
        
        if current_state == goal_state_tuple:
            goal_sid = current_sid
            print(f"Found path to goal: {path}")
            break
        
        # Try all actions from current state
        for action in ACTIONS:
            if (current_sid, action) in transitions:
                next_sid = transitions[(current_sid, action)]
                if next_sid not in visited:
                    visited.add(next_sid)
                    # Set up parent chain for reconstruct_prefix to work
                    if parent[next_sid] is None and next_sid != s0:
                        parent[next_sid] = (current_sid, action)
                    queue.append((next_sid, path + [action]))
    
    # ============================================================================
    # Stage 3: Validate plan and fix incorrect transitions
    # ============================================================================
    max_validation_iterations = 5
    validation_iteration = 0
    
    while validation_iteration < max_validation_iterations:
        validation_iteration += 1
        
        if goal_sid is None:
            print(f"\n[Exploration {validation_iteration}] No plan found, exploring more states...")
            # Explore more states (no GPT validation, just string comparison)
            exploration_iteration = 0
            max_explorations = 100
            
            while any(untried[sid] for sid in untried) and exploration_iteration < max_explorations:
                exploration_iteration += 1
                sid = choose_frontier_state()
                if sid is None:
                    break
                
                state_tuple = id_state[sid]
                test_simulator = go_to_state(sid, copy.deepcopy(initial_state_simulator))
                
                already_set_variables = set()
                for i, var_name in enumerate(changing_variables):
                    if state_tuple[i] == 1:
                        already_set_variables.add(var_name)
                
                untried_actions = list(untried[sid])
                for action in untried_actions:
                    obs_before = observe_to_state(test_simulator, goal_state_simulator)
                    success, newly_set_variables, updated_simulator = execute_feature(
                        copy.deepcopy(test_simulator),
                        action,
                        already_set_variables,
                        goal_state_simulator,
                        goal_values,
                        changing_variables,
                        feature_list,
                        variable_to_features,
                        AStarSearch,
                        gpt_model_type,
                        prompt_filepaths,
                        template_code_filepaths,
                        generated_code_filepaths,
                        command_string,
                        goal_state_code,
                        verbose,
                        use_gpt_for_validation=False  # Use string comparison only for state graph building
                    )
                    
                    if success:
                        obs_after = observe_to_state(updated_simulator, goal_state_simulator)
                        sid_after = get_or_create_state_id(obs_after)
                        
                        # Update transition if it's different from predicted
                        if (sid, action) in transitions:
                            if transitions[(sid, action)] != sid_after:
                                if verbose:
                                    print(f"  ✗ Transition mismatch: predicted {transitions[(sid, action)]}, got {sid_after}")
                                transitions[(sid, action)] = sid_after
                        else:
                            transitions[(sid, action)] = sid_after
                        
                        untried[sid].discard(action)
                        if parent[sid_after] is None and sid_after != s0:
                            parent[sid_after] = (sid, action)
                        
                        if obs_after == goal_state_tuple:
                            goal_sid = sid_after
                            break
                    else:
                        # Feature execution failed - mark transition as invalid
                        if verbose:
                            print(f"  ✗ Action {action} failed at state {sid} - marking transition as invalid")
                        # Remove this transition from the graph
                        if (sid, action) in transitions:
                            del transitions[(sid, action)]
                        untried[sid].discard(action)
                
                if goal_sid is not None:
                    break
            
            if goal_sid is None:
                print(f"  Still no goal state found after exploration")
                break
        
        # Try to execute the plan
        if goal_sid is not None:
            print(f"\n[Validation {validation_iteration}] Starting plan reconstruction for goal_sid={goal_sid}...", flush=True)
            plan = reconstruct_prefix(goal_sid)
            print(f"[Validation {validation_iteration}] Found plan: {plan}", flush=True)
            print(f"  Validating plan by executing it...", flush=True)
            
            # Execute the plan to validate
            validation_simulator = copy.deepcopy(initial_state_simulator)
            plan_valid = True
            incorrect_transition = None
            
            for i, action in enumerate(plan):
                state_before = observe_to_state(validation_simulator, goal_state_simulator)
                sid_before = state_id[state_before]
                
                # Execute feature
                already_set_vars = set()
                for j, var_name in enumerate(changing_variables):
                    if state_before[j] == 1:
                        already_set_vars.add(var_name)
                
                success, newly_set_variables, updated_simulator = execute_feature(
                    validation_simulator,
                    action,
                    already_set_vars,
                    goal_state_simulator,
                    goal_values,
                    changing_variables,
                    feature_list,
                    variable_to_features,
                    AStarSearch,
                    gpt_model_type,
                    prompt_filepaths,
                    template_code_filepaths,
                    generated_code_filepaths,
                    command_string,
                    goal_state_code,
                    verbose,
                    use_gpt_for_validation=True  # Use GPT for plan validation
                )
                
                if not success:
                    # Feature execution failed - variable didn't change or execution failed
                    plan_valid = False
                    incorrect_transition = (sid_before, action, "execution_failed")
                    print(f"  ✗ Feature {action} failed at step {i+1} - variable did not change or execution failed")
                    # Mark this transition as invalid
                    if (sid_before, action) in transitions:
                        del transitions[(sid_before, action)]
                    break
                
                state_after = observe_to_state(updated_simulator, goal_state_simulator)
                sid_after = get_or_create_state_id(state_after)
                validation_simulator = updated_simulator
                
                # Check if transition matches prediction
                if (sid_before, action) in transitions:
                    predicted_sid = transitions[(sid_before, action)]
                    if predicted_sid != sid_after:
                        plan_valid = False
                        incorrect_transition = (sid_before, action, predicted_sid, sid_after)
                        if verbose:
                            print(f"  ✗ Transition mismatch at step {i+1}: state {sid_before} --[{action}]--> predicted {predicted_sid}, actual {sid_after}")
                        # Update transition to actual
                        transitions[(sid_before, action)] = sid_after
                        break
                else:
                    # Transition not in graph - add it
                    transitions[(sid_before, action)] = sid_after
                    if parent[sid_after] is None and sid_after != s0:
                        parent[sid_after] = (sid_before, action)
            
            # Check if goal reached
            final_state = observe_to_state(validation_simulator, goal_state_simulator)
            if final_state != goal_state_tuple:
                plan_valid = False
                if incorrect_transition is None:
                    incorrect_transition = ("plan", "goal_not_reached", final_state, goal_state_tuple)
            
            if plan_valid:
                print(f"  ✓ Plan validated successfully!")
                break
            else:
                # Fix incorrect transition or invalid action
                if incorrect_transition:
                    if len(incorrect_transition) == 4:
                        sid_before, action, predicted_sid, actual_sid = incorrect_transition
                        # Handle case where actual_sid might be a tuple (state) or an integer (state_id)
                        # Also handle case where sid_before might be a string ("plan") for goal_not_reached
                        if isinstance(actual_sid, tuple):
                            # actual_sid is a state tuple, convert to state ID
                            actual_sid = get_or_create_state_id(actual_sid)
                        if isinstance(sid_before, str):
                            # This is the "goal_not_reached" case, skip transition update
                            print(f"  → Goal not reached: final state {predicted_sid}, goal state {actual_sid}")
                        else:
                            print(f"  → Fixing transition: state {sid_before} --[{action}]--> {actual_sid} (was {predicted_sid})")
                            transitions[(sid_before, action)] = actual_sid
                            # Ensure actual_sid is in parent dictionary
                            if actual_sid not in parent:
                                parent[actual_sid] = None
                            if parent[actual_sid] is None and actual_sid != s0:
                                parent[actual_sid] = (sid_before, action)
                    elif len(incorrect_transition) == 3 and incorrect_transition[2] == "execution_failed":
                        sid_before, action, _ = incorrect_transition
                        print(f"  → Removing invalid transition: state {sid_before} --[{action}]--> (action failed)")
                        # Transition already removed above
                    
                    # Re-plan after fixing/removing transition
                    goal_sid = None
                    if goal_state_tuple in state_id:
                        goal_sid = state_id[goal_state_tuple]
                    else:
                        # Try BFS again with updated graph
                        queue = [(s0, [])]
                        visited = {s0}
                        while queue:
                            current_sid, path = queue.pop(0)
                            if id_state[current_sid] == goal_state_tuple:
                                goal_sid = current_sid
                                break
                            for act in ACTIONS:
                                if (current_sid, act) in transitions:
                                    next_sid = transitions[(current_sid, act)]
                                    if next_sid not in visited:
                                        visited.add(next_sid)
                                        queue.append((next_sid, path + [act]))
                else:
                    print(f"  ✗ Plan validation failed, but cannot fix transition")
                    break
    
    # ============================================================================
    # Final: Return plan or None
    # ============================================================================
    if goal_sid is not None:
        plan = reconstruct_prefix(goal_sid)
        print(f"\n{'='*80}")
        print(f"✓ FINAL PLAN FOUND: {plan}")
        print(f"  Total states: {len(state_id)}")
        print(f"  Total transitions: {len(transitions)}")
        print(f"{'='*80}\n")
        
        # Save plan to file if requested
        if save_sequences_filepath:
            create_or_replace_path(save_sequences_filepath)
            with open(save_sequences_filepath, "w") as f:
                f.write("# Feature sequence found by state graph planning\n")
                f.write(f"# Total states explored: {len(state_id)}\n")
                f.write(f"# Total transitions: {len(transitions)}\n")
                f.write(f"# Features: {ACTIONS}\n")
                f.write(f"# Variables: {changing_variables}\n")
                f.write(f"# Goal values: {goal_values}\n\n")
                f.write(f"feature_sequence = {plan}\n")
            print(f"Saved plan to: {save_sequences_filepath}")
        
        return plan
    else:
        print(f"\n{'='*80}")
        print(f"✗ No goal state found after validation iterations")
        print(f"  States explored: {len(state_id)}")
        print(f"  Transitions: {len(transitions)}")
        print(f"{'='*80}\n")
        
        # Save exploration results if requested
        if save_sequences_filepath:
            create_or_replace_path(save_sequences_filepath)
            with open(save_sequences_filepath, "w") as f:
                f.write("# State graph exploration results (no goal found)\n")
                f.write(f"# Total states explored: {len(state_id)}\n")
                f.write(f"# Total transitions: {len(transitions)}\n")
                f.write(f"# Features: {ACTIONS}\n")
                f.write(f"# Variables: {changing_variables}\n")
                f.write(f"# Goal values: {goal_values}\n\n")
                f.write("# States:\n")
                for sid, state_tuple in id_state.items():
                    f.write(f"#   State {sid}: {state_tuple}\n")
                f.write("\n# Transitions:\n")
                for (sid, action), next_sid in transitions.items():
                    f.write(f"#   State {sid} --[{action}]--> State {next_sid}\n")
        
        return None


def generate_goal_state_with_planning(gpt_model_type, prompt_filepath, testcases_result_filepaths, template_code_filepaths, generated_code_filepaths, command_text, user_manual_filepath, consolidated_code_filepath, prompt_filepaths=None, use_history=True):
    """
    Generate goal state using GPT for target values, then use planning to find feature_sequence.
    """
    # Get file paths from dictionary
    goal_state_only_filepath = testcases_result_filepaths["goal_state_gpt_only"]
    all_sequences_filepath = testcases_result_filepaths["all_possible_sequences"]
    
    # Check if goal state GPT file and sequences file exist (if using history)
    if use_history and os.path.exists(goal_state_only_filepath) and os.path.exists(all_sequences_filepath):
        print(f"Goal state and sequences file already exist, skipping generation (use_history=True)")
        return
    
    # Step 1: Generate goal state with target values only (no feature_sequence)
    goal_state_code, changing_variables, feature_list = generate_goal_state_without_feature_sequence(
        gpt_model_type, prompt_filepath, template_code_filepaths, generated_code_filepaths, 
        command_text, user_manual_filepath, consolidated_code_filepath
    )
    
    if goal_state_code is None:
        print("Failed to generate goal state")
        return
    
    # Step 2: Load simulators to use for planning
    # Include all template files (including _0_search.py which has AStarSearch)
    code_content = load_string_from_files(template_code_filepaths + generated_code_filepaths)
    if consolidated_code_filepath != "" and os.path.exists(consolidated_code_filepath):
        code_content += "\n" + load_string_from_file(consolidated_code_filepath)
    
    all_code = code_content + "\n" + goal_state_code
    
    # Use a separate namespace for execution to avoid polluting globals
    exec_namespace = {}
    exec(all_code, exec_namespace)
    
    goal_state_simulator = exec_namespace.get('goal_state', None)
    feature_list = exec_namespace.get('feature_list', None)
    AStarSearch = exec_namespace.get('AStarSearch', None)
    
    if goal_state_simulator is None:
        print(f"Failed to load goal_state_simulator. Available keys: {list(exec_namespace.keys())[:20]}")
        return
    if feature_list is None:
        print(f"Failed to load feature_list. Available keys: {list(exec_namespace.keys())[:20]}")
        return
    if AStarSearch is None:
        print(f"Failed to load AStarSearch. Available keys: {list(exec_namespace.keys())[:20]}")
        return
    
    # Create a current state simulator
    ExtendedSimulator = exec_namespace.get('ExtendedSimulator', None)
    if ExtendedSimulator is None:
        print("ExtendedSimulator not found in exec_namespace")
        return
    
    current_state_simulator = ExtendedSimulator()
    
    # Step 3: Find which features can adjust each variable
    variable_to_features = find_features_for_variables(
        current_state_simulator, goal_state_simulator, feature_list, 
        changing_variables, AStarSearch, verbose=False
    )
    
    # Save intermediate result 1: Goal state generated by GPT
    goal_state_only_filepath = testcases_result_filepaths["goal_state_gpt_only"]
    create_or_replace_path(goal_state_only_filepath)
    with open(goal_state_only_filepath, "w") as f:
        f.write(goal_state_code)
    print(f"Saved GPT-generated goal state to: {goal_state_only_filepath}")
    
    # Save intermediate result 2: Set of features that can adjust variables
    features_set_filepath = testcases_result_filepaths["features_set"]
    create_or_replace_path(features_set_filepath)
    # Get all unique features
    all_features_set = set()
    for features in variable_to_features.values():
        all_features_set.update(features)
    features_set_output = f"# Features that can adjust goal variables\n"
    features_set_output += f"# Variable to features mapping:\n"
    for var, features in variable_to_features.items():
        features_set_output += f"# {var}: {features}\n"
    features_set_output += f"\nfeatures_set = {sorted(list(all_features_set))}\n"
    features_set_output += f"variable_to_features = {variable_to_features}\n"
    with open(features_set_filepath, "w") as f:
        f.write(features_set_output)
    print(f"Saved features set to: {features_set_filepath}")
    
    # Step 4: Find feature sequence by trying permutations
    # Save all possible sequences to _2c_all_possible_sequences.py
    all_sequences_filepath = testcases_result_filepaths["all_possible_sequences"]
    feature_sequence = find_feature_sequence_by_planning(
        current_state_simulator, goal_state_simulator, feature_list,
        changing_variables, variable_to_features, AStarSearch, 
        save_sequences_filepath=all_sequences_filepath, 
        gpt_model_type=gpt_model_type,
        prompt_filepaths=prompt_filepaths,
        template_code_filepaths=template_code_filepaths,
        generated_code_filepaths=generated_code_filepaths,
        command_string=command_text,
        goal_state_code=goal_state_code,
        verbose=False
    )
    
    if feature_sequence is None:
        print("Failed to find feature sequence via planning")
        # Save empty sequence
        sequence_filepath = testcases_result_filepaths["feature_sequence"]
        create_or_replace_path(sequence_filepath)
        with open(sequence_filepath, "w") as f:
            f.write("# No valid feature sequence found\nfeature_sequence = []\n")
        return
    
    # Save intermediate result 3: The found feature sequence to _2d_feature_sequence.py
    sequence_filepath = testcases_result_filepaths["feature_sequence"]
    create_or_replace_path(sequence_filepath)
    sequence_output = f"# Ordered feature sequence found by planning\n"
    sequence_output += f"feature_sequence = {feature_sequence}\n"
    with open(sequence_filepath, "w") as f:
        f.write(sequence_output)
    print(f"Saved feature sequence to: {sequence_filepath}")
    
    # Step 5: Generate changing_variables in order of feature_sequence
    ordered_changing_variables = []
    for feature_name in feature_sequence:
        if feature_name not in feature_list:
            continue
        for step_info in feature_list[feature_name]:
            if "variable" in step_info:
                var_name = step_info["variable"]
                if var_name in changing_variables and var_name not in ordered_changing_variables:
                    ordered_changing_variables.append(var_name)
    
    # Step 6: Create _2_goal_state.py file for compatibility with prepare_generated_simulator
    # This file combines goal_state from _2a and feature_sequence from _2d
    goal_state_filepath = testcases_result_filepaths["goal_state"]
    create_or_replace_path(goal_state_filepath)
    complete_goal_state_code = goal_state_code
    # Add feature_sequence and changing_variables at the beginning
    feature_sequence_line = f"feature_sequence = {feature_sequence}\n"
    changing_variables_line = f"changing_variables = {ordered_changing_variables}\n"
    
    # Find where goal_state is defined and insert before it
    if "goal_state = " in complete_goal_state_code:
        parts = complete_goal_state_code.split("goal_state = ", 1)
        complete_goal_state_code = parts[0] + feature_sequence_line + changing_variables_line + "goal_state = " + parts[1]
    else:
        complete_goal_state_code = feature_sequence_line + changing_variables_line + complete_goal_state_code
    
    with open(goal_state_filepath, "w") as f:
        f.write(complete_goal_state_code)
    print(f"Created goal state file for compatibility: {goal_state_filepath}")
    
    print(f"Generated goal state with feature_sequence: {feature_sequence}")


def test_one_appliance_type(gpt_model_type, appliance_type, instance_info_filepaths, reasoning_filepaths,  template_code_filepaths, testcase_input_filepaths, output_filepaths, prompt_filepaths, trial_rounds_per_testcase, verbose = False):

    appliance_ids = os.listdir(os.path.dirname(instance_info_filepaths["oracle_appliance_code_filepath"]))
    appliance_ids = sorted([f[:-3].split("_")[-1] for f in appliance_ids if re.fullmatch(r'_\d\.py', f)])
    
    # observations_dir, control_panel_element_names_filepath, control_panel_label_details_filepath,
    filepaths = {
        "instance_info_filepaths": instance_info_filepaths,
        "reasoning_filepaths": reasoning_filepaths,
        "testcase_input_filepaths": testcase_input_filepaths,
        "output_filepaths": output_filepaths,
    }

    for appliance_id in appliance_ids:
        updated_filepaths = replace_placeholder_in_filepaths(filepaths, "yyyyy", appliance_id)

        test_one_appliance_instance(
             gpt_model_type,appliance_type, appliance_id, updated_filepaths["instance_info_filepaths"], updated_filepaths["reasoning_filepaths"], template_code_filepaths,
            updated_filepaths["testcase_input_filepaths"], updated_filepaths["output_filepaths"],
            prompt_filepaths,
            trial_rounds_per_testcase, verbose=verbose
        ) 

def test_all_appliance_types(
gpt_model_type, instance_info_filepaths, reasoning_filepaths, template_code_filepaths, testcase_input_filepaths, output_filepaths, prompt_filepaths, trial_rounds_per_testcase, verbose = False):

    parent_dir = os.path.dirname(os.path.dirname(instance_info_filepaths["oracle_appliance_code_filepath"]))
    appliance_types = os.listdir(parent_dir)
    
    filepaths = {
        "instance_info_filepaths": instance_info_filepaths,
        "reasoning_filepaths": reasoning_filepaths, 
        "testcase_input_filepaths": testcase_input_filepaths,
        "output_filepaths": output_filepaths,
    }

    for appliance_type in appliance_types:
        updated_filepaths = replace_placeholder_in_filepaths(filepaths, "xxxxx", appliance_type)
        
        test_one_appliance_type(
            gpt_model_type,appliance_type, 
            updated_filepaths["instance_info_filepaths"], updated_filepaths["reasoning_filepaths"], template_code_filepaths,
            updated_filepaths["testcase_input_filepaths"], updated_filepaths["output_filepaths"],
            prompt_filepaths,
            trial_rounds_per_testcase, verbose=verbose
        )

def test_one_appliance_instance_multiple_testcases(gpt_model_type, appliance_type, appliance_id, testcase_difficulty, reasoning_filepaths,  user_manual_filepath, action_option_filepath, oracle_appliance_code_filepath, template_code_filepaths, testcase_input_filepath, testcases_result_filepaths, prompt_filepaths,grounding_mapping_filepath, trial_rounds_per_testcase, verbose = False):

    # update world model specific to command.
    # update goal state. 
    # then propose   

    testcase_info_list = extract_list_from_file(testcase_input_filepath) 
    testcases_info = sorted(testcase_info_list, key=lambda x: x['id']) 
    for testcase_info in testcases_info:
        question_id = str(testcase_info["id"])
        # testcase_difficulty : ["easy", "hard", "ambi"]:
        # appliance_type: ["_1_microwave", "_2_washing_machine", "_3_rice_cooker", "_4_air_purifier"]
        # appliance_id : ["1", "2", "3", "4", "5"]
        # question_id : ["1", "2", "3", "4", "5"]

        # Microwave: 1, 2, 3 || 0, 4
        # Washing machine: 0, 2, 3 || 
        # Rice cooker: 0, 2, 4 || 0, 2
        # Air purifier: 1, 2, 3 || 0, 4
        # Dehumidifier: run on command 2 for testing
        if not (appliance_type == "_1_dehumidifier" and appliance_id == "2" and question_id in ["3"]):
            #print("processing: ", appliance_type, appliance_id, testcase_difficulty, question_id)
            continue
        print("processing: ", appliance_type, appliance_id, testcase_difficulty, question_id)
        testcases_result_filepaths_specific = replace_placeholder_in_filepaths(testcases_result_filepaths, "zzzzz", question_id)
        test_one_single_testcase_multiple_trials(gpt_model_type,appliance_type, appliance_id, question_id, reasoning_filepaths, user_manual_filepath, action_option_filepath, oracle_appliance_code_filepath, template_code_filepaths, testcase_info, testcases_result_filepaths_specific,prompt_filepaths, grounding_mapping_filepath,  trial_rounds_per_testcase, verbose = verbose)
        
def test_one_single_testcase_multiple_trials(gpt_model_type, appliance_type, appliance_id, question_id, reasoning_filepaths,user_manual_filepath, action_option_filepath, oracle_appliance_code_filepath, template_code_filepaths, testcase_info, testcases_result_filepaths,prompt_filepaths, grounding_mapping_filepath, trial_rounds_per_testcase, verbose = False):

    print("processing: ", appliance_type, appliance_id, question_id)
    for i in range(trial_rounds_per_testcase):
        print("trial: ", i+1)
        updated_testcases_result_filepaths = replace_placeholder_in_filepaths(testcases_result_filepaths, "wwwww", str(i+1))
        test_one_single_testcase_single_trial(gpt_model_type,appliance_type, appliance_id, question_id, reasoning_filepaths,user_manual_filepath, action_option_filepath, oracle_appliance_code_filepath, template_code_filepaths, testcase_info, updated_testcases_result_filepaths, prompt_filepaths, grounding_mapping_filepath, verbose = verbose)
        




def test_one_appliance_instance(gpt_model_type, appliance_type, appliance_id, instance_info_filepaths, reasoning_filepaths, template_code_filepaths, testcase_input_filepaths, output_filepaths, prompt_filepaths, trial_rounds_per_testcase, verbose = False):

    # for one appliance instance, extract its labels, variables, actions, world model. 
    control_panel_label_details_filepath = reasoning_filepaths["control_panel_label_details"]
    proposed_variables_filepath = reasoning_filepaths["proposed_variables"]
    proposed_features_filepath = reasoning_filepaths["proposed_features"]
    user_manual_filepath = instance_info_filepaths["user_manual_filepath"]
    action_option_filepath = instance_info_filepaths["action_option_filepath"]
    oracle_appliance_code_filepath = instance_info_filepaths["oracle_appliance_code_filepath"]
    grounding_mapping_filepath = instance_info_filepaths["grounding_mapping_filepath"]

    # Allow dehumidifier for testing
    #if not any(s in f"{appliance_type}/{appliance_id}" for s in ["_1_dehumidifier/1", "_1_dehumidifier/2", "_3_rice_cooker/5"]):
    #    return 

    # Only print verbose messages for the appliance we're actually processing
    # Currently processing: _1_dehumidifier/2/question 2
    is_processing_appliance = (appliance_type == "_1_dehumidifier" and appliance_id == "2")
    verbose_for_setup = verbose and is_processing_appliance

    extract_control_panel_labels(gpt_model_type,instance_info_filepaths["observations_dir"], appliance_type, appliance_id, control_panel_label_details_filepath,instance_info_filepaths["control_panel_element_names_filepath"],  use_history = True )

    define_variables(gpt_model_type,action_option_filepath, user_manual_filepath, control_panel_label_details_filepath, prompt_filepaths["define_variables"], template_code_filepaths[1], proposed_variables_filepath, "", use_history = True, verbose = verbose_for_setup)

    define_feature_list(gpt_model_type,action_option_filepath, proposed_variables_filepath, user_manual_filepath, prompt_filepaths["define_feature_list"], proposed_features_filepath, template_code_filepaths[2], prompt_filepaths["verify_feature_list"], prompt_filepaths["verify_meta_actions"], "", verbose, use_history = True) 
    define_world_model(gpt_model_type,action_option_filepath, proposed_variables_filepath, proposed_features_filepath, user_manual_filepath, prompt_filepaths["define_world_model"], reasoning_filepaths["proposed_world_model"], template_code_filepaths[1], template_code_filepaths[2], template_code_filepaths[3], "", use_history = True, verbose = verbose_for_setup)

    #easy_testcase_output_filepaths = replace_placeholder_in_filepaths(output_filepaths, "hhhhh", "_1_easy_testcases")
    hard_testcase_output_filepaths = replace_placeholder_in_filepaths(output_filepaths, "hhhhh", "_2_hard_testcases")
    ambiguous_testcase_output_filepaths = replace_placeholder_in_filepaths(output_filepaths, "hhhhh", "_3_ambiguous_testcases")
    var_testcase_output_filepaths = replace_placeholder_in_filepaths(output_filepaths, "hhhhh", "_1_var_testcases")

    test_one_appliance_instance_multiple_testcases(gpt_model_type,appliance_type, appliance_id, "var", reasoning_filepaths, user_manual_filepath,  action_option_filepath, oracle_appliance_code_filepath, template_code_filepaths, testcase_input_filepaths["var_testcase_input_filepath"], var_testcase_output_filepaths, prompt_filepaths, grounding_mapping_filepath, trial_rounds_per_testcase, verbose =verbose)
    





def test_one_single_testcase_single_trial(gpt_model_type, appliance_type, appliance_id, question_id, reasoning_filepaths,user_manual_filepath, action_option_filepath, oracle_appliance_code_filepath, template_code_filepaths, testcase_info, testcases_result_filepaths, prompt_filepaths,grounding_mapping_filepath, verbose = False):


    command_string = testcase_info["command"]

    log_record_filepath = testcases_result_filepaths["log_record"]
    raw_output_filepath = testcases_result_filepaths["raw_output"]

    log_record = {}
    log_record["command_id"] = testcase_info["id"]
    log_record["command_string"] = command_string
    log_record["ground_truth_goal_state"] = testcase_info["important_target_states"] 
    execution_history = []

    # if the given file does not exists, directly return zero. 
    generated_code_filepaths = [reasoning_filepaths["proposed_variables"], reasoning_filepaths["proposed_features"], reasoning_filepaths["proposed_world_model"]]
    if not check_reasoning_file_existance(generated_code_filepaths, log_record, log_record_filepath):
        return 
    
    generate_world_model_specific_to_command(gpt_model_type, prompt_filepaths,action_option_filepath, reasoning_filepaths, template_code_filepaths[1:], testcases_result_filepaths, user_manual_filepath, command_string, use_history = True)

    
    if not check_reasoning_file_existance([testcases_result_filepaths["world_model_specific_to_command"]], log_record, log_record_filepath):
        return 
    
    # if the world model file does not exists, return zero.
    # Use planning-based goal state generation instead of GPT-only
    # Include _0_search.py (first file) for AStarSearch class
    generate_goal_state_with_planning(gpt_model_type, prompt_filepaths["generate_goal_state"], testcases_result_filepaths, template_code_filepaths, generated_code_filepaths, command_string, user_manual_filepath, testcases_result_filepaths["world_model_specific_to_command"], prompt_filepaths=prompt_filepaths, use_history = True) 
    
    # Check for goal_state file (now generated for compatibility)
    if not check_reasoning_file_existance([testcases_result_filepaths["goal_state"]], log_record, log_record_filepath):
        return 
    
    oracle_appliance_code = prepare_oracle_simulator(template_code_filepaths[1:], oracle_appliance_code_filepath)
    
    generated_appliance_code, generated_files = prepare_generated_simulator(template_code_filepaths[0], generated_code_filepaths, testcases_result_filepaths) 
    
    generated_appliance_code = load_generated_code(generated_files[:3])
    generated_goal_code = load_generated_code(generated_files)
    appliance_simulator, current_state_simulator, goal_state_simulator, feature_sequence_from_goal, AStarSearch = load_oracle_generated_and_goal_simulator(oracle_appliance_code, generated_appliance_code, generated_goal_code)
    
    # Load feature_sequence from the separate file if it exists
    feature_sequence_filepath = testcases_result_filepaths["feature_sequence"]
    if os.path.exists(feature_sequence_filepath):
        feature_sequence_globals = {}
        with open(feature_sequence_filepath, 'r') as f:
            feature_sequence_code = f.read()
        exec(feature_sequence_code, feature_sequence_globals)
        feature_sequence = feature_sequence_globals.get('feature_sequence', None)
        if feature_sequence is None:
            print(f"Warning: feature_sequence not found in {feature_sequence_filepath}, using empty list")
            feature_sequence = []
    else:
        print(f"Warning: feature_sequence file not found at {feature_sequence_filepath}, using empty list")
        feature_sequence = []


    initial_state_string = str(appliance_simulator)
    print("initial appliance state: ", initial_state_string)
    print(f"\ncurrent_state_simulator when it is just created: \n\n {current_state_simulator}")
    print("\ngoal state: ", goal_state_simulator)
    
    # Extract changing_variables from goal_state_code (needed for tracking successfully_set_variables)
    goal_state_code_content = load_string_from_file(testcases_result_filepaths["goal_state"])
    changing_variables = []
    pattern = r"goal_state\.(variable_[a-zA-Z0-9_]+)\."
    matches = re.findall(pattern, goal_state_code_content)
    changing_variables = list(set(matches))
    print(f"Extracted changing_variables: {changing_variables}")
    
    # Save initial state simulators for resetting during replanning
    initial_appliance_simulator = copy.deepcopy(appliance_simulator)
    initial_current_state_simulator = copy.deepcopy(current_state_simulator)

    actions = [action for action in dir(current_state_simulator) if action.startswith(('press_', 'turn_')) and callable(getattr(current_state_simulator, action))]
    feature_list = current_state_simulator.feature.feature_list 

    # Reset to initial state before executing the selected feature sequence
    appliance_simulator.reset()
    current_state_simulator.reset()
    print("Reset to initial state before executing feature sequence")

    step_index = 0 
    past_actions = []
    reached_goal = None 
    has_error = False  
    
    # Track which variables have been successfully set (confirmed by GPT)
    successfully_set_variables = set()

    # Log initial plan
    initial_plan_record = {
        "step_index": 0,
        "plan_type": "initial",
        "plan": feature_sequence,
        "plan_status": "loaded" if feature_sequence else "empty"
    }
    execution_history.append(initial_plan_record)

    ############################
    # required outputs:      
    # log record: 
    #       index, proposed action, reasoning, grounded action, current observation, mismatch? if mismatch.
    # 
    # > < 
    # 
    #  
    feature_progress_index = 0
    just_replanned = False  # Flag to track if we just replanned and need to skip increment
    while feature_progress_index < len(feature_sequence):
        if has_error == True:
            break 
        current_feature = feature_sequence[feature_progress_index]
        print("current feature: ", current_feature)
        current_feature_info = feature_list[current_feature]

        subgoal_simulator = copy.deepcopy(current_state_simulator)
        feedbacks = []
        
        for step_info in current_feature_info:
            if has_error:
                break 
            print("step_info: ", step_info)
            current_action = step_info["actions"][0]
            current_action = (current_action, 1)
            if (not hasattr(current_state_simulator, "meta_actions_dict")) or (current_action[0] not in current_state_simulator.meta_actions_dict.values()):
                print(f"executing action: {current_action}")

                step_index, appliance_simulator, current_state_simulator, has_error, execution_history, feedbacks = execute_action(current_action, appliance_simulator, current_state_simulator, grounding_mapping_filepath, step_index, execution_history, feedbacks, verbose) 
                past_actions.append(current_action)

                if has_error:
                    print("has error")
                    break
                
                
            if "variable" not in step_info:
                continue 

            modified_code_attempt = 0 
            reached_goal = False 
            allowed_modification_trials = 2
            while not reached_goal:
                
                if has_error:
                    break

                variable_name = step_info["variable"]
                subgoal_variable = goal_state_simulator.get_variable_by_name(variable_name)
                subgoal_variable_value = goal_state_simulator.get_variable_value(variable_name)
                goal_state_string = f"We want to have the variable: {variable_name} to have a value of {subgoal_variable_value}. "
                print("goal state string: ", goal_state_string)
                setattr(subgoal_simulator, variable_name, subgoal_variable)

                if subgoal_variable is None:
                    print(f"variable {variable_name} is not in the simulator attributes, this should not happen, code has bug, return error")
                    break

                actions = step_info["actions"]

                # here check for mismatch. other places do not need to check for mismatch.
                reached_goal = None 

                print(f"subgoal_simulator (current_state with goal variable set): {subgoal_simulator}")
                print(f"current_state_simulator (after precondition action): {current_state_simulator}")
                print(f"variable_name: {variable_name}")
                print(f"actions: {actions}")
                print(f"astarsearch: {AStarSearch}")
                astar = AStarSearch(current_state_simulator, subgoal_simulator, actions, [variable_name], current_feature, verbose=False)
                planning_result = astar.search()
                planning_result = compress_planning_result(planning_result)
                print("planning_result: ", planning_result)

                # Log planning result as a separate entry
                plan_record = {
                    "step_index": step_index,
                    "plan_type": "feature_planning",
                    "feature": current_feature,
                    "variable": variable_name,
                    "plan": planning_result if planning_result else None,
                    "plan_status": "found" if planning_result else "failed"
                }
                execution_history.append(plan_record)

                if planning_result is None:
                    reached_goal = False
                    has_error = True 
                    print(f"planning failed, generated flawed transition dynamics")
                    current_step_record = {}
                    current_step_record["step_index"] = step_index
                    current_step_record["error_message"] = "planning failed, generated model has flawed transition dynamics"
                    current_step_record["plan"] = None
                    current_step_record["plan_status"] = "failed"
                    execution_history.append(current_step_record)
                    break
                    

                before_action_state = str(current_state_simulator)
                # Save a deep copy of the simulator before action to check if variable changed
                simulator_before_action = copy.deepcopy(current_state_simulator)
                
                if len(planning_result) > 0:
                    for current_action in planning_result: 
                        step_index, appliance_simulator, current_state_simulator, has_error, execution_history, feedbacks = execute_action(current_action, appliance_simulator, current_state_simulator, grounding_mapping_filepath, step_index, execution_history, feedbacks, verbose)

                        if has_error:
                            continue                   
                    
                if len(feedbacks) > 3:
                    feedbacks = feedbacks[-3:]
                print("feedbacks: ", feedbacks)
                reached_goal, reached_goal_details = check_state_reached(gpt_model_type, prompt_filepaths["decide_mismatch"], template_code_filepaths[1:] + generated_files, prompt_filepaths["distill_feedback"], goal_state_string, feedbacks[-1], command_string, verbose = False)
                
                if reached_goal:
                    # Variable was successfully set - add to successfully_set_variables
                    if "variable" in step_info:
                        variable_name = step_info["variable"]
                        if variable_name in changing_variables:
                            successfully_set_variables.add(variable_name)
                            print(f"Variable {variable_name} successfully set and confirmed. Added to successfully_set_variables: {successfully_set_variables}")
                    if len(planning_result) > 0:
                        past_actions += planning_result
                if not reached_goal:
                    print("detecting mismatch!!")
                    execution_history[-1]["mismatch"] = reached_goal_details

                    # if the mismatch occurs because of number pads, there is no need to debug, just return visual grounding error. 
                    if hasattr(current_state_simulator, "meta_actions_dict") and step_info["actions"][0] in current_state_simulator.meta_actions_dict.values():
                        print("mismatch detected due to number pad visual grounding errors, skipping debug, terminates")
                        has_error = True
                        break
                    if modified_code_attempt > allowed_modification_trials:
                        print(f"modify code more than {allowed_modification_trials} times, return error")
                        break
                    
                    feedback_unrelated_from_reason = False
                    if reached_goal_details and isinstance(reached_goal_details, str):
                        reason_lower = reached_goal_details.lower()
                        if "unrelated" in reason_lower or "does not provide any information about" in reason_lower or "does not mention" in reason_lower:
                            feedback_unrelated_from_reason = True
                            print(f"Feedback determined to be unrelated based on reason: {reached_goal_details}")
                    goal_state_code_content = load_string_from_file(testcases_result_filepaths["goal_state"])
                    variable_changed, value_before, value_after = check_variable_changed(
                        simulator_before_action, current_state_simulator, variable_name,
                        gpt_model_type, prompt_filepaths, template_code_filepaths, generated_files[:3],
                        command_string, goal_state_code_content, goal_state_simulator, verbose=False
                    )
                    
                    if not variable_changed and len(feedbacks) > 0:
                        feedback_str = str(feedbacks[-1])
                        if variable_name == "variable_mode" and "variable_operating_mode" in feedback_str:
                            match = re.search(r"variable_operating_mode['\"]?\s*:\s*['\"]?([^,'\"]+)", feedback_str, re.IGNORECASE)
                            if match:
                                feedback_value = match.group(1).strip().strip("'\"")
                                if value_before and feedback_value.upper() != str(value_before).upper():
                                    variable_changed = True
                                    value_after = feedback_value
                                    print(f"Variable changed detected from feedback: {variable_name} changed from {value_before} to {value_after} (found in feedback as variable_operating_mode)")
                    
                    feedback_unrelated_from_simulator = not variable_changed
                    feedback_unrelated = feedback_unrelated_from_reason or feedback_unrelated_from_simulator
                    print(f"Variable '{variable_name}' changed: {variable_changed} (before: {value_before}, after: {value_after})")
                    print(f"Feedback unrelated from reason: {feedback_unrelated_from_reason}, from simulator: {feedback_unrelated_from_simulator}")
                    print(f"Feedback unrelated to goal variable: {feedback_unrelated}")
                    
                    if feedback_unrelated:
                        print("Feedback is unrelated to goal variable - this indicates a state graph issue, not a model issue.")
                        print("Updating state graph with invalid transition and resetting to initial state...")
                        
                        generated_goal_code = load_generated_code(generated_files)
                        goal_state_code_content = load_string_from_file(testcases_result_filepaths["goal_state"])
                        changing_variables = []
                        pattern = r"goal_state\.(variable_[a-zA-Z0-9_]+)\."
                        matches = re.findall(pattern, goal_state_code_content)
                        changing_variables = list(set(matches))
                        
                        variable_to_features = {}
                        for feature_name, feature_steps in feature_list.items():
                            for step_info_feat in feature_steps:
                                if "variable" in step_info_feat:
                                    var_name = step_info_feat["variable"]
                                    if var_name not in variable_to_features:
                                        variable_to_features[var_name] = []
                                    if feature_name not in variable_to_features[var_name]:
                                        variable_to_features[var_name].append(feature_name)
                        
                        def observe_to_state_temp(successfully_set_vars, changing_vars):
                            """Observe state as tuple for invalid transition recording.
                            Variables in successfully_set_vars are state 1, others are state 0.
                            """
                            state_bits = []
                            for var_name in changing_vars:
                                if var_name in successfully_set_vars:
                                    state_bits.append(1)  # Variable successfully set and confirmed
                                else:
                                    state_bits.append(0)  # Variable not set yet (initial state)
                            return tuple(state_bits)
                        
                        state_before_failed_action = observe_to_state_temp(successfully_set_variables, changing_variables)
                        print(f"Observed state before failed action: {state_before_failed_action}")
                        print(f"  Successfully set variables: {successfully_set_variables}")
                        print(f"  Changing variables: {changing_variables}")
                        invalid_transitions = set([(state_before_failed_action, current_feature)])
                        print(f"Recording invalid transition: state {state_before_failed_action} --[{current_feature}]--> (stays in same state, precondition not met)")
                        
                        print("Resetting both appliance_simulator and current_state_simulator to initial state...")
                        appliance_simulator = copy.deepcopy(initial_appliance_simulator)
                        current_state_simulator = copy.deepcopy(initial_current_state_simulator)
                        appliance_simulator.reset()
                        current_state_simulator.reset()
                        successfully_set_variables = set()
                        print("Reset complete. Replanning from initial state...")
                        print(f"  Reset successfully_set_variables to empty: {successfully_set_variables}")
                        
                        initial_state_for_planning = copy.deepcopy(initial_current_state_simulator)
                        initial_state_for_planning.reset()
                        
                        # Replan from initial state with updated state graph (invalid transitions)
                        print(f"Replanning from initial state for variables: {changing_variables}")
                        new_feature_sequence = find_feature_sequence_by_planning(
                            initial_state_for_planning, goal_state_simulator, feature_list,
                            changing_variables, variable_to_features, AStarSearch,
                            save_sequences_filepath=None,
                            gpt_model_type=gpt_model_type,
                            prompt_filepaths=prompt_filepaths,
                            template_code_filepaths=template_code_filepaths,
                            generated_code_filepaths=generated_files[:3],
                            command_string=command_string,
                            goal_state_code=goal_state_code_content,
                            invalid_transitions=invalid_transitions,
                            verbose=False
                        )
                        
                        # Calculate old plan before updating
                        old_plan = feature_sequence.copy()
                        
                        if new_feature_sequence is None or len(new_feature_sequence) == 0:
                            print("Replanning failed - no valid feature sequence found from initial state")
                            has_error = True
                            replan_record = {
                                "step_index": step_index,
                                "plan_type": "replanning",
                                "replan_status": "failed",
                                "old_plan": old_plan,
                                "new_plan": None,
                                "replan_reason": "feedback_unrelated_to_goal_variable",
                                "error_message": "State graph update failed - replanning returned no valid sequence"
                            }
                            execution_history.append(replan_record)
                            break
                        
                        # Replace feature_sequence entirely with the new plan (planning from initial state)
                        feature_sequence = new_feature_sequence
                        print(f"Updated feature_sequence: {feature_sequence}")
                        print(f"Old plan: {old_plan}, New plan from initial state: {new_feature_sequence}")
                        
                        # Reset to start executing the new plan from the beginning
                        feature_progress_index = 0
                        
                        # Reset execution tracking (but keep history)
                        # Note: step_index and past_actions are kept for logging purposes
                        
                        # Log successful replanning as a separate entry
                        replan_record = {
                            "step_index": step_index,
                            "plan_type": "replanning",
                            "replan_status": "success",
                            "old_plan": old_plan,
                            "new_plan": new_feature_sequence,
                            "updated_feature_sequence": feature_sequence,
                            "replan_reason": "feedback_unrelated_to_goal_variable",
                            "replan_from_current_state": True
                        }
                        execution_history.append(replan_record)
                        # Mark current step as reached to exit inner loop, continue with new plan from initial state
                        reached_goal = True
                        just_replanned = True  # Set flag to skip increment
                        print("State graph updated and replanned. Resetting to initial state and starting new plan from beginning.")
                        break
                    
                    # If feedback is related but value is wrong, proceed with calibration
                    # Reset to initial state, then replay previous features, then do focused exploration
                    generated_appliance_code = load_generated_code(generated_files[:3])
                    generated_goal_code = load_generated_code(generated_files)
                    appliance_simulator, current_state_simulator, goal_state_simulator, feature_sequence_from_goal, AStarSearch = load_oracle_generated_and_goal_simulator(oracle_appliance_code, generated_appliance_code, generated_goal_code)
                    # Reset to initial state
                    appliance_simulator.reset()
                    current_state_simulator.reset()
                    print("Reset to initial state for calibration", flush=True)
                    
                    # Replay all previous features in the plan to get to the right state
                    # Execute features from feature_sequence[0:feature_progress_index]
                    print(f"Replaying previous features: {feature_sequence[0:feature_progress_index]}", flush=True)
                    temp_step_index = 0
                    temp_execution_history = []
                    temp_feedbacks = []
                    for prev_feature_idx in range(feature_progress_index):
                        prev_feature = feature_sequence[prev_feature_idx]
                        print(f"Replaying feature: {prev_feature}", flush=True)
                        prev_feature_info = feature_list[prev_feature]
                        
                        for prev_step_info in prev_feature_info:
                            prev_action = prev_step_info["actions"][0]
                            prev_action = (prev_action, 1)
                            
                            # Execute the action
                            if (not hasattr(current_state_simulator, "meta_actions_dict")) or (prev_action[0] not in current_state_simulator.meta_actions_dict.values()):
                                temp_step_index, appliance_simulator, current_state_simulator, temp_has_error, temp_execution_history, temp_feedbacks = execute_action(prev_action, appliance_simulator, current_state_simulator, grounding_mapping_filepath, temp_step_index, temp_execution_history, temp_feedbacks, verbose=False)
                            
                            # If this step has a variable, we need to plan and execute
                            if "variable" in prev_step_info:
                                prev_variable_name = prev_step_info["variable"]
                                prev_subgoal_variable = goal_state_simulator.get_variable_by_name(prev_variable_name)
                                prev_subgoal_simulator = copy.deepcopy(current_state_simulator)
                                setattr(prev_subgoal_simulator, prev_variable_name, prev_subgoal_variable)
                                
                                prev_actions = prev_step_info["actions"]
                                prev_astar = AStarSearch(current_state_simulator, prev_subgoal_simulator, prev_actions, [prev_variable_name], prev_feature, verbose=False)
                                prev_planning_result = prev_astar.search()
                                prev_planning_result = compress_planning_result(prev_planning_result)
                                
                                if prev_planning_result:
                                    for prev_planned_action in prev_planning_result:
                                        temp_step_index, appliance_simulator, current_state_simulator, temp_has_error, temp_execution_history, temp_feedbacks = execute_action(prev_planned_action, appliance_simulator, current_state_simulator, grounding_mapping_filepath, temp_step_index, temp_execution_history, temp_feedbacks, verbose=False)
                    
                    print(f"Finished replaying previous features. Current state: {current_state_simulator}", flush=True)
                    print("currently, here are the past actions taken: ", past_actions, flush=True)
                    
                    # Now do focused exploration: repeatedly execute the current feature's action until a repeat is seen
                    print(f"Starting focused exploration for current feature '{current_feature}' action: {step_info['actions'][0]}", flush=True)
                    debug_record_last_step, execution_history_from_debug, _, = obtain_debug_record((step_info["actions"][0],1), appliance_simulator, current_state_simulator, grounding_mapping_filepath, temp_step_index, temp_execution_history, verbose = False)
                    # debug_record should be empty list since we're only recording the focused exploration
                    debug_record = []
                    
                    if len(debug_record) > 1:
                        debug_record = [debug_record[-1]]
                    debug_record += debug_record_last_step
                    
                    modified_code_attempt += 1
                    print(f"Attempting calibration (attempt {modified_code_attempt}/{allowed_modification_trials})...")
                    
                    primary_action_for_calibration = (step_info["actions"][0], 1)
                    try:
                        current_observation = None
                        if execution_history_from_debug and len(execution_history_from_debug) > 0:
                            last_entry = execution_history_from_debug[-1]
                            if isinstance(last_entry, dict) and "current_observation" in last_entry:
                                current_observation = last_entry["current_observation"]
                        
                        if current_observation is None:
                            for entry in reversed(execution_history):
                                if isinstance(entry, dict) and "current_observation" in entry:
                                    current_observation = entry["current_observation"]
                                    break
                        
                        if current_observation is None:
                            if len(feedbacks) > 0:
                                current_observation = feedbacks[-1]
                            else:
                                current_observation = str(appliance_simulator)
                        
                        calibration_successful = calibrate_current_value(gpt_model_type,prompt_filepaths["calibrate_current_value"], variable_name, debug_record, prompt_filepaths["define_variables"], template_code_filepaths[1:], generated_files[:3], str(primary_action_for_calibration), before_action_state, goal_state_string, current_observation,prompt_filepaths["generate_record_sequence"], prompt_filepaths["correct_world_model"], "temp_generated_variable.py", "temp_generated_world_model.py", verbose = False)
                        print(f"Calibration result: {calibration_successful}")
                    except Exception as e:
                        print(f"Error during calibration: {e}")
                        calibration_successful = False
                    
                    if calibration_successful: 
                        original_goal_code = load_string_from_file("temp_goal.py")
                        
                        
                        updated_goal = generate_updated_goal(gpt_model_type, template_code_filepaths[1:] + generated_files[:3], [template_code_filepaths[0]]+ generated_files[:2], original_goal_code, variable_name, command_string, prompt_filepaths["update_goal_state"],  prompt_filepaths["generate_goal_state"], "temp_goal.py",verbose = False)
                        if updated_goal is None:
                            print("Fail to update the goal given calibrated code, calibration failed.")
                            has_error = True
                            execution_history[-1]["error_message"] = "detect mismatch, but calibration failed, goal state can not be updated."
                            break
                        
                        generated_appliance_code = load_generated_code(generated_files[:3])
                        generated_appliance_code = load_generated_code(generated_files[:3])
                        generated_goal_code = load_generated_code(generated_files)
                        appliance_simulator, current_state_simulator, goal_state_simulator, feature_sequence_from_goal, AStarSearch = load_oracle_generated_and_goal_simulator(oracle_appliance_code, generated_appliance_code, generated_goal_code)
                        # Reset to initial state
                        appliance_simulator.reset()
                        current_state_simulator.reset()
                        print("Reset to initial state after calibration (not replaying past actions)", flush=True)

                        # Reset the calibrated variable to its initial value (from the calibrated definition)
                        # This ensures AStarSearch plans from the initial state (0) to the goal, not from the current state (45)
                        try:
                            template_code = ""
                            if os.path.exists("temp_imports.py"):
                                template_code = load_string_from_file("temp_imports.py")
                            elif template_code_filepaths:
                                template_code = load_string_from_file(template_code_filepaths[0])
                            
                            calibrated_var_code = load_string_from_file("temp_generated_variable.py")
                            var_ns = {}
                            if template_code:
                                exec(template_code, var_ns)
                            exec(calibrated_var_code, var_ns)
                            calibrated_var = var_ns.get(variable_name, None)
                            if calibrated_var is not None:
                                initial_value = calibrated_var.get_current_value()
                                current_var = current_state_simulator.get_variable_by_name(variable_name)
                                if current_var is not None:
                                    current_var.set_current_value(initial_value)
                                    print(f"Reset {variable_name} to initial value {initial_value} after calibration (was planning from current state, now planning from initial state)", flush=True)
                        except Exception as e:
                            print(f"Warning: Could not reset variable to initial value after calibration: {e}", flush=True)

                        print("past actions: ", past_actions)
                        print(f"#### after updating goal and var, reverting to previous state, \n appliance simulator: {appliance_simulator} \n current state simulator: {current_state_simulator} \n goal state simulator: {goal_state_simulator}")

                        feature_progress_index = 0
                        successfully_set_variables = set()
                        just_replanned = True
                        past_actions = []
                        print("Reset feature_progress_index to 0 to start from first feature after calibration", flush=True)

                        reached_goal = True
                        modified_code_attempt += 1
                        break
                    
                    else:
                        print("There is a mismatch between simulation and real world, but calibration of variable definition failed.")
                        has_error = True
                        execution_history[-1]["error_message"] = "mismatch detected, but variable definition calibration failed."
                        break
                
                    
                print("goal state reached:", reached_goal)
                
                if just_replanned and feature_progress_index == 0:
                    print("Breaking out of current feature loop to restart from first feature after calibration", flush=True)
                    break
                
            if has_error or reached_goal != True or modified_code_attempt > allowed_modification_trials:
                if modified_code_attempt >= 3:
                    execution_history[-1]["error_message"] = "mismatch detected, but 3 trials of calibration still cannot achieve the goal."
                print(f"resolution failed or goal not reached or modify code more than {allowed_modification_trials} times.")
                break

        if has_error or reached_goal != True or modified_code_attempt > allowed_modification_trials:
            break
        
        if just_replanned:
            just_replanned = False
        else:
            feature_progress_index += 1


    appliance_current_state = appliance_simulator.get_state()
    log_record["executed_goal_state"] = appliance_current_state
    log_record["execution_history"] = execution_history
    score, score_comments = generate_score(appliance_current_state, testcase_info)
    log_record["score"] = score
    log_record["score_comments"] = score_comments

    # write the log record as a json file 
    create_or_replace_path(log_record_filepath)
    with open(log_record_filepath, 'w') as f:
        json.dump(log_record, f, indent = 4)

    log_file_path = "code/simulated/paper_exp/baselines_v1/log.out"
    if os.path.exists(log_file_path):
        shutil.copyfile(log_file_path, raw_output_filepath)

if __name__ == "__main__":
    # srun -u -o "log.out" -w crane5 --mem=20000 --gres=gpu:1 --cpus-per-task=8 --job-name "vlm" python3 
    
    # Automatically redirect output to log file
    import sys
    import threading
    
    log_file_path = os.path.join(os.path.dirname(__file__), "log.out")
    log_file = open(log_file_path, "w", buffering=1)  # Line buffering for sequential output
    
    # Lock to ensure sequential writes
    write_lock = threading.Lock()
    
    # Create a class that writes to both file and console sequentially
    class TeeOutput:
        def __init__(self, file, console):
            self.file = file
            self.console = console
            self.lock = write_lock
        
        def write(self, text):
            # Use lock to ensure writes are sequential
            with self.lock:
                if text:
                    try:
                        # Write to file first, then console, to ensure file has complete output
                        self.file.write(text)
                        self.file.flush()  # Flush immediately to ensure sequential order
                        self.console.write(text)
                        self.console.flush()  # Flush console too
                    except (BrokenPipeError, OSError) as e:
                        # Handle broken pipe gracefully - just write to file if console is closed
                        if isinstance(e, BrokenPipeError):
                            try:
                                self.file.write(text)
                                self.file.flush()
                            except:
                                pass
                        else:
                            raise
        
        def flush(self):
            with self.lock:
                self.file.flush()
                self.console.flush()
        
        def __getattr__(self, name):
            # Delegate other attributes to the file object
            return getattr(self.file, name)
    
    # Redirect stdout and stderr to both file and console
    original_stdout = sys.stdout
    original_stderr = sys.stderr
    sys.stdout = TeeOutput(log_file, original_stdout)
    sys.stderr = TeeOutput(log_file, original_stderr)
    
    try:
        # This File evaluates: Planning-based macro action sequence generation
        trial_rounds_per_testcase = 1
        gpt_model_type = "gpt-4o-2024-11-20" # "gpt-4o-2024-11-20"
        machine_type = '_1_dehumidifier'
        machine_id = "2"
        testcase_difficulty = "var"
        question_id = "2"
        #######################
        # Available Info 
        #######################
        # Get workspace root by finding the directory that contains both "code" and "dataset"
        current_dir = os.path.abspath(os.path.dirname(__file__))
        workspace_root = current_dir
        # Go up directories until we find one that contains both "code" and "dataset"
        for _ in range(10):  # Max 10 levels up
            if os.path.exists(os.path.join(workspace_root, "code")) and os.path.exists(os.path.join(workspace_root, "dataset")):
                break
            parent = os.path.dirname(workspace_root)
            if parent == workspace_root:  # Reached filesystem root
                break
            workspace_root = parent
        # Fallback: use current working directory if we're already in the workspace
        if not (os.path.exists(os.path.join(workspace_root, "code")) and os.path.exists(os.path.join(workspace_root, "dataset"))):
            workspace_root = os.getcwd()
        
        # appliance observations 
        observations_dir = os.path.join(workspace_root, "dataset/simulated/_2_control_panel_images/_1_selected/xxxxx/")
        # control panel element names 
        control_panel_element_names_filepath = os.path.join(workspace_root, f'dataset/simulated/_1_user_manual/_3_extracted_control_panel_element_names/{gpt_model_type}/xxxxx/_yyyyy.py')

        # user manual text 
        user_manual_filepath = os.path.join(workspace_root, "dataset/simulated/_1_user_manual/_2_text/xxxxx/_yyyyy.txt")

        # appliance simulator 
        template_code_root = os.path.join(workspace_root, "code/simulated/samples")
        template_code_filepaths = [os.path.join(template_code_root, f) for f in ["_0_search.py", "_1_variables.py", "_2_features.py", "_3_actions.py"]]
        oracle_appliance_code_filepath = os.path.join(workspace_root, "dataset/simulated/_3_simulators/_4_simulators_with_states_and_display/xxxxx/_yyyyy.py")

        # proposed_actions  
        grounding_mapping_filepath = os.path.join(workspace_root, f"dataset/simulated/_4_visual_grounding/{gpt_model_type}/_1_action_names/_3_proposed_to_oracle_action_mapping/xxxxx/yyyyy.json")
        action_option_filepath = os.path.join(workspace_root, f'dataset/simulated/_4_visual_grounding/{gpt_model_type}/_1_action_names/_1_proposed_action_names/xxxxx/_yyyyy.txt')

        instance_info_filepaths = {
            "observations_dir": observations_dir,
            "control_panel_element_names_filepath": control_panel_element_names_filepath,
            "user_manual_filepath": user_manual_filepath,
            "oracle_appliance_code_filepath": oracle_appliance_code_filepath,
            "grounding_mapping_filepath": grounding_mapping_filepath,
            "action_option_filepath": action_option_filepath
        }

        # testcase input data
        testcase_input_root_dir = os.path.join(workspace_root, "dataset/simulated/_3_simulators/_5_testcases/hhhhh/xxxxx/_yyyyy.py")
        testcase_input_filepaths = {
            "var_testcase_input_filepath": testcase_input_root_dir.replace("hhhhh", "_4_testcases_var_formatted"),
        }

        # prompt
        prompt_root_dir = os.path.join(workspace_root, "code/simulated/prompts/paper_exp/baselines_v1/_4_M_SR_MA_plan_macro")
        prompt_filepaths = {
        "define_variables": os.path.join(prompt_root_dir, "_0_define_variables.txt"),
        "define_feature_list": os.path.join(prompt_root_dir, "_1_define_feature_list.txt"),
        "verify_feature_list": os.path.join(prompt_root_dir, "_2_verify_feature_list.txt"),
        "verify_meta_actions": os.path.join(prompt_root_dir, "_3_verify_meta_actions.txt"),
        "define_world_model": os.path.join(prompt_root_dir, "_4_define_world_model.txt"),
        "make_world_model_specific_to_command": os.path.join(prompt_root_dir, "_5_regenerate_model.txt"),
        "generate_goal_state": os.path.join(prompt_root_dir, "_6_generate_goal_state.txt"),
        "decide_mismatch": os.path.join(prompt_root_dir, "_7_decide_mismatch.txt"),
        "distill_feedback": os.path.join(prompt_root_dir, "_8_distill_feedback.txt"),
        "generate_record_sequence": os.path.join(prompt_root_dir, "_9_generate_record_sequence.txt"),
        "calibrate_current_value": os.path.join(prompt_root_dir, "_10_calibrate_current_value.txt"),
        "update_goal_state": os.path.join(prompt_root_dir, "_11_update_goal_state.txt"),
        "correct_world_model": os.path.join(prompt_root_dir, "_12_correct_world_model.txt"),
        }

        ######################
        # Generated Info
        ######################

        reasoning_root_dir = os.path.join(
        workspace_root, f"dataset/simulated/_6_results/_6_paper_exp/baselinesv1/_4_M_SR_MA_plan_macro/{gpt_model_type}/xxxxx/yyyyy/_0_reasoning"
        )

        reasoning_filepaths = {
            "control_panel_label_details": os.path.join(reasoning_root_dir, "_1_control_panel_label_details.txt"),
            "proposed_variables": os.path.join(reasoning_root_dir, "_2_proposed_variables.py"),
            "proposed_features": os.path.join(reasoning_root_dir, "_3_proposed_feature_list.py"),
            "proposed_world_model": os.path.join(reasoning_root_dir, "_4_proposed_world_model.py"),
        }
        # "make_world_model_specific_to_command": os.path.join(reasoning_root_dir, "_5_make_world_model_specific_to_command.py"

        # testcase output result 
        output_root_dir = os.path.join(workspace_root, f"dataset/simulated/_6_results/_6_paper_exp/baselinesv1/_4_M_SR_MA_plan_macro/{gpt_model_type}/xxxxx/yyyyy/hhhhh/zzzzz/wwwww")
        output_filepaths = {
            "world_model_specific_to_command": os.path.join(output_root_dir, "_1_world_model_specific_to_command.py"),
            "goal_state": os.path.join(output_root_dir, "_2_goal_state.py"),
            "goal_state_gpt_only": os.path.join(output_root_dir, "_2a_goal_state_gpt_only.py"),
            "features_set": os.path.join(output_root_dir, "_2b_features_set.py"),
            "all_possible_sequences": os.path.join(output_root_dir, "_2c_all_possible_sequences.py"),
            "feature_sequence": os.path.join(output_root_dir, "_2d_feature_sequence.py"),
            "log_record": os.path.join(output_root_dir, "_3_log_record.json"),
            "raw_output": os.path.join(output_root_dir, "_4_raw_output.txt"),
        }

        # test param 
        trial_rounds_per_testcase = 1

        test_all_appliance_types(gpt_model_type,
            instance_info_filepaths, reasoning_filepaths, # get variables
            template_code_filepaths, testcase_input_filepaths, output_filepaths, prompt_filepaths, trial_rounds_per_testcase, verbose = False)
    finally:
        # Restore stdout/stderr and close log file
        sys.stdout = original_stdout
        sys.stderr = original_stderr
        log_file.close()
