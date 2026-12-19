from __future__ import annotations

from . import (browser_agent, comms_agent, document_agent, email_agent, memory_agent, phone_agent, pilot_agent, reminder_agent,
               research_agent, webjob_agent)
from .base import Runner

# role -> (runner, description shown to the planner, safe to retry automatically)
REGISTRY: dict[str, tuple[Runner, str, bool]] = {
    "memory": (memory_agent.run,
               "Resolves people/organisations the user mentions to known contacts (asks the user if ambiguous) and "
               "retrieves relevant personal context: profile, past conversations, SMS/bill/call/notification facts.", True),
    "research": (research_agent.run,
                 "Searches the public web, reads sources and returns a cited summary. Read-only.", True),
    "browser": (browser_agent.run,
                "Operates a real visible web browser (laptop or cloud computer): opens sites/dashboards/trackers, "
                "navigates, reads and extracts information. Can fill forms; risky clicks need user approval.", False),
    "document": (document_agent.run,
                 "Creates a presentation (.pptx) and written report from other agents' results. Depends on them.", True),
    "webjob": (webjob_agent.run,
               "Background web job in a HEADLESS browser (browser-use): logs into nothing, works on public sites while the "
               "user does other things, and reports back (find, compare, collect, check prices/status).", False),
    "pilot": (pilot_agent.run,
              "Drives a desktop app on the user's Windows PC (Notepad, Explorer, Settings, installed programs) by reading "
              "its controls and clicking and typing. Sending, buying and deleting need the user's approval.", False),
    "phone": (phone_agent.run,
              "Operates apps on the user's OWN Android phone (YouTube, WhatsApp, Maps, PhonePe, Swiggy, Settings...): "
              "opens apps, searches, reads the screen, taps and types. Use for 'play X on YouTube', 'open Y on my "
              "phone', 'check my Swiggy order', or reading info only visible in a phone app. Risky taps need approval.",
              False),
    "email": (email_agent.run,
              "Searches and summarises the user's email inbox: who asked what, deadlines, bills, replies needed. Read-only.",
              True),
    "comms": (comms_agent.run,
              "Sends a message for the user — EMAIL by default (real send after approval, attachments supported); "
              "WhatsApp/SMS only if explicitly asked. Resolves recipients and asks the user when ambiguous/missing. "
              "Use for any 'send/share/mail/tell X' request.", False),
    "reminder": (reminder_agent.run,
                 "Schedules reminders on the user's phone from due dates/times found by other agents.", False),
}
