from agent.core.graph import create_agent

working_dir = "C:/Kh4n_C/CODE_C/test_code_fix/f"

agent = create_agent(
    provider="mistral",
    # model="gpt-5-mini",
    root_dir=working_dir,
)

config = {"configurable": {"thread_id": "1"}, "recursion_limit": 100}


# user_input = "tóm tắt dự án https://github.com/anthropics/original_performance_takehome"
user_input = "cập nhật thông tin mới về ai tuần này"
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
