# Week 6 Reflection - Your First AI Agent

## 1. What is the key difference between calling an LLM once and using an agent?

**Single LLM Call:** You send a prompt, get a response. That's it. The LLM can't see your actual data or take actions.

**Agent:** The LLM can *reason about what to do*, then *call tools* to gather information and take action. For example, in today's lab, when I said "I finished Dune and want to give it 5 stars," the agent:
- Recognized it needed to find Dune's ID
- Called `get_books` to retrieve all books
- Identified Dune (ID 3)
- Called `update_book_status` to mark it as read with 5 stars
- Called `get_books(status="reading")` to answer the second part

A single LLM call couldn't do any of this—it would just say "I would need to update the database, but I can't."

## 2. The agent receives tool results back as "user" role messages. Why does this work? What does it tell you about how LLMs handle context?

Tool results are sent back as "user" messages because **LLMs are fundamentally context processors**. They don't have persistent memory or a database connection—they only understand context passed in the conversation.

By adding tool results as user messages, we're saying: "Here's what happened when we ran that tool. What's next?"

This tells us LLMs are incredibly flexible with context:
- They can understand structured data (JSON results)
- They can reason over new information mid-conversation
- They maintain coherent reasoning across turns
- The "role" (user/assistant) is just metadata for conversation flow—the LLM understands both equally well

The agent loop works because each round gives the LLM more information to make better decisions.

## 3. What would happen if your tool descriptions were vague or incorrect?

Tool descriptions are *instructions* to the LLM. Bad descriptions cause bad tool choices.

**Example:** If I described `update_book_status` as "Update a book's info," the agent might:
- Try to call it when it should call `add_book` instead
- Pass the wrong parameters (like trying to set "author" instead of "status")
- Call tools in the wrong order

In fact, I saw this during testing with the George Orwell deletion—the agent found *two* copies and asked for clarification instead of deleting both. This was actually smart! It shows that when the agent is *uncertain*, it asks rather than guesses.

Good descriptions = agent autonomy. Vague descriptions = agent chaos.

## 4. You now use Claude Code every day. Describe its behavior in terms of what you learned today.

Claude Code IS an agent. It likely has:

**Tools:**
- Read files (like `get_books`)
- Edit files (like `update_book_status`)
- Run bash commands (like an API call)
- Search the codebase (like filtering by status)
- Create new files (like `add_book`)

**The agent loop:**
1. I ask: "Fix the bug in auth.ts"
2. Claude Code reasons about what tools to use
3. It might call: Read → Bash (run tests) → Edit → Bash (re-run tests) → Done
4. Each tool result feeds back into the reasoning

**What's different:** Claude Code is running on *your codebase*, not a book database. But the architecture is identical.

## 5. What could go wrong if an agent had the ability to DELETE books and there was no human-in-the-loop check?

**Scenario:** Agent misunderstands the user's request.
- User: "Remove duplicates of 1984"
- Agent interprets as: "Remove any book with 1984 in the title"
- Result: Deletes *all* books with similar names, not just duplicates

**Other risks:**
- **Hallucinations:** Agent confidently calls `delete_book` with a book ID it thinks exists, but doesn't
- **Cascading failures:** Deletes book X, then tries to update book X (error), then deletes book Y to "recover"
- **Latency attacks:** User asks "delete old books," agent interprets "old" as "hasn't been read in 2 years," deletes 50 books
- **Tool confusion:** Agent confuses `delete_book` with `update_book` (if descriptions are similar)

**The fix:** Human-in-the-loop for destructive operations:
```python
# Before deleting, ask for confirmation
if action == "delete":
    return {"pending_action": "delete_book_5", "confirmation_needed": True}
    # User approves or rejects → THEN execute
```

This is why real AI systems require:
- Logging & audit trails (know what was deleted and when)
- Reversibility (backups, soft deletes)
- Explicit confirmation for destructive ops
- Rate limiting (can't delete 1000 books in one request)

---

## Key Takeaway

Agents are powerful because they can *reason* and *act*. But that power comes with responsibility. The better your tool descriptions and constraints, the safer your agent.

Today I built an agent that successfully managed a book database using tool use. Future I'll use agents to manage production systems. Same pattern, higher stakes.
