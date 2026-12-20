from __future__ import annotations

from dataclasses import dataclass

from . import (browser_agent, comms_agent, document_agent, email_agent, memory_agent, phone_agent, pilot_agent, reminder_agent,
               research_agent, webjob_agent)
from .base import Runner

@dataclass(frozen=True)
class Agent:
    """What the supervisor needs to know about a role. `repeatable`: running it twice does no harm, so it may resume after
    a restart. `retry`: and it is cheap enough to retry by itself. `changes`: what it can change ("" = reads only).
    Every runner takes a WorkerContext and returns a dict with a non-empty "summary"."""
    run: Runner
    description: str                     # shown to the planner
    repeatable: bool = False
    retry: bool = False
    timeout_s: float = 600               # includes time spent waiting for the user
    needs: tuple[str, ...] = ()          # component ids from readiness.report()
    changes: str = ""


REGISTRY: dict[str, Agent] = {
    "memory": Agent(memory_agent.run,
               "Resolves people/organisations the user mentions to known contacts (asks the user if ambiguous) and "
               "retrieves relevant personal context: profile, past conversations, SMS/bill/call/notification facts.",
                  repeatable=True, retry=True, timeout_s=420, needs=('memory',)),
    "research": Agent(research_agent.run,
                 "Searches the public web, reads sources and returns a cited summary. Read-only.",
                  repeatable=True, retry=True, timeout_s=240, needs=('llm', 'research')),
    "browser": Agent(browser_agent.run,
                "Operates a real visible web browser (laptop or cloud computer): opens sites/dashboards/trackers, "
                "navigates, reads and extracts information. Can fill forms; risky clicks need user approval.",
                  repeatable=False, retry=False, timeout_s=600, needs=('llm', 'browser'),
                  changes='fills forms and clicks on websites; risky clicks ask first'),
    "document": Agent(document_agent.run,
                 "Creates a presentation (.pptx) and written report from other agents' results. Depends on them.",
                  repeatable=True, retry=True, timeout_s=240, needs=('llm',),
                  changes="writes report files into the task's folder"),
    "webjob": Agent(webjob_agent.run,
               "Background web job in a HEADLESS browser (browser-use): logs into nothing, works on public sites while the "
               "user does other things, and reports back (find, compare, collect, check prices/status).",
                  repeatable=True, retry=False, timeout_s=420, needs=('llm', 'browser')),
    "pilot": Agent(pilot_agent.run,
              "Drives a desktop app on the user's Windows PC (Notepad, Explorer, Settings, installed programs) by reading "
              "its controls and clicking and typing. Sending, buying and deleting need the user's approval.",
                  repeatable=False, retry=False, timeout_s=600, needs=('llm', 'desktop_control'),
                  changes='clicks and types in PC apps; risky actions ask first'),
    "phone": Agent(phone_agent.run,
              "Operates apps on the user's OWN Android phone (YouTube, WhatsApp, Maps, PhonePe, Swiggy, Settings...): "
              "opens apps, searches, reads the screen, taps and types. Use for 'play X on YouTube', 'open Y on my "
              "phone', 'check my Swiggy order', or reading info only visible in a phone app. Risky taps need approval.",
                  repeatable=False, retry=False, timeout_s=600, needs=('llm', 'android'),
                  changes='taps and types on the phone; risky taps ask first'),
    "email": Agent(email_agent.run,
              "Searches and summarises the user's email inbox: who asked what, deadlines, bills, replies needed. Read-only.",
                  repeatable=True, retry=True, timeout_s=180, needs=('llm', 'email')),
    "comms": Agent(comms_agent.run,
              "Sends a message for the user — EMAIL by default (real send after approval, attachments supported); "
              "WhatsApp/SMS only if explicitly asked. Resolves recipients and asks the user when ambiguous/missing. "
              "Use for any 'send/share/mail/tell X' request.",
                  repeatable=False, retry=False, timeout_s=600, needs=('llm',),
                  changes='sends messages, only after the user approves'),
    "reminder": Agent(reminder_agent.run,
                 "Schedules reminders on the user's phone from due dates/times found by other agents.",
                  repeatable=False, retry=False, timeout_s=180, needs=(),
                  changes='creates reminders'),
}
