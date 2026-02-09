from agent.core.graph import create_agent

working_dir = "C:/Kh4n_C/CODE_C/test_code_fix/f"

agent = create_agent(
    provider="mistral",
    # model="gpt-5-mini",
    root_dir=working_dir,
)

config = {"configurable": {"thread_id": "1"}, "recursion_limit": 100}


# user_input = "tóm tắt dự án https://github.com/anthropics/original_performance_takehome"
user_input = "bạn có những công cụ nào"
user_input = "truy cập https://news.ycombinator.com/ đọc chi tiết 3 bài viết mới nhất và tóm tắt cho tôi"
user_input = """
Tôi cần nghiên cứu về xu hướng phát triển của trí tuệ nhân tạo (AI) trong năm 2025. Hãy tìm kiếm và tổng hợp thông tin từ các nguồn tin tức uy tín, 
bài báo khoa học, và báo cáo công nghiệp. Sau đó, tạo một báo cáo ngắn gọn về những xu hướng chính, ứng dụng nổi bật, và dự đoán cho tương lai của AI. Cuối cùng, hãy liệt kê các nguồn tham khảo đã sử dụng."""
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
