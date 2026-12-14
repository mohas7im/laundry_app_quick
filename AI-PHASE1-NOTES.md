# Comfort AI Manager Phase 1

The Boss app at `/owner#assistant` adds screen-on Talk, chat, Sales, Money Due and What Needs Attention shortcuts, sales charts, editable dated facts with history, and idea drafts with an explicit email confirmation.

Salman approved detailed, read-only business access for the Owner Assistant. Claude chat and deep analysis and OpenAI Realtime Talk can receive scoped customer contacts, orders, payments, notes, staff activity and catalogue data from allowlisted tools. Questions and voice go to the respective providers through the application workflow. Tool responses include branch coverage and a Dubai timestamp. Talk can say names and amounts and reads phone numbers aloud only when Boss explicitly asks.

## Owner business tools

| Tools | What Boss can look up |
| --- | --- |
| `find_customers`, `customer_profile` | Name, phone or company search and account details, recent orders, payments and notes |
| `top_customers`, `lapsed_customers`, `money_due_by_customer` | Contact lists ranked by invoiced spend, orders or open balance, lapsed customers, and oldest open balances with optional aging |
| `find_orders`, `order_detail` | Status, inclusive Dubai dates, customer and branch filters, workshop overdue flag, items and prices, staff and history, payments, upcharges and notes |
| `staff_performance` | Named intake, ready and collection events, cash received and refunded, current discounts on orders taken, edit counts and differences on counted closed shifts |
| `price_list`, `services` | Shared price lists, item and service prices, express and minimum prices, and service ready days |

Owner access is organization-wide, as in Boss. The tool and chat APIs accept an optional `?branch=<uuid>`. Talk uses the branch selected when its session opened. An order filter can narrow that scope. A scoped customer is visible if registered at the branch or served there. The profile and financial figures use orders from the selected branch, including payment activity on those orders. Customer spending and receivables exclude cancellations. Spend is the sum of invoiced totals after discounts, including VAT. The company name comes from the company customer's name field. The catalogue and the owner-confirmed Facts and Ideas are organization-wide.

Detailed collections return up to five rows per page. Profiles and order details include the first page of each section and accept a section name and `page_number` for more. Free-text notes and addresses return up to 600 characters per page. The audit records the tool name, owner, scope, outcome, and approved argument metadata. Free text and record IDs are represented by their presence, keeping phone numbers, tool results and model responses out of app logs. Migration `assistant.0003_toolaudit_arguments_summary` adds a defaulted JSON column and preserves existing audit rows on apply.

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
| `ASSISTANT_MODEL` | Standard chat model | `claude-opus-5-5` |
| `ASSISTANT_DEEP_MODEL` | Deep analysis model, with Opus fallback if the provider rejects the model | `claude-fable-5-2` |
| `ASSISTANT_MEMORY_MODEL` | Memory category evaluation | `claude-haiku-5-5` |
| `ASSISTANT_DATA_SOURCE` | Display label for Assistant reports | `test` |
| `OPENAI_API_KEY` | WebRTC voice | Feature unavailable |
| `REALTIME_MODEL` | OpenAI Realtime model | `gpt-realtime` |
| `ASSISTANT_DAILY_USD` | Shared daily admission budget, Dubai time | 5 |
| `ASSISTANT_MONTHLY_USD` | Shared calendar-month admission budget, Dubai time | 40 |
| `ASSISTANT_VOICE_RESERVE_USD` | USD reserved for each Talk session | 0.50 |
| `SALMAN_EMAIL` | Recipient of owner-confirmed idea shares | `salmaanfariz00@gmail.com` |

Use the existing Django `MAILERS` SMTP setup for real email. Either cap set to zero disables model admission. A zero voice reserve disables Talk. The defaults leave room for ten full voice reservations within a day before chat or other usage. Unused reserve on sessions with reported usage is available again after the two-minute lease expires. Sessions with no usage report retain the full reserve.

