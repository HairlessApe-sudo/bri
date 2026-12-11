import { AuthFrame, AuthUnavailable } from '@/components/auth-frame';

export const dynamic = 'force-dynamic';

export default function SessionUnavailablePage() {
  return <AuthFrame eyebrow="SECURE ACCESS" title="Session verification unavailable"
    description="BRI could not verify access right now. This does not mean your session expired. Protected workspaces remain locked until verification succeeds.">
    <AuthUnavailable heading="Workspace verification did not complete." message="Try again without entering your password.">
      <a href="/workspace">Retry workspace verification</a>
      <a href="/login">Go to sign in</a>
    </AuthUnavailable>
  </AuthFrame>;
}
