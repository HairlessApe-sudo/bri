import Link from 'next/link';
import { BriLogo, SupportLink } from '@/components/brand';
import { BackToSignIn } from '@/components/back-to-sign-in';

// backToSignIn: pages inside an unfinished sign-in, setup or recovery offer a way back to the sign-in page
// that also ends the unfinished sign-in in this browser. The logo always leads to the public BRI homepage.
export function AuthFrame({ eyebrow, title, description, children, backToSignIn }: {
  eyebrow: string;
  title: string;
  description: string;
  children: React.ReactNode;
  backToSignIn?: boolean | string;
}) {
  return <main className="auth-page">
    <Link className="auth-brand" href="/" aria-label="BRI homepage"><BriLogo className="auth-logo" priority /></Link>
    <section className="auth-card" aria-labelledby="auth-title">
      {backToSignIn && <nav className="auth-back-row" aria-label="Sign-in navigation"><BackToSignIn label={typeof backToSignIn === 'string' ? backToSignIn : undefined} /></nav>}
      <p className="section-kicker">{eyebrow}</p>
      <h1 id="auth-title">{title}</h1>
      <p className="auth-description">{description}</p>
      {children}
    </section>
    <p className="auth-footer">BRI access is assigned by explicit server-side identity and tenant membership. Need help? <SupportLink /></p>
  </main>;
}

export function RecoveryUnavailablePage() {
  return <AuthFrame eyebrow="ACCOUNT RECOVERY" title="Password recovery is unavailable" description="Contact Black Raven Studios support for help with your account." backToSignIn>
    <SupportLink>Open Black Raven Studios support</SupportLink>
  </AuthFrame>;
}

export function AuthUnavailable({ children, heading = 'Secure sign-in is not enabled here.', message = 'This workspace is running with its isolated synthetic development identity.' }: { children?: React.ReactNode; heading?: string; message?: string }) {
  return <div className="auth-unavailable" role="status">
    <strong>{heading}</strong>
    <p>{message}</p>
    {children}
  </div>;
}
