# Comfort AI Manager Phase 1

The Boss app at `/owner#assistant` adds screen-on Talk, chat, Sales, Money Due and What Needs Attention shortcuts, sales charts, editable dated facts with history, and idea drafts with an explicit email confirmation.

The seven read-only tools expose aggregate data. Owner access is organization-wide, as in Boss. The tool and chat APIs accept an optional `?branch=<uuid>`. Voice tools inherit the branch selected on session creation. Tool answers include the branch list and Dubai timestamp. Facts and drafts are organization-wide Owner records. Customer, staff, order and invoice identifiers stay out of tool output and audit payloads. Free-form questions and voice go directly to the respective AI providers through the application workflow. Avoid including personal information in questions or idea drafts.

## Server environment

| Variable | Purpose | Default |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | Claude chat and deep analysis | Feature unavailable |
| `ASSISTANT_MODEL` | Standard chat model | `claude-sonnet-5-5` |
| `ASSISTANT_DEEP_MODEL` | Deep analysis model | `claude-opus-5-5` |
| `OPENAI_API_KEY` | WebRTC voice | Feature unavailable |
| `REALTIME_MODEL` | OpenAI Realtime model | `gpt-realtime` |
| `ASSISTANT_DAILY_USD` | Shared daily admission budget, Dubai time | 3 |
| `ASSISTANT_MONTHLY_USD` | Shared calendar-month admission budget, Dubai time | 25 |
| `SALMAN_EMAIL` | Fixed recipient of owner-confirmed idea shares | Sharing unavailable |

Use the existing Django `MAILERS` SMTP setup for real email. The supported Claude model rates are listed in `api/assistant/chat.py`. A zero budget disables model admission. Keep provider keys on the backend.

## Local verification

1. Set up an isolated PostgreSQL database and install the pinned backend dependencies. Run `python manage.py check`, `python manage.py makemigrations --check --dry-run`, `python manage.py test` and `ruff check --select E9,F63,F7,F82 .` from `api/`.
2. Install frontend dependencies with `npm ci --include=dev` and run `npm run lint` and `npm run build` from `client/`.
3. For an HTTPS pilot, apply normal migrations, configure test provider keys and SMTP, and use an Owner account. Compare the three shortcuts against the other Boss tabs. Ask a follow-up and check branch coverage and freshness. Edit a fact and review its history. Save and share an idea and check delivery to a controlled test address.
4. Open the pilot on iPhone Safari, connect AirPods or Bluetooth, allow microphone access, and check the listening, speaking, stop, route-change and reconnect flows. Repeat with missing AI keys and a zero budget. Verify that staff cannot open the Assistant and that the other Boss tabs load normally.

## Known limits

- Voice is screen-on only. The UI ends a call after two minutes and limits model responses. The server limits each voice lease to 15 tool calls. The server exchanges a short-lived OpenAI secret for a single SDP answer. It reserves USD 0.50 per voice session and deduplicates reported token counts. OpenAI WebRTC media goes directly from the browser to OpenAI. Django can cap admission, while the browser controls the connection lifetime and reports response usage. The admission cap therefore is not a strict upper bound on the provider's invoice. Test provider calls and real iPhone audio routing need a pilot check.
- The release branch has no driver activity records. The activity tool reports aggregate intake and order status changes. The turnaround figure uses completed orders with recorded ready times.
- Facts and idea drafts remain in Django. Claude and Realtime receive the read-only reporting tools and static software runbook. Break-even, market research and proactive briefs are later phases.
- Chat history is kept in the current tab, with up to six recent user questions supplied for context. Claude admission reserves an upper estimate before each call, including tool framing, and settles against reported usage. Unconfirmed requests retain their reservation.
- Sharing serializes repeated submissions. An ambiguous SMTP outcome can require an operator to check delivery before retrying.

## Provider references

- [OpenAI WebRTC](https://developers.openai.com/api/docs/guides/voice-webrtc?voice-api=realtime)
- [OpenAI Realtime client secrets](https://developers.openai.com/api/reference/resources/realtime/subresources/client_secrets/methods/create)
- [Claude Messages tool use](https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview)
- [Claude model IDs and rates](https://platform.claude.com/docs/en/models/overview)