The model defaults, pricing and memory migration are recorded in the [Boss memory decision](docs/decisions/0006-boss-memory.md). Opus 5.5 and Fable 5.2 accept `output_config.effort` and tool use in Messages requests. [Anthropic pricing](https://platform.claude.com/docs/en/about-claude/pricing), [Anthropic effort](https://platform.claude.com/docs/en/build-with-claude/effort).

Realtime rates are listed in `api/assistant/config.py`. The existing `gpt-realtime` default is scheduled to retire on January 20, 2027. The priced replacements `gpt-realtime-2.1` and `gpt-realtime-2.1-mini` are available through `REALTIME_MODEL`. [OpenAI pricing](https://developers.openai.com/api/docs/pricing), [OpenAI deprecations](https://developers.openai.com/api/docs/deprecations).

## Local verification

1. Set up an isolated PostgreSQL database and install the pinned backend dependencies. Run `python manage.py check`, `python manage.py makemigrations --check --dry-run`, `python manage.py test` and `ruff check --select E9,F63,F7,F82 .` from `api/`.
2. Install frontend dependencies with `npm ci --include=dev` and run `npm run lint` and `npm run build` from `client/`.
3. For an HTTPS pilot, apply normal migrations, configure test provider keys and SMTP, and use an Owner account. Compare the three shortcuts against the other Boss tabs. Ask a follow-up and check branch coverage and freshness. Edit a fact and review its history. Save and share an idea and check delivery to a controlled test address.
4. Open the pilot on iPhone Safari, connect AirPods or Bluetooth, allow microphone access, and check the listening, speaking, stop, route-change and reconnect flows. Repeat with missing AI keys and a zero budget. Verify that staff cannot open the Assistant and that the other Boss tabs load normally.
5. In chat and Talk, ask for a vague plan, answer the clarification, and run the ten tone scenarios. Give a fictional rent, confirm it, then say “change that” and check the new value and history. Start a new session and check that Boss is asked about a different missing fact. Use fictional customer and staff records. In Talk, ask for a call list and check that it speaks names and amounts without saying phone numbers. Then explicitly ask it to read one fictional number aloud.

## Known limits

- Voice is screen-on only. The UI ends a call after two minutes and limits model responses. The server limits each voice lease to 15 tool calls. The server exchanges a short-lived OpenAI secret for a single SDP answer. Django meters audio and text separately, deduplicates reports, and counts voice spend toward both caps. When reported spend exceeds the session reserve, the app ends Talk and offers chat. OpenAI WebRTC media goes directly from the browser to OpenAI. The browser reports usage and closes the connection, so charges can accrue before a report reaches Django. Test provider calls and real iPhone audio routing need a pilot check.
- The release branch has no pickup or delivery attribution by driver. Staff performance covers recorded counter, production and cash-up activity. The turnaround figure uses completed orders with recorded ready times.
- Facts and idea drafts are stored in Django. The providers can read confirmed interview facts and prepare proposals. Boss confirms through the app before Django saves a fact. Break-even, market research and proactive briefs are later phases.
- Chat history is kept in the current tab, with up to six recent exchanges supplied for context. Claude admission reserves an upper estimate before each call, including tool framing, and settles against reported usage. Unconfirmed requests retain their reservation.
- Shares are limited to 10 attempts per owner per rolling 24 hours. Chat allows 10 requests per minute and tools allow 60 per minute. Sharing serializes repeated submissions. An ambiguous SMTP outcome can require an operator to check delivery before retrying.

## Provider references

- [OpenAI WebRTC](https://developers.openai.com/api/docs/guides/voice-webrtc?voice-api=realtime)
- [OpenAI Realtime client secrets](https://developers.openai.com/api/reference/resources/realtime/subresources/client_secrets/methods/create)
- [Claude Messages tool use](https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview)
- [Claude model IDs and rates](https://platform.claude.com/docs/en/models/overview)
