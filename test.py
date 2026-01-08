from agent.core.graph import create_agent

agent = create_agent(
    provider="mistral",
    # model="gpt-5-mini",
    root_dir="C:/Kh4n_C/CODE_C/test_code_fix/exam_api",
)

config = {"configurable": {"thread_id": "1"}, "recursion_limit": 100}


user_input = "kiểm thử api sau"
working_dir = "C:/Kh4n_C/CODE_C/test_code_fix/exam_api"

while True:

    for event in agent.stream({
            "messages": [{"role": "user", "content": user_input}],
            "working_dir": working_dir
        },
        config=config, stream_mode="values"):
        event["messages"][-1].pretty_print()

    user_input = input("User: ")
    if user_input.lower() in ["q", "quit"]:
        break
