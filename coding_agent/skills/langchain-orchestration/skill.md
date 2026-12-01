---
name: langchain-orchestration
description: Orchestrate a two-agent LangChain coding and testing loop. Use when asked to generate, save, test, and iteratively fix Python code until all tests pass.
---

# LangChain Coder-Tester Orchestration

Run a two-agent feedback loop (`Coder` -> `Tester`) using `langchain_google_genai` and tool calling until verification succeeds or `max_attempts` (5) is reached.

## Prerequisites
- **Model:** `ChatGoogleGenerativeAI` bound separately to each agent's tool.
- **State:** Shared `conversation_history` starting with `HumanMessage(user_input)`.
- **Tools:**
  - `write_code_to_file(code, filename)` -> bound to `coder_llm`
  - `run_tests_on_code(code, test_command)` -> bound to `tester_llm`

## Execution Loop

1. **Coder Turn:**
   - Invoke `coder_llm` with `conversation_history` + `coding_prompt`.
   - Execute any `write_code_to_file` tool calls via `invoke_with_tools`.
   - Append the Coder's final text response to `conversation_history`.

2. **Tester Turn:**
   - Invoke `tester_llm` with `conversation_history` + `testing_prompt`.
   - Execute `run_tests_on_code` via `invoke_with_tools`.
   - Check the Tester's text output:
     - **If `"ALL_TESTS_PASSED"` is present:** Stop the loop and return the saved file and final code.
     - **If tests fail:** Append the failure details to `conversation_history` and repeat from Step 1.

## Rules
- Never let the Coder skip saving the file with `write_code_to_file`.
- Never let the Tester emit `ALL_TESTS_PASSED` without running `run_tests_on_code`.
- Cap retries at `5` attempts to prevent infinite loops.