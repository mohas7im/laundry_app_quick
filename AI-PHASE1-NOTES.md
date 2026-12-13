# Comfort AI Manager Phase 1

The Boss app at `/owner#assistant` adds screen-on Talk, chat, Sales, Money Due and What Needs Attention shortcuts, sales charts, editable dated facts with history, and idea drafts with an explicit email confirmation.

The seven read-only tools expose aggregate data. Owner access is organization-wide, as in Boss. The tool and chat APIs accept an optional `?branch=<uuid>`. Voice tools inherit the branch selected on session creation. Tool answers include the branch list and Dubai timestamp. Facts and drafts are organization-wide Owner records. Customer, staff, order and invoice identifiers stay out of tool output and audit payloads. Free-form questions and voice go directly to the respective AI providers through the application workflow. Avoid including personal information in questions or idea drafts.

## Plan v2 summary

Phase 1 brings the owner-only Assistant tab into the Boss app with screen-on Talk, chat, three reporting shortcuts, a sales chart, editable dated business facts, and idea drafts for sharing with Salman after confirmation. Django supplies the same aggregate numbers as the Boss reports, with branch coverage and data freshness. Claude handles chat and deep analysis, and OpenAI Realtime handles browser audio. Later phases cover a pilot and break-even, a market knowledge pack, proactive briefs, and locked-screen voice in an iPhone app.

## Phase 1b

- Chat and Talk call the owner Boss, use a warm tone, and clarify strategy or vague requests before proposing a plan. Chat uses occasional emojis. Talk uses short spoken responses and can show Claude's detailed reply on screen. The [shared prompt and ten manual tone scenarios](api/assistant/prompt.md#manual-tone-scenarios) cover both modes.
- Use **Get to know my laundry** in chat or start a conversation in Talk. The interview checks saved facts before asking about missing topics. Rent is tracked by active branch code. Other topics include staff count, salary totals, main costs, prices, targets, worries, competitors, delivery zones and B2B accounts.
- Boss can review and confirm each proposed fact on screen. The saved fact records `owner` as its source and the Dubai date. Say “change that” with the new value or edit the entry in **Facts**. Updates keep the prior value in history. Proposals expire after ten minutes and return an error if the fact changed meanwhile.
- The draft PR targets `main` from the existing feature branch, which is based on `test/release-1212`. The diff against `main` includes the unreleased Boss app prerequisite. Review the Assistant changes beginning after `a953cb3`.

## Server environment

| Variable | Purpose | Default |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | Claude chat and deep analysis | Feature unavailable |
| `ASSISTANT_MODEL` | Standard chat model | `claude-sonnet-5-5` |
| `ASSISTANT_DEEP_MODEL` | Deep analysis model | `claude-opus-5-5` |
| `OPENAI_API_KEY` | WebRTC voice | Feature unavailable |
| `REALTIME_MODEL` | OpenAI Realtime model | `gpt-realtime` |
| `ASSISTANT_DAILY_USD` | Shared daily admission budget, Dubai time | 5 |
| `ASSISTANT_MONTHLY_USD` | Shared calendar-month admission budget, Dubai time | 40 |
| `ASSISTANT_VOICE_RESERVE_USD` | USD reserved for each Talk session | 0.50 |
| `SALMAN_EMAIL` | Recipient of owner-confirmed idea shares | `salmaanfariz00@gmail.com` |

Use the existing Django `MAILERS` SMTP setup for real email. Either cap set to zero disables model admission. A zero voice reserve disables Talk. The defaults leave room for ten full voice reservations within a day before chat or other usage. Unused reserve on sessions with reported usage is available again after the two-minute lease expires. Sessions with no usage report retain the full reserve.

Provider rates were verified on December 13, 2026. Claude Sonnet 5.5 costs USD 2 input and USD 10 output per million tokens. Opus 5.5 costs USD 4 input and USD 20 output. Both accept `output_config.effort` in Messages requests. [Anthropic pricing](https://platform.claude.com/docs/en/about-claude/pricing), [Anthropic effort](https://platform.claude.com/docs/en/build-with-claude/effort).

Realtime rates are listed in `api/assistant/config.py`. The existing `gpt-realtime` default is scheduled to retire on January 20, 2027. The priced replacements `gpt-realtime-2.1` and `gpt-realtime-2.1-mini` are available through `REALTIME_MODEL`. [OpenAI pricing](https://developers.openai.com/api/docs/pricing), [OpenAI deprecations](https://developers.openai.com/api/docs/deprecations).

## Local verification

1. Set up an isolated PostgreSQL database and install the pinned backend dependencies. Run `python manage.py check`, `python manage.py makemigrations --check --dry-run`, `python manage.py test` and `ruff check --select E9,F63,F7,F82 .` from `api/`.
2. Install frontend dependencies with `npm ci --include=dev` and run `npm run lint` and `npm run build` from `client/`.
3. For an HTTPS pilot, apply normal migrations, configure test provider keys and SMTP, and use an Owner account. Compare the three shortcuts against the other Boss tabs. Ask a follow-up and check branch coverage and freshness. Edit a fact and review its history. Save and share an idea and check delivery to a controlled test address.
4. Open the pilot on iPhone Safari, connect AirPods or Bluetooth, allow microphone access, and check the listening, speaking, stop, route-change and reconnect flows. Repeat with missing AI keys and a zero budget. Verify that staff cannot open the Assistant and that the other Boss tabs load normally.
5. In chat and Talk, ask for a vague plan, answer the clarification, and run the ten tone scenarios. Give a fictional rent, confirm it, then say “change that” and check the new value and history. Start a new session and check that Boss is asked about a different missing fact. Use aggregate staffing and B2B information in the pilot.

## Known limits

- Voice is screen-on only. The UI ends a call after two minutes and limits model responses. The server limits each voice lease to 15 tool calls. The server exchanges a short-lived OpenAI secret for a single SDP answer. Django meters audio and text separately, deduplicates reports, and counts voice spend toward both caps. When reported spend exceeds the session reserve, the app ends Talk and offers chat. OpenAI WebRTC media goes directly from the browser to OpenAI. The browser reports usage and closes the connection, so charges can accrue before a report reaches Django. Test provider calls and real iPhone audio routing need a pilot check.
- The release branch has no driver activity records. The activity tool reports aggregate intake and order status changes. The turnaround figure uses completed orders with recorded ready times.
- Facts and idea drafts are stored in Django. The providers can read confirmed interview facts and prepare proposals. Boss confirms through the app before Django saves a fact. Break-even, market research and proactive briefs are later phases.
- Chat history is kept in the current tab, with up to six recent exchanges supplied for context. Claude admission reserves an upper estimate before each call, including tool framing, and settles against reported usage. Unconfirmed requests retain their reservation.
- Shares are limited to 10 attempts per owner per rolling 24 hours. Chat allows 10 requests per minute and tools allow 60 per minute. Sharing serializes repeated submissions. An ambiguous SMTP outcome can require an operator to check delivery before retrying.

## Provider references

- [OpenAI WebRTC](https://developers.openai.com/api/docs/guides/voice-webrtc?voice-api=realtime)
- [OpenAI Realtime client secrets](https://developers.openai.com/api/reference/resources/realtime/subresources/client_secrets/methods/create)
- [Claude Messages tool use](https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview)
- [Claude model IDs and rates](https://platform.claude.com/docs/en/models/overview)
