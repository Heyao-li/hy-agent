import asyncio
from src.hy_agent.core.llm import LLM

async def test_normal_chat():
    """测试非流式完整返回"""
    print("===== 开始测试 非流式调用 thinking =====")
    llm = LLM()
    messages = [
        {"role": "system", "content": "你是简洁回答助手，简短回复"},
        {"role": "user", "content": "简单介绍Python异步async/await"}
    ]
    result = await llm.thinking(messages, temperature=0.1, max_tokens=512)
    print(f"\n【非流式完整结果】\n{result}\n")


async def test_stream_chat():
    """测试流式逐块输出"""
    print("===== 开始测试 流式调用 stream_thinking =====")
    llm = LLM()
    messages = [
        {"role": "system", "content": "输出简短内容，分小段输出"},
        {"role": "user", "content": "写三行Python打印hello world的代码注释"}
    ]
    full_text = ""
    # 遍历流式分片
    async for chunk in llm.stream_thinking(messages, temperature=0.3, max_tokens=512):
        if chunk is not None:
            full_text += chunk
            print(chunk, end="")
    print(f"\n\n【流式拼接完整文本】\n{full_text}")


async def test_error_case():
    """测试异常捕获逻辑（传错误模型名触发报错）"""
    print("\n===== 开始测试异常捕获场景 =====")
    try:
        # 传入不存在的模型，模拟接口报错
        llm = LLM(model="invalid-model-123456")
        res = await llm.thinking([{"role": "user", "content": "测试异常"}])
        print("返回结果：", res)
    except Exception as e:
        print(f"捕获客户端初始化/调用异常: {e}")


async def main():
    # 依次执行三类测试
    await test_normal_chat()
    await test_stream_chat()
    await test_error_case()


if __name__ == "__main__":
    asyncio.run(main())