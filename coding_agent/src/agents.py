import os
import subprocess
from pydantic import BaseModel, Field
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage, ToolMessage

class write_code(BaseModel):
    code: str = Field(..., description="The code to be written.")
    filename: str = Field(..., description="The filename to save the code.")
    content: str = Field(..., description="The content of the code to be written.")

class run_tests(BaseModel):
    code: str = Field(..., description="The code to be tested.")
    test_command: str = Field(..., description="The command to run the tests.")

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CREATION_DIR = os.path.join(PROJECT_ROOT, "output", "creation")
TEST_DIR = os.path.join(PROJECT_ROOT, "output", "test")


def _save(code: str, directory: str, filename: str) -> str:
    """Write code to directory/filename (directory parts of filename are ignored) and return the path."""
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, os.path.basename(filename))
    with open(path, 'w', encoding='utf-8') as f:
        f.write(code)
    return path


def write_code_to_file(code: str, filename: str):
    """Save the given source code to a file in output/creation/.

    Args:
        code: The full source code to write.
        filename: The file name to save the code as, e.g. 'even_odd.py'. It is saved in output/creation/.
    """
    path = _save(code, CREATION_DIR, filename)
    return f"Saved code to {path}"

def run_tests_on_code(code: str, test_command: str, filename: str = "test_code.py"):
    """Save test code to output/test/ and run a shell command to test it.

    The command runs from output/test/, and output/creation/ is on PYTHONPATH,
    so tests can import the created modules directly (e.g. 'from even_odd import is_even').

    Args:
        code: The test code to save, e.g. a unittest file that checks the created code.
        test_command: The shell command that runs the tests, e.g. 'python test_even_odd.py'.
        filename: The file name to save the test code as, e.g. 'test_even_odd.py'. It is saved in output/test/.
    """
    _save(code, TEST_DIR, filename)

    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [CREATION_DIR, env.get("PYTHONPATH")]))

    # Run the test command
    try:
        result = subprocess.run(test_command, shell=True, check=True, capture_output=True,
                                text=True, cwd=TEST_DIR, env=env)
        return True, result.stdout  # Tests passed
    except subprocess.CalledProcessError as e:
        return False, e.stderr or e.stdout  # Tests failed

llm = ChatGoogleGenerativeAI(model="gemini-3.8-flash", temperature=0)

coder_llm = llm.bind_tools([write_code_to_file])

tester_llm = llm.bind_tools([run_tests_on_code])


def message_text(message: BaseMessage) -> str:
    """Return the plain text of a message (Gemini may return a list of content parts)."""
    content = message.content
    if isinstance(content, str):
        return content
    return "".join(
        part.get("text", "") if isinstance(part, dict) else str(part) for part in content
    )


def invoke_with_tools(model, messages, tools, max_steps=5):
    """Call the model, run any tools it requests, and feed results back until it answers in text."""
    tools_by_name = {tool.__name__: tool for tool in tools}
    messages = list(messages)
    response = None
    for _ in range(max_steps):
        response = model.invoke(messages)
        messages.append(response)
        if not response.tool_calls:
            break
        for tool_call in response.tool_calls:
            print(f"  -> calling tool {tool_call['name']}")
            tool = tools_by_name[tool_call["name"]]
            try:
                result = tool(**tool_call["args"])
            except Exception as e:
                result = f"Tool error: {e!r}"
            messages.append(ToolMessage(content=str(result), tool_call_id=tool_call["id"]))
    return response


def multimodal_coding_agent(user_input: str):

    coding_prompt = (

        "You are the Coder Agent. Write code based on the user's request. "
        "Save it to a file with the 'write_code_to_file' tool. "
        "If the Tester Agent reported failures, fix the code. "
        "Finish by replying with the final code and the filename you saved it to."
    )

    testing_prompt = (

        "You are the Tester Agent. Your job is to verify that code runs perfectly or catch exceptions. "
        "Write test code that checks the Coder Agent's code (saved in output/creation/) and run it with the "
        "'run_tests_on_code' tool; the test file is saved in output/test/. If you see errors or "
        "test failures, describe them thoroughly so the Coder Agent can fix them. If everything passes perfectly, state 'ALL_TESTS_PASSED'."
        )

    conversation_history = [
        HumanMessage(content=user_input)
    ]
    max_attempts = 5
    current_attempt = 0

    print("Starting the coding and testing process...")

    for attempt in range(max_attempts):
        current_attempt += 1
        print(f"\nAttempt {current_attempt} of {max_attempts}:")

        # Coder Agent generates code
        coder_response = invoke_with_tools(
            coder_llm,
            conversation_history + [HumanMessage(content=coding_prompt)],
            [write_code_to_file],
        )
        generated_code = message_text(coder_response)
        print(f"Coder Agent generated code:\n{generated_code}")
        conversation_history.append(AIMessage(content=f"Coder Agent:\n{generated_code}"))

        # Tester Agent runs tests on the generated code
        tester_response = invoke_with_tools(
            tester_llm,
            conversation_history + [HumanMessage(content=testing_prompt)],
            [run_tests_on_code],
        )
        test_result = message_text(tester_response)
        print(f"Tester Agent result:\n{test_result}")

        # Check if tests passed
        if "ALL_TESTS_PASSED" in test_result:
            print("All tests passed successfully!")
            break
        else:
            print("Tests failed. The Coder Agent will attempt to fix the code.")
            conversation_history.append(AIMessage(content=f"Tester Agent:\n{test_result}"))

if __name__ == "__main__":
    user_request = input("Please describe the coding task you want to accomplish: ")
    multimodal_coding_agent(user_request)
