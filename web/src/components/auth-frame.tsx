import Link from 'next/link';

export function AuthFrame({ eyebrow, title, description, children }: {
  eyebrow: string;
  title: string;
  description: string;
  children: React.ReactNode;
}) {
  return <main className="auth-page">
    <Link className="auth-brand" href="/login" aria-label="BRI sign in"><span className="brand-mark">b</span><span><strong>BRI</strong><small>Knowledge infrastructure</small></span></Link>
    <section className="auth-card" aria-labelledby="auth-title">
      <p className="section-kicker">{eyebrow}</p>
      <h1 id="auth-title">{title}</h1>
      <p className="auth-description">{description}</p>
      {children}
    </section>
    <p className="auth-footer">BRI access is assigned by explicit server-side identity and tenant membership.</p>
  </main>;
}

export function RecoveryUnavailablePage() {
  return <AuthFrame eyebrow="ACCOUNT RECOVERY" title="Password recovery is unavailable" description="Contact authorized BRI support for help with your account.">
    <Link href="/login">Return to sign in</Link>
  </AuthFrame>;
}

export function AuthUnavailable({ children, heading = 'Secure sign-in is not enabled here.', message = 'This workspace is running with its isolated synthetic development identity.' }: { children?: React.ReactNode; heading?: string; message?: string }) {
  return <div className="auth-unavailable" role="status">
    <strong>{heading}</strong>
    <p>{message}</p>
    {children}
  </div>;
}
