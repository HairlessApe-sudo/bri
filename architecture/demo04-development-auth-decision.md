# DEMO-04 development authentication decision

The product owner's DEMO-04-MASTER decision accepts, exclusively for the fictional-data development environment, that an already-issued session may not be invalidated instantaneously by every external credential or MFA change. This decision supersedes DEMO-03's outstanding request for acceptance of that same limitation. Do not treat it as a new approval blocker.

Conventional Supabase password and TOTP authentication remains the product path. No AM15 mechanism, sealed session, authentication bypass, new identity provider or physical-human independence requirement is introduced.

## Current implemented lifecycle

- FastAPI verifies the exact access bearer with the approved project's Auth `/user` endpoint on protected admission. Network/provider failures fail closed. Its verified subject must match the JWT subject and its issuer, audience, role, expiry, issue time and native session identifier are checked.
- AAL2, a TOTP authentication method and a currently verified provider TOTP factor remain mandatory. Sensitive operations additionally retain their existing recent-MFA and password evidence requirements.
- Native account, identity linkage, session eligibility, revocation cutoffs and operation-specific permissions are independent controls. A provider identity or platform role does not confer customer access.
- Installed migration 0016 caps a native session at the earlier of its stored expiry and eight hours after its original start. Provider JWT expiry is checked separately. Refresh is not permission to extend a native deadline or undo a known revocation.
- Sign-out requests native session revocation and provider local sign-out. The interface distinguishes an unconfirmed native cleanup from confirmed revocation. No promise of instantaneous global invalidation is made.
- Provider current-user/factor verification does not establish that every provider SID revocation or external change is immediately visible. No smaller universal external-change detection window is claimed.

These are implementation semantics, not a new claim that the prepared owner's hosted browser login has been demonstrated. The first appointment still requires the separate, actual Owner action. Account credentials and the verified TOTP must remain unchanged.

## Commercial readiness backlog retained

Before commercial production: qualify provider lifecycle notification completeness and ordering; define and verify supported revocation/detection bounds; independently verify the actual deployment and session behavior; resolve all retained production security gates, including the outstanding A19.2 finding and the separate A15/A18 physical workload risks. Development latency acceptance does not accept those findings, authorise a hosted migration, or release held A19.3/PDF work.

This decision authorises no customer data, additional expenditure, tenant activation, customer grants or automatic platform appointment.
