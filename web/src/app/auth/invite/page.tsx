import type {Metadata} from 'next';
import {CustomerInviteSetup} from '../../../components/customer-invite-setup';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = {
  title: 'Initial customer account setup — BRI',
  referrer: 'no-referrer',
  robots: {index: false, follow: false},
};

export default function CustomerInvitePage() {
  return <main className="auth-page">
    <div className="auth-brand"><span className="brand-mark">b</span><span><strong>BRI</strong><small>Knowledge infrastructure</small></span></div>
    <section className="auth-card" aria-labelledby="invite-title">
      <p className="section-kicker">AUTHORIZED CUSTOMER INVITATION</p>
      <h1 id="invite-title">Initial customer account setup</h1>
      <p className="auth-description">For the two explicitly authorized Noordlicht customer accounts only. This does not enroll MFA or grant workspace access.</p>
      <CustomerInviteSetup enabled={process.env.BRI_CUSTOMER_INVITE_SETUP === 'qualified'} />
    </section>
    <p className="auth-footer">An invitation is not a platform appointment, customer activation or knowledge-access grant.</p>
  </main>;
}
