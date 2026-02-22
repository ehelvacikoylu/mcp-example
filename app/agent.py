"""
This module implements a stateful AI agent using LangGraph and the Model Context Protocol (MCP).

Architecture & Business Logic:
1.  **State Management**: Uses `AgentState` (a TypedDict) to track the conversation history.
    The `add_messages` reducer ensures that new messages from the LLM or tool outputs are 
    appended rather than overwriting the entire list.
2.  **MCP Integration**: Dynamically connects to an MCP server via SSE (Server-Sent Events)
    to discover available tools (e.g., balance lookup, login history).
3.  **Graph Construction**: Defines a cyclic graph with two primary nodes:
    - `model`: Invokes the LLM (GPT-4o) with the current conversation state and tools bound.
    - `tools`: Executes tool calls requested by the model using `ToolNode`.
4.  **Routing**: A conditional edge (`route_tools`) inspects the LLM's output. If tool calls
    are present, it routes to the `tools` node; otherwise, it finishes the execution.
5.  **Execution**: The `run_agent` function manages the lifecycle of the MCP session,
    builds the graph, and executes the query.
"""
from typing import Any, Dict, List, TypedDict, Annotated
from langgraph.graph.message import add_messages

from langchain_openai import ChatOpenAI
from langchain_mcp import MCPToolkit
from langgraph.graph import END, StateGraph
from langgraph.prebuilt import ToolNode
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from mcp import ClientSession
from mcp.client.sse import sse_client

from .config import settings

SYSTEM_PROMPT = (
    "You are a support assistant. Use available tools for factual lookups. "
    "When a question asks about policy, troubleshooting steps, or internal knowledge documents, "
    "call the rag_search_policy tool before finalizing your answer."
)


class AgentState(TypedDict):
    """
    Represents the state of the agent, primarily the conversation history.
    The 'messages' field uses 'add_messages' to handle appending results from nodes.
    """
    messages: Annotated[List[BaseMessage], add_messages]


def build_graph(tools: List[Any]) -> StateGraph:
    """
    Constructs the LangGraph StateGraph.
    
    Args:
        tools: A list of LangChain-compatible tools retrieved from the MCP server.
        
    Returns:
        A StateGraph instance ready for compilation.
    """
    llm = ChatOpenAI(model=settings.openai_model, temperature=0, api_key=settings.openai_api_key)
    # Bind discovered MCP tools to the model
    llm_with_tools = llm.bind_tools(tools)
    tool_node = ToolNode(tools)

    async def call_model(state: AgentState) -> AgentState:
        """Node that calls the LLM."""
        response = await llm_with_tools.ainvoke(state["messages"])
        return {"messages": [response]}

    async def route_tools(state: AgentState):
        """Conditional editor that determines whether to call a tool or end the loop."""
        last = state["messages"][-1]
        if isinstance(last, AIMessage) and last.tool_calls:
            return "tools"
        return END

    graph = StateGraph(AgentState)
    graph.add_node("model", call_model)
    graph.add_node("tools", tool_node)

    graph.set_entry_point("model")
    graph.add_conditional_edges("model", route_tools, {"tools": "tools", END: END})
    graph.add_edge("tools", "model")

    return graph


async def run_agent(question: str) -> str:
    """
    Main entry point for the agent.
    
    This function:
    1. Opens an SSE connection to the local MCP server.
    2. Initializes a session and discovers tools.
    3. Builds and compiles the LangGraph.
    4. Invokes the graph with the user's question.
    5. Returns the final content from the AI.
    """
    url = f"http://{settings.mcp_host}:{settings.mcp_port}/sse"
    async with sse_client(url) as streams:
        async with ClientSession(streams[0], streams[1]) as session:
            # Initialize MCP session
            await session.initialize()
            
            # Wrap discovered tools for LangChain
            toolkit = MCPToolkit(session=session)
            await toolkit.initialize()
            tools = toolkit.get_tools()
            
            # Build and compile the processing graph
            graph = build_graph(tools).compile()

            # Execute the graph
            state: AgentState = {
                "messages": [
                    SystemMessage(content=SYSTEM_PROMPT),
                    HumanMessage(content=question),
                ]
            }
            final_state = await graph.ainvoke(state)
            
            # Surface last AI message as the result
            for msg in reversed(final_state["messages"]):
                if isinstance(msg, AIMessage):
                    return msg.content
            return "No AI response produced."
