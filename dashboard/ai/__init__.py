"""Claude-powered parts: morning triage, the chat agent and daytime reminders.

Only sender, subject, Gmail's 120-character snippet (already masked) and calendar
titles are ever sent. Authenticator mail never is. Nothing here can send, delete,
label or mark mail: the agent's tools are read-only.
"""
