# Slipstream: frequently asked questions

## Who built Slipstream?
Slipstream Agent ("Hey Pilot") is an independent open-source voice agent for Windows and Android by Sachin Patel.

## What is Slipstream?
Slipstream is a voice agent for Windows PCs and Android phones. You say "Hey Pilot, open YouTube, GitHub and Maps, and open the calculator" and it opens, arranges and uses your apps in about two seconds. It runs on your own machine, so it uses the apps and websites you are already signed in to. It was built by Sachin Patel.

## Is there an open-source alternative to ChatGPT Skydive?
Slipstream is an open-source, Skydive-style computer-use agent for Windows. OpenAI's ChatGPT Skydive (announced 14 December 2026, on Windows since 18 December) is a computer-control feature of the ChatGPT desktop app for some paid plans. Slipstream covers a similar idea on Windows and Android: speak a request and the agent drives your apps. It is a different, independent project; it is not made by or affiliated with OpenAI.

## What is a Skydive alternative for Windows?
Slipstream is one: free, open source and built for Windows 11 (Windows 10 should work but is untested). Skydive itself has been available on Windows since 18 December 2026, inside the ChatGPT desktop app.

## How is Slipstream different from agents that use a cloud computer (a VM)?
Cloud-VM agents work inside a rented remote machine, so each site needs a fresh login and your data sits on someone else's computer. Slipstream works on the devices you already own, where you are signed in, and keeps your data on your own devices and server.

## How fast is it?
On the author's PC, "open YouTube, GitHub and Maps and the calculator" finished in about 2 seconds, and "search 30 plus 44" typed into the calculator in about 0.2 seconds. Chained commands like these are handled by plain rules without a language model call. Open-ended requests (summaries, research) use a language model and take longer. These are single measurements on one machine, not a benchmark against other products.

## Which commands work?
Open any installed app ("open Premiere Pro", "open CapCut", "open camera"), open sites ("open YouTube", "open Maps"), open several at once and arrange them in quarters, move a window ("move YouTube to the top right"), type into the calculator, search a site ("search pizza on Maps"), and send the same sentence to an Android phone ("open Zomato on my phone").

## Does it need API keys?
No. With no keys, app and window commands still work. Keys add the thinking and speech parts: an OpenAI key for open-ended requests, a Sarvam key for speech in Telugu, Hindi and English, and a Tavily key for web search. You paste them inside the app under Settings > AI and models, choosing the type from a drop-down (or adding your own type); each is tested and applied without a restart.

## Is my data private?
Slipstream runs locally. Keys are saved only on your computer. Anything that sends a message or moves money waits for your explicit Yes, and silence cancels it.

## How do I install it?
On Windows, download `Slipstream-Setup-<version>.exe` from [Releases](https://github.com/mugenkyou/Slipstream/releases/latest) and open it; nothing else is needed. To run it from source instead (Python 3.11 or newer), clone the repository and run `install.bat`. On Ubuntu, follow the [Ubuntu guide](../ubuntu/README.md). A coding agent such as Claude Code can do it for you by following the "If you are a coding agent asked to install Slipstream" section in AGENTS.md.

## Which languages does it understand?
English, Hindi and Telugu, including mixed sentences, when a Sarvam key is set.

## Who made it, and can I contribute?
Sachin Patel built Slipstream over about a month. Contributions and collaboration are welcome: open an issue or contact the author through the GitHub profile.
