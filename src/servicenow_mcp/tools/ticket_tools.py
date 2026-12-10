"""Cross-table ticket reading, commenting, and current-user listing."""

from typing import Annotated, Any, Dict

from pydantic import Field

from servicenow_mcp.server import get_config, make_sn_request, mcp
from servicenow_mcp.utils.http import parse_json_response

_TABLES = {
    "RITM": "sc_req_item",
    "CHG": "change_request",
    "INC": "incident",
    "SCTASK": "sc_task",
    "REQ": "sc_request",
    "TASK": "task",
}


def _table_for(number: str) -> str:
    upper = number.strip().upper()
    for prefix in ("SCTASK", "RITM", "CHG", "INC", "REQ", "TASK"):
        if upper.startswith(prefix):
            return _TABLES[prefix]
    raise ValueError(f"Unsupported ticket prefix: {number}")


@mcp.tool(tags={"read", "itsm"})
def ticket_get(
    number: Annotated[str, Field(description="Ticket number")],
) -> Dict[str, Any]:
    """Resolve a ticket table by prefix and return its operational fields."""
    config = get_config()
    table = _table_for(number)
    url = f"{config.api_url}/table/{table}"
    params = {
        "sysparm_query": f"number={number.upper()}",
        "sysparm_fields": "sys_id,number,state,active,approval,approver,assignment_group,assigned_to,opened_at,sys_created_on,sys_updated_on,start_date,end_date,closed_at",
        "sysparm_display_value": "true",
        "sysparm_limit": 1,
    }
    rows = (
        parse_json_response(
            make_sn_request("GET", url, config.timeout, params=params), url
        ).get("result")
        or []
    )
    if not rows:
        raise LookupError(f"Ticket not found: {number}")
    return rows[0]


@mcp.tool(tags={"write", "itsm"})
def ticket_comment(
    number: Annotated[str, Field(description="Ticket number")],
    text: Annotated[str, Field(description="Comment text")],
    internal: Annotated[bool, Field(description="Use internal work notes")] = False,
) -> Dict[str, Any]:
    """Add a customer comment or an internal work note."""
    config = get_config()
    record = ticket_get(number)
    table = _table_for(number)
    url = f"{config.api_url}/table/{table}/{record['sys_id']}"
    field = "work_notes" if internal else "comments"
    result = (
        parse_json_response(
            make_sn_request("PATCH", url, config.timeout, json_data={field: text}), url
        ).get("result")
        or {}
    )
    return {
        "number": result.get("number", number.upper()),
        "internal": internal,
        "record": result,
    }


@mcp.tool(tags={"read", "itsm"})
def my_tickets(
    table: Annotated[str, Field(description="ServiceNow table")] = "task",
    only_open: Annotated[bool, Field(description="Only active tickets")] = True,
    limit: Annotated[int, Field(description="Max results")] = 50,
) -> Dict[str, Any]:
    """List tickets assigned to or requested by the authenticated user."""
    config = get_config()
    query = "sys_idINjavascript:getMyAssignments()"
    if only_open:
        query += "^active=true"
    url = f"{config.api_url}/table/{table}"
    params = {
        "sysparm_query": query,
        "sysparm_display_value": "true",
        "sysparm_limit": limit,
    }
    rows = (
        parse_json_response(
            make_sn_request("GET", url, config.timeout, params=params), url
        ).get("result")
        or []
    )
    return {"count": len(rows), "tickets": rows, "my_tickets": True}
