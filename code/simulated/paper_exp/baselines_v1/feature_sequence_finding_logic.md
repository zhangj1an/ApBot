# Feature Sequence Finding Logic

## Overview
The `find_feature_sequence_by_planning` function finds a valid sequence of macro actions (features) that can set all goal variables to their target values. It uses an exhaustive search approach, testing all possible feature sequence permutations until finding one that successfully achieves all goals.

## High-Level Flow

```
1. Generate all valid feature sequence permutations
2. For each permutation:
   a. Reset simulator to initial state
   b. Execute each feature in sequence
   c. For each step in each feature:
      - Execute action once
      - Validate feedback and variable changes
      - Check if goal reached
      - If not reached, attempt calibration and retry
   d. If all variables set correctly → Return this sequence
   e. If any failure → Try next sequence
3. Return None if no valid sequence found
```

## Detailed Steps

### Phase 1: Generate Valid Feature Sequences

1. **Collect All Features**
   - Extract all unique features from `variable_to_features` mapping
   - These are the macro actions that can adjust any goal variable

2. **Filter Sequences**
   - Generate all permutations of features (lengths 1 to max)
   - **Filter**: Only keep sequences where **ALL goal variables** have at least one feature that can adjust them
   - This ensures each sequence has the potential to set all required variables

3. **Save All Sequences**
   - Save all valid permutations to `_2c_all_possible_sequences.py` file
   - This provides a record of all sequences that will be tested

### Phase 2: Test Each Feature Sequence

For each feature sequence permutation:

1. **Initialize State**
   - Reset simulator to initial state (deep copy)
   - Track which variables have been correctly set (`correctly_set_variables`)
   - Initialize tracking variables:
     - `previous_feedback`: Track feedback to detect repetition
     - `calibration_attempts`: Track calibration attempts per variable
     - `previous_variable_values`: Track variable values to detect unchanged values

2. **Execute Each Feature in Sequence**

   For each feature in the sequence:

   **For each step in the feature:**

   #### Step 1: Execute Action
   - Always execute the primary action once first
   - Get feedback: simulator state, display message, action result

   #### Step 2: Handle Precondition Actions
   - If step has no variable → Execute action once and move to next step
   - These are precondition actions (e.g., power on before adjusting settings)

   #### Step 3: Handle Non-Goal Variables
   - If variable is not in `changing_variables` → Execute action once and move to next step
   - These variables are not part of the goal state

   #### Step 4: Validate Feedback
   - **Check if wrong variable**: Use GPT to verify if feedback mentions the intended variable → If not mentioned or wrong variable → **Declare failure**

   #### Step 5: Check Variable Value Changes
   - Get variable value before action
   - Get variable value after action
   - **Check if value unchanged**: If value didn't change after action and not at goal → **Declare failure**
   - **Check consecutive same values**: If variable value is same as previous step and not at goal → **Declare failure**
   - If already at goal value → Mark as correctly set and continue

   #### Step 6: Verify Goal Reached
   - Use `check_state_reached` (GPT-based semantic matching) to verify if goal is reached
   - If goal reached → Mark variable as correctly set and continue
   - If goal not reached → Proceed to calibration

   #### Step 7: Calibration and Retry (if goal not reached)
   - **Condition**: Goal not reached, but Step 4 verified action can adjust the variable
   - **Limit**: Max 2 calibration attempts per variable
   - **Process**:
     1. Create debug record (before/after states)
     2. Call `calibrate_current_value` to update variable definition
     3. If successful:
        - Update goal state using `generate_updated_goal`
        - Reload simulators with updated code
        - Reset simulator to initial state
        - Retry the action
        - Check again with `check_state_reached`
        - If goal reached → Mark as correctly set
        - If still not reached → Continue to next step
     4. If calibration fails → **Declare failure**

3. **Check Sequence Success**
   - After processing all features in sequence:
     - If all goal variables are in `correctly_set_variables` → **Sequence is valid, return it**
     - If any failure occurred → **Try next sequence**

### Phase 3: Return Result

- If a valid sequence is found → Return the feature sequence list
- If no valid sequence found after testing all permutations → Return `None`
- Save the found sequence to `_2d_feature_sequence.py` file

## Key Validation Checks

### Failure Conditions (Declare sequence as failed)

1. **Wrong variable**: Feedback doesn't mention intended variable (GPT verified)
2. **Value unchanged after action**: Variable value didn't change after executing action
3. **Consecutive same values**: Variable value same as previous step
4. **Calibration failed**: Variable definition calibration failed
5. **Max calibration attempts**: Reached max calibration attempts (2) without success

### Success Conditions

1. **Variable at goal**: Variable value matches goal value (exact or semantic match via GPT)
2. **All variables set**: All goal variables are in `correctly_set_variables` set

## Important Design Decisions

1. **Execute action once per step**: Each action is executed exactly once per step (no repeated button presses during exploration)

2. **Fail fast**: Multiple checks happen before expensive operations (GPT calls, calibration) to quickly filter out invalid sequences

3. **State isolation**: Each sequence test starts from a fresh initial state (deep copy) to prevent state leakage

4. **Calibration during exploration**: Variable definitions can be calibrated during sequence exploration if goal not reached, but only if action can adjust the variable (verified in Step 4)

5. **Semantic matching**: Uses GPT-based `check_state_reached` for semantic matching (e.g., "time = 25 min" matches "cooking time = 25 min")

6. **Comprehensive feedback**: Checks simulator state string, display message, and action result for complete feedback

## Output Files

- `_2c_all_possible_sequences.py`: All valid feature sequence permutations (covering all goal variables)
- `_2d_feature_sequence.py`: The found feature sequence that successfully sets all goal variables

