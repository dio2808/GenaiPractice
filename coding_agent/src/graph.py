from typing import TypedDict
from langgraph.graph import StateGraph, START, END

class State(TypedDict):
    code: str
    test_passed: bool
    attempts: int

def coding_agent(state: State):
    # call your LLM to write or fix the code
    return {"code": "...", "attempts": state.get("attempts", 0) + 1}

def testing_agent(state: State):
    # run the tests on state["code"]
    passed = True  # replace with the real test result
    return {"test_passed": passed}

def route_after_tests(state: State):
    if state["test_passed"] or state["attempts"] >= 5:
        return "end"
    return "retry"

graph = StateGraph(State)
graph.add_node("coding_agent", coding_agent)
graph.add_node("testing_agent", testing_agent)

graph.add_edge(START, "coding_agent")
graph.add_edge("coding_agent", "testing_agent")
graph.add_conditional_edges(
    "testing_agent",
    route_after_tests,
    {"end": END, "retry": "coding_agent"},
)

app = graph.compile()
print(app.get_graph().draw_mermaid()) 