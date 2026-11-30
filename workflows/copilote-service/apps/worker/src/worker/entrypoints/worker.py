"""Worker entrypoint: decouvre tous les workflows du package worker.workflows et les sert."""

import asyncio
import inspect

import mistralai.workflows as workflows


async def main() -> None:
    workflow_classes = workflows.discover_all_workflows_in_package("worker.workflows")
    result = workflows.run_worker(workflow_classes)
    if inspect.isawaitable(result):
        await result


if __name__ == "__main__":
    asyncio.run(main())
