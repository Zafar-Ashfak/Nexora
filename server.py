from fastmcp import FastMCP

try:
    from fastmcp.server.providers.openapi import RouteMap, MCPType
except ImportError:
    from fastmcp.server.openapi import RouteMap, MCPType

from main import app

mcp = FastMCP.from_fastapi(
    app=app,
    name="Nexora",
    route_maps=[RouteMap(mcp_type=MCPType.TOOL)],
)

if __name__ == "__main__":
    mcp.run(transport="http", host="0.0.0.0", port=8000)