import streamlit as st
import plotly.express as px
import pandas as pd

from common.tasks import Task, TaskManager

# Initialize session state for tasks if it doesn't exist
if "tasks" not in st.session_state:
    # Initialize task manager
    st.session_state["task_manager"] = TaskManager()

    # make task manager easily accessible
    tm = st.session_state["task_manager"]

# Main Title
st.title("Not-To-Do List Prototype")

# Sidebar: Task creation
st.sidebar.header("Create a New Task")
task_name = st.sidebar.text_input("Task Name", "")
importance = st.sidebar.slider("Importance (1 = Low, 10 = High)", 1, 10, 5)
urgency = st.sidebar.slider("Urgency (1 = Low, 10 = High)", 1, 10, 5)

if st.sidebar.button("Add Task"):
    if task_name.strip():
        tm.create_task(title=task_name, urgency=urgency, importance=importance)

# Convert task list to a DataFrame
df = pd.DataFrame(tm.get_tasks_as_dicts())

# debug: display the df
st.write(df)

# Display the tasks as a scatter plot (Eisenhower matrix style) using Plotly
if not df.empty:
    fig = px.scatter(
        df,
        x="importance",
        y="urgency",
        hover_data=["id", "title", "importance",
                    "urgency"],  # Modify "title" to "task"
        range_x=[-1, 11],
        range_y=[-1, 11],
        title="Eisenhower Matrix")

    # Increase the default marker size
    fig.update_traces(marker=dict(size=12))

    st.plotly_chart(fig, use_container_width=True)
else:
    st.info("No tasks have been added yet. Use the sidebar to create one!")
