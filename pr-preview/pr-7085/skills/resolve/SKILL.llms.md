# resolve (alias for `wrap-up`)

This is a **synonym for [`wrap-up`](../../skills/wrap-up/SKILL.llms.md)**, for the moment a Claude Project thread is about to be resolved (`set_thread_resolved`). A resolved thread loses its message box, so verify the state, report, and run UMS first: read [wrap-up](../../skills/wrap-up/SKILL.llms.md) and follow it exactly, then resolve.

Keep the logic only in `wrap-up`; this file is just the `/resolve` entry point. It exists because the `require-ums-before-resolve` hook cannot read the transcript in cloud project threads, so nothing else reminded a thread to wrap up before resolving (ai-config#6763).

Back to top
