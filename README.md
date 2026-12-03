# crew-feeds

Free, scheduled data feeds for my AI agent crew. GitHub Actions fetches public data before the agents wake up, so the agents spend their tokens on judgment, not searching.

| Feed | File | Schedule | Read by |
|---|---|---|---|
| Weather (NWS) + headlines (NPR, BBC, STAT, CBS, Yahoo) | [`feed/today.md`](feed/today.md) | Weekdays ~4:23am ET | TARS morning brief |

- No API keys, no paid services, Python standard library only.
- If one source fails, the feed notes it under "Source status" and the rest still publishes. If everything fails, the run fails and GitHub emails me.
- Manual run: Actions → Morning feed (TARS) → Run workflow.
