"""E2E 测试用的 stdio MCP server

提供两个远端工具，供 e2e 测试通过 MCPClient 连接调用：
- add(a, b)    : 两数相加
- echo(text)   : 原样返回
"""
import asyncio
import sys

import mcp.types as types
from mcp.server.lowlevel import Server

server = Server("e2e-tools")


async def _on_list_tools(ctx, params=None) -> types.ListToolsResult:
    return types.ListToolsResult(
        tools=[
            types.Tool(
                name="add",
                description="计算两个整数之和",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "a": {"type": "integer", "description": "加数1"},
                        "b": {"type": "integer", "description": "加数2"},
                    },
                    "required": ["a", "b"],
                },
            ),
            types.Tool(
                name="echo",
                description="原样返回输入文本",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "text": {"type": "string", "description": "要回显的文本"},
                    },
                    "required": ["text"],
                },
            ),
        ]
    )


async def _on_call_tool(ctx, params) -> types.CallToolResult:
    if params.name == "add":
        try:
            value = int(params.arguments["a"]) + int(params.arguments["b"])
            text = str(value)
        except (KeyError, TypeError, ValueError) as e:
            return types.CallToolResult(content=[types.TextContent(type="text", text=f"参数错误: {e}")], isError=True)
    elif params.name == "echo":
        text = str(params.arguments.get("text", ""))
    else:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"未知工具: {params.name}")],
            isError=True,
        )
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)])


async def _on_list_resources(ctx, params=None) -> types.ListResourcesResult:
    return types.ListResourcesResult(resources=[])


async def _on_list_prompts(ctx, params=None) -> types.ListPromptsResult:
    return types.ListPromptsResult(prompts=[])


server = Server(
    "e2e-tools",
    on_list_tools=_on_list_tools,
    on_call_tool=_on_call_tool,
    on_list_resources=_on_list_resources,
    on_list_prompts=_on_list_prompts,
)


async def main() -> None:
    from mcp.server.stdio import stdio_server

    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)