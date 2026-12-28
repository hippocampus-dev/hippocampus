import asyncio
import logging

import comfy.model_management
import server

POLL_SECONDS = 10
IDLE_SECONDS = 60

# Without it ComfyUI still runs the module but reports it as IMPORT FAILED: https://github.com/comfyanonymous/ComfyUI/blob/v0.12.3/nodes.py#L2283-L2285
NODE_CLASS_MAPPINGS = {}

# Resolved at import so that a ComfyUI update renaming any of them is reported as IMPORT FAILED at startup
loop = server.PromptServer.instance.loop
sockets = server.PromptServer.instance.sockets
get_tasks_remaining = server.PromptServer.instance.prompt_queue.get_tasks_remaining
set_flag = server.PromptServer.instance.prompt_queue.set_flag
current_loaded_models = comfy.model_management.current_loaded_models


async def unload_models_when_idle():
    idle_since = None
    while True:
        await asyncio.sleep(POLL_SECONDS)
        now = loop.time()
        if sockets or get_tasks_remaining() > 0:
            idle_since = None
        elif idle_since is None:
            idle_since = now
        elif now - idle_since >= IDLE_SECONDS and current_loaded_models:
            logging.info(
                "idle_unload: freeing memory after %d seconds idle", IDLE_SECONDS
            )
            set_flag("free_memory", True)
            idle_since = now


# The event loop keeps only a weak reference to a task: https://docs.python.org/3/library/asyncio-task.html#asyncio.create_task
unload_task = loop.create_task(unload_models_when_idle())
# A referenced task never reports its exception on its own: https://docs.python.org/3/library/asyncio-dev.html#detect-never-retrieved-exceptions
unload_task.add_done_callback(
    lambda task: logging.error("idle_unload stopped", exc_info=task.exception())
)
