"""
AI Agent for Book Tracker - Handles multi-tool orchestration

AGENT LOOP UNDERSTANDING:
1. What happens when response.stop_reason == "tool_use":
   - The LLM has decided it needs to call a tool to fulfill the user's request
   - We extract the tool_use blocks from the response and execute them
   - Each tool_use has a name, id, and input parameters

2. What is tool_use_id and why does it matter:
   - tool_use_id is a unique identifier for each tool call in a conversation
   - It allows us to match the tool results back to the specific tool call
   - When we send back the result, we must reference the same tool_use_id
   - This maintains conversation context and prevents misalignment

3. Why are tool results added as a "user" role message:
   - Tool results are treated as user-provided information in the conversation
   - This allows the LLM to process the results and decide if more tool calls are needed
   - The LLM can then refine its understanding and potentially call more tools
   - It's part of the agentic loop that continues until stop_reason != "tool_use"

4. What would happen without the max_iterations safeguard:
   - The agent could enter an infinite loop if the LLM keeps calling tools
   - Without iteration limits, a buggy tool or unexpected state could freeze the process
   - max_iterations prevents runaway agents from consuming unlimited API calls
   - Protects against both bugs and malicious/adversarial prompt injection
"""

import anthropic
import requests
from typing import Optional, Any
import json

API_URL = "http://localhost:8000"

# Tool definitions - describe what tools the agent has available
tools = [
    {
        "name": "get_books",
        "description": "Retrieve all books in the user's collection, optionally filtered by status (reading, read, want_to_read). Use this to check what books the user has.",
        "input_schema": {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "enum": ["reading", "read", "want_to_read"],
                    "description": "Filter books by their status. If not provided, returns all books."
                }
            },
            "required": []
        }
    },
    {
        "name": "get_book_by_id",
        "description": "Retrieve a single book by its ID. Use this when you have a specific book ID and need detailed information.",
        "input_schema": {
            "type": "object",
            "properties": {
                "book_id": {
                    "type": "integer",
                    "description": "The ID of the book to retrieve"
                }
            },
            "required": ["book_id"]
        }
    },
    {
        "name": "add_book",
        "description": "Add a new book to the user's collection with a title, author, and initial status.",
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {
                    "type": "string",
                    "description": "The title of the book"
                },
                "author": {
                    "type": "string",
                    "description": "The author of the book"
                },
                "status": {
                    "type": "string",
                    "enum": ["reading", "read", "want_to_read"],
                    "description": "The initial status of the book (default: want_to_read)"
                }
            },
            "required": ["title", "author"]
        }
    },
    {
        "name": "update_book_status",
        "description": "Update a book's status and/or rating. Use this to mark books as read, change reading status, or add ratings.",
        "input_schema": {
            "type": "object",
            "properties": {
                "book_id": {
                    "type": "integer",
                    "description": "The ID of the book to update"
                },
                "status": {
                    "type": "string",
                    "enum": ["reading", "read", "want_to_read"],
                    "description": "The new status for the book"
                },
                "rating": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 5,
                    "description": "Rating for the book (1-5 stars). Only valid when status is 'read'."
                }
            },
            "required": ["book_id"]
        }
    },
    {
        "name": "delete_book",
        "description": "Remove a book from the user's collection by ID.",
        "input_schema": {
            "type": "object",
            "properties": {
                "book_id": {
                    "type": "integer",
                    "description": "The ID of the book to delete"
                }
            },
            "required": ["book_id"]
        }
    }
]


# Tool Functions (using HTTP to call existing API endpoints)

def get_books_fn(status: str = None) -> list:
    """Call GET /books endpoint"""
    url = f"{API_URL}/books"
    if status:
        url += f"?status={status}"
    response = requests.get(url)
    response.raise_for_status()
    return response.json()


def get_book_by_id_fn(book_id: int) -> dict:
    """Call GET /books/{book_id} endpoint"""
    url = f"{API_URL}/books/{book_id}"
    response = requests.get(url)
    response.raise_for_status()
    return response.json()


def add_book_fn(title: str, author: str, status: str = "want_to_read") -> dict:
    """Call POST /books endpoint"""
    url = f"{API_URL}/books"
    payload = {
        "title": title,
        "author": author,
        "status": status
    }
    response = requests.post(url, json=payload)
    response.raise_for_status()
    return response.json()


def update_book_status_fn(book_id: int, status: str = None, rating: int = None) -> dict:
    """Call PUT /books/{book_id} endpoint"""
    url = f"{API_URL}/books/{book_id}"
    payload = {}
    if status is not None:
        payload["status"] = status
    if rating is not None:
        payload["rating"] = rating
    response = requests.put(url, json=payload)
    response.raise_for_status()
    return response.json()


def delete_book_fn(book_id: int) -> dict:
    """Call DELETE /books/{book_id} endpoint"""
    url = f"{API_URL}/books/{book_id}"
    response = requests.delete(url)
    response.raise_for_status()
    return response.json()


# Map tool names to functions
tool_functions = {
    "get_books": get_books_fn,
    "get_book_by_id": get_book_by_id_fn,
    "add_book": add_book_fn,
    "update_book_status": update_book_status_fn,
    "delete_book": delete_book_fn,
}


def run_agent(user_message: str, max_iterations: int = 10) -> tuple[str, list[dict]]:
    """
    Run the agent loop until it produces a final response.

    Returns:
        - final_response: The agent's final text response to the user
        - agent_steps: List of tool calls made during the conversation
    """
    client = anthropic.Anthropic()
    agent_steps = []

    messages = [
        {"role": "user", "content": user_message}
    ]

    system_prompt = """You are a helpful AI assistant for managing a personal book collection.
You have access to tools to get, add, update, and delete books.
Always be helpful and clear about what you're doing.
When the user asks to find a specific book, first get all books and look for matches.
After using tools, provide a helpful summary of what was done."""

    for iteration in range(max_iterations):
        # Call Claude with tool use enabled
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=1024,
            system=system_prompt,
            tools=tools,
            messages=messages
        )

        # Check if we're done (no more tool use)
        if response.stop_reason == "end_turn":
            # Extract the final text response
            final_response = response.content[0].text
            return final_response, agent_steps

        # Handle tool use
        if response.stop_reason == "tool_use":
            # Add assistant's response to conversation
            messages.append({"role": "assistant", "content": response.content})

            # Process each tool call
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    tool_name = block.name
                    tool_input = block.input
                    tool_use_id = block.id

                    # Execute the tool
                    try:
                        result = tool_functions[tool_name](**tool_input)
                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": tool_use_id,
                            "content": json.dumps(result)
                        })

                        # Log the step
                        agent_steps.append({
                            "tool": tool_name,
                            "input": tool_input,
                            "result": result
                        })
                    except Exception as e:
                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": tool_use_id,
                            "content": f"Error: {str(e)}",
                            "is_error": True
                        })
                        agent_steps.append({
                            "tool": tool_name,
                            "input": tool_input,
                            "error": str(e)
                        })

            # Add tool results to conversation as user message
            messages.append({"role": "user", "content": tool_results})
        else:
            # Unexpected stop reason
            break

    # Max iterations reached
    return "I reached the maximum number of tool calls. Please try again.", agent_steps
