SEARCH_CACHE = {}
QUERY_CACHE = {}
USER_STATE = {}
ACTIVE_TASKS = {}  # { user_id: set_of_asyncio_tasks }

def register_task(user_id: int, task):
    ACTIVE_TASKS.setdefault(user_id, set()).add(task)
    task.add_done_callback(lambda t: ACTIVE_TASKS.get(user_id, set()).discard(t))