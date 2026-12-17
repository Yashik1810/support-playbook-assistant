import asyncio
import os
import sys
from collections.abc import Callable
from pathlib import Path
from time import perf_counter

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import McpError
from pydantic import BaseModel, ValidationError

from playbook.models import Attempt, JobStatus


class ToolResult(BaseModel):
    outcome: str
    data: dict | list | None = None


class LookupFailure(Exception):
    def __init__(self, outcome: str):
        super().__init__(outcome)
        self.outcome = outcome


async def _lookup(
    job_id: int, audit: Callable[..., None], fixtures: Path | None,
) -> tuple[JobStatus, list[Attempt]]:
    env = {"PLAYBOOK_MCP_JOB_FIXTURES": str(fixtures.resolve())} if fixtures else None
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "playbook.mcp_server"], env=env,
    )
    active_tool = "mcp_session"
    started = perf_counter()
    try:
        with open(os.devnull, "w") as stderr:
            async with asyncio.timeout(5), stdio_client(params, errlog=stderr) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()
                    values = []
                    for tool in ("get_job_status", "get_job_attempts"):
                        active_tool, started = tool, perf_counter()
                        result = await session.call_tool(tool, {"job_id": job_id})
                        if result.isError:
                            raise LookupFailure("invalid_response")
                        response = ToolResult.model_validate(result.structuredContent)
                        if response.outcome in {"not_found", "temporarily_unavailable"}:
                            raise LookupFailure(response.outcome)
                        if response.outcome != "ok" or response.data is None:
                            raise LookupFailure("invalid_response")
                        if tool == "get_job_status":
                            values.append(JobStatus.model_validate(response.data))
                        elif isinstance(response.data, list):
                            values.append([Attempt.model_validate(item) for item in response.data])
                        else:
                            raise LookupFailure("invalid_response")
                        audit(tool=tool, outcome="ok", started=started)
                    active_tool, started = "mcp_session", perf_counter()
                    return values[0], values[1]
    except* LookupFailure as error:
        # AnyIO wraps failures raised within the stdio contexts.
        failure = error.exceptions[0]
        while isinstance(failure, BaseExceptionGroup):
            failure = failure.exceptions[0]
        audit(tool=active_tool, outcome=failure.outcome, started=started)
        raise failure from None
    except* ValidationError:
        audit(tool=active_tool, outcome="invalid_response", started=started)
        raise LookupFailure("invalid_response") from None
    except* (TimeoutError, OSError, McpError):
        audit(tool=active_tool, outcome="temporarily_unavailable", started=started)
        raise LookupFailure("temporarily_unavailable") from None


def lookup(
    job_id: int, audit: Callable[..., None], *, fixtures: Path | None = None,
) -> tuple[JobStatus, list[Attempt]]:
    return asyncio.run(_lookup(job_id, audit, fixtures))
