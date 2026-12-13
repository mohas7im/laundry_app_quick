# Owner Assistant

Phase 1 adds an Assistant Django app and a tab to the Boss app. It uses the organization-wide Owner permission and the same optional branch filter as Boss reporting. Dated facts and ideas are organization-wide Owner records. No assistant tool can change them.

Metric queries reuse Boss report calculations. Tools allowlist argument names and values and return explicit aggregate projections. Provider requests use the Python standard library. The server brokers the Realtime SDP exchange with a one-use application flow so the browser only receives the SDP answer. Voice media travels directly to OpenAI over WebRTC.

A PostgreSQL row lock serializes budget admission across workers. Claude usage settles against reported token counts. Voice slots use a conservative fixed charge, since browser telemetry can be missing. See the phase notes for the billing boundary and pilot limits.
