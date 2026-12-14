# Owner Assistant

Phase 1 adds an Assistant Django app and a tab to the Boss app. It uses the organization-wide Owner permission and the same optional branch filter as Boss reporting. Dated facts and ideas are organization-wide Owner records. No assistant tool can change them.

Metric queries reuse Boss report calculations. Tools allowlist argument names and values. Salman approved the Owner Assistant's read-only use of scoped customer, order, payment and named staff details in the chat and Talk providers. Detailed results use explicit projections and bounded pages. Owner lookup of the shared catalogue is organization-wide. The audit stores tool names, branch scope, outcomes and safe argument metadata. Search text, phone numbers, tool results and model replies stay out of application logs. Talk may speak names and amounts and reads a phone number only on an explicit request from Boss. Provider requests use the Python standard library. The server brokers the Realtime SDP exchange with a one-use application flow so the browser only receives the SDP answer. Voice media travels directly to OpenAI over WebRTC.

A PostgreSQL row lock serializes budget admission across workers. Claude usage settles against reported token counts. Voice keeps a per-lease reservation and settles browser-reported token usage. Reservations cover the remainder of active leases and sessions with missing telemetry. See the phase notes for the billing boundary and pilot limits.

Plan B stores completed chat turns and structured replies so the same owner can reopen them across devices. History and follow-ups use the owner and the original branch filter, including an all-branches history. The stored reply omits temporary fact confirmations. Older browser-only chats have no server transcript to restore.

Assistant request throttles use a PostgreSQL row per owner and endpoint. The row lock shares each rolling limit across Gunicorn workers and prevents simultaneous requests from taking the same slot. Each row stores up to the configured number of timestamps.
