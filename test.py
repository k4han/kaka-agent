
import asyncio
import uuid
from agent.core.graph import create_agent
from agent.core.graph import AgentType

# Configuration
working_dir = "C:/Kh4n_C/CODE_C/test_code_fix/f"
agent_type = AgentType.CODING
model = "mistral/devstral-2512"

agent = create_agent(
    model=model,
    root_dir=working_dir,
    agent_type=agent_type
)

# Use dynamic thread_id to ensure clean state
config = {"configurable": {"thread_id": str(uuid.uuid4())}, "recursion_limit": 500}

async def main():
    print(f"Starting agent with thread_id: {config['configurable']['thread_id']}")
    
    # Check if we should use initial input or prompt user
    user_input = "tôi muốn làm plugin áp skin cho vật phẩm bằng cách cầm item skin đặt vào vũ khí sẽ thêm skin cho nó tôi muốn quản lí skin bằng oraxen https://docs.oraxen.com/llms.txt"
    
    while True:
        try:
            print(f"\nUser: {user_input}")
            # Use astream for async execution
            async for event in agent.astream({
                    "messages": [{"role": "user", "content": user_input}],
                    "working_dir": working_dir
                },
                config=config, stream_mode="values"):
                
                # Print the last message in the event
                if "messages" in event and event["messages"]:
                    event["messages"][-1].pretty_print()
                    
        except Exception as e:
            print(f"\nError during execution: {e}")
            import traceback
            traceback.print_exc()

        # Get next input
        try:
            user_input = await asyncio.to_thread(input, "\nUser (q/quit to exit): ")
        except (EOFError, KeyboardInterrupt):
            break
            
        if user_input.lower() in ["q", "quit"]:
            break

if __name__ == "__main__":
    asyncio.run(main())
