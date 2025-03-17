from dataclasses import dataclass
from typing import Optional


@dataclass
class Task:
    id: int
    title: str
    importance: int
    urgency: int
    description: Optional[str] = None
    status: Optional[str] = None

    def __repr__(self):
        return f"Task({self.id}, {self.title}, {self.description}, {self.importance}, {self.urgency}, {self.status})"

    def to_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "importance": self.importance,
            "urgency": self.urgency,
            "status": self.status
        }


class TaskManager:

    def __init__(self):
        self.tasks = []

    def add_task(self, task):
        self.tasks.append(task)

    def create_task(self,
                    title,
                    description="",
                    importance=5,
                    urgency=5,
                    status=None):
        # get max of all ids and increment it by 1
        task_id = max([task.id for task in self.tasks] + [0]) + 1
        task = Task(id=task_id, title=title, description=description, importance=importance, urgency=urgency, status=status)
        self.add_task(task)
        return task

    def remove_task(self, task_id):
        self.tasks = [task for task in self.tasks if task.id != task_id]

    def update_task(self, task_id, **kwargs):
        for task in self.tasks:
            if task.id == task_id:
                for key, value in kwargs.items():
                    setattr(task, key, value)

    def get_task(self, task_id):
        for task in self.tasks:
            if task.id == task_id:
                return task
        return None

    def get_tasks_as_dicts(self):
        return [task.to_dict() for task in self.tasks]
