# Docker Chrome forum connection feasibility

**Goal:** Prove a user-operated NAS Chrome can access the forum and check authenticated balances, daily credits, and reply-form availability before integrating the existing scheduler. Do not export cookies, solve verification, or make an unreviewed public post.

- Add a dedicated browser-side diagnostics page to the existing Chrome extension, accessible from its popup, with allowed forum hosts only. User can open the credit page or inspect a selected existing forum tab. Detection is conservative; verification/login/unknown state halts, zero balance is accepted, only same-day credit row confirms the reward. Report reply-form availability, not successful posting. No automated form submission or credentials collection.
- Create focused browser DOM tests with synthetic HTML, watch fail then pass; typecheck, test, build and verify extension package.
- Install the built extension in NAS Chrome and test real pages with user login; only after genuine site permission and session checks design scheduler integration. No CDP, no changes to existing JavDB agent protocol, no modifications to server credentials or write gate.

**Boundary:** This first step is a connected-browser feasibility test, not unattended automated visit/reply or backend history synchronization. NAS port is reachable but installing an unpacked extension still requires a browser/container action. No automatic production posting performed.
