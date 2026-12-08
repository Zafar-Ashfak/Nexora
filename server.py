from contextlib import asynccontextmanager

from fastmcp import FastMCP

try:
    from fastmcp.server.providers.openapi import RouteMap, MCPType
except ImportError:
    from fastmcp.server.openapi import RouteMap, MCPType

from main import app, close_db, init_db


# FastMCP calls the FastAPI app in-process and does NOT run the app's own
# lifespan, so the MCP server has to initialise the database itself.
@asynccontextmanager
async def mcp_lifespan(_):
    await init_db()
    yield
    await close_db()


mcp = FastMCP.from_fastapi(
    app=app,
    name="Nexora",
    route_maps=[RouteMap(mcp_type=MCPType.TOOL)],
    lifespan=mcp_lifespan,
)

if __name__ == "__main__":
    mcp.run(transport="http", host="0.0.0.0", port=8000)